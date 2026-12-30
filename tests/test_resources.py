"""Tests of the REST resources: the requests they send and how they read the answers."""

from __future__ import annotations

from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
import responses
from responses import matchers

from octoxlabs import BadRequestError, InvalidResponseError, OctoxLabs, WaitTimeoutError
from octoxlabs.models import (
    AdapterStatus,
    DiscoveryConnectionStatus,
    DiscoveryStatus,
    DiscoveryStepStatus,
    Inventory,
)
from tests.conftest import BASE_URL


def page(results: list[dict[str, object]], count: int | None = None) -> dict[str, object]:
    return {"count": len(results) if count is None else count, "next": None, "previous": None, "results": results}


def adapter(adapter_id: int, slug: str) -> dict[str, object]:
    return {"id": adapter_id, "name": slug.title(), "slug": slug, "status": 1}


def query_string(expected: str) -> list[Callable[..., Any]]:
    return [matchers.query_string_matcher(expected)]


# -- Paging -------------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("page_number", "size"), [(0, 10), (1, 0), (1, 501)])
def test_paging_arguments_are_checked_before_sending(client: OctoxLabs, page_number: int, size: int) -> None:
    with pytest.raises(ValueError, match="must be"):
        client.adapters.list(page=page_number, size=size)


def test_list_returns_a_page(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        f"{BASE_URL}/adapters/adapters",
        json=page([adapter(1, "aws-eks")], count=885),
        match=query_string("page=2&size=1"),
    )

    result = client.adapters.list(page=2, size=1)

    assert (result.count, result.page, result.size, result.has_next) == (885, 2, 1, True)
    assert [item.slug for item in result] == ["aws-eks"]


