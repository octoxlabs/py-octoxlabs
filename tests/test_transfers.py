"""Exporting records as a JSON file and importing such a file."""

from __future__ import annotations

import io
import json
import logging
from pathlib import Path
from typing import Any

import pytest
import responses
from responses import matchers

from octoxlabs import NotFoundError, OctoxLabs, WaitTimeoutError
from octoxlabs.resources import transfers
from octoxlabs.resources.transfers import check_export, query_ids_in
from tests.conftest import BASE_URL

EXPORT_URL = f"{BASE_URL}/export-import/export"
IMPORT_URL = f"{BASE_URL}/export-import/import"
STATUS_URL = f"{BASE_URL}/export-import/import/status"
QUERY = {"id": "q-1", "name": "Linux", "text": "OS.Type = Linux", "type": 1, "used_queries": []}
EXPORT = {"export_type": "queries", "results": [QUERY]}
STATUS = {
    "job_id": "j1",
    "status": "completed",
    "phase": "creating",
    "total_rows": 2,
    "processed_rows": 2,
    "successful": 1,
    "failed": 1,
    "errors": ["Row 1: bad"],
    "started_at": "2026-12-10T10:00:00+03:00",
    "completed_at": "2026-12-10T10:00:02+03:00",
    "progress": 100.0,
}


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = iter(range(0, 10_000, 1))
    monkeypatch.setattr("octoxlabs._waiting.time.sleep", lambda seconds: None)
    monkeypatch.setattr("octoxlabs._waiting.time.monotonic", lambda: float(next(clock)))


def sent(api: responses.RequestsMock, index: int) -> bytes:
    content = api.calls[index].request.body
    assert isinstance(content, bytes)
    return content


def body(expected: dict[str, Any]) -> list[Any]:
    return [matchers.json_params_matcher(expected, strict_match=True)]


def test_export(api: responses.RequestsMock, client: OctoxLabs) -> None:
    sent = {"export_type": "queries", "include_asset_ids": True, "enable_tag_export": False, "export_ids": ["q-1"]}
    api.post(EXPORT_URL, json=EXPORT, match=body(sent))

    data = client.export_import.export("queries", ids=["q-1", "q-1"], include_asset_ids=True, include_tags=False)

    assert data == EXPORT


def test_export_to_a_file_or_a_stream(api: responses.RequestsMock, client: OctoxLabs, tmp_path: Path) -> None:
    content = json.dumps(EXPORT).encode()
    named = {"Content-Disposition": "attachment; filename=queries-2026-12-10-1a2b3c4d.json"}
    everything = {"export_type": "queries", "include_asset_ids": False, "enable_tag_export": True}
    api.post(EXPORT_URL, body=content, headers=named, match=body(everything))
    api.post(EXPORT_URL, body=content)
    out = io.BytesIO()

    path = client.export_import.export_file("queries", tmp_path)
    name = client.export_import.export_to("queries", out)

    assert (path.name, path.read_bytes()) == ("queries-2026-12-10-1a2b3c4d.json", content)
    assert (name, out.getvalue()) == ("queries.json", content)


def test_export_of_an_unknown_kind(client: OctoxLabs) -> None:
    with pytest.raises(ValueError, match="unknown export type 'spaceships'"):
        client.export_import.export("spaceships")


def test_import_a_file(api: responses.RequestsMock, client: OctoxLabs, tmp_path: Path) -> None:
    api.post(IMPORT_URL, status=202, json={"job_id": "j1", "message": "Import started."})
    api.post(IMPORT_URL, status=202, json={"job_id": "j2", "message": "Import started."})
    named = tmp_path / "queries.json"
    named.write_text(json.dumps(EXPORT))
    unnamed = tmp_path / "export"
    unnamed.write_text(json.dumps(EXPORT))

    first = client.export_import.import_file(named)
    second = client.export_import.import_file(unnamed)

    assert (first.id, first.status, second.id) == ("j1", "processing", "j2")
    request = api.calls[1].request
    assert request.headers["Content-Type"].startswith("multipart/form-data")
    assert b'filename="queries.json"' in sent(api, 1)
    assert b'filename="export.json"' in sent(api, 2)


def test_import_data_logs_the_form_not_its_content(
    api: responses.RequestsMock, client: OctoxLabs, caplog: pytest.LogCaptureFixture
) -> None:
    api.post(IMPORT_URL, status=202, json={"job_id": "j1"})

    with caplog.at_level(logging.DEBUG, logger="octoxlabs"):
        client.export_import.import_data(EXPORT, filename="mine.json")

    assert "{'file': '<mine.json, " in caplog.text
    assert "OS.Type = Linux" not in caplog.text


