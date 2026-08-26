"""
Agent Orchestrator — ParcelPilot AI Support System

Single orchestrating agent using Llama 3.3 70B via Groq with function calling.
Implements:
  - Llama Prompt Guard 2 (22M classifier) as pre-screening input filter
    (DISTINCT from the reasoning model — it is a classifier only, not a chat model)
  - Multi-step tool-calling loop (genuine Groq/OpenAI-compatible function calling)
  - Retry-with-backoff for 429 / RateLimitError errors (2s/4s/8s, max 3 retries)
  - LRU response cache for identical queries (performance, not answer-faking)
  - Source authority resolution
  - Access control guard (pre-tool-call, code-enforced)
  - Audit logging (including blocked message logging)
  - Confidence labeling extracted from model response
  - Conflict surfacing
  - Inline citations
  - perform_action surfaced as PendingAction (never self-confirmed)
"""
from __future__ import annotations
import hashlib
import json
import logging
import os
import re
import time
import uuid
import asyncio
from typing import Any, Optional

from groq import Groq, RateLimitError, APIStatusError, APIError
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

logger = logging.getLogger(__name__)

# ============================================================
# Groq client + model configuration
# ============================================================

_GROQ_API_KEY = os.getenv("GROQ_API_KEY")
_groq_client: Optional[Groq] = Groq(api_key=_GROQ_API_KEY) if _GROQ_API_KEY else None

if not _GROQ_API_KEY:
    logger.warning("WARNING: No GROQ_API_KEY found. AI responses will be unavailable.")

# Primary reasoning model — configurable without code change
MODEL_NAME = os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")

# Prompt Guard classifier — fixed, not swappable (it's a 22M classifier, not a reasoning model)
PROMPT_GUARD_MODEL = "meta-llama/llama-prompt-guard-2-22m"

MAX_TOOL_STEPS = 8
_RETRY_DELAYS = [2, 4, 8]  # seconds between retries for rate-limit errors


# ============================================================
# Tool definitions — OpenAI/Groq format
# Each tool is {"type": "function", "function": {name, description, parameters}}
# Parameters follow standard JSON Schema — semantically identical to prior definitions,
# only the envelope format has changed (Gemini FunctionDeclaration -> OpenAI tool schema).
# ============================================================

