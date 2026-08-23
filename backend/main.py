"""
ParcelPilot AI Support System — FastAPI Backend
"""
from __future__ import annotations
import os
import uuid
from typing import Any

from fastapi import FastAPI, Depends, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

from backend.auth.session import get_session, require_ops
from backend.models.schemas import (
    ChatRequest, ChatResponse, ConfirmActionRequest, ConfirmActionResponse,
    FeedbackRequest, SessionContext, UserRole,
)
from backend.agent.orchestrator import run_agent
from backend.agent.confirmation_gate import confirm_action, reject_action
from backend.agent.tools.perform_action import execute_confirmed_action
from backend.db.supabase_client import get_client
from backend.jobs.proactive_detection import detect_all_issues
from backend.jobs.stale_doc_scanner import scan_stale_docs

load_dotenv()

app = FastAPI(
    title="ParcelPilot AI Support System",
    description="AI-powered customer support and operations assistant for ParcelPilot",
    version="1.0.0",
)

# CORS — allow frontend origins
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "http://localhost:3000").split(",")
app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS + ["*"],  # Permit all for assessment demo; restrict in prod
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)


# ============================================================
# Health check
# ============================================================

@app.get("/health")
async def health():
    return {"status": "ok", "service": "parcelpilot-ai-support"}


# ============================================================
# Chat endpoint
# ============================================================

@app.post("/chat", response_model=ChatResponse)
async def chat(
    request: ChatRequest,
    session: SessionContext = Depends(get_session),
):
    """
    Main chat endpoint. Accepts a message + history and returns an AI response
    with tool call timeline, citations, and optional pending action.
    """
    # Override session from request body if provided (for easier frontend testing)
    effective_session = request.session or session

    response = await run_agent(
        message=request.message,
        history=[h.model_dump() for h in request.history],
        session=effective_session,
    )
    return response


# ============================================================
# Action confirmation
# ============================================================

@app.post("/confirm-action", response_model=ConfirmActionResponse)
async def confirm_action_endpoint(
    request: ConfirmActionRequest,
):
    """
    Explicit user confirmation for a staged action.
    This route is what prevents the LLM from self-confirming.
    """
    if not request.confirm:
        # User rejected the action
        rejected = reject_action(request.session_id, request.payload_hash)
        return ConfirmActionResponse(
            success=False,
            message="Action cancelled by user.",
        )

    # Confirm in gate
    confirmed_record = confirm_action(request.session_id, request.payload_hash)
    if not confirmed_record:
        raise HTTPException(
            status_code=404,
            detail="Pending action not found or expired. Please try again.",
        )

    # Execute the confirmed action
    result = execute_confirmed_action(
        session_id=request.session_id,
        payload_hash=request.payload_hash,
        confirmed_record=confirmed_record,
    )

    return ConfirmActionResponse(
        success=True,
        action_id=result.get("action_id"),
        message=f"Action executed successfully. {result.get('result', {}).get('note', '')}",
    )


# ============================================================
# Feedback loop
# ============================================================

@app.post("/feedback")
async def submit_feedback(request: FeedbackRequest):
    """
    Thumbs up/down feedback per message.
    Down-vote on ticket-sourced answer adds to low_trust_sources.
    """
    try:
        client = get_client()

        # Record feedback
        client.table("feedback").upsert({
            "id": str(uuid.uuid4()),
            "message_id": request.message_id,
            "rating": request.rating,
            "session_id": request.session.session_id,
            "role": request.session.role.value,
        }).execute()

        # If thumbs down, check if this message used ticket sources → downrank them
        if request.rating == -1:
            # Look up audit log entries for this message to find ticket sources
            audit_entries = (
                client.table("audit_log")
                .select("*")
                .eq("message_id", request.message_id)
                .execute()
                .data
            )
            for entry in audit_entries:
                outputs = entry.get("outputs", {})
                # If search_documents was called and returned ticket data
                if entry.get("tool_called") == "search_documents":
                    chunks = outputs.get("chunks", [])
                    for chunk in chunks:
                        if chunk.get("tier") == 1:  # historical ticket tier
                            client.table("low_trust_sources").upsert({
                                "source_id": chunk.get("chunk_id", "unknown"),
                                "source_type": "historical_ticket",
                                "message_id": request.message_id,
                                "added_at": "now()",
                            }).execute()

        return {"success": True, "message": "Feedback recorded"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# Admin endpoints (ops_agent+ only)
# ============================================================

@app.get("/admin/issues")
async def get_issues(session: SessionContext = Depends(get_session)):
    """Run proactive issue detection and return alerts."""
    require_ops(session, UserRole.OPS_AGENT)
    alerts = detect_all_issues()
    return {"alerts": [a.model_dump() for a in alerts], "count": len(alerts)}


@app.post("/admin/run-detection")
async def run_detection(
    background_tasks: BackgroundTasks,
    session: SessionContext = Depends(get_session),
):
    """Trigger proactive detection job on-demand."""
    require_ops(session, UserRole.OPS_AGENT)
    alerts = detect_all_issues()
    return {"triggered": True, "alerts": [a.model_dump() for a in alerts], "count": len(alerts)}


@app.get("/admin/audit-log")
async def get_audit_log(
    session: SessionContext = Depends(get_session),
    limit: int = 50,
    offset: int = 0,
):
    """Retrieve audit log entries."""
    require_ops(session, UserRole.OPS_AGENT)
    try:
        client = get_client()
        result = (
            client.table("audit_log")
            .select("*")
            .order("created_at", desc=True)
            .range(offset, offset + limit - 1)
            .execute()
        )
        return {"entries": result.data, "count": len(result.data)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/admin/stale-docs")
async def get_stale_docs(session: SessionContext = Depends(get_session)):
    """Get list of stale/deprecated documents."""
    require_ops(session, UserRole.OPS_AGENT)
    flagged = scan_stale_docs()
    return {"flagged": flagged, "count": len(flagged)}


@app.get("/admin/actions")
async def get_actions(
    session: SessionContext = Depends(get_session),
    status: str = None,
):
    """Get action log (escalations, ticket updates, tasks)."""
    require_ops(session, UserRole.OPS_AGENT)
    try:
        client = get_client()
        q = client.table("actions").select("*").order("created_at", desc=True)
        if status:
            q = q.eq("status", status)
        result = q.limit(100).execute()
        return {"actions": result.data, "count": len(result.data)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# Data endpoints (for internal ops use)
# ============================================================

@app.get("/data/accounts")
async def list_accounts(session: SessionContext = Depends(get_session)):
    require_ops(session, UserRole.OPS_AGENT)
    client = get_client()
    result = client.table("accounts").select("*").execute()
    return {"accounts": result.data}


@app.get("/data/accounts/{account_id}")
async def get_account(account_id: str, session: SessionContext = Depends(get_session)):
    # Customers can only see their own account
    if session.role == UserRole.CUSTOMER and session.account_id != account_id:
        raise HTTPException(status_code=403, detail="Access denied")
    client = get_client()
    result = client.table("accounts").select("*").eq("account_id", account_id).execute()
    if not result.data:
        raise HTTPException(status_code=404, detail="Account not found")
    return result.data[0]
