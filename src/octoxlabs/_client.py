from __future__ import annotations

import os
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from types import TracebackType
from typing import Any, Final, Self

import requests

from octoxlabs._http import API_PREFIX, DEFAULT_MAX_RETRIES, DEFAULT_TIMEOUT, HTTPClient, Timeout
from octoxlabs.exceptions import ConfigurationError
from octoxlabs.models import CurrentUser
from octoxlabs.resources import (
    ActivitiesResource,
    AdaptersResource,
    AdvancedConfigurationResource,
    AvmResource,
    CaseLabelsResource,
    CaseRulesResource,
    CasesResource,
    ChartsResource,
    CompaniesResource,
    CompanyAdminsResource,
    ConnectionsResource,
    ConnectorsResource,
    DashboardsResource,
    DeviceRelationsResource,
    DiscoveriesResource,
    DiscoverySchedulesResource,
    DomainsResource,
    ExportImportResource,
    GroupsResource,
    InventoryNamespace,
    LdapConfigurationResource,
    LicenseResource,
    MergeRecommendationsResource,
    NotesResource,
    OwnerAssignmentsResource,
    OwnerRulesResource,
    OwnerSourcesResource,
    PermissionsResource,
    QueriesResource,
    QueryFoldersResource,
    ReportSchedulesResource,
    ReportsResource,
    SmtpResource,
    SyslogResource,
    SystemResource,
    TagsResource,
    TeamsResource,
    UsersResource,
    WidgetsResource,
)
from octoxlabs.resources._base import expect_object
from octoxlabs.token_cache import TokenCache

__all__ = ["ENV_TOKEN", "ENV_URL", "ENV_VERIFY_SSL", "OctoxLabs"]

ENV_URL: Final = "OCTOXLABS_URL"
ENV_TOKEN: Final = "OCTOXLABS_TOKEN"  # noqa: S105 - a variable name, not a secret
ENV_VERIFY_SSL: Final = "OCTOXLABS_VERIFY_SSL"

_TRUE: Final = frozenset({"1", "true", "yes", "on"})
_FALSE: Final = frozenset({"0", "false", "no", "off"})


def _api_path(path: str) -> str:
    if not path.strip():
        raise ValueError("path must name an endpoint, such as /discoveries/last")
    return path if path.startswith("/") else f"/{path}"


def _parse_bool(name: str, value: str) -> bool:
    normalized = value.strip().lower()
    if normalized in _TRUE:
        return True
    if normalized in _FALSE:
        return False
    raise ConfigurationError(f"{name} must be true or false, got {value!r}")


