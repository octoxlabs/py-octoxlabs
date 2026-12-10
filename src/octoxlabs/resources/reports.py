"""Reports: files made from queries or dashboards, now or on a schedule."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator, Sequence
from datetime import time
from pathlib import Path
from typing import IO, Any, Final, Literal

from octoxlabs import _files
from octoxlabs._pagination import Page
from octoxlabs._waiting import wait_until
from octoxlabs.exceptions import InvalidResponseError
from octoxlabs.models import EVERY_DAY, Inventory, Report, ReportSchedule, ReportStatus
from octoxlabs.resources._base import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    ModelResource,
    bool_param,
    compact,
    expect_object,
)

__all__ = ["ReportFormat", "ReportSchedulesResource", "ReportTemplate", "ReportsResource"]

ReportFormat = Literal["csv", "pdf", "excel", "json"]
ReportTemplate = Literal[
    "query_report",
    "adapter_by_device",
    "vulnerability_by_device",
    "software_by_device",
    "device_by_software",
    "group_by",
    "vulnerable_software_by_device",
    "health_check",
    "cbom",
]

DOWNLOAD_PATH: Final = "/reports/download"
REPORTS_PATH: Final = "/reports/reports"
BULK_DOWNLOAD_PATH: Final = "/reports/download/bulk"
WEEKLY: Final = "weekly"
MONTHLY: Final = "monthly"
EVERY_WEEKS: Final = "interval_weeks"


class ReportsResource(ModelResource[Report]):
    """Reports the token's user can see: their own, public ones and ones shared with their groups."""

    path = "/reports/reports"
    parse = Report.from_api

    def list(
        self,
        *,
        status: ReportStatus | int | None = None,
        template: ReportTemplate | None = None,
        report_format: ReportFormat | None = None,
        inventory: Inventory | str | None = None,
        scheduled: bool | None = None,
        schedule_id: int | None = None,
        search: str | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[Report]:
        """List reports, newest first.

        Args:
            status: Only reports with this status.
            template: Only reports with a file of this template.
            report_format: Only reports with a file of this format.
            inventory: Only reports with a file of this inventory.
            scheduled: Only runs of schedules, or only reports made on demand.
            schedule_id: Only this schedule's reports: its initial report and its runs.
            search: Matches the title, the description, the recipients and the queries' and dashboards' names.
        """
        params = self._filters(status, template, report_format, inventory, scheduled, schedule_id, search)
        return self._list(page=page, size=size, params=params)

    def iter(
        self,
        *,
        status: ReportStatus | int | None = None,
        template: ReportTemplate | None = None,
        report_format: ReportFormat | None = None,
        inventory: Inventory | str | None = None,
        scheduled: bool | None = None,
        schedule_id: int | None = None,
        search: str | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[Report]:
        """Iterate over reports. Takes the filters of :meth:`list`."""
        params = self._filters(status, template, report_format, inventory, scheduled, schedule_id, search)
        return self._iter(page_size=page_size, params=params)

    def get(self, report_id: int) -> Report:
        return self._get(report_id)

    def create(
        self,
        title: str,
        *,
        report_format: ReportFormat,
        template: ReportTemplate = "query_report",
        query_ids: Sequence[str] | None = None,
        query: str | None = None,
        dashboard_ids: Sequence[int] | None = None,
        inventory: Inventory | str = Inventory.DEVICE,
        fields: Sequence[str] | None = None,
        discovery_id: int | None = None,
        description: str | None = None,
        options: dict[str, Any] | None = None,
        include_logo: bool | None = None,
        show_widget_details: bool | None = None,
        mail_to: Sequence[str] | None = None,
        mail_cc: Sequence[str] | None = None,
        mail_subject: str | None = None,
        mail_body: str | None = None,
    ) -> Report:
        """Make a report now. It is made in the background: :meth:`wait` for it, then :meth:`download` it.

        A report reads saved queries, a query, dashboards, or for some templates nothing; the server says what a
        template and a format need. ``csv`` and ``excel`` reports need a query.

        Args:
            report_format: ``csv``, ``pdf``, ``excel`` or ``json``; each template allows some of them.
            template: ``query_report`` lists records; the others group or join them, ``health_check`` reports on
                the platform itself (administrators only) and ``cbom`` exports PQC records as CycloneDX JSON.
            query_ids: Saved queries of ``inventory``.
            query: A query of ``inventory``, saved by the server as a temporary query.
            dashboard_ids: Dashboards to put in a PDF.
            inventory: The inventory the queries search.
            fields: The fields of the records; the server's default fields when omitted.
            discovery_id: The discovery to read; the last one by default.
            options: Options of the template, such as ``{"group_by_field": "OS.Type"}`` for ``group_by``.
            mail_to: Addresses to mail the report to once it is made; the server's SMTP settings send it.
            mail_cc: Addresses to copy the mail to.
            mail_subject: The mail's subject; ``Your report is ready`` when omitted.
            mail_body: The mail's text.
        """
        item = report_item(
            title=title,
            report_format=report_format,
            template=template,
            query_ids=query_ids,
            query=query,
            dashboard_ids=dashboard_ids,
            inventory=inventory,
            fields=fields,
            discovery_id=discovery_id,
            description=description,
            options=options,
            include_logo=include_logo,
            show_widget_details=show_widget_details,
        )
        mail = mail_fields(mail_to=mail_to, mail_cc=mail_cc, mail_subject=mail_subject, mail_body=mail_body)
        return self._create(compact(title=title, description=description, discovery=discovery_id, items=[item]) | mail)

    def wait(
        self,
        report_id: int,
        *,
        interval: float = 2,
        timeout: float | None = None,
        on_update: Callable[[Report], None] | None = None,
    ) -> Report:
        """Wait for a report to be made, and return it: check its ``status``.

        Raises:
            WaitTimeoutError: The report was not finished within ``timeout`` seconds; ``last`` holds it.
        """
        return wait_until(
            lambda: self.get(report_id),
            lambda report: report.is_finished,
            interval=interval,
            timeout=timeout,
            on_update=on_update,
            what=f"Report {report_id}",
        )

    def download(self, report_id: int, destination: str | os.PathLike[str] = ".", *, overwrite: bool = False) -> Path:
        """Save a finished report's file, and return its path. Reports download as a zip of their files.

        Args:
            destination: A directory to save the file in under the server's name for it, or a file path.
            overwrite: Replace a file that is there already.

        Raises:
            FileExistsError: The file is there and ``overwrite`` is false.
            NotFoundError: The report does not exist, or has no file yet.
        """
        with self._http.stream("GET", f"{DOWNLOAD_PATH}/{report_id}") as response:
            return _files.save(response, destination, fallback=f"report-{report_id}.zip", overwrite=overwrite)

    def download_to(self, report_id: int, file: IO[bytes]) -> str:
        """Write a finished report's file to ``file``, such as standard output, and return the server's name for it."""
        with self._http.stream("GET", f"{DOWNLOAD_PATH}/{report_id}") as response:
            return _files.copy(response, file, fallback=f"report-{report_id}.zip")

    def download_many(
        self, report_ids: Sequence[int], destination: str | os.PathLike[str] = ".", *, overwrite: bool = False
    ) -> Path:
        """Save the files of several finished reports as one zip, and return its path.

        Reports that are not finished, or that the token's user cannot see, are left out.

        Raises:
            NotFoundError: None of the reports has a file.
            FileExistsError: The file is there and ``overwrite`` is false.
        """
        body = {"report_ids": _unique_ids(report_ids)}
        with self._http.stream("POST", BULK_DOWNLOAD_PATH, json=body) as response:
            return _files.save(response, destination, fallback="octoxlabs-reports.zip", overwrite=overwrite)

    def download_many_to(self, report_ids: Sequence[int], file: IO[bytes]) -> str:
        """Write the files of several finished reports to ``file`` as one zip, and return the server's name for it."""
        body = {"report_ids": _unique_ids(report_ids)}
        with self._http.stream("POST", BULK_DOWNLOAD_PATH, json=body) as response:
            return _files.copy(response, file, fallback="octoxlabs-reports.zip")

    def delete(self, report_id: int) -> None:
        """Delete a report and its files. A schedule's initial report cannot be deleted: delete the schedule."""
        self._delete(report_id)

    @staticmethod
    def _filters(
        status: ReportStatus | int | None,
        template: str | None,
        report_format: str | None,
        inventory: Inventory | str | None,
        scheduled: bool | None,
        schedule_id: int | None,
        search: str | None,
    ) -> dict[str, Any]:
        return compact(
            status=int(status) if status is not None else None,
            template=template,
            report_format=report_format,
            inventory=Inventory(inventory).report_name if inventory is not None else None,
            scheduled=bool_param(scheduled),
            schedule=schedule_id,
            search=search or None,
        )


class ReportSchedulesResource(ModelResource[ReportSchedule]):
    """Schedules that make a report again and again, from their initial report.

    A schedule runs weekly on some days, monthly on the first of a weekday, or every so many weeks on a weekday,
    at a time of day in the server's time zone. Days are numbered 0 for Sunday to 6 for Saturday.
    """

    path = "/reports/schedules"
    parse = ReportSchedule.from_api

    def list(self, *, search: str | None = None, page: int = 1, size: int = DEFAULT_PAGE_SIZE) -> Page[ReportSchedule]:
        return self._list(page=page, size=size, params=compact(search=search or None))

    def iter(self, *, search: str | None = None, page_size: int = MAX_PAGE_SIZE) -> Iterator[ReportSchedule]:
        return self._iter(page_size=page_size, params=compact(search=search or None))

    def get(self, schedule_id: int) -> ReportSchedule:
        return self._get(schedule_id)

    def create(
        self,
        title: str,
        *,
        at: time,
        days: Sequence[int],
        every_weeks: int | None = None,
        monthly: bool = False,
        name: str | None = None,
        report_format: ReportFormat,
        template: ReportTemplate = "query_report",
        query_ids: Sequence[str] | None = None,
        query: str | None = None,
        dashboard_ids: Sequence[int] | None = None,
        inventory: Inventory | str = Inventory.DEVICE,
        fields: Sequence[str] | None = None,
        description: str | None = None,
        options: dict[str, Any] | None = None,
        include_logo: bool | None = None,
        show_widget_details: bool | None = None,
        mail_to: Sequence[str] | None = None,
        mail_cc: Sequence[str] | None = None,
        mail_subject: str | None = None,
        mail_body: str | None = None,
    ) -> ReportSchedule:
        """Schedule a report. Its initial report is made at once, and each run copies it.

        Args:
            title: The reports' title.
            at: The time of day, in the server's time zone.
            days: The days of the week to run on, 0 for Sunday to 6 for Saturday. A schedule that runs monthly or
                every so many weeks takes one day.
            every_weeks: Run every this many weeks, on the one day of ``days``.
            monthly: Run on the first of the day of ``days`` in each month, such as the first Monday.
            name: The schedule's name; ``title`` when omitted.

        The other arguments are those of :meth:`ReportsResource.create`. A scheduled report always reads the most
        recent discovery.
        """
        timing = _timing(at=at, days=days, every_weeks=every_weeks, monthly=monthly)
        item = report_item(
            title=title,
            report_format=report_format,
            template=template,
            query_ids=query_ids,
            query=query,
            dashboard_ids=dashboard_ids,
            inventory=inventory,
            fields=fields,
            discovery_id=None,
            description=description,
            options=options,
            include_logo=include_logo,
            show_widget_details=show_widget_details,
        )
        body = compact(title=title, description=description, items=[item]) | mail_fields(
            mail_to=mail_to, mail_cc=mail_cc, mail_subject=mail_subject, mail_body=mail_body
        )
        body["new_schedule"] = {"name": name or title, **timing}
        report = Report.from_api(expect_object(self._http.post(REPORTS_PATH, json=body), "a report"))
        if report.schedule_id is None:
            raise InvalidResponseError(f"POST {REPORTS_PATH} made report {report.id} without its schedule")
        return self.get(report.schedule_id)

    def update(
        self,
        schedule_id: int,
        *,
        name: str | None = None,
        at: time | None = None,
        days: Sequence[int] | None = None,
        every_weeks: int | None = None,
        monthly: bool | None = None,
        enabled: bool | None = None,
    ) -> ReportSchedule:
        """Change a schedule: its name, when it runs, and whether it runs. Only the arguments given change.

        ``days``, ``every_weeks`` and ``monthly`` together say how often it runs: giving any of them sets the kind
        of schedule again, weekly unless ``every_weeks`` or ``monthly`` is given. What a run makes is its initial
        report's; change that report in the web interface.
        """
        current = self.get(schedule_id)
        if days is None and every_weeks is None and monthly is None:
            timing = _timing(
                at=at or current.at or time(),
                days=current.days,
                every_weeks=current.interval_weeks if current.schedule_type == EVERY_WEEKS else None,
                monthly=current.schedule_type == MONTHLY,
            )
        else:
            timing = _timing(
                at=at or current.at or time(),
                days=current.days if days is None else days,
                every_weeks=every_weeks,
                monthly=bool(monthly),
            )
        # The server checks the whole schedule on every change, and turns a schedule left without "enabled" on.
        payload = {
            "name": current.name if name is None else name,
            **timing,
            "enabled": current.enabled if enabled is None else enabled,
        }
        return self.parse(expect_object(self._http.put(self._detail_path(schedule_id), json=payload), "a schedule"))

    def delete(self, schedule_id: int) -> None:
        """Delete a schedule, with its initial report. The reports it made stay."""
        self._delete(schedule_id)


def report_item(
    *,
    title: str,
    report_format: str,
    template: str,
    query_ids: Sequence[str] | None,
    query: str | None,
    dashboard_ids: Sequence[int] | None,
    inventory: Inventory | str,
    fields: Sequence[str] | None,
    discovery_id: int | None,
    description: str | None,
    options: dict[str, Any] | None,
    include_logo: bool | None,
    show_widget_details: bool | None,
) -> dict[str, Any]:
    """The file a report makes, as the server takes it."""
    return compact(
        title=title,
        description=description,
        discovery=discovery_id,
        template=template,
        report_format=report_format,
        queries=list(dict.fromkeys(query_ids)) if query_ids else None,
        temporary_query=query,
        dashboards=list(dict.fromkeys(dashboard_ids)) if dashboard_ids else None,
        inventory=Inventory(inventory).report_name,
        report_fields=list(dict.fromkeys(fields)) if fields else None,
        options=options,
        include_logo=include_logo,
        show_widget_details=show_widget_details,
    )


def mail_fields(
    *,
    mail_to: Sequence[str] | None,
    mail_cc: Sequence[str] | None,
    mail_subject: str | None,
    mail_body: str | None,
) -> dict[str, Any]:
    if mail_cc and not mail_to:
        raise ValueError("mail_cc needs mail_to")
    return compact(
        mail_recipient=list(dict.fromkeys(mail_to)) if mail_to else None,
        mail_cc_recipient=list(dict.fromkeys(mail_cc)) if mail_cc else None,
        mail_subject=mail_subject or None,
        mail_body=mail_body or None,
    )


def _timing(*, at: time, days: Sequence[int], every_weeks: int | None, monthly: bool) -> dict[str, Any]:
    """When a schedule runs, as the server takes it."""
    chosen = sorted(set(days))
    if not chosen or not all(day in EVERY_DAY for day in chosen):
        raise ValueError("days must be one or more of 0 (Sunday) to 6 (Saturday)")
    if every_weeks is not None and monthly:
        raise ValueError("give every_weeks or monthly, not both")
    if every_weeks is not None and every_weeks < 1:
        raise ValueError("every_weeks must be 1 or more")
    schedule_type = EVERY_WEEKS if every_weeks is not None else MONTHLY if monthly else WEEKLY
    if schedule_type != WEEKLY and len(chosen) != 1:
        raise ValueError(f"a schedule that runs {'monthly' if monthly else 'every few weeks'} takes one day")
    return {
        "schedule_type": schedule_type,
        "days": ",".join(map(str, chosen)),
        "start_time": at.strftime("%H:%M:%S"),
        "interval_weeks": every_weeks,
    }


def _unique_ids(report_ids: Sequence[int]) -> list[int]:
    ids = list(dict.fromkeys(report_ids))
    if not ids:
        raise ValueError("give at least one report id")
    return ids
