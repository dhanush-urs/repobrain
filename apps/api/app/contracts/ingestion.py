from pydantic import BaseModel, Field
from typing import Optional

class WorkerCompatConfig(BaseModel):
    version: str = Field(default="1.0.0")
    schema_version: str = Field(default="1.0.0")
    
    class Config:
        extra = "forbid"

class IngestRequest(BaseModel):
    repository_id: str
    job_id: str
    size_tier: Optional[str] = None
    indexing_mode: Optional[str] = "standard"
    safe_mode: Optional[bool] = False
    
    class Config:
        extra = "forbid"

