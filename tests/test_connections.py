"""Tests of adapter options, connection changes, tests of many connections and connectors."""

from __future__ import annotations

import json
from typing import Any

import pytest
import responses
from responses import matchers

from octoxlabs import MASK, InvalidResponseError, OctoxLabs, WaitTimeoutError
from octoxlabs.models import AdapterOption
from octoxlabs.resources.adapters import is_host_option, prepare_options
from tests.conftest import BASE_URL

OPTIONS_URL = f"{BASE_URL}/adapters/options/16"
CONNECTION_URL = f"{BASE_URL}/adapters/connections/5"

SCHEMA: list[dict[str, Any]] = [
    {"name": "host", "label": "Host", "input_type": "char", "rules": "required", "is_sensitive": False},
    {"name": "port", "label": "Port", "input_type": "int", "default": 443},
    {"name": "verify_ssl", "label": "Verify SSL", "input_type": "bool", "default": True},
    {"name": "regions", "label": "Regions", "input_type": "list", "select_options": ["eu", "us", "ap"]},
    {"name": "keytab", "label": "Keytab", "input_type": "file", "advanced": True},
    {"name": "api_key", "label": "API key", "input_type": "char", "rules": "required", "is_sensitive": True},
]


def schema() -> list[AdapterOption]:
    return [AdapterOption.from_api(item) for item in SCHEMA]


def saved(api: responses.RequestsMock, **values: Any) -> None:
    options = {"host": "dc01", "port": 443, "verify_ssl": True, "regions": ["eu", "us"], "keytab": None}
    options.update(values)
    api.get(
        CONNECTION_URL,
        json={
            "id": 5,
            "name": "ad",
            "description": "main",
            "adapter": 16,
            "enabled": True,
            "connector": 1,
            "option_connections": [
                *({"name": name, "typed_value": value, "is_sensitive": False} for name, value in options.items()),
                {"name": "api_key", "typed_value": MASK, "is_sensitive": True},
            ],
        },
    )


# -- Adapter options ----------------------------------------------------------------------------------------------


