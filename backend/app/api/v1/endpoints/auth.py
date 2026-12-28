"""Authentication endpoints."""
from fastapi import APIRouter, Depends
from app.core.security import AuthUser, get_current_user
from app.schemas.auth import TokenVerifyResponse, UserProfile

router = APIRouter()


@router.post("/verify", response_model=TokenVerifyResponse)
async def verify_authentication(
    current_user: AuthUser = Depends(get_current_user)
) -> TokenVerifyResponse:
    """
    Verify the current authentication token.
    
    Returns user information if token is valid.
    """
    return TokenVerifyResponse(
        valid=True,
        user_id=current_user.user_id,
        email=current_user.email,
        message="Token is valid"
    )


@router.get("/me", response_model=UserProfile)
async def get_current_user_profile(
    current_user: AuthUser = Depends(get_current_user)
) -> UserProfile:
    """
    Get current authenticated user profile.
    """
    return UserProfile(
        id=current_user.user_id,
        email=current_user.email,
        is_active=current_user.is_active,
        role=current_user.role,
    )
