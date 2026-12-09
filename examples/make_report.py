"""Make a CSV report of the devices matching a query, wait for it and download it.

    python examples/make_report.py "OS.Type = Linux" reports/

Reports are made in the background on the server and download as a zip of their files. The report stays on the
server, under Reports in the web interface, until it is deleted.

Reads the instance's address and the API token from OCTOXLABS_URL and OCTOXLABS_TOKEN.
"""

from __future__ import annotations

import sys
from pathlib import Path

from octoxlabs import OctoxLabs, OctoxLabsError, WaitTimeoutError
from octoxlabs.models import ReportStatus

FIELDS = ["Hostname", "IpAddresses", "OS.Type", "OS.Version"]


def main() -> int:
    if len(sys.argv) < 2:
        print(f"usage: python {sys.argv[0]} QUERY [DIRECTORY]", file=sys.stderr)
        return 2
    query = sys.argv[1]
    directory = Path(sys.argv[2] if len(sys.argv) > 2 else ".")
    directory.mkdir(parents=True, exist_ok=True)
    try:
        with OctoxLabs.from_env() as octox:
            report = octox.reports.create(
                f"Devices: {query or 'all'}", report_format="csv", query=query, fields=FIELDS
            )
            print(f"Report {report.id} is being made...", file=sys.stderr)
            report = octox.reports.wait(report.id, timeout=600)
            if report.status is not ReportStatus.DONE:
                print(f"error: report {report.id} ended as {report.status.name.lower()}", file=sys.stderr)
                return 1
            path = octox.reports.download(report.id, directory)
    except WaitTimeoutError:
        print("error: the report was not ready in 10 minutes; it goes on being made on the server", file=sys.stderr)
        return 1
    except OctoxLabsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(path)
    return 0


if __name__ == "__main__":
    sys.exit(main())
