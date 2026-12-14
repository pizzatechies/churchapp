import re
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import AuditLog, Document
from core.permissions import has_cap
from core.testing import ChurchTestCase
from giving.models import Donor
from ledger.models import JournalEntry


class PermissionTests(ChurchTestCase):
    def assertStatus(self, user, url_name, status, *args):
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse(url_name, args=args)).status_code, status, f"{user} {url_name}")

    def test_anonymous_users_are_sent_to_login(self):
        response = self.client.get(reverse("dashboard"))
        self.assertRedirects(response, reverse("login") + "?next=/")

    def test_offering_counter_is_limited_to_giving(self):
        self.assertStatus(self.counter, "dashboard", 200)
        self.assertStatus(self.counter, "giving:batch_list", 200)
        self.assertStatus(self.counter, "giving:donor_list", 200)
        self.assertStatus(self.counter, "reports:index", 403)
        self.assertStatus(self.counter, "ledger:entry_list", 403)
        self.assertStatus(self.counter, "payroll:run_list", 403)

    def test_viewer_sees_reports_but_not_confidential_data(self):
        self.assertStatus(self.viewer, "reports:balance_sheet", 200)
        self.assertStatus(self.viewer, "giving:donor_list", 403)
        self.assertStatus(self.viewer, "reports:donor_giving", 403)
        self.assertStatus(self.viewer, "payroll:employee_list", 403)
        self.assertStatus(self.viewer, "ledger:entry_create", 403)

    def test_bookkeeper_cannot_change_settings_or_payroll(self):
        self.assertStatus(self.bookkeeper, "ledger:entry_create", 200)
        self.assertStatus(self.bookkeeper, "settings", 403)
        self.assertStatus(self.bookkeeper, "payroll:run_list", 403)
        self.assertStatus(self.bookkeeper, "user_list", 403)

    def test_only_administrators_manage_users(self):
        self.assertStatus(self.treasurer, "user_list", 403)
        self.assertStatus(self.users["Administrator"], "user_list", 200)
        self.assertTrue(has_cap(self.admin, "manage_users"))

    def test_user_form_assigns_roles(self):
        self.client.force_login(self.users["Administrator"])
        self.client.post(reverse("user_create"), {
            "username": "newbie", "first_name": "New", "email": "n@example.com", "is_active": "on",
            "password": "a-long-enough-pass", "roles": ["Bookkeeper"],
        })
        user = User.objects.get(username="newbie")
        self.assertTrue(has_cap(user, "manage_ledger"))
        self.assertFalse(has_cap(user, "manage_settings"))


class AuditTests(ChurchTestCase):
    def test_changes_are_logged_with_user(self):
        self.client.force_login(self.bookkeeper)
        self.client.post(reverse("giving:donor_create"), {"donor_type": "individual", "first_name": "Ann", "last_name": "Lee", "is_active": "on"})
        donor = Donor.objects.get()
        self.client.post(reverse("giving:donor_edit", args=[donor.pk]), {"donor_type": "individual", "first_name": "Anne", "last_name": "Lee", "is_active": "on"})
        logs = AuditLog.objects.filter(model="Donor").order_by("id")
        self.assertEqual([l.action for l in logs], ["create", "update"])
        self.assertEqual(logs[1].user, self.bookkeeper)
        self.assertEqual(logs[1].changes["first_name"], ["Ann", "Anne"])


class SettingsAndBackupTests(ChurchTestCase):
    def test_close_books(self):
        self.client.force_login(self.treasurer)
        self.client.post(reverse("close_books"), {"lock_date": "2026-01-31"})
        from datetime import date

        from ledger.services import LedgerError

        with self.assertRaises(LedgerError):
            self.deposit(10, when=date(2026, 1, 15))

    def test_backup_download(self):
        self.deposit(100)
        self.client.force_login(self.users["Administrator"])
        response = self.client.post(reverse("backup"))
        self.assertEqual(response["Content-Type"], "application/json")
        self.assertIn(b'"model": "ledger.journalentry"', response.content)

    def test_backup_includes_the_congregation(self):
        from members.models import Group, Member

        Member.objects.create(first_name="Njeri", last_name="Mwangi", gender=Member.FEMALE)
        Group.objects.create(name="Women's Fellowship", gender_restriction=Member.FEMALE)
        self.client.force_login(self.users["Administrator"])
        response = self.client.post(reverse("backup"))
        self.assertIn(b'"model": "members.member"', response.content)
        self.assertIn(b'"model": "members.group"', response.content)


