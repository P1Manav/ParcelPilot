"""
Excel ingestion pipeline — loads ParcelPilot_Assessment_Data.xlsx into Supabase.

Reads 4 sheets:
  - README: extract dataset snapshot time
  - 3 data sheets: accounts, orders, tickets

Run: python -m backend.ingestion.xlsx_ingest
"""
from __future__ import annotations
import os
import uuid
from pathlib import Path
from datetime import datetime, timezone
from typing import Any

import pandas as pd
from dotenv import load_dotenv

from backend.db.supabase_client import get_client
from backend.agent.tools.query_structured_data import set_snapshot_time

load_dotenv()

DATA_RAW_DIR = Path(os.getenv("DATA_RAW_DIR", "./data/raw"))
XLSX_FILENAME = "ParcelPilot_Assessment_Data.xlsx"


def _find_xlsx() -> Path:
    # Look in data/raw/ first, then in the "AI Agent Assessment - Candidate Pack" folder
    candidates = [
        DATA_RAW_DIR / XLSX_FILENAME,
        Path("./AI Agent Assessment - Candidate Pack") / XLSX_FILENAME,
        Path("./data") / XLSX_FILENAME,
    ]
    for p in candidates:
        if p.exists():
            return p
    raise FileNotFoundError(
        f"Cannot find {XLSX_FILENAME}. Looked in: {[str(c) for c in candidates]}"
    )


def _parse_snapshot_time(readme_df: pd.DataFrame) -> datetime:
    """Extract dataset snapshot time from README sheet."""
    text = readme_df.to_string()
    # Look for ISO date or date string in README
    import re
    patterns = [
        r"(\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})?)",
        r"(\d{4}-\d{2}-\d{2})",
        r"(\d{1,2}[/-]\d{1,2}[/-]\d{4})",
    ]
    for pattern in patterns:
        m = re.search(pattern, text)
        if m:
            try:
                dt_str = m.group(1).replace(" ", "T")
                if "T" not in dt_str:
                    dt_str += "T00:00:00"
                if "+" not in dt_str and "Z" not in dt_str:
                    dt_str += "Z"
                return datetime.fromisoformat(dt_str.replace("Z", "+00:00"))
            except Exception:
                continue

    print("  ⚠️  Could not parse snapshot time from README — using 2025-01-01")
    return datetime(2025, 1, 1, tzinfo=timezone.utc)


def _safe_str(val) -> str | None:
    if pd.isna(val):
        return None
    return str(val).strip()


def _safe_float(val) -> float | None:
    if pd.isna(val):
        return None
    try:
        return float(val)
    except Exception:
        return None


def _safe_bool(val) -> bool:
    if pd.isna(val):
        return False
    if isinstance(val, bool):
        return val
    return str(val).lower() in ("true", "yes", "1")


def _to_iso(val) -> str | None:
    if pd.isna(val):
        return None
    if isinstance(val, datetime):
        return val.isoformat()
    try:
        return pd.Timestamp(val).isoformat()
    except Exception:
        return _safe_str(val)