def test_iter_fetches_pages_until_count_is_reached(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/adapters/adapters"
    api.get(url, json=page([adapter(1, "a"), adapter(2, "b")], count=3), match=query_string("page=1&size=2"))
    api.get(url, json=page([adapter(3, "c")], count=3), match=query_string("page=2&size=2"))

    assert [item.id for item in client.adapters.iter(page_size=2)] == [1, 2, 3]


@pytest.mark.parametrize("body", [[], {"count": 1}])
def test_list_rejects_a_body_that_is_not_a_page(api: responses.RequestsMock, client: OctoxLabs, body: object) -> None:
    api.get(f"{BASE_URL}/adapters/adapters", json=body)

    with pytest.raises(InvalidResponseError):
        client.adapters.list()


# -- Adapters and connections ---------------------------------------------------------------------------------------


def test_adapter_filters(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        f"{BASE_URL}/adapters/adapters",
        json=page([]),
        match=query_string("search=aws&status=3&groups=Cloud%2CEDR&page=1&size=100"),
    )

    client.adapters.list(search="aws", status=AdapterStatus.ERROR, groups=["Cloud", "EDR"])


def test_find_matches_exactly_among_search_results(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        f"{BASE_URL}/adapters/adapters",
        json=page([adapter(1, "active-directory-ds"), adapter(16, "active-directory")]),
        match=query_string("search=active-directory&page=1&size=500"),
    )

    found = client.adapters.find("active-directory")

    assert found is not None
    assert found.id == 16


def test_find_returns_none_without_exact_match(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/adapters/adapters", json=page([adapter(1, "active-directory-ds")]))

    assert client.adapters.find("active-directory") is None


def test_get_adapter(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/adapters/adapters/16", json=adapter(16, "active-directory"))

    assert client.adapters.get(16).slug == "active-directory"


def test_get_rejects_a_body_that_is_not_an_object(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/adapters/adapters/16", json=[1])

    with pytest.raises(InvalidResponseError, match="Expected a record"):
        client.adapters.get(16)


def test_connection_filters(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/adapters/connections"
    api.get(url, json=page([]), match=query_string("adapter=16&enabled=false&page=1&size=100"))
    api.get(url, json=page([]), match=query_string("search=prod&page=1&size=500"))

    client.connections.list(adapter_id=16, enabled=False)
    list(client.connections.iter(search="prod"))


def test_create_connection_sends_options_by_name(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        f"{BASE_URL}/adapters/options/16",
        json=[{"name": "host", "input_type": "char"}, {"name": "port", "input_type": "int"}],
    )
    api.post(
        f"{BASE_URL}/adapters/connections",
        status=201,
        json={"id": 5, "name": "ad", "adapter": 16, "enabled": True},
        match=[
            matchers.json_params_matcher(
                {
                    "adapter": 16,
                    "name": "ad",
                    "enabled": True,
                    "option_connections": [{"name": "host", "value": "dc01"}, {"name": "port", "value": 636}],
                }
            )
        ],
    )

    connection = client.connections.create(adapter_id=16, name="ad", options={"host": "dc01", "port": 636})

    assert connection.id == 5


def test_get_and_delete_connection(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/adapters/connections/5", json={"id": 5, "name": "ad", "adapter": 16})
    api.delete(f"{BASE_URL}/adapters/connections/5", status=204)

    assert client.connections.get(5).name == "ad"
    client.connections.delete(5)


CONNECTION_URL = f"{BASE_URL}/adapters/connections/5"
CONNECTION_TEST_URL = f"{BASE_URL}/adapters/test/5"


def saved_connection(api: responses.RequestsMock) -> None:
    api.get(
        CONNECTION_URL,
        json={
            "id": 5,
            "name": "aws",
            "adapter": 16,
            "option_connections": [
                {"name": "region", "typed_value": "eu-west-1", "is_sensitive": False},
                {"name": "verify", "typed_value": True, "is_sensitive": False},
                {"name": "secret_key", "typed_value": "**********", "is_sensitive": True},
                {"name": "proxy", "typed_value": None, "is_sensitive": False},
            ],
        },
    )


def test_connection_test_sends_the_saved_settings_back(api: responses.RequestsMock, client: OctoxLabs) -> None:
    saved_connection(api)
    api.post(
        CONNECTION_TEST_URL,
        json={"data": {"Account": "1234"}, "status": 200},
        match=[
            matchers.json_params_matcher(
                {
                    "options": [
                        {"name": "region", "value": "eu-west-1"},
                        {"name": "verify", "value": True},
                        {"name": "secret_key", "value": "**********"},
                        {"name": "proxy", "value": None},
                    ]
                }
            )
        ],
    )

    result = client.connections.test(5)

    assert (result.connection_id, result.ok, result.status_code, result.message) == (5, True, 200, None)
    assert result.data == {"Account": "1234"}


def test_connection_test_changes_the_given_settings(api: responses.RequestsMock, client: OctoxLabs) -> None:
    saved_connection(api)
    api.post(
        CONNECTION_TEST_URL,
        json={"data": {}, "status": 200},
        match=[
            matchers.json_params_matcher(
                {
                    "options": [
                        {"name": "region", "value": "us-east-1"},
                        {"name": "verify", "value": True},
                        {"name": "secret_key", "value": "new-secret"},
                        {"name": "proxy", "value": None},
                    ]
                }
            )
        ],
    )

    assert client.connections.test(5, options={"region": "us-east-1", "secret_key": "new-secret"}).ok


def test_connection_test_rejects_unknown_settings_before_sending(
    api: responses.RequestsMock, client: OctoxLabs
) -> None:
    saved_connection(api)

    with pytest.raises(ValueError, match=r"no setting named hots \(it has: proxy, region, secret_key, verify\)"):
        client.connections.test(5, options={"hots": "dc01"})


@pytest.mark.parametrize(
    ("body", "status_code", "message"),
    [
        ({"data": {"detail": "Invalid credentials"}, "status": 401}, 401, "Invalid credentials"),
        ({"data": "Access denied", "status": 403}, 403, "Access denied"),
        ({"data": {"detail": "Connection timed out", "status": 400}}, 400, "Connection timed out"),
        ({"data": None, "status": None}, None, None),
    ],
)
def test_failed_connection_test_is_a_result(
    api: responses.RequestsMock,
    client: OctoxLabs,
    body: dict[str, object],
    status_code: int | None,
    message: str | None,
) -> None:
    saved_connection(api)
    api.post(CONNECTION_TEST_URL, status=400, json=body)

    result = client.connections.test(5)

    assert (result.ok, result.status_code, result.message) == (False, status_code, message)


def test_connection_test_raises_when_a_setting_is_rejected(api: responses.RequestsMock, client: OctoxLabs) -> None:
    saved_connection(api)
    api.post(CONNECTION_TEST_URL, status=400, json={"connector": "Invalid connector token."})

    with pytest.raises(BadRequestError, match="Invalid connector token"):
        client.connections.test(5)


# -- Discoveries ----------------------------------------------------------------------------------------------------


def discovery(discovery_id: int, status: int = 2) -> dict[str, object]:
    return {"id": discovery_id, "status": status, "progress": 100.0}


def test_discovery_filters(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/discoveries/discoveries"
    api.get(url, json=page([discovery(1)]), match=query_string("status_in=1%2C2&is_adapterized=false&page=1&size=100"))
    api.get(url, json=page([]), match=query_string("page=1&size=500"))

    client.discoveries.list(statuses=[DiscoveryStatus.RUNNING, DiscoveryStatus.DONE], adapterized=False)
    list(client.discoveries.iter(statuses=[]))


def test_get_discovery(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/discoveries/discoveries/7", json=discovery(7))

    assert client.discoveries.get(7).id == 7


def test_discovery_connections(api: responses.RequestsMock, client: OctoxLabs) -> None:
    row = {"id": 1, "discovery_id": 7, "connection_id": 33, "status": 3, "inventory": "device"}
    api.get(
        f"{BASE_URL}/discoveries/connections",
        json=page([row]),
        match=query_string("discovery_id=7&status=3&inventory=device&page=1&size=500"),
    )
    api.get(f"{BASE_URL}/discoveries/connections", json=page([]), match=query_string("discovery_id=8&page=1&size=500"))

    rows = client.discoveries.connections(7, status=DiscoveryConnectionStatus.ERROR, inventory="device")

    assert [(item.connection_id, item.status) for item in rows] == [(33, DiscoveryConnectionStatus.ERROR)]
    assert client.discoveries.connections(8) == []


def test_last_discovery(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/discoveries/last", json=discovery(157, status=1))

    last = client.discoveries.last()

    assert last is not None
    assert last.status is DiscoveryStatus.RUNNING


def test_discovery_steps(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/discoveries/steps"
    done = {
        "id": 31,
        "discovery_id": 7,
        "step": "refresh_indexes",
        "status": 2,
        "start_time": "2026-12-30T15:15:10+03:00",
        "end_time": "2026-12-30T15:15:12+03:00",
        "duration": "00:00:02",
        "queue_duration": "00:01:00.500000",
    }
    queued = {"id": 32, "discovery_id": 7, "step": "run_case_rules", "status": 4, "duration": None}
    api.get(url, json=page([queued, done]), match=query_string("discovery_id=7&page=1&size=500"))
    api.get(url, json=page([]), match=query_string("discovery_id=7&status=3&page=1&size=500"))

    first, second = client.discoveries.steps(7)

    assert (first.name, first.status) == ("refresh_indexes", DiscoveryStepStatus.DONE)
    assert (first.duration, first.queue_duration) == (timedelta(seconds=2), timedelta(seconds=60.5))
    assert (second.status, second.started_at, second.duration) == (DiscoveryStepStatus.QUEUED, None, None)
    assert client.discoveries.steps(7, status=DiscoveryStepStatus.ERROR) == []


def test_last_discovery_is_none_without_discoveries(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/discoveries/last", json={"status": 2, "progress": 0.0})

    assert client.discoveries.last() is None


def test_start_discovery(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/discoveries/discoveries"
    api.post(url, status=201, json=discovery(8, 1), match=[matchers.json_params_matcher({})])
    api.post(
        url, status=201, json=discovery(9, 4), match=[matchers.json_params_matcher({"adapterized_connections": [3]})]
    )

    assert client.discoveries.start().id == 8
    assert client.discoveries.start(connection_ids=[3]).status is DiscoveryStatus.PENDING


class FakeClock:
    """Stands in for the ``time`` module: sleeping moves the clock forward at once."""

    def __init__(self) -> None:
        self.now = 0.0
        self.sleeps: list[float] = []

    def monotonic(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.sleeps.append(seconds)
        self.now += seconds


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> FakeClock:
    fake = FakeClock()
    monkeypatch.setattr("octoxlabs._waiting.time", fake)
    return fake


@pytest.mark.parametrize("final_status", [DiscoveryStatus.DONE, DiscoveryStatus.ERROR, 9])
def test_wait_polls_until_the_discovery_finishes(
    api: responses.RequestsMock, client: OctoxLabs, clock: FakeClock, final_status: int
) -> None:
    url = f"{BASE_URL}/discoveries/discoveries/7"
    for status in (DiscoveryStatus.PENDING, DiscoveryStatus.RUNNING, final_status):
        api.get(url, json=discovery(7, status=status))

    seen: list[int] = []
    result = client.discoveries.wait(7, interval=5, on_update=lambda found: seen.append(found.status))

    assert (result.id, result.status, result.is_finished) == (7, final_status, True)
    assert clock.sleeps == [5, 5]
    assert seen == [DiscoveryStatus.PENDING, DiscoveryStatus.RUNNING, final_status]


def test_wait_gives_up_after_the_timeout(api: responses.RequestsMock, client: OctoxLabs, clock: FakeClock) -> None:
    url = f"{BASE_URL}/discoveries/discoveries/7"
    for _ in range(3):
        api.get(url, json=discovery(7, status=DiscoveryStatus.RUNNING))

    with pytest.raises(WaitTimeoutError, match="Discovery 7 did not finish within 25 seconds") as excinfo:
        client.discoveries.wait(7, interval=10, timeout=25)

    assert excinfo.value.last.status is DiscoveryStatus.RUNNING
    assert clock.sleeps == [10, 10, 5]


@pytest.mark.parametrize(("interval", "timeout"), [(0, None), (-1, None), (10, 0)])
def test_wait_checks_its_arguments(client: OctoxLabs, interval: float, timeout: float | None) -> None:
    with pytest.raises(ValueError, match="must be greater than 0"):
        client.discoveries.wait(7, interval=interval, timeout=timeout)


# -- Queries --------------------------------------------------------------------------------------------------------


def saved_query(query_id: str, name: str) -> dict[str, object]:
    return {"id": query_id, "name": name, "text": "*", "type": 1}


def test_query_filters(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/queries/queries"
    api.get(url, json=page([]), match=query_string("search=win&type=2&temporary=false&page=1&size=100"))
    api.get(url, json=page([]), match=query_string("type=14&page=1&size=500"))

    client.queries.list(search="win", inventory=Inventory.USER, temporary=False)
    list(client.queries.iter(inventory="cryptography"))


def test_find_query_by_name_within_inventory(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        f"{BASE_URL}/queries/queries",
        json=page([saved_query("a", "Windows servers"), saved_query("b", "Windows")]),
        match=query_string("type=1&search=Windows&page=1&size=500"),
    )

    found = client.queries.find("Windows", inventory="device")

    assert found is not None
    assert found.id == "b"


def test_query_detail_paths_quote_the_id(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/queries/queries/a%2Fb", json=saved_query("a/b", "x"))

    assert client.queries.get("a/b").id == "a/b"


def test_create_query(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        f"{BASE_URL}/queries/queries",
        status=201,
        json=saved_query("n", "Windows users"),
        match=[
            matchers.json_params_matcher(
                {"name": "Windows users", "text": "OS.Type = windows", "type": 2, "is_public": False, "tag": [4]}
            )
        ],
    )

    created = client.queries.create(
        name="Windows users", text="OS.Type = windows", inventory="user", is_public=False, tag_ids=[4]
    )

    assert created.id == "n"


def test_update_query_sends_only_given_fields(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.patch(
        f"{BASE_URL}/queries/queries/n",
        json=saved_query("n", "Renamed"),
        match=[matchers.json_params_matcher({"name": "Renamed", "tag": []})],
    )

    assert client.queries.update("n", name="Renamed", tag_ids=[]).name == "Renamed"


def test_delete_query(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.delete(f"{BASE_URL}/queries/queries/n", status=204)

    client.queries.delete("n")


# -- Dashboards -----------------------------------------------------------------------------------------------------


def test_dashboards(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/dashboards/dashboards"
    board = {"id": 1, "name": "Main"}
    api.get(url, json=page([board]), match=query_string("search=Main&page=1&size=100"))
    api.get(url, json=page([board]), match=query_string("page=1&size=500"))
    api.get(url, json=page([board]), match=query_string("search=Main&page=1&size=500"))
    api.get(f"{url}/1", json=board)
    api.post(
        url,
        status=201,
        json=board,
        match=[matchers.json_params_matcher({"name": "Main", "is_public": False, "groups": [2]})],
    )
    api.patch(f"{url}/1", json=board, match=[matchers.json_params_matcher({"description": "d"})])
    api.delete(f"{url}/1", status=204)

    assert client.dashboards.list(search="Main").count == 1
    assert [item.id for item in client.dashboards.iter()] == [1]
    assert client.dashboards.find("Main") is not None
    assert client.dashboards.get(1).name == "Main"
    client.dashboards.create(name="Main", is_public=False, group_ids=[2])
    client.dashboards.update(1, description="d")
    client.dashboards.delete(1)


def test_dashboard_charts_and_widgets_read_every_page(api: responses.RequestsMock, client: OctoxLabs) -> None:
    charts = f"{BASE_URL}/dashboards/charts"
    api.get(charts, json=page([{"id": 1}], count=501), match=query_string("dashboard=3&page=1&size=500"))
    api.get(charts, json=page([{"id": 2}], count=501), match=query_string("dashboard=3&page=2&size=500"))
    api.get(f"{BASE_URL}/widgets/widgets", json=page([{"id": 7, "widget_data": {"result": 1}}]))

    assert client.dashboards.charts(3) == [{"id": 1}, {"id": 2}]
    assert client.dashboards.widgets(3) == [{"id": 7, "widget_data": {"result": 1}}]


def test_dashboard_charts_reject_a_body_that_is_not_a_page(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/dashboards/charts", json={"count": 1})

    with pytest.raises(InvalidResponseError, match="without results"):
        client.dashboards.charts(3)


def dashboard_with_items(api: responses.RequestsMock) -> None:
    api.get(f"{BASE_URL}/dashboards/dashboards/3", json={"id": 3, "name": "Cloud"})
    api.get(
        f"{BASE_URL}/dashboards/charts",
        json=page([{"id": 1, "name": "Coverage", "rows": [{"count": 9}]}, {"id": 2, "name": "New", "rows": []}]),
    )
    api.get(f"{BASE_URL}/widgets/widgets", json=page([{"id": 7, "slug": "trend", "widget_data": {"result": 9}}]))


def test_dashboard_data(api: responses.RequestsMock, client: OctoxLabs) -> None:
    dashboard_with_items(api)

    data = client.dashboards.data(3)

    assert data.dashboard.name == "Cloud"
    assert [chart["id"] for chart in data.charts] == [1, 2]
    assert data.widgets == [{"id": 7, "slug": "trend", "widget_data": {"result": 9}}]
    assert data.discovery_id is None


def test_dashboard_data_of_a_discovery_lays_the_saved_data_over_the_current_items(
    api: responses.RequestsMock, client: OctoxLabs
) -> None:
    dashboard_with_items(api)
    api.post(
        f"{BASE_URL}/dashboards/discovery-data",
        json={
            "discovery": 40,
            "charts": [{"id": 1, "rows": [{"count": 4}]}, {"id": 5, "rows": [{"count": 2}]}],
            "widgets": [{"id": 7, "widget_data": {"result": 4}}],
        },
        match=[matchers.json_params_matcher({"discovery_id": 40, "dashboard_id": 3})],
    )

    data = client.dashboards.data(3, discovery_id=40)

    assert data.charts == [{"id": 1, "name": "Coverage", "rows": [{"count": 4}]}, {"id": 5, "rows": [{"count": 2}]}]
    assert data.widgets == [{"id": 7, "slug": "trend", "widget_data": {"result": 4}}]
    assert data.discovery_id == 40


def test_dashboard_data_rejects_saved_data_without_items(api: responses.RequestsMock, client: OctoxLabs) -> None:
    dashboard_with_items(api)
    api.post(f"{BASE_URL}/dashboards/discovery-data", json={"discovery": 40})

    with pytest.raises(InvalidResponseError, match="no list of items"):
        client.dashboards.data(3, discovery_id=40)


# -- Users, groups and permissions ----------------------------------------------------------------------------------


def account(user_id: int, username: str) -> dict[str, object]:
    return {"id": user_id, "username": username}


def test_users(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/users/users"
    api.get(url, json=page([account(7, "jdoe")]), match=query_string("role=admin&page=1&size=100"))
    api.get(url, json=page([account(7, "jdoe")]), match=query_string("search=j&page=1&size=500"))
    api.get(
        url, json=page([account(8, "jdoe2"), account(7, "jdoe")]), match=query_string("search=jdoe&page=1&size=500")
    )
    api.get(f"{url}/7", json=account(7, "jdoe"))
    api.post(
        url,
        status=201,
        json=account(9, "new"),
        match=[
            matchers.json_params_matcher(
                {
                    "username": "new",
                    "email": "n@example.com",
                    "first_name": "N",
                    "last_name": "U",
                    "password": "S3cret!pass",
                    "password2": "S3cret!pass",
                    "role": "normal",
                    "group_ids": [2],
                    "is_active": False,
                }
            )
        ],
    )
    api.delete(f"{url}/9", status=204)

    assert client.users.list(role="admin").items[0].username == "jdoe"
    assert [user.id for user in client.users.iter(search="j")] == [7]
    found = client.users.find("jdoe")
    assert found is not None
    assert found.id == 7
    assert client.users.get(7).username == "jdoe"
    created = client.users.create(
        username="new",
        email="n@example.com",
        first_name="N",
        last_name="U",
        password="S3cret!pass",
        role="normal",
        group_ids=[2],
    )
    assert created.id == 9
    client.users.delete(9)


def test_create_an_ldap_user(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        f"{BASE_URL}/users/users",
        status=201,
        json=account(9, "jdoe") | {"is_ldap": True},
        match=[
            matchers.json_params_matcher(
                {
                    "username": "jdoe",
                    "email": "j@example.com",
                    "first_name": "J",
                    "last_name": "D",
                    "is_ldap": True,
                    "is_active": False,
                }
            )
        ],
    )

    user = client.users.create(username="jdoe", email="j@example.com", first_name="J", last_name="D", is_ldap=True)
    assert user.is_ldap


def test_an_ldap_user_takes_no_password(client: OctoxLabs) -> None:
    with pytest.raises(ValueError, match="LDAP"):
        client.users.create(
            username="jdoe", email="j@example.com", first_name="J", last_name="D", password="x", is_ldap=True
        )


def test_update_user_sends_the_current_username_when_not_changing_it(
    api: responses.RequestsMock, client: OctoxLabs
) -> None:
    url = f"{BASE_URL}/users/users/7"
    api.get(url, json=account(7, "jdoe"))
    api.patch(
        url, json=account(7, "jdoe"), match=[matchers.json_params_matcher({"username": "jdoe", "is_active": False})]
    )
    api.patch(url, json=account(7, "jane"), match=[matchers.json_params_matcher({"username": "jane"})])

    client.users.update(7, is_active=False)
    assert client.users.update(7, username="jane").username == "jane"


def test_groups(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/users/groups"
    group = {"id": 2, "name": "SOC"}
    api.get(url, json=page([group]), match=query_string("page=1&size=100"))
    api.get(url, json=page([group]), match=query_string("page=1&size=500"))
    api.get(url, json=page([group]), match=query_string("search=SOC&page=1&size=500"))
    api.get(f"{url}/2", json=group | {"permissions": [1]})
    api.post(url, status=201, json=group, match=[matchers.json_params_matcher({"name": "SOC", "permissions": [1, 2]})])
    api.patch(f"{url}/2", json=group, match=[matchers.json_params_matcher({"user_ids": [7], "adapter_ids": []})])
    api.delete(f"{url}/2", status=204)

    assert client.groups.list().count == 1
    assert len(list(client.groups.iter())) == 1
    assert client.groups.find("SOC") is not None
    assert client.groups.get(2).permission_ids == [1]
    assert client.groups.list().items[0].users == []
    client.groups.create(name="SOC", permission_ids=[1, 2])
    client.groups.update(2, user_ids=[7], adapter_ids=[])
    client.groups.delete(2)


def test_a_group_has_its_members_adapters_and_permissions(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        f"{BASE_URL}/users/groups/2",
        json={
            "id": 2,
            "name": "SOC",
            "permissions": [80],
            "hr_permissions": [{"id": 80, "name": "Can view device", "codename": "view_device", "app": "devices"}],
            "users": [{"id": 7, "username": "jdoe", "first_name": "J", "last_name": "D"}],
            "adapters": [{"id": 3, "name": "Active Directory", "slug": "active-directory"}],
        },
    )

    group = client.groups.get(2)
    assert [(p.app, p.codename) for p in group.permissions] == [("devices", "view_device")]
    assert [(user.id, user.name) for user in group.users] == [(7, "jdoe")]
    assert [(adapter.id, adapter.name) for adapter in group.adapters] == [(3, "Active Directory")]


def test_permissions(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/users/permissions"
    permission = {"id": 80, "name": "Can view", "codename": "view", "app": "a"}
    api.get(url, json=page([permission]), match=query_string("search=view&page=1&size=100"))
    api.get(url, json=page([permission]), match=query_string("page=1&size=500"))

    assert client.permissions.list(search="view").items[0].codename == "view"
    assert len(list(client.permissions.iter())) == 1


# -- Companies and domains ------------------------------------------------------------------------------------------


def test_companies(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/companies/companies"
    company = {"id": 2, "name": "acme"}
    api.get(url, json=page([company]), match=query_string("page=1&size=100"))
    api.get(url, json=page([company]), match=query_string("page=1&size=500"))
    api.get(url, json=page([company]), match=query_string("search=acme&page=1&size=500"))
    api.get(f"{url}/2", json=company)

    assert client.companies.list().count == 1
    assert len(list(client.companies.iter())) == 1
    assert client.companies.find("acme") is not None
    assert client.companies.get(2).name == "acme"


def test_domains(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/companies/domains"
    domain = {"id": 3, "domain": "acme.example", "tenant": 2}
    api.get(url, json=page([domain]), match=query_string("tenant=2&page=1&size=100"))
    api.get(url, json=page([domain]), match=query_string("page=1&size=500"))
    api.get(url, json=page([domain]), match=query_string("search=acme.example&page=1&size=500"))
    api.get(f"{url}/3", json=domain)

    assert client.domains.list(company_id=2).count == 1
    assert len(list(client.domains.iter())) == 1
    assert client.domains.find("acme.example") is not None
    assert client.domains.get(3).company_id == 2


def test_domain_writes(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/companies/domains"
    domain = {"id": 3, "domain": "acme.example", "tenant": 2, "is_primary": False}
    api.post(
        url,
        json=domain,
        status=201,
        match=[matchers.json_params_matcher({"domain": "acme.example", "tenant": 2, "is_primary": False})],
    )
    api.patch(
        f"{url}/3",
        json=domain | {"domain": "acme.test"},
        match=[matchers.json_params_matcher({"domain": "acme.test"})],
    )
    api.patch(f"{url}/3", json=domain | {"tenant": 4}, match=[matchers.json_params_matcher({"tenant": 4})])
    api.delete(f"{url}/3", status=204)

    assert client.domains.create(2, "acme.example").is_primary is False
    assert client.domains.update(3, domain="acme.test").domain == "acme.test"
    assert client.domains.update(3, company_id=4).company_id == 4
    client.domains.delete(3)
    with pytest.raises(ValueError, match="Nothing to change"):
        client.domains.update(3)


def test_company_admins(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/companies/admins"
    admin = {
        "id": 7,
        "company": 2,
        "original_user": 5,
        "company_name": "acme",
        "username": "ayse",
        "company_domain": "acme.example",
    }
    api.get(url, json=page([admin]), match=query_string("company=2&original_user=5&search=ay&page=1&size=100"))
    api.get(url, json=page([admin | {"company_domain": ""}]), match=query_string("page=1&size=500"))
    api.get(f"{url}/7", json=admin)

    listed = client.company_admins.list(company_id=2, user_id=5, search="ay").items[0]
    assert (listed.company_id, listed.company_name, listed.user_id, listed.username, listed.company_domain) == (
        2, "acme", 5, "ayse", "acme.example",
    )  # fmt: skip
    assert [item.company_domain for item in client.company_admins.iter()] == [None]
    assert client.company_admins.get(7).id == 7
