from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from octoxlabs._pagination import Page
from octoxlabs.exceptions import BadRequestError
from octoxlabs.models import Adapter, AdapterStatus, Connection, ConnectionTest
from octoxlabs.resources._base import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    ModelResource,
    bool_param,
    compact,
    expect_object,
    path_segment,
)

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

    def test(self, connection_id: int, *, options: Mapping[str, Any] | None = None) -> ConnectionTest:
        """Test whether a connection reaches its source, as the Test button of the web app does.

        The server saves the settings it tests and records the result as the connection's status. Without
        ``options`` the connection is tested with its saved settings, which stay as they are.

        Args:
            connection_id: The connection to test.
            options: Settings to change before testing, by option name, such as ``{"host": "dc02"}``. They are
                saved; the other settings keep their values.

        Returns:
            The result. A source that cannot be reached, or that refuses the credentials, is a result with
            ``ok`` set to ``False``, not an exception.

        Raises:
            ValueError: ``options`` names a setting the connection does not have.
            BadRequestError: The server rejected a setting, or the connection's connector.
        """
        saved = expect_object(self._http.get(self._detail_path(connection_id)), "a record").get("option_connections")
        current = {
            option["name"]: option.get("typed_value")
            for option in (saved if isinstance(saved, list) else [])
            if isinstance(option, dict) and option.get("name")
        }
        unknown = sorted(set(options or {}) - set(current))
        if unknown:
            known = ", ".join(sorted(current)) or "none"
            raise ValueError(f"Connection {connection_id} has no setting named {', '.join(unknown)} (it has: {known})")
        # The server replaces every setting with what it is sent, so the unchanged ones are sent back as read.
        # Secrets are read masked, and the server keeps the saved secret when it receives the mask.
        payload = [{"name": name, "value": value} for name, value in {**current, **(options or {})}.items()]
        path = f"/adapters/test/{path_segment(connection_id)}"
        try:
            data = self._http.post(path, json={"options": payload})
        except BadRequestError as error:
            if not (isinstance(error.body, dict) and "data" in error.body):
                raise
            return ConnectionTest.from_api(error.body, connection_id=connection_id, ok=False)
        return ConnectionTest.from_api(expect_object(data, "a test result"), connection_id=connection_id, ok=True)

    @staticmethod
    def _filters(adapter_id: int | None, search: str | None, enabled: bool | None) -> dict[str, Any]:
        return compact(adapter=adapter_id, search=search or None, enabled=bool_param(enabled))
