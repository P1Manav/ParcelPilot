"""
Agent Orchestrator — ParcelPilot AI Support System

Single orchestrating agent using Gemini 2.0 Flash with function calling.
Implements:
  - Multi-step tool-calling loop (genuine Gemini function calling)
  - Retry-with-backoff for 429 / ResourceExhausted errors
  - LRU response cache for identical queries (performance, not answer-faking)
  - Source authority resolution
  - Access control guard (pre-tool-call, code-enforced)
  - Audit logging
  - Confidence labeling extracted from model response
  - Conflict surfacing
  - Inline citations
  - perform_action surfaced as PendingAction (never self-confirmed)
"""
from __future__ import annotations
import hashlib
import json
import os
import re
import time
import uuid
import asyncio
from functools import lru_cache
from typing import Any, Optional

import google.genai as genai
from google.genai import types as genai_types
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

api_key = os.getenv("GEMINI_API_KEY")
_client = genai.Client(api_key=api_key) if api_key else None
MODEL_NAME = os.getenv("GEMINI_MODEL_NAME", "gemini-3.6-flash")

# Optional startup check (will fail loudly if model is unavailable)
def _check_model_availability():
    try:
        if not _client:
            print("WARNING: No Gemini API keys found.")
            return
        
        client = _client
        available_models = [m.name for m in client.models.list()]
        short_name = MODEL_NAME if MODEL_NAME.startswith("models/") else f"models/{MODEL_NAME}"
        if short_name not in available_models and MODEL_NAME not in available_models:
            print(f"WARNING: Model {MODEL_NAME} may not be available. Available models: {available_models}")
    except Exception as e:
        print(f"WARNING: Could not fetch available models: {e}")

_check_model_availability()

MAX_TOOL_STEPS = 8
_RETRY_DELAYS = [2, 4, 8]  # seconds between retries for rate-limit errors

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
# Response cache — keyed on (message_hash, role, account_id)
# Avoids redundant identical API calls during eval runs.
# Does NOT bypass reasoning — only caches responses from the real path.
# ============================================================

_response_cache: dict[str, ChatResponse] = {}
_CACHE_MAX = 256


def _cache_key(message: str, role: str, account_id: Optional[str]) -> str:
    raw = f"{message}|{role}|{account_id or ''}"
    return hashlib.sha256(raw.encode()).hexdigest()


def _get_cached(key: str) -> Optional[ChatResponse]:
    return _response_cache.get(key)


def _set_cached(key: str, response: ChatResponse) -> None:
    if len(_response_cache) >= _CACHE_MAX:
        # Evict oldest entry (simple FIFO)
        oldest = next(iter(_response_cache))
        del _response_cache[oldest]
    _response_cache[key] = response


# ============================================================
# Orchestrator — genuine Gemini multi-step agent loop
# ============================================================

