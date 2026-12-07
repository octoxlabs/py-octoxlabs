from __future__ import annotations

from collections.abc import Iterator, Sequence

from octoxlabs._pagination import Page
from octoxlabs.models import Dashboard
from octoxlabs.resources._base import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, ModelResource, compact

__all__ = ["DashboardsResource"]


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
