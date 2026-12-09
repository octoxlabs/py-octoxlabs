"""Make the Health Check report of the platform as a PDF, and download it.

    python examples/health_check_report.py reports/
    python examples/health_check_report.py reports/ --last-days 7 30 90 --disk-insufficient

The Health Check report describes the platform itself rather than its records: its license, system resources,
discoveries, schedules, inventories and recent activity. It needs no query, and only administrators can make one.
``--last-days`` sets the windows of the inventories' average asset counts; ``--ram-insufficient`` and
``--disk-insufficient`` make the report say that the machine needs more memory or disk.

The report downloads as a zip holding the PDF, and stays on the server, under Reports, until it is deleted.

Reads the instance's address and the API token from OCTOXLABS_URL and OCTOXLABS_TOKEN.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from octoxlabs import OctoxLabs, OctoxLabsError, PermissionDeniedError, WaitTimeoutError
from octoxlabs.models import ReportStatus


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("directory", nargs="?", default=".", type=Path, help="where to save the zip")
    parser.add_argument("--last-days", nargs="+", type=int, default=[30, 60, 90], metavar="DAYS")
    parser.add_argument("--ram-insufficient", action="store_true", help="say the machine needs more memory")
    parser.add_argument("--disk-insufficient", action="store_true", help="say the machine needs more disk")
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=True)

    options = {
        "last_days": sorted(set(args.last_days)),
        "ram_sufficient": not args.ram_insufficient,
        "disk_sufficient": not args.disk_insufficient,
    }
    try:
        with OctoxLabs.from_env() as octox:
            report = octox.reports.create(
                "Health Check", report_format="pdf", template="health_check", options=options
            )
            print(f"Report {report.id} is being made...", file=sys.stderr)
            report = octox.reports.wait(report.id, timeout=900)
            if report.status is not ReportStatus.DONE:
                print(f"error: report {report.id} ended as {report.status.name.lower()}", file=sys.stderr)
                return 1
            path = octox.reports.download(report.id, args.directory)
    except PermissionDeniedError:
        print("error: only administrators can make the Health Check report", file=sys.stderr)
        return 1
    except WaitTimeoutError:
        print("error: the report was not ready in 15 minutes; it goes on being made on the server", file=sys.stderr)
        return 1
    except OctoxLabsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
