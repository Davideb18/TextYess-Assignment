"""URL normalization and anti-SSRF guard for outbound brand website fetches."""

from __future__ import annotations

import ipaddress
import socket
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

BLOCKED_HOSTS = {"localhost", "localhost.localdomain", "ip6-localhost", "ip6-loopback"}
TRACKING_QUERY_PREFIXES = ("utm_", "hsa_", "gad_", "mc_")
TRACKING_QUERY_KEYS = {
    "gclid",
    "gbraid",
    "wbraid",
    "fbclid",
    "msclkid",
    "yclid",
    "ttclid",
    "_ga",
    "_gl",
}


def strip_tracking_params(url: str) -> str:
    """Remove ad-click tracking query parameters while preserving functional query strings."""
    parsed = urlparse(url)
    if not parsed.query:
        return url
    kept = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=True)
        if k.lower() not in TRACKING_QUERY_KEYS
        and not any(k.lower().startswith(p) for p in TRACKING_QUERY_PREFIXES)
    ]
    return urlunparse(parsed._replace(query=urlencode(kept, doseq=True)))


class UnsafeURLError(ValueError):
    """Raised when a user-supplied URL fails validation or resolves to a private network."""


def _is_forbidden_ip(ip_str: str) -> bool:
    ip = ipaddress.ip_address(ip_str)
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def validate_and_normalize_url(raw_url: str, *, resolve_dns: bool = True) -> str:
    """Validate and normalize a public HTTP(S) URL, blocking SSRF targets."""
    cleaned = (raw_url or "").strip()
    if not cleaned:
        raise UnsafeURLError("Website URL is required.")

    if "://" not in cleaned:
        cleaned = f"https://{cleaned}"

    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise UnsafeURLError(f"Unsupported URL scheme '{parsed.scheme}'. Only http and https are allowed.")

    hostname = (parsed.hostname or "").strip().lower()
    if not hostname or "." not in hostname or hostname in BLOCKED_HOSTS:
        raise UnsafeURLError(f"Invalid or local hostname '{hostname}'. Provide a public website URL.")

    # Direct IP literal check (parse separately so UnsafeURLError is never caught by ValueError)
    parsed_ip = None
    try:
        parsed_ip = ipaddress.ip_address(hostname)
    except ValueError:
        parsed_ip = None

    if parsed_ip is not None and _is_forbidden_ip(str(parsed_ip)):
        raise UnsafeURLError("Private, loopback, or link-local IP addresses are not allowed.")

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(hostname, parsed.port or (443 if parsed.scheme == "https" else 80), type=socket.SOCK_STREAM)
        except socket.gaierror as exc:
            raise UnsafeURLError(f"Could not resolve hostname '{hostname}'. Check the URL and try again.") from exc

        for info in infos:
            ip_addr = info[4][0]
            if _is_forbidden_ip(ip_addr):
                raise UnsafeURLError(
                    f"Hostname '{hostname}' resolves to a non-public IP address and is blocked."
                )

    return strip_tracking_params(cleaned)
