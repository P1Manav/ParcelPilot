"""
Agent Orchestrator — ParcelPilot AI Support System

Single orchestrating agent using Gemini 1.5 Flash with function calling.
Implements:
  - Multi-step tool-calling loop
  - Source authority resolution
  - Access control guard (pre-tool-call)
  - Audit logging
  - Confidence labeling
  - Conflict surfacing
  - Inline citations
"""
from __future__ import annotations
import json
import os
import uuid
import time
import asyncio
from typing import Any, Optional

import google.generativeai as genai
from dotenv import load_dotenv

from backend.agent.source_authority import (
    build_authority_system_prompt,
    resolve_authority,
    format_citations,
    SourceChunk,
    AuthorityTier,
)
from backend.agent.tools.search_documents import search_documents
from backend.agent.tools.query_structured_data import query_structured_data
from backend.agent.tools.perform_action import perform_action
from backend.models.schemas import (
    SessionContext,
    UserRole,
    ToolCallRecord,
    ChatResponse,
    PendingAction,
    ActionType,
)
from backend.db.supabase_client import get_client

load_dotenv()

genai.configure(api_key=os.getenv("GEMINI_API_KEY"))

MAX_TOOL_STEPS = 8

# ============================================================
# Tool definitions for Gemini function calling
# ============================================================

TOOL_DEFINITIONS = [
    {
        "name": "search_documents",
        "description": (
            "Search the ParcelPilot document library (policies, SOPs, enterprise agreements, "
            "product guides) using semantic search. Use this to answer questions about rules, "
            "policies, SLAs, cancellation terms, service credits, or contract-specific terms. "
            "Always search documents before answering policy or agreement questions."
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Natural language search query describing what to look for",
                },
                "include_deprecated": {
                    "type": "boolean",
                    "description": "Set true ONLY if user explicitly asks about old/previous policies",
                },
                "doc_type_filter": {
                    "type": "string",
                    "description": "Optional: filter by doc type. One of: policy, sop, agreement, ops_guide",
                    "enum": ["policy", "sop", "agreement", "ops_guide"],
                },
            },
            "required": ["query"],
        },
    },
    {
        "name": "query_structured_data",
        "description": (
            "Query structured data: accounts, orders, and support tickets from the database. "
            "Use this to look up specific order details, account information, ticket history, "
            "or run calculations like SLA elapsed time, cancellation fee eligibility, "
            "or service credit eligibility. "
            "entity options: 'account', 'order', 'ticket', 'aggregate' (ops_admin only)"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "entity": {
                    "type": "string",
                    "description": "Data entity to query",
                    "enum": ["account", "order", "ticket", "aggregate"],
                },
                "filters": {
                    "type": "object",
                    "description": (
                        "Filter conditions as key-value pairs. Examples: "
                        "{'order_id': 'ORD-1001'}, {'account_id': 'ACC-001'}, "
                        "{'status': 'open'}, {'agg_type': 'sla_breach_risk'}"
                    ),
                },
                "calc": {
                    "type": "string",
                    "description": (
                        "Optional calculation to run. One of: "
                        "'sla_hours_elapsed', 'service_credit_eligible', 'cancellation_fee'"
                    ),
                },
            },
            "required": ["entity", "filters"],
        },
    },
    {
        "name": "perform_action",
        "description": (
            "Stage a state-changing action for user confirmation. "
            "IMPORTANT: This does NOT execute the action immediately. "
            "It stages it and returns a confirmation request to show the user. "
            "You MUST present the confirmation details to the user and wait for their explicit approval. "
            "Action types: 'create_escalation', 'update_ticket', 'create_follow_up_task'"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "action_type": {
                    "type": "string",
                    "description": "Type of action to perform",
                    "enum": ["create_escalation", "update_ticket", "create_follow_up_task"],
                },
                "payload": {
                    "type": "object",
                    "description": (
                        "Action-specific payload. "
                        "For escalation: {ticket_id, reason, priority, reasoning_trail}. "
                        "For update_ticket: {ticket_id, field, new_value}. "
                        "For follow_up_task: {title, description, due_date, assigned_to}"
                    ),
                },
                "description": {
                    "type": "string",
                    "description": "Human-readable description of what this action will do",
                },
            },
            "required": ["action_type", "payload"],
        },
    },
]


# ============================================================
# System prompt
# ============================================================

