"""Authentication and security utilities."""
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt
from app.core.config import settings
from app.core.logging import get_logger
from app.core.supabase import get_supabase
from supabase import Client

logger = get_logger(__name__)

security = HTTPBearer()


class AuthUser:
    """Authenticated user model."""
    
    def __init__(self, user_id: str, email: str, is_active: bool):
        self.user_id = user_id
        self.email = email
        self.is_active = is_active


async def verify_token(
    credentials: HTTPAuthorizationCredentials = Security(security),
    db: Client = Depends(get_supabase),
) -> AuthUser:
    """
    Verify Supabase JWT token and extract user information.
    
    Args:
        credentials: HTTP authorization credentials with bearer token
        
    Returns:
        AuthUser: Authenticated user information
        
    Raises:
        HTTPException: If token is invalid or expired
    """
    token = credentials.credentials
    
    try:
        # Decode and verify the JWT token
        payload = jwt.decode(
            token,
            settings.SUPABASE_JWT_SECRET,
            algorithms=["HS256"],
            audience="authenticated",
            issuer=f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1",
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
        
        # Extract user information
        user_id = payload.get("sub")
        email = payload.get("email")
        
        if not isinstance(user_id, str) or not user_id:
            logger.warning("token_missing_user_id")
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token: missing user ID",
            )
        
        if not isinstance(email, str) or not email:
            logger.warning("token_missing_email", user_id=user_id)
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid token: missing email",
            )

        profile_response = (
            db.table("profiles")
            .select("id,is_active")
            .eq("id", user_id)
            .limit(1)
            .execute()
        )
        profiles = profile_response.data or []
        profile = profiles[0] if profiles else None
        is_active = profile.get("is_active") if isinstance(profile, dict) else None
        if not isinstance(is_active, bool) or not is_active:
            logger.warning("token_profile_missing_or_inactive", user_id=user_id)
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User account is inactive or unavailable",
            )

        logger.info("token_verified", user_id=user_id)
        return AuthUser(
            user_id=user_id,
            email=email,
            is_active=is_active,
        )
        
    except jwt.ExpiredSignatureError:
        logger.warning("token_expired")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
        )
    except jwt.InvalidTokenError as e:
        logger.warning("token_invalid", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token",
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.error("token_verification_failed", error=str(e))
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Token verification failed",
        )


async def get_current_user(
    current_user: AuthUser = Depends(verify_token),
) -> AuthUser:
    """Dependency to get current authenticated user."""
    return current_user
