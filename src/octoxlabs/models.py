"""Typed records returned by the SDK.

Every model keeps the JSON object the API returned in ``raw``, so fields the SDK does not model yet stay
reachable, and so the record can be serialized exactly as the server sent it.

Inventory records (devices, users, applications, ...) are not modelled: their fields depend on the adapters and
the field map of each installation, so they are returned as plain dictionaries.
"""

from __future__ import annotations

import dataclasses
import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from enum import IntEnum, StrEnum
from typing import Any, Self

__all__ = [
    "Activity",
    "ActivityLevel",
    "ActivityVerb",
    "Adapter",
    "AdapterOption",
    "AdapterStatus",
    "AssetOwner",
    "AvmConfiguration",
    "Case",
    "CaseComment",
    "CaseCreation",
    "CaseHistoryEntry",
    "CaseItem",
    "CaseJob",
    "CaseLabel",
    "CasePriority",
    "CaseRule",
    "CaseStatus",
    "CaseTargets",
    "ChartRow",
    "Company",
    "CompanyAdmin",
    "Connection",
    "ConnectionOption",
    "ConnectionTest",
    "ConnectionTestJob",
    "Connector",
    "CurrentUser",
    "Dashboard",
    "DashboardData",
    "DeviceRelation",
    "Discovery",
    "DiscoveryConnection",
    "DiscoveryConnectionStatus",
    "DiscoverySchedule",
    "DiscoveryStatus",
    "DiscoveryStep",
    "DiscoveryStepStatus",
    "Domain",
    "FieldInfo",
    "Group",
    "ImportJob",
    "Inventory",
    "LdapConfiguration",
    "License",
    "MergeRecommendation",
    "NamedRef",
    "Note",
    "OwnerAssignment",
    "OwnerRule",
    "OwnerSource",
    "Permission",
    "Query",
    "QueryFolder",
    "QueryFolderDeletion",
    "Report",
    "ReportItem",
    "ReportSchedule",
    "ReportStatus",
    "SmtpConfiguration",
    "SyslogConfiguration",
    "SystemInfo",
    "SystemLog",
    "Tag",
    "Team",
    "User",
    "WidgetOption",
]

JSON = dict[str, Any]


class _OpenIntEnum(IntEnum):
    """An ``IntEnum`` that accepts values it does not know, so a newer server never breaks parsing."""

    @classmethod
    def _missing_(cls, value: object) -> Self | None:
        if not isinstance(value, int):
            return None
        member = int.__new__(cls, value)
        member._name_ = f"UNKNOWN_{value}"
        member._value_ = value
        return member


class _OpenStrEnum(StrEnum):
    """A ``StrEnum`` that accepts values it does not know, so a newer server never breaks parsing."""

    @classmethod
    def _missing_(cls, value: object) -> Self | None:
        if not isinstance(value, str):
            return None
        member = str.__new__(cls, value)
        member._name_ = f"UNKNOWN_{value.upper()}"
        member._value_ = value
        return member


class AdapterStatus(_OpenIntEnum):
    """Health of an adapter's connections after the last discovery."""

    DONE = 1
    WARNING = 2
    ERROR = 3
    NONE = 4


class DiscoveryStatus(_OpenIntEnum):
    RUNNING = 1
    DONE = 2
    ERROR = 3
    PENDING = 4


class DiscoveryConnectionStatus(_OpenIntEnum):
    """How a connection fared at fetching one inventory in a discovery."""

    IN_PROGRESS = 1
    SUCCESS = 2
    ERROR = 3
    QUEUED = 4


class DiscoveryStepStatus(_OpenIntEnum):
    """How far one of a discovery's operations is."""

    IN_PROGRESS = 1
    DONE = 2
    ERROR = 3
    QUEUED = 4


class Inventory(StrEnum):
    """An asset inventory. The values are the names the platform uses for saved query types."""

    DEVICE = "device"
    USER = "user"
    APPLICATION = "application"
    VULNERABILITY = "vulnerability"
    CERTIFICATE = "certificate"
    SERVICE = "service"
    SOURCE_CODE = "source_code"
    AI = "ai"
    DOMAIN = "domain"
    LICENSE = "license"
    POLICY = "policy"
    WEBAPP = "webapp"
    DATA = "data"
    CRYPTOGRAPHY = "cryptography"
    PRODUCT = "product"

    @property
    def query_type(self) -> int:
        """The number the API uses for this inventory in saved queries."""
        return _QUERY_TYPES[self]

    @classmethod
    def from_query_type(cls, query_type: int) -> Inventory | None:
        return _INVENTORIES_BY_QUERY_TYPE.get(query_type)

    @property
    def report_name(self) -> str:
        """The name reports use for this inventory, such as ``devices``."""
        return _REPORT_NAMES[self]

    @classmethod
    def from_report_name(cls, name: Any) -> Inventory | None:
        return _INVENTORIES_BY_REPORT_NAME.get(name) if isinstance(name, str) else None


_QUERY_TYPES: dict[Inventory, int] = {inventory: number for number, inventory in enumerate(Inventory, start=1)}
_REPORT_NAMES: dict[Inventory, str] = {
    inventory: {Inventory.POLICY: "policies", Inventory.CRYPTOGRAPHY: "cryptographies"}.get(
        inventory, f"{inventory.value}s"
    )
    for inventory in Inventory
}
_INVENTORIES_BY_REPORT_NAME: dict[str, Inventory] = {name: inventory for inventory, name in _REPORT_NAMES.items()}
_INVENTORIES_BY_QUERY_TYPE: dict[int, Inventory] = {number: inventory for inventory, number in _QUERY_TYPES.items()}


def _datetime(value: Any) -> datetime | None:
    """Parse the API's ISO 8601 timestamps; ``None`` for a missing or unparseable value."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def _str_list(value: Any) -> list[str]:
    return [str(item) for item in value] if isinstance(value, list) else []


def _int_list(value: Any) -> list[int]:
    return [int(item) for item in value] if isinstance(value, list) else []


@dataclass(frozen=True, slots=True, kw_only=True)
class NamedRef:
    """A reference to another record by id and name, such as a user's group."""

    id: int
    name: str

    @classmethod
    def list_from_api(cls, value: Any) -> list[NamedRef]:
        if not isinstance(value, list):
            return []
        return [cls(id=item["id"], name=item.get("name", "")) for item in value if isinstance(item, dict)]


