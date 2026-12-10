"""Moving settings between installations: export records of a kind as a JSON file, and import such a file.

An export file holds ``export_type`` and ``results``, as the web interface's Export/Import writes it. Importing
creates the records in the background; a saved query in the file whose id the installation has already is
updated with the file's version, and restored when it was deleted.
"""

from __future__ import annotations

import json
import math
import os
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import IO, Any, Final

from octoxlabs import _files
from octoxlabs._http import Form
from octoxlabs._waiting import wait_until
from octoxlabs.exceptions import NotFoundError
from octoxlabs.models import JSON, ImportJob
from octoxlabs.resources._base import Resource, expect_object, path_segment

__all__ = ["EXPORT_TYPES", "MAX_IMPORT_SIZE", "ExportImportResource", "check_export", "query_ids_in"]

EXPORT_TYPES: Final = (
    "dashboards",
    "queries",
    "workflows",
    "profiles",
    "policies",
    "report_schedules",
    "tags",
    "notes",
    "groups",
    "users",
)
"""The kinds of records that can be exported and imported."""

PATH: Final = "/export-import"
UPLOAD_PATH: Final = "/upload"
MAX_IMPORT_SIZE: Final = 50 * 1024 * 1024
"""The largest file the server takes."""
QUEUE_GRACE: Final = 60
"""Seconds a new import may be unknown to the server, until a worker picks it up."""
CHUNK_SIZE: Final = 4 * 1024 * 1024
"""Files larger than this go up in chunks of this size; the server's proxy refuses bodies above 5 MB."""


def check_export(data: Any) -> JSON:
    """The export ``data`` as a dict, after the checks the server makes before it imports anything.

    Raises:
        ValueError: It is not an export: it must hold only ``export_type``, a known kind, and ``results``, a list
            of objects.
    """
    if not isinstance(data, dict) or set(data) != {"export_type", "results"}:
        raise ValueError("an export holds only export_type and results")
    if data["export_type"] not in EXPORT_TYPES:
        raise ValueError(f"unknown export_type {data['export_type']!r}; use {', '.join(EXPORT_TYPES)}")
    results = data["results"]
    if not isinstance(results, list) or not all(isinstance(item, dict) for item in results):
        raise ValueError("results must be a list of objects")
    return data


def query_ids_in(data: Any) -> set[str]:
    """The ids of the saved queries an export holds, at any depth: dashboards and queries bring those they use."""
    found: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            if {"id", "name", "text", "type"} <= value.keys() and isinstance(value["id"], str):
                found.add(value["id"])
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(data)
    return found


