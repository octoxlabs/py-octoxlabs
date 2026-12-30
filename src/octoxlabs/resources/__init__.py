"""The API resources, reached as attributes of :class:`octoxlabs.OctoxLabs`, such as ``octox.adapters``."""

from octoxlabs.resources.activities import LOG_LEVELS, ActivitiesResource
from octoxlabs.resources.adapters import MASK, AdaptersResource, ConnectionsResource, ConnectorsResource
from octoxlabs.resources.cases import CaseLabelsResource, CaseRulesResource, CasesResource, TeamsResource
from octoxlabs.resources.charts import CHART_TYPES, ChartsResource, WidgetsResource
from octoxlabs.resources.companies import CompaniesResource, CompanyAdminsResource, DomainsResource
from octoxlabs.resources.configurations import (
    AdvancedConfigurationResource,
    AvmResource,
    DiscoverySchedulesResource,
    LdapConfigurationResource,
    LicenseResource,
    SmtpResource,
    SyslogResource,
    SystemResource,
)
from octoxlabs.resources.contexts import (
    NotesResource,
    OwnerAssignmentsResource,
    OwnerRulesResource,
    OwnerSourcesResource,
    TagsResource,
)
from octoxlabs.resources.dashboards import DashboardsResource
from octoxlabs.resources.devices import DeviceRelationsResource, MergeRecommendationsResource
from octoxlabs.resources.discoveries import DiscoveriesResource
from octoxlabs.resources.inventory import InventoryNamespace, InventoryResource
from octoxlabs.resources.queries import QueriesResource
from octoxlabs.resources.query_folders import QueryFoldersResource
from octoxlabs.resources.reports import ReportSchedulesResource, ReportsResource
from octoxlabs.resources.transfers import EXPORT_TYPES, ExportImportResource
from octoxlabs.resources.users import GroupsResource, PermissionsResource, Role, UsersResource

__all__ = [
    "CHART_TYPES",
    "EXPORT_TYPES",
    "LOG_LEVELS",
    "MASK",
    "ActivitiesResource",
    "AdaptersResource",
    "AdvancedConfigurationResource",
    "AvmResource",
    "CaseLabelsResource",
    "CaseRulesResource",
    "CasesResource",
    "ChartsResource",
    "CompaniesResource",
    "CompanyAdminsResource",
    "ConnectionsResource",
    "ConnectorsResource",
    "DashboardsResource",
    "DeviceRelationsResource",
    "DiscoveriesResource",
    "DiscoverySchedulesResource",
    "DomainsResource",
    "ExportImportResource",
    "GroupsResource",
    "InventoryNamespace",
    "InventoryResource",
    "LdapConfigurationResource",
    "LicenseResource",
    "MergeRecommendationsResource",
    "NotesResource",
    "OwnerAssignmentsResource",
    "OwnerRulesResource",
    "OwnerSourcesResource",
    "PermissionsResource",
    "QueriesResource",
    "QueryFoldersResource",
    "ReportSchedulesResource",
    "ReportsResource",
    "Role",
    "SmtpResource",
    "SyslogResource",
    "SystemResource",
    "TagsResource",
    "TeamsResource",
    "UsersResource",
    "WidgetsResource",
]
