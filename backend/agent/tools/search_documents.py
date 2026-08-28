"""
Tool 1: search_documents(query, filters, session)

Hybrid retrieval over the 6 PDFs stored in ChromaDB.
Access control enforced at the tool level:
  - Customer sessions: only see general docs + their own account agreement
  - Ops agents/admins: see all documents
  - Deprecated docs: excluded by default, opt-in only
"""
from __future__ import annotations
import os
from typing import Any, Optional

import chromadb
from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
from dotenv import load_dotenv

from backend.agent.source_authority import (
    SourceChunk,
    get_source_metadata,
    filter_applicable_sources,
    AuthorityTier,
)
from backend.models.schemas import SessionContext, UserRole
import backend.ingestion.state as state

load_dotenv()

CHROMA_PERSIST_DIR = os.getenv("CHROMA_PERSIST_DIR", "./chroma_db")
COLLECTION_NAME = "parcelpilot_docs"

_chroma_client: chromadb.PersistentClient | None = None
_collection = None


def _get_collection():
    global _chroma_client, _collection
    if _collection is None:
        _chroma_client = chromadb.PersistentClient(path=CHROMA_PERSIST_DIR)
        _collection = _chroma_client.get_or_create_collection(
            name=COLLECTION_NAME,
            metadata={"hnsw:space": "cosine"},
            embedding_function=DefaultEmbeddingFunction(),
        )
    return _collection


def search_documents(
    query: str,
    session: SessionContext,
    n_results: int = 8,
    include_deprecated: bool = False,
    doc_type_filter: Optional[str] = None,
) -> dict[str, Any]:
    """
    Search the document vector store for chunks relevant to query.
    
    Access control:
    - Customers: get general docs + their own account agreement only
    - Ops: get all applicable docs
    - Deprecated docs: excluded by default
    
    Returns structured result with chunks ranked by authority tier.
    """
    if state.ingestion_status == "running":
        return {
            "chunks": [],
            "citations": [],
            "error": "document search is temporarily unavailable while the system initializes, please try again shortly",
        }

    collection = _get_collection()

    # Build ChromaDB where filters
    where_conditions = []

    # Exclude deprecated docs unless explicitly requested
    if not include_deprecated:
        where_conditions.append({"status": {"$eq": "current"}})

    # For customers, exclude other accounts' agreements at the DB level
    if session.role == UserRole.CUSTOMER and session.account_id:
        # Only include: general docs (no owner) OR this account's agreement
        # ChromaDB doesn't support OR on metadata easily, so we fetch all and filter in Python
        pass

    if doc_type_filter:
        where_conditions.append({"doc_type": {"$eq": doc_type_filter}})

    where = None
    if len(where_conditions) == 1:
        where = where_conditions[0]
    elif len(where_conditions) > 1:
        where = {"$and": where_conditions}

    try:
        results = collection.query(
            query_texts=[query],
            n_results=min(n_results, collection.count() or 1),
            where=where,
            include=["documents", "metadatas", "distances"],
        )
    except Exception as e:
        return {
            "chunks": [],
            "citations": [],
            "error": str(e),
        }

    chunks: list[SourceChunk] = []
    if results["documents"] and results["documents"][0]:
        for doc, meta, dist in zip(
            results["documents"][0],
            results["metadatas"][0],
            results["distances"][0],
        ):
            src_meta = get_source_metadata(meta.get("source_file", ""))
            chunk = SourceChunk(
                content=doc,
                source_file=meta.get("source_file", ""),
                tier=AuthorityTier(src_meta["tier"]),
                status=src_meta["status"],
                doc_type=src_meta["doc_type"],
                display_name=src_meta["display_name"],
                owner_account_id=src_meta.get("owner_account_id"),
                chunk_id=meta.get("chunk_id"),
                score=1 - dist,  # cosine distance → similarity
            )
            chunks.append(chunk)

    # Apply Python-level access control
    filtered = filter_applicable_sources(
        chunks,
        account_id=session.account_id,
        include_deprecated=include_deprecated,
    )

    # Sort by tier (desc) then score (desc)
    filtered.sort(key=lambda c: (c.tier, c.score), reverse=True)

    citations = list({c.citation for c in filtered})

    return {
        "chunks": [
            {
                "content": c.content,
                "source": c.display_name,
                "tier": c.tier.value,
                "score": round(c.score, 3),
                "chunk_id": c.chunk_id,
                "is_deprecated": c.is_deprecated,
                "owner_account_id": c.owner_account_id,
            }
            for c in filtered
        ],
        "citations": citations,
        "total_found": len(filtered),
    }
