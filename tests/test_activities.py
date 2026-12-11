"""Activities, system logs, and downloading a discovery's logs."""

from __future__ import annotations

import io
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest
import responses
from responses import matchers

from octoxlabs import BadRequestError, InvalidResponseError, OctoxLabs, UnsupportedError
from octoxlabs.models import ActivityLevel
from tests.conftest import BASE_URL

ACTIVITIES_URL = f"{BASE_URL}/activities/activities"
SYSTEM_URL = f"{BASE_URL}/activities/system"
LOGS_URL = f"{BASE_URL}/discoveries/download"


def activity(**fields: Any) -> dict[str, Any]:
    return {
        "id": 884,
        "verb": 2,
        "level": 3,
        "activity_verb": "removed",
        "activity_level": "Warning",
        "ip_address": "10.0.0.5",
        "user_agent": "octoxlabs-cli/1.0",
        "request_path": "/connectors/connectors/2",
        "text": "admin removed dmz connector",
        "timestamp": "2026-12-10T17:06:45+03:00",
        "timesince": "2 minutes",
        **fields,
    }


def test_list_activities_with_filters(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        ACTIVITIES_URL,
        json={"count": 1, "results": [activity()]},
        match=[matchers.query_string_matcher("user__in=3%2C5&level=4&verb=2&search=dmz&page=1&size=100")],
    )

    page = client.activities.list(user_ids=[3, 5], level=ActivityLevel.ERROR, verb=2, search="dmz")

    item = page.items[0]
    assert (page.count, item.id, item.verb, item.verb_name, item.level) == (
        1,
        884,
        2,
        "removed",
        ActivityLevel.WARNING,
    )
    assert (item.text, item.request_path, item.data) == (
        "admin removed dmz connector",
        "/connectors/connectors/2",
        None,
    )
    assert item.timestamp is not None
    assert item.timestamp.year == 2026


def test_anonymous_activities(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        ACTIVITIES_URL,
        json={"count": 1, "results": [activity(level=None, ip_address="", verb=None)]},
        match=[matchers.query_string_matcher("user__isnull=true&page=1&size=500")],
    )

    items = list(client.activities.iter(anonymous=True))

    assert (items[0].level, items[0].ip_address, items[0].verb) == (ActivityLevel.INFO, None, 0)


def test_users_and_anonymous_together_are_refused(client: OctoxLabs) -> None:
    with pytest.raises(ValueError, match="user_ids or anonymous"):
        client.activities.list(user_ids=[1], anonymous=True)


