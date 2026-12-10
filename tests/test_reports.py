"""Reports: making, waiting for, downloading and deleting them, and their schedules."""

from __future__ import annotations

import io
from datetime import time
from pathlib import Path
from typing import Any

import pytest
import responses
from responses import matchers

from octoxlabs import NotFoundError, OctoxLabs, WaitTimeoutError
from octoxlabs.models import Inventory, Report, ReportStatus
from tests.conftest import BASE_URL

REPORTS_URL = f"{BASE_URL}/reports/reports"
DOWNLOAD_URL = f"{BASE_URL}/reports/download"
SCHEDULES_URL = f"{BASE_URL}/reports/schedules"
ZIP = b"PK\x03\x04" + b"x" * 200_000


def report(report_id: int = 7, **fields: Any) -> dict[str, Any]:
    return {
        "id": report_id,
        "title": "Linux servers",
        "description": None,
        "status": 2,
        "discovery": None,
        "timestamp": "2026-12-09T10:00:00+03:00",
        "schedule": None,
        "schedule_name": None,
        "parent": None,
        "is_initial": False,
        "is_public": True,
        "user_full_name": " Ada Admin ",
        "updated_at": "2026-12-09T10:00:00+03:00",
        "items": [
            {
                "id": 9,
                "title": "Linux servers",
                "discovery": 42,
                "template": "query_report",
                "report_format": "csv",
                "queries_ids": ["q-1"],
                "queries_names": ["Linux"],
                "dashboards_ids": [],
                "dashboards_names": [],
                "inventory": "cryptographies",
                "report_fields": ["Hostname"],
                "options": {},
                "file_name": "linux.csv",
                "status": 2,
            },
            "x",
        ],
        **fields,
    }


def page(*results: dict[str, Any]) -> dict[str, Any]:
    return {"count": len(results), "results": list(results)}


