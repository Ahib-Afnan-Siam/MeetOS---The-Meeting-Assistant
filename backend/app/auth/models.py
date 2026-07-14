"""Pydantic models for auth module."""

from datetime import datetime
from typing import Optional
from pydantic import BaseModel, EmailStr, Field


class UserSignup(BaseModel):
    """Model for user signup request."""
    full_name: str = Field(..., min_length=2, max_length=200)
    employee_id: str = Field(..., min_length=1, max_length=50)
    email: EmailStr
    department: Optional[str] = Field(None, max_length=100)
    designation: Optional[str] = Field(None, max_length=100)


class UserLogin(BaseModel):
    """Model for user login request."""
    employee_id: str = Field(..., min_length=1, max_length=50)
    password: str = Field(..., min_length=1)


class UserResponse(BaseModel):
    """Model for user response (without sensitive data)."""
    user_id: int
    full_name: str
    employee_id: str
    email: EmailStr
    department: Optional[str]
    designation: Optional[str]
    created_at: datetime


class AuthResponse(BaseModel):
    """Model for auth response (token + user data)."""
    success: bool
    message: Optional[str] = None
    token: Optional[str] = None
    user: Optional[UserResponse] = None