class ExportImportResource(Resource):
    """Export records of a kind as a JSON file, and import such a file. Needs the ``export_import_data``
    permission."""

    def export(
        self,
        export_type: str,
        *,
        ids: Sequence[int | str] | None = None,
        include_asset_ids: bool = False,
        include_tags: bool = True,
    ) -> JSON:
        """Export records, and return the file's content.

        Args:
            export_type: One of :data:`EXPORT_TYPES`.
            ids: Only these records; every record of the kind when omitted.
            include_asset_ids: Keep the records tags are attached to by hand.
            include_tags: Keep the tags of saved queries.
        """
        body = self._export_body(export_type, ids, include_asset_ids, include_tags)
        return expect_object(self._http.post(f"{PATH}/export", json=body), "an export")

    def export_file(
        self,
        export_type: str,
        destination: str | os.PathLike[str] = ".",
        *,
        ids: Sequence[int | str] | None = None,
        include_asset_ids: bool = False,
        include_tags: bool = True,
        overwrite: bool = False,
    ) -> Path:
        """Export records to a file, and return its path. Takes the arguments of :meth:`export`.

        Args:
            destination: A directory to save the file in under the server's name for it, or a file path.
            overwrite: Replace a file that is there already.

        Raises:
            FileExistsError: The file is there and ``overwrite`` is false.
        """
        body = self._export_body(export_type, ids, include_asset_ids, include_tags)
        with self._http.stream("POST", f"{PATH}/export", json=body) as response:
            return _files.save(response, destination, fallback=f"{export_type}.json", overwrite=overwrite)

    def export_to(
        self,
        export_type: str,
        file: IO[bytes],
        *,
        ids: Sequence[int | str] | None = None,
        include_asset_ids: bool = False,
        include_tags: bool = True,
    ) -> str:
        """Write an export to ``file``, and return the server's name for it. Takes the arguments of :meth:`export`."""
        body = self._export_body(export_type, ids, include_asset_ids, include_tags)
        with self._http.stream("POST", f"{PATH}/export", json=body) as response:
            return _files.copy(response, file, fallback=f"{export_type}.json")

    def import_file(
        self, path: str | os.PathLike[str], *, on_upload: Callable[[int, int], None] | None = None
    ) -> ImportJob:
        """Start importing an export file, and return the job: follow it with :meth:`wait_import`.

        Args:
            on_upload: Called with the bytes sent and the file's size after each chunk of a large file.

        Raises:
            ValueError: The file is not an export, or is larger than :data:`MAX_IMPORT_SIZE`.
        """
        path = Path(path)
        content = path.read_bytes()
        name = path.name if path.suffix == ".json" else f"{path.name}.json"
        return self._import(content, name, on_upload)

    def import_data(
        self,
        data: Mapping[str, Any],
        *,
        filename: str = "import.json",
        on_upload: Callable[[int, int], None] | None = None,
    ) -> ImportJob:
        """Start importing an export held in memory, as :meth:`export` returns it. See :meth:`import_file`."""
        content = json.dumps(data, ensure_ascii=False).encode()
        return self._import(content, filename, on_upload)

    def import_status(self, job_id: str) -> ImportJob:
        """The state of an import. The server forgets it a while after it ends: then it raises ``NotFoundError``."""
        data = self._http.get(f"{PATH}/import/status/{path_segment(job_id)}")
        return ImportJob.from_api(expect_object(data, "an import"))

    def wait_import(
        self,
        job_id: str,
        *,
        interval: float = 2,
        timeout: float | None = None,
        on_update: Callable[[ImportJob], None] | None = None,
    ) -> ImportJob:
        """Wait for an import to end, and return it: check its ``status``, ``failed`` and ``errors``.

        Until a worker picks the job up the server does not know it yet: for up to :data:`QUEUE_GRACE` seconds the
        job shows as ``queued`` rather than not found.

        Raises:
            WaitTimeoutError: It did not end within ``timeout`` seconds; ``last`` holds it.
            NotFoundError: The server does not know the job, or forgot it.
        """
        started = time.monotonic()
        seen = False

        def read() -> ImportJob:
            nonlocal seen
            try:
                job = self.import_status(job_id)
            except NotFoundError:
                if seen or time.monotonic() - started > QUEUE_GRACE:
                    raise
                return ImportJob.from_api({"job_id": job_id, "status": "queued", "phase": "queued"})
            seen = True
            return job

        return wait_until(
            read,
            lambda job: job.is_finished,
            interval=interval,
            timeout=timeout,
            on_update=on_update,
            what=f"Import {job_id}",
        )

    # -- Helpers --------------------------------------------------------------------------------------------------

    @staticmethod
    def _export_body(
        export_type: str, ids: Sequence[int | str] | None, include_asset_ids: bool, include_tags: bool
    ) -> dict[str, Any]:
        if export_type not in EXPORT_TYPES:
            raise ValueError(f"unknown export type {export_type!r}; use {', '.join(EXPORT_TYPES)}")
        body: dict[str, Any] = {
            "export_type": export_type,
            "include_asset_ids": include_asset_ids,
            "enable_tag_export": include_tags,
        }
        if ids:
            body["export_ids"] = list(dict.fromkeys(ids))
        return body

    def _import(self, content: bytes, name: str, on_upload: Callable[[int, int], None] | None) -> ImportJob:
        try:
            check_export(json.loads(content))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise ValueError(f"not a JSON file: {error}") from None
        if len(content) > MAX_IMPORT_SIZE:
            raise ValueError(f"the file is larger than {MAX_IMPORT_SIZE // (1024 * 1024)} MB, which the server takes")
        if len(content) <= CHUNK_SIZE:
            form = Form(files={"file": (name, content, "application/json")})
            answer = self._http.request("POST", f"{PATH}/import", form=form)
        else:
            upload_id = self._upload(content, name, on_upload)
            answer = self._http.post(f"{PATH}/import", json={"upload_id": upload_id})
        return ImportJob.from_api(expect_object(answer, "an import"))

    def _upload(self, content: bytes, name: str, on_upload: Callable[[int, int], None] | None) -> str:
        chunks = list(_chunks(content))
        started = self._http.post(
            f"{UPLOAD_PATH}/initiate", json={"filename": name, "total_size": len(content), "total_chunks": len(chunks)}
        )
        upload_id = str(expect_object(started, "an upload")["upload_id"])
        sent = 0
        for index, chunk in enumerate(chunks):
            form = Form(
                fields={"upload_id": upload_id, "chunk_index": str(index)},
                files={"chunk": (f"{name}.part{index}", chunk, "application/octet-stream")},
            )
            self._http.request("POST", f"{UPLOAD_PATH}/chunk", form=form)
            sent += len(chunk)
            if on_upload is not None:
                on_upload(sent, len(content))
        return upload_id


def _chunks(content: bytes) -> Iterator[bytes]:
    for index in range(math.ceil(len(content) / CHUNK_SIZE)):
        yield content[index * CHUNK_SIZE : (index + 1) * CHUNK_SIZE]
