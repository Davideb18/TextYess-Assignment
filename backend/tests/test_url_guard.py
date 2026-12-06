import pytest

from app.services.url_guard import UnsafeURLError, validate_and_normalize_url


def test_normalizes_missing_scheme() -> None:
    url = validate_and_normalize_url("example.com/shop", resolve_dns=False)
    assert url == "https://example.com/shop"


@pytest.mark.parametrize(
    "bad_url",
    [
        "",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "ftp://example.com",
        "http://localhost:8000",
        "http://127.0.0.1/admin",
        "http://10.0.0.5/",
        "http://192.168.1.10/",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/",
    ],
)
def test_blocks_unsafe_or_ssrf_urls(bad_url: str) -> None:
    with pytest.raises(UnsafeURLError):
        validate_and_normalize_url(bad_url, resolve_dns=False)
