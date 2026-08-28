"""
ParcelPilot AI Support System — FastAPI Backend
"""
from __future__ import annotations
import os
import uuid
import json
import asyncio
from typing import Any, Optional

from fastapi import FastAPI, Depends, HTTPException, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
from dotenv import load_dotenv

from backend.auth.session import get_session, require_ops
from backend.models.schemas import (
    ChatRequest, ChatResponse, ConfirmActionRequest, ConfirmActionResponse,
    FeedbackRequest, SessionContext, UserRole,
    ConversationRecord, ConversationMessage,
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
    allow_origins=CORS_ORIGINS,  # Restricted to explicitly allowed origins
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["*"],
)

# Mount auth router
from backend.auth.router import router as auth_router
app.include_router(auth_router)


# ============================================================
# Health check
# ============================================================

@app.on_event("startup")
async def auto_ingest_docs():
    import chromadb
    from backend.ingestion.pdf_ingest import ingest_all_pdfs, CHROMA_PERSIST_DIR, COLLECTION_NAME
    import backend.ingestion.state as state
    try:
        client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
        try:
            collection = client.get_collection(name=COLLECTION_NAME)
            count = collection.count()
        except Exception:
            count = 0
            
        if count == 0:
            print("Vector store empty on boot — running ingestion in background...")
            state.ingestion_status = "running"
            asyncio.create_task(run_ingestion_background())
        else:
            print(f"Vector store has {count} documents on boot.")
            state.ingestion_status = "ready"
    except Exception as e:
        print(f"FAILED to run auto-ingestion on boot: {e}")
        state.ingestion_status = "failed"
        state.ingestion_error = str(e)

async def run_ingestion_background():
    import backend.ingestion.state as state
    from backend.ingestion.pdf_ingest import ingest_all_pdfs
    try:
        print("Ingestion started (background)...")
        stats = await asyncio.to_thread(ingest_all_pdfs)
        state.ingestion_status = "ready"
        print(f"Ingestion complete: {stats.get('total_chunks', 0)} chunks")
    except Exception as e:
        state.ingestion_status = "failed"
        state.ingestion_error = str(e)
        print(f"Ingestion failed: {e}")

@app.get("/health")
async def health():
    return {"status": "ok", "service": "parcelpilot-ai-support"}

