
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict


class PaperUploadResponse(BaseModel):
    id: uuid.UUID
    title: str
    abstract: str | None
    authors: list[str]
    publication_year: int | None
    doi: str | None
    original_filename: str
    file_size_bytes: int | None
    sha256: str | None
    created_at: datetime

    processing_status: str

    model_config = ConfigDict(from_attributes=True)
