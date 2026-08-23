"""
Stale Document Scanner — flags deprecated or outdated documents in ChromaDB.
"""
from __future__ import annotations
import os
from datetime import datetime, timezone

import chromadb
from dotenv import load_dotenv

load_dotenv()

CHROMA_PERSIST_DIR = os.getenv("CHROMA_PERSIST_DIR", "./chroma_db")
COLLECTION_NAME = "parcelpilot_docs"
REVIEW_WINDOW_DAYS = 365  # Flag docs not updated in over a year


def scan_stale_docs() -> list[dict]:
    """
    Scan ChromaDB for stale or deprecated documents.
    Returns a list of flagged document records.
    """
    try:
        client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
        collection = client.get_collection(COLLECTION_NAME)
    except Exception as e:
        return [{"error": str(e)}]

    # Get all distinct documents (by source_file)
    results = collection.get(include=["metadatas"])
    if not results["metadatas"]:
        return []

    seen_sources = {}
    for meta in results["metadatas"]:
        src = meta.get("source_file", "unknown")
        if src not in seen_sources:
            seen_sources[src] = meta

    flagged = []
    now = datetime.now(timezone.utc)

    for source_file, meta in seen_sources.items():
        flags = []

        # Flag explicitly deprecated docs
        if meta.get("status") == "deprecated":
            flags.append("DEPRECATED — this document has been superseded")

        # Flag docs past review window
        effective_date = meta.get("effective_date")
        if effective_date:
            try:
                eff_dt = datetime.fromisoformat(effective_date.replace("Z", "+00:00"))
                age_days = (now - eff_dt).days
                if age_days > REVIEW_WINDOW_DAYS and meta.get("status") != "deprecated":
                    flags.append(f"STALE — last updated {age_days} days ago (>{REVIEW_WINDOW_DAYS} day review threshold)")
            except Exception:
                pass

        if flags:
            flagged.append({
                "source_file": source_file,
                "status": meta.get("status"),
                "doc_type": meta.get("doc_type"),
                "effective_date": meta.get("effective_date"),
                "flags": flags,
                "scanned_at": now.isoformat(),
            })

    return flagged


if __name__ == "__main__":
    results = scan_stale_docs()
    for r in results:
        print(r)
