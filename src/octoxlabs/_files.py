"""Saving files the server sends: under its name for them, made safe, without leaving half a file behind."""

from __future__ import annotations

import errno
import os
import re
from pathlib import Path
from typing import IO, TYPE_CHECKING, Final

if TYPE_CHECKING:
    import requests

CHUNK_SIZE: Final = 64 * 1024
_FILE_NAME = re.compile(r"""filename\*?=(?:UTF-8'')?"?([^";]+)"?""", re.IGNORECASE)
# Characters no file name may hold on Windows; the server takes some names from titles users write.
_UNSAFE_CHARACTERS = re.compile(r'[<>:"|?*/\\\x00-\x1f]')
_RESERVED_NAMES: Final = frozenset(
    {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)), *(f"LPT{n}" for n in range(1, 10))}
)


def file_name(content_disposition: str | None, fallback: str) -> str:
    """The name the server gives the file, made safe on every platform, or ``fallback``.

    Path separators and characters Windows refuses become ``_``, so the file stays in the directory it is saved
    in, and leading and trailing dots and spaces go.
    """
    match = _FILE_NAME.search(content_disposition or "")
    name = match[1].strip() if match else ""
    name = _UNSAFE_CHARACTERS.sub("_", name).strip(" .")
    if not name.strip("."):
        return fallback
    if name.split(".")[0].upper() in _RESERVED_NAMES:
        name = f"_{name}"
    return name


def save(response: requests.Response, destination: str | os.PathLike[str], *, fallback: str, overwrite: bool) -> Path:
    """Save a streamed response in ``destination``: a directory, under the server's name, or a file path.

    The file is written beside its target first and moved into place once whole.

    Raises:
        FileExistsError: The file is there and ``overwrite`` is false.
    """
    target = Path(destination)
    if target.is_dir():
        target = target / file_name(response.headers.get("Content-Disposition"), fallback)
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


def copy(response: requests.Response, file: IO[bytes], *, fallback: str) -> str:
    """Write a streamed response to ``file``, and return the server's name for it."""
    for chunk in response.iter_content(CHUNK_SIZE):
        file.write(chunk)
    return file_name(response.headers.get("Content-Disposition"), fallback)
