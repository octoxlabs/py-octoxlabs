from __future__ import annotations

import builtins
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any, Final

from octoxlabs._pagination import Page
from octoxlabs._waiting import wait_until
from octoxlabs.exceptions import BadRequestError, InvalidResponseError
from octoxlabs.models import (
    Adapter,
    AdapterOption,
    AdapterStatus,
    Connection,
    ConnectionTest,
    ConnectionTestJob,
    Connector,
)
from octoxlabs.resources._base import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    UNSET,
    ModelResource,
    Unset,
    bool_param,
    changes,
    compact,
    expect_object,
    path_segment,
)

__all__ = ["MASK", "AdaptersResource", "ConnectionsResource", "ConnectorsResource"]

MASK: Final = "*" * 10
"""What the server returns for a secret that is set; sent back, it keeps the secret as it is."""

# The settings a connector opens a connection to, as the server recognizes them. Changing one sends the
# connection's secrets to a new place, so the secrets must be given again (the server's own rule as of DEV-3335).
_HOST_NAMES: Final = frozenset({"cloud_name", "domain", "endpoint", "fqdn", "host", "hostname", "ip", "uri", "url"})
_HOST_SUFFIXES: Final = ("_domain", "_endpoint", "_fqdn", "_host", "_hostname", "_ip", "_uri", "_url")
_NOT_HOSTS: Final = frozenset({"content_url", "kdc_ip", "redirect_uri", "sharepoint_domain", "x_public_uri"})
_TRUE: Final = frozenset({"1", "true", "yes", "on"})
_FALSE: Final = frozenset({"0", "false", "no", "off"})


def is_host_option(name: str) -> bool:
    """Whether a connection setting names the host the connector connects to."""
    return name not in _NOT_HOSTS and (name in _HOST_NAMES or name.endswith(_HOST_SUFFIXES))


def prepare_options(schema: Sequence[AdapterOption], values: Mapping[str, Any], *, creating: bool) -> dict[str, Any]:
    """Check connection settings against the adapter's options and turn them into what the server stores.

    The server stores every value as text and checks neither types nor required settings, so a wrong value is
    caught here instead of breaking the connection later: integers must be integers, booleans true or false,
    lists become comma-separated text, and settings with fixed choices take only those. ``None`` clears a setting.

    Raises:
        ValueError: An unknown setting, a value of the wrong type, or, when ``creating``, a missing required one.
    """
    options = {option.name: option for option in schema}
    unknown = sorted(set(values) - set(options))
    if unknown:
        raise ValueError(
            f"Unknown setting{'s' if len(unknown) > 1 else ''} {', '.join(unknown)}; "
            f"the adapter takes: {', '.join(sorted(options)) or 'none'}"
        )
    prepared = {name: _convert(options[name], value) for name, value in values.items()}
    if creating:
        missing = [
            option.name
            for option in schema
            if option.required and option.default in (None, "") and prepared.get(option.name) in (None, "")
        ]
        if missing:
            raise ValueError(f"Required setting{'s' if len(missing) > 1 else ''} missing: {', '.join(missing)}")
    return prepared


def _saved_values(connection: Connection) -> dict[str, Any]:
    """A connection's settings as the server takes them back: the server reads lists out as lists, but stores
    them as comma-separated text."""
    return {
        option.name: ",".join(map(str, option.value)) if isinstance(option.value, list) else option.value
        for option in connection.options
    }


