"""
Proactive Issue Detection — Problem 1

Scans tickets/orders for:
  - Complaint spikes by category
  - Repeated tickets on the same product issue  
  - Tickets approaching/exceeding SLA
  - Cross-customer patterns
  - SLA breach prediction (trending toward breach)

Can be triggered on-demand via /admin/run-detection or run as a scheduled job.
"""
from __future__ import annotations
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from typing import Any

from backend.db.supabase_client import get_client
from backend.agent.tools.query_structured_data import get_snapshot_time
from backend.models.schemas import IssueAlert


def detect_all_issues() -> list[IssueAlert]:
    """Run all detection scans and return consolidated alerts."""
    alerts: list[IssueAlert] = []
    now = get_snapshot_time()

    try:
        client = get_client()
        all_tickets = client.table("tickets").select("*").execute().data
        all_orders = client.table("orders").select("*").execute().data
    except Exception as e:
        return [IssueAlert(
            alert_type="system_error",
            severity="high",
            title="Detection scan failed",
            description=str(e),
            detected_at=datetime.now(timezone.utc).isoformat(),
        )]

    alerts.extend(_detect_complaint_spikes(all_tickets, now))
    alerts.extend(_detect_sla_issues(all_tickets, now))
    alerts.extend(_detect_repeated_product_issues(all_tickets, now))
    alerts.extend(_detect_cross_customer_patterns(all_tickets, now))
    alerts.extend(_detect_order_anomalies(all_orders, now))

    # Sort by severity
    severity_order = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    alerts.sort(key=lambda a: severity_order.get(a.severity, 99))

    return alerts


def _detect_complaint_spikes(tickets: list[dict], now: datetime) -> list[IssueAlert]:
    """Detect sudden increases in similar customer complaints."""
    alerts = []
    window_hours = 48

    recent_cutoff = now - timedelta(hours=window_hours)
    prior_cutoff = now - timedelta(hours=window_hours * 2)

    recent_tickets = [
        t for t in tickets
        if t.get("created_at") and
        datetime.fromisoformat(t["created_at"].replace("Z", "+00:00")) >= recent_cutoff
    ]
    prior_tickets = [
        t for t in tickets
        if t.get("created_at") and
        prior_cutoff <= datetime.fromisoformat(t["created_at"].replace("Z", "+00:00")) < recent_cutoff
    ]

    recent_by_cat = Counter(t.get("category") for t in recent_tickets if t.get("category"))
    prior_by_cat = Counter(t.get("category") for t in prior_tickets if t.get("category"))

    for category, recent_count in recent_by_cat.items():
        prior_count = prior_by_cat.get(category, 0)
        if recent_count >= 3 and (prior_count == 0 or recent_count / max(prior_count, 1) >= 2.0):
            affected = list({t["account_id"] for t in recent_tickets if t.get("category") == category and t.get("account_id")})
            alerts.append(IssueAlert(
                alert_type="complaint_spike",
                severity="high" if recent_count >= 5 else "medium",
                title=f"Complaint spike: {category}",
                description=(
                    f"{recent_count} tickets in '{category}' in the last {window_hours}h "
                    f"(up from {prior_count} in the prior {window_hours}h). "
                    f"This is a {round(recent_count / max(prior_count, 1), 1)}x increase."
                ),
                affected_accounts=affected[:10],
                affected_tickets=[t["ticket_id"] for t in recent_tickets if t.get("category") == category][:20],
                detected_at=datetime.now(timezone.utc).isoformat(),
                metadata={"recent_count": recent_count, "prior_count": prior_count, "category": category},
            ))

    return alerts


def _detect_sla_issues(tickets: list[dict], now: datetime) -> list[IssueAlert]:
    """Detect tickets approaching or exceeding SLA."""
    alerts = []
    sla_hours = 24  # General SLA

    breached = []
    approaching = []

    for ticket in tickets:
        if ticket.get("status") not in ("open", "in_progress", None):
            continue
        created_str = ticket.get("created_at")
        if not created_str:
            continue
        try:
            created = datetime.fromisoformat(created_str.replace("Z", "+00:00"))
            hours_open = (now - created).total_seconds() / 3600
            ticket["hours_open"] = round(hours_open, 1)

            if hours_open > sla_hours:
                breached.append(ticket)
            elif hours_open > sla_hours * 0.75:  # 75% of SLA = "approaching"
                approaching.append(ticket)
        except Exception:
            continue

    if breached:
        breached_accounts = list({t["account_id"] for t in breached if t.get("account_id")})
        alerts.append(IssueAlert(
            alert_type="sla_breach",
            severity="critical" if len(breached) >= 5 else "high",
            title=f"{len(breached)} ticket(s) exceeded SLA ({sla_hours}h)",
            description=(
                f"{len(breached)} open ticket(s) have exceeded the {sla_hours}h SLA. "
                f"Immediate attention required."
            ),
            affected_accounts=breached_accounts[:10],
            affected_tickets=[t["ticket_id"] for t in breached if t.get("ticket_id")][:20],
            detected_at=datetime.now(timezone.utc).isoformat(),
            metadata={"sla_hours": sla_hours, "breached_count": len(breached)},
        ))

    if approaching:
        approaching_accounts = list({t["account_id"] for t in approaching if t.get("account_id")})
        alerts.append(IssueAlert(
            alert_type="sla_approaching",
            severity="medium",
            title=f"{len(approaching)} ticket(s) trending toward SLA breach",
            description=(
                f"{len(approaching)} open ticket(s) are within 6h of breaching the {sla_hours}h SLA. "
                f"Proactive intervention recommended."
            ),
            affected_accounts=approaching_accounts[:10],
            affected_tickets=[t["ticket_id"] for t in approaching if t.get("ticket_id")][:20],
            detected_at=datetime.now(timezone.utc).isoformat(),
            metadata={"sla_hours": sla_hours, "approaching_count": len(approaching)},
        ))

    return alerts


