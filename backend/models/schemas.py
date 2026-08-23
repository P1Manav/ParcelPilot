"""
Pydantic models / schemas for the ParcelPilot AI system.
"""
from __future__ import annotations
from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field


# ---------------------------------------------------------------------------
# Session / Auth
# ---------------------------------------------------------------------------

class UserRole(str, Enum):
    CUSTOMER = "customer"
    OPS_AGENT = "ops_agent"
    OPS_ADMIN = "ops_admin"


class SessionContext(BaseModel):
    """Mocked session context injected per request."""
    role: UserRole
    account_id: Optional[str] = None  # required for customer role
    user_id: str = "anonymous"
    session_id: str = "default-session"


# ---------------------------------------------------------------------------
# Chat
# ---------------------------------------------------------------------------

class ChatMessage(BaseModel):
    role: str  # "user" | "assistant"
    content: str


class ChatRequest(BaseModel):
    message: str
    history: list[ChatMessage] = Field(default_factory=list)
    session: SessionContext
    conv_id: Optional[str] = None  # If provided, persists this message to that conversation


# ---------------------------------------------------------------------------
# Conversations (chat persistence)
# ---------------------------------------------------------------------------

class ConversationRecord(BaseModel):
    id: str
    session_id: str
    role: str
    account_id: Optional[str]
    title: Optional[str]
    created_at: str
    updated_at: str


class ConversationMessage(BaseModel):
    id: str
    conv_id: str
    role: str  # "user" | "assistant"
    content: str
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class ToolCallRecord(BaseModel):
    tool_name: str
    inputs: dict[str, Any]
    outputs: Any
    citations: list[str] = Field(default_factory=list)


class ChatResponse(BaseModel):
    answer: str
    confidence: str  # "confirmed" | "inferred" | "escalating"
    citations: list[str] = Field(default_factory=list)
    tool_calls: list[ToolCallRecord] = Field(default_factory=list)
    conflicts_detected: list[str] = Field(default_factory=list)
    pending_action: Optional[PendingAction] = None
    message_id: str


# ---------------------------------------------------------------------------
# Actions
# ---------------------------------------------------------------------------

class ActionType(str, Enum):
    CREATE_ESCALATION = "create_escalation"
    UPDATE_TICKET = "update_ticket"
    CREATE_FOLLOW_UP_TASK = "create_follow_up_task"


class PendingAction(BaseModel):
    action_type: ActionType
    payload: dict[str, Any]
    payload_hash: str
    description: str  # Human-readable summary shown to user before confirmation


class ConfirmActionRequest(BaseModel):
    session_id: str
    payload_hash: str
    confirm: bool


class ConfirmActionResponse(BaseModel):
    success: bool
    action_id: Optional[str] = None
    message: str


# ---------------------------------------------------------------------------
# Feedback
# ---------------------------------------------------------------------------

class FeedbackRequest(BaseModel):
    message_id: str
    rating: int  # 1 = thumbs up, -1 = thumbs down
    session: SessionContext


# ---------------------------------------------------------------------------
# Admin
# ---------------------------------------------------------------------------

class IssueAlert(BaseModel):
    alert_type: str  # "complaint_spike" | "sla_breach" | "sla_approaching" | "pattern"
    severity: str    # "low" | "medium" | "high" | "critical"
    title: str
    description: str
    affected_accounts: list[str] = Field(default_factory=list)
    affected_tickets: list[str] = Field(default_factory=list)
    detected_at: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class AuditLogEntry(BaseModel):
    id: str
    session_id: str
    role: str
    account_id: Optional[str]
    tool_called: str
    inputs: dict[str, Any]
    outputs: Any
    decision: str  # "answered" | "escalated" | "action_taken" | "blocked"
    citations: list[str]
    created_at: str


# Resolve forward reference
ChatResponse.model_rebuild()
