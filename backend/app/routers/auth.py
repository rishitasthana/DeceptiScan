"""Authentication router: register, login, and token verification dependency."""

from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, UTC
from functools import lru_cache
from typing import Optional

import bcrypt
import jwt
import structlog
from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel, EmailStr, Field, field_validator
from pymongo.errors import DuplicateKeyError

from app.config import get_settings
from app.database import col_users
from app.security import rate_limit

logger = structlog.get_logger(__name__)

# Config
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60
_BCRYPT_MAX_BYTES = 72
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/login", auto_error=False)

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
    dependencies=[Depends(rate_limit("auth", "auth_rate_per_minute"))],
)


# ── Schemas ───────────────────────────────────────────────────────────────────

class LoginRequest(BaseModel):
    """User credentials for signing in."""
    email: EmailStr = Field(..., description="User's email address")
    password: str = Field(..., min_length=1, max_length=256, description="User's password")

    @field_validator("email")
    @classmethod
    def _lowercase_email(cls, value: str) -> str:
        """Treat addresses that differ only in case as one account."""
        return value.lower()


class RegisterRequest(LoginRequest):
    """User credentials for a new account."""
    password: str = Field(..., min_length=10, description="New password (min 10 characters)")

    @field_validator("password")
    @classmethod
    def _fits_bcrypt(cls, value: str) -> str:
        """Reject passwords that bcrypt would silently truncate."""
        if len(value.encode()) > _BCRYPT_MAX_BYTES:
            raise ValueError("must be at most 72 bytes")
        return value


class TokenData(BaseModel):
    """Token response data schema."""
    access_token: str
    token_type: str = "bearer"


class AuthResponse(BaseModel):
    """Auth response wrapper conforming to project shape."""
    data: Optional[TokenData] = None
    error: Optional[str] = None
    status_code: int = 200


# ── Helpers ───────────────────────────────────────────────────────────────────

def hash_password(password: str) -> str:
    """Hash password with bcrypt."""
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify standard bcrypt password match."""
    # Truncate as older versions did, so existing long passwords keep working.
    candidate = plain_password.encode()[:_BCRYPT_MAX_BYTES]
    return bcrypt.checkpw(candidate, hashed_password.encode())


@lru_cache
def _dummy_hash() -> str:
    """Return a hash to check against when the account does not exist."""
    return hash_password("no-such-account")


def create_access_token(email: str) -> str:
    """Generate JWT access token for email subject."""
    settings = get_settings()
    expire = datetime.now(UTC) + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode = {"sub": email, "exp": expire}
    return jwt.encode(to_encode, settings.jwt_secret, algorithm=ALGORITHM)


# ── Dependency ────────────────────────────────────────────────────────────────

async def verify_token(token: Optional[str] = Depends(oauth2_scheme)) -> dict:
    """Verify the JWT token from the Authorization header.

    Args:
        token: OAuth2 bearer token.

    Returns:
        Decoded payload dict if valid.

    Raises:
        HTTPException: 401 if invalid/missing.
    """
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing authorization token",
        )
    settings = get_settings()
    try:
        payload = jwt.decode(
            token, settings.jwt_secret, algorithms=[ALGORITHM], options={"require": ["exp", "sub"]}
        )
        return payload
    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
        )


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.post("/register", response_model=AuthResponse, status_code=201)
async def register(request: RegisterRequest, response: Response) -> dict:
    """Register a new user, store in DB, and return JWT token."""
    user_col = col_users()
    duplicate = {"data": None, "error": "Email is already registered", "status_code": 400}
    if await user_col.find_one({"email": request.email}):
        response.status_code = status.HTTP_400_BAD_REQUEST
        return duplicate

    hashed = await asyncio.to_thread(hash_password, request.password)
    try:
        await user_col.insert_one({
            "email": request.email,
            "hashed_password": hashed,
            "created_at": datetime.now(UTC),
        })
    except DuplicateKeyError:
        # Two registrations raced; the unique index kept the first.
        response.status_code = status.HTTP_400_BAD_REQUEST
        return duplicate

    token = create_access_token(request.email)
    return {
        "data": {"access_token": token, "token_type": "bearer"},
        "error": None,
        "status_code": 201,
    }


@router.post("/login", response_model=AuthResponse)
async def login(request: LoginRequest, response: Response) -> dict:
    """Authenticate credentials and return JWT token."""
    user = await col_users().find_one({"email": request.email})
    # Always do the hash check, so timing does not reveal which emails exist.
    stored = user["hashed_password"] if user else await asyncio.to_thread(_dummy_hash)
    matches = await asyncio.to_thread(verify_password, request.password, stored)
    if not user or not matches:
        response.status_code = status.HTTP_401_UNAUTHORIZED
        return {"data": None, "error": "Invalid email or password", "status_code": 401}

    token = create_access_token(user["email"])
    return {
        "data": {"access_token": token, "token_type": "bearer"},
        "error": None,
        "status_code": 200,
    }
