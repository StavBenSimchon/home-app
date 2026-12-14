from typing import Literal

from pydantic import BaseModel


class NewJob(BaseModel):
    url: str
    format: Literal["pdf", "txt", "docx", "all"] = "pdf"


class JobResponse(BaseModel):
    id: str
    url: str
    format: str
    status: Literal["waiting", "working", "done", "error"]
    progress: int
    message: str
    files: list[str]
    error: str | None
    created: float


class FileResponse(BaseModel):
    name: str
    size: int
    modified: float