class DocumentTests(ChurchTestCase):
    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)

    def test_upload_download_and_permissions(self):
        entry = self.deposit(100)
        with override_settings(MEDIA_ROOT=self.media):
            self.client.force_login(self.bookkeeper)
            from django.contrib.contenttypes.models import ContentType

            ct = ContentType.objects.get_for_model(JournalEntry)
            self.client.post(reverse("document_upload", args=[ct.pk, entry.pk]),
                             {"file": SimpleUploadedFile("receipt.pdf", b"%PDF-1.4 test"), "description": "Receipt"})
            doc = Document.objects.get()
            self.assertEqual(self.client.get(reverse("document_download", args=[doc.pk])).status_code, 200)
            self.client.force_login(self.counter)
            self.assertEqual(self.client.get(reverse("document_download", args=[doc.pk])).status_code, 403)


class AppShellTests(ChurchTestCase):
    def test_health_check_is_public_and_names_the_app(self):
        response = self.client.get(reverse("health"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["app"], "Ecclesia Admin")
        self.assertEqual(response.json()["product"], "Ecclesia")

    def test_manifest_and_service_worker(self):
        manifest = self.client.get(reverse("manifest"))
        self.assertEqual(manifest["Content-Type"], "application/manifest+json")
        data = manifest.json()
        self.assertTrue(data["name"].startswith("Ecclesia Admin"))
        self.assertEqual({icon["purpose"] for icon in data["icons"]}, {"any", "maskable"})
        worker = self.client.get(reverse("service_worker"))
        self.assertEqual(worker["Content-Type"], "application/javascript")
        self.assertIn("no-cache", worker["Cache-Control"])
        body = worker.content.decode()
        self.assertIn('"/offline/"', body)
        self.assertIn("never cached", body)

    def test_offline_page(self):
        self.assertContains(self.client.get(reverse("offline")), "offline", status_code=200)

class SiteSmokeTest(TestCase):
    """Load the demo data and visit every reachable page as each role: nothing may error."""

    @classmethod
    def setUpTestData(cls):
        call_command("load_demo_data", password="smoke-test-pass", verbosity=0, stdout=open("/dev/null", "w"))

    def crawl(self, username, limit_per_pattern=2):
        self.client.force_login(User.objects.get(username=username))
        skip = re.compile(r"/(delete|void|post|reopen|submit|approve|reject|duplicate|status|add)/|export=csv|logout|django-admin|/documents/")
        queue, seen, counts = ["/"], set(), {}
        while queue:
            url = queue.pop(0)
            if url in seen:
                continue
            seen.add(url)
            response = self.client.get(url)
            self.assertLess(response.status_code, 500, f"{username}: {url}")
            if response.status_code != 200 or "text/html" not in response.get("Content-Type", ""):
                continue
            for href in re.findall(r'href="(/[^"#]*)"', response.content.decode()):
                href = href.replace("&amp;", "&")
                if skip.search(href) or href.startswith("/static"):
                    continue
                pattern = re.sub(r"\d+", "N", href.split("?")[0])
                if href in seen or counts.get(pattern, 0) >= limit_per_pattern:
                    continue
                counts[pattern] = counts.get(pattern, 0) + 1
                queue.append(href)
        return seen

    def test_admin_can_reach_every_page(self):
        self.assertGreater(len(self.crawl("admin")), 80)

    def test_other_roles_never_hit_errors(self):
        for username in ("treasurer", "bookkeeper", "committee", "counter", "pastor", "secretary", "media"):
            self.crawl(username, limit_per_pattern=1)

    def test_members_app_pages(self):
        from members.models import Member

        member = Member.objects.exclude(user=None).first()
        with self.settings(ROOT_URLCONF="config.urls_portal", LOGIN_REDIRECT_URL="portal:home"):
            self.assertGreater(len(self.crawl(member.user.username)), 8)

    def test_demo_books_balance(self):
        from core.utils import today
        from reports.builders import balance_sheet, trial_balance

        self.assertEqual(balance_sheet(today(), "fund").warnings, [])
        tb = trial_balance(today()).rows[-1].cells
        self.assertEqual(tb[1], tb[2])


@override_settings(DEMO_MODE=True, DEMO_PASSWORD="demo-pass-123")
class DemoModeTests(ChurchTestCase):
    def test_login_page_offers_demo_logins(self):
        response = self.client.get(reverse("login"))
        self.assertContains(response, 'data-demo-login="treasurer"')
        self.assertContains(response, "demo-pass-123")

    def test_logins_cannot_be_changed(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("password_change"), {
            "old_password": "test-pass-123", "new_password1": "Another-pass-456", "new_password2": "Another-pass-456",
        })
        self.assertEqual(response.status_code, 302)
        self.admin.refresh_from_db()
        self.assertTrue(self.admin.check_password("test-pass-123"))
        self.client.post(reverse("user_edit", args=[self.treasurer.pk]), {"username": "hacked"})
        self.treasurer.refresh_from_db()
        self.assertEqual(self.treasurer.username, "treasurer")
        self.assertContains(self.client.get(reverse("dashboard")), "demo church")

    def test_reset_requires_demo_mode(self):
        from django.core.management.base import CommandError

        with self.settings(DEMO_MODE=False), self.assertRaises(CommandError):
            call_command("reset_demo")


class TemporaryStorageWarningTests(ChurchTestCase):
    @override_settings(MEDIA_IS_TEMPORARY=True)
    def test_administrators_are_warned_when_uploads_are_not_kept(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("dashboard")), "only kept until this server restarts")
        self.client.force_login(self.counter)
        self.assertNotContains(self.client.get(reverse("dashboard")), "only kept until this server restarts")

    def test_no_warning_by_default(self):
        self.client.force_login(self.admin)
        self.assertNotContains(self.client.get(reverse("dashboard")), "only kept until this server restarts")


