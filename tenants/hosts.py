"""
Churches' own web addresses (the Domain table) as allowed hosts.

Django only answers requests for the addresses in ALLOWED_HOSTS. A church's own address
is added in the platform console while the server runs, so ALLOWED_HOSTS is wrapped in
ChurchHosts: the fixed addresses from the settings, plus the own addresses of this app
(the members app answers members addresses, the admin app office addresses). The list
is read from the database at most every HOSTS_TTL seconds per worker; adding or removing
an address in the console refreshes it at once in that worker.
"""

import ipaddress
import re
import time

from django.conf import settings

HOSTS_TTL = 30
HOSTNAME_RE = re.compile(r"^(?=.{4,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$")
# Free address services the server itself uses: never a church's own address.
NOT_OWN_SUFFIXES = (".sslip.io", ".nip.io", ".onrender.com", ".localhost")

_cache = {}


def current_app():
    """'members' in Ecclesia Connect, 'admin' in Ecclesia Admin."""
    return "members" if settings.APP_NAME.endswith("Connect") else "admin"


def normalize(value):
    """members.yourchurch.org from whatever was typed: https://Members.YourChurch.org/ -> members.yourchurch.org."""
    value = (value or "").strip().lower()
    value = re.sub(r"^[a-z]+://", "", value)
    value = value.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    value = value.rsplit("@", 1)[-1]
    if value.count(":") == 1:
        value = value.split(":", 1)[0]
    return value.rstrip(".")


def problem_with(domain):
    """Why this can't be a church's own address, or None if it can."""
    try:
        ipaddress.ip_address(domain)
        return "Enter a web address such as members.yourchurch.org, not an IP address."
    except ValueError:
        pass
    if not HOSTNAME_RE.match(domain):
        return "Enter a web address such as members.yourchurch.org."
    if domain.endswith(NOT_OWN_SUFFIXES):
        return "That's a free address the server uses, not the church's own. Enter an address on the church's domain."
    fixed = {h.lstrip(".").lower() for h in getattr(settings.ALLOWED_HOSTS, "fixed", settings.ALLOWED_HOSTS)}
    if domain in fixed:
        return "That's one of this server's main addresses. Enter an address on the church's domain."
    return None


def own_hosts(app=None):
    """The own addresses served by this app, from a short-lived per-worker cache."""
    app = app or current_app()
    now = time.monotonic()
    entry = _cache.get(app)
    if entry and now - entry[0] < HOSTS_TTL:
        return entry[1]
    try:
        from .models import Domain

        hosts = frozenset(Domain.objects.filter(app=app).values_list("domain", flat=True))
    except Exception:  # noqa: BLE001 - database not ready (first start, migrations, checks): fixed hosts only
        hosts = entry[1] if entry else frozenset()
    _cache[app] = (now, hosts)
    return hosts


def refresh():
    _cache.clear()


class ChurchHosts(list):
    """ALLOWED_HOSTS that also accepts the churches' own addresses for this app."""

    def __init__(self, fixed):
        super().__init__(fixed)
        self.fixed = list(fixed)

    def __iter__(self):
        yield from super().__iter__()
        if "*" not in self.fixed:
            yield from sorted(own_hosts())


def install():
    if not isinstance(settings.ALLOWED_HOSTS, ChurchHosts):
        settings.ALLOWED_HOSTS = ChurchHosts(settings.ALLOWED_HOSTS)
