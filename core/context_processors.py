from django.conf import settings

from .models import ChurchProfile
from .permissions import capabilities_for, user_roles
from .utils import PERIOD_CHOICES


def brand():
    return {
        "product_name": settings.PRODUCT_NAME,
        "app_name": settings.APP_NAME,
        "app_tagline": settings.APP_TAGLINE,
        "vendor_name": settings.VENDOR_NAME,
    }


def my_photo_url(user):
    """The signed-in person's own photo (members app: their member record; office app: their login)."""
    from django.urls import reverse

    from .photos import version

    if settings.APP_NAME.endswith("Connect"):
        member = getattr(user, "member_profile", None)
        photo = member.photo if member else None
        name = "portal:my_photo"
    else:
        from .models import AccountProfile

        account = AccountProfile.objects.filter(user=user).only("photo").first()
        photo = account.photo if account else None
        name = "my_photo"
    return f"{reverse(name)}?v={version(photo)}" if photo else ""


def church(request):
    from django.db import connection

    user = getattr(request, "user", None)
    # The Android, iOS and desktop apps add "EcclesiaApp" to their user agent.
    native_app = "EcclesiaApp" in request.META.get("HTTP_USER_AGENT", "")
    from tenants.middleware import PasswordChangeRequiredMiddleware

    must_change = bool(user and user.is_authenticated and PasswordChangeRequiredMiddleware.must_change(user))
    if getattr(connection, "schema_name", "public") == "public":
        return {"brand": brand(), "native_app": native_app, "demo_mode": settings.DEMO_MODE, "on_platform": True,
                "must_change_password": must_change}
    tenant = getattr(request, "church", None)
    announcements = []
    if tenant is not None:
        from tenants.services import current_announcements

        announcements = current_announcements(tenant, members_app=settings.APP_NAME.endswith("Connect"))
    profile = ChurchProfile.cached()
    church_icons = None
    if profile.logo:
        from .appicons import icon_url

        church_icons = {"favicon": icon_url("any", 32, profile), "apple": icon_url("apple", 180, profile)}
    if not user or not user.is_authenticated:
        return {"church": profile, "brand": brand(), "native_app": native_app, "demo_mode": settings.DEMO_MODE,
                "tenant": tenant, "announcements": announcements, "church_icons": church_icons}
    return {
        "my_photo_url": my_photo_url(user),
        "church_icons": church_icons,
        "brand": brand(),
        "native_app": native_app,
        "demo_mode": settings.DEMO_MODE,
        "media_is_temporary": settings.MEDIA_IS_TEMPORARY,
        "church": profile,
        "caps": capabilities_for(user),
        "my_roles": sorted(user_roles(user)) or (["Superuser"] if user.is_superuser else []),
        "period_choices": PERIOD_CHOICES,
        "tenant": tenant,
        "must_change_password": must_change,
        "announcements": announcements,
    }
