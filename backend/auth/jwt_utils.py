"""
JWT utilities for ParcelPilot mock auth.

Signs and verifies session tokens. The token embeds the user's
role and account_id so the server never trusts client-supplied role headers.

Token payload:
  sub         — username
  role        — user role (ops_admin / ops_agent / customer)
  account_id  — account (null for ops roles)
  user_id     — internal user id
  session_id  — unique session id for this login
  exp         — expiry (24h from issue)
  iat         — issued-at
"""
from __future__ import annotations
import os
import uuid
from datetime import datetime, timezone, timedelta
from typing import Optional

from dotenv import load_dotenv

load_dotenv()

TOKEN_EXPIRY_HOURS = 24

# Try to import python-jose; fall back to PyJWT if available
try:
    from jose import jwt as _jose_jwt, JWTError
    _BACKEND = "jose"
except ImportError:
    try:
        import jwt as _pyjwt
        _BACKEND = "pyjwt"
    except ImportError:
        _BACKEND = None

_SECRET = os.getenv("JWT_SECRET", "parcelpilot-dev-secret-change-in-production")
_ALGORITHM = "HS256"


def create_token(
    username: str,
    role: str,
    account_id: Optional[str],
    user_id: str,
    session_id: Optional[str] = None,
) -> str:
    """Create a signed JWT for the given user."""
    now = datetime.now(timezone.utc)
    payload = {
        "sub": username,
        "role": role,
        "account_id": account_id,
        "user_id": user_id,
        "session_id": session_id or str(uuid.uuid4()),
        "iat": now,
        "exp": now + timedelta(hours=TOKEN_EXPIRY_HOURS),
    }

    if _BACKEND == "jose":
        return _jose_jwt.encode(payload, _SECRET, algorithm=_ALGORITHM)
    elif _BACKEND == "pyjwt":
        return _pyjwt.encode(payload, _SECRET, algorithm=_ALGORITHM)
    else:
        # No JWT library — create a simple signed token using hmac
        import hmac
        import hashlib
        import base64
        import json
        payload_bytes = json.dumps({k: str(v) for k, v in payload.items()}).encode()
        b64_payload = base64.urlsafe_b64encode(payload_bytes).decode()
        sig = hmac.new(_SECRET.encode(), b64_payload.encode(), hashlib.sha256).hexdigest()
        return f"{b64_payload}.{sig}"


def verify_token(token: str) -> Optional[dict]:
    """
    Verify a JWT and return its claims, or None if invalid/expired.
    """
    try:
        if _BACKEND == "jose":
            payload = _jose_jwt.decode(token, _SECRET, algorithms=[_ALGORITHM])
            return payload
        elif _BACKEND == "pyjwt":
            payload = _pyjwt.decode(token, _SECRET, algorithms=[_ALGORITHM])
            return payload
        else:
            # Simple hmac verification
            import hmac
            import hashlib
            import base64
            import json
            parts = token.split(".")
            if len(parts) != 2:
                return None
            b64_payload, sig = parts
            expected_sig = hmac.new(_SECRET.encode(), b64_payload.encode(), hashlib.sha256).hexdigest()
            if not hmac.compare_digest(sig, expected_sig):
                return None
            payload_bytes = base64.urlsafe_b64decode(b64_payload + "==")
            return json.loads(payload_bytes)
    except Exception:
        return None
