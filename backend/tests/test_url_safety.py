"""Unit tests for SSRF URL safety checks."""

import pytest

from app.datasources.url_safety import validate_safe_url
from app.domain.errors import ValidationFailedError

ALLOWED = {"bilibili.com", "b23.tv"}


def test_allows_valid_bilibili_urls_without_dns() -> None:
    url = "https://www.bilibili.com/video/BV1xx411c7mD"
    assert validate_safe_url(url, allowed_hosts=ALLOWED, resolve_dns=False) == url


@pytest.mark.parametrize(
    "unsafe_url",
    [
        "ftp://www.bilibili.com/video/BV1xx411c7mD",
        "http://127.0.0.1:8080/admin",
        "http://169.254.169.254/latest/meta-data/",
        "http://192.168.1.10/video",
        "https://user:pass@www.bilibili.com/video/BV1xx411c7mD",
        "https://evil-bilibili.com/video/BV1xx411c7mD",
    ],
)
def test_blocks_ssrf_and_disallowed_hosts(unsafe_url: str) -> None:
    with pytest.raises(ValidationFailedError):
        validate_safe_url(unsafe_url, allowed_hosts=ALLOWED, resolve_dns=False)