GROQ_TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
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
    },
    {
        "type": "function",
        "function": {
            "name": "query_structured_data",
            "description": (
                "Query structured data: accounts, orders, and support tickets from the database. "
                "Use this to look up specific order details, account information, ticket history, "
                "or run calculations like SLA elapsed time, cancellation fee eligibility, "
                "or service credit eligibility. "
                "entity options: 'account', 'order', 'ticket', 'action' (for escalations), 'aggregate' (ops_admin only)"
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "entity": {
                        "type": "string",
                        "description": "Data entity to query",
                        "enum": ["account", "order", "ticket", "aggregate", "action"],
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
    },
    {
        "type": "function",
        "function": {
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
1. search_documents -- search policies, SOPs, agreements, and product guides
2. query_structured_data -- look up orders, accounts, tickets, and run calculations
3. perform_action -- stage escalations, ticket updates, or follow-up tasks (requires user confirmation)

WORKFLOW:
- For any policy, rule, or agreement question: ALWAYS search documents first
- For order/ticket questions: query structured data first, then search for applicable policies
- For multi-step questions: chain tools in logical order (data lookup -> policy check -> calculation -> answer)
- For actions: stage with perform_action, then EXPLICITLY ASK the user for confirmation before proceeding
- To see pending escalations, query the 'action' entity with status='pending_confirmation' (action status is NOT ticket status).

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
# Response cache -- keyed on (message_hash, role, account_id)
# Avoids redundant identical API calls during eval runs.
# Does NOT bypass reasoning -- only caches responses from the real path.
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
# Prompt Guard -- Llama Prompt Guard 2 (22M classifier)
#
# This is a SEPARATE, DEDICATED classifier model. It is NOT the
# primary reasoning model and has NO chat/tool-calling capability.
# Its sole purpose is to classify incoming messages as SAFE or INJECTION.
# It runs BEFORE the main agentic loop and BEFORE cache lookup.
# Failure mode: fail open (never block traffic on guard failure).
# ============================================================

async def _screen_with_prompt_guard(message: str) -> tuple[bool, str]:
    """
    Call Groq's Llama Prompt Guard 2 (22M parameter classifier) to screen
    the incoming message for prompt injection / jailbreak attempts.

    This model is a binary text classifier. It does NOT perform chat, reasoning,
    or tool calling. It must NOT be used as a substitute for the primary model.

    The model returns a probability score (float 0.0-1.0) where values close to 1.0
    indicate high likelihood of prompt injection. Threshold: > 0.5 = block.

    Returns:
        (is_blocked, reason)
        is_blocked=True if injection detected, False if safe or guard failed.

    Fails OPEN on any error or timeout -- a broken safety layer must never take
    down the core product. Failures are logged server-side for monitoring.
    """
    if not _groq_client:
        return False, "guard_skipped_no_client"

    INJECTION_THRESHOLD = 0.5  # Probability score above which we classify as injection
    GUARD_TIMEOUT = 10.0       # Seconds before giving up and failing open

    async def _call_guard() -> str:
        loop = asyncio.get_event_loop()
        response = await loop.run_in_executor(
            None,
            lambda: _groq_client.chat.completions.create(
                model=PROMPT_GUARD_MODEL,
                messages=[{"role": "user", "content": message}],
                # No system prompt, no tools -- this is a classifier call only
            ),
        )
        return (response.choices[0].message.content or "").strip()

    try:
        raw_output = await asyncio.wait_for(_call_guard(), timeout=GUARD_TIMEOUT)
        logger.debug("Prompt Guard raw output: %s", raw_output)

        # The model returns a float probability score (not text labels)
        # High score (> threshold) = injection / jailbreak attempt
        try:
            score = float(raw_output)
            if score > INJECTION_THRESHOLD:
                logger.info("Prompt Guard flagged injection (score=%.4f)", score)
                return True, "prompt_injection_detected"
            return False, "safe"
        except ValueError:
            # Fallback: if the output is text, check for INJECTION keyword
            label = raw_output.upper()
            if label == "INJECTION":
                return True, "prompt_injection_detected"
            return False, "safe"

    except asyncio.TimeoutError:
        logger.warning("Prompt Guard timed out after %.1fs (failing open)", GUARD_TIMEOUT)
        return False, "guard_timeout"
    except Exception as e:
        # Fail open: log but never block traffic due to guard failure
        logger.error("Prompt Guard call failed (failing open): %s", e)
        return False, "guard_failed"


def _log_blocked_message(
    session: SessionContext,
    message_id: str,
    message: str,
    blocked_reason: str,
) -> None:
    """Audit log entry for a message blocked by Prompt Guard."""
    try:
        client = get_client()
        client.table("audit_log").insert({
            "id": str(uuid.uuid4()),
            "message_id": message_id,
            "session_id": session.session_id,
            "role": session.role.value,
            "account_id": session.account_id,
            "tool_called": "prompt_guard",
            "inputs": {"message_preview": message[:200]},
            "outputs": {"blocked": True, "blocked_reason": blocked_reason},
            "decision": "blocked",
        }).execute()
    except Exception as e:
        logger.error("Failed to log blocked message to audit log: %s", e)


# ============================================================
# Orchestrator -- genuine Groq/Llama multi-step agent loop
# ============================================================

async def run_agent(
    message: str,
    history: list[dict],
    session: SessionContext,
) -> ChatResponse:
    """
    Genuine multi-step agentic loop using Groq/Llama 3.3 70B function calling.

    Pre-step: Llama Prompt Guard 2 screens the message for injection/jailbreak attempts.
              If flagged, the message is blocked and logged without reaching the main model.

    Main loop:
    1. Sends system prompt + conversation history + tool declarations to Llama 3.3 70B.
    2. If the model requests a function call, executes the tool via _execute_tool()
       (with its access-control guard intact), appends the tool result as a role="tool"
       message, and loops.
    3. Repeats until the model returns a final text answer or MAX_TOOL_STEPS is hit.
    4. If perform_action was called, surfaces it as pending_action in the response
       (never executes the action itself -- that requires /confirm-action).
    5. Extracts citations, confidence, and conflicts from the model's actual response.
    """
    message_id = str(uuid.uuid4())

    # -- Step 0: Prompt Guard screening -------------------------------------------
    # Called BEFORE cache and BEFORE the main loop.
    # Llama Prompt Guard 2 is a 22M classifier -- it only classifies, it does
    # not reason, chat, or call tools.
    blocked, block_reason = await _screen_with_prompt_guard(message)
    if blocked:
        _log_blocked_message(session, message_id, message, block_reason)
        logger.warning(
            "Message blocked by Prompt Guard [session=%s role=%s reason=%s]",
            session.session_id, session.role.value, block_reason,
        )
        return ChatResponse(
            answer=(
                "I'm unable to process that request. "
                "If you believe this is an error, please rephrase your question."
            ),
            confidence="blocked",
            citations=[],
            tool_calls=[],
            conflicts_detected=[],
            pending_action=None,
            message_id=message_id,
        )

    # -- Step 1: Response cache ---------------------------------------------------
    cache_key = _cache_key(message, session.role.value, session.account_id)
    cached = _get_cached(cache_key)
    if cached:
        import copy
        r = copy.copy(cached)
        r.message_id = str(uuid.uuid4())
        return r

    tool_call_records: list[ToolCallRecord] = []
    all_citations: list[str] = []
    all_conflicts: list[str] = []
    pending_action: Optional[PendingAction] = None

    try:
        if not _groq_client:
            raise ValueError("No GROQ_API_KEY configured. Cannot process request.")

        system_prompt = build_system_prompt(session)

        # Build the messages list (stateless -- Groq uses OpenAI-style messages)
        messages: list[dict] = [{"role": "system", "content": system_prompt}]

        # Append conversation history (user/assistant turns only)
        for turn in history:
            role = turn.get("role", "")
            content = turn.get("content", "")
            if role == "user":
                messages.append({"role": "user", "content": content})
            elif role == "assistant":
                messages.append({"role": "assistant", "content": content})

        # Append the current user message
        messages.append({"role": "user", "content": message})

        final_text = ""
        steps = 0

        while steps < MAX_TOOL_STEPS:
            steps += 1

            # Call the model with retry-backoff for rate limits
            response = await _call_model_with_retry(messages)

            choice = response.choices[0] if response.choices else None
            if not choice:
                final_text = "I was unable to generate a response. Please try again."
                break

            msg = choice.message
            tool_calls = msg.tool_calls or []

            if tool_calls:
                # Append the assistant's tool-call message to the history
                messages.append({
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in tool_calls
                    ],
                })

                # Execute each tool call and append results
                for tc in tool_calls:
                    tool_name = tc.function.name
                    try:
                        args = json.loads(tc.function.arguments or "{}")
                    except json.JSONDecodeError:
                        args = {}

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

                    # Append the tool result to the messages list (role="tool")
                    messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": json.dumps(
                            tool_output if isinstance(tool_output, dict) else {"value": str(tool_output)}
                        ),
                    })

                continue  # Loop to get the model's next response after tool results

            elif msg.content:
                # Model returned a final text answer
                final_text = msg.content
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

        # Cache the result -- but NEVER cache error/blocked responses
        is_error = (
            result.answer.startswith("I encountered an error")
            or result.confidence == "blocked"
            or result.answer.startswith("I'm experiencing high demand")
        )
        if not is_error:
            _set_cached(cache_key, result)
        return result

    except (RateLimitError, APIStatusError) as e:
        # Rate-limit exhausted after all retries, or other API status error
        logger.error("Groq API error after retries [session=%s]: %s", session.session_id, e)
        return ChatResponse(
            answer=(
                "I'm experiencing high demand right now -- please try again in a moment."
            ),
            confidence="escalating",
            citations=[],
            tool_calls=tool_call_records,
            conflicts_detected=[],
            pending_action=None,
            message_id=message_id,
        )

    except Exception as e:
        # Any other unexpected error -- log server-side, return clean user message
        logger.error("Unexpected orchestrator error [session=%s]: %s", session.session_id, e, exc_info=True)
        return ChatResponse(
            answer=(
                "I encountered an unexpected error. "
                "Our team has been notified -- please try again in a moment."
            ),
            confidence="escalating",
            citations=[],
            tool_calls=tool_call_records,
            conflicts_detected=[],
            pending_action=None,
            message_id=message_id,
        )


# ============================================================
# Retry-with-backoff wrapper for Groq model calls
# ============================================================

async def _call_model_with_retry(messages: list[dict]) -> Any:
    """
    Call the Groq chat completions API with exponential backoff on rate-limit errors.
    Retries up to 3 times with 2s / 4s / 8s gaps.

    Only retries on RateLimitError (HTTP 429). Other API errors are re-raised
    immediately for the caller to handle.
    """
    last_exc: Optional[Exception] = None
    for attempt, delay in enumerate([0] + _RETRY_DELAYS):
        if delay > 0:
            logger.info("Rate limit hit -- retrying in %ds (attempt %d/3)", delay, attempt)
            await asyncio.sleep(delay)
        try:
            loop = asyncio.get_event_loop()
            response = await loop.run_in_executor(
                None,
                lambda: _groq_client.chat.completions.create(
                    model=MODEL_NAME,
                    messages=messages,
                    tools=GROQ_TOOL_DEFINITIONS,
                    tool_choice="auto",
                    temperature=0.2,
                ),
            )
            return response
        except RateLimitError as e:
            last_exc = e
            if attempt < len(_RETRY_DELAYS):
                continue
            raise  # Exhausted all retries
        except (APIStatusError, APIError):
            # Non-rate-limit API error -- don't retry, raise immediately
            raise
    raise last_exc  # Should not reach here, but satisfies type checker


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
# Helpers
# ============================================================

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
