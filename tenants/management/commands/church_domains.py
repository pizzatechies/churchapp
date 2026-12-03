"""
Churches' own web addresses: check them, and write the web server's settings for them.

    python manage.py church_domains
        Lists every own address and its status.

    python manage.py church_domains --caddy --server-ip 203.0.113.5 [--active a.org,b.org]
        Checks that each address points to this server (its DNS A record is the server's IP
        and it has no other A or AAAA record), records the result for the platform console,
        and prints a Caddy site block for every address that points here. Caddy then gets
        its HTTPS certificate by itself. --active lists the addresses that already answered
        over HTTPS; deploy/install.sh runs this every few minutes (/usr/local/bin/ecclesia-domains).

Only the Caddy settings go to standard output, so the output can be written straight to
the file Caddy imports.
"""

import socket

from django.core.management.base import BaseCommand
from django.utils import timezone

from tenants.models import Domain

HEADER = "# Churches' own web addresses. Written by Ecclesia (manage.py church_domains): changes here are overwritten.\n"


def addresses_of(host):
    """(IPv4 addresses, IPv6 addresses) the host's DNS records point to."""
    try:
        infos = socket.getaddrinfo(host, 443, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError, OSError):
        return set(), set()
    v4 = {info[4][0] for info in infos if info[0] == socket.AF_INET}
    v6 = {info[4][0] for info in infos if info[0] == socket.AF_INET6}
    return v4, v6


def check(domain, server_ip):
    """(points here?, note) for the console."""
    v4, v6 = addresses_of(domain.domain)
    if not v4 and not v6:
        return False, "No DNS record found yet."
    if server_ip:
        others = sorted(v4 - {server_ip})
        if server_ip not in v4:
            return False, f"Points to {', '.join(sorted(v4 | v6))}, not {server_ip}."
        if others:
            return False, f"Also points to {', '.join(others)}: remove that A record."
    if v6:
        return False, "Has an IPv6 (AAAA) record: remove it, or HTTPS can't be set up."
    return True, ""


class Command(BaseCommand):
    help = "Check churches' own web addresses and print the Caddy settings for those that point here."

    def add_arguments(self, parser):
        parser.add_argument("--caddy", action="store_true", help="Check the addresses and print Caddy site blocks.")
        parser.add_argument("--server-ip", default="", help="This server's public IPv4 address.")
        parser.add_argument("--active", default="", help="Comma-separated addresses that already answer over HTTPS.")
        parser.add_argument("--admin-port", type=int, default=8000)
        parser.add_argument("--members-port", type=int, default=8001)

    def handle(self, *args, **opts):
        domains = list(Domain.objects.select_related("tenant").order_by("domain"))
        if not opts["caddy"]:
            for d in domains:
                self.stdout.write(f"{d.domain}\t{d.app}\t{d.get_status_display()}\t{d.tenant.slug}\t{d.status_note}")
            if not domains:
                self.stdout.write("No own web addresses yet.")
            return

        from django.conf import settings

        server_ip = (opts["server_ip"] or settings.SERVER_IP).strip()
        active = {a.strip().lower() for a in opts["active"].split(",") if a.strip()}
        ports = {Domain.ADMIN: opts["admin_port"], Domain.MEMBERS: opts["members_port"]}
        now = timezone.now()
        blocks = []
        for d in domains:
            points_here, note = check(d, server_ip)
            if points_here:
                status = Domain.ACTIVE if d.domain in active else Domain.STARTING
                if status == Domain.STARTING:
                    note = "Points here. The certificate usually takes a minute or two."
                blocks.append(f"{d.domain} {{\n\tencode gzip\n\treverse_proxy 127.0.0.1:{ports[d.app]}\n}}\n")
            else:
                status = Domain.WAITING_DNS
            Domain.objects.filter(pk=d.pk).update(status=status, status_note=note[:200], checked_at=now)
            self.stderr.write(f"{d.domain}: {status} {note}".rstrip())
        self.stdout.write(HEADER + "\n".join(blocks), ending="")