def build_system_prompt(session: SessionContext) -> str:
    role_context = {
        UserRole.CUSTOMER: (
            f"You are a customer support agent for ParcelPilot. "
            f"The customer has account ID: {session.account_id}. "
            f"You can ONLY access data and information for this account. "
            f"Never expose data from other accounts."
        ),
        UserRole.OPS_AGENT: (
            "You are an internal ParcelPilot operations support agent. "
            "You can access all customer data and support tickets to help resolve issues."
        ),
        UserRole.OPS_ADMIN: (
            "You are a ParcelPilot operations administrator. "
            "You have full access to all data including cross-account aggregates and analytics."
        ),
    }[session.role]

    return f"""You are the ParcelPilot AI Support Assistant.

ROLE CONTEXT:
{role_context}

CAPABILITIES:
You have three tools available:
1. search_documents — search policies, SOPs, agreements, and product guides
2. query_structured_data — look up orders, accounts, tickets, and run calculations
3. perform_action — stage escalations, ticket updates, or follow-up tasks (requires user confirmation)

WORKFLOW:
- For any policy, rule, or agreement question: ALWAYS search documents first
- For order/ticket questions: query structured data first, then search for applicable policies
- For multi-step questions: chain tools in logical order (data lookup → policy check → calculation → answer)
- For actions: stage with perform_action, then EXPLICITLY ASK the user for confirmation before proceeding

{build_authority_system_prompt()}

RESPONSE FORMAT:
- Always cite your sources at the end of your answer
- Start with a confidence indicator: [CONFIRMED] / [INFERRED] / [ESCALATING]
- If you surface a conflict between sources, explain it clearly
- If you use historical ticket data, flag it as "may be incorrect"
- If a question requires human judgment or you're uncertain: escalate, don't guess

ESCALATION:
When escalating, use the perform_action tool to create an escalation with:
- A summary of the question
- All relevant data you've already found
- The reason human review is needed
This way the human agent doesn't need to redo your research.
""".strip()


# ============================================================
# Orchestrator
# ============================================================

async def run_agent(
    message: str,
    history: list[dict],
    session: SessionContext,
) -> ChatResponse:
    """
    Main agent loop. Returns a ChatResponse with answer, citations, tool call records.
    """
    message_id = str(uuid.uuid4())
    tool_call_records: list[ToolCallRecord] = []
    all_citations: list[str] = []
    all_conflicts: list[str] = []
    pending_action: Optional[PendingAction] = None

    # Build message history for Gemini
    gemini_history = []
    for h in history:
        role = "user" if h["role"] == "user" else "model"
        gemini_history.append({"role": role, "parts": [h["content"]]})

    model = genai.GenerativeModel(
        model_name="gemini-flash-latest",
        system_instruction=build_system_prompt(session),
        tools=_build_gemini_tools(),
    )

    chat = model.start_chat(history=gemini_history)

    current_message = message
    final_answer = None
    confidence = "confirmed"
    steps = 0

    while steps < MAX_TOOL_STEPS:
        steps += 1

        try:
            response = await asyncio.to_thread(
                chat.send_message,
                current_message,
                generation_config={"temperature": 0.1},
            )
        except Exception as e:
            return _error_response(message_id, str(e))

        # Check if the model wants to call tools
        tool_calls_in_response = []
        text_parts = []

        for candidate in response.candidates:
            for part in candidate.content.parts:
                if hasattr(part, "function_call") and part.function_call.name:
                    tool_calls_in_response.append(part.function_call)
                elif hasattr(part, "text") and part.text:
                    text_parts.append(part.text)

        if not tool_calls_in_response:
            # Model is done — extract final answer
            final_answer = "\n".join(text_parts) if text_parts else "I was unable to generate a response."
            break

        # Execute tool calls
        tool_results = []
        for fc in tool_calls_in_response:
            tool_name = fc.name
            args = dict(fc.args)

            # Execute the tool with access control
            tool_output = await _execute_tool(tool_name, args, session)

            # Collect citations from document search
            if tool_name == "search_documents" and isinstance(tool_output, dict):
                citations = tool_output.get("citations", [])
                all_citations.extend(c for c in citations if c not in all_citations)

                # Check for conflicts using authority resolution
                chunks = _reconstruct_chunks(tool_output.get("chunks", []))
                _, conflicts, should_escalate = resolve_authority(chunks, session.account_id)
                all_conflicts.extend(conflicts)
                if should_escalate:
                    confidence = "escalating"

            # Handle pending action from perform_action tool
            if tool_name == "perform_action" and isinstance(tool_output, dict):
                if tool_output.get("staged"):
                    pending_action = PendingAction(
                        action_type=ActionType(tool_output["action_type"]),
                        payload=tool_output["payload"],
                        payload_hash=tool_output["payload_hash"],
                        description=tool_output["description"],
                    )

            # Record for audit + UI timeline
            tool_call_records.append(ToolCallRecord(
                tool_name=tool_name,
                inputs=args,
                outputs=tool_output,
                citations=tool_output.get("citations", []) if isinstance(tool_output, dict) else [],
            ))

            # Log to audit log
            _log_tool_call(
                session=session,
                message_id=message_id,
                tool_name=tool_name,
                inputs=args,
                outputs=tool_output,
            )

            tool_results.append({
                "function_response": {
                    "name": tool_name,
                    "response": tool_output,
                }
            })

        # Send tool results back to model
        current_message = tool_results

    if not final_answer:
        final_answer = "I was unable to complete the request within the allowed steps. Please try rephrasing."
        confidence = "escalating"

    # Determine confidence from answer text
    if "[CONFIRMED]" in final_answer:
        confidence = "confirmed"
    elif "[INFERRED]" in final_answer:
        confidence = "inferred"
    elif "[ESCALATING]" in final_answer or pending_action:
        confidence = "escalating"

    return ChatResponse(
        answer=final_answer,
        confidence=confidence,
        citations=list(set(all_citations)),
        tool_calls=tool_call_records,
        conflicts_detected=all_conflicts,
        pending_action=pending_action,
        message_id=message_id,
    )


