"""
What the phone app's home-screen widget shows: the church's coming gatherings.

The members app hands this to the phone app on every page (see portal/base.html). The widget then
works out what is on now and next by itself, so it stays right for weeks without the app being
opened. Times are given as instants (milliseconds) plus the church's own clock labels.
"""

from datetime import timedelta

from django.core import signing
from django.urls import reverse
from django.utils import timezone

from core.models import ChurchProfile
from members.models import Event, clock

DAYS_AHEAD = 28
MAX_ITEMS = 40
POSTER_SALT = "portal.widget-poster"
POSTER_SIDE = 600  # the widgets' copy: small enough for a home screen, sharp enough to read


def poster_token(event):
    """Names one poster of one event: a new poster gets a new link, and the old link stops working."""
    return signing.dumps([event.pk, event.poster_version], salt=POSTER_SALT)


def poster_from_token(token):
    """(event pk, poster version), or None for a link that isn't one of ours."""
    try:
        pk, version = signing.loads(token, salt=POSTER_SALT)
        return int(pk), str(version)
    except (signing.BadSignature, TypeError, ValueError):
        return None


def _ms(dt):
    return int(dt.timestamp() * 1000)


def widget_data(request):
    """The widget's data for a signed-in member, or a 'signed out' note."""
    member = getattr(request.user, "member_profile", None) if request.user.is_authenticated else None
    if member is None or not member.is_current:
        return {"v": 1, "signedOut": True}
    now = timezone.now()
    horizon = now + timedelta(days=DAYS_AHEAD)
    items = []
    for event in Event.objects.filter(is_published=True):
        # The widget opens this without the app's sign-in, so the link itself is the permission.
        poster = request.build_absolute_uri(reverse("portal:event_widget_poster", args=[poster_token(event)])) if event.poster else ""
        occ = event.occurrence(now)
        while occ and occ[0] < horizon:
            start, end = occ
            local = timezone.localtime(start)
            items.append({
                "title": event.title,
                "start": _ms(start),
                "end": _ms(end),
                "at": clock(local.time()),
                "until": event.until_text(start, end),
                "day": f"{local:%a}",
                "date": f"{local.day} {local:%b}",
                "where": f"Online · {event.online_label}" if event.is_online else event.location,
                "online": event.is_online,
                "poster": poster,
            })
            if event.repeat == Event.ONCE:
                break
            occ = event.occurrence(end)
    items.sort(key=lambda item: item["start"])
    return {
        "v": 1,
        "church": ChurchProfile.cached().name,
        "url": request.build_absolute_uri(reverse("portal:events")),
        "events": items[:MAX_ITEMS],
    }
