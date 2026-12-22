"""API dependencies."""
from typing import Generator
from fastapi import Depends
from supabase import Client
from app.core.supabase import get_supabase
from app.core.security import AuthUser, get_current_user


def get_db() -> Generator[Client, None, None]:
    """Get database connection."""
    db = get_supabase()
    try:
        yield db
    finally:
        pass


def get_user(current_user: AuthUser = Depends(get_current_user)) -> AuthUser:
    """Get current authenticated user."""
    return current_user
