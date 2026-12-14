import re
from datetime import date, timedelta

from django.core.files.base import ContentFile
from django.test import RequestFactory, override_settings
from django.urls import reverse

from core.forms import StaffAuthenticationForm
from core.media import ranged_file_response
from core.testing import ChurchTestCase

from . import services
from .models import Group, GroupMembership, Member, Sermon
from .services import MembershipError


def make_member(first="Wanjiru", last="Kamau", gender=Member.FEMALE, age=30, **kw):
    t = date.today()
    dob = date(t.year - age, 1, 1) if age is not None else None
    return Member.objects.create(first_name=first, last_name=last, gender=gender, date_of_birth=dob, **kw)


class MembershipRuleTests(ChurchTestCase):
    def setUp(self):
        self.women = Group.objects.create(name="Women's Fellowship", gender_restriction=Member.FEMALE, min_age=18)
        self.youth = Group.objects.create(name="Youth Fellowship", min_age=18, max_age=35)
        self.mary = make_member("Mary", "Achieng", Member.FEMALE, 40)
        self.john = make_member("John", "Otieno", Member.MALE, 25)

    def test_member_numbers_are_sequential(self):
        self.assertEqual(self.mary.member_number, "M00001")
        self.assertEqual(self.john.member_number, "M00002")

    def test_gender_restricted_group(self):
        services.induct(self.mary, self.women, self.users["Church Secretary"])
        with self.assertRaisesMessage(MembershipError, "women only"):
            services.induct(self.john, self.women)
        unstated = make_member("Sam", "Kim", Member.UNSPECIFIED, 30)
        with self.assertRaises(MembershipError):
            services.induct(unstated, self.women)
        self.assertEqual(self.women.gender_counts(), {"female": 1, "male": 0, "unspecified": 0, "total": 1})

    def test_age_limits(self):
        services.induct(self.john, self.youth)
        with self.assertRaisesMessage(MembershipError, "is 40"):
            services.induct(self.mary, self.youth)
        no_dob = make_member("Ann", "Juma", Member.FEMALE, None)
        services.induct(no_dob, self.youth)  # unknown age isn't blocked

    def test_induct_list_only_offers_eligible_people(self):
        from .forms import BulkInductForm

        child = make_member("Ann", "Barasa", Member.FEMALE, 8)
        no_dob = make_member("Purity", "Juma", Member.FEMALE, None)
        offered = set(BulkInductForm(group=self.youth).fields["members"].queryset)
        self.assertEqual(offered, {self.john, no_dob})
        self.assertNotIn(child, BulkInductForm(group=self.women).fields["members"].queryset)

    def test_inactive_people_cannot_be_inducted(self):
        self.mary.status = Member.TRANSFERRED
        self.mary.save()
        with self.assertRaisesMessage(MembershipError, "transferred out"):
            services.induct(self.mary, self.women)

    def test_request_approve_decline_and_rejoin(self):
        gm = services.request_to_join(self.mary, self.women)
        self.assertEqual(gm.status, GroupMembership.PENDING)
        with self.assertRaisesMessage(MembershipError, "already waiting"):
            services.request_to_join(self.mary, self.women)
        services.decline_request(gm, self.admin, "Please attend one meeting first")
        services.request_to_join(self.mary, self.women)
        gm = services.induct(self.mary, self.women, self.admin, "secretary")
        self.assertEqual((gm.status, gm.role), (GroupMembership.ACTIVE, "secretary"))
        services.remove(gm)
        services.induct(self.mary, self.women)  # can be re-inducted later

    def test_closed_groups_refuse_requests(self):
        self.women.open_to_requests = False
        self.women.save()
        with self.assertRaises(MembershipError):
            services.request_to_join(self.mary, self.women)

    def test_stats_by_gender_and_age(self):
        make_member("Peter", "Kariuki", Member.MALE, 70)
        stats = services.membership_stats()
        self.assertEqual(stats["total"], 3)
        self.assertEqual(stats["by_gender"]["female"], 1)
        seniors = next(r for r in stats["age_rows"] if r["key"] == "seniors")
        self.assertEqual((seniors["male"], seniors["total"]), (1, 1))

    def test_leaders_listed_in_role_order(self):
        a = make_member("Ann", "One", Member.FEMALE, 30)
        b = make_member("Beth", "Two", Member.FEMALE, 30)
        services.induct(a, self.women, role="assistant")
        services.induct(b, self.women, role="leader")
        self.assertEqual([gm.member for gm in self.women.leaders()], [b, a])


class AccountSeparationTests(ChurchTestCase):
    def test_member_login_is_refused_by_the_admin_app(self):
        member = make_member()
        services.set_portal_account(member, "wanjiru", "a-good-pass-123")
        form = StaffAuthenticationForm(data={"username": "wanjiru", "password": "a-good-pass-123"})
        self.assertFalse(form.is_valid())
        self.assertIn("members app", str(form.errors))
        staff_form = StaffAuthenticationForm(data={"username": "treasurer", "password": "test-pass-123"})
        self.assertTrue(staff_form.is_valid())

    def test_portal_usernames_are_unique(self):
        services.set_portal_account(make_member("A", "B"), "same", "pass-12345")
        with self.assertRaisesMessage(MembershipError, "taken"):
            services.set_portal_account(make_member("C", "D"), "SAME", "pass-12345")


