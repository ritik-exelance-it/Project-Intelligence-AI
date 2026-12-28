"""Authentication schemas."""
from pydantic import BaseModel, EmailStr
from typing import Optional


class TokenVerifyRequest(BaseModel):
    """Request to verify authentication token."""
    token: str


class TokenVerifyResponse(BaseModel):
    """Response from token verification."""
    valid: bool
    user_id: Optional[str] = None
    email: Optional[str] = None
    message: Optional[str] = None


class UserProfile(BaseModel):
    """User profile information."""
    id: str
    email: str
    full_name: Optional[str] = None
    is_active: bool = True
    role: str = "user"
