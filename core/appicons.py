"""
The church's own app icon: a PNG file uploaded under Church settings → App icon.

When a church uploads its icon, both apps use it on phones
(the web app manifest for Android's "Install app", apple-touch-icon for iPhone's "Add to Home
Screen", and the browser tab icon). The church's own edition of the phone app fetches the same
icons when it's built (apps/mobile/scripts/church-icon.js).

    /app-icon/<variant>-<size>.png

    any         the logo on white, filling most of the square (app icons, browser tabs)
    maskable    the logo on white inside the safe zone that Android may crop to a circle
    apple       like "any", for iPhone's home screen
    foreground  the logo on a transparent square inside the safe zone (Android adaptive icons)

Without a logo the address sends the browser to the standard Ecclesia icon.
"""

import io
import math
from collections import OrderedDict

from django.contrib.auth.decorators import login_not_required
from django.db import connection
from django.http import Http404, HttpResponse, HttpResponseRedirect
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.cache import cache_control

from .models import ChurchProfile

SIZES = {32, 180, 192, 512, 1024}
# How big the logo is drawn: "any" and "apple" fit its longer side into this share of the square;
# "maskable" and "foreground" fit its diagonal into the circle Android may cut the icon to, so no
# corner of the logo is cut off (80% of the icon for maskable, two thirds for adaptive layers).
VARIANTS = {"any": 0.86, "apple": 0.86, "maskable": 0.78, "foreground": 0.64}
ROUND_VARIANTS = {"maskable", "foreground"}
BACKGROUND = (255, 255, 255, 255)


def trim(logo):
    """The logo without empty margins (transparent or white), so it fills the icon."""
    from PIL import Image, ImageChops

    box = logo.getchannel("A").point(lambda a: 255 if a > 8 else 0).getbbox()
    if box:
        logo = logo.crop(box)
    flat = Image.new("RGB", logo.size, (255, 255, 255))
    flat.paste(logo, mask=logo.getchannel("A"))
    ink = ImageChops.difference(flat, Image.new("RGB", logo.size, (255, 255, 255))).convert("L")
    box = ink.point(lambda v: 255 if v > 16 else 0).getbbox()
    return logo.crop(box) if box else logo

_rendered = OrderedDict()
_RENDERED_MAX = 64


def default_icon(variant, size):
    if variant == "apple" or size == 180:
        return static("brand/icons/apple-touch-icon.png")
    if variant == "maskable":
        return static(f"brand/icons/maskable-{192 if size <= 192 else 512}.png")
    return static(f"brand/icons/icon-{192 if size <= 192 else 512}.png")


def render(profile, variant, size):
    """PNG bytes of the church's logo as a square icon (cached per worker)."""
    from PIL import Image, ImageOps

    key = (connection.schema_name, profile.logo.name, variant, size)
    if key in _rendered:
        _rendered.move_to_end(key)
        return _rendered[key]
    with profile.logo.open("rb") as f:
        logo = Image.open(f)
        logo = ImageOps.exif_transpose(logo).convert("RGBA")
    logo = trim(logo)
    room = size * VARIANTS[variant]
    longest = math.hypot(logo.width, logo.height) if variant in ROUND_VARIANTS else max(logo.width, logo.height)
    scale = room / longest
    logo = logo.resize((max(1, round(logo.width * scale)), max(1, round(logo.height * scale))), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0) if variant == "foreground" else BACKGROUND)
    canvas.alpha_composite(logo, ((size - logo.width) // 2, (size - logo.height) // 2))
    if variant != "foreground":
        canvas = canvas.convert("RGB")  # iPhones show transparent icon corners as black
    out = io.BytesIO()
    canvas.save(out, "PNG", optimize=True)
    data = out.getvalue()
    _rendered[key] = data
    while len(_rendered) > _RENDERED_MAX:
        _rendered.popitem(last=False)
    return data


def icon_url(variant, size, profile=None):
    """This church's icon address (with a version, so phones notice a new logo), or the standard one."""
    profile = profile or ChurchProfile.cached()
    if not profile.logo:
        return default_icon(variant, size)
    return f"{reverse('app_icon', args=[variant, size])}?v={profile.icon_version}"


@login_not_required
@cache_control(public=True, max_age=86400)
def app_icon(request, variant, size):
    if variant not in VARIANTS or size not in SIZES:
        raise Http404
    profile = ChurchProfile.cached()
    if not profile.logo:
        return HttpResponseRedirect(default_icon(variant, size))
    try:
        data = render(profile, variant, size)
    except Exception:  # noqa: BLE001 - a missing or unreadable file must not break the page: use the standard icon
        return HttpResponseRedirect(default_icon(variant, size))
    response = HttpResponse(data, content_type="image/png")
    response["X-Ecclesia-Icon"] = "church"
    return response