def test_a_large_file_goes_up_in_chunks(
    api: responses.RequestsMock, client: OctoxLabs, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(transfers, "CHUNK_SIZE", 50)
    content = json.dumps(EXPORT).encode()
    api.post(
        f"{BASE_URL}/upload/initiate",
        json={"upload_id": "u1"},
        match=body({"filename": "import.json", "total_size": len(content), "total_chunks": 3}),
    )
    for _ in range(3):
        api.post(f"{BASE_URL}/upload/chunk", json={"received": True})
    api.post(IMPORT_URL, status=202, json={"job_id": "j1"}, match=body({"upload_id": "u1"}))
    progress: list[tuple[int, int]] = []

    job = client.export_import.import_data(EXPORT, on_upload=lambda sent, total: progress.append((sent, total)))

    assert job.id == "j1"
    assert progress == [(50, len(content)), (100, len(content)), (len(content), len(content))]
    chunk = sent(api, 3)
    assert b'name="chunk_index"\r\n\r\n1' in chunk
    assert b'name="upload_id"\r\n\r\nu1' in chunk


def test_a_large_file_without_progress(
    api: responses.RequestsMock, client: OctoxLabs, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(transfers, "CHUNK_SIZE", 1000)
    monkeypatch.setattr(transfers, "MAX_IMPORT_SIZE", 3000)
    api.post(f"{BASE_URL}/upload/initiate", json={"upload_id": "u1"})
    api.post(f"{BASE_URL}/upload/chunk", json={"received": True})
    api.post(f"{BASE_URL}/upload/chunk", json={"received": True})
    api.post(IMPORT_URL, status=202, json={"job_id": "j1"})

    assert client.export_import.import_data(EXPORT | {"results": [QUERY] * 12}).id == "j1"


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"{not json", "not a JSON file"),
        (b"\xff\xfe", "not a JSON file"),
        (b'{"export_type": "queries"}', "an export holds only export_type and results"),
        (b'{"export_type": "spaceships", "results": []}', "unknown export_type 'spaceships'"),
        (b'{"export_type": "queries", "results": [1]}', "results must be a list of objects"),
    ],
)
def test_import_checks_the_file_first(client: OctoxLabs, tmp_path: Path, content: bytes, message: str) -> None:
    path = tmp_path / "bad.json"
    path.write_bytes(content)

    with pytest.raises(ValueError, match=message):
        client.export_import.import_file(path)


def test_import_refuses_a_file_too_large(client: OctoxLabs, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(transfers, "MAX_IMPORT_SIZE", 10)

    with pytest.raises(ValueError, match="larger than 0 MB"):
        client.export_import.import_data(EXPORT)


def test_import_status(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{STATUS_URL}/j1", json=STATUS)

    job = client.export_import.import_status("j1")

    assert (job.status, job.total, job.processed, job.successful, job.failed, job.progress) == (
        "completed", 2, 2, 1, 1, 100.0,
    )  # fmt: skip
    assert job.errors == ["Row 1: bad"]
    assert job.is_finished
    assert job.started_at is not None
    assert job.completed_at is not None
    assert job.inactive_users is None


def test_import_status_counts_inactive_users(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{STATUS_URL}/j1", json=STATUS | {"inactive_users": 2})

    assert client.export_import.import_status("j1").inactive_users == 2


def test_wait_for_an_import_that_is_queued_first(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{STATUS_URL}/j1", status=404, json={"detail": "Job not found or expired."})
    api.get(f"{STATUS_URL}/j1", json=STATUS | {"status": "processing", "progress": 50})
    api.get(f"{STATUS_URL}/j1", json=STATUS)
    seen: list[str] = []

    job = client.export_import.wait_import("j1", on_update=lambda current: seen.append(current.status))

    assert seen == ["queued", "processing", "completed"]
    assert job.status == "completed"


def test_wait_for_an_import_the_server_forgot(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{STATUS_URL}/j1", json=STATUS | {"status": "processing"})
    api.get(f"{STATUS_URL}/j1", status=404, json={"detail": "Job not found or expired."})

    with pytest.raises(NotFoundError):
        client.export_import.wait_import("j1")


def test_wait_for_an_import_the_server_never_knew(api: responses.RequestsMock, client: OctoxLabs) -> None:
    # The clock moves a second at each reading: past the grace after some tries.
    api.get(f"{STATUS_URL}/j1", status=404, json={"detail": "Job not found or expired."})

    with pytest.raises(NotFoundError):
        client.export_import.wait_import("j1")


def test_wait_for_an_import_times_out(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{STATUS_URL}/j1", json=STATUS | {"status": "processing"})

    with pytest.raises(WaitTimeoutError) as raised:
        client.export_import.wait_import("j1", timeout=1)

    assert raised.value.last is not None


def test_check_export_and_query_ids() -> None:
    dashboards = {
        "export_type": "dashboards",
        "results": [{"name": "Main", "charts": [{"rows": [{"query": QUERY}, {"query": QUERY | {"id": "q-2"}}]}]}],
    }

    assert check_export(dashboards) is dashboards
    assert query_ids_in(dashboards) == {"q-1", "q-2"}
    assert query_ids_in({"export_type": "tags", "results": [{"id": 3, "name": "a", "text": "", "type": 1}]}) == set()
