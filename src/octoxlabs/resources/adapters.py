from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from octoxlabs._pagination import Page
from octoxlabs.models import Adapter, AdapterStatus, Connection
from octoxlabs.resources._base import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, ModelResource, bool_param, compact

__all__ = ["AdaptersResource", "ConnectionsResource"]


class AdaptersResource(ModelResource[Adapter]):
    """The integrations the platform can fetch assets from. Read-only."""

    path = "/adapters/adapters"
    parse = Adapter.from_api

    def list(
        self,
        *,
        search: str | None = None,
        status: AdapterStatus | None = None,
        groups: Sequence[str] | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[Adapter]:
        """List adapters.

        Args:
            search: Matches name, description, slug and groups.
            status: Only adapters with this status.
            groups: Only adapters in any of these groups.
        """
        return self._list(page=page, size=size, params=self._filters(search, status, groups))

    def iter(
        self,
        *,
        search: str | None = None,
        status: AdapterStatus | None = None,
        groups: Sequence[str] | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[Adapter]:
        """Iterate over all adapters, fetching pages as needed. Takes the same filters as :meth:`list`."""
        return self._iter(page_size=page_size, params=self._filters(search, status, groups))

    def get(self, adapter_id: int) -> Adapter:
        return self._get(adapter_id)

    def find(self, slug: str) -> Adapter | None:
        """The adapter with exactly this slug, such as ``active-directory``, or ``None``."""
        return self._find(lambda adapter: adapter.slug == slug, search=slug)

    @staticmethod
    def _filters(search: str | None, status: AdapterStatus | None, groups: Sequence[str] | None) -> dict[str, Any]:
        return compact(
            search=search or None,
            status=int(status) if status is not None else None,
            groups=",".join(groups) if groups else None,
        )


class ConnectionsResource(ModelResource[Connection]):
    """The configured connections of adapters."""

    path = "/adapters/connections"
    parse = Connection.from_api

    def list(
        self,
        *,
        adapter_id: int | None = None,
        search: str | None = None,
        enabled: bool | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[Connection]:
        """List connections.

        Args:
            adapter_id: Only connections of this adapter.
            search: Matches the connection name and description, and the adapter and connector names.
            enabled: Only enabled, or only disabled, connections.
        """
        return self._list(page=page, size=size, params=self._filters(adapter_id, search, enabled))

    def iter(
        self,
        *,
        adapter_id: int | None = None,
        search: str | None = None,
        enabled: bool | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[Connection]:
        """Iterate over all connections, fetching pages as needed. Takes the same filters as :meth:`list`."""
        return self._iter(page_size=page_size, params=self._filters(adapter_id, search, enabled))

    def get(self, connection_id: int) -> Connection:
        return self._get(connection_id)

    def create(
        self,
        *,
        adapter_id: int,
        name: str,
        options: Mapping[str, Any],
        description: str | None = None,
        connector_id: int | None = None,
        enabled: bool = True,
    ) -> Connection:
        """Create a connection.

        Args:
            adapter_id: The adapter to connect.
            name: A name for the connection.
            options: The adapter's settings by option name, such as ``{"host": "...", "api_key": "..."}``.
            description: A description for the connection.
            connector_id: The connector that runs the connection; the adapter's first connector when omitted.
            enabled: Whether discoveries use the connection.
        """
        return self._create(
            compact(
                adapter=adapter_id,
                name=name,
                description=description,
                connector=connector_id,
                enabled=enabled,
                option_connections=[{"name": key, "value": value} for key, value in options.items()],
            )
        )

    def delete(self, connection_id: int) -> None:
        self._delete(connection_id)

    @staticmethod
    def _filters(adapter_id: int | None, search: str | None, enabled: bool | None) -> dict[str, Any]:
        return compact(adapter=adapter_id, search=search or None, enabled=bool_param(enabled))
