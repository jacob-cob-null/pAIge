from sqlmodel import SQLModel, Field
from typing import Optional, List
from sqlalchemy import Column, JSON
import uuid
from datetime import datetime, timezone

class JobRecord(SQLModel, table=True):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()), primary_key=True)
    prompt: Optional[str] = None
    
    # Store dynamic scalar arrays as a JSON column in SQLite
    file_paths: List[str] = Field(default_factory=list, sa_column=Column(JSON))
    
    status: str = Field(default="completed")
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
