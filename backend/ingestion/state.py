from typing import Literal, Optional

ingestion_status: Literal["idle", "running", "ready", "failed"] = "idle"
ingestion_error: Optional[str] = None