def test_get_activity_has_its_record(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{ACTIVITIES_URL}/884", json=activity(data={"name": "dmz"}))

    assert client.activities.get(884).data == {"name": "dmz"}


def test_verbs(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        f"{BASE_URL}/activities/verbs",
        json=[{"verb_id": 4, "verb_name": "logged in successfully"}],
        match=[matchers.query_string_matcher("search=logged")],
    )
    api.get(f"{BASE_URL}/activities/verbs", json={"detail": "x"})

    verbs = client.activities.verbs(search="logged")

    assert [(verb.id, verb.name) for verb in verbs] == [(4, "logged in successfully")]
    with pytest.raises(InvalidResponseError):
        client.activities.verbs()


LOG = {
    "adapter_name": "discovery",
    "discovery_id": 158,
    "log_date": "2026-12-10T14:00:00+00:00",
    "log_level": "INFO",
    "message": "Discovery started.",
}


def test_system_logs(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        SYSTEM_URL,
        json={"count": 2, "results": [LOG]},
        match=[
            matchers.query_string_matcher(
                "level=WARNING&adapter_slug=aws-eks&module=fetch&discovery_id=158&text=timed+out&page=1&size=1"
            )
        ],
    )
    second = "level=WARNING&adapter_slug=aws-eks&module=fetch&discovery_id=158&text=timed+out&page=2&size=1"
    api.get(
        SYSTEM_URL,
        json={"count": 2, "results": [LOG | {"module": "fetch"}]},
        match=[matchers.query_string_matcher(second)],
    )

    logs = list(
        client.activities.iter_system_logs(
            level="warning", source="aws-eks", module="fetch", discovery_id=158, text="timed out", page_size=1
        )
    )

    assert [(log.source, log.module, log.discovery_id, log.level) for log in logs] == [
        ("discovery", None, 158, "INFO"),
        ("discovery", "fetch", 158, "INFO"),
    ]
    assert logs[0].message == "Discovery started."


def test_system_logs_without_results(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(SYSTEM_URL, json={"count": 0})

    with pytest.raises(InvalidResponseError):
        client.activities.system_logs()


def test_an_unknown_log_level_is_refused(client: OctoxLabs) -> None:
    with pytest.raises(ValueError, match="Unknown log level 'loud'"):
        client.activities.system_logs(level="loud")


def test_clear_system_logs(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.delete(SYSTEM_URL, status=204, match=[matchers.query_string_matcher("level=DEBUG&discovery_id=12")])

    client.activities.clear_system_logs(level="debug", discovery_id=12)


PROBE = "since=-&page=1&size=1"
RANGE_REFUSED = {"since": ["Use an ISO 8601 date or date-time, e.g. 2026-12-01 or 2026-12-01T09:00:00+03:00."]}


def test_activities_between_two_moments(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(ACTIVITIES_URL, status=400, json=RANGE_REFUSED, match=[matchers.query_string_matcher(PROBE)])
    since = datetime(2026, 12, 1, 9, 30, tzinfo=timezone(timedelta(hours=3)))
    for page_size in (100, 500):
        api.get(
            ACTIVITIES_URL,
            json={"count": 1, "results": [activity()]},
            match=[
                matchers.query_string_matcher(
                    f"since=2026-12-01T09%3A30%3A00%2B03%3A00&until=2026-12-10&page=1&size={page_size}"
                )
            ],
        )

    assert client.activities.list(since=since, until=date(2026, 12, 10)).count == 1
    # the server is asked once whether it reads the range
    assert len(list(client.activities.iter(since=since, until=date(2026, 12, 10)))) == 1


def test_a_range_is_refused_when_the_server_ignores_it(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(ACTIVITIES_URL, json={"count": 1, "results": [activity()]}, match=[matchers.query_string_matcher(PROBE)])

    with pytest.raises(UnsupportedError, match="cannot filter /activities/activities by date"):
        client.activities.list(since=date(2026, 12, 1))


def test_clearing_by_date_deletes_nothing_on_a_server_that_ignores_dates(
    api: responses.RequestsMock, client: OctoxLabs
) -> None:
    api.get(SYSTEM_URL, json={"count": 1, "results": [LOG]}, match=[matchers.query_string_matcher(PROBE)])

    with pytest.raises(UnsupportedError):
        client.activities.clear_system_logs(until=date(2026, 12, 1))
    # no DELETE was registered: responses would have failed the call above with a ConnectionError


def test_clear_system_logs_until_a_day(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(SYSTEM_URL, status=400, json=RANGE_REFUSED, match=[matchers.query_string_matcher(PROBE)])
    api.delete(SYSTEM_URL, status=204, match=[matchers.query_string_matcher("level=INFO&until=2026-12-01")])

    client.activities.clear_system_logs(level="info", until=date(2026, 12, 1))


def test_system_logs_in_a_range(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(SYSTEM_URL, status=400, json=RANGE_REFUSED, match=[matchers.query_string_matcher(PROBE)])
    api.get(
        SYSTEM_URL,
        json={"count": 1, "results": [LOG]},
        match=[matchers.query_string_matcher("since=2026-12-01T09%3A00%3A00&page=1&size=1")],
    )

    logs = list(client.activities.iter_system_logs(since=datetime(2026, 12, 1, 9), page_size=1))

    assert len(logs) == 1


def test_a_probe_refused_for_another_reason_is_raised(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(SYSTEM_URL, status=400, json={"size": ["bad"]}, match=[matchers.query_string_matcher(PROBE)])

    with pytest.raises(BadRequestError):
        client.activities.system_logs(since=date(2026, 12, 1))


def test_a_range_bound_must_be_a_date(client: OctoxLabs) -> None:
    with pytest.raises(TypeError, match="not str"):
        client.activities.list(since="2026-12-01")  # type: ignore[arg-type]


LOG_FILE = b"[2026-12-10: INFO ID/158] name=discovery module= message=Discovery started.\n"


def test_download_a_discoverys_logs(api: responses.RequestsMock, client: OctoxLabs, tmp_path: Path) -> None:
    api.post(
        LOGS_URL,
        body=LOG_FILE,
        content_type="text/plain",
        headers={"Content-Disposition": "attachment; filename=discovery-158-v6110-202612101400.log"},
        match=[
            matchers.json_params_matcher(
                {"discovery_id": 158, "level": "ERROR", "adapter_slug": "aws-eks", "query_text": "timed out"}
            )
        ],
    )

    path = client.discoveries.download_logs(158, tmp_path, level="error", source="aws-eks", text="timed out")

    assert path == tmp_path / "discovery-158-v6110-202612101400.log"
    assert path.read_bytes() == LOG_FILE


def test_download_logs_to_a_file_object(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(LOGS_URL, body=LOG_FILE, match=[matchers.json_params_matcher({"discovery_id": 9, "module": "fetch"})])
    out = io.BytesIO()

    name = client.discoveries.download_logs_to(9, out, module="fetch")

    assert (name, out.getvalue()) == ("discovery-9.log", LOG_FILE)


def test_download_logs_keeps_a_file_that_is_there(
    api: responses.RequestsMock, client: OctoxLabs, tmp_path: Path
) -> None:
    target = tmp_path / "logs.txt"
    target.write_text("mine")
    api.post(LOGS_URL, body=LOG_FILE)
    api.post(LOGS_URL, body=LOG_FILE)

    with pytest.raises(FileExistsError):
        client.discoveries.download_logs(9, target)
    assert target.read_text() == "mine"
    client.discoveries.download_logs(9, target, overwrite=True)
    assert target.read_bytes() == LOG_FILE
    assert json.loads(api.calls[-1].request.body or "{}") == {"discovery_id": 9}