def _detect_repeated_product_issues(tickets: list[dict], now: datetime) -> list[IssueAlert]:
    """Detect multiple tickets about the same product issue."""
    alerts = []

    # Group by subject similarity (simple keyword grouping)
    product_issues = defaultdict(list)
    for ticket in tickets:
        subject = (ticket.get("subject") or ticket.get("description") or "").lower()
        # Keyword clusters
        for keyword in ["carrier", "pickup", "delay", "tracking", "invoice", "payment", "login", "api", "portal"]:
            if keyword in subject:
                product_issues[keyword].append(ticket)
                break

    for keyword, issue_tickets in product_issues.items():
        if len(issue_tickets) >= 3:
            affected_accounts = list({t["account_id"] for t in issue_tickets if t.get("account_id")})
            if len(affected_accounts) >= 2:  # Cross-customer = more significant
                severity = "high" if len(affected_accounts) >= 3 else "medium"
                alerts.append(IssueAlert(
                    alert_type="repeated_product_issue",
                    severity=severity,
                    title=f"Repeated '{keyword}' issue across {len(affected_accounts)} accounts",
                    description=(
                        f"{len(issue_tickets)} tickets mention '{keyword}' issues "
                        f"across {len(affected_accounts)} accounts. "
                        f"This may indicate a systemic product issue."
                    ),
                    affected_accounts=affected_accounts[:10],
                    affected_tickets=[t["ticket_id"] for t in issue_tickets if t.get("ticket_id")][:20],
                    detected_at=datetime.now(timezone.utc).isoformat(),
                    metadata={"keyword": keyword, "ticket_count": len(issue_tickets)},
                ))

    return alerts


def _detect_cross_customer_patterns(tickets: list[dict], now: datetime) -> list[IssueAlert]:
    """Detect issues affecting multiple customers simultaneously."""
    alerts = []
    window_hours = 24

    recent_cutoff = now - timedelta(hours=window_hours)
    recent = [
        t for t in tickets
        if t.get("created_at") and
        datetime.fromisoformat(t["created_at"].replace("Z", "+00:00")) >= recent_cutoff
    ]

    # Check if many accounts opened tickets in the same window
    accounts_with_recent = {t["account_id"] for t in recent if t.get("account_id")}
    if len(accounts_with_recent) >= 4:
        alerts.append(IssueAlert(
            alert_type="cross_customer_pattern",
            severity="high",
            title=f"{len(accounts_with_recent)} accounts opened tickets in last {window_hours}h",
            description=(
                f"Unusual activity: {len(accounts_with_recent)} different accounts have opened "
                f"support tickets in the last {window_hours}h. This may indicate a platform-wide issue."
            ),
            affected_accounts=list(accounts_with_recent)[:10],
            affected_tickets=[t["ticket_id"] for t in recent if t.get("ticket_id")][:20],
            detected_at=datetime.now(timezone.utc).isoformat(),
            metadata={"accounts_count": len(accounts_with_recent), "window_hours": window_hours},
        ))

    return alerts


def _detect_order_anomalies(orders: list[dict], now: datetime) -> list[IssueAlert]:
    """Detect unusual patterns in order data."""
    alerts = []

    # Detect high rate of delayed orders
    delayed = [
        o for o in orders
        if o.get("scheduled_pickup") and o.get("actual_pickup")
        and o["actual_pickup"] > o["scheduled_pickup"]
    ]

    if delayed and len(orders) > 0:
        delay_rate = len(delayed) / len(orders)
        if delay_rate > 0.3:  # More than 30% of orders delayed
            affected_carriers = Counter(o.get("carrier") for o in delayed if o.get("carrier"))
            alerts.append(IssueAlert(
                alert_type="order_delay_spike",
                severity="medium",
                title=f"High order delay rate: {round(delay_rate * 100)}% of orders delayed",
                description=(
                    f"{len(delayed)} of {len(orders)} orders have delayed pickups. "
                    f"Top carriers: {dict(affected_carriers.most_common(3))}"
                ),
                affected_accounts=[],
                affected_tickets=[],
                detected_at=datetime.now(timezone.utc).isoformat(),
                metadata={"delay_rate": round(delay_rate, 3), "delayed_count": len(delayed)},
            ))

    return alerts
