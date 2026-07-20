"""Auth service business logic."""

from datetime import datetime, timedelta, timezone
from typing import Optional, Dict, Any

from jose import JWTError, jwt

from app.infrastructure.config import get_settings
from app.infrastructure.storage.base import build_storage_backend
from app.auth.models import UserSignup, UserLogin, AuthResponse, UserResponse
from app.auth.hris_client import validate_hris_login


EVENT_TOKEN_EXPIRE_MINUTES = 10


def _base_token_payload(user_id: int, employee_id: str, full_name: str) -> Dict[str, Any]:
    """Return the shared identity payload used by access-like tokens."""
    return {
        "sub": employee_id,
        "user_id": user_id,
        "employee_id": employee_id,
        "full_name": full_name,
    }


def create_access_token(user_id: int, employee_id: str, full_name: str) -> str:
    """Create a JWT access token."""
    settings = get_settings()
    to_encode = _base_token_payload(user_id, employee_id, full_name)
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_access_token_expire_minutes)
    to_encode.update({"exp": expire})
    encoded_jwt = jwt.encode(to_encode, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)
    return encoded_jwt


def create_event_token(user_id: int, employee_id: str, full_name: str) -> str:
    """Create a short-lived token for SSE connections."""
    settings = get_settings()
    issued_at = datetime.now(timezone.utc)
    expire = issued_at + timedelta(minutes=EVENT_TOKEN_EXPIRE_MINUTES)
    to_encode = _base_token_payload(user_id, employee_id, full_name)
    to_encode.update({
        "iat": issued_at,
        "exp": expire,
        "token_type": "event",
    })
    return jwt.encode(to_encode, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> Optional[Dict[str, Any]]:
    """Decode and validate a JWT access token."""
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
        return payload
    except JWTError:
        return None


def decode_event_token(token: str) -> Optional[Dict[str, Any]]:
    """Decode and validate an SSE event token."""
    payload = decode_access_token(token)
    if not payload or payload.get("token_type") != "event":
        return None
    return payload


async def signup_user(user_data: UserSignup) -> AuthResponse:
    """
    Sign up a new user.
    
    Args:
        user_data: User signup data
        
    Returns:
        AuthResponse with signup result
    """
    settings = get_settings()
    storage = build_storage_backend(settings.storage_backend)
    
    # Check if user already exists
    existing_user = await storage.get_user_by_employee_id(user_data.employee_id)
    if existing_user:
        return AuthResponse(
            success=False,
            message="User with this employee ID already exists"
        )
    
    # Check if email already exists
    existing_email = await storage.get_user_by_email(user_data.email)
    if existing_email:
        return AuthResponse(
            success=False,
            message="User with this email already exists"
        )
    
    # Create new user
    user = await storage.create_user(user_data)
    
    return AuthResponse(
        success=True,
        message="User registered successfully",
        user=user
    )


async def login_user(login_data: UserLogin) -> AuthResponse:
    """
    Log in a user with 2-step validation.
    
    Args:
        login_data: User login data
        
    Returns:
        AuthResponse with login result and token
    """
    settings = get_settings()
    storage = build_storage_backend(settings.storage_backend)
    
    # Step 1: Check if user exists in local DB
    user = await storage.get_user_by_employee_id(login_data.employee_id)
    if not user:
        return AuthResponse(
            success=False,
            message="User not registered"
        )
    
    # Step 2: Validate with HRIS API (unless bypassed)
    if not settings.bypass_hris_validation:
        hris_valid = await validate_hris_login(login_data.employee_id, login_data.password)
        if not hris_valid:
            return AuthResponse(
                success=False,
                message="Invalid HRIS credentials"
            )
    
    # Step 3: Create access token
    access_token = create_access_token(
        user_id=user.user_id,
        employee_id=user.employee_id,
        full_name=user.full_name
    )
    
    # Log login attempt (optional but recommended)
    await storage.log_login_attempt(login_data.employee_id, True)
    
    return AuthResponse(
        success=True,
        message="Login successful",
        token=access_token,
        user=user
    )
