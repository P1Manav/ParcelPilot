"""
Auth router — login endpoint.

POST /auth/login  → verifies credentials, returns signed JWT
POST /auth/me     → returns claims from the current token (for token refresh / page reload)
"""
from __future__ import annotations
import uuid
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from backend.auth.mock_users import verify_credentials
from backend.auth.jwt_utils import create_token, verify_token

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    token: str
    username: str
    role: str
    account_id: Optional[str]
    user_id: str
    session_id: str


@router.post("/login", response_model=LoginResponse)
async def login(request: LoginRequest):
    """
    Authenticate with mock credentials and receive a signed JWT.
    The JWT encodes role + account_id server-side.
    The client cannot modify these claims.
    """
    user = verify_credentials(request.username, request.password)
    if not user:
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password",
        )

    session_id = str(uuid.uuid4())
    token = create_token(
        username=user["username"],
        role=user["role"],
        account_id=user["account_id"],
        user_id=user["user_id"],
        session_id=session_id,
    )

    return LoginResponse(
        token=token,
        username=user["username"],
        role=user["role"],
        account_id=user["account_id"],
        user_id=user["user_id"],
        session_id=session_id,
    )


@router.get("/me")
async def get_me(authorization: str = ""):
    """
    Return the current user's claims from a Bearer token.
    Used by the frontend on page load to rehydrate session without re-login.
    """
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")

    token = authorization[len("Bearer "):]
    claims = verify_token(token)
    if not claims:
        raise HTTPException(status_code=401, detail="Token invalid or expired")

    return {
        "username": claims.get("sub"),
        "role": claims.get("role"),
        "account_id": claims.get("account_id"),
        "user_id": claims.get("user_id"),
        "session_id": claims.get("session_id"),
    }
