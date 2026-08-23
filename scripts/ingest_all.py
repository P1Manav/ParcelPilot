"""
One-shot data ingestion script.
Copies raw data files to data/raw/ and runs both ingestion pipelines.

Run from project root: python scripts/ingest_all.py
"""
import sys
import shutil
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

RAW_DATA_DIR = PROJECT_ROOT / "data/raw"
CANDIDATE_PACK_DIR = PROJECT_ROOT / "AI Agent Assessment - Candidate Pack"


def copy_data_files():
    """Copy data files from candidate pack to data/raw/."""
    RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)
    
    if not CANDIDATE_PACK_DIR.exists():
        print(f"Candidate pack not found at {CANDIDATE_PACK_DIR}. Checking data/raw/...")
        existing = list(RAW_DATA_DIR.glob("*.pdf")) + list(RAW_DATA_DIR.glob("*.xlsx"))
        if existing:
            print(f"Found {len(existing)} files already in data/raw/")
            return
        raise FileNotFoundError(
            f"No data files found. Please place PDFs and xlsx in {RAW_DATA_DIR}/"
        )
    
    print(f"Copying files from {CANDIDATE_PACK_DIR} to {RAW_DATA_DIR}/...")
    for src in CANDIDATE_PACK_DIR.glob("*.pdf"):
        dst = RAW_DATA_DIR / src.name
        shutil.copy2(src, dst)
        print(f"  Copied: {src.name}")
    
    for src in CANDIDATE_PACK_DIR.glob("*.xlsx"):
        dst = RAW_DATA_DIR / src.name
        shutil.copy2(src, dst)
        print(f"  Copied: {src.name}")


def main():
    print("=" * 60)
    print("ParcelPilot — Data Ingestion Pipeline")
    print("=" * 60)

    # Step 1: Copy data files
    print("\nStep 1: Preparing data files...")
    copy_data_files()

    # Step 2: Ingest PDFs
    print("\nStep 2: Ingesting PDFs into ChromaDB...")
    from backend.ingestion.pdf_ingest import ingest_all_pdfs
    pdf_stats = ingest_all_pdfs(data_dir=RAW_DATA_DIR)
    print(f"PDF ingestion: {pdf_stats}")

    # Step 3: Ingest Excel
    print("\nStep 3: Loading Excel data into Supabase...")
    from backend.ingestion.xlsx_ingest import ingest_xlsx
    from pathlib import Path as P
    xlsx_path = RAW_DATA_DIR / "ParcelPilot_Assessment_Data.xlsx"
    if not xlsx_path.exists():
        # Try candidate pack
        xlsx_path = CANDIDATE_PACK_DIR / "ParcelPilot_Assessment_Data.xlsx"
    xlsx_stats = ingest_xlsx(xlsx_path)
    print(f"Excel ingestion: {xlsx_stats}")

    print("\n" + "=" * 60)
    print("OK Ingestion complete!")
    print("You can now start the backend: uvicorn backend.main:app --reload")


if __name__ == "__main__":
    main()
