"""The platform's settings: system state, license, discovery schedules, and the advanced, LDAP, SMTP and syslog
configurations.

Each configuration is a single record; changing one sends only the fields given. Managing them takes the
matching permissions, such as ``configurations.change_smtpconfiguration``. The LDAP configuration is read-only to an
API token.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from datetime import time, timedelta
from typing import Any, Literal

from octoxlabs._pagination import Page
from octoxlabs.models import (
    EVERY_DAY,
    JSON,
    MASKED_PASSWORD,
    AvmConfiguration,
    DiscoverySchedule,
    LdapConfiguration,
    License,
    SmtpConfiguration,
    SyslogConfiguration,
    SystemInfo,
)
from octoxlabs.resources._base import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    UNSET,
    ModelResource,
    Resource,
    Unset,
    changes,
    compact,
    expect_object,
)

__all__ = [
    "AdvancedConfigurationResource",
    "DiscoverySchedulesResource",
    "LdapConfigurationResource",
    "LicenseResource",
    "SmtpResource",
    "SyslogResource",
    "SystemResource",
]

SyslogProtocol = Literal["udp", "tcp"]

# The intervals the server accepts for a full discovery.
_HOURS = range(1, 12)
_MINUTES = (15, 30)


class SystemResource(Resource):
    path = "/configurations/system"

    def info(self) -> SystemInfo:
        """The server's version and load, and the state of its Elasticsearch cluster. Takes about a second."""
        return SystemInfo.from_api(expect_object(self._http.get(self.path), "the system information"))


class LicenseResource(Resource):
    path = "/configurations/license"

    def get(self) -> License:
        return License.from_api(expect_object(self._http.get(self.path), "the license"))

    def apply(self, license_text: str) -> License:
        """Install a new license, as issued by Octox Labs.

        The server refuses a license it cannot read with :class:`~octoxlabs.BadRequestError`.
        """
        text = license_text.strip()
        if not text:
            raise ValueError("the license is empty")
        return License.from_api(expect_object(self._http.patch(self.path, json={"new_license": text}), "the license"))


class DiscoverySchedulesResource(ModelResource[DiscoverySchedule]):
    """When full discoveries run on their own."""

    path = "/configurations/schedule"
    parse = DiscoverySchedule.from_api

    def list(self, *, page: int = 1, size: int = DEFAULT_PAGE_SIZE) -> Page[DiscoverySchedule]:
        return self._list(page=page, size=size)

    def iter(self, *, page_size: int = MAX_PAGE_SIZE) -> Iterator[DiscoverySchedule]:
        return self._iter(page_size=page_size)

    def get(self, schedule_id: int) -> DiscoverySchedule:
        return self._get(schedule_id)

    def create(
        self,
        *,
        at: time | None = None,
        every: timedelta | None = None,
        days: Sequence[int] = EVERY_DAY,
        enabled: bool = True,
    ) -> DiscoverySchedule:
        """Schedule a full discovery at a time of day, or every so often; give one of ``at`` and ``every``.

        Args:
            at: The time of day, in the server's time zone.
            every: 15 or 30 minutes, or 1 to 11 whole hours.
            days: Days of the week, 0 for Sunday to 6 for Saturday.
        """
        if (at is None) == (every is None):
            raise ValueError("give one of at and every")
        return self._create(_schedule_payload(at=at, every=every, days=days, enabled=enabled))

    def update(
        self,
        schedule_id: int,
        *,
        at: time | None = None,
        every: timedelta | None = None,
        days: Sequence[int] | None = None,
        enabled: bool | None = None,
    ) -> DiscoverySchedule:
        """Change a schedule. Only the arguments given change; ``at`` or ``every`` replaces the other."""
        if at is not None and every is not None:
            raise ValueError("give at most one of at and every")
        current = self.get(schedule_id)
        if at is None and every is None:
            at, every = current.at, current.every
        payload = _schedule_payload(
            at=at,
            every=every,
            days=current.days if days is None else days,
            enabled=current.enabled if enabled is None else enabled,
        )
        # The server validates the whole schedule on every change.
        return self.parse(expect_object(self._http.put(self._detail_path(schedule_id), json=payload), "a schedule"))

    def delete(self, schedule_id: int) -> None:
        self._delete(schedule_id)


def _schedule_payload(*, at: time | None, every: timedelta | None, days: Sequence[int], enabled: bool) -> JSON:
    chosen = sorted(set(days))
    if not chosen or not all(day in EVERY_DAY for day in chosen):
        raise ValueError("days must be one or more of 0 (Sunday) to 6 (Saturday)")
    payload: JSON = {"days": ",".join(map(str, chosen)), "enabled": enabled}
    if every is not None:
        payload["interval_type"], payload["interval"] = _interval(every)
    elif at is not None:
        payload.update(start_time=at.strftime("%H:%M:%S"), interval_type=None, interval=None)
    else:
        raise ValueError("give one of at and every")
    return payload


def _interval(every: timedelta) -> tuple[str, int]:
    seconds = int(every.total_seconds())
    if seconds == every.total_seconds():
        if seconds % 3600 == 0 and seconds // 3600 in _HOURS:
            return "hour", seconds // 3600
        if seconds % 60 == 0 and seconds // 60 in _MINUTES:
            return "minute", seconds // 60
    raise ValueError("a discovery runs every 15 or 30 minutes, or every 1 to 11 hours")


class AdvancedConfigurationResource(Resource):
    """Retention, merge recommendations, sign-in rules and other platform-wide switches.

    Its fields change between server versions, so they are returned and taken as a plain mapping, such as
    ``{"log_keep_days": 30, "mandatory_otp": True}``.
    """

    path = "/configurations/advanced"

    def get(self) -> JSON:
        return expect_object(self._http.get(self.path), "the advanced configuration")

    def update(self, changes: Mapping[str, Any]) -> JSON:
        """Change the fields given; the server refuses unknown ones only if they fail its validation."""
        if not changes:
            raise ValueError("give at least one field to change")
        return expect_object(self._http.patch(self.path, json=dict(changes)), "the advanced configuration")


