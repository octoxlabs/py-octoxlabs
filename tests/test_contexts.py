"""Tests of the tags, notes and owners resources."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
import responses
from responses import matchers

from octoxlabs import NotFoundError, OctoxLabs
from octoxlabs.models import AssetOwner, Inventory
from tests.conftest import BASE_URL

TAGS_URL = f"{BASE_URL}/contexts/tags"
NOTES_URL = f"{BASE_URL}/contexts/notes"


def tag(tag_id: int = 7, name: str = "prod", inventory: int = 1, **changes: object) -> dict[str, object]:
    return {
        "id": tag_id,
        "tag": name,
        "inventory": inventory,
        "description": "Production",
        "asset_ids": ["web-01", "web-02"],
        "asset_id_count": 2,
        "query_count": 1,
        "asset_count": 5,
        "expired_date": "2027-01-01T00:00:00Z",
        **changes,
    }


def note(note_id: int = 3, primary_key: str = "web-01", **changes: object) -> dict[str, object]:
    return {"id": note_id, "note": "Decommission in Q1", "primary_key": primary_key, "inventory": 1, **changes}


def page(results: list[dict[str, object]], count: int | None = None) -> dict[str, object]:
    return {"count": len(results) if count is None else count, "results": results}


# -- Tags ---------------------------------------------------------------------------------------------------------


def test_a_tag_is_parsed(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{TAGS_URL}/7", json=tag())

    result = client.tags.get(7)

    assert result.name == "prod"
    assert result.inventory is Inventory.DEVICE
    assert result.asset_ids == ["web-01", "web-02"]
    assert (result.asset_count, result.query_count) == (5, 1)
    assert result.expires_at == datetime(2027, 1, 1, tzinfo=UTC)
    assert result.raw["asset_id_count"] == 2


def test_a_tag_with_little_data(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{TAGS_URL}/8", json={"id": 8, "tag": "new"})

    result = client.tags.get(8)

    assert (result.inventory, result.description, result.asset_ids) == (Inventory.DEVICE, "", [])
    assert (result.asset_count, result.query_count, result.expires_at) == (0, None, None)


def test_list_tags_by_inventory_and_search(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        TAGS_URL,
        match=[matchers.query_param_matcher({"inventory": "4", "search": "web", "page": "1", "size": "100"})],
        json=page([tag(inventory=4)]),
    )

    result = client.tags.list(inventory="vulnerability", search="web")

    assert [item.inventory for item in result] == [Inventory.VULNERABILITY]


def test_iter_tags(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(TAGS_URL, match=[matchers.query_param_matcher({"page": "1", "size": "500"})], json=page([tag()]))
    assert [item.id for item in client.tags.iter()] == [7]


def test_find_a_tag_by_its_exact_name_in_an_inventory(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        TAGS_URL,
        match=[matchers.query_param_matcher({"inventory": "1", "search": "prod", "page": "1", "size": "500"})],
        json=page([tag(1, "prod_old"), tag(2, "prod", inventory=2), tag(3, "prod")]),
    )

    found = client.tags.find("prod")

    assert found is not None
    assert found.id == 3


def test_attach_a_tag(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        TAGS_URL,
        match=[
            matchers.json_params_matcher(
                {
                    "tag": "prod",
                    "inventory": 2,
                    "asset_ids": ["u-1", "u-2"],
                    "description": "Production",
                    "expired_date": "2027-01-01T00:00:00+00:00",
                }
            )
        ],
        json=tag(inventory=2),
        status=201,
    )

    result = client.tags.attach(
        "prod",
        ["u-1", "u-2"],
        inventory=Inventory.USER,
        description="Production",
        expires_at=datetime(2027, 1, 1, tzinfo=UTC),
    )

    assert result.id == 7


def test_attach_without_records_only_creates(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(TAGS_URL, match=[matchers.json_params_matcher({"tag": "prod", "inventory": 1})], json=tag(), status=201)
    client.tags.attach("prod", [])


def test_detach_a_tag_one_record_at_a_time(api: responses.RequestsMock, client: OctoxLabs) -> None:
    for asset_id in ("web-01", "web-02"):
        api.post(
            f"{TAGS_URL}/delete",
            match=[matchers.json_params_matcher({"tag": "prod", "inventory": 1, "asset_id": asset_id})],
            status=204,
        )

    client.tags.detach("prod", ["web-01", "web-02"])


def test_detach_an_unknown_tag(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(f"{TAGS_URL}/delete", status=404, json={"detail": "No Tag matches the given query."})
    with pytest.raises(NotFoundError):
        client.tags.detach("nope", ["web-01"])


def test_update_a_tag(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.patch(
        f"{TAGS_URL}/7",
        match=[matchers.json_params_matcher({"tag": "production", "expired_date": "2027-06-01T00:00:00+00:00"})],
        json=tag(name="production"),
    )

    result = client.tags.update(7, name="production", expires_at=datetime(2027, 6, 1, tzinfo=UTC))

    assert result.name == "production"


def test_delete_a_tag(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.delete(f"{TAGS_URL}/7", status=204)
    client.tags.delete(7)


# -- Notes --------------------------------------------------------------------------------------------------------


def test_a_note_is_parsed(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{NOTES_URL}/3", json=note(inventory=5, primary_key="example.com"))

    result = client.notes.get(3)

    assert (result.id, result.text, result.asset_id, result.inventory) == (
        3,
        "Decommission in Q1",
        "example.com",
        Inventory.CERTIFICATE,
    )


def test_list_notes(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        NOTES_URL,
        match=[matchers.query_param_matcher({"inventory": "1", "primary_key": "web-01", "page": "1", "size": "100"})],
        json=page([note()]),
    )
    assert [item.id for item in client.notes.list(inventory="device", asset_id="web-01")] == [3]


def test_iter_notes(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(NOTES_URL, match=[matchers.query_param_matcher({"page": "1", "size": "500"})], json=page([note()]))
    assert [item.id for item in client.notes.iter()] == [3]


def test_the_note_of_a_record(api: responses.RequestsMock, client: OctoxLabs) -> None:
    query = {"inventory": "1", "primary_key": "web-01", "page": "1", "size": "1"}
    api.get(NOTES_URL, match=[matchers.query_param_matcher(query)], json=page([note()]))
    api.get(NOTES_URL, match=[matchers.query_param_matcher(query | {"primary_key": "web-02"})], json=page([]))

    found = client.notes.of("web-01")

    assert found is not None
    assert found.text == "Decommission in Q1"
    assert client.notes.of("web-02") is None


def test_set_creates_a_note(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(NOTES_URL, json=page([]))
    api.post(
        NOTES_URL,
        match=[matchers.json_params_matcher({"note": "Keep", "primary_key": "u-1", "inventory": 2})],
        json=note(9, "u-1", note="Keep", inventory=2),
        status=201,
    )

    result = client.notes.set("u-1", "Keep", inventory="user")

    assert (result.id, result.text) == (9, "Keep")


def test_set_replaces_the_note(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(NOTES_URL, json=page([note()]))
    api.patch(f"{NOTES_URL}/3", match=[matchers.json_params_matcher({"note": "Keep"})], json=note(note="Keep"))

    result = client.notes.set("web-01", "Keep")

    assert (result.id, result.text) == (3, "Keep")


def test_delete_a_note(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.delete(f"{NOTES_URL}/3", status=204)
    client.notes.delete(3)


# -- Owners -------------------------------------------------------------------------------------------------------

SOURCES_URL = f"{BASE_URL}/contexts/owner-sources"
RULES_URL = f"{BASE_URL}/contexts/owner-rules"
ASSIGNMENTS_URL = f"{BASE_URL}/contexts/owner-assignments"
ADA = {"id": 4, "username": "ada", "email": "ada@example.com"}
SOC = {"id": 2, "name": "SOC", "email": "soc@example.com"}
SOURCE = {"id": 1, "inventory": 1, "owner_field": "ManagedBy", "owner_group_field": ""}
RULE = {
    "id": 5,
    "query": {"id": "q-1", "name": "Linux", "type": 1},
    "owner": ADA,
    "owner_group": None,
    "rank": "a0",
    "created_at": "2026-12-10T10:00:00+03:00",
}
ASSIGNMENT = {"id": 9, "inventory": 1, "primary_key": "web-01", "owner": None, "owner_group": SOC}


def body(expected: dict[str, object]) -> list[object]:
    return [matchers.json_params_matcher(expected, strict_match=True)]


def test_owner_sources(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(SOURCES_URL, json=page([SOURCE]), match=[matchers.query_param_matcher({"page": "1", "size": "500"})])
    api.get(f"{SOURCES_URL}/1", json=SOURCE)

    [source] = client.owner_sources.list()

    assert (source.inventory, source.owner_field, source.team_field) == (Inventory.DEVICE, "ManagedBy", "")
    assert client.owner_sources.get(1) == source


def test_set_an_owner_source(api: responses.RequestsMock, client: OctoxLabs) -> None:
    devices = {"inventory": "1", "page": "1", "size": "1"}
    api.get(SOURCES_URL, json=page([SOURCE]), match=[matchers.query_param_matcher(devices)])
    api.patch(f"{SOURCES_URL}/1", json=SOURCE, match=body({"owner_group_field": "Department"}))
    users = {"inventory": str(Inventory.USER.query_type), "page": "1", "size": "1"}
    api.get(SOURCES_URL, json=page([]), match=[matchers.query_param_matcher(users)])
    created = {"inventory": Inventory.USER.query_type, "owner_field": "Manager", "owner_group_field": ""}
    api.post(SOURCES_URL, status=201, json=SOURCE | {"id": 2}, match=body(created))
    api.delete(f"{SOURCES_URL}/2", status=204)

    client.owner_sources.set("device", team_field="Department")
    client.owner_sources.set(Inventory.USER, owner_field="Manager", team_field="")
    client.owner_sources.delete(2)
    with pytest.raises(ValueError, match="owner_field, team_field or both"):
        client.owner_sources.set("device")


def test_owner_rules(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        RULES_URL, json=page([RULE]), match=[matchers.query_param_matcher({"query": "q-1", "page": "1", "size": "1"})]
    )
    api.get(RULES_URL, json=page([RULE]), match=[matchers.query_param_matcher({"page": "1", "size": "500"})])
    api.get(f"{RULES_URL}/5", json=RULE | {"query": "q-1", "owner": None, "owner_group": SOC})

    rule = client.owner_rules.of("q-1")
    listed = list(client.owner_rules.iter())
    bare = client.owner_rules.get(5)

    assert rule is not None
    assert (rule.query_id, rule.query_name, rule.inventory, rule.owner, rule.team) == (
        "q-1", "Linux", Inventory.DEVICE, AssetOwner(id=4, name="ada", email="ada@example.com"), None,
    )  # fmt: skip
    assert rule.created_at == datetime(2026, 12, 10, 7, tzinfo=UTC)
    assert [item.id for item in listed] == [5]
    assert (bare.query_id, bare.query_name, bare.team) == (
        "q-1",
        "",
        AssetOwner(id=2, name="SOC", email="soc@example.com"),
    )


def test_write_owner_rules(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(RULES_URL, status=201, json=RULE, match=body({"query": "q-1", "owner": 4}))
    api.patch(f"{RULES_URL}/5", json=RULE, match=body({"owner": None, "owner_group": 2}))
    api.post(f"{RULES_URL}/5/move", json=RULE, match=body({"after": 3}))
    api.post(f"{RULES_URL}/5/move", json=RULE, match=body({}))
    api.delete(f"{RULES_URL}/5", status=204)
    api.post(f"{RULES_URL}/apply", status=202, json={"detail": "The owners will be applied in the background."})
    api.post(f"{RULES_URL}/apply", status=202, json=[])

    client.owner_rules.create("q-1", owner_id=4)
    client.owner_rules.update(5, owner_id=None, team_id=2)
    client.owner_rules.move(5, after=3)
    client.owner_rules.move(5)
    client.owner_rules.delete(5)

    assert client.owner_rules.apply() == "The owners will be applied in the background."
    assert client.owner_rules.apply() == ""
    with pytest.raises(ValueError, match="an owner, a team or both"):
        client.owner_rules.create("q-1")
    with pytest.raises(ValueError, match="owner_id, team_id or both"):
        client.owner_rules.update(5)


def test_set_the_rule_of_a_query(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(RULES_URL, json=page([RULE]))
    api.patch(f"{RULES_URL}/5", json=RULE, match=body({"owner_group": 2}))
    api.get(RULES_URL, json=page([]))
    api.post(RULES_URL, status=201, json=RULE, match=body({"query": "q-2", "owner_group": 2}))
    api.get(RULES_URL, json=page([]))

    client.owner_rules.set("q-1", team_id=2)
    client.owner_rules.set("q-2", owner_id=None, team_id=2)
    with pytest.raises(ValueError, match="an owner, a team or both"):
        client.owner_rules.set("q-3", owner_id=None)


def test_owner_assignments(api: responses.RequestsMock, client: OctoxLabs) -> None:
    filters = {"inventory": "1", "primary_key": "web-01", "page": "1", "size": "1"}
    api.get(ASSIGNMENTS_URL, json=page([ASSIGNMENT]), match=[matchers.query_param_matcher(filters)])
    api.get(ASSIGNMENTS_URL, json=page([]), match=[matchers.query_param_matcher(filters)])
    api.get(
        ASSIGNMENTS_URL, json=page([ASSIGNMENT]), match=[matchers.query_param_matcher({"page": "1", "size": "500"})]
    )
    api.get(f"{ASSIGNMENTS_URL}/9", json=ASSIGNMENT)
    api.delete(f"{ASSIGNMENTS_URL}/9", status=204)

    found = client.owner_assignments.of("web-01")
    missing = client.owner_assignments.of("web-01", inventory="device")
    listed = list(client.owner_assignments.iter())
    client.owner_assignments.delete(9)

    assert found is not None
    assert (found.asset_id, found.inventory, found.owner, found.team) == (
        "web-01", Inventory.DEVICE, None, AssetOwner(id=2, name="SOC", email="soc@example.com"),
    )  # fmt: skip
    assert missing is None
    assert listed == [client.owner_assignments.get(9)]


def test_assign_owners(api: responses.RequestsMock, client: OctoxLabs) -> None:
    sent = {"inventory": Inventory.USER.query_type, "asset_ids": ["u-1", "u-2"], "owner": 4, "owner_group": 2}
    api.post(ASSIGNMENTS_URL, status=201, json=[ASSIGNMENT, ASSIGNMENT | {"id": 10}], match=body(sent))
    api.post(ASSIGNMENTS_URL, status=201, json=None)

    made = client.owner_assignments.assign(["u-1", "u-2", "u-1"], inventory="user", owner_id=4, team_id=2)

    assert [item.id for item in made] == [9, 10]
    assert client.owner_assignments.assign(["web-01"], team_id=2) == []
    with pytest.raises(ValueError, match="at least one record id"):
        client.owner_assignments.assign([], owner_id=4)
    with pytest.raises(ValueError, match="an owner, a team or both"):
        client.owner_assignments.assign(["web-01"])
