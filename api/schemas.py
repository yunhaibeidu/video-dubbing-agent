import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class TaskState(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    status: Literal["pending", "running", "done", "failed"] = "pending"
    stage: str | None = None
    output_path: str | None = None
    error: str | None = None
    created_at: datetime = Field(default_factory=datetime.now)