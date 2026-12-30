from __future__ import annotations

from typing import Any

import pytest
import responses
from responses import matchers

from octoxlabs import BadRequestError, InvalidResponseError, OctoxLabs
from octoxlabs.models import Inventory, Query, QueryFolder
from tests.conftest import BASE_URL

URL = f"{BASE_URL}/folders/queries"


def folder(folder_id: str, name: str, *, folders: int = 0, **extra: Any) -> dict[str, Any]:
    data = {"id": folder_id, "name": name, "parent": None, "type": 1, "folder_count": folders, "item_count": 2}
    return {"type": "folder", "data": {**data, "created_by_full_name": "Ada Lovelace", **extra}}


def query(query_id: str) -> dict[str, Any]:
    return {"type": "item", "data": {"id": query_id, "name": query_id, "text": "*", "type": 1}}


def page(*entries: dict[str, Any], count: int | None = None) -> dict[str, Any]:
    return {"count": len(entries) if count is None else count, "results": list(entries)}


def sent(expected: dict[str, Any]) -> list[Any]:
    return [matchers.json_params_matcher(expected, strict_match=True)]


def asked(expected: str) -> list[Any]:
    return [matchers.query_string_matcher(expected)]


def test_contents_holds_folders_and_queries(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        f"{URL}/a%2Fb",
        json=page(folder("f", "EDR", parent="a/b", type=2), query("q"), count=9),
        match=asked("type=2&search=x&temporary=false&page=2&size=2"),
    )

    found = client.query_folders.contents("a/b", inventory="user", search="x", temporary=False, page=2, size=2)

    first, second = found.items
    assert isinstance(first, QueryFolder)
    assert (first.id, first.name, first.inventory, first.parent_id) == ("f", "EDR", Inventory.USER, "a/b")
    assert (first.folder_count, first.query_count, first.created_by) == (0, 2, "Ada Lovelace")
    assert isinstance(second, Query)
    assert found.count == 9


def test_contents_without_results(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(URL, json={"count": 0})

    with pytest.raises(InvalidResponseError):
        client.query_folders.contents()


def test_list_stops_at_the_first_query(api: responses.RequestsMock, client: OctoxLabs) -> None:
    # The count says there are more pages; asking for one would fail the test.
    api.get(URL, json=page(folder("a", "A"), query("q"), count=500), match=asked("temporary=false&page=1&size=100"))

    assert [item.name for item in client.query_folders.list()] == ["A"]


def test_walk_and_find(api: responses.RequestsMock, client: OctoxLabs) -> None:
    params = "type=1&temporary=false&page=1&size=100"
    api.get(URL, json=page(folder("s", "Security", folders=1), folder("t", "Tidy")), match=asked(params))
    api.get(f"{URL}/s", json=page(folder("e", "EDR", parent="s"), query("q")), match=asked(params))

    walked = [(path, item.id) for path, item in client.query_folders.walk(inventory="device")]
    found = client.query_folders.find("Security/EDR", inventory="device")

    assert walked == [("Security", "s"), ("Security/EDR", "e"), ("Tidy", "t")]
    assert found is not None
    assert found.id == "e"
    assert client.query_folders.find("EDR", inventory="device") is None


def test_queries_skips_folders_and_reads_every_page(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{URL}/s", json=page(folder("e", "EDR"), query("a"), count=3), match=asked("search=x&page=1&size=2"))
    api.get(f"{URL}/s", json=page(query("b"), count=3), match=asked("search=x&page=2&size=2"))

    assert [item.id for item in client.query_folders.queries("s", search="x", page_size=2)] == ["a", "b"]


def test_create_and_rename(api: responses.RequestsMock, client: OctoxLabs) -> None:
    created = folder("e", "EDR", type=2, folder_count=0, created_by_full_name="")["data"]
    api.post(URL, status=201, json=created, match=sent({"name": "EDR", "type": 2, "parent": "s"}))
    api.patch(f"{URL}/e", json={**created, "name": "XDR"}, match=sent({"name": "XDR"}))

    made = client.query_folders.create("EDR", inventory="user", parent_id="s")

    assert (made.id, made.created_by) == ("e", None)
    assert client.query_folders.rename("e", "XDR").name == "XDR"


def test_move(api: responses.RequestsMock, client: OctoxLabs) -> None:
    done = {"detail": "Moved successfully."}
    api.post(f"{URL}/move", json=done, match=sent({"target_folder_id": "e", "item_ids": ["q", "r"]}))
    api.post(f"{URL}/move", json=done, match=sent({"target_folder_id": None, "folder_ids": ["f"]}))

    client.query_folders.move("e", query_ids=("q", "r"))
    client.query_folders.move(None, folder_ids=["f"])


@pytest.mark.parametrize(
    ("arguments", "message"), [({}, "give query_ids or folder_ids"), ({"query_ids": "q"}, "a list of ids, not one")]
)
def test_moves_that_are_not_sent(client: OctoxLabs, arguments: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        client.query_folders.move("e", **arguments)


def test_deletion_says_what_would_go(api: responses.RequestsMock, client: OctoxLabs) -> None:
    entry = {
        "has_dependencies": True,
        "deleted": {"folders": [{"id": "e", "name": "EDR"}], "queries": [{"id": "q", "name": "No EDR"}]},
        "affected": {"charts": [{"id": 4, "name": "Coverage"}], "reports": []},
    }
    url = f"{URL}/dependencies"
    api.post(url, json={"source_ids": [{"s": entry}]}, match=sent({"folder_ids": ["s"]}))
    api.post(url, json={"source_ids": []}, match=sent({"folder_ids": ["nope"]}))

    going = client.query_folders.deletion("s")

    assert [item["name"] for item in going.folders + going.queries] == ["EDR", "No EDR"]
    assert going.affected == {"charts": [{"id": 4, "name": "Coverage"}]}
    with pytest.raises(LookupError, match="no query folder nope"):
        client.query_folders.deletion("nope")


def test_delete(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.delete(f"{URL}/s", status=204)

    client.query_folders.delete("s")


def test_create_a_query_in_a_folder(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(f"{BASE_URL}/queries/queries", status=201, json=query("q")["data"])
    api.post(f"{URL}/move", json={}, match=sent({"target_folder_id": "e", "item_ids": ["q"]}))

    assert client.queries.create(name="q", text="*", folder_id="e").id == "q"


def test_a_query_that_could_not_be_put_in_its_folder(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(f"{BASE_URL}/queries/queries", status=201, json=query("q")["data"])
    api.post(f"{URL}/move", status=400, json={"detail": "Target folder not found."})

    with pytest.raises(BadRequestError, match="Target folder not found") as caught:
        client.queries.create(name="q", text="*", folder_id="nope")

    assert caught.value.__notes__ == ["The query was saved as q, but it is at the root, not in folder nope."]