def test_adapter_options(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(OPTIONS_URL, json=SCHEMA)

    options = client.adapters.options(16)

    assert [option.name for option in options] == ["host", "port", "verify_ssl", "regions", "keytab", "api_key"]
    host, port, _, regions, keytab, api_key = options
    assert (host.required, host.label, host.type) == (True, "Host", "char")
    assert (port.default, port.required) == (443, False)
    assert regions.choices == ["eu", "us", "ap"]
    assert (keytab.type, keytab.value_type, keytab.advanced) == ("file", "char", True)
    assert api_key.sensitive


def test_adapter_options_of_an_unexpected_body(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(OPTIONS_URL, json={"detail": "x"})

    assert client.adapters.options(16) == []


def test_adapter_list_configured_filters(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/adapters/adapters"
    empty = {"count": 0, "results": []}
    api.get(url, json=empty, match=[matchers.query_string_matcher("status_lt=4&categories=device&page=1&size=100")])
    api.get(url, json=empty, match=[matchers.query_string_matcher("status=4&page=1&size=500")])

    client.adapters.list(configured=True, categories=["device"])
    list(client.adapters.iter(configured=False))


def test_adapter_list_rejects_status_with_configured(client: OctoxLabs) -> None:
    from octoxlabs.models import AdapterStatus

    with pytest.raises(ValueError, match="status or configured"):
        client.adapters.list(status=AdapterStatus.DONE, configured=True)


# -- Checking settings --------------------------------------------------------------------------------------------


def test_prepare_converts_values_to_what_the_server_stores() -> None:
    prepared = prepare_options(
        schema(),
        {"host": "dc01", "port": "636", "verify_ssl": "no", "regions": ["eu", " us "], "api_key": "s", "keytab": None},
        creating=True,
    )

    assert prepared == {
        "host": "dc01",
        "port": 636,
        "verify_ssl": False,
        "regions": "eu,us",
        "api_key": "s",
        "keytab": None,
    }


@pytest.mark.parametrize(
    ("values", "message"),
    [
        ({"hots": "x"}, r"Unknown setting hots; the adapter takes: api_key, host, keytab, port, regions, verify_ssl"),
        ({"hots": "x", "prot": 1}, "Unknown settings hots, prot"),
        ({"port": "abc"}, "port takes an integer, not 'abc'"),
        ({"port": True}, "port takes an integer"),
        ({"port": 1.5}, "port takes an integer"),
        ({"verify_ssl": "maybe"}, "verify_ssl takes true or false, not 'maybe'"),
        ({"regions": "eu,mars"}, "regions takes one of eu, us, ap, not mars"),
        ({"host": 5}, "host takes text, not 5"),
    ],
)
def test_prepare_rejects_wrong_values(values: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        prepare_options(schema(), values, creating=False)


def test_prepare_requires_required_settings_without_defaults_when_creating() -> None:
    with pytest.raises(ValueError, match="Required settings missing: host, api_key"):
        prepare_options(schema(), {"port": 1}, creating=True)
    with pytest.raises(ValueError, match="Required setting missing: api_key"):
        prepare_options(schema(), {"host": "dc01"}, creating=True)


def test_prepare_keeps_booleans() -> None:
    assert prepare_options(schema(), {"verify_ssl": True}, creating=False) == {"verify_ssl": True}


def test_prepare_lists_without_choices() -> None:
    options = [AdapterOption.from_api({"name": "tags", "input_type": "list"})]

    assert prepare_options(options, {"tags": "a, b,,"}, creating=False) == {"tags": "a,b"}


def test_prepare_keeps_the_mask_and_none() -> None:
    assert prepare_options(schema(), {"api_key": MASK, "port": None}, creating=False) == {
        "api_key": MASK,
        "port": None,
    }


def test_prepare_checks_choices_of_a_single_value() -> None:
    options = [AdapterOption.from_api({"name": "mode", "input_type": "char", "select_options": ["a", "b"]})]

    assert prepare_options(options, {"mode": "a"}, creating=False) == {"mode": "a"}
    with pytest.raises(ValueError, match="mode takes one of a, b, not c"):
        prepare_options(options, {"mode": "c"}, creating=False)


@pytest.mark.parametrize(
    ("name", "host"),
    [("host", True), ("ldap_url", True), ("tenant_domain", True), ("redirect_uri", False), ("port", False)],
)
def test_host_options(name: str, host: bool) -> None:
    assert is_host_option(name) is host


# -- Changing connections -----------------------------------------------------------------------------------------


def test_create_rejects_bad_settings_before_sending(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(OPTIONS_URL, json=SCHEMA)

    with pytest.raises(ValueError, match="port takes an integer"):
        client.connections.create(adapter_id=16, name="ad", options={"host": "a", "api_key": "k", "port": "x"})


def test_update_of_plain_fields_patches(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.patch(
        CONNECTION_URL,
        json={"id": 5, "name": "new", "adapter": 16},
        match=[matchers.json_params_matcher({"name": "new", "enabled": False})],
    )

    assert client.connections.update(5, name="new", enabled=False).name == "new"


def test_update_with_nothing_to_change(client: OctoxLabs) -> None:
    with pytest.raises(ValueError, match="Nothing to change"):
        client.connections.update(5)


def test_update_of_settings_puts_them_all_back(api: responses.RequestsMock, client: OctoxLabs) -> None:
    saved(api)
    api.get(OPTIONS_URL, json=SCHEMA)
    api.put(
        CONNECTION_URL,
        json={"id": 5, "name": "ad", "adapter": 16},
        match=[
            matchers.json_params_matcher(
                {
                    "adapter": 16,
                    "name": "ad",
                    "description": "main",
                    "enabled": True,
                    "connector": 1,
                    "option_connections": [
                        {"name": "host", "value": "dc01"},
                        {"name": "port", "value": 636},
                        {"name": "verify_ssl", "value": True},
                        {"name": "regions", "value": "eu,us"},
                        {"name": "keytab", "value": None},
                        {"name": "api_key", "value": MASK},
                    ],
                }
            )
        ],
    )

    client.connections.update(5, options={"port": 636})


def test_update_of_a_host_needs_the_secrets(api: responses.RequestsMock, client: OctoxLabs) -> None:
    saved(api)
    api.get(OPTIONS_URL, json=SCHEMA)

    with pytest.raises(ValueError, match="Changing host sends the connection's secrets to a new host: give api_key"):
        client.connections.update(5, options={"host": "dc02"})


def test_update_of_a_host_with_the_secrets(api: responses.RequestsMock, client: OctoxLabs) -> None:
    saved(api)
    api.get(OPTIONS_URL, json=SCHEMA)
    api.put(CONNECTION_URL, json={"id": 5, "name": "ad", "adapter": 16})

    client.connections.update(5, name="moved", options={"host": "dc02", "api_key": "new"})

    body = json.loads(api.calls[-1].request.body or "{}")
    assert body["name"] == "moved"
    assert {"name": "api_key", "value": "new"} in body["option_connections"]


def test_update_of_the_same_host_needs_no_secrets(api: responses.RequestsMock, client: OctoxLabs) -> None:
    saved(api)
    api.get(OPTIONS_URL, json=SCHEMA)
    api.put(CONNECTION_URL, json={"id": 5, "name": "ad", "adapter": 16})

    client.connections.update(5, options={"host": "dc01"})


def test_replace_clears_the_settings_not_given(api: responses.RequestsMock, client: OctoxLabs) -> None:
    saved(api)
    api.get(OPTIONS_URL, json=SCHEMA)
    api.put(
        CONNECTION_URL,
        json={"id": 5, "name": "ad2", "adapter": 16},
        match=[
            matchers.json_params_matcher(
                {
                    "adapter": 16,
                    "name": "ad2",
                    "description": "main",
                    "enabled": True,
                    "connector": 1,
                    "option_connections": [
                        {"name": "host", "value": "dc01"},
                        {"name": "port", "value": None},
                        {"name": "verify_ssl", "value": None},
                        {"name": "regions", "value": None},
                        {"name": "keytab", "value": None},
                        {"name": "api_key", "value": MASK},
                    ],
                }
            )
        ],
    )

    client.connections.replace(5, name="ad2", options={"host": "dc01", "api_key": MASK})


def test_set_enabled(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/adapters/connections-enabled"
    api.post(url, json={}, match=[matchers.json_params_matcher({"adapter_id": 16, "enabled": False})])
    api.post(url, json={}, match=[matchers.json_params_matcher({"enabled": True})])

    client.connections.set_enabled(False, adapter_id=16)
    client.connections.set_enabled(True, all_connections=True)


def test_set_enabled_needs_a_selection(client: OctoxLabs) -> None:
    with pytest.raises(ValueError, match="all_connections=True"):
        client.connections.set_enabled(True)


def test_connection_filters_by_connector_and_test_result(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        f"{BASE_URL}/adapters/connections",
        json={"count": 0, "results": []},
        match=[matchers.query_string_matcher("connector=2&status=false&page=1&size=100")],
    )

    client.connections.list(connector_id=2, passing=False)


def test_connection_options_are_read(api: responses.RequestsMock, client: OctoxLabs) -> None:
    saved(api)

    connection = client.connections.get(5)

    assert {option.name: option.value for option in connection.options}["regions"] == ["eu", "us"]
    assert [option.name for option in connection.options if option.sensitive] == ["api_key"]


# -- Testing many connections -------------------------------------------------------------------------------------

TEST_URL = f"{BASE_URL}/adapters/connections-test"


@pytest.mark.parametrize(
    ("kwargs", "body"),
    [
        ({"connection_ids": [3, 4]}, {"connection_ids": [3, 4]}),
        ({"adapter_slugs": ["aws"], "enabled_only": True}, {"adapter_slugs": ["aws"], "all_enabled": True}),
        ({"enabled_only": True}, {"all_enabled": True}),
    ],
)
def test_test_many(
    api: responses.RequestsMock, client: OctoxLabs, kwargs: dict[str, Any], body: dict[str, Any]
) -> None:
    api.post(TEST_URL, status=202, json={"job_id": "j1"}, match=[matchers.json_params_matcher(body)])

    job = client.connections.test_many(**kwargs)

    assert (job.id, job.status, job.is_finished) == ("j1", "processing", False)


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({}, "Select connections"),
        ({"connection_ids": [1], "enabled_only": True}, "not both"),
        ({"connection_ids": [1], "adapter_slugs": ["a"]}, "not both"),
    ],
)
def test_test_many_needs_one_selection(client: OctoxLabs, kwargs: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        client.connections.test_many(**kwargs)


def test_test_many_without_a_job_id(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(TEST_URL, status=202, json={"message": "?"})

    with pytest.raises(InvalidResponseError, match="job id"):
        client.connections.test_many([1])


DONE = {
    "job_id": "j1",
    "status": "completed",
    "total": 2,
    "processed": 2,
    "successful": 1,
    "failed": 1,
    "results": [
        {
            "connection_id": 3,
            "connection_name": "a",
            "adapter_name": "AWS",
            "ok": True,
            "status_code": 200,
            "error": None,
            "detail": True,
        },
        {
            "connection_id": 4,
            "connection_name": "b",
            "adapter_name": "AD",
            "ok": False,
            "status_code": None,
            "error": "timeout",
            "detail": "Connection test timed out.",
        },
        "not a result",
    ],
}


def test_wait_test_job(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{TEST_URL}/status/j1"
    api.get(url, json={"status": "processing", "total": 2, "processed": 1})
    api.get(url, json=DONE)
    updates: list[int] = []

    job = client.connections.wait_test_job("j1", interval=0.01, on_update=lambda job: updates.append(job.processed))

    assert updates == [1, 2]
    assert (job.successful, job.failed, job.error) == (1, 1, None)
    first, second = job.results
    assert (first.connection_name, first.ok, first.message, first.error) == ("a", True, None, None)
    assert (second.adapter_name, second.error, second.message) == ("AD", "timeout", "Connection test timed out.")


def test_wait_test_job_times_out(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{TEST_URL}/status/j1", json={"status": "processing"})

    with pytest.raises(WaitTimeoutError):
        client.connections.wait_test_job("j1", interval=0.01, timeout=0.01)


# -- Connectors ---------------------------------------------------------------------------------------------------

CONNECTORS_URL = f"{BASE_URL}/connectors/connectors"
CONNECTOR = {
    "id": 2,
    "name": "dmz",
    "url": "https://connector.example.com",
    "token": "abcd**********wxyz",
    "https_proxy": "http://proxy:3128",
    "https_proxy_username": "u",
    "https_proxy_password": MASK,
    "is_constant": False,
    "connection_count": 3,
    "last_check": True,
}


def test_connectors(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        CONNECTORS_URL,
        json={"count": 1, "results": [CONNECTOR]},
        match=[matchers.query_string_matcher("search=dmz&page=1&size=100")],
    )
    api.get(f"{CONNECTORS_URL}/2", json=CONNECTOR)
    api.get(CONNECTORS_URL, json={"count": 1, "results": [CONNECTOR]})

    assert client.connectors.list(search="dmz").items[0].name == "dmz"
    connector = client.connectors.get(2)
    assert (connector.has_proxy_password, connector.constant, connector.connection_count) == (True, False, 3)
    assert [item.id for item in client.connectors.iter()] == [2]


def test_create_connector(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        CONNECTORS_URL,
        status=201,
        json=CONNECTOR,
        match=[matchers.json_params_matcher({"name": "dmz", "url": "https://c", "token": "t"})],
    )

    assert client.connectors.create(name="dmz", url="https://c", token="t").id == 2


def test_update_connector(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.patch(
        f"{CONNECTORS_URL}/2",
        json=CONNECTOR,
        match=[matchers.json_params_matcher({"name": "x", "https_proxy": None})],
    )

    client.connectors.update(2, name="x", https_proxy=None)
    with pytest.raises(ValueError, match="Nothing to change"):
        client.connectors.update(2)


def test_delete_and_test_connector(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.delete(f"{CONNECTORS_URL}/2", status=204)
    api.post(f"{BASE_URL}/connectors/test/2", json={"pong": True})

    client.connectors.delete(2)
    assert client.connectors.test(2) == {"pong": True}
