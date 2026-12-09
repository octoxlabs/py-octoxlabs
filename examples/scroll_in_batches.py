"""Read the devices matching a query one batch per run, the way a playbook or a scheduled job would.

    python examples/scroll_in_batches.py "OS.Type = Windows"
    python examples/scroll_in_batches.py "OS.Type = Windows" <scroll_id from the previous run>

Each run prints one batch as JSON, with the ``scroll_id`` that fetches the next one; an empty batch means the scroll
is over. ``scroll_page()`` keeps nothing between runs, so each run can be a separate process. The server keeps a
scroll for two minutes between batches. Within one process, ``scroll()`` is simpler: it iterates over every match.

Reads the instance's address and the API token from OCTOXLABS_URL and OCTOXLABS_TOKEN.
"""

from __future__ import annotations

import json
import sys

from octoxlabs import OctoxLabs, OctoxLabsError, ScrollExpiredError

FIELDS = ["Hostname", "IpAddresses", "OS.Type"]
BATCH_SIZE = 100


def main() -> int:
    query = sys.argv[1] if len(sys.argv) > 1 else ""
    scroll_id = sys.argv[2] if len(sys.argv) > 2 else None
    try:
        with OctoxLabs.from_env() as octox:
            batch = octox.inventory.devices.scroll_page(
                query, scroll_id=scroll_id, fields=FIELDS, batch_size=BATCH_SIZE
            )
    except ScrollExpiredError:
        print("error: the scroll has expired; start again without a scroll id", file=sys.stderr)
        return 1
    except OctoxLabsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(json.dumps({"count": batch.count, "devices": batch.items, "scroll_id": batch.scroll_id}, indent=2))
    if batch.has_next:
        print(f"Next batch: python {sys.argv[0]} {json.dumps(query)} {batch.scroll_id}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
