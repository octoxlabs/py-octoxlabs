"""Print the data behind a dashboard's charts, to draw them in another tool.

    python examples/dashboard_data.py 2
    python examples/dashboard_data.py 2 --discovery 150    # as saved when discovery 150 finished

Charts and widgets are the server's JSON objects as they are, since what their data holds depends on their type.
Charts built from saved queries have one row per query, with its label and count; group-by charts have one bucket
per value of a field, with its ``key`` and ``doc_count``; widgets carry ``widget_data``.

Reads the instance's address and the API token from OCTOXLABS_URL and OCTOXLABS_TOKEN.
"""

from __future__ import annotations

import argparse
import json
import sys

from octoxlabs import NotFoundError, OctoxLabs, OctoxLabsError


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("dashboard_id", type=int)
    parser.add_argument("--discovery", type=int, help="the data saved for this discovery")
    args = parser.parse_args()
    try:
        with OctoxLabs.from_env() as octox:
            data = octox.dashboards.data(args.dashboard_id, discovery_id=args.discovery)
    except NotFoundError:
        print(f"error: no dashboard {args.dashboard_id} that you can see, or no such discovery", file=sys.stderr)
        return 1
    except OctoxLabsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    print(f"# {data.dashboard.name}")
    for chart in data.charts:
        print(f"\n{chart.get('name')} ({chart.get('chart_type')}), total {chart.get('total_count')}")
        for row in chart.get("rows") or []:
            print(f"  {row.get('label')}: {row.get('count')}")
        for bucket in chart.get("group_by_data") or []:
            print(f"  {bucket.get('key')}: {bucket.get('doc_count')}")
    for widget in data.widgets:
        summary = json.dumps(widget.get("widget_data"))
        if len(summary) > 100:
            summary = summary[:100] + "..."
        print(f"\nWidget {widget.get('title') or widget.get('slug')}: {summary}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
