"""The API resources, reached as attributes of :class:`octoxlabs.OctoxLabs`, such as ``octox.adapters``."""

from octoxlabs.resources.adapters import AdaptersResource, ConnectionsResource
from octoxlabs.resources.companies import CompaniesResource, DomainsResource
from octoxlabs.resources.contexts import NotesResource, TagsResource
from octoxlabs.resources.dashboards import DashboardsResource
from octoxlabs.resources.discoveries import DiscoveriesResource
from octoxlabs.resources.inventory import InventoryNamespace, InventoryResource
from octoxlabs.resources.queries import QueriesResource
from octoxlabs.resources.users import GroupsResource, PermissionsResource, Role, UsersResource

__all__ = [
    "AdaptersResource",
    "CompaniesResource",
    "ConnectionsResource",
    "DashboardsResource",
    "DiscoveriesResource",
    "DomainsResource",
    "GroupsResource",
    "InventoryNamespace",
    "InventoryResource",
    "NotesResource",
    "PermissionsResource",
    "QueriesResource",
    "Role",
    "TagsResource",
    "UsersResource",
]
