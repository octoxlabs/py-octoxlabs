"""Typed records returned by the SDK.

Every model keeps the JSON object the API returned in ``raw``, so fields the SDK does not model yet stay
reachable, and so the record can be serialized exactly as the server sent it.

Inventory records (devices, users, applications, ...) are not modelled: their fields depend on the adapters and
the field map of each installation, so they are returned as plain dictionaries.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import IntEnum, StrEnum
from typing import Any, Self

__all__ = [
    "Adapter",
    "AdapterStatus",
    "Company",
    "Connection",
    "ConnectionTest",
    "CurrentUser",
    "Dashboard",
    "DeviceRelation",
    "Discovery",
    "DiscoveryStatus",
    "Domain",
    "FieldInfo",
    "Group",
    "Inventory",
    "MergeRecommendation",
    "NamedRef",
    "Note",
    "Permission",
    "Query",
    "Tag",
    "User",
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

    @property
    def query_type(self) -> int:
        """The number the API uses for this inventory in saved queries."""
        return _QUERY_TYPES[self]

    @classmethod
    def from_query_type(cls, query_type: int) -> Inventory | None:
        return _INVENTORIES_BY_QUERY_TYPE.get(query_type)


_QUERY_TYPES: dict[Inventory, int] = {inventory: number for number, inventory in enumerate(Inventory, start=1)}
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
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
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
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

    @classmethod
    def from_api(cls, data: JSON) -> Self:
        return cls(
            id=data["id"],
            name=data["name"],
            description=data.get("description") or "",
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
    raw: JSON = field(default_factory=dict, repr=False, compare=False)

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
    """The internal name of the user's company (tenant)."""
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
