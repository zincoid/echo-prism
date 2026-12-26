"""SSRF protection validating URL schemes, host allowlists, and non-private IP addresses."""

import ipaddress
import socket
from urllib.parse import urlparse

from app.domain.errors import ValidationFailedError


def _assert_global_ip(ip_text: str, host: str) -> None:
    addr = ipaddress.ip_address(ip_text)
    if not addr.is_global:
        raise ValidationFailedError(
            f"Blocked non-public address '{ip_text}' resolved for host '{host}'"
        )


def _host_matches_allowlist(host: str, allowed_hosts: set[str]) -> bool:
    normalized = host.lower().rstrip(".")
    for allowed in allowed_hosts:
        target = allowed.lower().rstrip(".")
        if normalized == target or normalized.endswith(f".{target}"):
            return True
    return False


def validate_safe_url(
    raw_url: str,
    *,
    allowed_hosts: set[str],
    resolve_dns: bool = True,
) -> str:
    """Validate URL scheme, credentials, host allowlist, and global IP safety."""
    candidate = raw_url.strip()
    parsed = urlparse(candidate)
    if parsed.scheme not in {"http", "https"}:
        raise ValidationFailedError("URL must use http or https scheme")
    if parsed.username or parsed.password:
        raise ValidationFailedError("URLs containing embedded credentials are not allowed")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValidationFailedError("URL is missing a valid hostname")

    try:
        literal_ip = ipaddress.ip_address(host)
    except ValueError:
        literal_ip = None

    if literal_ip is not None:
        _assert_global_ip(str(literal_ip), host)

    if not _host_matches_allowlist(host, allowed_hosts):
        allowed_list = ", ".join(sorted(allowed_hosts))
        raise ValidationFailedError(f"Host '{host}' is not in allowed domains ({allowed_list})")

    if resolve_dns and literal_ip is None:
        try:
            infos = socket.getaddrinfo(host, parsed.port or 443, proto=socket.IPPROTO_TCP)
        except socket.gaierror as exc:
            raise ValidationFailedError(f"Unable to resolve hostname '{host}'") from exc
        for info in infos:
            ip_str = str(info[4][0])
            _assert_global_ip(ip_str, host)

    return candidate
