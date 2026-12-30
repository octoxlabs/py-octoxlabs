from __future__ import annotations

from collections.abc import Callable
from itertools import islice
from typing import Any

import pytest
import responses
from responses import matchers

from octoxlabs import InvalidResponseError, OctoxLabs, ScrollExpiredError, UnsupportedError
from octoxlabs.models import FieldInfo, Inventory
from tests.conftest import BASE_URL

DEVICES_URL = f"{BASE_URL}/devices/devices"


def body(**fields: Any) -> list[Callable[..., Any]]:
    """Match a search request body: the defaults the SDK always sends, overridden by ``fields``."""
    expected: dict[str, Any] = {"query": "", "fields": None, "ordering": [], "index_id": None} | fields
    return [matchers.json_params_matcher(expected)]


def test_every_inventory_is_reachable_by_attribute_and_name(client: OctoxLabs) -> None:
    resources = list(client.inventory)

    assert [resource.inventory for resource in resources] == list(Inventory)
    assert client.inventory["device"] is client.inventory.devices
    assert client.inventory[Inventory.DATA] is client.inventory.data
    assert repr(client.inventory.policies) == "<InventoryResource policy>"
    with pytest.raises(KeyError, match="printers"):
        client.inventory["printers"]


def test_search_sends_query_fields_ordering_and_paging(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        DEVICES_URL,
        json={"count": 82, "results": [{"Hostname": "a"}, {"Hostname": "b"}]},
        match=body(
            query="OS.Type = linux",
            fields=["Hostname", "OS.Type"],
            ordering=[{"field": "Hostname", "order": "desc"}, {"field": "OS.Type", "order": "asc"}],
            index_id=157,
            page=3,
            size=2,
        ),
    )

    result = client.inventory.devices.search(
        "OS.Type = linux",
        fields=["Hostname", "OS.Type"],
        ordering=["-Hostname", "OS.Type"],
        page=3,
        size=2,
        discovery_id=157,
    )

    assert (result.count, result.page, result.size) == (82, 3, 2)
    assert result.items == [{"Hostname": "a"}, {"Hostname": "b"}]


