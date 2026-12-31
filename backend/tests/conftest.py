"""Prevent the test suite from targeting a hosted Supabase project."""
import os

import pytest

from app.core.config import settings
from app.core.local_test_guard import require_local_supabase_url


def pytest_sessionstart(session: pytest.Session) -> None:
    try:
        require_local_supabase_url(settings.SUPABASE_URL)
        database_url = os.getenv("LOCAL_SUPABASE_DB_URL")
        if database_url:
            require_local_supabase_url(database_url, "LOCAL_SUPABASE_DB_URL")
    except ValueError as error:
        pytest.exit(str(error), returncode=4)


@pytest.fixture(autouse=True)
def _reranking_off(monkeypatch: pytest.MonkeyPatch) -> None:
    """A developer's .env must not switch the real model on during tests."""
    monkeypatch.setattr(settings, "RERANK_ENABLED", False)
