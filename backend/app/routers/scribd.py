from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse as FileDownloadResponse

from app.schemas.scribd import FileResponse, JobResponse, NewJob
from app.scribd.queue import ALLOWED_FILE_SUFFIXES, ScribdQueue, get_output_dir, get_scribd_queue

router = APIRouter(prefix="/scribd", tags=["scribd"])

MEDIA_TYPES = {
    ".pdf": "application/pdf",
    ".txt": "text/plain",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


@router.post("/jobs", response_model=JobResponse)
def create_job(body: NewJob, queue: ScribdQueue = Depends(get_scribd_queue)) -> dict:
    try:
        return queue.create_job(body.url, body.format)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/jobs", response_model=list[JobResponse])
def list_jobs(queue: ScribdQueue = Depends(get_scribd_queue)) -> list[dict]:
    return queue.list_jobs()


@router.get("/jobs/{job_id}", response_model=JobResponse)
def get_job(job_id: str, queue: ScribdQueue = Depends(get_scribd_queue)) -> dict:
    job = queue.get_job(job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="Job not found")
    return job


@router.delete("/jobs/{job_id}")
def cancel_job(job_id: str, queue: ScribdQueue = Depends(get_scribd_queue)) -> dict:
    """Cancel a waiting job, or remove a finished job and its files from disk."""
    try:
        deleted = queue.cancel_job(job_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Job not found") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True, "deleted_files": deleted}


@router.get("/files", response_model=list[FileResponse])
def list_files() -> list[dict]:
    out = []
    for p in get_output_dir().glob("*"):
        if not p.is_file() or p.suffix.lower() not in ALLOWED_FILE_SUFFIXES:
            continue
        st = p.stat()
        out.append({"name": p.name, "size": st.st_size, "modified": st.st_mtime})
    out.sort(key=lambda f: f["modified"], reverse=True)
    return out


def _resolve_file(name: str):
    base = get_output_dir()
    path = (base / name).resolve()
    if path.parent != base or not path.is_file() or path.suffix.lower() not in ALLOWED_FILE_SUFFIXES:
        raise HTTPException(status_code=404, detail="File not found")
    return path


@router.get("/files/{name}")
def download_file(name: str) -> FileDownloadResponse:
    path = _resolve_file(name)
    return FileDownloadResponse(
        path, filename=path.name, media_type=MEDIA_TYPES[path.suffix.lower()]
    )


@router.delete("/files/{name}")
def delete_file(name: str) -> dict:
    path = _resolve_file(name)
    path.unlink()
    return {"ok": True}