class OctoxLabs:
    """Client for the Octox Labs API.

    Creating a client does not contact the server; the first request does.

    Args:
        url: The address of the Octox Labs instance, the same one opened in the browser, such as
            ``https://octox.example.com``. The API's ``/api`` prefix is added when missing.
        token: An API token, generated under Account Settings → My API Token.
        verify: Whether to verify the server's TLS certificate, or the path of the CA bundle to verify it with.
            Passing ``False`` also silences urllib3's ``InsecureRequestWarning``, since it is an explicit choice.
        timeout: Seconds to wait for the server: one number, or a ``(connect, read)`` pair.
        proxy: The URL of an HTTP(S) proxy. The standard ``HTTPS_PROXY`` variables are honored without it.
        max_retries: How many times a ``GET`` is retried after a connection failure or a 502/503/504.
        user_agent: A product token, such as ``my-tool/1.2``, sent ahead of the SDK's own ``User-Agent``.
        token_cache: Where to keep access tokens between processes; see :mod:`octoxlabs.token_cache`. The server
            rate-limits token exchanges, so programs that start often, such as command-line tools, should pass one.
        api_prefix: The path the API is served under, ``/api`` behind the web server of an installation. Pass
            ``""`` to talk to a server that serves the API at its root, such as the backend's development server at
            ``http://localhost:8000``.

    The client holds a connection pool; close it with :meth:`close`, or use it as a context manager::

        with OctoxLabs.from_env() as octox:
            octox.ping()

    Attributes:
        inventory: The asset inventories: ``octox.inventory.devices.search("OS.Type = windows")``.
        adapters: The integrations assets are fetched from.
        connections: The configured connections of adapters.
        connectors: The services that run adapters and fetch their data.
        discoveries: Discovery runs.
        queries: Saved queries.
        query_folders: Folders of saved queries.
        tags: Tags of inventory records.
        notes: Notes of inventory records.
        device_relations: Devices that discoveries merge into one.
        merge_recommendations: Devices that may be one device, as discoveries suggest them.
        dashboards: Dashboards.
        charts: Charts of dashboards: create, change and delete them.
        widgets: Widgets of dashboards: create, change and delete them, and see the options of each type.
        users: User accounts of the platform.
        groups: User groups.
        permissions: Permissions that can be granted to groups.
        companies: Tenants of a multi-tenant installation.
        domains: Domain names of the tenants.
        company_admins: The root company users who administer each tenant.
        system: The server's version and load, and its Elasticsearch cluster's state.
        license: The installation's license.
        discovery_schedules: When full discoveries run on their own.
        advanced_configuration: Retention, merge recommendations, sign-in rules and other switches.
        ldap_configuration: Sign-in with directory passwords; read-only.
        smtp: The mail server the platform sends through.
        syslog: The syslog server the platform sends its activity to.
        avm: Octox Labs' vulnerability management service, which enriches the vulnerability inventory.
        owner_sources: The fields of each inventory that records' owners are copied from.
        owner_rules: Owners given to the records saved queries match.
        owner_assignments: Owners picked by hand for single records.
        export_import: Export records of a kind as a JSON file, and import such a file.
        cases: Cases: work on device and vulnerability records, with their items, comments and history.
        case_labels: Labels put on cases.
        case_rules: Rules that open cases for a saved query after every discovery.
        teams: Teams cases are assigned to.
        reports: Reports made from queries or dashboards: create, wait for and download them.
        report_schedules: Schedules that make a report again.
    """

    def __init__(
        self,
        url: str,
        token: str,
        *,
        verify: bool | str = True,
        timeout: Timeout = DEFAULT_TIMEOUT,
        proxy: str | None = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        user_agent: str | None = None,
        token_cache: TokenCache | None = None,
        api_prefix: str = API_PREFIX,
    ) -> None:
        self._http = HTTPClient(
            url=url,
            token=token,
            verify=verify,
            timeout=timeout,
            proxy=proxy,
            max_retries=max_retries,
            user_agent=user_agent,
            token_cache=token_cache,
            api_prefix=api_prefix,
        )
        self.inventory = InventoryNamespace(self._http)
        self.adapters = AdaptersResource(self._http)
        self.connections = ConnectionsResource(self._http)
        self.connectors = ConnectorsResource(self._http)
        self.discoveries = DiscoveriesResource(self._http)
        self.activities = ActivitiesResource(self._http)
        self.queries = QueriesResource(self._http)
        self.query_folders = QueryFoldersResource(self._http)
        self.tags = TagsResource(self._http)
        self.notes = NotesResource(self._http)
        self.device_relations = DeviceRelationsResource(self._http)
        self.merge_recommendations = MergeRecommendationsResource(self._http)
        self.dashboards = DashboardsResource(self._http)
        self.charts = ChartsResource(self._http)
        self.widgets = WidgetsResource(self._http)
        self.users = UsersResource(self._http)
        self.groups = GroupsResource(self._http)
        self.permissions = PermissionsResource(self._http)
        self.companies = CompaniesResource(self._http)
        self.domains = DomainsResource(self._http)
        self.company_admins = CompanyAdminsResource(self._http)
        self.system = SystemResource(self._http)
        self.license = LicenseResource(self._http)
        self.discovery_schedules = DiscoverySchedulesResource(self._http)
        self.advanced_configuration = AdvancedConfigurationResource(self._http)
        self.ldap_configuration = LdapConfigurationResource(self._http)
        self.smtp = SmtpResource(self._http)
        self.syslog = SyslogResource(self._http)
        self.avm = AvmResource(self._http)
        self.owner_sources = OwnerSourcesResource(self._http)
        self.owner_rules = OwnerRulesResource(self._http)
        self.owner_assignments = OwnerAssignmentsResource(self._http)
        self.export_import = ExportImportResource(self._http)
        self.cases = CasesResource(self._http)
        self.case_labels = CaseLabelsResource(self._http)
        self.case_rules = CaseRulesResource(self._http)
        self.teams = TeamsResource(self._http)
        self.reports = ReportsResource(self._http)
        self.report_schedules = ReportSchedulesResource(self._http)

    @classmethod
    def from_env(
        cls,
        *,
        timeout: Timeout = DEFAULT_TIMEOUT,
        proxy: str | None = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        user_agent: str | None = None,
        token_cache: TokenCache | None = None,
        api_prefix: str = API_PREFIX,
        environ: Mapping[str, str] | None = None,
    ) -> Self:
        """Create a client from environment variables.

        ``OCTOXLABS_URL`` and ``OCTOXLABS_TOKEN`` are required. ``OCTOXLABS_VERIFY_SSL`` is optional and defaults
        to ``true``; set it to ``false`` to skip TLS verification.

        Args:
            environ: The variables to read instead of :data:`os.environ`.

        Raises:
            ConfigurationError: A required variable is missing or a value is invalid.
        """
        env = os.environ if environ is None else environ
        missing = [name for name in (ENV_URL, ENV_TOKEN) if not env.get(name)]
        if missing:
            raise ConfigurationError(f"Missing environment variable(s): {', '.join(missing)}")
        verify_ssl = env.get(ENV_VERIFY_SSL, "")
        return cls(
            url=env[ENV_URL],
            token=env[ENV_TOKEN],
            verify=_parse_bool(ENV_VERIFY_SSL, verify_ssl) if verify_ssl.strip() else True,
            timeout=timeout,
            proxy=proxy,
            max_retries=max_retries,
            user_agent=user_agent,
            token_cache=token_cache,
            api_prefix=api_prefix,
        )

    @property
    def base_url(self) -> str:
        """The base URL of the API, with its ``/api`` prefix unless the client was given another one."""
        return self._http.base_url

    def request(self, method: str, path: str, *, params: Mapping[str, Any] | None = None, json: Any = None) -> Any:
        """Send a request to any endpoint, for the ones the SDK does not cover yet.

        Authentication, renewing the access token and turning failures into exceptions work as for every other
        call.

        Args:
            method: The HTTP method, such as ``GET``.
            path: The endpoint below the API's base URL, such as ``/discoveries/last``.
            params: Query parameters; the ones whose value is ``None`` are left out.
            json: The JSON request body.

        Returns:
            The decoded JSON body, or ``None`` when the response has no body.

        Raises:
            InvalidResponseError: The response is not JSON; use :meth:`stream` for files.
        """
        return self._http.request(method.upper(), _api_path(path), params=dict(params or {}), json=json)

    @contextmanager
    def stream(
        self, method: str, path: str, *, params: Mapping[str, Any] | None = None, json: Any = None
    ) -> Iterator[requests.Response]:
        """Send a request to any endpoint and yield its response unread, to read a file or a large body in chunks.

        Failures raise as for :meth:`request`; the response is closed when the block ends::

            with octox.stream("POST", "/export-import/export", json={"export_type": "queries"}) as response:
                for chunk in response.iter_content(65536):
                    ...
        """
        with self._http.stream(method.upper(), _api_path(path), params=dict(params or {}), json=json) as response:
            yield response

    def ping(self) -> bool:
        """Check that the API is reachable and the token is accepted.

        Returns:
            ``True`` when the server answers the ping.

        Raises:
            AuthenticationError: The token was refused.
            APIConnectionError: The server could not be reached.
        """
        data = self._http.get("/api/ping")
        return isinstance(data, dict) and data.get("pong") == "ok"

    def me(self) -> CurrentUser:
        """The user the API token belongs to, with the role, groups and permissions the token acts with."""
        return CurrentUser.from_api(expect_object(self._http.get("/api/me"), "the current user"))

    def close(self) -> None:
        """Close the client's connection pool."""
        self._http.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, exc_type: type[BaseException] | None, exc: BaseException | None, traceback: TracebackType | None
    ) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"{type(self).__name__}(url={self.base_url!r})"
