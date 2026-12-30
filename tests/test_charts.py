"""Tests of the charts and widgets of dashboards: what is sent, and what a change keeps."""

from __future__ import annotations

from typing import Any

import pytest
import responses
from responses import matchers

from octoxlabs import InvalidResponseError, OctoxLabs
from octoxlabs.models import ChartRow, Inventory
from tests.conftest import BASE_URL

CHARTS_URL = f"{BASE_URL}/dashboards/charts"
WIDGETS_URL = f"{BASE_URL}/widgets/widgets"
QUERY_URL = f"{BASE_URL}/queries/queries/q-1"

ROWS_CHART: dict[str, Any] = {
    "id": 5,
    "dashboard": 3,
    "name": "Coverage",
    "chart_type": "bar",
    "inventory_type": None,
    "group_by_field": None,
    "group_by_type": 1,
    "rows": [
        {"id": 11, "label": "EDR", "query": "q-1", "color": "#111", "count": 4, "query_name": "x"},
        {"id": 12, "label": "AV", "query": "q-2", "color": "#222", "count": 2, "query_name": "y"},
    ],
}
GROUP_CHART: dict[str, Any] = {
    **ROWS_CHART,
    "group_by_field": "Domain",
    "group_by_query": "q-9",
    "group_by_type": 2,
    "rows": [],
}
ROWS_SENT = [
    {"id": 11, "query": "q-1", "label": "EDR", "color": "#111"},
    {"id": 12, "query": "q-2", "label": "AV", "color": "#222"},
]


def body(expected: dict[str, Any]) -> list[Any]:
    return [matchers.json_params_matcher(expected, strict_match=True)]


# -- Creating charts ------------------------------------------------------------------------------------------------


def test_create_a_chart_with_rows(api: responses.RequestsMock, client: OctoxLabs) -> None:
    expected = {
        "dashboard": 3,
        "name": "Coverage",
        "chart_type": "bar",
        "labels": [{"query": "q-1", "label": "EDR", "color": "#111"}, {"query": "q-2", "label": "AV"}],
        "width": 6,
        "legend_position": "left",
    }
    api.post(CHARTS_URL, match=body(expected), status=201, json=ROWS_CHART)

    # A row read from another chart is copied, not moved: its id is left out.
    rows = [ChartRow(query_id="q-1", label="EDR", color="#111", id=99), ChartRow(query_id="q-2", label="AV")]
    chart = client.charts.create(3, name="Coverage", chart_type="bar", rows=rows, width=6, legend_position="left")

    assert chart["id"] == 5


@pytest.mark.parametrize(("inventory", "number"), [(None, 1), ("product", 15), (Inventory.USER, 2)])
def test_create_a_chart_of_a_field(
    api: responses.RequestsMock, client: OctoxLabs, inventory: Inventory | str | None, number: int
) -> None:
    expected = {
        "dashboard": 3,
        "name": "N",
        "chart_type": "pie",
        "group_by_field": "Vendor",
        "group_by_query": None,
        "group_by_type": number,
        "colors": ["#111"],
    }
    api.post(CHARTS_URL, match=body(expected), status=201, json=GROUP_CHART)

    client.charts.create(
        3, name="N", chart_type="pie", group_by_field="Vendor", group_by_inventory=inventory, colors=["#111"]
    )


def test_a_field_is_grouped_in_the_inventory_of_the_query(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(QUERY_URL, json={"id": "q-1", "type": 5})
    expected = {"group_by_field": "Issuer", "group_by_query": "q-1", "group_by_type": 5}
    api.post(
        CHARTS_URL, match=[matchers.json_params_matcher(expected, strict_match=False)], status=201, json=GROUP_CHART
    )

    client.charts.create(3, name="N", chart_type="pie", group_by_field="Issuer", group_by_query_id="q-1")


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({}, "give either rows or group_by_field"),
        ({"rows": [ChartRow(query_id="q", label="l")], "group_by_field": "F"}, "give either rows or group_by_field"),
        ({"rows": [ChartRow(query_id="q", label="l")], "colors": ["#111"]}, "colors goes with group_by_field"),
    ],
)
def test_a_new_chart_has_one_kind_of_content(client: OctoxLabs, arguments: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        client.charts.create(3, name="N", chart_type="pie", **arguments)


# -- Changing charts ------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("current", "arguments", "sent"),
    [
        pytest.param(ROWS_CHART, {"name": "New"}, {"name": "New", "labels": ROWS_SENT}, id="rename-keeps-the-rows"),
        pytest.param(
            ROWS_CHART,
            {"rows": [ChartRow.from_api(ROWS_CHART["rows"][1]), ChartRow(query_id="q-3", label="New")]},
            {"labels": [ROWS_SENT[1], {"query": "q-3", "label": "New"}]},
            id="replace-the-rows",
        ),
        pytest.param(
            GROUP_CHART,
            {"chart_type": "line", "width": 6},
            {
                "chart_type": "line",
                "width": 6,
                "group_by_field": "Domain",
                "group_by_query": "q-9",
                "group_by_type": 2,
            },
            id="keep-the-grouping",
        ),
        pytest.param(
            GROUP_CHART,
            {"group_by_query_id": None, "colors": ["#111"]},
            {"group_by_field": "Domain", "group_by_query": None, "group_by_type": 2, "colors": ["#111"]},
            id="drop-the-query",
        ),
        pytest.param(
            GROUP_CHART,
            {"rows": [ChartRow(query_id="q-3", label="New")]},
            {"labels": [{"query": "q-3", "label": "New"}]},
            id="from-a-field-to-rows",
        ),
        pytest.param(
            ROWS_CHART,
            {"group_by_field": "Domain", "group_by_inventory": "user"},
            {"group_by_field": "Domain", "group_by_query": None, "group_by_type": 2},
            id="from-rows-to-a-field",
        ),
    ],
)
def test_update_a_chart(
    api: responses.RequestsMock,
    client: OctoxLabs,
    current: dict[str, Any],
    arguments: dict[str, Any],
    sent: dict[str, Any],
) -> None:
    api.get(f"{CHARTS_URL}/5", json=current)
    expected = {"dashboard": 3, "name": "Coverage", "chart_type": "bar", **sent}
    api.put(f"{CHARTS_URL}/5", match=body(expected), json=ROWS_CHART)

    assert client.charts.update(5, **arguments)["id"] == 5


