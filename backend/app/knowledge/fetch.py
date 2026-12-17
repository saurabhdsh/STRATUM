"""SSRF-hardened public URL fetching.

Defenses: http/https only; ports 80/443; credentials-in-URL rejected; every resolved address must be public (blocks private,
loopback, link-local, CGNAT, multicast, reserved, unspecified, cloud metadata); DNS pinning (the validated addresses are
the only ones the socket layer may use for that host during the request -> defeats DNS rebinding); redirects followed
manually (max 3) with re-validation of each hop; content-type allowlist; streamed byte cap; timeouts.
"""
from __future__ import annotations

import ipaddress
import socket
import threading
from contextlib import contextmanager
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from app.core.config import get_settings
from app.core.errors import DomainError

ALLOWED_TYPES = ("text/html", "text/plain", "application/pdf", "application/xhtml+xml")
METADATA_HOSTS = {"metadata.google.internal", "metadata", "instance-data", "169.254.169.254"}
_CGNAT = ipaddress.ip_network("100.64.0.0/10")
_lock = threading.Lock()


class BlockedURL(DomainError):
    def __init__(self, msg: str):
        super().__init__(msg, code="blocked_url", status_code=422)


@dataclass
class Fetched:
    url: str
    final_url: str
    content_type: str
    data: bytes
    status: int


def _ip_allowed(ip: str) -> bool:
    a = ipaddress.ip_address(ip)
    if isinstance(a, ipaddress.IPv6Address) and a.ipv4_mapped:
        a = a.ipv4_mapped
    return not (a.is_private or a.is_loopback or a.is_link_local or a.is_multicast or a.is_reserved or a.is_unspecified
                or (isinstance(a, ipaddress.IPv4Address) and a in _CGNAT) or str(a) in ("169.254.169.254", "fd00:ec2::254"))


def validate_url(url: str, resolver=socket.getaddrinfo) -> tuple[str, int, list]:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise BlockedURL("Only http(s) URLs are allowed")
    if parts.username or parts.password:
        raise BlockedURL("Credentials in URLs are not allowed")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host or host in METADATA_HOSTS or host.endswith(".internal") or host.endswith(".local") or host == "localhost":
        raise BlockedURL("Host is not allowed")
    port = parts.port or (443 if parts.scheme == "https" else 80)
    if port not in (80, 443):
        raise BlockedURL("Only ports 80 and 443 are allowed")
    try:
        infos = resolver(host, port, proto=socket.IPPROTO_TCP)
    except socket.gaierror:
        raise BlockedURL("Host could not be resolved")
    ips = {i[4][0] for i in infos}
    if not ips or not all(_ip_allowed(ip) for ip in ips):
        raise BlockedURL("Host resolves to a non-public address")
    return host, port, infos


@contextmanager
def _pinned_dns(host: str, infos: list):
    original = socket.getaddrinfo

    def pinned(h, *args, **kwargs):
        if str(h).lower().rstrip(".") == host:
            return infos
        return original(h, *args, **kwargs)

    with _lock:
        socket.getaddrinfo = pinned
        try:
            yield
        finally:
            socket.getaddrinfo = original


def fetch_url(url: str, *, resolver=socket.getaddrinfo, transport: httpx.BaseTransport | None = None, max_redirects: int = 3) -> Fetched:
    s = get_settings()
    if not s.allow_url_fetch:
        raise BlockedURL("URL fetching is disabled by configuration")
    current = url
    for _ in range(max_redirects + 1):
        host, _port, infos = validate_url(current, resolver)
        with _pinned_dns(host, infos), httpx.Client(timeout=s.url_fetch_timeout_seconds, follow_redirects=False, transport=transport,
                                                    headers={"User-Agent": "STRATUM-AI-research/0.1"}) as client:
            with client.stream("GET", current) as resp:
                if resp.status_code in (301, 302, 303, 307, 308):
                    loc = resp.headers.get("location")
                    if not loc:
                        raise BlockedURL("Redirect without location")
                    current = urljoin(current, loc)
                    continue
                if resp.status_code >= 400:
                    raise DomainError(f"Fetch failed with HTTP {resp.status_code}", code="fetch_failed", status_code=502)
                ctype = resp.headers.get("content-type", "").split(";")[0].strip().lower()
                if ctype not in ALLOWED_TYPES:
                    raise BlockedURL(f"Content type '{ctype}' is not allowed")
                buf = bytearray()
                for chunk in resp.iter_bytes():
                    buf.extend(chunk)
                    if len(buf) > s.url_fetch_max_bytes:
                        raise BlockedURL("Response exceeds size limit")
                return Fetched(url=url, final_url=current, content_type=ctype, data=bytes(buf), status=resp.status_code)
    raise BlockedURL("Too many redirects")
