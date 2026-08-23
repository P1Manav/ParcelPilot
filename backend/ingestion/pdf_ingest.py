"""
PDF ingestion pipeline for ParcelPilot document library.

Parses all 6 PDFs, chunks them with metadata, embeds with sentence-transformers,
and stores in ChromaDB with full source authority metadata.

Run: python -m backend.ingestion.pdf_ingest
"""
from __future__ import annotations
import os
import uuid
from pathlib import Path
from typing import Optional

from pypdf import PdfReader
from langchain_text_splitters import RecursiveCharacterTextSplitter
import chromadb
from sentence_transformers import SentenceTransformer
from dotenv import load_dotenv

from backend.agent.source_authority import SOURCE_METADATA

load_dotenv()

DATA_RAW_DIR = Path(os.getenv("DATA_RAW_DIR", "./data/raw"))
CHROMA_PERSIST_DIR = os.getenv("CHROMA_PERSIST_DIR", "./chroma_db")
COLLECTION_NAME = "parcelpilot_docs"

# Document metadata — maps filename stem to authority metadata
DOC_CONFIG = {
    "01_Support_Policy_v3_CURRENT": {
        "doc_type": "policy",
        "version": "v3",
        "status": "current",
        "effective_date": "2024-01-01",
        "owner_account_id": None,
    },
    "02_Support_Policy_v2_DEPRECATED": {
        "doc_type": "policy",
        "version": "v2",
        "status": "deprecated",
        "effective_date": "2022-01-01",
        "owner_account_id": None,
    },
    "03_Cancellation_and_Service_Credit_SOP_v4": {
        "doc_type": "sop",
        "version": "v4",
        "status": "current",
        "effective_date": "2024-01-01",
        "owner_account_id": None,
    },
    "04_Product_Operations_Guide_and_Known_Issues": {
        "doc_type": "ops_guide",
        "version": "v1",
        "status": "current",
        "effective_date": "2024-01-01",
        "owner_account_id": None,
    },
    "05_Northstar_Logistics_Enterprise_Agreement": {
        "doc_type": "agreement",
        "version": "v1",
        "status": "current",
        "effective_date": "2024-01-01",
        "owner_account_id": "northstar",
    },
    "06_LumenWorks_Service_Agreement": {
        "doc_type": "agreement",
        "version": "v1",
        "status": "current",
        "effective_date": "2024-01-01",
        "owner_account_id": "lumenworks",
    },
}


def extract_text_from_pdf(pdf_path: Path) -> str:
    """Extract all text from a PDF file."""
    reader = PdfReader(str(pdf_path))
    pages = []
    for i, page in enumerate(reader.pages):
        text = page.extract_text() or ""
        # Prefix each page's text with page number for context
        pages.append(f"[Page {i+1}]\n{text}")
    return "\n\n".join(pages)


def chunk_text(text: str, source_file: str) -> list[str]:
    """Split text into overlapping chunks."""
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=800,
        chunk_overlap=150,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    return splitter.split_text(text)


def ingest_all_pdfs(
    data_dir: Path = DATA_RAW_DIR,
    chroma_dir: str = CHROMA_PERSIST_DIR,
    model_name: str = "all-MiniLM-L6-v2",
) -> dict:
    """
    Main ingestion function. Returns summary stats.
    """
    print(f"Loading embedding model: {model_name}")
    embedder = SentenceTransformer(model_name)

    print(f"Connecting to ChromaDB at: {chroma_dir}")
    client = chromadb.PersistentClient(path=chroma_dir)

    # Delete and recreate collection for clean ingestion
    try:
        client.delete_collection(COLLECTION_NAME)
    except Exception:
        pass
    collection = client.create_collection(
        name=COLLECTION_NAME,
        metadata={"hnsw:space": "cosine"},
    )

    total_chunks = 0
    results = {}

    for stem, config in DOC_CONFIG.items():
        # Find the PDF file
        pdf_files = list(data_dir.glob(f"{stem}.pdf"))
        if not pdf_files:
            # Try case-insensitive search
            pdf_files = [f for f in data_dir.glob("*.pdf") if stem.lower() in f.stem.lower()]
        
        if not pdf_files:
            print(f"  ⚠️  Not found: {stem}.pdf — skipping")
            continue

        pdf_path = pdf_files[0]
        print(f"\nIngesting: {pdf_path.name}")

        # Extract text
        text = extract_text_from_pdf(pdf_path)
        if not text.strip():
            print(f"  ⚠️  No text extracted from {pdf_path.name}")
            continue

        # Chunk
        chunks = chunk_text(text, stem)
        print(f"  Chunks: {len(chunks)}")

        # Embed
        embeddings = embedder.encode(chunks, show_progress_bar=True).tolist()

        # Build metadata for each chunk
        metadatas = []
        ids = []
        for i, chunk in enumerate(chunks):
            chunk_id = f"{stem}_{i:04d}"
            ids.append(chunk_id)
            metadatas.append({
                "source_file": stem,
                "doc_type": config["doc_type"],
                "version": config["version"],
                "status": config["status"],
                "effective_date": config["effective_date"],
                "owner_account_id": config["owner_account_id"] or "",
                "chunk_index": i,
                "chunk_id": chunk_id,
            })

        # Store in ChromaDB
        collection.add(
            ids=ids,
            documents=chunks,
            embeddings=embeddings,
            metadatas=metadatas,
        )

        total_chunks += len(chunks)
        results[stem] = {"chunks": len(chunks), "status": config["status"]}
        print(f"  OK Stored {len(chunks)} chunks")

    print(f"\n{'='*50}")
    print(f"Ingestion complete: {total_chunks} total chunks across {len(results)} documents")
    return {"total_chunks": total_chunks, "documents": results}


if __name__ == "__main__":
    ingest_all_pdfs()
