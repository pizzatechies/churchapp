"""
Keeps a church's events the same as the events page of its website.

Church websites made by Pizza Technologies mark each gathering on their events page like this:

    <article id="sunday-service" data-event data-title="Sunday Service" data-day="0"
             data-start="09:30" data-end="12:30" data-desc="One sentence about it." [data-online]>
      <p>A longer description.</p>
      <ol class="timeline"><li><span class="t">10:00 am</span><div><strong>Worship</strong><span>A note</span></div></li></ol>
      <ul class="checklist"><li>What to expect, one point per item</li></ul>
    </article>

data-day counts from Sunday (0) to Saturday (6); times are 24-hour. The Google Meet link of online
gatherings, the map link and the address come from the site's js/site-config.js (meetUrl, mapLinkUrl,
address). Events found on the page are added or updated; those taken off it are removed. Events added
in the admin app are never touched. Whether an event is shown to members is kept as the office set it.
"""

import ipaddress
import re
import socket
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import time
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

from django.core.cache import cache
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from .models import Event

MAX_BYTES = 2 * 1024 * 1024
TIMEOUT = 10
USER_AGENT = "Ecclesia/1.0 (church events; +https://pizzatechnologies.co.ke)"
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class SyncError(Exception):
    """Something the office can fix, in words they understand."""