def test_a_new_query_brings_its_inventory(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{CHARTS_URL}/5", json=GROUP_CHART)
    api.get(QUERY_URL, json={"id": "q-1", "type": 5})
    expected = {"group_by_query": "q-1", "group_by_type": 5}
    api.put(f"{CHARTS_URL}/5", match=[matchers.json_params_matcher(expected, strict_match=False)], json=GROUP_CHART)

    client.charts.update(5, group_by_query_id="q-1")


@pytest.mark.parametrize(
    ("current", "arguments", "message"),
    [
        (ROWS_CHART, {"rows": [ChartRow(query_id="q", label="l", id=77)]}, "chart 5 has no row 77"),
        (ROWS_CHART, {"colors": ["#111"]}, "colors goes with group_by_field"),
        (ROWS_CHART, {"group_by_query_id": "q-1"}, "group_by_query_id goes with group_by_field"),
        ({**ROWS_CHART, "inventory_type": 1, "dashboard": None}, {"name": "N"}, "is on an inventory's page"),
    ],
)
def test_changes_a_chart_cannot_take(
    api: responses.RequestsMock,
    client: OctoxLabs,
    current: dict[str, Any],
    arguments: dict[str, Any],
    message: str,
) -> None:
    api.get(f"{CHARTS_URL}/5", json=current)

    with pytest.raises(ValueError, match=message):
        client.charts.update(5, **arguments)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"rows": []}, "at least one row"),
        ({"rows": [ChartRow(query_id="q", label="l")], "group_by_field": "F"}, "either rows or group_by_field"),
    ],
)
def test_wrong_changes_are_refused_before_reading(client: OctoxLabs, arguments: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        client.charts.update(5, **arguments)


def test_a_chart_without_rows_is_not_overwritten(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{CHARTS_URL}/5", json={**ROWS_CHART, "rows": None})

    with pytest.raises(InvalidResponseError, match="without rows"):
        client.charts.update(5, name="N")


def test_delete_a_chart(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.delete(f"{CHARTS_URL}/5", status=204)

    client.charts.delete(5)


# -- Widgets --------------------------------------------------------------------------------------------------------


def test_widgets(api: responses.RequestsMock, client: OctoxLabs) -> None:
    widget = {"id": 7, "slug": "text", "options": {"text": "Hi"}}
    created = {
        "dashboard": 3,
        "slug": "text",
        "title": "Notes",
        "options": {"text": "Hi"},
        "width": 4,
        "height": 12,
    }
    api.post(WIDGETS_URL, match=body(created), status=201, json=widget)
    api.get(f"{WIDGETS_URL}/7", json=widget)
    api.patch(f"{WIDGETS_URL}/7", match=body({"title": "T"}), json=widget)
    api.patch(f"{WIDGETS_URL}/7", match=body({"options": {}, "height": 6}), json=widget)
    api.delete(f"{WIDGETS_URL}/7", status=204)

    assert client.widgets.create(3, "text", title="Notes", options={"text": "Hi"}, width=4) == widget
    assert client.widgets.get(7) == widget
    client.widgets.update(7, title="T")
    client.widgets.update(7, options={}, height=6)
    client.widgets.delete(7)


def test_widget_options(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{BASE_URL}/widgets/detail/query-trend"
    period = {"name": "period", "label": "period", "type": "char", "required": False, "default": "daily"}
    api.get(
        url,
        json={
            "slug": "query-trend",
            "options": [
                {"name": "benchmark_query", "label": "Benchmark query", "type": "query", "required": True},
                {**period, "select_options": ["daily", "weekly"], "help_text": "Daily / Weekly"},
            ],
        },
    )

    query, chosen = client.widgets.options("query-trend")

    assert (query.name, query.type, query.required, query.choices, query.help_text) == (
        "benchmark_query",
        "query",
        True,
        None,
        None,
    )
    assert (chosen.default, chosen.choices, chosen.help_text) == ("daily", ["daily", "weekly"], "Daily / Weekly")


def test_widget_options_reject_a_body_without_them(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/widgets/detail/text", json={"slug": "text"})

    with pytest.raises(InvalidResponseError, match="without options"):
        client.widgets.options("text")
