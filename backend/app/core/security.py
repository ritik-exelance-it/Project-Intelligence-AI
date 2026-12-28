"""Authentication and security utilities."""
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt
from jwt.exceptions import PyJWKClientConnectionError
from app.core.config import settings
from app.core.logging import get_logger
from app.core.supabase import get_supabase
from supabase import Client

logger = get_logger(__name__)

security = HTTPBearer()
JWT_ALGORITHM = "ES256"
SUPABASE_AUTH_ISSUER = (
    settings.SUPABASE_AUTH_ISSUER
    or f"{settings.SUPABASE_URL.rstrip('/')}/auth/v1"
)
jwks_client = jwt.PyJWKClient(
    settings.SUPABASE_JWKS_URL
    or f"{SUPABASE_AUTH_ISSUER}/.well-known/jwks.json",
    cache_keys=True,
    max_cached_keys=32,
    cache_jwk_set=True,
    lifespan=300,
    timeout=5,
)


ALLOWED_ROLES: frozenset[str] = frozenset({"user", "admin"})


class AuthUser:
    """Authenticated user model."""
    
    def __init__(self, user_id: str, email: str, is_active: bool, role: str = "user"):
        self.user_id = user_id
        self.email = email
        self.is_active = is_active
        self.role = role if role in ALLOWED_ROLES else "user"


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
        token_header = jwt.get_unverified_header(token)
        key_id = token_header.get("kid")
        if (
            token_header.get("alg") != JWT_ALGORITHM
            or not isinstance(key_id, str)
            or not key_id
        ):
            raise jwt.InvalidTokenError("Unsupported token algorithm or missing key ID")

        signing_key = jwks_client.get_signing_key(key_id).key
        payload = jwt.decode(
            token,
            signing_key,
            algorithms=[JWT_ALGORITHM],
            audience="authenticated",
            issuer=SUPABASE_AUTH_ISSUER,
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
            .select("id,is_active,role")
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

        raw_role = profile.get("role") if isinstance(profile, dict) else None
        role = raw_role if isinstance(raw_role, str) and raw_role in ALLOWED_ROLES else "user"

        logger.info("token_verified", user_id=user_id, role=role)
        return AuthUser(
            user_id=user_id,
            email=email,
            is_active=is_active,
            role=role,
        )
        
    except jwt.ExpiredSignatureError:
        logger.warning("token_expired")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token has expired",
        )
    except PyJWKClientConnectionError:
        logger.error("jwks_unavailable")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Authentication verification temporarily unavailable",
        )
    except jwt.PyJWTError as e:
        logger.warning("token_invalid", error=type(e).__name__)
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


async def require_admin(
    current_user: AuthUser = Depends(get_current_user),
) -> AuthUser:
    """Require an active authenticated user with the ``admin`` role."""
    if current_user.role != "admin":
        logger.warning(
            "admin_access_denied",
            user_id=current_user.user_id,
            role=current_user.role,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin privileges are required to perform this action",
        )
    return current_user
