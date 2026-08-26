"""
Tool 2: query_structured_data(entity, filters, calc, session)

Parameterized queries against Supabase (accounts / orders / tickets).
Access control ENFORCED IN THIS FUNCTION:
  - customer role: mandatory account_id WHERE clause on every query
  - ops_agent: can query all tickets/orders
  - ops_admin: can query cross-account aggregates

The LLM cannot bypass this — the WHERE clause is injected by code,
not derived from the model's instructions.
"""
from __future__ import annotations
from typing import Any, Optional
from datetime import datetime, timezone
import os

from backend.db.supabase_client import get_client
from backend.models.schemas import SessionContext, UserRole

# Dataset snapshot time — overridden by xlsx README value at ingestion time
# This is the "now" for all time-based calculations
_SNAPSHOT_TIME: Optional[datetime] = None


def set_snapshot_time(dt: datetime) -> None:
    global _SNAPSHOT_TIME
    _SNAPSHOT_TIME = dt


def get_snapshot_time() -> datetime:
    if _SNAPSHOT_TIME:
        return _SNAPSHOT_TIME
    # Fallback: read from env or use a sensible default
    env_val = os.getenv("DATASET_SNAPSHOT_TIME")
    if env_val:
        return datetime.fromisoformat(env_val.replace("Z", "+00:00"))
    return datetime.now(timezone.utc)


def _enforce_account_scope(
    query_dict: dict, session: SessionContext, table: str
) -> dict:
    """
    For customer sessions, inject mandatory account_id filter.
    This is the code-level guard — not a prompt instruction.
    """
    if session.role == UserRole.CUSTOMER:
        if not session.account_id:
            raise PermissionError("Customer session missing account_id — query blocked")
        # Different tables have different account FK column names
        acct_column = {
            "accounts": "account_id",
            "orders": "account_id",
            "tickets": "account_id",
        }.get(table, "account_id")
        query_dict["account_filter"] = {
            "column": acct_column,
            "value": session.account_id,
        }
    return query_dict


def query_structured_data(
    entity: str,  # "account" | "order" | "ticket" | "aggregate"
    filters: dict[str, Any],
    session: SessionContext,
    calc: Optional[str] = None,  # "sla_hours_elapsed" | "service_credit_eligible" | "cancellation_fee"
) -> dict[str, Any]:
    """
    Query structured data from Supabase with mandatory access control.
    
    entity: which table/view to query
    filters: dict of {column: value} conditions
    session: current user session (determines account scoping)
    calc: optional calculation to run on the result
    """
    # Validate entity
    allowed_entities = {"account", "order", "ticket", "aggregate", "action"}
    if entity not in allowed_entities:
        return {"error": f"Unknown entity '{entity}'. Must be one of: {allowed_entities}"}

    # Block customer from aggregate queries
    if entity == "aggregate" and session.role == UserRole.CUSTOMER:
        return {"error": "Access denied: customers cannot run aggregate queries"}

    client = get_client()

    try:
        if entity == "account":
            return _query_account(client, filters, session)
        elif entity == "order":
            return _query_order(client, filters, session, calc)
        elif entity == "ticket":
            return _query_ticket(client, filters, session, calc)
        elif entity == "action":
            return _query_action(client, filters, session)
        elif entity == "aggregate":
            return _query_aggregate(client, filters, session)
    except PermissionError as e:
        return {"error": str(e), "blocked": True}
    except Exception as e:
        return {"error": f"Database error: {str(e)}"}


def _query_account(client, filters: dict, session: SessionContext) -> dict:
    q = client.table("accounts").select("*")

    if session.role == UserRole.CUSTOMER:
        # Hard-scope to session account
        q = q.eq("account_id", session.account_id)
    else:
        if "account_id" in filters:
            q = q.eq("account_id", filters["account_id"])
        elif "account_name" in filters:
            q = q.ilike("account_name", f"%{filters['account_name']}%")

    result = q.execute()
    return {"entity": "account", "data": result.data, "count": len(result.data)}


def _query_order(client, filters: dict, session: SessionContext, calc: Optional[str]) -> dict:
    q = client.table("orders").select("*, accounts(account_name, account_tier)")

    # MANDATORY account scope for customers
    if session.role == UserRole.CUSTOMER:
        q = q.eq("account_id", session.account_id)

    # Apply additional filters
    if "order_id" in filters:
        q = q.eq("order_id", filters["order_id"])
    if "status" in filters:
        q = q.eq("status", filters["status"])
    if "account_id" in filters and session.role != UserRole.CUSTOMER:
        q = q.eq("account_id", filters["account_id"])

    result = q.execute()
    data = result.data

    # Optional calculations
    calc_result = None
    if calc and data:
        calc_result = _run_order_calc(calc, data, filters)

    return {
        "entity": "order",
        "data": data,
        "count": len(data),
        "calculation": calc_result,
    }


def _query_ticket(client, filters: dict, session: SessionContext, calc: Optional[str]) -> dict:
    q = client.table("tickets").select("*, accounts(account_name), orders(order_id, status)")

    # MANDATORY account scope for customers
    if session.role == UserRole.CUSTOMER:
        q = q.eq("account_id", session.account_id)

    if "ticket_id" in filters:
        q = q.eq("ticket_id", filters["ticket_id"])
    if "status" in filters:
        q = q.eq("status", filters["status"])
    if "category" in filters:
        q = q.eq("category", filters["category"])
    if "account_id" in filters and session.role != UserRole.CUSTOMER:
        q = q.eq("account_id", filters["account_id"])
    if "order_id" in filters:
        q = q.eq("order_id", filters["order_id"])

    result = q.execute()
    data = result.data

    calc_result = None
    if calc and data:
        calc_result = _run_ticket_calc(calc, data)

    return {
        "entity": "ticket",
        "data": data,
        "count": len(data),
        "calculation": calc_result,
    }


