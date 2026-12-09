"""Reports: files made from queries or dashboards, now or on a schedule."""

from __future__ import annotations

import errno
import os
import re
from collections.abc import Callable, Iterator, Sequence
from pathlib import Path
from typing import IO, Any, Final, Literal

from octoxlabs._pagination import Page
from octoxlabs._waiting import wait_until
from octoxlabs.models import Inventory, Report, ReportSchedule, ReportStatus
from octoxlabs.resources._base import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, ModelResource, bool_param, compact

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
CHUNK_SIZE: Final = 64 * 1024
_FILE_NAME = re.compile(r"""filename\*?=(?:UTF-8'')?"?([^";]+)"?""", re.IGNORECASE)


# Characters no file name may hold on Windows; the server takes report names from their titles.
_UNSAFE_CHARACTERS = re.compile(r'[<>:"|?*\x00-\x1f]')
_RESERVED_NAMES: Final = frozenset(
    {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)), *(f"LPT{n}" for n in range(1, 10))}
)


def _file_name(content_disposition: str | None, report_id: int) -> str:
    """The name the server gives the file, made safe on every platform, or a name of the report's id.

    Directories are dropped, characters Windows refuses become ``_``, and trailing dots and spaces go.
    """
    match = _FILE_NAME.search(content_disposition or "")
    name = re.split(r"[/\\]", match[1].strip())[-1] if match else ""
    name = _UNSAFE_CHARACTERS.sub("_", name).rstrip(" .")
    if not name.strip("."):
        return f"report-{report_id}.zip"
    if name.split(".")[0].upper() in _RESERVED_NAMES:
        name = f"_{name}"
    return name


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
            search: Matches the title, the description, the recipients and the queries' and dashboards' names.
        """
        params = self._filters(status, template, report_format, inventory, scheduled, search)
        return self._list(page=page, size=size, params=params)

    def iter(
        self,
        *,
        status: ReportStatus | int | None = None,
        template: ReportTemplate | None = None,
        report_format: ReportFormat | None = None,
        inventory: Inventory | str | None = None,
        scheduled: bool | None = None,
        search: str | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[Report]:
        """Iterate over reports. Takes the filters of :meth:`list`."""
        params = self._filters(status, template, report_format, inventory, scheduled, search)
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
        """
        item = compact(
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
        return self._create(compact(title=title, description=description, discovery=discovery_id, items=[item]))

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
        target = Path(destination)
        with self._http.stream("GET", f"{DOWNLOAD_PATH}/{report_id}") as response:
            if target.is_dir():
                target = target / _file_name(response.headers.get("Content-Disposition"), report_id)
            if target.exists() and not overwrite:
                raise FileExistsError(errno.EEXIST, "The file exists; pass overwrite=True to replace it", str(target))
            partial = target.with_name(f".{target.name}.part")
            try:
                with partial.open("wb") as file:
                    for chunk in response.iter_content(CHUNK_SIZE):
                        file.write(chunk)
                partial.replace(target)
            finally:
                partial.unlink(missing_ok=True)
        return target

    def download_to(self, report_id: int, file: IO[bytes]) -> str:
        """Write a finished report's file to ``file``, such as standard output, and return the server's name for it."""
        with self._http.stream("GET", f"{DOWNLOAD_PATH}/{report_id}") as response:
            for chunk in response.iter_content(CHUNK_SIZE):
                file.write(chunk)
            return _file_name(response.headers.get("Content-Disposition"), report_id)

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
        search: str | None,
    ) -> dict[str, Any]:
        return compact(
            status=int(status) if status is not None else None,
            template=template,
            report_format=report_format,
            inventory=Inventory(inventory).report_name if inventory is not None else None,
            scheduled=bool_param(scheduled),
            search=search or None,
        )


class ReportSchedulesResource(ModelResource[ReportSchedule]):
    """Schedules that make a report again, from their initial report. Read-only here."""

    path = "/reports/schedules"
    parse = ReportSchedule.from_api

    def list(self, *, search: str | None = None, page: int = 1, size: int = DEFAULT_PAGE_SIZE) -> Page[ReportSchedule]:
        return self._list(page=page, size=size, params=compact(search=search or None))

    def iter(self, *, search: str | None = None, page_size: int = MAX_PAGE_SIZE) -> Iterator[ReportSchedule]:
        return self._iter(page_size=page_size, params=compact(search=search or None))

    def get(self, schedule_id: int) -> ReportSchedule:
        return self._get(schedule_id)
