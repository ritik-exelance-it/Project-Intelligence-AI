import pytest

from app.core.local_test_guard import require_local_supabase_url


@pytest.mark.parametrize(
    "url",
    [
        "http://localhost:54321",
        "http://127.0.0.1:54321",
        "http://[::1]:54321",
    ],
)
def test_local_supabase_urls_are_allowed(url: str) -> None:
    require_local_supabase_url(url)


@pytest.mark.parametrize(
    "url",
    [
        "https://example.supabase.co",
        "https://127.0.0.1.example.test",
        "not-a-url",
    ],
)
def test_non_local_supabase_urls_are_rejected(url: str) -> None:
    with pytest.raises(ValueError, match="Refusing test run"):
        require_local_supabase_url(url)
