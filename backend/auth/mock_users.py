"""
Mock user database with bcrypt-hashed passwords.

This is a developer-controlled credential table for the assessment demo.
Credentials are hardcoded and documented in README.md.
In a production system this would be replaced by a real IdP / SSO.

Mock users:
  username         password     role        account_id
  ─────────────────────────────────────────────────────
  ops_admin        Admin123!    ops_admin   (none)
  ops_agent1       Agent123!    ops_agent   (none)
  northstar_user   North123!    customer    northstar
  lumenworks_user  Lumen123!    customer    lumenworks
  echovalley_user  Echo123!     customer    echovalley
"""
from __future__ import annotations
from typing import Optional

import bcrypt as _bcrypt


# ---------------------------------------------------------------------------
# The mock user table — passwords are bcrypt-hashed (cost factor 12)
# ---------------------------------------------------------------------------

_MOCK_USERS: list[dict] = [
    {
        "username": "ops_admin",
        "password_hash": b"$2b$12$v79xtazBlGE1FbviO.Yy5uvBa8KHskrnnOp/nbQU7.iN/60X.CqPq",  # Admin123!
        "role": "ops_admin",
        "account_id": None,
        "user_id": "usr-ops-admin-001",
        "display_name": "OPS ADMIN",
    },
    {
        "username": "ops_agent1",
        "password_hash": b"$2b$12$Dp7rbk./4X0UExeDPXEPWeDQghR4nZ3QgKXMNyr906T47loA.JKx6",  # Agent123!
        "role": "ops_agent",
        "account_id": None,
        "user_id": "usr-ops-agent-001",
        "display_name": "OPS AGENT",
    },
    {
        "username": "northstar_user",
        "password_hash": b"$2b$12$EbcU1W1Ld5ecPzVlHohvaeVdTi4RYzVG.C4Ho8ubqXOR5p2XpR6.W",  # North123!
        "role": "customer",
        "account_id": "northstar",
        "user_id": "usr-northstar-001",
        "display_name": "NORTHSTAR USER",
    },
    {
        "username": "lumenworks_user",
        "password_hash": b"$2b$12$zRDiTwYK8e6Wv/CZjgc5BeSYfYDSj4qYRcN0ty.kY8X8XVdNEbhW.",  # Lumen123!
        "role": "customer",
        "account_id": "lumenworks",
        "user_id": "usr-lumenworks-001",
        "display_name": "LUMENWORKS USER",
    },
    {
        "username": "echovalley_user",
        "password_hash": b"$2b$12$oj9Q/PS8eVsn9zMYdEILj.U64UENIG/zzIOd6Hq.8K5B6Af5BG0ii",  # Echo123!
        "role": "customer",
        "account_id": "echovalley",
        "user_id": "usr-echovalley-001",
        "display_name": "ECHOVALLEY USER",
    },
]

# Index for fast lookup
_USER_INDEX: dict[str, dict] = {u["username"]: u for u in _MOCK_USERS}


def verify_credentials(username: str, password: str) -> Optional[dict]:
    """
    Verify a username/password pair against the mock user table.
    Returns the user record (without password fields) on success, None on failure.
    """
    user = _USER_INDEX.get(username)
    if not user:
        return None

    if not _bcrypt.checkpw(password.encode("utf-8"), user["password_hash"]):
        return None

    return _safe_user(user)


def get_user(username: str) -> Optional[dict]:
    """Return a user record by username (no password fields)."""
    user = _USER_INDEX.get(username)
    if not user:
        return None
    return _safe_user(user)


def _safe_user(user: dict) -> dict:
    """Return user record without password fields."""
    return {
        "username": user["username"],
        "role": user["role"],
        "account_id": user["account_id"],
        "user_id": user["user_id"],
        "display_name": user["display_name"],
    }
