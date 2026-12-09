"""Show the most recent discovery and how many records each inventory holds.

    python examples/inventory_summary.py

Reads the instance's address and the API token from OCTOXLABS_URL and OCTOXLABS_TOKEN. The counts come from the
most recent completed discovery. ``count()`` asks the server for the number of matches without fetching them.
"""

from __future__ import annotations

import sys

from octoxlabs import OctoxLabs, OctoxLabsError, PermissionDeniedError


def main() -> int:
    try:
        with OctoxLabs.from_env() as octox:
            discovery = octox.discoveries.last()
            if discovery is None:
                print("No discovery has run yet.")
                return 0
            ended = f"{discovery.ended_at:%Y-%m-%d %H:%M}" if discovery.ended_at else "not yet"
            print(f"Discovery {discovery.id}: {discovery.status.name.lower()}, ended {ended}\n")
            for inventory in octox.inventory:
                try:
                    count = str(inventory.count())
                except PermissionDeniedError:
                    count = "no permission"
                print(f"{inventory.inventory.value:<15} {count:>13}")
    except OctoxLabsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
