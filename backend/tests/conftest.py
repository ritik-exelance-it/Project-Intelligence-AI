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