@app.get("/health/documents")
async def health_documents():
    import chromadb
    from backend.ingestion.pdf_ingest import CHROMA_PERSIST_DIR, COLLECTION_NAME
    import backend.ingestion.state as state
    try:
        client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
        try:
            collection = client.get_collection(name=COLLECTION_NAME)
            count = collection.count()
        except Exception:
            count = 0
        return {"status": state.ingestion_status, "document_count": count}
    except Exception as e:
        return {"status": "error", "document_count": 0, "detail": str(e)}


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
    Persists messages to Supabase if conv_id is provided.
    """
    # Override session from request body if provided (for easier frontend testing)
    effective_session = request.session or session

    response = await run_agent(
        message=request.message,
        history=[h.model_dump() for h in request.history],
        session=effective_session,
    )

    # Persist user message + assistant response if conv_id is provided
    if request.conv_id:
        _persist_messages(
            conv_id=request.conv_id,
            user_message=request.message,
            assistant_response=response,
        )
        # Update conversation title from first user message and updated_at
        _update_conversation_meta(request.conv_id, request.message)

    return response


def _persist_messages(conv_id: str, user_message: str, assistant_response: ChatResponse) -> None:
    """Persist a user+assistant message pair to Supabase."""
    try:
        client = get_client()
        now_str = "now()"

        # User message
        client.table("messages").insert({
            "id": str(uuid.uuid4()),
            "conv_id": conv_id,
            "role": "user",
            "content": user_message,
            "metadata": {},
        }).execute()

        # Assistant message with full metadata
        metadata = {
            "confidence": assistant_response.confidence,
            "citations": assistant_response.citations,
            "conflicts_detected": assistant_response.conflicts_detected,
            "tool_calls": [tc.model_dump() for tc in assistant_response.tool_calls],
            "pending_action": assistant_response.pending_action.model_dump() if assistant_response.pending_action else None,
        }
        client.table("messages").insert({
            "id": assistant_response.message_id,
            "conv_id": conv_id,
            "role": "assistant",
            "content": assistant_response.answer,
            "metadata": metadata,
        }).execute()
    except Exception:
        pass  # Persistence failure should never break the chat response


def _update_conversation_meta(conv_id: str, first_message: str) -> None:
    """Update conversation updated_at; set title from first message if not set."""
    try:
        client = get_client()
        # Get current conversation
        result = client.table("conversations").select("title").eq("id", conv_id).execute()
        if result.data:
            updates: dict[str, Any] = {"updated_at": "now()"}
            if not result.data[0].get("title"):
                # Truncate to 60 chars for title
                updates["title"] = first_message[:60] + ("…" if len(first_message) > 60 else "")
            client.table("conversations").update(updates).eq("id", conv_id).execute()
    except Exception:
        pass


# ============================================================
# Conversation management endpoints
# ============================================================

@app.post("/conversations")
async def create_conversation(
    session: SessionContext = Depends(get_session),
):
    """Create a new conversation record. Returns the conversation id."""
    try:
        client = get_client()
        conv_id = str(uuid.uuid4())
        client.table("conversations").insert({
            "id": conv_id,
            "session_id": session.session_id,
            "role": session.role.value,
            "account_id": session.account_id,
            "title": None,
        }).execute()
        return {"id": conv_id}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/conversations")
async def list_conversations(
    session: SessionContext = Depends(get_session),
):
    """List conversations for the current role + account."""
    try:
        client = get_client()
        q = (
            client.table("conversations")
            .select("*")
            .eq("role", session.role.value)
            .order("updated_at", desc=True)
            .limit(50)
        )
        # Scope by account_id for customer role
        if session.role == UserRole.CUSTOMER and session.account_id:
            q = q.eq("account_id", session.account_id)
        result = q.execute()
        return {"conversations": result.data}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/conversations/{conv_id}/messages")
async def get_conversation_messages(
    conv_id: str,
    session: SessionContext = Depends(get_session),
):
    """Get all messages for a conversation, with access control."""
    try:
        client = get_client()

        # Verify conversation belongs to a session with matching role/account
        conv_result = client.table("conversations").select("*").eq("id", conv_id).execute()
        if not conv_result.data:
            raise HTTPException(status_code=404, detail="Conversation not found")

        conv = conv_result.data[0]
        # Customers can only access their own account's conversations
        if session.role == UserRole.CUSTOMER:
            if conv.get("account_id") != session.account_id:
                raise HTTPException(status_code=403, detail="Access denied")

        messages_result = (
            client.table("messages")
            .select("*")
            .eq("conv_id", conv_id)
            .order("created_at", desc=False)
            .execute()
        )
        return {
            "conv_id": conv_id,
            "conversation": conv,
            "messages": messages_result.data,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.delete("/conversations/{conv_id}")
async def delete_conversation(
    conv_id: str,
    session: SessionContext = Depends(get_session),
):
    """Delete a conversation and all its messages (CASCADE)."""
    try:
        client = get_client()

        # Verify ownership
        conv_result = client.table("conversations").select("*").eq("id", conv_id).execute()
        if not conv_result.data:
            raise HTTPException(status_code=404, detail="Conversation not found")

        conv = conv_result.data[0]
        if session.role == UserRole.CUSTOMER:
            if conv.get("account_id") != session.account_id:
                raise HTTPException(status_code=403, detail="Access denied")

        client.table("conversations").delete().eq("id", conv_id).execute()
        return {"success": True, "deleted_conv_id": conv_id}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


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
        reject_action(request.session_id, request.payload_hash)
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
    """Run proactive issue detection and return alerts with aggregate summary."""
    require_ops(session, UserRole.OPS_AGENT)
    alerts = detect_all_issues()
    return {
        "alerts": [a.model_dump() for a in alerts],
        "count": len(alerts),
        "summary": _compute_issues_summary(alerts),
    }


@app.post("/admin/run-detection")
async def run_detection(
    background_tasks: BackgroundTasks,
    session: SessionContext = Depends(get_session),
):
    """Trigger proactive detection job on-demand."""
    require_ops(session, UserRole.OPS_ADMIN)
    alerts = detect_all_issues()
    return {
        "triggered": True,
        "alerts": [a.model_dump() for a in alerts],
        "count": len(alerts),
        "summary": _compute_issues_summary(alerts),
    }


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
        q = client.table("audit_log").select("*").order("created_at", desc=True)
        if session.role == UserRole.OPS_AGENT:
            q = q.eq("session_id", session.session_id)
        result = q.range(offset, offset + limit - 1).execute()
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
# Internal helpers
# ============================================================

def _compute_issues_summary(alerts: list) -> dict:
    """
    Derive aggregate KPI numbers from the current alert list and DB views.

    sla_breaches_24h   — live count from v_dashboard_kpis view
    sla_approaching_24h — total approaching tickets across sla_approaching alerts.
    pending_escalations — live count from v_dashboard_kpis view
    """
    sla_approaching = sum(
        a.metadata.get("approaching_count", 0)
        for a in alerts
        if a.alert_type == "sla_approaching"
    )

    # Live count from DB views — structural guarantee that UI matches chatbot
    pending_escalations = 0
    sla_breaches = 0
    try:
        client = get_client()
        result = client.table("v_dashboard_kpis").select("*").execute()
        if result.data:
            pending_escalations = result.data[0].get("pending_escalations", 0)
            sla_breaches = result.data[0].get("sla_breaches_24h", 0)
    except Exception:
        pass  # Non-fatal: leave as 0 if DB unavailable

    return {
        "sla_breaches_24h": sla_breaches,
        "sla_approaching_24h": sla_approaching,
        "pending_escalations": pending_escalations,
    }


# ============================================================
# Data endpoints (for internal ops use)
# ============================================================

@app.get("/data/accounts")
async def list_accounts(session: SessionContext = Depends(get_session)):
    require_ops(session, UserRole.OPS_ADMIN)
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