# ---------------------------------------------------------------- fetching
def check_url(url):
    """Only public websites: never this server, its network or the cloud's internal addresses."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise SyncError("Use the page's full address, starting with https://")
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError, OSError):
        raise SyncError(f"Couldn't find the website {parts.hostname}. Check the address.") from None
    for info in infos:
        if not ipaddress.ip_address(info[4][0].split("%")[0]).is_global:
            raise SyncError("That address isn't a public website.")


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url):
    """The text of a public web page (at most 2 MB)."""
    check_url(url)
    opener = urllib.request.build_opener(_CheckedRedirects)
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,*/*"})
    try:
        with opener.open(request, timeout=TIMEOUT) as response:
            body = response.read(MAX_BYTES + 1)
            charset = response.headers.get_content_charset() or "utf-8"
    except urllib.error.HTTPError as e:
        raise SyncError(f"The website answered with error {e.code} for that page.") from None
    except (urllib.error.URLError, TimeoutError, OSError):
        raise SyncError("Couldn't reach the website. Check the address, or try again later.") from None
    if len(body) > MAX_BYTES:
        raise SyncError("That page is too big to be an events page.")
    return body.decode(charset, errors="replace")


# ---------------------------------------------------------------- reading the page
class Node:
    def __init__(self, tag, attrs, parent=None):
        self.tag, self.attrs, self.parent, self.children = tag, attrs, parent, []

    @property
    def classes(self):
        return (self.attrs.get("class") or "").split()

    def text(self):
        parts = []
        for child in self.children:
            parts.append(child if isinstance(child, str) else " " + child.text() + " ")
        return re.sub(r"\s+", " ", "".join(parts)).strip()

    def iter(self):
        for child in self.children:
            if isinstance(child, Node):
                yield child
                yield from child.iter()

    def find_all(self, tag=None, cls=None, attr=None):
        return [n for n in self.iter() if (tag is None or n.tag == tag) and (cls is None or cls in n.classes)
                and (attr is None or attr in n.attrs)]

    def find(self, tag=None, cls=None, attr=None):
        found = self.find_all(tag, cls, attr)
        return found[0] if found else None

    def inside(self, attr):
        node = self.parent
        while node is not None:
            if attr in node.attrs:
                return True
            node = node.parent
        return False


class _TreeBuilder(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#root", {})
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag, {k: (v if v is not None else "") for k, v in attrs}, self.stack[-1])
        self.stack[-1].children.append(node)
        if tag not in VOID:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        self.stack[-1].children.append(Node(tag, {k: (v if v is not None else "") for k, v in attrs}, self.stack[-1]))

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if self.stack[-1].tag not in ("script", "style"):
            self.stack[-1].children.append(data)


def parse_html(text):
    builder = _TreeBuilder()
    builder.feed(text)
    builder.close()
    return builder.root


def _time(value):
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", value or "")
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return time(int(m.group(1)), int(m.group(2)))


def site_config(text):
    """meetUrl, mapLinkUrl and address from a site-config.js."""
    config = {}
    for key in ("meetUrl", "mapLinkUrl", "address"):
        m = re.search(r'\b%s\s*:\s*(["\'])(.*?)(?<!\\)\1' % key, text)
        config[key] = m.group(2).strip() if m else ""
    for key in ("meetUrl", "mapLinkUrl"):
        if not config[key].startswith("https://"):
            config[key] = ""
    return config


def config_script_url(root, page_url):
    for script in root.find_all("script"):
        src = script.attrs.get("src", "")
        if "config" in src.lower() and src.lower().split("?")[0].endswith(".js"):
            return urljoin(page_url, src)
    return ""


def parse_events(root, config=None):
    """The events marked on a page, as dicts of Event fields (with source_key)."""
    config = config or {}
    events, seen = [], set()
    for el in root.find_all(attr="data-event"):
        title_el = el.find("h3") or el.find("h2")
        title = (el.attrs.get("data-title") or (title_el.text() if title_el else "")).strip()[:120]
        start, end = _time(el.attrs.get("data-start")), _time(el.attrs.get("data-end"))
        try:
            day = int(el.attrs.get("data-day", ""))
        except ValueError:
            day = -1
        if not title or start is None or not 0 <= day <= 6:
            continue
        key = slugify(el.attrs.get("id") or title)[:120] or f"event-{len(events)}"
        if key in seen:
            continue
        seen.add(key)
        description = next((p.text() for p in el.find_all("p") if not p.inside("data-calendar") and p.text()), "")
        programme = []
        for li in (el.find("ol", cls="timeline") or Node("ol", {})).find_all("li"):
            when = li.find(cls="t")
            name = li.find("strong")
            note = next((s.text() for s in li.find_all("span") if "t" not in s.classes and s.text()), "")
            line = " | ".join(x for x in [when.text() if when else "", name.text() if name else "", note])
            if line.strip(" |"):
                programme.append(line)
        checklist = el.find("ul", cls="checklist")
        online = "data-online" in el.attrs
        events.append({
            "source_key": key,
            "title": title,
            "summary": el.attrs.get("data-desc", "").strip()[:300],
            "description": description if description != el.attrs.get("data-desc", "").strip() else "",
            "repeat": Event.WEEKLY,
            "weekday": (day + 6) % 7,  # the website counts from Sunday; Python from Monday
            "date": None,
            "start_time": start,
            "end_time": end,
            "is_online": online,
            "join_url": config.get("meetUrl", "") if online else "",
            "location": "" if online else config.get("address", "")[:200],
            "map_url": "" if online else config.get("mapLinkUrl", ""),
            "programme": "\n".join(programme),
            "what_to_expect": "\n".join(li.text() for li in checklist.find_all("li")) if checklist else "",
            "is_featured": any("featured" in c for c in el.classes),
        })
    return events


# ---------------------------------------------------------------- keeping them in step
@dataclass
class SyncResult:
    added: int = 0
    updated: int = 0
    removed: int = 0
    found: int = 0

    def __str__(self):
        bits = [f"{self.found} event{'s' if self.found != 1 else ''} on the website"]
        changes = [f"{n} {word}" for n, word in ((self.added, "added"), (self.updated, "updated"), (self.removed, "removed")) if n]
        return ", ".join(bits + changes) + ("." if changes else "; nothing had changed.")


def sync(url):
    """Bring the church's events in line with its website's events page. Raises SyncError."""
    page = fetch(url)
    root = parse_html(page)
    config = {}
    script = config_script_url(root, url)
    if script:
        try:
            config = site_config(fetch(script))
        except SyncError:
            config = {}  # the events still come through, just without the Meet and map links
    found = parse_events(root, config)
    if not found:
        raise SyncError("No events were found on that page. It must be the website's events page (made by Pizza Technologies).")
    result = SyncResult(found=len(found))
    with transaction.atomic():
        existing = {e.source_key: e for e in Event.objects.select_for_update().exclude(source_key="")}
        for position, data in enumerate(found):
            event = existing.pop(data["source_key"], None)
            data["position"] = position
            if event is None:
                Event.objects.create(**data)
                result.added += 1
                continue
            changed = [field for field, value in data.items() if getattr(event, field) != value]
            if changed:
                for field in changed:
                    setattr(event, field, data[field])
                event.save()
                if changed != ["position"]:
                    result.updated += 1
        if existing:
            result.removed = len(existing)
            for event in existing.values():
                if event.poster:
                    event.poster.delete(save=False)
            Event.objects.filter(pk__in=[e.pk for e in existing.values()]).delete()
    return result


def sync_church_events():
    """Sync the current church's events from its website page, recording how it went. Returns (result, error)."""
    from core.models import ChurchProfile

    profile = ChurchProfile.get()
    if not profile.events_page:
        return None, ""
    try:
        result, error = sync(profile.events_page), ""
    except SyncError as e:
        result, error = None, str(e)
    ChurchProfile.objects.filter(pk=1).update(events_synced_at=timezone.now(), events_sync_error=error[:300])
    cache.delete(ChurchProfile.CACHE_KEY)
    return result, error
