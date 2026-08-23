"""
Confirmation gate for state-changing actions.

The LLM proposes an action → writes to pending_actions with status=pending_confirmation.
The gate only flips status to confirmed when an explicit user confirm=True signal
is received for the EXACT payload hash shown to the user.

Critical: the model cannot self-confirm. The gateway only accepts signals
arriving through the /confirm-action HTTP route (i.e., explicit user interaction).
"""
from __future__ import annotations
import hashlib
import json
import time
from typing import Any, Optional

from backend.models.schemas import ActionType

# In-memory store for pending actions (keyed by session_id:payload_hash)
# In production this would live in Supabase
_pending_actions: dict[str, dict] = {}
_TTL_SECONDS = 300  # Pending actions expire after 5 minutes


def _make_hash(payload: dict[str, Any]) -> str:
    """Create a deterministic hash of the payload so we can verify the user confirmed exactly what they saw."""
    serialized = json.dumps(payload, sort_keys=True)
    return hashlib.sha256(serialized.encode()).hexdigest()[:16]


def stage_action(
    session_id: str,
    action_type: ActionType,
    payload: dict[str, Any],
    description: str,
) -> tuple[str, dict]:
    """
    Stage an action for confirmation. Returns (payload_hash, staged_record).
    The agent MUST show the description to the user and wait for explicit confirmation.
    """
    payload_hash = _make_hash(payload)
    key = f"{session_id}:{payload_hash}"

    record = {
        "session_id": session_id,
        "action_type": action_type.value,
        "payload": payload,
        "payload_hash": payload_hash,
        "description": description,
        "status": "pending_confirmation",
        "staged_at": time.time(),
    }
    _pending_actions[key] = record
    return payload_hash, record


def confirm_action(session_id: str, payload_hash: str) -> Optional[dict]:
    """
    Confirm a staged action. Returns the confirmed record or None if not found/expired.
    This is called ONLY from the HTTP /confirm-action route — never by the LLM itself.
    """
    key = f"{session_id}:{payload_hash}"
    record = _pending_actions.get(key)

    if not record:
        return None

    # Check TTL
    if time.time() - record["staged_at"] > _TTL_SECONDS:
        del _pending_actions[key]
        return None

    if record["status"] != "pending_confirmation":
        return None  # Already confirmed or cancelled

    record["status"] = "confirmed"
    record["confirmed_at"] = time.time()
    _pending_actions[key] = record
    return record


def reject_action(session_id: str, payload_hash: str) -> bool:
    """Cancel a pending action."""
    key = f"{session_id}:{payload_hash}"
    if key in _pending_actions:
        _pending_actions[key]["status"] = "rejected"
        return True
    return False


def get_pending(session_id: str, payload_hash: str) -> Optional[dict]:
    """Retrieve a pending action record."""
    key = f"{session_id}:{payload_hash}"
    return _pending_actions.get(key)


def cleanup_expired() -> int:
    """Remove expired pending actions. Returns count removed."""
    now = time.time()
    expired = [
        k for k, v in _pending_actions.items()
        if now - v["staged_at"] > _TTL_SECONDS
    ]
    for k in expired:
        del _pending_actions[k]
    return len(expired)