class CongregationViewTests(ChurchTestCase):
    def test_secretary_registers_and_inducts(self):
        self.client.force_login(self.users["Church Secretary"])
        self.client.post(reverse("members:member_create"), {
            "first_name": "Akinyi", "last_name": "Odhiambo", "gender": "female", "status": "member", "country": "Kenya",
            "date_of_birth": "1995-04-01",
        })
        member = Member.objects.get()
        self.client.post(reverse("members:group_create"), {
            "name": "Women's Fellowship", "group_type": "fellowship", "gender_restriction": "female",
            "meeting_frequency": "monthly", "open_to_requests": "on", "is_active": "on",
        })
        group = Group.objects.get()
        self.client.post(reverse("members:group_detail", args=[group.pk]), {"members": [member.pk], "role": "member", "inducted_on": "2026-03-01"})
        self.assertTrue(GroupMembership.objects.filter(group=group, member=member, status="active").exists())

    def test_finance_staff_and_members_data_are_separate(self):
        self.client.force_login(self.bookkeeper)
        self.assertEqual(self.client.get(reverse("members:member_list")).status_code, 403)
        self.client.force_login(self.users["Church Secretary"])
        self.assertEqual(self.client.get(reverse("giving:donor_list")).status_code, 403)
        self.assertEqual(self.client.get(reverse("reports:index")).status_code, 403)
        self.client.force_login(self.viewer)
        self.assertEqual(self.client.get(reverse("members:member_list")).status_code, 200)
        self.assertEqual(self.client.get(reverse("members:member_create")).status_code, 403)

    def test_media_team_only_handles_sermons(self):
        self.client.force_login(self.users["Media Team"])
        self.assertEqual(self.client.get(reverse("members:sermon_create")).status_code, 200)
        self.assertEqual(self.client.get(reverse("members:member_list")).status_code, 403)

    def test_member_csv_import(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        self.client.force_login(self.users["Church Secretary"])
        csv = b"First Name,Last Name,Gender,Phone,Date of birth\nGrace,Wambui,F,0711000001,1990-02-03\nKevin,Ouma,male,0711000002,\n"
        for _ in range(2):
            self.client.post(reverse("members:member_import"), {"file": SimpleUploadedFile("m.csv", csv, "text/csv")})
        self.assertEqual(Member.objects.count(), 2)
        self.assertEqual(Member.objects.get(first_name="Grace").gender, Member.FEMALE)


class SermonTests(ChurchTestCase):
    def test_embed_urls(self):
        s = Sermon(title="t", preacher="p")
        s.video_url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=10"
        self.assertEqual(s.embed_url, "https://www.youtube.com/embed/dQw4w9WgXcQ")
        s.video_url = "https://youtu.be/dQw4w9WgXcQ"
        self.assertIn("dQw4w9WgXcQ", s.embed_url)
        s.video_url = "https://vimeo.com/123456"
        self.assertEqual(s.embed_url, "https://player.vimeo.com/video/123456")
        s.video_url = "https://facebook.com/live/xyz"
        self.assertIsNone(s.embed_url)

    def test_range_requests_for_audio(self):
        import tempfile

        with override_settings(MEDIA_ROOT=tempfile.mkdtemp()):
            s = Sermon(title="t", preacher="p", date=date(2026, 3, 1))
            s.audio_file.save("t.mp3", ContentFile(b"0123456789" * 10), save=False)
            s.save()
            request = RequestFactory().get("/", HTTP_RANGE="bytes=10-19")
            response = ranged_file_response(request, s.audio_file)
            self.assertEqual(response.status_code, 206)
            self.assertEqual(response["Content-Range"], "bytes 10-19/100")
            self.assertEqual(b"".join(response.streaming_content), b"0123456789")
            self.assertEqual(ranged_file_response(RequestFactory().get("/"), s.audio_file).status_code, 200)


class GivingLinkTests(ChurchTestCase):
    """Linking members to their giving records, so they can see their own giving in the members app."""

    def setUp(self):
        from giving.models import Donor

        self.member = make_member("Akinyi", "Odhiambo", email="akinyi@example.com", phone="0712 345 678")
        self.by_phone = Donor.objects.create(first_name="A.", last_name="Odhiambo", phone="+254 712 345 678")
        self.unrelated = Donor.objects.create(first_name="Peter", last_name="Kariuki")

    def test_suggestions_match_phone_numbers_in_any_format(self):
        self.assertEqual(services.suggest_donors(self.member), [(self.by_phone, "phone")])

    def test_administrator_links_creates_and_unlinks(self):
        from giving.models import Donor

        self.client.force_login(self.users["Administrator"])
        url = reverse("members:member_giving", args=[self.member.pk])
        page = self.client.get(self.member.get_absolute_url())
        self.assertContains(page, "same phone")
        self.client.post(url, {"action": "link", "donor": self.by_phone.pk})
        self.member.refresh_from_db()
        self.assertEqual(self.member.donor, self.by_phone)
        self.by_phone.refresh_from_db()
        self.assertTrue(self.by_phone.is_member)
        other = make_member("Brian", "Otieno")
        response = self.client.post(reverse("members:member_giving", args=[other.pk]), {"action": "link", "donor": self.by_phone.pk})
        self.assertRedirects(response, other.get_absolute_url(), fetch_redirect_response=False)
        other.refresh_from_db()
        self.assertIsNone(other.donor)  # one giving record per member
        self.client.post(url, {"action": "unlink"})
        self.client.post(url, {"action": "create"})
        self.member.refresh_from_db()
        self.assertEqual(self.member.donor.email, "akinyi@example.com")
        self.assertEqual(Donor.objects.count(), 3)

    def test_linking_needs_both_registers(self):
        url = reverse("members:member_giving", args=[self.member.pk])
        for role in ("Church Secretary", "Offering Counter", "Pastor"):
            self.client.force_login(self.users[role])
            self.assertEqual(self.client.post(url, {"action": "create"}).status_code, 403, role)
            self.assertEqual(self.client.get(reverse("members:link_giving")).status_code, 403, role)
        self.member.refresh_from_db()
        self.assertIsNone(self.member.donor)

    def test_bulk_linking_preselects_email_and_phone_matches(self):
        services.set_portal_account(self.member, "akinyi", "a-good-pass-123")
        self.client.force_login(self.users["Administrator"])
        page = self.client.get(reverse("members:link_giving"))
        self.assertContains(page, f'<option value="{self.by_phone.pk}" selected>')
        self.client.post(reverse("members:link_giving"), {f"m-{self.member.pk}": str(self.by_phone.pk)})
        self.member.refresh_from_db()
        self.assertEqual(self.member.donor, self.by_phone)
        self.assertContains(self.client.get(reverse("members:link_giving")), "Every member with an app login is linked")


# ------------------------------------------------------------------- events
WEBSITE_EVENTS = """<!doctype html><html><head><title>Weekly Events</title>
<script src="js/site-config.js"></script><script src="js/main.js" defer></script></head><body>
<article class="event-card event-card--featured" id="sunday-service" data-event data-title="Sunday Service" data-day="0"
  data-start="09:30" data-end="12:30" data-desc="Prayers, worship and the sermon. Everyone is welcome.">
  <div class="event-card__body"><h3>Sunday Service</h3>
  <p>Our main gathering of the week.</p>
  <ol class="timeline">
    <li><span class="t">9:30 am</span><div><strong>Prayers</strong><span>We begin by seeking God together.</span></div></li>
    <li><span class="t">10:00 – 11:00 am</span><div><strong>Worship</strong><span>An hour of praise.</span></div></li>
  </ol>
  <div data-calendar hidden><p class="calendar-actions__label">Add to your calendar</p></div></div>
</article>
<article id="tuesday-prayers" data-event data-online data-title="Tuesday Prayers" data-day="2" data-start="20:00" data-end="21:00"
  data-desc="A weekly hour of united prayer, online.">
  <h3>Tuesday Prayers</h3><p>Join us online each Tuesday.</p>
  <ul class="checklist"><li>Join from your phone</li><li>Pray out loud or quietly &mdash; as you like</li></ul>
</article>
<article id="broken" data-event data-title="No time" data-day="3"></article>
</body></html>"""

WEBSITE_CONFIG = """window.SITE_CONFIG = { phone: "", address: "",
  mapLinkUrl: "https://maps.app.goo.gl/abc123", meetUrl: "https://meet.google.com/abc-defg-hij", social: {} };"""


def fake_website(pages):
    def fetch(url):
        from members.website_events import SyncError

        if url not in pages:
            raise SyncError("The website answered with error 404 for that page.")
        return pages[url]
    return fetch


SITE = {"https://church.example/events.html": WEBSITE_EVENTS, "https://church.example/js/site-config.js": WEBSITE_CONFIG}


class WebsiteEventsTests(ChurchTestCase):
    def sync(self, pages=SITE):
        from unittest import mock

        from members import website_events

        with mock.patch.object(website_events, "fetch", fake_website(pages)):
            return website_events.sync("https://church.example/events.html")

    def test_events_come_from_the_website(self):
        from members.models import Event

        result = self.sync()
        self.assertEqual((result.found, result.added), (2, 2))
        sunday, tuesday = Event.objects.order_by("position")
        self.assertEqual((sunday.title, sunday.weekday, str(sunday.start_time), str(sunday.end_time)), ("Sunday Service", 6, "09:30:00", "12:30:00"))
        self.assertEqual((sunday.is_online, sunday.join_url, sunday.map_url, sunday.is_featured), (False, "", "https://maps.app.goo.gl/abc123", True))
        self.assertEqual(sunday.description, "Our main gathering of the week.")
        self.assertEqual(sunday.programme_items[1], {"time": "10:00 – 11:00 am", "title": "Worship", "note": "An hour of praise."})
        self.assertEqual((tuesday.weekday, tuesday.is_online, tuesday.join_url), (1, True, "https://meet.google.com/abc-defg-hij"))
        self.assertEqual(tuesday.expect_items, ["Join from your phone", "Pray out loud or quietly — as you like"])
        self.assertEqual((tuesday.join_label, sunday.time_label, tuesday.time_label), ("Join on Google Meet", "9:30 am – 12:30 pm", "8:00 – 9:00 pm"))

    def test_changes_on_the_website_reach_the_app_and_the_office_keeps_its_choices(self):
        from members.models import Event

        self.sync()
        Event.objects.filter(source_key="tuesday-prayers").update(is_published=False)
        mine = Event.objects.create(title="Youth camp", repeat=Event.ONCE, date=date.today() + timedelta(days=30), start_time="08:00")
        moved = WEBSITE_EVENTS.replace('data-start="20:00" data-end="21:00"', 'data-start="19:30" data-end="20:30"')
        moved = moved.replace('<article class="event-card event-card--featured" id="sunday-service"', '<article id="sunday-service-old"')
        result = self.sync({**SITE, "https://church.example/events.html": moved})
        self.assertEqual((result.added, result.updated, result.removed), (1, 1, 1))  # Sunday's id changed: a new event
        tuesday = Event.objects.get(source_key="tuesday-prayers")
        self.assertEqual((str(tuesday.start_time), tuesday.is_published), ("19:30:00", False))  # still hidden, as the office set
        self.assertTrue(Event.objects.filter(pk=mine.pk).exists())  # events added in the app are never touched
        self.assertEqual(str(self.sync({**SITE, "https://church.example/events.html": moved})), "2 events on the website; nothing had changed.")

    def test_a_page_without_events_changes_nothing(self):
        from members.models import Event
        from members.website_events import SyncError

        self.sync()
        with self.assertRaisesMessage(SyncError, "No events were found"):
            self.sync({"https://church.example/events.html": "<html><body><h1>Oops</h1></body></html>"})
        self.assertEqual(Event.objects.count(), 2)

    def test_events_still_come_without_the_site_settings_file(self):
        self.sync({"https://church.example/events.html": WEBSITE_EVENTS})
        from members.models import Event

        self.assertEqual(Event.objects.get(source_key="tuesday-prayers").join_url, "")

    def test_only_public_websites_are_read(self):
        from members.website_events import SyncError, check_url

        for url in ["http://127.0.0.1/", "http://169.254.169.254/latest/meta-data/", "http://10.0.0.5/events", "ftp://church.example/", "events.html"]:
            with self.subTest(url=url), self.assertRaises(SyncError):
                check_url(url)

    def test_the_hourly_job_syncs_each_church(self):
        from io import StringIO
        from unittest import mock

        from django.core.management import call_command

        from core.models import ChurchProfile
        from members import website_events

        profile = ChurchProfile.get()
        profile.events_page = "https://church.example/events.html"
        profile.save()
        out = StringIO()
        with mock.patch.object(website_events, "fetch", fake_website(SITE)):
            call_command("sync_website_events", "--church", "test", stdout=out)
        self.assertIn("test: 2 events on the website, 2 added.", out.getvalue())
        profile.refresh_from_db()
        self.assertTrue(profile.events_synced_at and not profile.events_sync_error)


class EventTimeTests(ChurchTestCase):
    """When events are on, in the church's time zone (Nairobi in the tests)."""

    def at(self, text):
        from datetime import datetime

        from django.utils import timezone

        return datetime.fromisoformat(text).replace(tzinfo=timezone.get_current_timezone())

    def setUp(self):
        from members.models import Event

        from datetime import time

        self.sunday = Event.objects.create(title="Sunday Service", weekday=6, start_time=time(9, 30), end_time=time(12, 30))
        self.tuesday = Event.objects.create(title="Tuesday Prayers", weekday=1, start_time=time(20), end_time=time(21), is_online=True,
                                            join_url="https://meet.google.com/abc-defg-hij")
        self.hidden = Event.objects.create(title="Hidden", weekday=2, start_time="10:00", is_published=False)
        self.past = Event.objects.create(title="Last year's camp", repeat=Event.ONCE, date=date(2025, 8, 1), start_time="09:00")

    def test_what_is_on_now_and_next(self):
        from members.models import Event

        # 2026-12-06 is a Sunday.
        now = self.at("2026-12-06T10:15")
        events = Event.upcoming(now)
        self.assertEqual([e.title for e in events], ["Sunday Service", "Tuesday Prayers"])  # hidden and past ones left out
        self.assertTrue(events[0].live)
        self.assertEqual(events[0].status_label(now), "Happening now · until 12:30 pm")
        self.assertEqual(Event.upcoming(self.at("2026-12-08T19:40"))[0].status_label(self.at("2026-12-08T19:40")), "Starts in 20 min · 8:00 pm")
        self.assertEqual(self.tuesday.status_label(self.at("2026-12-08T09:00")), "Tonight at 8:00 pm")
        self.assertEqual(self.sunday.status_label(self.at("2026-12-05T18:00")), "Tomorrow at 9:30 am")
        self.assertEqual(self.sunday.status_label(self.at("2026-12-06T13:00")), "Next Sunday at 9:30 am")
        self.assertEqual(self.sunday.status_label(self.at("2026-12-02T08:00")), "Sunday at 9:30 am")

    def test_calendar_invites(self):
        now = self.at("2026-12-07T12:00")
        ics = self.tuesday.ics("Grace Chapel", host="members.example.org", now=now)
        self.assertIn("DTSTART:20261208T170000Z\r\n", ics)  # 8 pm in Nairobi
        self.assertIn("RRULE:FREQ=WEEKLY;BYDAY=TU\r\n", ics)
        self.assertIn("SUMMARY:Tuesday Prayers — Grace Chapel\r\n", ics)
        self.assertIn("LOCATION:https://meet.google.com/abc-defg-hij\r\n", ics)
        self.assertTrue(all(len(line.encode()) <= 75 for line in ics.split("\r\n")))
        url = self.tuesday.google_calendar_url("Grace Chapel", now=now)
        self.assertIn("dates=20261208T170000Z/20261208T180000Z", url)
        self.assertIn("recur=RRULE%3AFREQ%3DWEEKLY%3BBYDAY%3DTU", url)


    def test_monthly_events(self):
        from datetime import time

        from members.models import Event, nth_weekday

        self.assertEqual(nth_weekday(2026, 12, 6, 1), date(2026, 12, 6))    # first Sunday of December 2026
        self.assertEqual(nth_weekday(2026, 12, 4, -1), date(2026, 12, 25))  # last Friday
        self.assertEqual(nth_weekday(2027, 2, 0, 4), date(2027, 2, 22))     # fourth Monday
        communion = Event.objects.create(title="Holy Communion", repeat=Event.MONTHLY, weekday=6, week_of_month=1,
                                         start_time=time(9, 30), end_time=time(12, 30))
        self.assertEqual((communion.day_label, communion.repeat_label), ("First Sunday of every month", "Every month"))
        self.assertEqual(communion.occurrence(self.at("2026-12-06T10:00"))[0], self.at("2026-12-06T09:30"))  # on now
        self.assertEqual(communion.occurrence(self.at("2026-12-06T13:00"))[0], self.at("2027-01-03T09:30"))  # next month's
        self.assertIn("RRULE:FREQ=MONTHLY;BYDAY=1SU\r\n", communion.ics(now=self.at("2026-12-07T12:00")))
        overnight = Event.objects.create(title="Night of prayer", repeat=Event.MONTHLY, weekday=4, week_of_month=-1, start_time=time(22))
        self.assertEqual(overnight.status_label(self.at("2026-12-07T12:00")), "Fri 25 Dec at 10:00 pm")

    def test_events_over_several_days(self):
        from datetime import time

        from members.models import Event

        camp = Event.objects.create(title="Youth camp", repeat=Event.ONCE, date=date(2026, 12, 11), end_date=date(2026, 12, 13),
                                    start_time=time(18), end_time=time(14), location="Naivasha")
        self.assertEqual(camp.day_label, "Friday 11 – Sunday 13 December 2026")
        self.assertEqual((camp.time_label, camp.repeat_label), ("6:00 pm Fri – 2:00 pm Sun", "3 days"))
        self.assertEqual(camp.status_label(self.at("2026-12-12T09:00")), "Happening now · until Sun 2:00 pm")
        self.assertIsNone(camp.occurrence(self.at("2026-12-13T15:00")))  # over
        ics = camp.ics(now=self.at("2026-12-07T12:00"))
        self.assertIn("DTSTART:20261211T150000Z\r\nDTEND:20261213T110000Z\r\n", ics)
        self.assertNotIn("RRULE", ics)
        Event.objects.filter(pk=camp.pk).update(date=date(2026, 12, 30), end_date=date(2027, 1, 2))
        camp.refresh_from_db()
        self.assertEqual(camp.day_label, "Wednesday 30 December 2026 – Saturday 2 January 2027")


@override_settings(ROOT_URLCONF="config.urls_portal", LOGIN_REDIRECT_URL="portal:home")
class MembersAppEventsTests(ChurchTestCase):
    def setUp(self):
        from members.models import Event

        self.member = make_member("Achieng", "Odhiambo")
        self.user = services.set_portal_account(self.member, "achieng", "a-good-pass-123")
        from core.models import AccountProfile

        AccountProfile.password_set_by_someone_else(self.user, False)
        self.event = Event.objects.create(title="Tuesday Prayers", weekday=1, start_time="20:00", end_time="21:00", is_online=True,
                                          join_url="https://meet.google.com/abc-defg-hij", summary="An hour of prayer.")
        Event.objects.create(title="Secret planning", weekday=3, start_time="18:00", is_published=False)
        self.client.force_login(self.user)

    def test_members_see_the_events_and_can_add_them_to_their_calendar(self):
        page = self.client.get("/events/")
        self.assertContains(page, "Tuesday Prayers")
        self.assertContains(page, 'href="https://meet.google.com/abc-defg-hij"')
        self.assertContains(page, "Join on Google Meet")
        self.assertNotContains(page, "Secret planning")
        self.assertContains(self.client.get("/"), "Up next")  # on the home page too
        ics_url = re.search(r'href="(/events/calendar/[^"]+\.ics)"', page.content.decode()).group(1)
        self.client.logout()
        invite = self.client.get(ics_url)  # opened by the phone's calendar or browser, which isn't signed in
        self.assertEqual((invite.status_code, invite["Content-Type"]), (200, "text/calendar; charset=utf-8"))
        self.assertIn(b"BEGIN:VEVENT", invite.content)
        self.assertEqual(self.client.get("/events/calendar/not-a-real-link.ics").status_code, 404)
        self.assertRedirects(self.client.get("/events/"), "/login/?next=/events/", fetch_redirect_response=False)


    def test_the_phone_app_gets_the_widget_data(self):
        import json

        from django.utils import timezone

        app = {"HTTP_USER_AGENT": "Mozilla/5.0 EcclesiaApp/1.0 (Connect)"}
        page = self.client.get("/", **app)
        data = json.loads(re.search(r'<script id="app-widget-data" type="application/json">(.*?)</script>', page.content.decode(), re.S).group(1))
        self.assertEqual(data["url"], "http://testserver/events/")
        titles = {e["title"] for e in data["events"]}
        self.assertEqual(titles, {"Tuesday Prayers"})  # hidden events stay out
        self.assertIn(len(data["events"]), (4, 5))  # every week for the next four weeks (5 while one is on)
        first = data["events"][0]
        self.assertEqual((first["at"], first["until"], first["day"], first["where"]), ("8:00 pm", "9:00 pm", "Tue", "Online · Google Meet"))
        self.assertGreater(first["end"], timezone.now().timestamp() * 1000)
        self.assertNotContains(self.client.get("/"), "app-widget-data")  # only the phone app gets it
        self.client.logout()
        login = self.client.get("/login/", **app)
        self.assertContains(login, '{"v": 1, "signedOut": true}')  # signing out clears the widget


class AdminEventsTests(ChurchTestCase):
    def test_the_office_links_the_website_and_events_follow(self):
        from unittest import mock

        from core.models import ChurchProfile
        from core.permissions import SECRETARY
        from members import website_events
        from members.models import Event

        self.client.force_login(self.users[SECRETARY])
        with mock.patch.object(website_events, "fetch", fake_website(SITE)):
            page = self.client.post(reverse("members:event_list"), {"events_page": "https://church.example/events.html"}, follow=True)
        self.assertContains(page, "Synced with the website: 2 events on the website, 2 added.")
        self.assertContains(page, "Tuesday Prayers")
        self.assertEqual(ChurchProfile.get().events_page, "https://church.example/events.html")
        # A website event: only whether members see it is changed here.
        tuesday = Event.objects.get(source_key="tuesday-prayers")
        self.assertNotContains(self.client.get(reverse("members:event_edit", args=[tuesday.pk])), 'name="title"')
        self.client.post(reverse("members:event_edit", args=[tuesday.pk]), {"title": "Hacked"})
        tuesday.refresh_from_db()
        self.assertEqual((tuesday.title, tuesday.is_published), ("Tuesday Prayers", False))
        # A bad address is explained.
        with mock.patch.object(website_events, "fetch", fake_website({})):
            page = self.client.post(reverse("members:event_list"), {"sync": ""}, follow=True)
        self.assertContains(page, "Couldn&#x27;t read the events from the website: The website answered with error 404")
        # Removing the page removes its events.
        self.client.post(reverse("members:event_list"), {"events_page": ""})
        self.assertFalse(Event.objects.exists())

    def test_adding_an_event_by_hand(self):
        from core.permissions import MEDIA_TEAM
        from members.models import Event

        self.client.force_login(self.users[MEDIA_TEAM])
        data = {"title": "Youth Night", "repeat": "weekly", "start_time": "18:00", "is_online": "on", "is_published": "on"}
        page = self.client.post(reverse("members:event_create"), data)
        self.assertContains(page, "Choose the day it happens each week.")
        self.assertContains(page, "Add the link people use to join.")
        self.client.post(reverse("members:event_create"), {**data, "weekday": "4", "join_url": "https://zoom.us/j/123"})
        event = Event.objects.get(title="Youth Night")
        self.assertEqual((event.day_label, event.join_label), ("Every Friday", "Join on Zoom"))
        self.client.force_login(self.treasurer)
        self.assertEqual(self.client.get(reverse("members:event_list")).status_code, 403)

    def test_monthly_and_multi_day_events_and_the_dashboard(self):
        from core.permissions import SECRETARY
        from members.models import Event

        self.client.force_login(self.users[SECRETARY])
        base = {"start_time": "09:30", "end_time": "12:30", "is_published": "on"}
        page = self.client.post(reverse("members:event_create"), {**base, "title": "Communion", "repeat": "monthly", "weekday": "6"})
        self.assertContains(page, "Choose which week of the month")
        self.client.post(reverse("members:event_create"), {**base, "title": "Communion", "repeat": "monthly", "weekday": "6",
                                                          "week_of_month": "1", "date": "2027-01-01"})
        communion = Event.objects.get(title="Communion")
        self.assertEqual((communion.day_label, communion.date), ("First Sunday of every month", None))  # a stray date is dropped
        first = date.today() + timedelta(days=10)
        page = self.client.post(reverse("members:event_create"), {**base, "title": "Conference", "repeat": "once",
                                                                 "date": first.isoformat(), "end_date": (first - timedelta(days=1)).isoformat()})
        self.assertContains(page, "The last day can&#x27;t be before the first day.")
        self.client.post(reverse("members:event_create"), {**base, "title": "Conference", "repeat": "once", "weekday": "2",
                                                          "date": first.isoformat(), "end_date": (first + timedelta(days=2)).isoformat()})
        conference = Event.objects.get(title="Conference")
        self.assertEqual((conference.repeat_label, conference.weekday), ("3 days", None))
        dashboard = self.client.get(reverse("dashboard"))
        self.assertContains(dashboard, "Coming up")
        self.assertContains(dashboard, f'href="{reverse("members:event_create")}"')
        self.assertContains(dashboard, "Communion")
        self.assertContains(dashboard, "Conference")


def png_poster(size=(2400, 3600)):
    import io

    from PIL import Image

    image = Image.new("RGBA", size, (30, 60, 180, 255))
    image.paste((240, 200, 80, 0), (0, 0, size[0] // 2, size[1] // 10))  # a transparent corner
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


class EventPosterTests(ChurchTestCase):
    """The office adds a poster to an event; members see it in the app."""

    def setUp(self):
        import shutil
        import tempfile
        from datetime import time

        from members.models import Event

        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, ignore_errors=True)
        self.event = Event.objects.create(title="Thursday Bible Study", weekday=3, start_time=time(20), end_time=time(21))
        self.form = {"title": "Thursday Bible Study", "repeat": "weekly", "weekday": "3", "start_time": "20:00",
                     "end_time": "21:00", "is_published": "on"}

    def upload(self, data=None, name="poster.png", **extra):
        from django.core.files.uploadedfile import SimpleUploadedFile

        return self.client.post(reverse("members:event_edit", args=[self.event.pk]), {
            **self.form, **extra, "poster": SimpleUploadedFile(name, data or png_poster(), content_type="image/png"),
        }, follow=True)

    def test_adding_replacing_and_removing_a_poster(self):
        import io
        import os

        from PIL import Image

        from core.permissions import SECRETARY

        self.client.force_login(self.users[SECRETARY])
        with override_settings(MEDIA_ROOT=self.media):
            self.assertContains(self.upload(), "Event saved.")
            self.event.refresh_from_db()
            first = self.event.poster.name
            self.assertTrue(first.startswith("posters/church_test/") and first.endswith(".jpg"))
            response = self.client.get(reverse("members:event_poster", args=[self.event.pk]))
            self.assertEqual(response["Content-Type"], "image/jpeg")
            poster = Image.open(io.BytesIO(b"".join(response.streaming_content)))
            self.assertEqual(poster.size, (1067, 1600))  # whole, not cropped, at most 1600 pixels tall
            self.assertContains(self.client.get(reverse("members:event_edit", args=[self.event.pk])), "Remove the poster")
            # A new poster replaces the old file.
            self.upload(png_poster((800, 1200)))
            self.event.refresh_from_db()
            self.assertNotEqual(self.event.poster.name, first)
            self.assertFalse(os.path.exists(os.path.join(self.media, first)))
            # Removing it.
            second = self.event.poster.name
            self.client.post(reverse("members:event_edit", args=[self.event.pk]), {**self.form, "remove_poster": "on"})
            self.event.refresh_from_db()
            self.assertFalse(self.event.poster)
            self.assertFalse(os.path.exists(os.path.join(self.media, second)))
            # Not a picture.
            page = self.upload(b"%PDF-1.4 not a picture", name="poster.pdf")
            self.assertContains(page, "That file isn&#x27;t a picture we can read.")
            self.client.force_login(self.treasurer)
            self.assertEqual(self.client.get(reverse("members:event_poster", args=[self.event.pk])).status_code, 403)

    def test_website_events_can_have_a_poster_too(self):
        from unittest import mock

        from core.permissions import MEDIA_TEAM
        from members import website_events
        from members.models import Event

        with mock.patch.object(website_events, "fetch", fake_website(SITE)):
            website_events.sync("https://church.example/events.html")
        tuesday = Event.objects.get(source_key="tuesday-prayers")
        self.client.force_login(self.users[MEDIA_TEAM])
        with override_settings(MEDIA_ROOT=self.media):
            from django.core.files.uploadedfile import SimpleUploadedFile

            self.client.post(reverse("members:event_edit", args=[tuesday.pk]), {
                "is_published": "on", "poster": SimpleUploadedFile("p.png", png_poster((600, 900)), content_type="image/png"),
            })
            tuesday.refresh_from_db()
            self.assertTrue(tuesday.poster)
            with mock.patch.object(website_events, "fetch", fake_website(SITE)):
                website_events.sync("https://church.example/events.html")
            tuesday.refresh_from_db()
            self.assertTrue(tuesday.poster)  # the website's next sync keeps it

    @override_settings(ROOT_URLCONF="config.urls_portal", LOGIN_REDIRECT_URL="portal:home")
    def test_members_see_the_poster(self):
        from django.core.files.base import ContentFile

        from core.models import AccountProfile
        from members.models import Event

        member = make_member("Achieng", "Odhiambo")
        user = services.set_portal_account(member, "achieng", "a-good-pass-123")
        AccountProfile.password_set_by_someone_else(user, False)
        self.client.force_login(user)
        with override_settings(MEDIA_ROOT=self.media):
            self.event.poster.save("p.jpg", ContentFile(b"\xff\xd8\xff\xe0 a jpeg"), save=True)
            url = f"/events/{self.event.pk}/poster/?v={self.event.poster_version}"
            self.assertContains(self.client.get("/events/"), f'data-poster-open="{url}"')
            self.assertContains(self.client.get("/"), f'src="{url}"')  # on "Up next" too
            response = self.client.get(f"/events/{self.event.pk}/poster/")
            self.assertEqual((response.status_code, response["Content-Type"]), (200, "image/jpeg"))
            self.assertIn("private", response["Cache-Control"])
            Event.objects.filter(pk=self.event.pk).update(is_published=False)
            self.assertEqual(self.client.get(f"/events/{self.event.pk}/poster/").status_code, 404)

    @override_settings(ROOT_URLCONF="config.urls_portal", LOGIN_REDIRECT_URL="portal:home")
    def test_the_phone_widget_gets_a_small_poster_through_its_own_link(self):
        import io
        import json

        from django.core.files.base import ContentFile
        from PIL import Image

        from core.models import AccountProfile
        from core.photos import process_poster
        from members.models import Event

        member = make_member("Achieng", "Odhiambo")
        user = services.set_portal_account(member, "achieng", "a-good-pass-123")
        AccountProfile.password_set_by_someone_else(user, False)
        self.client.force_login(user)
        with override_settings(MEDIA_ROOT=self.media):
            self.event.poster.save("p.jpg", process_poster(io.BytesIO(png_poster())), save=True)
            page = self.client.get("/", HTTP_USER_AGENT="Mozilla/5.0 EcclesiaApp/1.0 (Connect)")
            data = json.loads(re.search(r'<script id="app-widget-data" type="application/json">(.*?)</script>', page.content.decode(), re.S).group(1))
            poster = data["events"][0]["poster"]
            self.assertTrue(poster.startswith("http://testserver/events/poster/") and poster.endswith(".jpg"))
            self.client.logout()  # the widget isn't signed in
            response = self.client.get(poster.replace("http://testserver", ""))
            self.assertEqual((response.status_code, response["Content-Type"]), (200, "image/jpeg"))
            self.assertEqual(Image.open(io.BytesIO(response.content)).size, (400, 600))  # the small copy
            self.assertEqual(self.client.get("/events/poster/not-a-real-link.jpg").status_code, 404)
            # A new poster: the old link stops working.
            old = poster.replace("http://testserver", "")
            self.event.poster.save("q.jpg", process_poster(io.BytesIO(png_poster((900, 1200)))), save=True)
            self.assertEqual(self.client.get(old).status_code, 404)
            # Hidden events' posters aren't shown either.
            from portal.widget import poster_token

            self.event.refresh_from_db()
            current = f"/events/poster/{poster_token(self.event)}.jpg"
            self.assertEqual(self.client.get(current).status_code, 200)
            Event.objects.filter(pk=self.event.pk).update(is_published=False)
            self.assertEqual(self.client.get(current).status_code, 404)



class SermonVideoLinkTests(ChurchTestCase):
    """Sermon videos are added as links; the video file upload is hidden unless the server turns it on."""

    def test_the_video_upload_box_is_hidden(self):
        from core.permissions import MEDIA_TEAM

        self.client.force_login(self.users[MEDIA_TEAM])
        page = self.client.get(reverse("members:sermon_create"))
        self.assertNotContains(page, 'name="video_file"')
        self.assertContains(page, 'name="video_url"')
        self.assertContains(page, "Share → Copy link")
        self.client.post(reverse("members:sermon_create"), {
            "title": "Walking in faith", "preacher": "Pastor Ken", "date": "2026-12-13",
            "video_url": "https://youtu.be/dQw4w9WgXcQ", "is_published": "on",
            "video_file": ContentFile(b"not allowed", name="service.mp4"),
        })
        sermon = Sermon.objects.get(title="Walking in faith")
        self.assertEqual((sermon.youtube_id, bool(sermon.video_file)), ("dQw4w9WgXcQ", False))
        with override_settings(SERMON_VIDEO_UPLOADS=True):
            self.assertContains(self.client.get(reverse("members:sermon_create")), 'name="video_file"')
        # A sermon that already has an uploaded video keeps the box, to change or remove it.
        Sermon.objects.filter(pk=sermon.pk).update(video_file="sermons/video/2026/old.mp4")
        self.assertContains(self.client.get(reverse("members:sermon_edit", args=[sermon.pk])), 'name="video_file"')
