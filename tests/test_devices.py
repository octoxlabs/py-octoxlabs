"""Tests of the device relations and merge recommendations resources."""

from __future__ import annotations

import pytest
import responses
from responses import matchers

from octoxlabs import BadRequestError, InvalidResponseError, OctoxLabs
from octoxlabs.models import MergeRecommendation
from tests.conftest import BASE_URL

RELATIONS_URL = f"{BASE_URL}/devices/relations"
RECOMMENDATIONS_URL = f"{BASE_URL}/devices/recommendations"


def relation(relation_id: int = 4, **changes: object) -> dict[str, object]:
    return {
        "id": relation_id,
        "primary": "web-01",
        "hostnames": ["web-01", "web-01.example.com"],
        "note": None,
        **changes,
    }


def recommendation(recommendation_id: str = "LiQo", **changes: object) -> dict[str, object]:
    return {
        "Id": recommendation_id,
        "key": ["10.0.0.4"],
        "type": ["ip"],
        "hostnames": ["web-01", "web-01.example.com"],
        "is_merged": False,
        **changes,
    }


# -- Relations ----------------------------------------------------------------------------------------------------


def test_a_relation_is_parsed(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{RELATIONS_URL}/4", json=relation(note="Same server"))

    result = client.device_relations.get(4)

    assert (result.id, result.primary, result.hostnames, result.note) == (
        4,
        "web-01",
        ["web-01", "web-01.example.com"],
        "Same server",
    )


def test_list_relations(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        RELATIONS_URL,
        match=[matchers.query_param_matcher({"search": "web", "ordering": "-primary", "page": "1", "size": "100"})],
        json={"count": 1, "results": [relation()]},
    )
    assert [item.id for item in client.device_relations.list(search="web", ordering="-primary")] == [4]


def test_iter_relations(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        RELATIONS_URL,
        match=[matchers.query_param_matcher({"page": "1", "size": "500"})],
        json={"count": 1, "results": [relation()]},
    )
    assert [item.id for item in client.device_relations.iter()] == [4]


def test_find_the_relation_of_a_hostname(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        RELATIONS_URL,
        match=[matchers.query_param_matcher({"search": "web-01", "page": "1", "size": "500"})],
        json={"count": 2, "results": [relation(3, hostnames=["web-010", "web-011"], primary="web-010"), relation()]},
    )

    found = client.device_relations.find("web-01")

    assert found is not None
    assert found.id == 4


def test_create_a_relation(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        RELATIONS_URL,
        match=[
            matchers.json_params_matcher(
                {"hostnames": ["web-01", "web-01.example.com"], "primary": "web-01", "note": "Same server"}
            )
        ],
        json=relation(note="Same server"),
        status=201,
    )

    result = client.device_relations.create(["web-01", "web-01.example.com"], primary="web-01", note="Same server")

    assert result.id == 4


def test_a_relation_the_server_refuses(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        RELATIONS_URL, status=400, json={"non_field_errors": ["Device Relation requires at least two hostnames."]}
    )

    with pytest.raises(BadRequestError, match="requires at least two hostnames") as caught:
        client.device_relations.create(["web-01"], primary="web-01")

    assert caught.value.body == {"non_field_errors": ["Device Relation requires at least two hostnames."]}


def test_update_sends_the_hostnames_and_the_primary_together(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{RELATIONS_URL}/4", json=relation())
    api.patch(
        f"{RELATIONS_URL}/4",
        match=[
            matchers.json_params_matcher(
                {"hostnames": ["web-01", "web-01.example.com"], "primary": "web-01", "note": "Same server"}
            )
        ],
        json=relation(note="Same server"),
    )

    result = client.device_relations.update(4, note="Same server")

    assert result.note == "Same server"


def test_update_the_hostnames_and_the_primary(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{RELATIONS_URL}/4", json=relation())
    api.patch(
        f"{RELATIONS_URL}/4",
        match=[matchers.json_params_matcher({"hostnames": ["web-01", "web-02"], "primary": "web-02"})],
        json=relation(hostnames=["web-01", "web-02"], primary="web-02"),
    )

    result = client.device_relations.update(4, hostnames=["web-01", "web-02"], primary="web-02")

    assert result.primary == "web-02"


def test_delete_relations(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.delete(f"{RELATIONS_URL}/4", status=204)
    api.post(f"{RELATIONS_URL}/bulk-delete", match=[matchers.json_params_matcher({"ids": [5, 6]})], status=204)

    client.device_relations.delete(4)
    client.device_relations.delete_many([5, 6])
    client.device_relations.delete_many([])


# -- Merge recommendations ----------------------------------------------------------------------------------------


def test_a_recommendation_is_parsed(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        RECOMMENDATIONS_URL,
        match=[matchers.query_param_matcher({"text": "type = ip", "page": "1", "size": "100"})],
        json={"count": 1, "results": [recommendation()]},
    )

    page = client.merge_recommendations.list("type = ip")

    assert page.count == 1
    [item] = page
    assert (item.id, item.keys, item.key_types, item.hostnames, item.is_merged) == (
        "LiQo",
        ["10.0.0.4"],
        ["ip"],
        ["web-01", "web-01.example.com"],
        False,
    )


def test_no_recommendations_to_search(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(RECOMMENDATIONS_URL, json=[])
    page = client.merge_recommendations.list()
    assert (page.count, list(page)) == (0, [])


def test_a_page_without_results(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(RECOMMENDATIONS_URL, json={"count": 1})
    with pytest.raises(InvalidResponseError):
        client.merge_recommendations.list()


def test_find_a_recommendation(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        RECOMMENDATIONS_URL,
        match=[matchers.query_param_matcher({"page": "1", "size": "500"})],
        json={"count": 2, "results": [recommendation("a"), recommendation("b")]},
    )

    found = client.merge_recommendations.find("b")

    assert found is not None
    assert found.id == "b"
    assert client.merge_recommendations.find("c") is None


def test_merge_a_recommendation(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        RELATIONS_URL,
        match=[
            matchers.json_params_matcher(
                {"hostnames": ["web-01", "web-01.example.com"], "primary": "web-01.example.com", "merge_id": "LiQo"}
            )
        ],
        json=relation(primary="web-01.example.com"),
        status=201,
    )

    result = client.merge_recommendations.merge(
        MergeRecommendation.from_api(recommendation()), primary="web-01.example.com"
    )

    assert result.primary == "web-01.example.com"


def test_merge_some_hostnames_of_a_recommendation(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        RELATIONS_URL,
        match=[
            matchers.json_params_matcher(
                {"hostnames": ["web-01", "web-02"], "primary": "web-01", "note": "Same", "merge_id": "LiQo"}
            )
        ],
        json=relation(),
        status=201,
    )
    client.merge_recommendations.merge(
        MergeRecommendation.from_api(recommendation()), primary="web-01", hostnames=["web-01", "web-02"], note="Same"
    )
