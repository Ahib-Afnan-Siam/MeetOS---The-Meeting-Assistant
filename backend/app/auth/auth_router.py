"""FastAPI auth router."""

from typing import Optional

from fastapi import APIRouter, HTTPException, Depends, Query
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials

from app.auth.models import UserSignup, UserLogin, AuthResponse
from app.auth.auth_service import (
    signup_user,
    login_user,
    decode_access_token,
    create_event_token,
    decode_event_token,
)
from app.infrastructure.config import get_settings
from app.infrastructure.storage.base import build_storage_backend


router = APIRouter(prefix="/auth", tags=["auth"])
security = HTTPBearer()
optional_security = HTTPBearer(auto_error=False)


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


async def get_current_sse_user(
    event_token: Optional[str] = Query(default=None),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(optional_security),
):
    """Allow SSE endpoints to authenticate via bearer header or short-lived event token."""
    if event_token:
        payload = decode_event_token(event_token)
        if payload:
            return payload

    if credentials:
        payload = decode_access_token(credentials.credentials)
        if payload:
            return payload

    raise HTTPException(
        status_code=401,
        detail="Invalid or expired token",
        headers={"WWW-Authenticate": "Bearer"},
    )


@router.post("/signup", response_model=AuthResponse)
async def signup_endpoint(user_data: UserSignup):
    """Sign up a new user."""
    return await signup_user(user_data)


@router.post("/login", response_model=AuthResponse)
async def login_endpoint(login_data: UserLogin):
    """Log in a user."""
    return await login_user(login_data)


@router.get("/event-token")
async def event_token_endpoint(current_user=Depends(get_current_user)):
    """Return a short-lived token for authenticating EventSource connections."""
    token = create_event_token(
        user_id=current_user["user_id"],
        employee_id=current_user["employee_id"],
        full_name=current_user["full_name"],
    )
    return {"token": token, "token_type": "event", "expires_in_seconds": 600}


@router.get("/login-logs")
async def login_logs_endpoint(
    limit: int = Query(default=20, ge=1, le=200),
    current_user=Depends(get_current_user),
):
    """Return recent login attempts for the authenticated user."""
    settings = get_settings()
    storage = build_storage_backend(settings.storage_backend)
    logs = await storage.load_login_logs(
        employee_id=current_user.get("employee_id"),
        limit=limit,
    )
    return {"items": [item.model_dump(mode="json") for item in logs], "total": len(logs)}