def test_report_model(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{REPORTS_URL}/7", json=report())

    got = client.reports.get(7)
    [item] = got.items

    assert (got.status, got.is_finished, got.created_by) == (ReportStatus.DONE, True, "Ada Admin")
    assert (item.inventory, item.query_names, item.discovery_id, item.file_name) == (
        Inventory.CRYPTOGRAPHY,
        ["Linux"],
        42,
        "linux.csv",
    )


def test_report_model_tolerates_missing_and_new_values(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        f"{REPORTS_URL}/7",
        json={"id": 7, "status": 9, "items": [{"id": 1, "inventory": "spaceships", "options": [], "status": None}]},
    )

    got = client.reports.get(7)

    assert (int(got.status), got.is_finished, got.created_by, got.items[0].inventory) == (9, True, None, None)
    assert got.items[0].status is ReportStatus.PROCESSING
    assert Report.from_api({"id": 1, "items": None}).items == []


@pytest.mark.parametrize(
    ("inventory", "name"),
    [(Inventory.DEVICE, "devices"), (Inventory.POLICY, "policies"), (Inventory.DATA, "datas")],
)
def test_report_names_of_inventories(inventory: Inventory, name: str) -> None:
    assert (inventory.report_name, Inventory.from_report_name(name)) == (name, inventory)
    assert Inventory.from_report_name(3) is None


def test_list_sends_the_filters(api: responses.RequestsMock, client: OctoxLabs) -> None:
    expected = {
        "status": "4",
        "template": "group_by",
        "report_format": "excel",
        "inventory": "source_codes",
        "scheduled": "false",
        "search": "linux",
        "page": "1",
        "size": "100",
    }
    api.get(REPORTS_URL, match=[matchers.query_param_matcher(expected)], json=page(report()))

    result = client.reports.list(
        status=ReportStatus.PARTIALLY_SUCCESS,
        template="group_by",
        report_format="excel",
        inventory="source_code",
        scheduled=False,
        search="linux",
    )

    assert [item.id for item in result] == [7]


def test_iter(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(REPORTS_URL, match=[matchers.query_param_matcher({"page": "1", "size": "500"})], json=page(report()))

    assert [item.id for item in client.reports.iter()] == [7]


def test_create(api: responses.RequestsMock, client: OctoxLabs) -> None:
    expected = {
        "title": "Linux",
        "description": "d",
        "discovery": 42,
        "items": [
            {
                "title": "Linux",
                "description": "d",
                "discovery": 42,
                "template": "group_by",
                "report_format": "excel",
                "queries": ["q-1"],
                "temporary_query": "OS.Type = Linux",
                "dashboards": [3],
                "inventory": "devices",
                "report_fields": ["Hostname", "OS.Type"],
                "options": {"group_by_field": "OS.Type"},
                "include_logo": True,
                "show_widget_details": False,
            }
        ],
    }
    api.post(REPORTS_URL, match=[matchers.json_params_matcher(expected, strict_match=True)], status=201, json=report())

    got = client.reports.create(
        "Linux",
        report_format="excel",
        template="group_by",
        query_ids=["q-1", "q-1"],
        query="OS.Type = Linux",
        dashboard_ids=[3],
        fields=["Hostname", "OS.Type", "Hostname"],
        discovery_id=42,
        description="d",
        options={"group_by_field": "OS.Type"},
        include_logo=True,
        show_widget_details=False,
    )

    assert got.id == 7


def test_create_with_the_defaults(api: responses.RequestsMock, client: OctoxLabs) -> None:
    item = {"title": "Health", "template": "health_check", "report_format": "pdf", "inventory": "devices"}
    api.post(
        REPORTS_URL,
        match=[matchers.json_params_matcher({"title": "Health", "items": [item]}, strict_match=True)],
        status=201,
        json=report(status=1),
    )

    assert (
        client.reports.create("Health", report_format="pdf", template="health_check").status is ReportStatus.PROCESSING
    )


@pytest.fixture
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    sleeps: list[float] = []
    clock = iter(range(1000))
    monkeypatch.setattr("octoxlabs._waiting.time.sleep", sleeps.append)
    monkeypatch.setattr("octoxlabs._waiting.time.monotonic", lambda: float(next(clock)))
    return sleeps


def test_wait(api: responses.RequestsMock, client: OctoxLabs, no_sleep: list[float]) -> None:
    api.get(f"{REPORTS_URL}/7", json=report(status=1))
    api.get(f"{REPORTS_URL}/7", json=report(status=3))
    seen: list[ReportStatus] = []

    got = client.reports.wait(7, interval=5, on_update=lambda current: seen.append(current.status))

    assert got.status is ReportStatus.FAILED
    assert seen == [ReportStatus.PROCESSING, ReportStatus.FAILED]
    assert no_sleep == [5]


@pytest.mark.usefixtures("no_sleep")
def test_wait_gives_up(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{REPORTS_URL}/7", json=report(status=1))

    with pytest.raises(WaitTimeoutError, match="Report 7 did not finish within 1 seconds"):
        client.reports.wait(7, timeout=1)


def zip_answer(api: responses.RequestsMock, disposition: str | None = "attachment; filename=linux_7.zip") -> None:
    headers = {"Content-Disposition": disposition} if disposition else {}
    api.get(f"{DOWNLOAD_URL}/7", body=ZIP, content_type="application/zip", headers=headers)


def test_download_into_a_directory(api: responses.RequestsMock, client: OctoxLabs, tmp_path: Path) -> None:
    zip_answer(api)

    path = client.reports.download(7, tmp_path)

    assert path == tmp_path / "linux_7.zip"
    assert path.read_bytes() == ZIP
    assert [item.name for item in tmp_path.iterdir()] == ["linux_7.zip"]


@pytest.mark.parametrize(
    ("disposition", "name"),
    [
        ('attachment; filename="../../etc/passwd"', "_.._etc_passwd"),
        ('attachment; filename="..\\..\\windows\\win.ini"', "_.._windows_win.ini"),
        ('attachment; filename=discovery-162-valpha/6108-2026.log', "discovery-162-valpha_6108-2026.log"),
        ('attachment; filename="octox_devices:-os.type-linux_6.zip"', "octox_devices_-os.type-linux_6.zip"),
        ('attachment; filename="what?*|<>.zip"', "what_____.zip"),
        ('attachment; filename="report. "', "report"),
        ('attachment; filename="con.zip"', "_con.zip"),
        ("attachment; filename*=UTF-8''r%C3%A9sum%C3%A9.zip", "r%C3%A9sum%C3%A9.zip"),
        ("attachment; filename=..", "report-7.zip"),
        (None, "report-7.zip"),
    ],
)
def test_download_keeps_the_file_in_the_directory(
    api: responses.RequestsMock, client: OctoxLabs, tmp_path: Path, disposition: str | None, name: str
) -> None:
    zip_answer(api, disposition)

    assert client.reports.download(7, tmp_path) == tmp_path / name


def test_download_to_a_file_path(api: responses.RequestsMock, client: OctoxLabs, tmp_path: Path) -> None:
    zip_answer(api)
    zip_answer(api)
    target = tmp_path / "out.zip"
    target.write_bytes(b"old")

    with pytest.raises(FileExistsError, match="pass overwrite=True") as caught:
        client.reports.download(7, target)
    assert caught.value.filename == str(target)
    assert target.read_bytes() == b"old"

    assert client.reports.download(7, target, overwrite=True) == target
    assert target.read_bytes() == ZIP


def test_a_failed_download_leaves_no_file(
    api: responses.RequestsMock, client: OctoxLabs, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    zip_answer(api)

    def broken(self: Path, target: Path) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", broken)

    with pytest.raises(OSError, match="disk full"):
        client.reports.download(7, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_download_of_a_report_without_a_file(api: responses.RequestsMock, client: OctoxLabs, tmp_path: Path) -> None:
    api.get(f"{DOWNLOAD_URL}/7", status=404, json={"detail": "Not Found"})

    with pytest.raises(NotFoundError):
        client.reports.download(7, tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_download_to_a_stream(api: responses.RequestsMock, client: OctoxLabs) -> None:
    zip_answer(api)
    buffer = io.BytesIO()

    assert client.reports.download_to(7, buffer) == "linux_7.zip"
    assert buffer.getvalue() == ZIP


def test_download_retries_with_a_fresh_access_token(api: responses.RequestsMock, client: OctoxLabs) -> None:
    from tests.conftest import TOKEN_URL, make_jwt

    api.get(f"{DOWNLOAD_URL}/7", status=401, json={"detail": "expired"})
    api.post(TOKEN_URL, json={"access": make_jwt()}, status=201)
    zip_answer(api)

    assert client.reports.download_to(7, io.BytesIO()) == "linux_7.zip"


def test_delete(api: responses.RequestsMock, client: OctoxLabs) -> None:
    deleted = api.delete(f"{REPORTS_URL}/7", status=204)

    client.reports.delete(7)

    assert deleted.call_count == 1


SCHEDULE = {
    "id": 3,
    "name": "Weekly Linux",
    "enabled": True,
    "schedule_type": "weekly",
    "days": "1,3",
    "start_time": "09:30:00",
    "interval_weeks": None,
    "initial_report": 7,
    "description": "",
    "queries_names": ["Linux"],
    "dashboards_names": [],
    "sent_via_email": True,
    "created_by_full_name": "Ada Admin",
    "updated_at": "2026-12-09T10:00:00+03:00",
}


def test_schedules(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        SCHEDULES_URL,
        match=[matchers.query_param_matcher({"search": "linux", "page": "1", "size": "100"})],
        json=page(SCHEDULE),
    )
    api.get(SCHEDULES_URL, match=[matchers.query_param_matcher({"page": "1", "size": "500"})], json=page(SCHEDULE))
    api.get(f"{SCHEDULES_URL}/3", json=SCHEDULE | {"days": "*", "start_time": "soon", "schedule_type": None})

    [listed] = client.report_schedules.list(search="linux")
    got = client.report_schedules.get(3)

    assert (listed.days, listed.at, listed.initial_report_id, listed.sent_via_email) == ([1, 3], time(9, 30), 7, True)
    assert [item.id for item in client.report_schedules.iter()] == [3]
    assert (got.days, got.at, got.schedule_type) == ([0, 1, 2, 3, 4, 5, 6], None, "weekly")