@dataclass(frozen=True, slots=True, kw_only=True)
class Adapter:
    id: int
    name: str
    slug: str
    description: str
    groups: list[str]
    categories: list[str]
    beta: bool
    status: AdapterStatus
    connection_count: int | None
    mappings: dict[str, list[str]] = field(default_factory=dict)
    """The fields the adapter fills, by inventory, such as ``{"device": ["IpAddresses", "OS.Type"]}``."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    def fills(self, field_name: str, inventory: str | None = None) -> bool:
        """Whether the adapter fills ``field_name``, such as ``OS.Type``, in ``inventory`` or in any inventory.

        A field counts as filled when the adapter maps it, a field it belongs to (``WindowsFeatures`` fills
        ``WindowsFeatures.Name``), or a field within it (``OS.Type`` fills ``OS``). Names are compared without regard
        to case.
        """
        wanted = field_name.casefold()
        return any(
            _related_fields(wanted, name.casefold())
            for kind, names in self.mappings.items()
            if inventory is None or kind.casefold() == inventory.casefold()
            for name in names
        )

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        mappings = data.get("mappings")
        return cls(
            id=data["id"],
            name=data["name"],
            slug=data["slug"],
            description=data.get("description") or "",
            groups=_str_list(data.get("groups")),
            categories=_str_list(data.get("categories")),
            beta=bool(data.get("beta")),
            status=AdapterStatus(data.get("status", AdapterStatus.NONE)),
            connection_count=data.get("connection_count"),
            mappings={str(kind): _str_list(names) for kind, names in mappings.items()}
            if isinstance(mappings, dict)
            else {},
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class AdapterOption:
    """A setting an adapter's connections take, such as its host or API key."""

    name: str
    label: str
    type: str
    """``char``, ``int``, ``bool`` or ``list``; ``file`` for a file's content and ``text`` for long text, both
    stored as text."""
    required: bool
    sensitive: bool
    """Whether the value is a secret: the server stores it encrypted and returns it masked."""
    advanced: bool
    default: Any
    choices: list[Any] | None
    """The values the setting accepts, when it accepts only some."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @property
    def value_type(self) -> str:
        """The type of the stored value: ``file`` and ``text`` settings are ``char``."""
        return "char" if self.type in ("file", "text") else self.type

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        choices = data.get("select_options")
        return cls(
            name=data["name"],
            label=data.get("label") or data["name"],
            type=str(data.get("input_type") or "char"),
            required=data.get("rules") == "required",
            sensitive=bool(data.get("is_sensitive")),
            advanced=bool(data.get("advanced")),
            default=data.get("default"),
            choices=list(choices) if isinstance(choices, list) and choices else None,
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectionOption:
    """The value of one setting of a connection."""

    name: str
    value: Any
    """The value, typed; ``"**********"`` for a secret that is set, ``None`` when unset."""
    sensitive: bool
    type: str | None
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            name=data["name"],
            value=data.get("typed_value"),
            sensitive=bool(data.get("is_sensitive")),
            type=data.get("option_type"),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Connection:
    """A configured connection of an adapter."""

    id: int
    name: str
    description: str
    adapter_id: int
    adapter_name: str | None
    adapter_slug: str | None
    connector_id: int | None
    connector_name: str | None
    enabled: bool
    status: bool | None
    """Whether the last connection test passed."""
    created_at: datetime | None
    options: list[ConnectionOption] = field(default_factory=list)
    """The connection's settings; empty in lists, which leave them out."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        options = data.get("option_connections")
        return cls(
            id=data["id"],
            name=data["name"],
            description=data.get("description") or "",
            options=[
                ConnectionOption.from_api(item)
                for item in (options if isinstance(options, list) else [])
                if isinstance(item, dict) and item.get("name")
            ],
            adapter_id=data["adapter"],
            adapter_name=data.get("adapter_name"),
            adapter_slug=data.get("adapter_slug"),
            connector_id=data.get("connector"),
            connector_name=data.get("connector_name"),
            enabled=bool(data.get("enabled")),
            status=data.get("status"),
            created_at=_datetime(data.get("created_at")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectionTest:
    """The result of testing a connection: whether its adapter could reach the source with its settings."""

    connection_id: int
    ok: bool
    status_code: int | None
    """The HTTP status the source answered with; ``None`` when the test did not get that far."""
    message: str | None
    """The reason the test failed, when the server gave one as text."""
    data: Any
    """What the connector reported, as the API returned it."""
    connection_name: str | None = None
    adapter_name: str | None = None
    error: str | None = None
    """Why a test of many connections could not test this one: ``timeout``, ``not_found``, ``unreachable``,
    ``invalid_token`` or ``exception``. ``None`` when the test ran, whatever its result."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_job_result(cls, data: JSON) -> Self:
        """One result of a test of many connections."""
        detail = data.get("detail")
        status = data.get("status_code")
        error = data.get("error")
        return cls(
            connection_id=int(data.get("connection_id") or 0),
            ok=bool(data.get("ok")),
            status_code=status if isinstance(status, int) else None,
            message=detail if isinstance(detail, str) and detail else None,
            data=detail,
            connection_name=data.get("connection_name"),
            adapter_name=data.get("adapter_name"),
            error=error if isinstance(error, str) and error else None,
            raw=data,
        )

    @classmethod
    def from_api(cls, data: JSON, *, connection_id: int, ok: bool) -> Self:
        result = data.get("data")
        status = data.get("status")
        if status is None and isinstance(result, dict):
            # When the source cannot be reached, the server nests the status in "data".
            status = result.get("status")
        message = result.get("detail") if isinstance(result, dict) else result
        return cls(
            connection_id=connection_id,
            ok=ok,
            status_code=status if isinstance(status, int) else None,
            message=message if isinstance(message, str) and message else None,
            data=result,
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class ConnectionTestJob:
    """A test of many connections, which the server runs in the background."""

    id: str
    status: str
    """``processing``, ``completed`` or ``failed``."""
    total: int
    processed: int
    successful: int
    failed: int
    results: list[ConnectionTest]
    """The connections tested so far."""
    error: str | None
    """Why the job itself failed, when it did."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @property
    def is_finished(self) -> bool:
        return self.status != "processing"

    @classmethod
    def from_api(cls, job_id: str, data: JSON) -> Self:
        results = data.get("results")
        return cls(
            id=str(data.get("job_id") or job_id),
            status=str(data.get("status") or "processing"),
            total=int(data.get("total") or 0),
            processed=int(data.get("processed") or 0),
            successful=int(data.get("successful") or 0),
            failed=int(data.get("failed") or 0),
            results=[
                ConnectionTest.from_job_result(item)
                for item in (results if isinstance(results, list) else [])
                if isinstance(item, dict)
            ],
            error=data.get("error") or None,
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Connector:
    """A connector: the service that runs adapters and fetches their data, on the server or near the sources."""

    id: int
    name: str
    url: str
    token: str | None
    """The connector's token, masked by servers that mask it; never needed to use the connector."""
    https_proxy: str | None
    https_proxy_username: str | None
    has_proxy_password: bool
    constant: bool
    """Whether this is the installation's own connector, which cannot be deleted."""
    connection_count: int
    last_check: bool | None
    """Whether the last test reached the connector; ``None`` when it was never tested."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            name=data["name"],
            url=data.get("url") or "",
            token=data.get("token") or None,
            https_proxy=data.get("https_proxy") or None,
            https_proxy_username=data.get("https_proxy_username") or None,
            has_proxy_password=bool(data.get("https_proxy_password")),
            constant=bool(data.get("is_constant")),
            connection_count=int(data.get("connection_count") or 0),
            last_check=data.get("last_check"),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Discovery:
    """A discovery run: fetching data from the adapters and building the inventories from it."""

    id: int
    status: DiscoveryStatus
    progress: float
    description: str
    created_at: datetime | None
    started_at: datetime | None
    ended_at: datetime | None
    is_adapterized: bool
    """Whether the run fetched only selected connections."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @property
    def is_finished(self) -> bool:
        """Whether the run has ended, successfully or not: it is neither pending nor running."""
        return self.status not in (DiscoveryStatus.PENDING, DiscoveryStatus.RUNNING)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            status=DiscoveryStatus(data["status"]),
            progress=float(data.get("progress") or 0),
            description=data.get("description") or "",
            created_at=_datetime(data.get("create_time")),
            started_at=_datetime(data.get("start_time")),
            ended_at=_datetime(data.get("end_time")),
            is_adapterized=bool(data.get("is_adapterized")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class DiscoveryConnection:
    """One connection fetching one inventory in a discovery: a row of the discovery's connections."""

    id: int
    discovery_id: int
    connection_id: int
    connection_name: str
    adapter_slug: str
    inventory: str
    """The inventory fetched, such as ``device``."""
    status: DiscoveryConnectionStatus
    started_at: datetime | None
    ended_at: datetime | None
    duration: timedelta | None
    queue_duration: timedelta | None
    """How long the connection waited in the queue before it started."""
    last_log: str | None
    """The last error the connection logged. A connection can succeed and still log one, when some of its targets
    failed."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @property
    def has_errors(self) -> bool:
        """Whether the connection failed, or succeeded with an error logged."""
        return self.status is DiscoveryConnectionStatus.ERROR or bool(self.last_log)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            discovery_id=data["discovery_id"],
            connection_id=data["connection_id"],
            connection_name=str(data.get("connection_name") or ""),
            adapter_slug=str(data.get("adapter_slug") or ""),
            inventory=str(data.get("inventory") or ""),
            status=DiscoveryConnectionStatus(data["status"]),
            started_at=_datetime(data.get("start_time")),
            ended_at=_datetime(data.get("end_time")),
            duration=_duration(data.get("duration")),
            queue_duration=_duration(data.get("queue_duration")),
            last_log=(data.get("last_log") or "").strip() or None,
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class DiscoveryStep:
    """One of the operations that build the inventories once a discovery's connections are fetched."""

    id: int
    discovery_id: int
    name: str
    """The operation, such as ``run_case_rules``. A discovery runs some operations several times."""
    status: DiscoveryStepStatus
    started_at: datetime | None
    ended_at: datetime | None
    duration: timedelta | None
    queue_duration: timedelta | None
    """How long the step waited in the queue before it started."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            discovery_id=data["discovery_id"],
            name=str(data.get("step") or ""),
            status=DiscoveryStepStatus(data["status"]),
            started_at=_datetime(data.get("start_time")),
            ended_at=_datetime(data.get("end_time")),
            duration=_duration(data.get("duration")),
            queue_duration=_duration(data.get("queue_duration")),
            raw=data,
        )


def _related_fields(wanted: str, mapped: str) -> bool:
    """Whether a mapped field is the one wanted, a field it belongs to, or a field within it."""
    return wanted == mapped or wanted.startswith(f"{mapped}.") or mapped.startswith(f"{wanted}.")


_DURATION = re.compile(r"^(?:(?P<days>-?\d+) )?(?P<hours>\d+):(?P<minutes>\d\d):(?P<seconds>\d\d(?:\.\d+)?)$")


def _duration(value: Any) -> timedelta | None:
    """A duration as Django sends it, ``[DD ]HH:MM:SS[.ffffff]``."""
    match = _DURATION.match(value) if isinstance(value, str) else None
    if match is None:
        return None
    return timedelta(
        days=int(match["days"] or 0),
        hours=int(match["hours"]),
        minutes=int(match["minutes"]),
        seconds=float(match["seconds"]),
    )


@dataclass(frozen=True, slots=True, kw_only=True)
class Query:
    """A saved query."""

    id: str
    name: str
    text: str
    description: str
    inventory: Inventory | None
    """The inventory the query runs against; ``None`` for a type this SDK version does not know."""
    is_public: bool
    is_temporary: bool
    count: int | None
    """How many records matched at the last discovery."""
    tag_ids: list[int]
    tag_names: list[str]
    owner: str | None
    """Full name of the user who saved the query. Not returned by create and update."""
    created_at: datetime | None
    updated_at: datetime | None
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        tag_names = data.get("tag_names")
        return cls(
            id=str(data["id"]),
            name=data["name"],
            text=data.get("text") or "",
            description=data.get("description") or "",
            inventory=Inventory.from_query_type(data.get("type", Inventory.DEVICE.query_type)),
            is_public=bool(data.get("is_public")),
            is_temporary=bool(data.get("temporary")),
            count=data.get("count"),
            tag_ids=_int_list(data.get("tag")),
            tag_names=[name.strip() for name in tag_names.split(",") if name.strip()]
            if isinstance(tag_names, str)
            else [],
            owner=data.get("user_full_name"),
            created_at=_datetime(data.get("created_at")),
            updated_at=_datetime(data.get("updated_at")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class QueryFolder:
    """A folder of saved queries."""

    id: str
    name: str
    inventory: Inventory | None
    """The inventory of the queries it holds; ``None`` for one this SDK version does not know."""
    parent_id: str | None
    """The folder it is in; ``None`` at the root."""
    folder_count: int
    """How many folders are directly in it. Zero in what create and rename return."""
    query_count: int
    """How many queries are directly in it, private ones of others included. Zero in what create and rename return."""
    created_by: str | None
    """Full name of the user who created it. Not returned by create and rename."""
    created_at: datetime | None
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=str(data["id"]),
            name=data["name"],
            inventory=Inventory.from_query_type(data.get("type", Inventory.DEVICE.query_type)),
            parent_id=data.get("parent"),
            folder_count=int(data.get("folder_count") or 0),
            query_count=int(data.get("item_count") or 0),
            created_by=data.get("created_by_full_name") or None,
            created_at=_datetime(data.get("created_at")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class QueryFolderDeletion:
    """What goes when a folder of saved queries is deleted."""

    folders: list[JSON]
    """The folders in it, at any depth, each with its ``id`` and ``name``."""
    queries: list[JSON]
    """The queries in it and in those folders, each with its ``id``, ``name`` and ``folder_path``."""
    affected: dict[str, list[JSON]]
    """What uses those queries and stays without them, by kind; kinds with nothing are left out."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        deleted = data.get("deleted") or {}
        return cls(
            folders=list(deleted.get("folders") or []),
            queries=list(deleted.get("queries") or []),
            affected={kind: list(items) for kind, items in (data.get("affected") or {}).items() if items},
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Company:
    """A tenant. Companies are managed from the root company only."""

    id: int
    name: str
    domain: str | None
    """The primary domain. Not returned by create and update."""
    is_active: bool
    is_constant: bool
    """Whether this is the root company, which cannot be deleted."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            name=data["name"],
            domain=data.get("domain"),
            is_active=bool(data.get("is_active")),
            is_constant=bool(data.get("is_constant")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Domain:
    """A domain name a company is served on."""

    id: int
    domain: str
    company_id: int
    company_name: str | None
    is_primary: bool
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            domain=data["domain"],
            company_id=data["tenant"],
            company_name=data.get("tenant_name"),
            is_primary=bool(data.get("is_primary")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class CompanyAdmin:
    """A root company user who administers a company: they switch to it from the root company as its superuser."""

    id: int
    company_id: int
    company_name: str | None
    user_id: int
    """The user in the root company."""
    username: str | None
    company_domain: str | None
    """The company's primary domain."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            company_id=data["company"],
            company_name=data.get("company_name"),
            user_id=data["original_user"],
            username=data.get("username"),
            company_domain=data.get("company_domain") or None,
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class User:
    """A user account of the platform (not a record of the user inventory)."""

    id: int
    username: str
    email: str
    first_name: str
    last_name: str
    role: str | None
    """``admin``, ``auditor`` or ``normal``."""
    is_active: bool
    is_ldap: bool
    groups: list[NamedRef]
    last_login: datetime | None
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            username=data["username"],
            email=data.get("email") or "",
            first_name=data.get("first_name") or "",
            last_name=data.get("last_name") or "",
            role=data.get("role"),
            is_active=bool(data.get("is_active")),
            is_ldap=bool(data.get("is_ldap")),
            groups=NamedRef.list_from_api(data.get("groups")),
            last_login=_datetime(data.get("last_login")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class CurrentUser:
    """The user an API token belongs to. The token acts with this user's role, groups and permissions."""

    id: int
    username: str
    email: str
    first_name: str
    last_name: str
    role: str | None
    """``admin``, ``auditor`` or ``normal``."""
    is_company_admin: bool
    is_ldap: bool
    otp_enabled: bool
    groups: list[NamedRef]
    permissions: list[str]
    """Django permission names, such as ``adapters.change_connection``."""
    adapters: list[str]
    """The adapters whose data the user can see, unless ``all_adapters`` is set."""
    all_adapters: bool
    company_schema: str | None
    """The internal name of the user's company (tenant), as ``public`` for the root company. Not for people."""
    company_name: str | None = None
    """The name of the user's company. ``None`` on a server older than this field."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}".strip()

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            username=data["username"],
            email=data.get("email") or "",
            first_name=data.get("first_name") or "",
            last_name=data.get("last_name") or "",
            role=data.get("role"),
            is_company_admin=bool(data.get("is_company_admin")),
            is_ldap=bool(data.get("is_ldap")),
            otp_enabled=bool(data.get("otp_enabled")),
            groups=NamedRef.list_from_api(data.get("groups")),
            permissions=_str_list(data.get("permissions")),
            adapters=_str_list(data.get("adapters")),
            all_adapters=bool(data.get("all_adapters")),
            company_schema=data.get("company_schema"),
            company_name=data.get("company_name") or None,
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Group:
    """A user group, which grants permissions and adapter access to its members."""

    id: int
    name: str
    user_count: int | None
    is_protected: bool
    """Whether the group is built in and cannot be changed."""
    permission_ids: list[int]
    """Only returned when a single group is fetched, like the fields after it."""
    permissions: list[Permission]
    users: list[NamedRef]
    """The members; ``name`` is the username."""
    adapters: list[NamedRef]
    """The adapters whose records the members see."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        users = data.get("users")
        return cls(
            id=data["id"],
            name=data["name"],
            user_count=data.get("user_count"),
            is_protected=bool(data.get("is_protected")),
            permission_ids=_int_list(data.get("permissions")),
            permissions=[
                Permission.from_api(item) for item in data.get("hr_permissions") or [] if isinstance(item, dict)
            ],
            users=[
                NamedRef(id=item["id"], name=item.get("username", ""))
                for item in (users if isinstance(users, list) else [])
                if isinstance(item, dict)
            ],
            adapters=NamedRef.list_from_api(data.get("adapters")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Permission:
    id: int
    name: str
    codename: str
    app: str
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            name=data["name"],
            codename=data.get("codename") or "",
            app=data.get("app") or "",
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Dashboard:
    id: int
    name: str
    description: str
    is_public: bool
    is_constant: bool
    """Whether the dashboard is built in."""
    groups: list[NamedRef]
    """The groups the dashboard is shared with."""
    created_at: datetime | None
    updated_at: datetime | None
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            name=data["name"],
            description=data.get("description") or "",
            is_public=bool(data.get("is_public")),
            is_constant=bool(data.get("is_constant")),
            groups=NamedRef.list_from_api(data.get("hr_groups")),
            created_at=_datetime(data.get("created_at")),
            updated_at=_datetime(data.get("updated_at")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class DashboardData:
    """A dashboard with the data of its charts and widgets.

    Charts and widgets are the server's JSON objects as they are: their data depends on their type, such as the
    ``rows`` and ``total_count`` of a chart or the ``widget_data`` of a widget.
    """

    dashboard: Dashboard
    charts: list[JSON]
    widgets: list[JSON]
    discovery_id: int | None
    """The discovery the data was saved for; ``None`` for the data of the most recent discovery."""


@dataclass(frozen=True, slots=True, kw_only=True)
class ChartRow:
    """A row of a chart: how many records a saved query matches, under a label."""

    query_id: str
    label: str
    color: str | None = None
    """A CSS color, such as ``#4b7bec``; the server's grey when ``None``."""
    id: int | None = None
    """The row's id in the chart it was read from; ``None`` for a new row."""

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        """A row as a chart's ``rows`` hold it."""
        return cls(query_id=str(data["query"]), label=data["label"], color=data.get("color"), id=data["id"])


@dataclass(frozen=True, slots=True, kw_only=True)
class WidgetOption:
    """An option a type of widget takes."""

    name: str
    label: str
    type: str
    """The type of its value, such as ``query`` (a saved query's id), ``int``, ``bool`` or ``char``."""
    required: bool
    default: Any
    choices: list[Any] | None
    """The values it can have; ``None`` when any value of its type will do."""
    help_text: str | None
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        choices = data.get("select_options")
        return cls(
            name=data["name"],
            label=data.get("label") or data["name"],
            type=str(data.get("type") or ""),
            required=bool(data.get("required")),
            default=data.get("default"),
            choices=list(choices) if isinstance(choices, list) else None,
            help_text=data.get("help_text") or None,
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class FieldInfo:
    """A field of an inventory, as described by the field map of the installation."""

    name: str
    value_type: str
    """The Elasticsearch type of the values, such as ``text``, ``date`` or ``nested``."""
    has_keyword: bool
    """Whether exact-match (keyword) comparisons are available."""


@dataclass(frozen=True, slots=True, kw_only=True)
class Tag:
    """A tag of one inventory's records.

    A record carries a tag when it was attached to the record by id, or when the record matches a saved query
    that has the tag. Inventory records show their tags in the ``Tags`` field.
    """

    id: int
    name: str
    inventory: Inventory | None
    """The inventory whose records the tag is for; ``None`` for a type this SDK version does not know."""
    description: str
    asset_ids: list[str]
    """The ids of the records the tag was attached to, such as hostnames for devices."""
    asset_count: int
    """How many records carry the tag, counted at the last discovery."""
    query_count: int | None
    """How many saved queries give the tag to the records they match."""
    expires_at: datetime | None
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            name=data["tag"],
            inventory=Inventory.from_query_type(data.get("inventory", Inventory.DEVICE.query_type)),
            description=data.get("description") or "",
            asset_ids=_str_list(data.get("asset_ids")),
            asset_count=int(data.get("asset_count") or 0),
            query_count=data.get("query_count"),
            expires_at=_datetime(data.get("expired_date")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Note:
    """The note of one inventory record. A record has one note at most; records show it in the ``Note`` field."""

    id: int
    text: str
    asset_id: str
    """The id of the record, such as a hostname for devices."""
    inventory: Inventory | None
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            text=data.get("note") or "",
            asset_id=str(data["primary_key"]),
            inventory=Inventory.from_query_type(data.get("inventory", Inventory.DEVICE.query_type)),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class AssetOwner:
    """A user or a team that owns records; records show its email in ``Owner`` or ``OwnerGroup``."""

    id: int
    name: str
    """The username of a user, the name of a team."""
    email: str

    @classmethod
    def from_api(cls, data: Any) -> Self | None:
        if not isinstance(data, dict):
            return None
        return cls(
            id=data["id"], name=str(data.get("username") or data.get("name") or ""), email=data.get("email") or ""
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class OwnerSource:
    """The fields of an inventory's records the ``Owner`` and ``OwnerGroup`` fields are copied from on every
    discovery, such as an adapter's ``ManagedBy``."""

    id: int
    inventory: Inventory | None
    owner_field: str
    team_field: str
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            inventory=_inventory(data.get("inventory")),
            owner_field=data.get("owner_field") or "",
            team_field=data.get("owner_group_field") or "",
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class OwnerRule:
    """The records a saved query matches get this owner and team. A query has one rule at most.

    Rules beat the source fields and lose to assignments by hand; when rules overlap, the one higher in the list
    wins.
    """

    id: int
    query_id: str
    query_name: str
    inventory: Inventory | None
    owner: AssetOwner | None
    team: AssetOwner | None
    created_at: datetime | None
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        query = data.get("query")
        query = query if isinstance(query, dict) else {"id": query}
        return cls(
            id=data["id"],
            query_id=str(query.get("id") or ""),
            query_name=query.get("name") or "",
            inventory=_inventory(query.get("type")),
            owner=AssetOwner.from_api(data.get("owner")),
            team=AssetOwner.from_api(data.get("owner_group")),
            created_at=_datetime(data.get("created_at")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class OwnerAssignment:
    """The owner and team of one record, picked by hand. It beats the source fields and the rules."""

    id: int
    inventory: Inventory | None
    asset_id: str
    """The id of the record, such as a hostname for devices."""
    owner: AssetOwner | None
    team: AssetOwner | None
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            inventory=_inventory(data.get("inventory")),
            asset_id=str(data.get("primary_key") or ""),
            owner=AssetOwner.from_api(data.get("owner")),
            team=AssetOwner.from_api(data.get("owner_group")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class ImportJob:
    """An import running in the background, as its status endpoint tells it. The server keeps it for a while only."""

    id: str
    status: str
    """``queued`` until a worker picks it up, then ``processing``, and ``completed`` or ``failed``."""
    phase: str
    """``parsing`` while the file is read, then ``creating``."""
    total: int
    """The records in the file."""
    processed: int
    successful: int
    failed: int
    errors: list[str]
    """Why records, or the whole file, failed; the first 50."""
    progress: float
    """From 0 to 100."""
    started_at: datetime | None
    completed_at: datetime | None
    inactive_users: int | None
    """Users an import of users made with an API token created inactive, so that they cannot sign in until an
    administrator activates them. ``None`` for other imports, and on servers that do not report it."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @property
    def is_finished(self) -> bool:
        return self.status in ("completed", "failed")

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=str(data.get("job_id") or ""),
            status=str(data.get("status") or "processing"),
            phase=str(data.get("phase") or ""),
            total=_int(data.get("total_rows")) or 0,
            processed=_int(data.get("processed_rows")) or 0,
            successful=_int(data.get("successful")) or 0,
            failed=_int(data.get("failed")) or 0,
            errors=[str(error) for error in data.get("errors") or []],
            progress=float(data.get("progress") or 0),
            started_at=_datetime(data.get("started_at")),
            completed_at=_datetime(data.get("completed_at")),
            inactive_users=_int(data.get("inactive_users")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class DeviceRelation:
    """Devices to merge into one: the next discovery shows them as the ``primary`` device.

    A hostname belongs to one relation at most.
    """

    id: int
    primary: str
    """The hostname the merged device keeps."""
    hostnames: list[str]
    """Every hostname of the relation, ``primary`` among them."""
    note: str
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            primary=str(data.get("primary") or ""),
            hostnames=[str(hostname) for hostname in data.get("hostnames") or []],
            note=data.get("note") or "",
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class MergeRecommendation:
    """Devices that share a value, such as an IP address, and may be one device. Discoveries suggest them."""

    id: str
    hostnames: list[str]
    keys: list[str]
    """The values the devices share, such as ``10.0.0.4``."""
    key_types: list[str]
    """What the shared values are, such as ``ip``."""
    is_merged: bool
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=str(data["Id"]),
            hostnames=[str(hostname) for hostname in data.get("hostnames") or []],
            keys=[str(key) for key in data.get("key") or []],
            key_types=[str(kind) for kind in data.get("type") or []],
            is_merged=bool(data.get("is_merged")),
            raw=data,
        )


# -- Settings -------------------------------------------------------------------------------------------------------


def _float(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _int(value: Any) -> int | None:
    return int(value) if isinstance(value, int) and not isinstance(value, bool) else None


def _section(data: JSON, key: str) -> JSON:
    value = data.get(key)
    return value if isinstance(value, dict) else {}


@dataclass(frozen=True, slots=True, kw_only=True)
class SystemInfo:
    """The state of the server and its Elasticsearch cluster. ``raw`` has every figure the server sends."""

    version: str
    hostname: str
    processor: str
    uptime: timedelta | None
    cpu_count: int | None
    cpu_usage: float | None
    """Percent, averaged over the cores."""
    memory_total: str
    """A size as the server words it, such as ``15.43 GB``; like the other sizes."""
    memory_usage: float | None
    """Percent."""
    disk_total: str
    disk_usage: float | None
    """Percent of the disk in use."""
    disk_limit: float | None
    """The percent of disk use at which the platform stops taking in data."""
    elasticsearch_status: str | None
    """``green``, ``yellow`` or ``red``; ``None`` when the cluster could not be reached."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        system, cpu, memory, disk = (_section(data, key) for key in ("system", "cpu", "memory", "disk"))
        uptime = _section(_section(data, "boot"), "uptime")
        health = _section(_section(data, "elasticsearch"), "cluster_health")
        return cls(
            version=str(system.get("version") or ""),
            hostname=str(system.get("name") or ""),
            processor=str(system.get("processor") or ""),
            uptime=timedelta(
                days=uptime.get("days", 0),
                hours=uptime.get("hours", 0),
                minutes=uptime.get("minutes", 0),
                seconds=uptime.get("seconds", 0),
            )
            if uptime
            else None,
            cpu_count=_int(cpu.get("virtual_count")),
            cpu_usage=_float(cpu.get("total_usage")),
            memory_total=str(memory.get("total") or ""),
            memory_usage=_float(memory.get("percentage")),
            disk_total=str(disk.get("total") or ""),
            disk_usage=_float(disk.get("used_percentage")),
            disk_limit=_float(disk.get("limit_percentage")),
            elasticsearch_status=health.get("status") or None,
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class License:
    """The license of the installation: what it allows, and until when."""

    license_type: str | None
    modules: list[str]
    """The parts of the platform the license opens, such as ``devices`` and ``case_management``."""
    starts_at: datetime | None
    ends_at: datetime | None
    remaining_days: int | None
    company_count: int | None
    """How many companies a multi-tenant installation may have."""
    is_active: bool
    raw: JSON = field(default_factory=dict, repr=False, compare=False)
    """The response without the license text and its key, which are kept out of programs' hands."""

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            license_type=data.get("license_type") or None,
            modules=_str_list(data.get("modules")),
            starts_at=_datetime(data.get("start_time")),
            ends_at=_datetime(data.get("end_time")),
            remaining_days=_int(data.get("remaining_days")),
            company_count=_int(data.get("company_count")),
            is_active=bool(data.get("is_active")),
            raw={key: value for key, value in data.items() if key not in ("key", "license", "new_license")},
        )


EVERY_DAY: tuple[int, ...] = tuple(range(7))


@dataclass(frozen=True, slots=True, kw_only=True)
class DiscoverySchedule:
    """When a full discovery runs: at a time of day, or every so many minutes or hours, on some days of the week."""

    id: int
    days: list[int]
    """Days of the week, 0 for Sunday to 6 for Saturday."""
    at: time | None
    """The time of day, in the server's time zone; ``None`` when the schedule runs at an interval."""
    every: timedelta | None
    """The interval; ``None`` when the schedule runs at a time of day."""
    enabled: bool
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        days = str(data.get("days") or "*")
        interval, interval_type = _int(data.get("interval")), data.get("interval_type")
        every = None
        if interval and interval_type in ("hour", "minute"):
            every = timedelta(**{f"{interval_type}s": interval})
        start = data.get("start_time")
        return cls(
            id=data["id"],
            days=list(EVERY_DAY) if days == "*" else [int(day) for day in days.split(",") if day.strip().isdigit()],
            at=time.fromisoformat(start) if isinstance(start, str) and start and every is None else None,
            every=every,
            enabled=bool(data.get("enabled")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class LdapConfiguration:
    """How users sign in with their directory password."""

    id: int
    host: str | None
    """The directory server; ``None`` for users who may not see the LDAP configuration."""
    port: int | None
    domain: str
    authentication_type: str | None
    """``auto``, ``ntlm`` or ``simple``."""
    use_ssl: bool
    has_certificate: bool
    use_upn: bool
    group_check_enabled: bool
    auto_register: bool
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            host=data.get("ip") if "ip" in data else None,
            port=_int(data.get("port")),
            domain=str(data.get("domain") or ""),
            authentication_type=data.get("authentication_type"),
            use_ssl=bool(data.get("use_ssl")),
            has_certificate=bool(data.get("certificate_file")),
            use_upn=bool(data.get("use_upn")),
            group_check_enabled=bool(data.get("group_check_enabled")),
            auto_register=bool(data.get("auto_register")),
            raw=data,
        )


MASKED_PASSWORD = "*" * 10
"""What the server sends in place of a stored password, and takes back as "keep the stored one"."""


@dataclass(frozen=True, slots=True, kw_only=True)
class SmtpConfiguration:
    """The mail server the platform sends notifications and reports through."""

    host: str
    port: int | None
    sender: str
    username: str
    has_password: bool
    use_tls: bool
    last_check_ok: bool
    """Whether the last test mail went out."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            host=str(data.get("smtp_host") or ""),
            port=_int(data.get("smtp_port")),
            sender=str(data.get("smtp_sender") or ""),
            username=str(data.get("smtp_username") or ""),
            has_password=bool(data.get("smtp_password")),
            use_tls=bool(data.get("smtp_use_tls")),
            last_check_ok=bool(data.get("last_check")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class AvmConfiguration:
    """Octox Labs' vulnerability management service, which enriches the vulnerability inventory."""

    enabled: bool
    has_token: bool
    """Whether the token the service is reached with is set; the token itself is never kept here."""
    http_proxy: str
    https_proxy: str
    proxy_username: str
    has_proxy_password: bool
    enrichment_query_id: str | None
    """The saved vulnerability query that picks the records to enrich; every record when it is ``None``."""
    last_check_ok: bool
    """Whether the last test reached the service."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)
    """The server's answer, with the token masked."""

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        token = data.get("avm_token")
        query = data.get("enrichment_filter")
        return cls(
            enabled=bool(data.get("enabled")),
            has_token=bool(token),
            http_proxy=str(data.get("http_proxy") or ""),
            https_proxy=str(data.get("https_proxy") or ""),
            proxy_username=str(data.get("proxy_username") or ""),
            has_proxy_password=bool(data.get("proxy_password")),
            enrichment_query_id=str(query) if query else None,
            last_check_ok=bool(data.get("last_check")),
            raw={**data, "avm_token": MASKED_PASSWORD} if token else data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class SyslogConfiguration:
    """The syslog server the platform sends its activity to."""

    host: str
    """Empty when syslog is off."""
    port: int | None
    protocol: str
    """``udp`` or ``tcp``."""
    send_user_activities: bool
    send_discovery_logs: bool
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            host=str(data.get("host") or ""),
            port=_int(data.get("port")),
            protocol=str(data.get("protocol") or ""),
            send_user_activities=bool(data.get("send_user_activities")),
            send_discovery_logs=bool(data.get("send_discovery_logs")),
            raw=data,
        )


# -- Case management -----------------------------------------------------------------------------------------------


class CaseStatus(_OpenStrEnum):
    """Where a case stands on the board."""

    BACKLOG = "backlog"
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    VERIFICATION = "verification"
    DONE = "done"
    CANCELLED = "cancelled"

    @property
    def is_open(self) -> bool:
        return self not in (CaseStatus.DONE, CaseStatus.CANCELLED)


class CasePriority(_OpenIntEnum):
    LOW = 1
    MEDIUM = 2
    HIGH = 3
    CRITICAL = 4


def _date(value: Any) -> date | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None


def _ref(value: Any) -> NamedRef | None:
    """``{"id", "name"}`` as a reference; ``None`` for anything else."""
    if not isinstance(value, dict) or "id" not in value:
        return None
    return NamedRef(id=value["id"], name=str(value.get("name") or ""))


def _user_ref(value: Any) -> NamedRef | None:
    """A user summary, ``{"id", "username", ...}``, as a reference named by its username."""
    if not isinstance(value, dict) or "id" not in value:
        return None
    return NamedRef(id=value["id"], name=str(value.get("username") or ""))


def _inventory(value: Any) -> Inventory | None:
    return Inventory.from_query_type(value) if isinstance(value, int) else None


@dataclass(frozen=True, slots=True, kw_only=True)
class CaseLabel:
    id: int
    name: str
    color: str
    case_count: int | None
    """The cases the token's user can see that carry the label; only in label lists."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            name=str(data.get("name") or ""),
            color=str(data.get("color") or ""),
            case_count=_int(data.get("case_count")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Case:
    """Tracked work on inventory records: assigned to a user and/or a team, moving through statuses."""

    id: int
    key: str
    """``OCM-<id>``."""
    title: str
    description: str
    """Rich text: a limited set of HTML tags."""
    status: CaseStatus
    priority: CasePriority
    assignee: NamedRef | None
    """``name`` is the username."""
    team: NamedRef | None
    due_date: date | None
    completed_at: datetime | None
    labels: list[CaseLabel]
    resolved_items: int
    total_items: int
    asset_count: int | None
    """Distinct records: a vulnerability case has one item per vulnerability and device, and counts devices."""
    related_cases: list[NamedRef]
    """Only when a single case is fetched; ``name`` is the key."""
    rule: NamedRef | None
    """The case rule that opened the case."""
    external_issue_key: str | None
    external_issue_url: str | None
    created_by: NamedRef | None
    created_at: datetime | None
    updated_at: datetime | None
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        progress = _section(data, "progress")
        issue = _section(data, "external_issue")
        related = data.get("related_cases")
        return cls(
            id=data["id"],
            key=str(data.get("key") or f"OCM-{data['id']}"),
            title=str(data.get("title") or ""),
            description=str(data.get("description") or ""),
            status=CaseStatus(data.get("status") or CaseStatus.BACKLOG),
            priority=CasePriority(data.get("priority") or CasePriority.MEDIUM),
            assignee=_user_ref(data.get("assignee")),
            team=_ref(data.get("team")),
            due_date=_date(data.get("due_date")),
            completed_at=_datetime(data.get("completed_at")),
            labels=[CaseLabel.from_api(item) for item in data.get("labels") or [] if isinstance(item, dict)],
            resolved_items=_int(progress.get("resolved")) or 0,
            total_items=_int(progress.get("total")) or 0,
            asset_count=_int(data.get("asset_count")),
            related_cases=[
                NamedRef(id=item["id"], name=str(item.get("key") or ""))
                for item in (related if isinstance(related, list) else [])
                if isinstance(item, dict)
            ],
            rule=_ref(data.get("rule")),
            external_issue_key=issue.get("key"),
            external_issue_url=issue.get("url"),
            created_by=_user_ref(data.get("user")),
            created_at=_datetime(data.get("created_at")),
            updated_at=_datetime(data.get("updated_at")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class CaseItem:
    """A record a case tracks. A vulnerability case has one item per vulnerability and device."""

    id: int
    inventory: Inventory | None
    primary_key: str
    """The record's id in its inventory: the hostname of a device."""
    display_name: str
    source_inventory: Inventory | None
    source_key: str
    """What brought the record in: the CVE, or a pentest finding's ``PT-`` id, of a vulnerability case."""
    finding_title: str
    is_resolved: bool
    resolved_at: datetime | None
    resolved_by: NamedRef | None
    missing_since: datetime | None
    """When the record left the inventory, if it did."""
    owner: str | None
    owner_group: str | None
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            inventory=_inventory(data.get("inventory")),
            primary_key=str(data.get("primary_key") or ""),
            display_name=str(data.get("display_name") or ""),
            source_inventory=_inventory(data.get("source_inventory")),
            source_key=str(data.get("source_key") or ""),
            finding_title=str(data.get("finding_title") or ""),
            is_resolved=bool(data.get("is_resolved")),
            resolved_at=_datetime(data.get("resolved_at")),
            resolved_by=_user_ref(data.get("resolved_by")),
            missing_since=_datetime(data.get("missing_since")),
            owner=data.get("owner"),
            owner_group=data.get("owner_group"),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class CaseComment:
    id: int
    body: str
    """Rich text: a limited set of HTML tags."""
    parent_id: int | None
    """The thread a reply belongs to."""
    thread_resolved: bool
    author: NamedRef | None
    created_at: datetime | None
    updated_at: datetime | None
    replies: list[CaseComment]
    """Of a top-level comment."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            body=str(data.get("body") or ""),
            parent_id=_int(data.get("parent")),
            thread_resolved=bool(data.get("thread_resolved")),
            author=_user_ref(data.get("author")),
            created_at=_datetime(data.get("created_at")),
            updated_at=_datetime(data.get("updated_at")),
            replies=[cls.from_api(item) for item in data.get("replies") or [] if isinstance(item, dict)],
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class CaseHistoryEntry:
    """A change to a case. Assignees, teams and labels come as ``{"id", ...}`` summaries."""

    id: int
    field: str
    origin: str
    """``user``, ``system``, or the external service that made the change."""
    old_value: Any
    new_value: Any
    user: NamedRef | None
    created_at: datetime | None
    # "field" names the changed attribute here, so the dataclass helper is reached through its module.
    raw: JSON = dataclasses.field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            field=str(data.get("field") or ""),
            origin=str(data.get("origin") or ""),
            old_value=data.get("old_value"),
            new_value=data.get("new_value"),
            user=_user_ref(data.get("user")),
            created_at=_datetime(data.get("created_at")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class CaseTargets:
    """What a case source resolves to, without creating anything."""

    source_count: int
    """The records the source names: devices, or vulnerabilities."""
    item_count: int
    """The items a case would track: one per vulnerability and device for vulnerabilities."""
    target_count: int
    """The distinct records the items are on."""
    sample: list[JSON]
    """The first 20 items, as ``{"primary_key", "display_name", "source_key", ...}``."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            source_count=_int(data.get("source_count")) or 0,
            item_count=_int(data.get("item_count")) or 0,
            target_count=_int(data.get("target_count")) or 0,
            sample=[item for item in data.get("sample") or [] if isinstance(item, dict)],
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class CaseJob:
    """Cases being created in the background, for large selections."""

    id: str
    status: str
    """``processing``, ``completed`` or ``failed``."""
    case_ids: list[int]
    detail: str
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @property
    def is_finished(self) -> bool:
        return self.status != "processing"

    @classmethod
    def from_api(cls, job_id: str, data: JSON) -> Self:
        return cls(
            id=job_id,
            status=str(data.get("status") or "processing"),
            case_ids=_int_list(data.get("case_ids")),
            detail=str(data.get("detail") or ""),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class CaseCreation:
    """The result of creating cases: the cases, or the background job creating them for a large selection."""

    cases: list[Case]
    job_id: str | None


@dataclass(frozen=True, slots=True, kw_only=True)
class CaseRule:
    """Opens cases for the records of a saved query after every discovery."""

    id: int
    name: str
    enabled: bool
    query_id: str
    mode: str
    """``single``, ``per_target`` or ``per_owner``."""
    title: str
    """The case title, where ``{count}`` and ``{query}`` are filled in."""
    description: str
    priority: CasePriority
    assignee_id: int | None
    team_id: int | None
    due_in_days: int | None
    label_ids: list[int]
    last_run_at: datetime | None
    last_run_result: JSON
    open_case_count: int | None
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        result = data.get("last_run_result")
        return cls(
            id=data["id"],
            name=str(data.get("name") or ""),
            enabled=bool(data.get("enabled")),
            query_id=str(data.get("query") or ""),
            mode=str(data.get("mode") or "single"),
            title=str(data.get("title") or ""),
            description=str(data.get("description") or ""),
            priority=CasePriority(data.get("priority") or CasePriority.MEDIUM),
            assignee_id=_int(data.get("assignee")),
            team_id=_int(data.get("team")),
            due_in_days=_int(data.get("due_in_days")),
            label_ids=_int_list(data.get("labels")),
            last_run_at=_datetime(data.get("last_run_at")),
            last_run_result=result if isinstance(result, dict) else {},
            open_case_count=_int(data.get("open_case_count")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Team:
    """A team cases are assigned to. Teams form a tree: a lead sees the cases of every team below."""

    id: int
    name: str
    email: str
    parent_id: int | None
    lead: NamedRef | None
    """``name`` is the username, as for the members."""
    members: list[NamedRef]
    member_count: int
    """The members and the lead."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        members = data.get("members")
        return cls(
            id=data["id"],
            name=str(data.get("name") or ""),
            email=str(data.get("email") or ""),
            parent_id=_int(data.get("parent")),
            lead=_user_ref(data.get("lead")),
            members=[
                member
                for member in (_user_ref(item) for item in (members if isinstance(members, list) else []))
                if member
            ],
            member_count=_int(data.get("member_count")) or 0,
            raw=data,
        )


# -- Reports --------------------------------------------------------------------------------------------------------


class ReportStatus(_OpenIntEnum):
    PROCESSING = 1
    DONE = 2
    FAILED = 3
    PARTIALLY_SUCCESS = 4
    """Some of the report's files were made, some failed."""

    @property
    def is_finished(self) -> bool:
        return self is not ReportStatus.PROCESSING


@dataclass(frozen=True, slots=True, kw_only=True)
class ReportItem:
    """A file of a report: what it holds, from which queries or dashboards, in which format."""

    id: int
    title: str
    template: str
    """``query_report``, ``adapter_by_device``, ``vulnerability_by_device``, ``software_by_device``,
    ``device_by_software``, ``group_by``, ``vulnerable_software_by_device``, ``health_check`` or ``cbom``."""
    report_format: str
    """``csv``, ``pdf``, ``excel`` or ``json``."""
    inventory: Inventory | None
    query_ids: list[str]
    query_names: list[str]
    dashboard_ids: list[int]
    dashboard_names: list[str]
    fields: list[str]
    options: JSON
    discovery_id: int | None
    file_name: str | None
    status: ReportStatus
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        options = data.get("options")
        return cls(
            id=data["id"],
            title=data.get("title") or "",
            template=data.get("template") or "",
            report_format=data.get("report_format") or "",
            inventory=Inventory.from_report_name(data.get("inventory")),
            query_ids=_str_list(data.get("queries_ids")),
            query_names=_str_list(data.get("queries_names")),
            dashboard_ids=_int_list(data.get("dashboards_ids")),
            dashboard_names=_str_list(data.get("dashboards_names")),
            fields=_str_list(data.get("report_fields")),
            options=options if isinstance(options, dict) else {},
            discovery_id=_int(data.get("discovery")),
            file_name=data.get("file_name") or None,
            status=ReportStatus(_int(data.get("status")) or ReportStatus.PROCESSING),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class Report:
    """A report: one or more files made from queries or dashboards, now or on a schedule."""

    id: int
    title: str
    description: str
    status: ReportStatus
    items: list[ReportItem]
    discovery_id: int | None
    """The discovery the report reads; ``None`` for the last one."""
    schedule_id: int | None
    schedule_name: str | None
    parent_id: int | None
    """For a run of a schedule, the schedule's initial report."""
    is_initial: bool
    """Whether this is a schedule's initial report, which the runs copy and which cannot be deleted."""
    is_public: bool
    created_by: str | None
    """Full name of the user who made the report. Not returned by create."""
    created_at: datetime | None
    updated_at: datetime | None
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @property
    def is_finished(self) -> bool:
        return self.status.is_finished

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        items = data.get("items")
        return cls(
            id=data["id"],
            title=data.get("title") or "",
            description=data.get("description") or "",
            status=ReportStatus(_int(data.get("status")) or ReportStatus.PROCESSING),
            items=[ReportItem.from_api(item) for item in items if isinstance(item, dict)]
            if isinstance(items, list)
            else [],
            discovery_id=_int(data.get("discovery")),
            schedule_id=_int(data.get("schedule")),
            schedule_name=data.get("schedule_name") or None,
            parent_id=_int(data.get("parent")),
            is_initial=bool(data.get("is_initial")),
            is_public=bool(data.get("is_public")),
            created_by=(data.get("user_full_name") or "").strip() or None,
            created_at=_datetime(data.get("timestamp")),
            updated_at=_datetime(data.get("updated_at")),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class ReportSchedule:
    """When a report is made again: weekly on some days, monthly, or every so many weeks."""

    id: int
    name: str
    enabled: bool
    schedule_type: str
    """``weekly``, ``monthly`` (the first given weekday of the month) or ``interval_weeks``."""
    days: list[int]
    """Days of the week, 0 for Sunday to 6 for Saturday."""
    at: time | None
    """The time of day, in the server's time zone."""
    interval_weeks: int | None
    initial_report_id: int | None
    description: str
    query_names: list[str]
    dashboard_names: list[str]
    sent_via_email: bool
    created_by: str | None
    updated_at: datetime | None
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        days = str(data.get("days") or "*")
        start = data.get("start_time")
        try:
            at = time.fromisoformat(start) if isinstance(start, str) and start else None
        except ValueError:
            at = None
        return cls(
            id=data["id"],
            name=data.get("name") or "",
            enabled=bool(data.get("enabled")),
            schedule_type=data.get("schedule_type") or "weekly",
            days=list(EVERY_DAY) if days == "*" else [int(day) for day in days.split(",") if day.strip().isdigit()],
            at=at,
            interval_weeks=_int(data.get("interval_weeks")),
            initial_report_id=_int(data.get("initial_report")),
            description=data.get("description") or "",
            query_names=_str_list(data.get("queries_names")),
            dashboard_names=_str_list(data.get("dashboards_names")),
            sent_via_email=bool(data.get("sent_via_email")),
            created_by=(data.get("created_by_full_name") or "").strip() or None,
            updated_at=_datetime(data.get("updated_at")),
            raw=data,
        )


# -- Activities ---------------------------------------------------------------------------------------------------


class ActivityLevel(_OpenIntEnum):
    SUCCESS = 1
    INFO = 2
    WARNING = 3
    ERROR = 4


@dataclass(frozen=True, slots=True, kw_only=True)
class Activity:
    """Something a user did, or that happened to their account, such as signing in or changing a record."""

    id: int
    verb: int
    """The kind of activity; :meth:`ActivitiesResource.verbs` names them."""
    verb_name: str
    level: ActivityLevel
    text: str
    """The sentence the web interface shows, such as ``admin removed dc01 connection``."""
    ip_address: str | None
    user_agent: str | None
    request_path: str | None
    timestamp: datetime | None
    data: JSON | None
    """The record the activity was about, as it was; only from :meth:`ActivitiesResource.get`."""
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            verb=_int(data.get("verb")) or 0,
            verb_name=data.get("activity_verb") or "",
            level=ActivityLevel(_int(data.get("level")) or ActivityLevel.INFO),
            text=data.get("text") or "",
            ip_address=data.get("ip_address") or None,
            user_agent=data.get("user_agent") or None,
            request_path=data.get("request_path") or None,
            timestamp=_datetime(data.get("timestamp")),
            data=data.get("data"),
            raw=data,
        )


@dataclass(frozen=True, slots=True, kw_only=True)
class ActivityVerb:
    id: int
    name: str

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(id=data["verb_id"], name=data.get("verb_name") or "")


@dataclass(frozen=True, slots=True, kw_only=True)
class SystemLog:
    """A line the platform's services logged, such as a step of a discovery or of an adapter's fetch."""

    date: datetime | None
    level: str
    """``DEBUG``, ``INFO``, ``WARNING`` or ``ERROR``."""
    source: str | None
    """What logged it: an adapter's slug, or a part of the platform such as ``discovery``."""
    module: str | None
    discovery_id: int | None
    message: str
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            date=_datetime(data.get("log_date")),
            level=str(data.get("log_level") or ""),
            source=data.get("adapter_name") or None,
            module=data.get("module") or None,
            discovery_id=_int(data.get("discovery_id")),
            message=str(data.get("message") or ""),
            raw=data,
        )
