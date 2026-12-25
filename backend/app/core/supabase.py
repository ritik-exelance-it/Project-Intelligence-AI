"""Supabase client configuration."""
from typing import Optional

from supabase import create_client, Client
from app.core.config import settings
from app.core.logging import get_logger

logger = get_logger(__name__)


class SupabaseClient:
    """Supabase client wrapper."""
    _client: Optional[Client] = None
    
    @classmethod
    def get_client(cls) -> Client:
        """Get or create Supabase client instance."""
        if cls._client is None:
            try:
                cls._client = create_client(
                    supabase_url=settings.SUPABASE_URL,
                    supabase_key=settings.SUPABASE_SERVICE_ROLE_KEY,
                )
                logger.info("supabase_client_initialized", url=settings.SUPABASE_URL)
            except Exception as e:
                logger.error("supabase_client_initialization_failed", error=str(e))
                raise
        return cls._client


def get_supabase() -> Client:
    """Dependency to get Supabase client."""
    return SupabaseClient.get_client()
