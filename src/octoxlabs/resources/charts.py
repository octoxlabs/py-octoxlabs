from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import TYPE_CHECKING, Any, Final

from octoxlabs.exceptions import InvalidResponseError
from octoxlabs.models import ChartRow, Inventory, WidgetOption
from octoxlabs.resources._base import UNSET, ModelResource, Unset, compact, expect_object, path_segment

if TYPE_CHECKING:
    from octoxlabs.models import JSON

__all__ = ["CHART_TYPES", "ChartsResource", "WidgetsResource"]

CHARTS_PATH: Final = "/dashboards/charts"
WIDGETS_PATH: Final = "/widgets/widgets"
QUERIES_PATH: Final = "/queries/queries"

CHART_TYPES: Final = (
    "pie",
    "bar",
    "bar_horizontal",
    "line",
    "doughnut",
    "semi_doughnut",
    "polar_area",
    "number",
    "percentile",
)
"""The types a chart can have."""


def _same(data: JSON) -> JSON:
    return data


class ChartsResource(ModelResource["JSON"]):
    """Charts of dashboards. They are the server's JSON objects as they are, as in :meth:`dashboards.charts`.

    A chart shows either rows, the counts of saved queries, or a field's values with how many records have each.
    """

    path = CHARTS_PATH
    parse = staticmethod(_same)

    def get(self, chart_id: int) -> JSON:
        return self._get(chart_id)

    def create(
        self,
        dashboard_id: int,
        *,
        name: str,
        chart_type: str,
        rows: Iterable[ChartRow] | None = None,
        group_by_field: str | None = None,
        group_by_query_id: str | None = None,
        group_by_inventory: Inventory | str | None = None,
        colors: Sequence[str] | None = None,
        description: str | None = None,
        width: int | None = None,
        height: int | None = None,
        label_position: str | None = None,
        legend_position: str | None = None,
    ) -> JSON:
        """Add a chart to a dashboard. The server finds a free place for it.

        Give either ``rows`` or ``group_by_field``.

        Args:
            chart_type: One of :data:`CHART_TYPES`.
            rows: The saved queries to count, with their labels.
            group_by_field: The field whose values are counted, such as ``OS.Type``. The server refuses a field with
                more than 100 values, and one no record has.
            group_by_query_id: Count only the records this saved query matches.
            group_by_inventory: The inventory whose records are counted: by default the saved query's, or devices.
            colors: CSS colors of the values, for a chart with ``group_by_field``.
            width: Columns of the dashboard's 12.
            height: Rows of the dashboard's grid, 1 to 100.
            label_position: ``inside`` or ``outside``.
            legend_position: ``top``, ``right``, ``bottom`` or ``left``.

        Raises:
            ValueError: Both ``rows`` and ``group_by_field`` were given, or neither, or an argument that goes with
                ``group_by_field`` was given without it.
        """
        new_rows = list(rows or ())
        if bool(new_rows) == bool(group_by_field):
            raise ValueError("give either rows or group_by_field")
        if group_by_field:
            content = self._group_by(group_by_field, group_by_query_id, group_by_inventory)
            content.update(compact(colors=list(colors) if colors is not None else None))
        else:
            _refuse_group_by_arguments(group_by_query_id, group_by_inventory, colors)
            content = {"labels": [_row(ChartRow(query_id=r.query_id, label=r.label, color=r.color)) for r in new_rows]}
        return self._create(
            {
                "dashboard": dashboard_id,
                "name": name,
                "chart_type": chart_type,
                **content,
                **compact(
                    description=description,
                    width=width,
                    height=height,
                    label_position=label_position,
                    legend_position=legend_position,
                ),
            }
        )

    def update(
        self,
        chart_id: int,
        *,
        name: str | None = None,
        chart_type: str | None = None,
        rows: Iterable[ChartRow] | None = None,
        group_by_field: str | None = None,
        group_by_query_id: str | Unset | None = UNSET,
        group_by_inventory: Inventory | str | None = None,
        colors: Sequence[str] | None = None,
        description: str | None = None,
        width: int | None = None,
        height: int | None = None,
        label_position: str | None = None,
        legend_position: str | None = None,
    ) -> JSON:
        """Change a chart. Only the arguments given are changed.

        The API replaces a chart's content whole, so this reads the chart first and sends the rest of it back.

        Args:
            rows: All rows of the chart from now on. Take the rows to keep from the chart, with
                ``ChartRow.from_api(row) for row in chart["rows"]``; the others are removed. A chart with
                ``group_by_field`` becomes one with rows.
            group_by_field: The field whose values are counted. A chart with rows loses them.
            group_by_query_id: ``None`` counts every record of the inventory again.

        Raises:
            ValueError: Both ``rows`` and ``group_by_field`` were given; a row's ``id`` is not one of the chart's;
                an argument that goes with ``group_by_field`` was given for a chart with rows; or the chart is on an
                inventory's page, whose charts cannot be changed.
        """
        new_rows = list(rows) if rows is not None else None
        if new_rows is not None and group_by_field:
            raise ValueError("give either rows or group_by_field")
        if new_rows is not None and not new_rows:
            raise ValueError("a chart needs at least one row")
        chart = self.get(chart_id)
        if chart.get("inventory_type") is not None:
            raise ValueError(f"chart {chart_id} is on an inventory's page; such charts cannot be changed")
        field = None if new_rows is not None else group_by_field or chart.get("group_by_field")
        if field:
            same_query = isinstance(group_by_query_id, Unset)
            query_id = chart.get("group_by_query") if isinstance(group_by_query_id, Unset) else group_by_query_id
            if group_by_inventory is None and (same_query or query_id is None):
                content = {
                    "group_by_field": field,
                    "group_by_query": query_id,
                    "group_by_type": chart.get("group_by_type") or Inventory.DEVICE.query_type,
                }
            else:
                content = self._group_by(field, query_id, group_by_inventory)
            content.update(compact(colors=list(colors) if colors is not None else None))
        else:
            _refuse_group_by_arguments(
                None if isinstance(group_by_query_id, Unset) else group_by_query_id, group_by_inventory, colors
            )
            current = [ChartRow.from_api(row) for row in _rows(chart)]
            unknown = {row.id for row in new_rows or ()} - {row.id for row in current} - {None}
            if unknown:
                raise ValueError(f"chart {chart_id} has no row {', '.join(map(str, sorted(filter(None, unknown))))}")
            content = {"labels": [_row(row) for row in (new_rows if new_rows is not None else current)]}
        body = {
            "dashboard": chart["dashboard"],
            "name": name if name is not None else chart["name"],
            "chart_type": chart_type if chart_type is not None else chart["chart_type"],
            **content,
            **compact(
                description=description,
                width=width,
                height=height,
                label_position=label_position,
                legend_position=legend_position,
            ),
        }
        return expect_object(self._http.put(self._detail_path(chart_id), json=body), "a chart")

    def delete(self, chart_id: int) -> None:
        """Delete a chart. The platform's recycle bin keeps it for a while."""
        self._delete(chart_id)

    def _group_by(self, field: str, query_id: str | None, inventory: Inventory | str | None) -> dict[str, Any]:
        if inventory is not None:
            query_type = Inventory(inventory).query_type
        elif query_id is not None:
            # The server counts the query's inventory either way; the web interface goes by the chart's.
            query = expect_object(self._http.get(f"{QUERIES_PATH}/{path_segment(query_id)}"), "a query")
            query_type = query["type"]
        else:
            query_type = Inventory.DEVICE.query_type
        return {"group_by_field": field, "group_by_query": query_id, "group_by_type": query_type}


