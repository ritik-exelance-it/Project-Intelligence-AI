"""Authentication and security utilities."""
from fastapi import HTTPException, Security, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt
from app.core.config import settings
from app.core.logging import get_logger
logger = get_logger(__name__)

security = HTTPBearer()


class AuthUser:
    """Authenticated user model."""
    
    def __init__(self, user_id: str, email: str):
        self.user_id = user_id
        self.email = email


async def verify_token(
    credentials: HTTPAuthorizationCredentials = Security(security)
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

        logger.info("token_verified", user_id=user_id, email=email)
        return AuthUser(user_id=user_id, email=email)
        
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
    credentials: HTTPAuthorizationCredentials = Security(security)
) -> AuthUser:
    """Dependency to get current authenticated user."""
    return await verify_token(credentials)
