"""Export every device matching a query to a CSV file.

OCTOXLABS_URL=https://octox.example.com OCTOXLABS_TOKEN=... python examples/export_devices.py "OS.Type = windows"
"""

from __future__ import annotations

import csv
import sys

from octoxlabs import OctoxLabs, OctoxLabsError

FIELDS = ["Hostname", "IpAddresses", "OS.Type", "Adapters"]


def cell(record: dict[str, object], field: str) -> str:
    """The value of a dotted field such as ``OS.Type``, with lists joined."""
    value: object = record
    for part in field.split("."):
        value = value.get(part) if isinstance(value, dict) else None
    if isinstance(value, list):
        return ", ".join(map(str, value))
    return "" if value is None else str(value)


def main() -> int:
    query = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        with OctoxLabs.from_env() as octox:
            writer = csv.writer(sys.stdout)
            writer.writerow(FIELDS)
            for device in octox.inventory.devices.scroll(query, fields=FIELDS):
                writer.writerow(cell(device, field) for field in FIELDS)
    except OctoxLabsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