class WidgetsResource(ModelResource["JSON"]):
    """Widgets of dashboards. They are the server's JSON objects as they are, as in :meth:`dashboards.widgets`."""

    path = WIDGETS_PATH
    parse = staticmethod(_same)

    def get(self, widget_id: int) -> JSON:
        return self._get(widget_id)

    def options(self, slug: str) -> list[WidgetOption]:
        """The options a type of widget takes, such as ``query-trend``; an empty list when it takes none.

        Raises:
            NotFoundError: The server has no such type of widget.
        """
        data = expect_object(self._http.get(f"/widgets/detail/{path_segment(slug)}"), "a type of widget")
        options = data.get("options")
        if not isinstance(options, list):
            raise InvalidResponseError(f"The widget type {slug} was returned without options")
        return [WidgetOption.from_api(option) for option in options]

    def create(
        self,
        dashboard_id: int,
        slug: str,
        *,
        title: str | None = None,
        options: Mapping[str, Any] | None = None,
        width: int = 3,
        height: int = 12,
    ) -> JSON:
        """Add a widget to a dashboard. The server checks its options, finds a free place for it and runs it.

        Args:
            slug: The type of widget, such as ``query-trend``.
            options: Its options, by name; see :meth:`options`.
            width: Columns of the dashboard's 12.
            height: Rows of the dashboard's grid, 1 to 100.
        """
        body = {
            "dashboard": dashboard_id,
            "slug": slug,
            "options": dict(options or {}),
            "width": width,
            "height": height,
        }
        return self._create({**body, **compact(title=title)})

    def update(
        self,
        widget_id: int,
        *,
        title: str | None = None,
        options: Mapping[str, Any] | None = None,
        width: int | None = None,
        height: int | None = None,
    ) -> JSON:
        """Change a widget. Only the arguments given are changed.

        Args:
            options: All options of the widget from now on: one left out goes back to its default. To change one,
                start from the ``options`` of the widget.
        """
        return self._update(
            widget_id,
            compact(title=title, options=dict(options) if options is not None else None, width=width, height=height),
        )

    def delete(self, widget_id: int) -> None:
        """Delete a widget. The platform's recycle bin keeps it for a while."""
        self._delete(widget_id)


def _refuse_group_by_arguments(
    query_id: str | None, inventory: Inventory | str | None, colors: Sequence[str] | None
) -> None:
    given = compact(group_by_query_id=query_id, group_by_inventory=inventory, colors=colors)
    if given:
        raise ValueError(f"{', '.join(given)} goes with group_by_field; the rows of a chart have their own colors")


def _rows(chart: JSON) -> list[JSON]:
    rows = chart.get("rows")
    if not isinstance(rows, list):
        raise InvalidResponseError("The chart was returned without rows")
    return rows


def _row(row: ChartRow) -> dict[str, Any]:
    return compact(id=row.id, query=row.query_id, label=row.label, color=row.color)
