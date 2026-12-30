from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest

from octoxlabs.models import (
    Adapter,
    AdapterStatus,
    Company,
    Connection,
    Dashboard,
    Discovery,
    DiscoveryConnection,
    DiscoveryConnectionStatus,
    DiscoveryStatus,
    Domain,
    Group,
    Inventory,
    NamedRef,
    Permission,
    Query,
    User,
)


def test_unknown_status_values_do_not_break_parsing() -> None:
    status = AdapterStatus(9)

    assert status == 9
    assert status.name == "UNKNOWN_9"
    assert DiscoveryStatus(2) is DiscoveryStatus.DONE
    with pytest.raises(ValueError, match="is not a valid"):
        AdapterStatus("done")  # type: ignore[arg-type]  # a wrong type on purpose


def test_inventory_query_types_follow_the_platform_numbering() -> None:
    assert Inventory.DEVICE.query_type == 1
    assert Inventory.CRYPTOGRAPHY.query_type == 14
    assert Inventory.PRODUCT.query_type == 15
    assert Inventory.PRODUCT.report_name == "products"
    assert Inventory.from_query_type(4) is Inventory.VULNERABILITY
    assert Inventory.from_query_type(99) is None


def test_adapter_from_api() -> None:
    data = {
        "id": 16,
        "name": "Microsoft Active Directory",
        "slug": "active-directory",
        "description": None,
        "groups": ["Directory"],
        "categories": None,
        "beta": False,
        "status": 2,
        "connection_count": 1,
    }

    adapter = Adapter.from_api(data)

    assert adapter == Adapter(
        id=16,
        name="Microsoft Active Directory",
        slug="active-directory",
        description="",
        groups=["Directory"],
        categories=[],
        beta=False,
        status=AdapterStatus.WARNING,
        connection_count=1,
    )
    assert adapter.raw is data
    assert "raw" not in repr(adapter)


def test_adapter_mappings() -> None:
    adapter = Adapter.from_api(
        {
            "id": 7,
            "name": "AWS EC2",
            "slug": "aws-ec2",
            "status": 1,
            "mappings": {"device": ["IpAddresses", "OS.Type"], "policy": ["PolicyId"], "user": None},
        }
    )

    assert adapter.mappings == {"device": ["IpAddresses", "OS.Type"], "policy": ["PolicyId"], "user": []}
    assert adapter.fills("OS.Type")
    assert adapter.fills("os.type", "Device")
    assert not adapter.fills("OS.Type", "policy")
    assert not adapter.fills("Hostname")
    assert Adapter.from_api({"id": 1, "name": "x", "slug": "x", "mappings": ["not", "a", "dict"]}).mappings == {}


def test_an_adapter_fills_the_fields_within_and_around_what_it_maps() -> None:
    adapter = Adapter.from_api(
        {"id": 153, "name": "WMI", "slug": "wmi", "mappings": {"device": ["WindowsFeatures", "OS.Type"]}}
    )

    assert adapter.fills("WindowsFeatures.Name")
    assert adapter.fills("windowsfeatures.version", "device")
    assert adapter.fills("OS")
    assert not adapter.fills("OS.Bitness")
    assert not adapter.fills("WindowsFeaturesCount")
    assert not adapter.fills("Windows")


def test_discovery_connection_from_api() -> None:
    row = DiscoveryConnection.from_api(
        {
            "id": 3080,
            "discovery_id": 164,
            "connection_id": 33,
            "connection_name": "octox-win-lab",
            "adapter_slug": "wmi",
            "inventory": "device",
            "status": 2,
            "start_time": "2026-12-11T04:01:56.706746+03:00",
            "end_time": "2026-12-11T04:02:51.001420+03:00",
            "duration": "00:00:54.294674",
            "queue_duration": "1 02:00:07",
            "last_log": "WMI inventory collect failed for one host\n",
        }
    )

    assert row.status is DiscoveryConnectionStatus.SUCCESS
    assert row.duration == timedelta(seconds=54.294674)
    assert row.queue_duration == timedelta(days=1, hours=2, seconds=7)
    assert row.last_log == "WMI inventory collect failed for one host"
    assert row.has_errors
    assert row.started_at is not None


