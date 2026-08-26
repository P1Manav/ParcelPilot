"""
Tool 3: perform_action(type, payload, session)

Mocked state-changing actions. Writes to Supabase 'actions' table
with status=pending_confirmation.

The action does NOT execute until:
1. The confirmation gate receives an explicit confirm=True signal
2. That signal is tied to the exact payload_hash shown to the user

The LLM cannot bypass this — it can only stage actions, not confirm them.
"""
from __future__ import annotations
import time
import uuid
from typing import Any

from backend.agent.confirmation_gate import stage_action
from backend.db.supabase_client import get_client
from backend.models.schemas import ActionType, SessionContext, PendingAction


def perform_action(
    action_type: str,
    payload: dict[str, Any],
    session: SessionContext,
    description: str = "",
) -> dict[str, Any]:
    """
    Stage a state-changing action for user confirmation.
    
    Returns a PendingAction record the orchestrator must show to the user
    BEFORE any execution happens. The model must ask for confirmation.
    """
    # Validate action type
    try:
        atype = ActionType(action_type)
    except ValueError:
        return {
            "error": f"Unknown action type '{action_type}'. "
                     f"Must be one of: {[a.value for a in ActionType]}"
        }

    # Enrich payload with session metadata
    enriched_payload = {
        **payload,
        "requested_by_role": session.role.value,
        "requested_by_account": session.account_id,
        "staged_at": time.time(),
    }

    # Generate human-readable description if not provided
    if not description:
        description = _auto_describe(atype, payload)

    # Stage in confirmation gate
    payload_hash, record = stage_action(
        session_id=session.session_id,
        action_type=atype,
        payload=enriched_payload,
        description=description,
    )

    # Also write to Supabase for audit trail
    try:
        client = get_client()
        client.table("actions").insert({
            "action_id": str(uuid.uuid4()),
            "session_id": session.session_id,
            "action_type": atype.value,
            "payload": enriched_payload,
            "payload_hash": payload_hash,
            "description": description,
            "status": "pending_confirmation",
            "requested_by": session.user_id,
            "account_id": session.account_id,
            "ticket_id": payload.get("ticket_id"),
        }).execute()
    except Exception:
        pass  # Supabase write failure is non-critical for staging

    return {
        "staged": True,
        "action_type": atype.value,
        "payload_hash": payload_hash,
        "description": description,
        "payload": enriched_payload,
        "confirmation_required": True,
        "message": (
            f"⚠️ Action staged but NOT yet executed. "
            f"Please confirm to proceed:\n\n{description}"
        ),
    }


def execute_confirmed_action(
    session_id: str,
    payload_hash: str,
    confirmed_record: dict,
) -> dict[str, Any]:
    """
    Execute an action after confirmation gate approval.
    Called by the /confirm-action route, never by the LLM.
    """
    atype = ActionType(confirmed_record["action_type"])
    payload = confirmed_record["payload"]
    action_id = str(uuid.uuid4())

    # Dispatch to appropriate mock handler
    result = _mock_execute(atype, payload, action_id)

    # Update Supabase record
    try:
        client = get_client()
        client.table("actions").update({
            "status": "executed",
            "action_id": action_id,
            "executed_at": time.time(),
            "result": result,
        }).eq("payload_hash", payload_hash).eq("session_id", session_id).execute()
    except Exception:
        pass

    return {
        "success": True,
        "action_id": action_id,
        "action_type": atype.value,
        "result": result,
    }


def _mock_execute(atype: ActionType, payload: dict, action_id: str) -> dict:
    """Mock execution — in production these would call real APIs."""
    if atype == ActionType.CREATE_ESCALATION:
        return {
            "escalation_id": f"ESC-{action_id[:8].upper()}",
            "status": "created",
            "assigned_to": "support-tier-2",
            "ticket_id": payload.get("ticket_id"),
            "reason": payload.get("reason", "Escalated via AI support agent"),
            "reasoning_trail": payload.get("reasoning_trail", ""),
            "note": "Escalation created. Support team will follow up within SLA.",
        }
    elif atype == ActionType.UPDATE_TICKET:
        return {
            "ticket_id": payload.get("ticket_id"),
            "status": "updated",
            "field": payload.get("field"),
            "new_value": payload.get("new_value"),
            "note": "Ticket updated successfully.",
        }
    elif atype == ActionType.CREATE_FOLLOW_UP_TASK:
        return {
            "task_id": f"TASK-{action_id[:8].upper()}",
            "status": "created",
            "title": payload.get("title", "Follow-up task"),
            "due_date": payload.get("due_date"),
            "assigned_to": payload.get("assigned_to", "ops-team"),
            "note": "Follow-up task created.",
        }
    return {"status": "executed", "note": "Mock execution complete."}


def _auto_describe(atype: ActionType, payload: dict) -> str:
    """Generate a human-readable action description."""
    if atype == ActionType.CREATE_ESCALATION:
        ticket = payload.get("ticket_id", "unknown")
        reason = payload.get("reason", "requires human review")
        return f"Create escalation for ticket {ticket}: {reason}"
    elif atype == ActionType.UPDATE_TICKET:
        ticket = payload.get("ticket_id", "unknown")
        field = payload.get("field", "status")
        value = payload.get("new_value", "unknown")
        return f"Update ticket {ticket}: set {field} to '{value}'"
    elif atype == ActionType.CREATE_FOLLOW_UP_TASK:
        title = payload.get("title", "Follow-up task")
        return f"Create follow-up task: {title}"
    return f"Execute action: {atype.value}"
