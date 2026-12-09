from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator
from typing import Any

from octoxlabs._pagination import Page
from octoxlabs._waiting import wait_until
from octoxlabs.models import Discovery, DiscoveryStatus
from octoxlabs.resources._base import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    ModelResource,
    bool_param,
    compact,
    expect_object,
)

__all__ = ["DiscoveriesResource"]


class DiscoveriesResource(ModelResource[Discovery]):
    """Discovery runs, newest first."""

    path = "/discoveries/discoveries"
    parse = Discovery.from_api

    def list(
        self,
        *,
        statuses: Iterable[DiscoveryStatus] | None = None,
        adapterized: bool | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[Discovery]:
        """List discoveries.

        Args:
            statuses: Only discoveries in any of these statuses.
            adapterized: Only discoveries of selected connections (``True``), or only full ones (``False``).
        """
        return self._list(page=page, size=size, params=self._filters(statuses, adapterized))

    def iter(
        self,
        *,
        statuses: Iterable[DiscoveryStatus] | None = None,
        adapterized: bool | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[Discovery]:
        """Iterate over all discoveries, fetching pages as needed. Takes the same filters as :meth:`list`."""
        return self._iter(page_size=page_size, params=self._filters(statuses, adapterized))

    def get(self, discovery_id: int) -> Discovery:
        return self._get(discovery_id)

    def last(self) -> Discovery | None:
        """The most recent discovery that has started, in any status; ``None`` when there is none.

        Inventory searches without a ``discovery_id`` read the most recent *completed* discovery instead, which
        is a different one while a discovery is running.
        """
        data = expect_object(self._http.get("/discoveries/last"), "a discovery")
        # With no discovery, the server answers with a placeholder that has no id.
        return self.parse(data) if "id" in data else None

    def start(self, *, connection_ids: Iterable[int] | None = None) -> Discovery:
        """Start a discovery. While another discovery runs, the new one waits with the ``PENDING`` status.

        Args:
            connection_ids: Fetch only these connections. All enabled connections are fetched when omitted.
        """
        ids = list(connection_ids or [])
        return self._create({"adapterized_connections": ids} if ids else {})

    def wait(
        self,
        discovery_id: int,
        *,
        interval: float = 10,
        timeout: float | None = None,
        on_update: Callable[[Discovery], None] | None = None,
    ) -> Discovery:
        """Wait for a discovery to finish, and return it.

        The server pushes progress only to browser sessions, so this asks for the discovery's status every
        ``interval`` seconds. A discovery that failed is returned too: check its ``status``.

        Args:
            discovery_id: The discovery to wait for.
            interval: Seconds between two checks.
            timeout: Seconds to wait at most; no limit when ``None``.
            on_update: Called with the discovery each time it is read, to report progress.

        Raises:
            WaitTimeoutError: The discovery did not finish within ``timeout``. ``last`` holds it as last seen.
            ValueError: ``interval`` or ``timeout`` is not greater than 0.
        """
        return wait_until(
            lambda: self.get(discovery_id),
            lambda discovery: discovery.is_finished,
            interval=interval,
            timeout=timeout,
            on_update=on_update,
            what=f"Discovery {discovery_id}",
        )

    @staticmethod
    def _filters(statuses: Iterable[DiscoveryStatus] | None, adapterized: bool | None) -> dict[str, Any]:
        status_in = ",".join(str(int(status)) for status in statuses) if statuses is not None else None
        return compact(status_in=status_in or None, is_adapterized=bool_param(adapterized))