class ChurchLogoIconTests(ChurchTestCase):
    """The church's logo becomes the apps' icon on phones."""

    def setUp(self):
        from django.core.cache import cache

        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        self.addCleanup(cache.clear)
        cache.clear()

    def logo(self, size=(600, 300), color=(200, 30, 30, 255), fmt="PNG", name="logo.png"):
        import io

        from PIL import Image

        out = io.BytesIO()
        image = Image.new("RGBA" if fmt == "PNG" else "RGB", size, color if fmt == "PNG" else color[:3])
        image.save(out, fmt)
        return SimpleUploadedFile(name, out.getvalue(), content_type="image/png" if fmt == "PNG" else "image/jpeg")

    def save_settings(self, **extra):
        from core.models import ChurchProfile

        profile = ChurchProfile.get()
        data = {f: getattr(profile, f) for f in ["name", "address", "phone", "email", "website", "tax_id", "country",
                                                  "currency_code", "currency_symbol", "fiscal_year_start_month",
                                                  "expense_approval_threshold", "treasurer_name", "statement_footer",
                                                  "member_finance_period"]}
        data.update({"require_separate_approver": "on", "members_see_own_giving": "on"}, **extra)
        self.client.force_login(self.users["Administrator"])
        return self.client.post(reverse("settings"), data, follow=True)

    def test_without_a_logo_the_standard_icon_is_used(self):
        response = self.client.get(reverse("app_icon", args=["any", 512]))
        self.assertEqual(response.status_code, 302)
        self.assertIn("brand/icons/icon-512", response["Location"])
        self.assertTrue(all("brand/icons/" in i["src"] for i in self.client.get(reverse("manifest")).json()["icons"]))
        self.assertEqual(self.client.get(reverse("app_icon", args=["any", 77])).status_code, 404)
        self.assertEqual(self.client.get(reverse("app_icon", args=["sideways", 512])).status_code, 404)

    def test_uploaded_logo_becomes_the_app_icon(self):
        import io

        from PIL import Image

        from core.models import ChurchProfile

        with override_settings(MEDIA_ROOT=self.media):
            page = self.save_settings(logo=self.logo())
            self.assertContains(page, "Church settings saved.")
            profile = ChurchProfile.get()
            self.assertTrue(profile.logo.name.startswith("branding/church_test/icon-") and profile.logo.name.endswith(".png"))
            self.client.logout()
            for variant, size in [("any", 512), ("maskable", 192), ("apple", 180), ("foreground", 1024), ("any", 32)]:
                response = self.client.get(reverse("app_icon", args=[variant, size]))
                self.assertEqual((response.status_code, response["Content-Type"], response["X-Ecclesia-Icon"]),
                                 (200, "image/png", "church"), variant)
                icon = Image.open(io.BytesIO(response.content))
                self.assertEqual(icon.size, (size, size))
                corner = icon.convert("RGBA").getpixel((0, 0))
                # White behind the logo (iPhones show transparency as black); only the Android foreground layer is clear.
                self.assertEqual(corner[3] if variant == "foreground" else corner[:3], 0 if variant == "foreground" else (255, 255, 255))
                self.assertEqual(icon.convert("RGB").getpixel((size // 2, size // 2)), (200, 30, 30))
            # The manifest, the iPhone icon and the browser tab use it, with a version so phones fetch a new logo.
            icons = self.client.get(reverse("manifest")).json()["icons"]
            self.assertTrue(all(i["src"].startswith("/app-icon/") and f"?v={profile.icon_version}" in i["src"] for i in icons))
            login = self.client.get(reverse("login"))
            self.assertContains(login, f'rel="apple-touch-icon" href="/app-icon/apple-180.png?v={profile.icon_version}"')
            self.assertContains(login, 'rel="icon" type="image/png" href="/app-icon/any-32.png?v=')
            # Going back to the standard icon.
            self.client.force_login(self.users["Administrator"])
            self.assertContains(self.client.get(reverse("settings")), "Use the standard Ecclesia icon instead")
            self.save_settings(remove_logo="on")
            self.assertFalse(ChurchProfile.get().logo)
            self.client.logout()
            self.assertEqual(self.client.get(reverse("app_icon", args=["any", 512])).status_code, 302)
            ChurchProfile.objects.filter(pk=1).update(logo=profile.logo.name)
            from django.core.cache import cache

            cache.clear()
            # The members app shows it too.
            with override_settings(ROOT_URLCONF="config.urls_portal", APP_NAME="Ecclesia Connect"):
                self.assertEqual(self.client.get("/app-icon/apple-180.png")["X-Ecclesia-Icon"], "church")

    def test_empty_margins_are_trimmed_so_the_logo_fills_the_icon(self):
        import io

        from PIL import Image

        for background in [(0, 0, 0, 0), (255, 255, 255, 255)]:  # transparent and white margins
            picture = Image.new("RGBA", (1000, 1000), background)
            picture.paste((200, 30, 30, 255), (400, 300, 600, 700))  # a 200x400 logo in the middle
            out = io.BytesIO()
            picture.save(out, "PNG")
            with override_settings(MEDIA_ROOT=self.media):
                self.save_settings(logo=SimpleUploadedFile("logo.png", out.getvalue(), content_type="image/png"))
                self.client.logout()
                icon = Image.open(io.BytesIO(self.client.get(reverse("app_icon", args=["any", 512])).content)).convert("RGB")
            # The logo's height fills 86% of the icon instead of 40% of it.
            self.assertEqual(icon.getpixel((256, 45)), (200, 30, 30), background)
            self.assertEqual(icon.getpixel((256, 20)), (255, 255, 255), background)

    def test_only_png_icons_are_accepted(self):
        from core.models import ChurchProfile

        with override_settings(MEDIA_ROOT=self.media):
            page = self.save_settings(logo=SimpleUploadedFile("logo.png", b"not a picture", content_type="image/png"))
            self.assertContains(page, "Upload a valid image")
            self.assertFalse(ChurchProfile.get().logo)
            for fmt, name in [("GIF", "logo.gif"), ("JPEG", "logo.jpg")]:
                page = self.save_settings(logo=self.logo(fmt=fmt, name=name))
                self.assertContains(page, "Upload the icon as a PNG file.", msg_prefix=fmt)
                self.assertFalse(ChurchProfile.get().logo)


def jpeg_with_location(size=(1200, 800), color=(30, 120, 200)):
    """A phone-style photo: landscape JPEG carrying camera details and a GPS location."""
    import io

    from PIL import Image

    image = Image.new("RGB", size, color)
    exif = Image.Exif()
    exif[0x010F] = "PhoneMaker"  # camera make
    exif.get_ifd(0x8825).update({1: "S", 2: (1.0, 17.0, 0.0), 3: "E", 4: (36.0, 49.0, 0.0)})  # GPS: Nairobi
    out = io.BytesIO()
    image.save(out, "JPEG", exif=exif)
    return out.getvalue()


@override_settings(ROOT_URLCONF="config.urls_portal", LOGIN_REDIRECT_URL="portal:home", APP_NAME="Ecclesia Connect")
class MemberPhotoTests(ChurchTestCase):
    """Members add their own photo and change their personal details; the church's records stay with the office."""

    def setUp(self):
        from datetime import date

        from core.models import AccountProfile
        from members import services
        from members.models import Member

        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        self.member = Member.objects.create(first_name="Njeri", last_name="Mwangi", gender=Member.FEMALE, date_of_birth=date(1994, 5, 1))
        self.user = services.set_portal_account(self.member, "njeri", "a-good-pass-123")
        AccountProfile.password_set_by_someone_else(self.user, False)
        self.client.force_login(self.user)

    def test_member_adds_a_photo_and_its_hidden_details_are_removed(self):
        import io

        from PIL import Image

        with override_settings(MEDIA_ROOT=self.media):
            page = self.client.post("/profile/", {
                "phone": "0712 345 678", "first_name": "Changed", "gender": "male",
                "photo": SimpleUploadedFile("me.jpg", jpeg_with_location(), content_type="image/jpeg"),
            }, follow=True)
            self.assertContains(page, "Your details were updated.")
            self.member.refresh_from_db()
            # Personal details change; the church's records don't.
            self.assertEqual((self.member.phone, self.member.first_name, self.member.gender), ("0712 345 678", "Njeri", "female"))
            self.assertTrue(self.member.photo.name.startswith("photos/church_test/") and self.member.photo.name.endswith(".jpg"))
            response = self.client.get("/profile/photo/")
            self.assertEqual((response.status_code, response["Content-Type"]), (200, "image/jpeg"))
            self.assertIn("private", response["Cache-Control"])
            photo = Image.open(io.BytesIO(b"".join(response.streaming_content)))
            self.assertEqual(photo.size, (512, 512))  # cropped to a square
            self.assertEqual(len(photo.getexif()), 0)  # no camera details, no location
            self.assertContains(self.client.get("/profile/"), 'src="/profile/photo/?v=')
            # Removing it.
            self.client.post("/profile/", {"phone": "0712 345 678", "remove_photo": "on"})
            self.member.refresh_from_db()
            self.assertFalse(self.member.photo)
            self.assertEqual(self.client.get("/profile/photo/").status_code, 404)

    def test_files_that_arent_photos_are_refused(self):
        with override_settings(MEDIA_ROOT=self.media):
            page = self.client.post("/profile/", {"photo": SimpleUploadedFile("me.jpg", b"not a photo", content_type="image/jpeg")})
            self.assertContains(page, "Upload a valid image")
            self.member.refresh_from_db()
            self.assertFalse(self.member.photo)


class StaffPhotoAndNameTests(ChurchTestCase):
    """Staff add their own photo and change their email and phone; names are for administrators."""

    def setUp(self):
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)

    def test_staff_change_personal_details_and_photo_but_not_their_name(self):
        from core.models import AccountProfile

        self.client.force_login(self.treasurer)
        self.assertContains(self.client.get(reverse("profile")), "Ask an administrator to change your name.")
        with override_settings(MEDIA_ROOT=self.media):
            self.client.post(reverse("profile"), {"first_name": "Someone", "last_name": "Else", "email": "t@example.org", "phone": "0700 111 222",
                                                  "photo": SimpleUploadedFile("me.jpg", jpeg_with_location(), content_type="image/jpeg")})
            self.treasurer.refresh_from_db()
            account = AccountProfile.for_user(self.treasurer)
            self.assertEqual((self.treasurer.first_name, self.treasurer.email, account.phone), ("", "t@example.org", "0700 111 222"))
            self.assertTrue(account.photo)
            self.assertEqual(self.client.get(reverse("my_photo"))["Content-Type"], "image/jpeg")
            self.assertContains(self.client.get(reverse("dashboard")), 'class="avatar avatar-photo avatar-sm"')

    def test_administrators_change_their_own_name(self):
        admin = self.users["Administrator"]
        self.client.force_login(admin)
        self.client.post(reverse("profile"), {"first_name": "Grace", "last_name": "Achieng", "email": "admin@example.org", "phone": ""})
        admin.refresh_from_db()
        self.assertEqual((admin.first_name, admin.last_name), ("Grace", "Achieng"))

    def test_office_sets_a_members_photo_and_only_register_viewers_see_it(self):
        from members.models import Member

        member = Member.objects.create(first_name="Otieno", last_name="Omondi", gender=Member.MALE)
        with override_settings(MEDIA_ROOT=self.media):
            from core.permissions import SECRETARY

            self.client.force_login(self.users[SECRETARY])
            data = {"first_name": "Otieno", "last_name": "Omondi", "gender": "male", "status": member.status, "country": "Kenya",
                    "photo": SimpleUploadedFile("o.png", jpeg_with_location(), content_type="image/jpeg")}
            self.client.post(reverse("members:member_edit", args=[member.pk]), data)
            member.refresh_from_db()
            self.assertTrue(member.photo)
            self.assertEqual(self.client.get(reverse("members:member_photo", args=[member.pk])).status_code, 200)
            self.assertContains(self.client.get(member.get_absolute_url()), f"/members/{member.pk}/photo/?v=")
            self.client.force_login(self.counter)  # offering counters don't see the membership register
            self.assertEqual(self.client.get(reverse("members:member_photo", args=[member.pk])).status_code, 403)


class PrivacyPolicyTests(ChurchTestCase):
    def test_the_policy_is_public_in_both_apps_with_the_church_details(self):
        from core.models import ChurchProfile

        profile = ChurchProfile.get()
        profile.name, profile.email, profile.phone = "Grace Chapel", "office@grace.example", "+254 700 000 000"
        profile.save()
        page = self.client.get("/privacy/")  # the office app, not signed in
        self.assertContains(page, "Privacy policy")
        self.assertContains(page, "Grace Chapel")
        self.assertContains(page, "office@grace.example")
        self.assertContains(page, "Data Protection Act, 2019")
        self.assertContains(page, "info@pizzatechnologies.co.ke")
        self.assertContains(self.client.get("/accounts/login/"), 'href="/privacy/"')
        with self.settings(ROOT_URLCONF="config.urls_portal", APP_NAME="Ecclesia Connect"):
            self.assertContains(self.client.get("/privacy/"), "Grace Chapel")
            self.assertContains(self.client.get("/login/"), 'href="/privacy/"')


@override_settings(ROOT_URLCONF="config.urls_portal", LOGIN_REDIRECT_URL="portal:home", APP_NAME="Ecclesia Connect")
class OldPhotosAreDeletedTests(ChurchTestCase):
    def test_a_replaced_or_removed_photo_is_deleted_from_storage(self):
        import os

        from core.models import AccountProfile
        from members import services
        from members.models import Member

        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, ignore_errors=True)
        member = Member.objects.create(first_name="Njeri", last_name="Mwangi")
        user = services.set_portal_account(member, "njeri", "a-good-pass-123")
        AccountProfile.password_set_by_someone_else(user, False)
        self.client.force_login(user)
        with override_settings(MEDIA_ROOT=media):
            def upload():
                self.client.post("/profile/", {"photo": SimpleUploadedFile("me.jpg", jpeg_with_location(), content_type="image/jpeg")})
                member.refresh_from_db()
                return os.path.join(media, member.photo.name)

            first = upload()
            second = upload()
            self.assertTrue(os.path.exists(second))
            self.assertFalse(os.path.exists(first))  # the old photo is gone
            self.client.post("/profile/", {"remove_photo": "on"})
            self.assertFalse(os.path.exists(second))
            third = upload()
            member.delete()
            self.assertFalse(os.path.exists(third))  # and with the record
