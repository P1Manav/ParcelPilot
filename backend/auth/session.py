"""
Session middleware — parses and validates the current user session.

PRIMARY PATH (DISABLE_AUTH != "true"):
  Reads Authorization: Bearer <JWT> header.
  Decodes and verifies the JWT server-side.
  Role and account_id are derived FROM THE TOKEN — never from client-supplied headers.
  The client cannot claim a role it wasn't assigned at login.

FALLBACK PATH (DISABLE_AUTH=true in .env):
  Falls back to X-Session-Role / X-Session-Account headers.
  This exists ONLY for eval/testing compatibility where no login is needed.
  Set DISABLE_AUTH=true in .env for eval runs.
"""
from __future__ import annotations
import os
import uuid
from typing import Optional

from fastapi import Header, HTTPException
from backend.models.schemas import SessionContext, UserRole
from backend.auth.jwt_utils import verify_token

_DISABLE_AUTH = os.getenv("DISABLE_AUTH", "false").lower() == "true"


async def get_session(
    authorization: str = Header(default=""),
    # Legacy fallback headers (only used when DISABLE_AUTH=true)
    x_session_role: str = Header(default="ops_agent"),
    x_session_account: str = Header(default=""),
    x_session_user: str = Header(default=""),
    x_session_id: str = Header(default=""),
) -> SessionContext:
    """
    Parse and validate session context.

    When DISABLE_AUTH=false (production/demo):
      - Requires a valid Bearer JWT in the Authorization header
      - Role and account_id come from the token, not client headers

    When DISABLE_AUTH=true (eval/testing):
      - Falls back to X-Session-* headers (original behaviour)
    """
    if not _DISABLE_AUTH:
        # --- JWT path ---
        token: Optional[str] = None
        if authorization.startswith("Bearer "):
            token = authorization[len("Bearer "):]

        if not token:
            print(f"DEBUG get_session: token is missing. Authorization header: {authorization}")
            raise HTTPException(
                status_code=401,
                detail=(
                    "Authentication required. "
                    "Provide an Authorization: Bearer <token> header. "
                    "Login at POST /auth/login or set DISABLE_AUTH=true for eval mode."
                ),
            )

        claims = verify_token(token)
        if not claims:
            print(f"DEBUG get_session: claims is None. Token: {token}")
            raise HTTPException(
                status_code=401,
                detail="Token invalid or expired. Please log in again.",
            )

        try:
            role = UserRole(claims["role"])
        except (KeyError, ValueError) as e:
            print(f"DEBUG get_session: invalid role claim. Error: {e}, Claims: {claims}")
            raise HTTPException(status_code=401, detail="Token contains invalid role claim")

        account_id = claims.get("account_id") or None
        if role == UserRole.CUSTOMER and not account_id:
            raise HTTPException(
                status_code=400,
                detail="Customer token must include account_id claim",
            )

        return SessionContext(
            role=role,
            account_id=account_id,
            user_id=claims.get("user_id", claims.get("sub", "unknown")),
            session_id=claims.get("session_id", str(uuid.uuid4())),
        )

    else:
        # --- Legacy fallback path (DISABLE_AUTH=true, eval/testing only) ---
        try:
            role = UserRole(x_session_role.lower())
        except ValueError:
            raise HTTPException(
                status_code=400,
                detail=f"Invalid role '{x_session_role}'. Must be one of: customer, ops_agent, ops_admin",
            )

        account_id = x_session_account or None

        if role == UserRole.CUSTOMER and not account_id:
            raise HTTPException(
                status_code=400,
                detail="Customer sessions must include X-Session-Account header",
            )

        session_id = x_session_id or str(uuid.uuid4())

        return SessionContext(
            role=role,
            account_id=account_id,
            user_id=x_session_user or f"{role}-user",
            session_id=session_id,
        )


def require_ops(session: SessionContext, min_role: UserRole = UserRole.OPS_AGENT) -> None:
    """Raise 403 if session role is not at least the required level."""
    role_order = [UserRole.CUSTOMER, UserRole.OPS_AGENT, UserRole.OPS_ADMIN]
    if role_order.index(session.role) < role_order.index(min_role):
        raise HTTPException(
            status_code=403,
            detail=f"Access denied. Requires role: {min_role.value}",
        )