# ============================================================
# Tool dispatcher with access control guard
# ============================================================

async def _execute_tool(
    tool_name: str,
    args: dict[str, Any],
    session: SessionContext,
) -> Any:
    """
    Execute a tool with pre-call access control guard.
    The guard runs BEFORE the tool executes, independent of model instructions.
    """
    if tool_name == "search_documents":
        return search_documents(
            query=args.get("query", ""),
            session=session,
            include_deprecated=args.get("include_deprecated", False),
            doc_type_filter=args.get("doc_type_filter"),
        )

    elif tool_name == "query_structured_data":
        # GUARD: validate entity access
        entity = args.get("entity", "")
        if entity == "aggregate" and session.role == UserRole.CUSTOMER:
            return {"error": "Access denied: customers cannot run aggregate queries", "blocked": True}

        return query_structured_data(
            entity=entity,
            filters=args.get("filters", {}),
            session=session,
            calc=args.get("calc"),
        )

    elif tool_name == "perform_action":
        return perform_action(
            action_type=args.get("action_type", ""),
            payload=args.get("payload", {}),
            session=session,
            description=args.get("description", ""),
        )

    return {"error": f"Unknown tool: {tool_name}"}


def _build_gemini_tools():
    """Convert tool definitions to Gemini Tool format."""
    from google.generativeai.types import Tool, FunctionDeclaration
    declarations = []
    for t in TOOL_DEFINITIONS:
        declarations.append(FunctionDeclaration(
            name=t["name"],
            description=t["description"],
            parameters=t["parameters"],
        ))
    return [Tool(function_declarations=declarations)]


def _reconstruct_chunks(raw_chunks: list[dict]) -> list[SourceChunk]:
    """Rebuild SourceChunk objects from serialized tool output."""
    chunks = []
    for c in raw_chunks:
        try:
            chunks.append(SourceChunk(
                content=c.get("content", ""),
                source_file=c.get("source", ""),
                tier=AuthorityTier(c.get("tier", 1)),
                status="deprecated" if c.get("is_deprecated") else "current",
                doc_type="unknown",
                display_name=c.get("source", ""),
                owner_account_id=c.get("owner_account_id"),
                score=c.get("score", 0.0),
            ))
        except Exception:
            continue
    return chunks


def _log_tool_call(
    session: SessionContext,
    message_id: str,
    tool_name: str,
    inputs: dict,
    outputs: Any,
) -> None:
    """Append-only audit log entry."""
    try:
        client = get_client()
        client.table("audit_log").insert({
            "id": str(uuid.uuid4()),
            "message_id": message_id,
            "session_id": session.session_id,
            "role": session.role.value,
            "account_id": session.account_id,
            "tool_called": tool_name,
            "inputs": inputs,
            "outputs": outputs if isinstance(outputs, dict) else {"result": str(outputs)},
            "decision": "tool_executed",
        }).execute()
    except Exception:
        pass  # Audit log failure should never break the main flow


def _error_response(message_id: str, error: str) -> ChatResponse:
    return ChatResponse(
        answer=f"I encountered an error processing your request: {error}. Please try again.",
        confidence="escalating",
        citations=[],
        tool_calls=[],
        conflicts_detected=[],
        pending_action=None,
        message_id=message_id,
    )
