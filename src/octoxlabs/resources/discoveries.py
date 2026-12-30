from __future__ import annotations

import builtins
import os
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path
from typing import IO, Any, Final

from octoxlabs import _files
from octoxlabs._pagination import Page
from octoxlabs._waiting import wait_until
from octoxlabs.models import (
    Discovery,
    DiscoveryConnection,
    DiscoveryConnectionStatus,
    DiscoveryStatus,
    DiscoveryStep,
    DiscoveryStepStatus,
)
from octoxlabs.resources._base import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    ModelResource,
    bool_param,
    compact,
    expect_object,
)
from octoxlabs.resources.activities import _log_filters

__all__ = ["DiscoveriesResource"]

LOGS_PATH: Final = "/discoveries/download"


class _DiscoveryConnections(ModelResource[DiscoveryConnection]):
    path = "/discoveries/connections"
    parse = DiscoveryConnection.from_api


class _DiscoverySteps(ModelResource[DiscoveryStep]):
    path = "/discoveries/steps"
    parse = DiscoveryStep.from_api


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

    def connections(
        self,
        discovery_id: int,
        *,
        status: DiscoveryConnectionStatus | None = None,
        inventory: str | None = None,
    ) -> builtins.list[DiscoveryConnection]:
        """How each connection fared in a discovery: a row per connection and inventory it fetched.

        The rows come in progress first, then failed, succeeded and queued. A row that succeeded can still carry an
        error in ``last_log``, when some of the connection's targets failed: see
        :attr:`DiscoveryConnection.has_errors`.

        Args:
            status: Only rows in this status.
            inventory: Only rows of this inventory, such as ``device``.
        """
        params = compact(
            discovery_id=discovery_id, status=int(status) if status is not None else None, inventory=inventory
        )
        return list(_DiscoveryConnections(self._http)._iter(page_size=MAX_PAGE_SIZE, params=params))

    def steps(self, discovery_id: int, *, status: DiscoveryStepStatus | None = None) -> builtins.list[DiscoveryStep]:
        """The operations that follow the fetching of a discovery's connections, in the order they were queued.

        The list is empty until the connections are fetched. An operation that runs several times, such as
        ``refresh_indexes``, has a step for each run.

        Args:
            status: Only steps in this status.
        """
        params = compact(discovery_id=discovery_id, status=int(status) if status is not None else None)
        steps = _DiscoverySteps(self._http)._iter(page_size=MAX_PAGE_SIZE, params=params)
        return sorted(steps, key=lambda step: step.id)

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

    def download_logs(
        self,
        discovery_id: int,
        destination: str | os.PathLike[str] = ".",
        *,
        overwrite: bool = False,
        level: str | None = None,
        source: str | None = None,
        module: str | None = None,
        text: str | None = None,
    ) -> Path:
        """Save a discovery's logs as a text file, one log a line, and return its path.

        Args:
            destination: A directory to save the file in under the server's name for it, or a file path.
            overwrite: Replace a file that is there already.
            level, source, module, text: Only the logs these match, as in :meth:`ActivitiesResource.system_logs`.

        Raises:
            FileExistsError: The file is there and ``overwrite`` is false.
        """
        body = _log_body(discovery_id, level, source, module, text)
        with self._http.stream("POST", LOGS_PATH, json=body) as response:
            return _files.save(response, destination, fallback=f"discovery-{discovery_id}.log", overwrite=overwrite)

    def download_logs_to(
        self,
        discovery_id: int,
        file: IO[bytes],
        *,
        level: str | None = None,
        source: str | None = None,
        module: str | None = None,
        text: str | None = None,
    ) -> str:
        """Write a discovery's logs to ``file``, such as standard output, and return the server's name for them."""
        body = _log_body(discovery_id, level, source, module, text)
        with self._http.stream("POST", LOGS_PATH, json=body) as response:
            return _files.copy(response, file, fallback=f"discovery-{discovery_id}.log")

    @staticmethod
    def _filters(statuses: Iterable[DiscoveryStatus] | None, adapterized: bool | None) -> dict[str, Any]:
        status_in = ",".join(str(int(status)) for status in statuses) if statuses is not None else None
        return compact(status_in=status_in or None, is_adapterized=bool_param(adapterized))


def _log_body(
    discovery_id: int, level: str | None, source: str | None, module: str | None, text: str | None
) -> dict[str, Any]:
    filters = _log_filters(level, source, module, discovery_id, text)
    return {
        "discovery_id": discovery_id,
        **{key: value for key, value in filters.items() if key not in ("discovery_id", "text")},
        **({"query_text": filters["text"]} if "text" in filters else {}),
    }