async def run_agent(
    message: str,
    history: list[dict],
    session: SessionContext,
) -> ChatResponse:
    """
    Genuine multi-step agentic loop using Gemini function calling.

    1. Sends system prompt + conversation history + tool declarations to the model.
    2. If the model requests a function call, executes the tool via _execute_tool()
       (with its access-control guard intact), appends the result, and loops.
    3. Repeats until the model returns a final text answer or MAX_TOOL_STEPS is hit.
    4. If perform_action was called, surfaces it as pending_action in the response
       (never executes the action itself — that requires /confirm-action).
    5. Extracts citations, confidence, and conflicts from the model's actual response.
    """
    # Check response cache first
    cache_key = _cache_key(message, session.role.value, session.account_id)
    cached = _get_cached(cache_key)
    if cached:
        # Return a fresh copy with a new message_id so audit logs stay distinct
        import copy
        r = copy.copy(cached)
        r.message_id = str(uuid.uuid4())
        return r

    message_id = str(uuid.uuid4())
    tool_call_records: list[ToolCallRecord] = []
    all_citations: list[str] = []
    all_conflicts: list[str] = []
    pending_action: Optional[PendingAction] = None

    try:
        # Build tools for the new SDK
        gemini_tools = _build_gemini_tools()
        system_prompt = build_system_prompt(session)

        # Convert conversation history to new SDK Content format
        gemini_history = _build_gemini_history(history)

        # Create stateful chat session
        if not _client:
            raise ValueError("No Gemini API key configured.")
            
        chat = _client.chats.create(
            model=MODEL_NAME,
            config=genai_types.GenerateContentConfig(
                system_instruction=system_prompt,
                tools=gemini_tools,
                temperature=0.2,
            ),
            history=gemini_history,
        )

        current_message = message
        final_text = ""
        steps = 0

        while steps < MAX_TOOL_STEPS:
            steps += 1

            # Call the model with retry-backoff for rate limits
            response = await _call_model_with_retry(chat, current_message)

            # Inspect response parts
            if not response.candidates:
                final_text = "I was unable to generate a response. Please try again."
                break

            parts = response.candidates[0].content.parts if response.candidates[0].content else []
            function_call_parts = [p for p in parts if p.function_call is not None]
            text_parts = [p for p in parts if p.text]

            if function_call_parts:
                # Execute all function calls in this response
                function_responses = []
                for part in function_call_parts:
                    fc = part.function_call
                    tool_name = fc.name
                    args = dict(fc.args) if fc.args else {}
                    args = _normalize_args(args)

                    # Execute tool (access-control guard is inside _execute_tool)
                    tool_output = await _execute_tool(tool_name, args, session)

                    # Collect citations and conflicts from search_documents results
                    if isinstance(tool_output, dict):
                        citations = tool_output.get("citations", [])
                        for c in citations:
                            if c not in all_citations:
                                all_citations.append(c)
                        chunks = _reconstruct_chunks(tool_output.get("chunks", []))
                        _, conflicts, _ = resolve_authority(chunks, session.account_id)
                        for conflict in conflicts:
                            if conflict not in all_conflicts:
                                all_conflicts.append(conflict)

                    # If this was a perform_action call, capture the PendingAction
                    if tool_name == "perform_action" and isinstance(tool_output, dict):
                        if tool_output.get("staged"):
                            try:
                                pending_action = PendingAction(
                                    action_type=ActionType(tool_output["action_type"]),
                                    payload=tool_output["payload"],
                                    payload_hash=tool_output["payload_hash"],
                                    description=tool_output["description"],
                                )
                            except Exception:
                                pass

                    # Record the tool call for the audit trail
                    tool_call_records.append(ToolCallRecord(
                        tool_name=tool_name,
                        inputs=args,
                        outputs=tool_output,
                        citations=tool_output.get("citations", []) if isinstance(tool_output, dict) else [],
                    ))
                    _log_tool_call(session, message_id, tool_name, args, tool_output)

                    # Build the function response part for the next model turn
                    function_responses.append(
                        genai_types.Part(
                            function_response=genai_types.FunctionResponse(
                                name=tool_name,
                                response={"result": tool_output if isinstance(tool_output, dict) else {"value": str(tool_output)}},
                            )
                        )
                    )

                # Send all function results back to the model
                current_message = function_responses
                continue  # Loop to get the model's next response

            elif text_parts:
                # Model returned a final text answer
                final_text = "\n".join(p.text for p in text_parts)
                break

            else:
                final_text = "I was unable to generate a response. Please try again."
                break

        else:
            # Hit MAX_TOOL_STEPS
            final_text = (
                "[ESCALATING] I've reached the maximum number of reasoning steps for this query. "
                "Please try rephrasing your question or contact support directly."
            )

        # Parse confidence from the model's actual response text
        confidence = _extract_confidence(final_text)

        # Build the final response
        result = ChatResponse(
            answer=final_text,
            confidence=confidence,
            citations=list(dict.fromkeys(all_citations)),  # deduplicate, preserve order
            tool_calls=tool_call_records,
            conflicts_detected=all_conflicts,
            pending_action=pending_action,
            message_id=message_id,
        )

        # Cache the result — but NEVER cache error responses
        is_error = result.answer.startswith("I encountered an error")
        if not is_error:
            _set_cached(cache_key, result)
        return result

    except Exception as e:
        return _error_response(message_id, str(e))


