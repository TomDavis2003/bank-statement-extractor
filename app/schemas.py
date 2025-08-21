from pydantic import BaseModel, Field
from typing import List, Optional, Dict, Any

class ExtractionRequest(BaseModel):
    account_type: str = Field(pattern="^(savings|current|od)$", description="Account type")
    filenames: List[str]

class ExtractionReport(BaseModel):
    excel_path: str
    total_transactions: int
    files_summary: List[Dict[str, Any]]
    anomalies: List[Dict[str, Any]]
    meta: Dict[str, Any]
