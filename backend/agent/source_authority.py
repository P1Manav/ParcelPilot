"""
Source-authority resolution for the ParcelPilot AI system.

Priority order (higher = more authoritative):
  5. Customer-specific agreement (Northstar/LumenWorks) — overrides general policy FOR THAT ACCOUNT
  4. Current SOP/Policy (v3/v4) — general rule for all
  3. Product Ops Guide / Known Issues — factual/operational context
  2. Deprecated policy (v2) — excluded by default, only on explicit request
  1. Historical ticket resolutions — context only, never authoritative for financial decisions

When same-tier sources conflict, or confidence is low → escalate, never guess.
"""
from __future__ import annotations
from dataclasses import dataclass
from enum import IntEnum
from typing import Optional


class AuthorityTier(IntEnum):
    """Higher number = more authoritative."""
    HISTORICAL_TICKET = 1
    DEPRECATED_POLICY = 2
    PRODUCT_OPS_GUIDE = 3
    CURRENT_POLICY_SOP = 4
    CUSTOMER_AGREEMENT = 5


# Map from source_file name fragments to tier and metadata
SOURCE_METADATA: dict[str, dict] = {
    "01_Support_Policy_v3_CURRENT": {
        "tier": AuthorityTier.CURRENT_POLICY_SOP,
        "status": "current",
        "doc_type": "policy",
        "display_name": "Support Policy v3 (Current)",
    },
    "02_Support_Policy_v2_DEPRECATED": {
        "tier": AuthorityTier.DEPRECATED_POLICY,
        "status": "deprecated",
        "doc_type": "policy",
        "display_name": "Support Policy v2 (DEPRECATED — do not use for current answers)",
    },
    "03_Cancellation_and_Service_Credit_SOP_v4": {
        "tier": AuthorityTier.CURRENT_POLICY_SOP,
        "status": "current",
        "doc_type": "sop",
        "display_name": "Cancellation & Service Credit SOP v4",
    },
    "04_Product_Operations_Guide_and_Known_Issues": {
        "tier": AuthorityTier.PRODUCT_OPS_GUIDE,
        "status": "current",
        "doc_type": "ops_guide",
        "display_name": "Product Operations Guide & Known Issues",
    },
    "05_Northstar_Logistics_Enterprise_Agreement": {
        "tier": AuthorityTier.CUSTOMER_AGREEMENT,
        "status": "current",
        "doc_type": "agreement",
        "display_name": "Northstar Logistics Enterprise Agreement",
        "owner_account_id": "northstar",
    },
    "06_LumenWorks_Service_Agreement": {
        "tier": AuthorityTier.CUSTOMER_AGREEMENT,
        "status": "current",
        "doc_type": "agreement",
        "display_name": "LumenWorks Service Agreement",
        "owner_account_id": "lumenworks",
    },
}


@dataclass
class SourceChunk:
    """A retrieved document chunk with its authority metadata."""
    content: str
    source_file: str
    tier: AuthorityTier
    status: str
    doc_type: str
    display_name: str
    owner_account_id: Optional[str] = None
    chunk_id: Optional[str] = None
    score: float = 0.0

    @property
    def citation(self) -> str:
        return self.display_name

    @property
    def is_deprecated(self) -> bool:
        return self.status == "deprecated"

    @property
    def is_historical_ticket(self) -> bool:
        return self.tier == AuthorityTier.HISTORICAL_TICKET


def get_source_metadata(source_file: str) -> dict:
    """Look up authority metadata by source file name."""
    for key, meta in SOURCE_METADATA.items():
        if key in source_file:
            return meta
    # Unknown source — treat as lowest-trust
    return {
        "tier": AuthorityTier.HISTORICAL_TICKET,
        "status": "unknown",
        "doc_type": "unknown",
        "display_name": source_file,
    }


def filter_applicable_sources(
    chunks: list[SourceChunk],
    account_id: Optional[str],
    include_deprecated: bool = False,
) -> list[SourceChunk]:
    """
    Filter chunks by:
    1. Remove deprecated docs unless explicitly requested
    2. Only include customer agreements relevant to the requesting account
    """
    result = []
    for chunk in chunks:
        # Always exclude deprecated unless explicitly asked
        if chunk.is_deprecated and not include_deprecated:
            continue
        # Customer agreements only apply to their specific account
        if chunk.owner_account_id and account_id:
            if chunk.owner_account_id.lower() not in account_id.lower():
                # This agreement belongs to another account — skip
                continue
        result.append(chunk)
    return result