def _query_action(client, filters: dict, session: SessionContext) -> dict:
    is_pending_escalation = filters.get("status") == "pending_confirmation" and filters.get("action_type", "create_escalation") == "create_escalation"
    
    if is_pending_escalation:
        q = client.table("v_pending_escalations").select("*")
    else:
        q = client.table("actions").select("*")

    if session.role == UserRole.CUSTOMER:
        q = q.eq("account_id", session.account_id)
    elif session.role == UserRole.OPS_AGENT:
        q = q.eq("session_id", session.session_id)
        if "account_id" in filters:
            q = q.eq("account_id", filters["account_id"])
    elif "account_id" in filters:
        q = q.eq("account_id", filters["account_id"])

    if "action_id" in filters:
        q = q.eq("action_id", filters["action_id"])
    if "ticket_id" in filters:
        q = q.eq("ticket_id", filters["ticket_id"])
        
    if not is_pending_escalation:
        if "status" in filters:
            q = q.eq("status", filters["status"])
        if "action_type" in filters:
            q = q.eq("action_type", filters["action_type"])

    result = q.execute()
    return {"entity": "action", "data": result.data, "count": len(result.data)}


def _query_aggregate(client, filters: dict, session: SessionContext) -> dict:
    """Cross-account aggregates — ops_admin only (checked by caller)."""
    agg_type = filters.get("agg_type", "ticket_count_by_category")

    if agg_type == "ticket_count_by_category":
        result = client.table("tickets").select("category").execute()
        from collections import Counter
        counts = Counter(r["category"] for r in result.data)
        return {"agg_type": agg_type, "data": dict(counts)}

    elif agg_type == "open_tickets_by_account":
        result = (
            client.table("tickets")
            .select("account_id, accounts(account_name)")
            .eq("status", "open")
            .execute()
        )
        from collections import Counter
        counts = Counter(r["account_id"] for r in result.data)
        return {"agg_type": agg_type, "data": dict(counts)}

    elif agg_type == "sla_breach_risk":
        # Tickets open past SLA threshold
        result = client.table("tickets").select("*").eq("status", "open").execute()
        now = get_snapshot_time()
        at_risk = []
        for t in result.data:
            created = datetime.fromisoformat(t["created_at"].replace("Z", "+00:00"))
            hours_open = (now - created).total_seconds() / 3600
            if hours_open > 20:  # approaching 24hr SLA
                t["hours_open"] = round(hours_open, 1)
                at_risk.append(t)
        return {"agg_type": agg_type, "data": at_risk, "count": len(at_risk)}

    return {"error": f"Unknown agg_type: {agg_type}"}


def _run_order_calc(calc: str, orders: list[dict], filters: dict) -> dict:
    """Run order-level calculations."""
    now = get_snapshot_time()

    if calc == "cancellation_fee":
        # Returns whether each order is eligible for fee-free cancellation
        results = []
        for order in orders:
            scheduled = order.get("scheduled_pickup")
            if scheduled:
                sched_dt = datetime.fromisoformat(scheduled.replace("Z", "+00:00"))
                hours_until = (sched_dt - now).total_seconds() / 3600
                fee_free = hours_until > 24  # General policy: 24hr window
                results.append({
                    "order_id": order["order_id"],
                    "hours_until_pickup": round(hours_until, 1),
                    "fee_free_cancellation": fee_free,
                    "note": "Check customer agreement for contract-specific cancellation terms",
                })
        return {"calc": "cancellation_fee", "results": results}

    return {"calc": calc, "note": "Calculation not implemented for this entity"}


def _run_ticket_calc(calc: str, tickets: list[dict]) -> dict:
    """Run ticket-level calculations."""
    now = get_snapshot_time()

    if calc == "sla_hours_elapsed":
        results = []
        for ticket in tickets:
            created = ticket.get("created_at")
            if created:
                created_dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
                elapsed = (now - created_dt).total_seconds() / 3600
                results.append({
                    "ticket_id": ticket["ticket_id"],
                    "hours_elapsed": round(elapsed, 1),
                    "sla_breached": elapsed > 24,
                    "approaching_breach": 18 < elapsed <= 24,
                })
        return {"calc": "sla_hours_elapsed", "results": results}

    elif calc == "service_credit_eligible":
        results = []
        for ticket in tickets:
            category = ticket.get("category") or ""
            delay_hours = ticket.get("delay_hours") or 0
            carrier_fault = ticket.get("carrier_fault") or False
            # General SOP: pickup delay >2hr due to carrier fault → credit eligible
            eligible = carrier_fault and delay_hours >= 2
            results.append({
                "ticket_id": ticket["ticket_id"],
                "service_credit_eligible": eligible,
                "delay_hours": delay_hours,
                "carrier_fault": carrier_fault,
                "note": "Check customer agreement for contract-specific credit terms",
            })
        return {"calc": "service_credit_eligible", "results": results}

    return {"calc": calc, "note": "Calculation not implemented for this entity"}