def test_search_rejects_results_that_are_not_a_list(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(DEVICES_URL, json={"count": 1})

    with pytest.raises(InvalidResponseError, match="returned no results"):
        client.inventory.devices.search()


def test_search_checks_size(client: OctoxLabs) -> None:
    with pytest.raises(ValueError, match="size must be between 1 and 500"):
        client.inventory.devices.search(size=1000)


def test_count_fetches_no_records(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(f"{BASE_URL}/avm/vulnerabilities", json={"count": 12, "results": []}, match=body(query="*", size=0))

    assert client.inventory.vulnerabilities.count("*") == 12


def test_scroll_continues_with_the_scroll_id_until_results_run_out(
    api: responses.RequestsMock, client: OctoxLabs
) -> None:
    first = {"query": "*", "size": 2, "scrollable": True}
    api.post(DEVICES_URL, json={"count": 3, "scroll_id": "s1", "results": [{"n": 1}, {"n": 2}]}, match=body(**first))
    api.post(
        DEVICES_URL, json={"count": 3, "scroll_id": "s2", "results": [{"n": 3}]}, match=body(**first, scroll_id="s1")
    )
    api.post(DEVICES_URL, json={"count": 3, "scroll_id": "s3", "results": []}, match=body(**first, scroll_id="s2"))

    assert [record["n"] for record in client.inventory.devices.scroll("*", batch_size=2)] == [1, 2, 3]


def test_scroll_is_lazy(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(DEVICES_URL, json={"count": 9, "scroll_id": "s1", "results": [{"n": 1}, {"n": 2}]})

    assert len(list(islice(client.inventory.devices.scroll(batch_size=2), 2))) == 2


def test_scroll_stops_without_a_scroll_id(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(DEVICES_URL, json={"count": 1, "results": [{"n": 1}]})

    assert list(client.inventory.devices.scroll()) == [{"n": 1}]


def test_expired_scroll_raises_scroll_expired(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(DEVICES_URL, json={"count": 9, "scroll_id": "s1", "results": [{"n": 1}]})
    api.post(DEVICES_URL, status=400, json={"count": 0, "results": [], "errors": "search_context_missing_exception"})

    records = client.inventory.devices.scroll()
    assert next(records) == {"n": 1}
    with pytest.raises(ScrollExpiredError, match="search_context_missing_exception"):
        next(records)


def test_scroll_page_starts_a_scroll_and_hands_back_its_id(api: responses.RequestsMock, client: OctoxLabs) -> None:
    first = {"query": "*", "size": 2, "scrollable": True, "fields": ["Hostname"]}
    api.post(DEVICES_URL, json={"count": 3, "scroll_id": "s1", "results": [{"n": 1}, {"n": 2}]}, match=body(**first))

    batch = client.inventory.devices.scroll_page("*", fields=["Hostname"], batch_size=2)

    assert (batch.items, batch.count, batch.scroll_id, batch.has_next, len(batch)) == (
        [{"n": 1}, {"n": 2}],
        3,
        "s1",
        True,
        2,
    )
    assert [record["n"] for record in batch] == [1, 2]


def test_scroll_page_continues_a_scroll(api: responses.RequestsMock, client: OctoxLabs) -> None:
    first = {"query": "*", "size": 2, "scrollable": True}
    api.post(DEVICES_URL, json={"count": 3, "scroll_id": "s2", "results": []}, match=body(**first, scroll_id="s1"))

    batch = client.inventory.devices.scroll_page("*", scroll_id="s1", batch_size=2)

    assert batch.items == []
    assert not batch.has_next


def test_scroll_page_without_a_scroll_id_from_the_server_has_no_next(
    api: responses.RequestsMock, client: OctoxLabs
) -> None:
    api.post(DEVICES_URL, json={"count": 1, "results": [{"n": 1}]})

    batch = client.inventory.devices.scroll_page()

    assert (batch.scroll_id, batch.has_next) == (None, False)


def test_scroll_page_with_an_expired_scroll_id_raises_scroll_expired(
    api: responses.RequestsMock, client: OctoxLabs
) -> None:
    api.post(DEVICES_URL, status=404, json={"detail": "No search context found"})

    with pytest.raises(ScrollExpiredError, match="No search context found"):
        client.inventory.devices.scroll_page(scroll_id="gone")


def test_scroll_page_checks_the_batch_size(client: OctoxLabs) -> None:
    with pytest.raises(ValueError, match="size"):
        client.inventory.devices.scroll_page(batch_size=501)


def test_get_posts_to_the_quoted_record_id(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        f"{BASE_URL}/certificates/certificates/CN%3Dexample%2Fca",
        json={"Name": "CN=example/ca"},
        match=[matchers.json_params_matcher({"fields": ["Name"], "index_id": 3})],
    )
    api.post(f"{DEVICES_URL}/host-1", json={"Hostname": "host-1"}, match=[matchers.json_params_matcher({})])

    assert client.inventory.certificates.get("CN=example/ca", fields=["Name"], discovery_id=3) == {
        "Name": "CN=example/ca"
    }
    assert client.inventory.devices.get("host-1") == {"Hostname": "host-1"}


@pytest.mark.parametrize(("inventory", "key"), [(Inventory.DEVICE, "field_map"), (Inventory.AI, "ai_field_map")])
def test_fields_reads_the_inventory_field_map(
    api: responses.RequestsMock, client: OctoxLabs, inventory: Inventory, key: str
) -> None:
    api.get(
        f"{BASE_URL}/configurations/discovery",
        json={key: {"Hostname": {"value_type": "text", "has_keyword": True}, "broken": None}},
    )

    assert client.inventory[inventory].fields() == {
        "Hostname": FieldInfo(name="Hostname", value_type="text", has_keyword=True)
    }


def test_fields_reports_a_missing_field_map(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/configurations/discovery", json={"field_map": {}})

    with pytest.raises(InvalidResponseError, match="returned no user_field_map"):
        client.inventory.users.fields()


COLUMNS_URL = f"{BASE_URL}/assets/columns"
SAVED_COLUMNS = {"columns": ["Hostname", "OS.Type"], "certificate_inv_columns": ["Name"], "user_inv_columns": []}


@pytest.mark.parametrize(
    ("inventory", "columns"), [("devices", ["Hostname", "OS.Type"]), ("certificates", ["Name"]), ("users", [])]
)
def test_columns_reads_the_users_columns(
    api: responses.RequestsMock, client: OctoxLabs, inventory: str, columns: list[str]
) -> None:
    api.get(COLUMNS_URL, json=SAVED_COLUMNS)

    assert getattr(client.inventory, inventory).columns() == columns


def test_columns_reports_a_missing_list(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(COLUMNS_URL, json={"columns": []})

    with pytest.raises(InvalidResponseError, match="returned no service_inv_columns"):
        client.inventory.services.columns()


def test_set_columns_sends_the_inventorys_list(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.patch(
        COLUMNS_URL,
        match=[matchers.json_params_matcher({"cryptography_inv_columns": ["Name", "Algorithm"]})],
        json={"cryptography_inv_columns": ["Name", "Algorithm"]},
    )

    assert client.inventory.cryptographies.set_columns(["Name", "Algorithm", "Name"]) == ["Name", "Algorithm"]


def test_products(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(f"{BASE_URL}/products/products", json={"count": 1, "results": [{"Product": "nginx"}]})

    assert list(client.inventory.products.search("Vendor = F5")) == [{"Product": "nginx"}]
    assert client.inventory["product"] is client.inventory.products


def test_set_columns_needs_a_field(client: OctoxLabs) -> None:
    with pytest.raises(ValueError, match="give at least one field"):
        client.inventory.devices.set_columns([])


def test_reset_columns(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.delete(COLUMNS_URL, json={"columns": ["Hostname", "IpAddresses"]})

    assert client.inventory.devices.reset_columns() == ["Hostname", "IpAddresses"]


def test_reset_columns_of_another_inventory(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(COLUMNS_URL, json=SAVED_COLUMNS)
    api.delete(
        COLUMNS_URL,
        match=[matchers.query_param_matcher({"inventory": "certificate"})],
        json=SAVED_COLUMNS | {"certificate_inv_columns": ["Name", "ExpiryDate"]},
    )

    assert client.inventory.certificates.reset_columns() == ["Name", "ExpiryDate"]


def test_reset_columns_on_a_server_that_resets_only_devices(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(COLUMNS_URL, json=SAVED_COLUMNS)
    api.delete(COLUMNS_URL, json={"columns": ["Hostname", "IpAddresses", "LastSeen"]})
    restored = api.patch(
        COLUMNS_URL,
        match=[matchers.json_params_matcher({"columns": ["Hostname", "OS.Type"]})],
        json=SAVED_COLUMNS,
    )

    with pytest.raises(UnsupportedError, match="resets only the devices inventory's columns, not the user ones"):
        client.inventory.users.reset_columns()
    assert restored.call_count == 1


def test_reset_columns_leaves_unchanged_device_columns(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(COLUMNS_URL, json=SAVED_COLUMNS)
    api.delete(COLUMNS_URL, json={"columns": ["Hostname", "OS.Type"]})

    with pytest.raises(UnsupportedError):
        client.inventory.users.reset_columns()
