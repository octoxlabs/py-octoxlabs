"""The API resources, reached as attributes of :class:`octoxlabs.OctoxLabs`, such as ``octox.adapters``."""

from octoxlabs.resources.activities import LOG_LEVELS, ActivitiesResource
from octoxlabs.resources.adapters import MASK, AdaptersResource, ConnectionsResource, ConnectorsResource
from octoxlabs.resources.cases import CaseLabelsResource, CaseRulesResource, CasesResource, TeamsResource
from octoxlabs.resources.companies import CompaniesResource, DomainsResource
from octoxlabs.resources.configurations import (
    AdvancedConfigurationResource,
    DiscoverySchedulesResource,
    LdapConfigurationResource,
    LicenseResource,
    SmtpResource,
    SyslogResource,
    SystemResource,
)
from octoxlabs.resources.contexts import NotesResource, TagsResource
from octoxlabs.resources.dashboards import DashboardsResource
from octoxlabs.resources.devices import DeviceRelationsResource, MergeRecommendationsResource
from octoxlabs.resources.discoveries import DiscoveriesResource
from octoxlabs.resources.inventory import InventoryNamespace, InventoryResource
from octoxlabs.resources.queries import QueriesResource
from octoxlabs.resources.reports import ReportSchedulesResource, ReportsResource
from octoxlabs.resources.users import GroupsResource, PermissionsResource, Role, UsersResource

__all__ = [
    "LOG_LEVELS",
    "MASK",
    "ActivitiesResource",
    "AdaptersResource",
    "AdvancedConfigurationResource",
    "CaseLabelsResource",
    "CaseRulesResource",
    "CasesResource",
    "CompaniesResource",
    "ConnectionsResource",
    "ConnectorsResource",
    "DashboardsResource",
    "DeviceRelationsResource",
    "DiscoveriesResource",
    "DiscoverySchedulesResource",
    "DomainsResource",
    "GroupsResource",
    "InventoryNamespace",
    "InventoryResource",
    "LdapConfigurationResource",
    "LicenseResource",
    "MergeRecommendationsResource",
    "NotesResource",
    "PermissionsResource",
    "QueriesResource",
    "ReportSchedulesResource",
    "ReportsResource",
    "Role",
    "SmtpResource",
    "SyslogResource",
    "SystemResource",
    "TagsResource",
    "TeamsResource",
    "UsersResource",
]