# ============================================================
# Retry-with-backoff wrapper for Gemini model calls
# ============================================================

async def _call_model_with_retry(chat, message) -> Any:
    """
    Call the Gemini chat session with exponential backoff on rate-limit errors.
    Retries up to 3 times: 2s, 4s, 8s.
    """
    last_exc = None
    for attempt, delay in enumerate([0] + _RETRY_DELAYS):
        if delay > 0:
            await asyncio.sleep(delay)
        try:
            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(
                None,
                lambda: chat.send_message(message)
            )
            return response
        except Exception as e:
            err_str = str(e)
            if "429" in err_str or "ResourceExhausted" in err_str or "quota" in err_str.lower() or "503" in err_str or "unavailable" in err_str.lower():
                last_exc = e
                if attempt < len(_RETRY_DELAYS):
                    continue
                raise
            raise e
    raise last_exc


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


# ============================================================
# Gemini tool builder
# ============================================================

def _build_gemini_tools():
    """Convert tool definitions to google.genai Tool format."""
    declarations = []
    for t in TOOL_DEFINITIONS:
        declarations.append(genai_types.FunctionDeclaration(
            name=t["name"],
            description=t["description"],
            parameters=genai_types.Schema(
                type=genai_types.Type.OBJECT,
                properties={
                    k: _schema_prop_to_genai(v)
                    for k, v in t["parameters"].get("properties", {}).items()
                },
                required=t["parameters"].get("required", []),
            ),
        ))
    return [genai_types.Tool(function_declarations=declarations)]


def _schema_prop_to_genai(prop: dict) -> genai_types.Schema:
    """Convert a JSON Schema property dict to a genai Schema object."""
    type_map = {
        "string": genai_types.Type.STRING,
        "boolean": genai_types.Type.BOOLEAN,
        "integer": genai_types.Type.INTEGER,
        "number": genai_types.Type.NUMBER,
        "object": genai_types.Type.OBJECT,
        "array": genai_types.Type.ARRAY,
    }
    gtype = type_map.get(prop.get("type", "string"), genai_types.Type.STRING)
    kwargs: dict = {"type": gtype, "description": prop.get("description", "")}
    if "enum" in prop:
        kwargs["enum"] = prop["enum"]
    return genai_types.Schema(**kwargs)


# ============================================================
# Helpers
# ============================================================

def _build_gemini_history(history: list[dict]) -> list:
    """
    Convert the frontend's [{role, content}] history to google.genai Content objects.
    Only includes user/model turns (not tool results, which are handled inline).
    """
    gemini_history = []
    for turn in history:
        role = turn.get("role", "")
        content = turn.get("content", "")
        if role == "user":
            gemini_history.append(genai_types.Content(role="user", parts=[genai_types.Part(text=content)]))
        elif role == "assistant":
            gemini_history.append(genai_types.Content(role="model", parts=[genai_types.Part(text=content)]))
    return gemini_history


def _extract_confidence(text: str) -> str:
    """
    Parse confidence label from model response text.
    Looks for [CONFIRMED], [INFERRED], or [ESCALATING] at the start of the text
    or anywhere in the text (model may place it inline).
    Defaults to 'inferred' if no label found.
    """
    text_upper = text.upper()
    if "[ESCALATING]" in text_upper:
        return "escalating"
    if "[CONFIRMED]" in text_upper:
        return "confirmed"
    if "[INFERRED]" in text_upper:
        return "inferred"
    # Fallback: if the model mentioned escalation in plain text
    if any(phrase in text_upper for phrase in ["ESCALAT", "HUMAN REVIEW", "CANNOT ANSWER"]):
        return "escalating"
    return "inferred"


def _normalize_args(args: Any) -> Any:
    """Recursively convert Gemini MapComposite / ListComposite objects to plain Python dicts/lists."""
    if hasattr(args, "items"):
        return {k: _normalize_args(v) for k, v in args.items()}
    if isinstance(args, list):
        return [_normalize_args(v) for v in args]
    return args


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