@pytest.mark.parametrize(("status", "last_log", "errors"), [(3, None, True), (2, "  ", False), (2, None, False)])
def test_discovery_connection_errors(status: int, last_log: str | None, errors: bool) -> None:
    row = DiscoveryConnection.from_api(
        {"id": 1, "discovery_id": 2, "connection_id": 3, "status": status, "last_log": last_log, "duration": None}
    )

    assert row.has_errors is errors
    assert row.duration is None
    assert (row.connection_name, row.adapter_slug, row.inventory) == ("", "", "")


def test_connection_from_api_parses_timestamps() -> None:
    connection = Connection.from_api(
        {
            "id": 3,
            "name": "ad",
            "adapter": 16,
            "status": True,
            "enabled": True,
            "created_at": "2026-07-24T10:06:52.666157+03:00",
        }
    )

    assert connection.adapter_id == 16
    assert connection.status is True
    assert connection.created_at == datetime(2026, 7, 24, 10, 6, 52, 666157, tzinfo=timezone(timedelta(hours=3)))
    assert connection.connector_id is None


def test_discovery_from_api() -> None:
    discovery = Discovery.from_api(
        {
            "id": 157,
            "status": 1,
            "progress": None,
            "create_time": "2026-12-07T13:21:24Z",
            "start_time": "not a date",
            "end_time": None,
        }
    )

    assert discovery.status is DiscoveryStatus.RUNNING
    assert discovery.progress == 0.0
    assert discovery.created_at == datetime(2026, 12, 7, 13, 21, 24, tzinfo=UTC)
    assert discovery.started_at is None
    assert discovery.ended_at is None


def test_query_from_api() -> None:
    query = Query.from_api(
        {
            "id": "6cf127d4-2a73",
            "name": "Windows",
            "text": "OS.Type = windows",
            "type": 2,
            "tag": [4, 5],
            "tag_names": "prod, critical,",
            "user_full_name": "Admin Octoxlabs",
            "temporary": False,
            "is_public": True,
            "count": 12,
        }
    )

    assert query.inventory is Inventory.USER
    assert query.tag_ids == [4, 5]
    assert query.tag_names == ["prod", "critical"]
    assert query.owner == "Admin Octoxlabs"
    assert query.count == 12


def test_query_from_create_response_without_annotations() -> None:
    query = Query.from_api({"id": "x", "name": "n", "type": 99})

    assert query.inventory is None
    assert query.tag_names == []
    assert query.owner is None


def test_company_and_domain_from_api() -> None:
    company = Company.from_api(
        {"id": 1, "name": "alpha", "domain": "10.0.0.1", "is_active": True, "is_constant": True}
    )
    domain = Domain.from_api(
        {"id": 3, "domain": "a.example", "tenant": 1, "tenant_name": "alpha", "is_primary": False}
    )

    assert (company.name, company.is_constant) == ("alpha", True)
    assert (domain.company_id, domain.company_name, domain.is_primary) == (1, "alpha", False)


def test_user_from_api() -> None:
    user = User.from_api(
        {
            "id": 7,
            "username": "jdoe",
            "email": "j@example.com",
            "first_name": "Jane",
            "last_name": "Doe",
            "role": "normal",
            "groups": [{"id": 2, "name": "SOC"}, "ignored"],
            "last_login": None,
        }
    )

    assert user.full_name == "Jane Doe"
    assert user.groups == [NamedRef(id=2, name="SOC")]
    assert NamedRef.list_from_api(None) == []


def test_group_permission_and_dashboard_from_api() -> None:
    group = Group.from_api({"id": 2, "name": "SOC", "user_count": 3, "permissions": [1, 2]})
    permission = Permission.from_api({"id": 80, "name": "Can view", "codename": "view_x", "app": "x"})
    dashboard = Dashboard.from_api({"id": 1, "name": "Main", "hr_groups": [{"id": 2, "name": "SOC"}]})

    assert group.permission_ids == [1, 2]
    assert permission.codename == "view_x"
    assert dashboard.groups == [NamedRef(id=2, name="SOC")]
