import asyncio
import threading
import time
from pathlib import Path

import pytest
from httpx import AsyncClient

from app.main import app
from app.scribd.queue import ScribdQueue, get_scribd_queue

VALID_URL = "https://www.scribd.com/document/123456789/Some-Title"


def make_runner(file_name: str = "Some-Title.pdf"):
    """Fake engine run: instantly succeeds and produces one file."""

    def runner(job: dict, output_dir: Path, timeout_minutes: int) -> None:
        (output_dir / file_name).write_bytes(b"%PDF-1.4 fake")
        job["files"].append(file_name)
        job["status"] = "done"
        job["progress"] = 100
        job["message"] = "done"

    return runner


@pytest.fixture
def output_dir(tmp_path, monkeypatch) -> Path:
    monkeypatch.setenv("SCRIBD_OUTPUT_DIR", str(tmp_path))
    return tmp_path


@pytest.fixture
def queue(output_dir):
    q = ScribdQueue(runner=make_runner())
    app.dependency_overrides[get_scribd_queue] = lambda: q
    yield q
    app.dependency_overrides.pop(get_scribd_queue, None)


async def wait_for_job(client: AsyncClient, job_id: str, status: str, timeout: float = 3.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        jobs = (await client.get("/scribd/jobs")).json()
        for job in jobs:
            if job["id"] == job_id and job["status"] == status:
                return job
        await asyncio.sleep(0.05)
    raise AssertionError(f"job {job_id} never reached status {status}")


class TestJobs:
    async def test_rejects_non_scribd_links(self, client: AsyncClient, queue):
        for bad in ["https://example.com/document/1", "https://notscribd.com/document/1", "hello"]:
            res = await client.post("/scribd/jobs", json={"url": bad})
            assert res.status_code == 400
            assert res.json()["detail"] == "Not a Scribd link"
        assert (await client.get("/scribd/jobs")).json() == []

    async def test_rejects_unknown_format(self, client: AsyncClient, queue):
        res = await client.post("/scribd/jobs", json={"url": VALID_URL, "format": "exe"})
        assert res.status_code == 422

    async def test_create_run_and_list_job(self, client: AsyncClient, queue):
        res = await client.post("/scribd/jobs", json={"url": VALID_URL, "format": "pdf"})
        assert res.status_code == 200
        created = res.json()
        assert created["url"] == VALID_URL
        assert created["format"] == "pdf"
        # The fake runner can finish before the response is serialized.
        assert created["status"] in ("waiting", "working", "done")

        done = await wait_for_job(client, created["id"], "done")
        assert done["progress"] == 100
        assert done["files"] == ["Some-Title.pdf"]
        assert done["error"] is None

        # newest first
        jobs = (await client.get("/scribd/jobs")).json()
        assert jobs[0]["id"] == created["id"]

        one = await client.get(f"/scribd/jobs/{created['id']}")
        assert one.status_code == 200
        assert one.json()["id"] == created["id"]

    async def test_job_error_is_reported(self, client: AsyncClient, output_dir):
        def failing_runner(job, out, timeout):
            job["status"] = "error"
            job["error"] = "chrome exploded"
            job["message"] = "chrome exploded"

        q = ScribdQueue(runner=failing_runner)
        app.dependency_overrides[get_scribd_queue] = lambda: q

        res = await client.post("/scribd/jobs", json={"url": VALID_URL})
        failed = await wait_for_job(client, res.json()["id"], "error")
        assert failed["error"] == "chrome exploded"
        assert failed["files"] == []

    async def test_cancel_waiting_job_only(self, client: AsyncClient, output_dir):
        started = threading.Event()
        release = threading.Event()

        def blocking_runner(job, out, timeout):
            job["status"] = "working"
            started.set()
            release.wait(5)
            job["status"] = "done"

        q = ScribdQueue(runner=blocking_runner)
        app.dependency_overrides[get_scribd_queue] = lambda: q

        first = (await client.post("/scribd/jobs", json={"url": VALID_URL})).json()
        assert started.wait(3)
        second = (await client.post("/scribd/jobs", json={"url": VALID_URL})).json()

        res = await client.delete(f"/scribd/jobs/{second['id']}")
        assert res.status_code == 200
        assert all(j["id"] != second["id"] for j in (await client.get("/scribd/jobs")).json())

        res = await client.delete(f"/scribd/jobs/{first['id']}")
        assert res.status_code == 409

        res = await client.delete("/scribd/jobs/deadbeef")
        assert res.status_code == 404

        release.set()

    async def test_remove_finished_job_deletes_files_from_disk(self, client: AsyncClient, queue, output_dir: Path):
        res = await client.post("/scribd/jobs", json={"url": VALID_URL})
        done = await wait_for_job(client, res.json()["id"], "done")
        assert (output_dir / "Some-Title.pdf").exists()

        res = await client.delete(f"/scribd/jobs/{done['id']}")
        assert res.status_code == 200
        assert res.json()["deleted_files"] == ["Some-Title.pdf"]
        assert not (output_dir / "Some-Title.pdf").exists()
        assert (await client.get("/scribd/jobs")).json() == []


class TestFiles:
    async def test_list_and_download(self, client: AsyncClient, output_dir: Path):
        (output_dir / "doc.pdf").write_bytes(b"%PDF-1.4 hello")
        (output_dir / "notes.txt").write_text("hello")
        (output_dir / "malware.exe").write_bytes(b"bad")

        files = (await client.get("/scribd/files")).json()
        names = [f["name"] for f in files]
        assert sorted(names) == ["doc.pdf", "notes.txt"]
        assert all(f["size"] > 0 and f["modified"] > 0 for f in files)

        res = await client.get("/scribd/files/doc.pdf")
        assert res.status_code == 200
        assert res.headers["content-type"] == "application/pdf"
        assert res.content == b"%PDF-1.4 hello"

        res = await client.get("/scribd/files/malware.exe")
        assert res.status_code == 404

    async def test_download_rejects_traversal_and_missing(self, client: AsyncClient, output_dir: Path):
        (output_dir.parent / "secret.pdf").write_bytes(b"%PDF-1.4 secret")
        for name in ["..%2Fsecret.pdf", "missing.pdf"]:
            res = await client.get(f"/scribd/files/{name}")
            assert res.status_code == 404

    async def test_delete_file_removes_from_disk(self, client: AsyncClient, output_dir: Path):
        (output_dir / "doc.pdf").write_bytes(b"%PDF-1.4 hello")

        res = await client.delete("/scribd/files/doc.pdf")
        assert res.status_code == 200
        assert res.json() == {"ok": True}
        assert not (output_dir / "doc.pdf").exists()
        assert (await client.get("/scribd/files")).json() == []
        assert (await client.get("/scribd/files/doc.pdf")).status_code == 404

    async def test_delete_file_rejects_traversal_and_missing(self, client: AsyncClient, output_dir: Path):
        (output_dir.parent / "secret.pdf").write_bytes(b"%PDF-1.4 secret")
        for name in ["..%2Fsecret.pdf", "missing.pdf"]:
            res = await client.delete(f"/scribd/files/{name}")
            assert res.status_code == 404
        assert (output_dir.parent / "secret.pdf").exists()