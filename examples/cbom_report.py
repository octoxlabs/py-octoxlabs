"""Export the cryptographic assets of the PQC Inventory as a CycloneDX 1.6 CBOM.

    python examples/cbom_report.py                                         # the whole PQC Inventory
    python examples/cbom_report.py --query "QuantumRisk IN [[broken, vulnerable]]" -o vulnerable.cdx.json
    python examples/cbom_report.py --query-id 0fe80262-dab7

A CBOM (Cryptography Bill of Materials) lists certificates, keys, algorithms and protocols in the CycloneDX format,
for tools that track the move to post-quantum cryptography. The ``cbom`` template is the only one that makes JSON. A
query or a saved query of the PQC Inventory narrows the export; without one, every record is in it.

The report is made on the server and stays there, under Reports, until it is deleted. This script saves the
CycloneDX document itself, taken out of the zip the report downloads as.

Reads the instance's address and the API token from OCTOXLABS_URL and OCTOXLABS_TOKEN.
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import zipfile
from pathlib import Path

from octoxlabs import OctoxLabs, OctoxLabsError, WaitTimeoutError
from octoxlabs.models import Inventory, ReportStatus


def cyclonedx_document(download: bytes) -> bytes:
    """The CycloneDX JSON in a downloaded report: the file itself, or the ``.cdx.json`` file of a zip."""
    if not zipfile.is_zipfile(io.BytesIO(download)):
        return download
    with zipfile.ZipFile(io.BytesIO(download)) as archive:
        names = [name for name in archive.namelist() if name.endswith(".json")]
        if not names:
            raise ValueError("the report holds no JSON file")
        return archive.read(names[0])


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--query", help="a query of the PQC Inventory")
    source.add_argument("--query-id", help="the id of a saved query of the PQC Inventory")
    parser.add_argument("-o", "--output", type=Path, default=Path("cbom.cdx.json"), help="where to save the CBOM")
    args = parser.parse_args()

    try:
        with OctoxLabs.from_env() as octox:
            report = octox.reports.create(
                "CBOM",
                report_format="json",
                template="cbom",
                inventory=Inventory.CRYPTOGRAPHY,
                query=args.query,
                query_ids=[args.query_id] if args.query_id else None,
            )
            print(f"Report {report.id} is being made...", file=sys.stderr)
            report = octox.reports.wait(report.id, timeout=600)
            if report.status is not ReportStatus.DONE:
                print(f"error: report {report.id} ended as {report.status.name.lower()}", file=sys.stderr)
                return 1
            download = io.BytesIO()
            octox.reports.download_to(report.id, download)
    except WaitTimeoutError:
        print("error: the report was not ready in 10 minutes; it goes on being made on the server", file=sys.stderr)
        return 1
    except OctoxLabsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1

    document = cyclonedx_document(download.getvalue())
    args.output.write_bytes(document)
    bom = json.loads(document)
    components = bom.get("components") or []
    print(f"{args.output}: CycloneDX {bom.get('specVersion')}, {len(components)} components")
    return 0


if __name__ == "__main__":
    sys.exit(main())
