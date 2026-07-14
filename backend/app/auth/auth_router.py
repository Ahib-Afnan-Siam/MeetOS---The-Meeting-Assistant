"""FastAPI auth router."""

from fastapi import APIRouter, HTTPException, Depends
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from app.auth.models import UserSignup, UserLogin, AuthResponse
from app.auth.auth_service import signup_user, login_user, decode_access_token


router = APIRouter(prefix="/auth", tags=["auth"])
security = HTTPBearer()


async def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)):
    """Dependency to get current authenticated user from JWT token."""
    token = credentials.credentials
    payload = decode_access_token(token)
    if not payload:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return payload


@router.post("/signup", response_model=AuthResponse)
async def signup_endpoint(user_data: UserSignup):
    """Sign up a new user."""
    return await signup_user(user_data)


@router.post("/login", response_model=AuthResponse)
async def login_endpoint(login_data: UserLogin):
    """Log in a user."""
    return await login_user(login_data)
