"""The settings resources: system information, license, discovery schedules and the configurations."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from typing import Any

import pytest
import responses
from responses import matchers

from octoxlabs import BadRequestError, OctoxLabs
from octoxlabs.models import DiscoverySchedule, License, SystemInfo
from tests.conftest import BASE_URL

CONFIGURATIONS_URL = f"{BASE_URL}/configurations"
SCHEDULES_URL = f"{CONFIGURATIONS_URL}/schedule"


def json_body(expected: dict[str, Any]) -> list[Any]:
    return [matchers.json_params_matcher(expected, strict_match=True)]


# -- System -------------------------------------------------------------------------------------------------------


SYSTEM = {
    "system": {"type": "Linux", "name": "octo-1", "machine": "x86_64", "processor": "Xeon", "version": "6.10.11"},
    "boot": {
        "system": "2026-12-09",
        "time": "2026-12-01",
        "uptime": {"days": 8, "hours": 2, "minutes": 3, "seconds": 4},
    },
    "cpu": {"virtual_count": 8, "total_usage": 12.5},
    "memory": {"total": "15.43 GB", "percentage": 61.2},
    "disk": {"total": "95.82 GB", "used_percentage": 35.52, "limit_percentage": 80},
    "elasticsearch": {"cluster_health": {"status": "green"}, "cluster_stats": {}, "node_stats": []},
}


def test_system_info(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{CONFIGURATIONS_URL}/system", json=SYSTEM)

    info = client.system.info()

    assert (info.version, info.hostname, info.processor) == ("6.10.11", "octo-1", "Xeon")
    assert info.uptime == timedelta(days=8, hours=2, minutes=3, seconds=4)
    assert (info.cpu_count, info.cpu_usage, info.memory_total, info.memory_usage) == (8, 12.5, "15.43 GB", 61.2)
    assert (info.disk_total, info.disk_usage, info.disk_limit) == ("95.82 GB", 35.52, 80.0)
    assert info.elasticsearch_status == "green"
    assert info.raw == SYSTEM


def test_system_info_without_the_figures_a_server_leaves_out() -> None:
    info = SystemInfo.from_api({"elasticsearch": {"cluster_health": {}}, "cpu": {"total_usage": True}})

    assert (info.version, info.uptime, info.cpu_usage, info.elasticsearch_status) == ("", None, None, None)


# -- License ------------------------------------------------------------------------------------------------------


LICENSE = {
    "key": "secret-key",
    "license": "gAAAAA**********==",
    "start_time": "2026-12-02T17:08:31+03:00",
    "end_time": "2036-10-10T17:08:31+03:00",
    "modules": ["devices", "users"],
    "license_type": "custom",
    "is_active": True,
    "remaining_days": 3593,
    "company_count": 10,
}


def test_license_keeps_the_key_and_the_license_text_out(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{CONFIGURATIONS_URL}/license", json=LICENSE)

    license_ = client.license.get()

    assert (license_.license_type, license_.modules, license_.remaining_days) == ("custom", ["devices", "users"], 3593)
    assert license_.ends_at is not None
    assert license_.ends_at.astimezone(UTC) == datetime(2036, 10, 10, 14, 8, 31, tzinfo=UTC)
    assert (license_.company_count, license_.is_active) == (10, True)
    assert "key" not in license_.raw
    assert "license" not in license_.raw
    assert "secret-key" not in repr(license_)


def test_apply_a_license(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.patch(f"{CONFIGURATIONS_URL}/license", json=LICENSE, match=json_body({"new_license": "gAAAA-new"}))

    assert client.license.apply("  gAAAA-new\n").license_type == "custom"


def test_apply_refuses_an_empty_license(client: OctoxLabs) -> None:
    with pytest.raises(ValueError, match="empty"):
        client.license.apply(" \n")


def test_a_license_the_server_cannot_read(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.patch(f"{CONFIGURATIONS_URL}/license", status=400, json={"detail": "Invalid license."})

    with pytest.raises(BadRequestError, match="Invalid license"):
        client.license.apply("nope")


def test_a_license_without_dates() -> None:
    license_ = License.from_api({"modules": None, "remaining_days": None})

    assert (license_.starts_at, license_.modules, license_.remaining_days, license_.is_active) == (
        None,
        [],
        None,
        False,
    )


# -- Discovery schedules ------------------------------------------------------------------------------------------


AT_FOUR = {
    "id": 1,
    "days": "0,1,2,3,4,5,6",
    "start_time": "04:00:00",
    "enabled": True,
    "interval_type": None,
    "interval": None,
}
EVERY_TWO_HOURS = {
    "id": 2,
    "days": "1,3",
    "start_time": None,
    "enabled": False,
    "interval_type": "hour",
    "interval": 2,
}


def test_schedules_are_parsed() -> None:
    at_four = DiscoverySchedule.from_api(AT_FOUR)
    every_two_hours = DiscoverySchedule.from_api(EVERY_TWO_HOURS)
    every_quarter = DiscoverySchedule.from_api({"id": 3, "days": "*", "interval_type": "minute", "interval": 15})

    assert (at_four.days, at_four.at, at_four.every, at_four.enabled) == ([0, 1, 2, 3, 4, 5, 6], time(4), None, True)
    assert (every_two_hours.days, every_two_hours.at, every_two_hours.every) == ([1, 3], None, timedelta(hours=2))
    assert (every_quarter.days, every_quarter.every) == ([0, 1, 2, 3, 4, 5, 6], timedelta(minutes=15))


def test_list_and_get_schedules(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        SCHEDULES_URL,
        json={"count": 2, "results": [AT_FOUR, EVERY_TWO_HOURS]},
        match=[matchers.query_string_matcher("page=1&size=100")],
    )
    api.get(
        SCHEDULES_URL,
        json={"count": 2, "results": [AT_FOUR, EVERY_TWO_HOURS]},
        match=[matchers.query_string_matcher("page=1&size=500")],
    )
    api.get(f"{SCHEDULES_URL}/2", json=EVERY_TWO_HOURS)

    assert client.discovery_schedules.list().count == 2
    assert [schedule.id for schedule in client.discovery_schedules.iter()] == [1, 2]
    assert client.discovery_schedules.get(2).every == timedelta(hours=2)


@pytest.mark.parametrize(
    ("arguments", "payload"),
    [
        (
            {"at": time(4, 30)},
            {
                "days": "0,1,2,3,4,5,6",
                "enabled": True,
                "start_time": "04:30:00",
                "interval_type": None,
                "interval": None,
            },
        ),
        (
            {"every": timedelta(hours=3), "days": [5, 1, 1]},
            {"days": "1,5", "enabled": True, "interval_type": "hour", "interval": 3},
        ),
        (
            {"every": timedelta(minutes=30), "enabled": False},
            {"days": "0,1,2,3,4,5,6", "enabled": False, "interval_type": "minute", "interval": 30},
        ),
    ],
)
def test_create_a_schedule(
    api: responses.RequestsMock, client: OctoxLabs, arguments: dict[str, Any], payload: dict[str, Any]
) -> None:
    api.post(SCHEDULES_URL, status=201, json=AT_FOUR, match=json_body(payload))

    client.discovery_schedules.create(**arguments)


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({}, "give one of at and every"),
        ({"at": time(4), "every": timedelta(hours=1)}, "give one of at and every"),
        ({"every": timedelta(hours=12)}, "every 15 or 30 minutes, or every 1 to 11 hours"),
        ({"every": timedelta(minutes=45)}, "every 15 or 30 minutes"),
        ({"every": timedelta(minutes=15, seconds=1)}, "every 15 or 30 minutes"),
        ({"every": timedelta(minutes=15, microseconds=1)}, "every 15 or 30 minutes"),
        ({"at": time(4), "days": []}, "days must be one or more"),
        ({"at": time(4), "days": [7]}, "days must be one or more"),
    ],
)
def test_create_refuses_a_schedule_the_server_would(
    client: OctoxLabs, arguments: dict[str, Any], message: str
) -> None:
    with pytest.raises(ValueError, match=message):
        client.discovery_schedules.create(**arguments)


def test_update_sends_the_whole_schedule(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{SCHEDULES_URL}/2", json=EVERY_TWO_HOURS)
    api.put(
        f"{SCHEDULES_URL}/2",
        json=EVERY_TWO_HOURS,
        match=json_body({"days": "1,3", "enabled": True, "interval_type": "hour", "interval": 2}),
    )

    client.discovery_schedules.update(2, enabled=True)


def test_update_switches_an_interval_to_a_time_of_day(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{SCHEDULES_URL}/2", json=EVERY_TWO_HOURS)
    api.put(
        f"{SCHEDULES_URL}/2",
        json=AT_FOUR | {"id": 2},
        match=json_body(
            {"days": "0,6", "enabled": False, "start_time": "04:00:00", "interval_type": None, "interval": None}
        ),
    )

    assert client.discovery_schedules.update(2, at=time(4), days=[6, 0]).at == time(4)


def test_update_needs_a_time_or_an_interval_when_the_schedule_has_neither(
    api: responses.RequestsMock, client: OctoxLabs
) -> None:
    api.get(f"{SCHEDULES_URL}/3", json={"id": 3, "days": "1", "start_time": None, "interval_type": None})

    with pytest.raises(ValueError, match="give one of at and every"):
        client.discovery_schedules.update(3, enabled=True)


def test_update_refuses_both_a_time_and_an_interval(client: OctoxLabs) -> None:
    with pytest.raises(ValueError, match="at most one"):
        client.discovery_schedules.update(2, at=time(4), every=timedelta(hours=1))


def test_delete_a_schedule(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.delete(f"{SCHEDULES_URL}/2", status=204)

    client.discovery_schedules.delete(2)


# -- Advanced -----------------------------------------------------------------------------------------------------


def test_advanced_configuration(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{CONFIGURATIONS_URL}/advanced"
    api.get(url, json={"log_keep_days": 30, "mandatory_otp": False})
    api.patch(
        url,
        json={"log_keep_days": 7, "mandatory_otp": True},
        match=json_body({"log_keep_days": 7, "mandatory_otp": True}),
    )

    assert client.advanced_configuration.get() == {"log_keep_days": 30, "mandatory_otp": False}
    assert client.advanced_configuration.update({"log_keep_days": 7, "mandatory_otp": True})["log_keep_days"] == 7
    with pytest.raises(ValueError, match="at least one field"):
        client.advanced_configuration.update({})


# -- LDAP ---------------------------------------------------------------------------------------------------------


def test_ldap_configuration(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{CONFIGURATIONS_URL}/ldap"
    ldap = {
        "id": 1,
        "ip": "10.0.0.5",
        "port": 636,
        "authentication_type": "ntlm",
        "domain": "corp.example",
        "use_ssl": True,
        "certificate_file": "/media/configurations/ldap/ca.pem",
        "use_upn": False,
        "group_check_enabled": True,
        "auto_register": False,
    }
    api.get(url, json={"count": 1, "results": [ldap]}, match=[matchers.query_string_matcher("page=1&size=1")])
    api.get(url, json={"count": 1, "results": [{"id": 1, "domain": "corp.example"}]})
    api.get(url, json={"count": 0, "results": []})

    full = client.ldap_configuration.get()
    public = client.ldap_configuration.get()

    assert full is not None
    assert (full.host, full.port, full.domain, full.authentication_type) == ("10.0.0.5", 636, "corp.example", "ntlm")
    assert (full.use_ssl, full.has_certificate, full.group_check_enabled) == (True, True, True)
    assert public is not None
    assert (public.host, public.port, public.has_certificate) == (None, None, False)
    assert client.ldap_configuration.get() is None


# -- SMTP ---------------------------------------------------------------------------------------------------------


SMTP = {
    "smtp_host": "mail.example.com",
    "smtp_port": 587,
    "smtp_sender": "octox@example.com",
    "smtp_username": "octox",
    "smtp_password": "**********",
    "smtp_use_tls": True,
    "last_check": True,
}


def test_smtp_configuration(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{CONFIGURATIONS_URL}/smtp", json=SMTP)

    smtp = client.smtp.get()

    assert (smtp.host, smtp.port, smtp.sender, smtp.username) == (
        "mail.example.com",
        587,
        "octox@example.com",
        "octox",
    )
    assert (smtp.has_password, smtp.use_tls, smtp.last_check_ok) == (True, True, True)


def test_update_smtp_sends_only_what_is_given(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.patch(
        f"{CONFIGURATIONS_URL}/smtp",
        json=SMTP,
        match=json_body({"smtp_host": "relay.example.com", "smtp_password": "s3cret", "smtp_use_tls": False}),
    )

    client.smtp.update(host="relay.example.com", password="s3cret", use_tls=False)
    with pytest.raises(ValueError, match="at least one setting"):
        client.smtp.update()


@pytest.mark.parametrize(("stored", "sent"), [("**********", "**********"), (None, "")])
def test_smtp_test_sends_the_stored_settings_back(
    api: responses.RequestsMock, client: OctoxLabs, stored: str | None, sent: str
) -> None:
    url = f"{CONFIGURATIONS_URL}/smtp"
    api.get(url, json=SMTP | {"smtp_password": stored})
    api.post(
        url,
        json={"detail": "successfully"},
        match=json_body(
            {
                "smtp_host": "mail.example.com",
                "smtp_port": 587,
                "smtp_sender": "octox@example.com",
                "smtp_username": "octox",
                "smtp_use_tls": True,
                "smtp_password": sent,
                "mail_recipient": "a@example.com;b@example.com",
            }
        ),
    )

    client.smtp.test(["a@example.com", "b@example.com"])


def test_smtp_test_needs_a_recipient(client: OctoxLabs) -> None:
    with pytest.raises(ValueError, match="recipient"):
        client.smtp.test([])


def test_a_failed_smtp_test(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{CONFIGURATIONS_URL}/smtp"
    api.get(url, json=SMTP)
    api.post(url, status=400, json={"detail": "Connection refused"})

    with pytest.raises(BadRequestError, match="Connection refused"):
        client.smtp.test(["a@example.com"])


# -- Syslog -------------------------------------------------------------------------------------------------------


def test_syslog_configuration(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{CONFIGURATIONS_URL}/syslog"
    syslog = {"host": None, "port": 514, "protocol": "udp", "send_user_activities": True, "send_discovery_logs": False}
    api.get(url, json=syslog)
    api.patch(
        url,
        json=syslog | {"host": "logs.example.com", "protocol": "tcp"},
        match=json_body({"host": "logs.example.com", "protocol": "tcp"}),
    )
    api.post(url, json={"detail": "Sent it. Check your syslog messages."})
    api.post(url, json=[])

    current = client.syslog.get()
    assert (current.host, current.port, current.protocol) == ("", 514, "udp")
    assert (current.send_user_activities, current.send_discovery_logs) == (True, False)
    assert client.syslog.update(host="logs.example.com", protocol="tcp").protocol == "tcp"
    assert client.syslog.test() == "Sent it. Check your syslog messages."
    assert client.syslog.test() == ""
    with pytest.raises(ValueError, match="at least one setting"):
        client.syslog.update()


# -- AVM ----------------------------------------------------------------------------------------------------------


AVM = {
    "http_proxy": "",
    "https_proxy": "http://proxy:3128",
    "proxy_username": "octox",
    "proxy_password": "**********",
    "last_check": True,
    "avm_token": "0123456789abcdef0123456789abcdef01234567",
    "enabled": True,
    "enrichment_filter": "5f0c-vulns",
}


def test_avm_configuration_keeps_the_token_out(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{CONFIGURATIONS_URL}/avm", json=AVM)
    api.get(
        f"{CONFIGURATIONS_URL}/avm", json=AVM | {"avm_token": None, "enrichment_filter": None, "https_proxy": None}
    )

    avm = client.avm.get()
    empty = client.avm.get()

    assert (avm.enabled, avm.has_token, avm.https_proxy, avm.proxy_username, avm.has_proxy_password) == (
        True, True, "http://proxy:3128", "octox", True,
    )  # fmt: skip
    assert (avm.enrichment_query_id, avm.last_check_ok) == ("5f0c-vulns", True)
    assert avm.raw["avm_token"] == "**********"
    assert "0123456789abcdef" not in repr(avm)
    assert (empty.has_token, empty.enrichment_query_id, empty.https_proxy) == (False, None, "")


def test_update_avm_sends_only_what_is_given(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{CONFIGURATIONS_URL}/avm"
    api.patch(url, json=AVM, match=json_body({"enabled": False, "avm_token": "t", "https_proxy": ""}))
    api.patch(url, json=AVM, match=json_body({"enrichment_filter": None}))
    api.patch(url, json=AVM, match=json_body({"enrichment_filter": "q-1", "proxy_password": "p"}))

    client.avm.update(enabled=False, token="t", https_proxy="")
    client.avm.update(enrichment_query_id=None)
    client.avm.update(enrichment_query_id="q-1", proxy_password="p")
    with pytest.raises(ValueError, match="at least one setting"):
        client.avm.update()


def test_avm_test(api: responses.RequestsMock, client: OctoxLabs) -> None:
    url = f"{CONFIGURATIONS_URL}/avm"
    api.post(url, json={"detail": "Successfully connect to AVM Server"}, match=json_body({}))
    api.post(url, json=[])
    api.post(url, status=400, json={"detail": "Failed to connect AVM Server"})

    assert client.avm.test() == "Successfully connect to AVM Server"
    assert client.avm.test() == ""
    with pytest.raises(BadRequestError, match="Failed to connect AVM Server"):
        client.avm.test()