class LdapConfigurationResource(Resource):
    """Sign-in with directory passwords. Read-only to an API token: change it in the web interface."""

    path = "/configurations/ldap"

    def get(self) -> LdapConfiguration | None:
        """The LDAP configuration, or ``None`` when there is none."""
        data = expect_object(self._http.get(self.path, params={"page": 1, "size": 1}), "a page")
        results = data.get("results")
        if not isinstance(results, list) or not results:
            return None
        return LdapConfiguration.from_api(expect_object(results[0], "the LDAP configuration"))


class SmtpResource(Resource):
    """The mail server the platform sends through."""

    path = "/configurations/smtp"

    def get(self) -> SmtpConfiguration:
        return SmtpConfiguration.from_api(expect_object(self._http.get(self.path), "the SMTP configuration"))

    def update(
        self,
        *,
        host: str | None = None,
        port: int | None = None,
        sender: str | None = None,
        username: str | None = None,
        password: str | None = None,
        use_tls: bool | None = None,
    ) -> SmtpConfiguration:
        """Change the SMTP configuration. Only the arguments given change.

        The stored password is kept unless ``password`` is given, even when ``host`` changes: give the password
        again when pointing the platform at another server, or the server would sign in there with the old one.
        """
        payload = compact(
            smtp_host=host,
            smtp_port=port,
            smtp_sender=sender,
            smtp_username=username,
            smtp_password=password,
            smtp_use_tls=use_tls,
        )
        if not payload:
            raise ValueError("give at least one setting to change")
        return SmtpConfiguration.from_api(
            expect_object(self._http.patch(self.path, json=payload), "the SMTP configuration")
        )

    def test(self, recipients: Sequence[str]) -> None:
        """Send a test mail with the stored configuration. Raises ``BadRequestError`` with the reason when it fails."""
        if not recipients:
            raise ValueError("give at least one recipient")
        current = self.get().raw
        # The test endpoint saves what it is sent before it sends the mail, so send the stored settings back; the
        # server keeps the stored password when it gets the mask in its place.
        payload = {
            key: current.get(key) for key in ("smtp_host", "smtp_port", "smtp_sender", "smtp_username", "smtp_use_tls")
        }
        payload["smtp_password"] = MASKED_PASSWORD if current.get("smtp_password") else ""
        payload["mail_recipient"] = ";".join(recipients)
        self._http.post(self.path, json=payload)


class AvmResource(Resource):
    """Octox Labs' vulnerability management service, which enriches the vulnerability inventory."""

    path = "/configurations/avm"

    def get(self) -> AvmConfiguration:
        return AvmConfiguration.from_api(expect_object(self._http.get(self.path), "the AVM configuration"))

    def update(
        self,
        *,
        enabled: bool | None = None,
        token: str | None = None,
        http_proxy: str | None = None,
        https_proxy: str | None = None,
        proxy_username: str | None = None,
        proxy_password: str | None = None,
        enrichment_query_id: str | Unset | None = UNSET,
    ) -> AvmConfiguration:
        """Change the AVM configuration. Only the arguments given change; an empty string clears a proxy setting.

        Args:
            enrichment_query_id: A saved vulnerability query: only its records are enriched. ``None`` enriches
                every record.

        The stored proxy password is kept unless ``proxy_password`` is given, even when a proxy changes: give it
        again when pointing the platform at another proxy, or the platform would sign in there with the old one.
        """
        payload = compact(
            enabled=enabled,
            avm_token=token,
            http_proxy=http_proxy,
            https_proxy=https_proxy,
            proxy_username=proxy_username,
            proxy_password=proxy_password,
        )
        payload |= changes(enrichment_filter=enrichment_query_id)
        if not payload:
            raise ValueError("give at least one setting to change")
        return AvmConfiguration.from_api(
            expect_object(self._http.patch(self.path, json=payload), "the AVM configuration")
        )

    def test(self) -> str:
        """Reach the service with the stored configuration, and return the server's message.

        Raises ``BadRequestError`` with the reason when it cannot be reached.
        """
        # The test endpoint saves what it is sent first; an empty body changes nothing.
        answer = self._http.post(self.path, json={})
        return str(answer.get("detail") or "") if isinstance(answer, dict) else ""


class SyslogResource(Resource):
    """The syslog server the platform sends its activity to."""

    path = "/configurations/syslog"

    def get(self) -> SyslogConfiguration:
        return SyslogConfiguration.from_api(expect_object(self._http.get(self.path), "the syslog configuration"))

    def update(
        self,
        *,
        host: str | None = None,
        port: int | None = None,
        protocol: SyslogProtocol | None = None,
        send_user_activities: bool | None = None,
        send_discovery_logs: bool | None = None,
    ) -> SyslogConfiguration:
        """Change the syslog configuration. Only the arguments given change; an empty ``host`` turns syslog off."""
        payload = compact(
            host=host,
            port=port,
            protocol=protocol,
            send_user_activities=send_user_activities,
            send_discovery_logs=send_discovery_logs,
        )
        if not payload:
            raise ValueError("give at least one setting to change")
        return SyslogConfiguration.from_api(
            expect_object(self._http.patch(self.path, json=payload), "the syslog configuration")
        )

    def test(self) -> str:
        """Send a test message to the syslog server and return the server's answer."""
        data = self._http.post(self.path)
        return str(data.get("detail", "")) if isinstance(data, dict) else ""
