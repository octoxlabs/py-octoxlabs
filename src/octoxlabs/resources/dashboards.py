from __future__ import annotations

import builtins
from collections.abc import Iterator, Sequence
from typing import TYPE_CHECKING, Final

from octoxlabs._pagination import Page, iterate_pages
from octoxlabs.exceptions import InvalidResponseError
from octoxlabs.models import Dashboard, DashboardData
from octoxlabs.resources._base import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, ModelResource, compact, expect_object

if TYPE_CHECKING:
    from octoxlabs.models import JSON

__all__ = ["DashboardsResource"]

CHARTS_PATH: Final = "/dashboards/charts"
WIDGETS_PATH: Final = "/widgets/widgets"
SNAPSHOTS_PATH: Final = "/dashboards/discovery-data"


class DashboardsResource(ModelResource[Dashboard]):
    """Dashboards: the user's own, public ones, and those shared with the user's groups."""

    path = "/dashboards/dashboards"
    parse = Dashboard.from_api

    def list(self, *, search: str | None = None, page: int = 1, size: int = DEFAULT_PAGE_SIZE) -> Page[Dashboard]:
        """List dashboards. Search matches name and description."""
        return self._list(page=page, size=size, params=compact(search=search or None))

    def iter(self, *, search: str | None = None, page_size: int = MAX_PAGE_SIZE) -> Iterator[Dashboard]:
        return self._iter(page_size=page_size, params=compact(search=search or None))

    def get(self, dashboard_id: int) -> Dashboard:
        return self._get(dashboard_id)

    def find(self, name: str) -> Dashboard | None:
        """The dashboard with exactly this name, or ``None``."""
        return self._find(lambda dashboard: dashboard.name == name, search=name)

    def create(
        self,
        *,
        name: str,
        description: str | None = None,
        is_public: bool = True,
        group_ids: Sequence[int] | None = None,
    ) -> Dashboard:
        """Create a dashboard.

        Args:
            is_public: Whether every user sees the dashboard.
            group_ids: Groups to share a private dashboard with. Only administrators can set them.
        """
        return self._create(
            compact(
                name=name,
                description=description,
                is_public=is_public,
                groups=list(group_ids) if group_ids is not None else None,
            )
        )

    def update(
        self,
        dashboard_id: int,
        *,
        name: str | None = None,
        description: str | None = None,
        is_public: bool | None = None,
        group_ids: Sequence[int] | None = None,
    ) -> Dashboard:
        """Change a dashboard. Only the arguments given are changed."""
        return self._update(
            dashboard_id,
            compact(
                name=name,
                description=description,
                is_public=is_public,
                groups=list(group_ids) if group_ids is not None else None,
            ),
        )

    def delete(self, dashboard_id: int) -> None:
        self._delete(dashboard_id)

    def charts(self, dashboard_id: int) -> builtins.list[JSON]:
        """The charts of a dashboard, with the data of the most recent discovery, as the server returns them."""
        return self._items(CHARTS_PATH, dashboard_id)

    def widgets(self, dashboard_id: int) -> builtins.list[JSON]:
        """The widgets of a dashboard, with their ``widget_data``, as the server returns them."""
        return self._items(WIDGETS_PATH, dashboard_id)

    def data(self, dashboard_id: int, *, discovery_id: int | None = None) -> DashboardData:
        """Return a dashboard with the data of all its charts and widgets.

        Args:
            discovery_id: The data saved when this completed discovery finished, instead of the current data.
                Each chart and widget then carries its saved data over its current settings. One that was deleted
                since has only its saved data; one added since is missing. Data is saved for full discoveries: an
                adapter-based discovery's data is saved under the full discovery it ran on.

        Raises:
            NotFoundError: The token's user cannot see the dashboard, or the discovery is not a completed one.
        """
        dashboard = self.get(dashboard_id)
        charts = self.charts(dashboard_id)
        widgets = self.widgets(dashboard_id)
        if discovery_id is not None:
            saved = expect_object(
                self._http.post(SNAPSHOTS_PATH, json={"discovery_id": discovery_id, "dashboard_id": dashboard_id}),
                "the saved dashboard data",
            )
            charts = _over(charts, saved.get("charts"))
            widgets = _over(widgets, saved.get("widgets"))
        return DashboardData(dashboard=dashboard, charts=charts, widgets=widgets, discovery_id=discovery_id)

    def _items(self, path: str, dashboard_id: int) -> builtins.list[JSON]:
        def fetch(page: int, size: int) -> Page[JSON]:
            data = expect_object(
                self._http.get(path, params={"dashboard": dashboard_id, "page": page, "size": size}), "a page"
            )
            results = data.get("results")
            if not isinstance(results, list):
                raise InvalidResponseError(f"GET {path} returned a page without results")
            return Page(items=results, count=int(data.get("count", 0)), page=page, size=size)

        return list(iterate_pages(fetch, MAX_PAGE_SIZE))


def _over(current: list[JSON], saved: object) -> list[JSON]:
    """The saved items of a discovery, each over the current settings of the item with its id."""
    if not isinstance(saved, list):
        raise InvalidResponseError("The saved dashboard data has no list of items")
    by_id = {item.get("id"): item for item in current}
    return [{**by_id.get(item.get("id"), {}), **item} for item in saved if isinstance(item, dict)]