def ingest_xlsx(xlsx_path: Path | None = None) -> dict:
    """Main ingestion function. Returns summary stats."""
    if xlsx_path is None:
        xlsx_path = _find_xlsx()

    print(f"Reading: {xlsx_path}")
    xl = pd.ExcelFile(xlsx_path)
    print(f"Sheets: {xl.sheet_names}")

    client = get_client()
    stats = {}

    # ---- README Sheet ----
    readme_df = pd.read_excel(xlsx_path, sheet_name=0, header=None)
    snapshot_time = _parse_snapshot_time(readme_df)
    set_snapshot_time(snapshot_time)
    print(f"Dataset snapshot time: {snapshot_time.isoformat()}")

    # ---- Find data sheets ----
    sheet_names = xl.sheet_names
    data_sheets = [s for s in sheet_names if s.lower() != "readme"]

    accounts_df = orders_df = tickets_df = None
    for sheet in data_sheets:
        name_lower = sheet.lower()
        df = pd.read_excel(xlsx_path, sheet_name=sheet)
        print(f"\nSheet: '{sheet}' — {len(df)} rows, columns: {list(df.columns)}")
        if "account" in name_lower:
            accounts_df = df
        elif "order" in name_lower:
            orders_df = df
        elif "ticket" in name_lower:
            tickets_df = df

    # ---- Accounts ----
    if accounts_df is not None:
        print("\nIngesting accounts...")
        # Normalize column names
        accounts_df.columns = [c.lower().replace(" ", "_") for c in accounts_df.columns]
        records = []
        for _, row in accounts_df.iterrows():
            rec = {
                "account_id": _safe_str(row.get("account_id") or row.get("id")),
                "account_name": _safe_str(row.get("account_name") or row.get("name") or row.get("customer_name")),
                "account_tier": _safe_str(row.get("account_tier") or row.get("tier") or row.get("plan")),
                "contact_email": _safe_str(row.get("contact_email") or row.get("email")),
                "contract_type": _safe_str(row.get("contract_type") or row.get("contract")),
                "created_at": _to_iso(row.get("created_at") or row.get("created_date")),
                "metadata": {},
            }
            # Add any extra columns to metadata
            known_cols = {"account_id", "id", "account_name", "name", "customer_name",
                         "account_tier", "tier", "plan", "contact_email", "email",
                         "contract_type", "contract", "created_at", "created_date"}
            for col in accounts_df.columns:
                if col not in known_cols and not pd.isna(row.get(col)):
                    rec["metadata"][col] = str(row[col])
            records.append(rec)

        if records:
            # Upsert to Supabase
            client.table("accounts").upsert(records).execute()
            print(f"  OK {len(records)} accounts")
            stats["accounts"] = len(records)

    # ---- Orders ----
    if orders_df is not None:
        print("\nIngesting orders...")
        orders_df.columns = [c.lower().replace(" ", "_") for c in orders_df.columns]
        records = []
        for _, row in orders_df.iterrows():
            rec = {
                "order_id": _safe_str(row.get("order_id") or row.get("id")),
                "account_id": _safe_str(row.get("account_id")),
                "status": _safe_str(row.get("status")),
                "carrier": _safe_str(row.get("carrier") or row.get("carrier_name")),
                "service_type": _safe_str(row.get("service_type") or row.get("service")),
                "scheduled_pickup": _to_iso(row.get("scheduled_pickup") or row.get("pickup_time") or row.get("pickup_date")),
                "actual_pickup": _to_iso(row.get("actual_pickup") or row.get("actual_pickup_time")),
                "destination": _safe_str(row.get("destination")),
                "origin": _safe_str(row.get("origin")),
                "created_at": _to_iso(row.get("created_at") or row.get("created_date") or row.get("order_date")),
                "metadata": {},
            }
            known_cols = {"order_id", "id", "account_id", "status", "carrier", "carrier_name",
                         "service_type", "service", "scheduled_pickup", "pickup_time",
                         "pickup_date", "actual_pickup", "actual_pickup_time",
                         "destination", "origin", "created_at", "created_date", "order_date"}
            for col in orders_df.columns:
                if col not in known_cols and not pd.isna(row.get(col)):
                    rec["metadata"][col] = str(row[col])
            records.append(rec)

        if records:
            client.table("orders").upsert(records).execute()
            print(f"  OK {len(records)} orders")
            stats["orders"] = len(records)

    # ---- Tickets ----
    if tickets_df is not None:
        print("\nIngesting tickets...")
        tickets_df.columns = [c.lower().replace(" ", "_") for c in tickets_df.columns]
        records = []
        for _, row in tickets_df.iterrows():
            rec = {
                "ticket_id": _safe_str(row.get("ticket_id") or row.get("id")),
                "account_id": _safe_str(row.get("account_id")),
                "order_id": _safe_str(row.get("order_id")),
                "status": _safe_str(row.get("status")),
                "category": _safe_str(row.get("category") or row.get("issue_type") or row.get("type")),
                "priority": _safe_str(row.get("priority")),
                "subject": _safe_str(row.get("subject") or row.get("title") or row.get("summary")),
                "description": _safe_str(row.get("description") or row.get("body") or row.get("details")),
                "resolution": _safe_str(row.get("resolution") or row.get("resolution_notes")),
                "delay_hours": _safe_float(row.get("delay_hours") or row.get("delay")),
                "carrier_fault": _safe_bool(row.get("carrier_fault")),
                "created_at": _to_iso(row.get("created_at") or row.get("created_date") or row.get("date")),
                "resolved_at": _to_iso(row.get("resolved_at") or row.get("resolution_date")),
                "metadata": {},
            }
            known_cols = {"ticket_id", "id", "account_id", "order_id", "status", "category",
                         "issue_type", "type", "priority", "subject", "title", "summary",
                         "description", "body", "details", "resolution", "resolution_notes",
                         "delay_hours", "delay", "carrier_fault", "created_at", "created_date",
                         "date", "resolved_at", "resolution_date"}
            for col in tickets_df.columns:
                if col not in known_cols and not pd.isna(row.get(col)):
                    rec["metadata"][col] = str(row[col])
            records.append(rec)

        if records:
            client.table("tickets").upsert(records).execute()
            print(f"  OK {len(records)} tickets")
            stats["tickets"] = len(records)

    print(f"\n{'='*50}")
    print(f"Excel ingestion complete: {stats}")
    return stats


if __name__ == "__main__":
    ingest_xlsx()