def _convert(option: AdapterOption, value: Any) -> Any:
    if value is None or value == MASK:
        return value
    kind = option.value_type
    if kind == "int":
        if isinstance(value, bool) or not isinstance(value, int | str):
            raise ValueError(f"{option.name} takes an integer, not {value!r}")
        try:
            value = int(value)
        except ValueError:
            raise ValueError(f"{option.name} takes an integer, not {value!r}") from None
    elif kind == "bool":
        if not isinstance(value, bool):
            text = str(value).strip().lower()
            if text not in _TRUE | _FALSE:
                raise ValueError(f"{option.name} takes true or false, not {value!r}")
            value = text in _TRUE
    elif kind == "list":
        items = [str(item).strip() for item in value] if isinstance(value, list | tuple) else str(value).split(",")
        value = ",".join(item.strip() for item in items if item.strip())
    elif not isinstance(value, str):
        raise ValueError(f"{option.name} takes text, not {value!r}")
    if option.choices is not None:
        allowed = {str(choice) for choice in option.choices}
        given = value.split(",") if kind == "list" and isinstance(value, str) else [str(value)]
        wrong = [item for item in given if item not in allowed]
        if wrong:
            raise ValueError(
                f"{option.name} takes one of {', '.join(map(str, option.choices))}, not {', '.join(wrong)}"
            )
    return value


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
        categories: Sequence[str] | None = None,
        configured: bool | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[Adapter]:
        """List adapters.

        Args:
            search: Matches name, description, slug and groups.
            status: Only adapters with this status.
            groups: Only adapters in any of these groups.
            categories: Only adapters that fetch all of these inventories, such as ``device``.
            configured: Only adapters with connections, or only adapters without.
        """
        return self._list(page=page, size=size, params=self._filters(search, status, groups, categories, configured))

    def iter(
        self,
        *,
        search: str | None = None,
        status: AdapterStatus | None = None,
        groups: Sequence[str] | None = None,
        categories: Sequence[str] | None = None,
        configured: bool | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[Adapter]:
        """Iterate over all adapters, fetching pages as needed. Takes the same filters as :meth:`list`."""
        return self._iter(page_size=page_size, params=self._filters(search, status, groups, categories, configured))

    def get(self, adapter_id: int) -> Adapter:
        return self._get(adapter_id)

    def find(self, slug: str) -> Adapter | None:
        """The adapter with exactly this slug, such as ``active-directory``, or ``None``."""
        return self._find(lambda adapter: adapter.slug == slug, search=slug)

    def options(self, adapter_id: int) -> builtins.list[AdapterOption]:
        """The settings the adapter's connections take: their types, which are required and which are secret."""
        data = self._http.get(f"/adapters/options/{path_segment(adapter_id)}")
        return [AdapterOption.from_api(item) for item in (data if isinstance(data, list) else [])]

    @staticmethod
    def _filters(
        search: str | None,
        status: AdapterStatus | None,
        groups: Sequence[str] | None,
        categories: Sequence[str] | None,
        configured: bool | None,
    ) -> dict[str, Any]:
        if configured is not None and status is not None:
            raise ValueError("Pass status or configured, not both")
        if configured is False:
            status = AdapterStatus.NONE
        return compact(
            search=search or None,
            status=int(status) if status is not None else None,
            # An adapter without connections has the status "none"; every other status means it has some.
            status_lt=int(AdapterStatus.NONE) if configured else None,
            groups=",".join(groups) if groups else None,
            categories=",".join(categories) if categories else None,
        )


class ConnectionsResource(ModelResource[Connection]):
    """The configured connections of adapters."""

    path = "/adapters/connections"
    parse = Connection.from_api

    def list(
        self,
        *,
        adapter_id: int | None = None,
        connector_id: int | None = None,
        search: str | None = None,
        enabled: bool | None = None,
        passing: bool | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[Connection]:
        """List connections. Lists leave the settings out; :meth:`get` returns them.

        Args:
            adapter_id: Only connections of this adapter.
            connector_id: Only connections run by this connector.
            search: Matches the connection name and description, and the adapter and connector names.
            enabled: Only enabled, or only disabled, connections.
            passing: Only connections whose last test passed, or only the ones whose last test failed.
        """
        return self._list(
            page=page, size=size, params=self._filters(adapter_id, connector_id, search, enabled, passing)
        )

    def iter(
        self,
        *,
        adapter_id: int | None = None,
        connector_id: int | None = None,
        search: str | None = None,
        enabled: bool | None = None,
        passing: bool | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[Connection]:
        """Iterate over all connections, fetching pages as needed. Takes the same filters as :meth:`list`."""
        return self._iter(
            page_size=page_size, params=self._filters(adapter_id, connector_id, search, enabled, passing)
        )

    def get(self, connection_id: int) -> Connection:
        """A connection with its settings. Secrets that are set read as :data:`MASK`."""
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

        The settings are checked against the adapter's options first (see :meth:`AdaptersResource.options`):
        unknown settings, values of the wrong type and missing required settings raise ``ValueError`` before
        anything is sent.

        Args:
            adapter_id: The adapter to connect.
            name: A name for the connection.
            options: The adapter's settings by name, such as ``{"host": "dc01", "port": 636}``. Lists may be
                given as lists.
            description: A description for the connection.
            connector_id: The connector that runs the connection; the adapter's first connector when omitted.
            enabled: Whether discoveries use the connection.

        Raises:
            ValueError: A setting is unknown, of the wrong type, or a required one is missing.
        """
        prepared = prepare_options(self._schema(adapter_id), options, creating=True)
        return self._create(
            compact(
                adapter=adapter_id,
                name=name,
                description=description,
                connector=connector_id,
                enabled=enabled,
                option_connections=[{"name": key, "value": value} for key, value in prepared.items()],
            )
        )

    def update(
        self,
        connection_id: int,
        *,
        name: str | None = None,
        description: str | None = None,
        enabled: bool | None = None,
        connector_id: int | None = None,
        options: Mapping[str, Any] | None = None,
    ) -> Connection:
        """Change a connection. Only the arguments given change; the settings not in ``options`` keep their values.

        Changing a host setting, such as ``host`` or ``url``, sends the connection's secrets to that host, so the
        connection's secrets that are set must be given again with it.

        Args:
            connection_id: The connection to change.
            name: A new name.
            description: A new description.
            enabled: Whether discoveries use the connection.
            connector_id: The connector that runs the connection.
            options: Settings to change, by name. ``None`` as a value clears a setting.

        Raises:
            ValueError: A setting is unknown or of the wrong type, or a host changes without the secrets.
        """
        fields = compact(name=name, description=description, enabled=enabled, connector=connector_id)
        if not options:
            if not fields:
                raise ValueError("Nothing to change: give at least one argument to change")
            return self._update(connection_id, fields)
        current = self.get(connection_id)
        prepared = prepare_options(self._schema(current.adapter_id), options, creating=False)
        self._check_hosts(current, prepared)
        # The server's PATCH cannot change settings, and its PUT replaces all of them, so the settings that do
        # not change are sent back as read. A secret is read masked, and the mask keeps it as it is.
        merged = _saved_values(current) | prepared
        return self._replace(current, fields, merged)

    def replace(
        self,
        connection_id: int,
        *,
        name: str,
        options: Mapping[str, Any],
        description: str | None = None,
        enabled: bool = True,
        connector_id: int | None = None,
    ) -> Connection:
        """Replace a connection's settings: the ones not in ``options`` are cleared.

        Give :data:`MASK` as the value of a secret to keep it. Checked as :meth:`create` checks settings.

        Raises:
            ValueError: A setting is unknown, of the wrong type, or a required one is missing.
        """
        current = self.get(connection_id)
        prepared = prepare_options(self._schema(current.adapter_id), options, creating=True)
        self._check_hosts(current, prepared)
        fields = compact(name=name, description=description, enabled=enabled, connector=connector_id)
        cleared = {option.name: None for option in current.options}
        return self._replace(current, fields, cleared | prepared)

    def set_enabled(self, enabled: bool, *, adapter_id: int | None = None, all_connections: bool = False) -> None:
        """Enable or disable every connection of an adapter, or every connection of the installation.

        To enable or disable a single connection, use :meth:`update`.

        Raises:
            ValueError: Neither ``adapter_id`` nor ``all_connections`` was given.
        """
        if adapter_id is None and not all_connections:
            raise ValueError("Pass adapter_id, or all_connections=True to change every connection")
        self._http.post("/adapters/connections-enabled", json=compact(adapter_id=adapter_id, enabled=enabled))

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
        current = self.get(connection_id)
        saved = _saved_values(current)
        unknown = sorted(set(options or {}) - set(saved))
        if unknown:
            known = ", ".join(sorted(saved)) or "none"
            raise ValueError(f"Connection {connection_id} has no setting named {', '.join(unknown)} (it has: {known})")
        # The server replaces every setting with what it is sent, so the unchanged ones are sent back as read.
        # Secrets are read masked, and the server keeps the saved secret when it receives the mask.
        payload = [{"name": name, "value": value} for name, value in {**saved, **(options or {})}.items()]
        path = f"/adapters/test/{path_segment(connection_id)}"
        try:
            data = self._http.post(path, json={"options": payload})
        except BadRequestError as error:
            if not (isinstance(error.body, dict) and "data" in error.body):
                raise
            return ConnectionTest.from_api(error.body, connection_id=connection_id, ok=False)
        return ConnectionTest.from_api(expect_object(data, "a test result"), connection_id=connection_id, ok=True)

    def test_many(
        self,
        connection_ids: Sequence[int] | None = None,
        *,
        adapter_slugs: Sequence[str] | None = None,
        enabled_only: bool = False,
    ) -> ConnectionTestJob:
        """Start testing many connections at once, with their saved settings; the server tests them in the
        background. Follow the job with :meth:`test_job` or :meth:`wait_test_job`.

        Args:
            connection_ids: Exactly these connections.
            adapter_slugs: The connections of these adapters. Cannot be combined with ``connection_ids``.
            enabled_only: Only enabled connections: of ``adapter_slugs`` when given, otherwise all of them.

        Raises:
            ValueError: No connections are selected, or ``connection_ids`` is combined with the other filters.
        """
        if connection_ids and (adapter_slugs or enabled_only):
            raise ValueError("Pass connection_ids, or adapter_slugs and enabled_only, not both")
        if not connection_ids and not adapter_slugs and not enabled_only:
            raise ValueError("Select connections: pass connection_ids, adapter_slugs or enabled_only=True")
        data = expect_object(
            self._http.post(
                "/adapters/connections-test",
                json=compact(
                    connection_ids=[int(item) for item in connection_ids] if connection_ids else None,
                    adapter_slugs=list(adapter_slugs) if adapter_slugs else None,
                    all_enabled=True if enabled_only else None,
                ),
            ),
            "a job",
        )
        job_id = data.get("job_id")
        if not isinstance(job_id, str) or not job_id:
            raise InvalidResponseError("POST /adapters/connections-test did not return a job id")
        return ConnectionTestJob.from_api(job_id, {"status": "processing"})

    def test_job(self, job_id: str) -> ConnectionTestJob:
        """The state of a test of many connections. Jobs are kept for an hour after they finish."""
        data = self._http.get(f"/adapters/connections-test/status/{path_segment(job_id)}")
        return ConnectionTestJob.from_api(job_id, expect_object(data, "a job"))

    def wait_test_job(
        self,
        job_id: str,
        *,
        interval: float = 2.0,
        timeout: float | None = 600.0,
        on_update: Callable[[ConnectionTestJob], None] | None = None,
    ) -> ConnectionTestJob:
        """Wait for a test of many connections to finish, and return it.

        Raises:
            WaitTimeoutError: Not finished within ``timeout`` seconds.
        """
        return wait_until(
            lambda: self.test_job(job_id),
            lambda job: job.is_finished,
            interval=interval,
            timeout=timeout,
            on_update=on_update,
            what=f"Connection test {job_id}",
        )

    def _schema(self, adapter_id: int) -> builtins.list[AdapterOption]:
        data = self._http.get(f"/adapters/options/{path_segment(adapter_id)}")
        return [AdapterOption.from_api(item) for item in (data if isinstance(data, list) else [])]

    @staticmethod
    def _check_hosts(current: Connection, prepared: Mapping[str, Any]) -> None:
        saved = {option.name: option for option in current.options}
        moved = [
            name
            for name, value in prepared.items()
            if is_host_option(name) and name in saved and value != saved[name].value
        ]
        if not moved:
            return
        secrets = [
            option.name
            for option in current.options
            if option.sensitive and option.value not in (None, "") and prepared.get(option.name) in (None, MASK)
        ]
        if secrets:
            raise ValueError(
                f"Changing {', '.join(moved)} sends the connection's secrets to a new host: give "
                f"{', '.join(secrets)} again with it"
            )

    def _replace(self, current: Connection, fields: Mapping[str, Any], options: Mapping[str, Any]) -> Connection:
        payload = {
            "adapter": current.adapter_id,
            "name": current.name,
            "description": current.description,
            "enabled": current.enabled,
            "connector": current.connector_id,
            **fields,
            "option_connections": [{"name": name, "value": value} for name, value in options.items()],
        }
        data = self._http.put(self._detail_path(current.id), json=payload)
        return self.parse(expect_object(data, "a record"))

    @staticmethod
    def _filters(
        adapter_id: int | None,
        connector_id: int | None,
        search: str | None,
        enabled: bool | None,
        passing: bool | None,
    ) -> dict[str, Any]:
        return compact(
            adapter=adapter_id,
            connector=connector_id,
            search=search or None,
            enabled=bool_param(enabled),
            status=bool_param(passing),
        )


class ConnectorsResource(ModelResource[Connector]):
    """Connectors: the services that run adapters and fetch their data.

    Every installation has its own connector, which cannot be deleted; more can be added near the sources.
    """

    path = "/connectors/connectors"
    parse = Connector.from_api

    def list(self, *, search: str | None = None, page: int = 1, size: int = DEFAULT_PAGE_SIZE) -> Page[Connector]:
        """List connectors, the ones with the most connections first.

        Args:
            search: Matches the name and the URL.
        """
        return self._list(page=page, size=size, params=compact(search=search or None))

    def iter(self, *, search: str | None = None, page_size: int = MAX_PAGE_SIZE) -> Iterator[Connector]:
        return self._iter(page_size=page_size, params=compact(search=search or None))

    def get(self, connector_id: int) -> Connector:
        return self._get(connector_id)

    def create(
        self,
        *,
        name: str,
        url: str,
        token: str,
        https_proxy: str | None = None,
        https_proxy_username: str | None = None,
        https_proxy_password: str | None = None,
    ) -> Connector:
        """Add a connector.

        Args:
            name: A name for the connector.
            url: The address the connector serves on.
            token: The token the connector was set up with.
            https_proxy: The URL of a proxy to reach the connector through.
            https_proxy_username: The proxy's user name.
            https_proxy_password: The proxy's password.
        """
        return self._create(
            compact(
                name=name,
                url=url,
                token=token,
                https_proxy=https_proxy,
                https_proxy_username=https_proxy_username,
                https_proxy_password=https_proxy_password,
            )
        )

    def update(
        self,
        connector_id: int,
        *,
        name: str | None = None,
        url: str | None = None,
        token: str | None = None,
        https_proxy: str | Unset | None = UNSET,
        https_proxy_username: str | Unset | None = UNSET,
        https_proxy_password: str | Unset | None = UNSET,
    ) -> Connector:
        """Change a connector. Only the arguments given change; ``None`` removes a proxy setting."""
        payload = compact(name=name, url=url, token=token) | changes(
            https_proxy=https_proxy,
            https_proxy_username=https_proxy_username,
            https_proxy_password=https_proxy_password,
        )
        if not payload:
            raise ValueError("Nothing to change: give at least one argument to change")
        return self._update(connector_id, payload)

    def delete(self, connector_id: int) -> None:
        """Delete a connector. The installation's own connector cannot be deleted."""
        self._delete(connector_id)

    def test(self, connector_id: int) -> Any:
        """Check that the connector answers; records the result as its ``last_check``.

        Returns:
            What the connector answered.

        Raises:
            BadRequestError: The connector could not be reached, or refused the token.
        """
        return self._http.post(f"/connectors/test/{path_segment(connector_id)}")