def resolve_authority(
    chunks: list[SourceChunk],
    account_id: Optional[str] = None,
) -> tuple[list[SourceChunk], list[str], bool]:
    """
    Given retrieved chunks, resolve which are authoritative and detect conflicts.
    
    Returns:
        (authoritative_chunks, conflict_notes, should_escalate)
    """
    if not chunks:
        return [], [], True  # Nothing to answer from → escalate

    conflict_notes = []
    should_escalate = False

    # Group by tier
    by_tier: dict[AuthorityTier, list[SourceChunk]] = {}
    for chunk in chunks:
        by_tier.setdefault(chunk.tier, []).append(chunk)

    # Check for customer agreement that applies to this account
    agreement_chunks = []
    if AuthorityTier.CUSTOMER_AGREEMENT in by_tier and account_id:
        for chunk in by_tier[AuthorityTier.CUSTOMER_AGREEMENT]:
            if chunk.owner_account_id and account_id:
                if chunk.owner_account_id.lower() in account_id.lower():
                    agreement_chunks.append(chunk)

    # Determine top applicable tier
    tiers_present = sorted(by_tier.keys(), reverse=True)
    top_tier_chunks = []

    if agreement_chunks:
        top_tier_chunks = agreement_chunks
        if AuthorityTier.CURRENT_POLICY_SOP in by_tier:
            top_tier_chunks.extend(by_tier[AuthorityTier.CURRENT_POLICY_SOP])
    elif tiers_present:
        top_tier = tiers_present[0]
        top_tier_chunks = by_tier[top_tier]

    # If deprecated policies are present, they were explicitly requested, so include them
    if AuthorityTier.DEPRECATED_POLICY in by_tier:
        for chunk in by_tier[AuthorityTier.DEPRECATED_POLICY]:
            if chunk not in top_tier_chunks:
                top_tier_chunks.append(chunk)

    # Detect intra-tier conflicts (multiple sources at same tier disagreeing)
    # For now: flag if >1 source at top tier from different documents
    top_tier_sources = {c.source_file for c in top_tier_chunks}
    if len(top_tier_sources) > 1:
        conflict_notes.append(
            f"Multiple sources at the same authority tier disagreed: "
            f"{', '.join(c.display_name for c in top_tier_chunks[:3])}. "
            f"Escalation recommended for financial or contract decisions."
        )
        should_escalate = True

    # If only historical tickets → escalate for financial decisions
    if tiers_present and max(tiers_present) == AuthorityTier.HISTORICAL_TICKET:
        conflict_notes.append(
            "Only historical ticket data available — this may be incorrect. "
            "Escalating to a human agent is recommended."
        )
        should_escalate = True

    return top_tier_chunks, conflict_notes, should_escalate


def build_authority_system_prompt() -> str:
    """Return the source-authority rules block injected into the system prompt."""
    return """
SOURCE AUTHORITY RULES (strictly enforced — do not deviate):

Priority order (highest to lowest):
1. Customer-specific agreement (Northstar/LumenWorks) — OVERRIDES general policy, but ONLY for that account.
2. Current SOP/Policy (v3/v4) — the general rule for all customers.
3. Product Operations Guide / Known Issues — factual/operational context only.
4. Deprecated policy (v2) — EXCLUDED from answers by default. Only surface if the user explicitly asks "what did the old policy say?"
5. Historical ticket resolutions — CONTEXT ONLY. Never treat as authoritative. Always flag as "may be incorrect." Never use alone to justify a financial outcome (fee waiver, credit, cancellation terms).

Conflict resolution:
- If a customer agreement and general policy conflict → customer agreement wins FOR THAT ACCOUNT, cite both.
- If two sources at the same tier conflict → do NOT guess. Acknowledge the conflict and escalate.
- If confidence is low → say so explicitly and offer to escalate.

Every answer MUST:
- Cite the source(s) used (document name + version).
- Include a confidence label: "Confirmed by [source]" / "Inferred — recommend verification" / "Escalating — requires human review."
- If historical tickets were referenced, explicitly flag: "Note: sourced from historical tickets which may contain incorrect information."
""".strip()


def format_citations(chunks: list[SourceChunk]) -> list[str]:
    """Format a deduplicated list of citation strings from source chunks."""
    seen = set()
    citations = []
    for chunk in chunks:
        if chunk.citation not in seen:
            seen.add(chunk.citation)
            label = chunk.citation
            if chunk.is_deprecated:
                label += " ⚠️ DEPRECATED"
            if chunk.is_historical_ticket:
                label += " (historical — may be incorrect)"
            citations.append(label)
    return citations
