"""Keep the access token in a file between runs, for scripts that start many times a minute.

    python examples/file_token_cache.py

The client exchanges the API token for a short-lived access token on its first request, and the server rate-limits
these exchanges. A script run often, from cron or a loop, would soon be refused: with this cache, runs within an
access token's lifetime reuse it and exchange nothing. The access token is a credential until it expires, so the
files are readable by their owner only.

This is a minimal POSIX implementation of the ``octoxlabs.TokenCache`` protocol: ``get``, ``set`` and ``delete``.

Reads the instance's address and the API token from OCTOXLABS_URL and OCTOXLABS_TOKEN.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
import time
from pathlib import Path

from octoxlabs import OctoxLabs, OctoxLabsError

CACHE_DIRECTORY = Path.home() / ".cache" / "octoxlabs-examples"


class FileTokenCache:
    """Access tokens in a private directory, one file per key."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def get(self, key: str) -> str | None:
        try:
            data = json.loads(self._path(key).read_text())
        except (OSError, ValueError):
            return None
        expires_at = data.get("expires_at")
        if expires_at is not None and expires_at <= time.time():
            return None
        token = data.get("access_token")
        return token if isinstance(token, str) else None

    def set(self, key: str, access_token: str, expires_at: float | None) -> None:
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        path = self._path(key)
        partial = path.with_suffix(".tmp")
        # Created readable by the owner only, then moved into place so a reader never sees half a file.
        descriptor = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "w") as file:
            json.dump({"access_token": access_token, "expires_at": expires_at}, file)
        partial.replace(path)

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def _path(self, key: str) -> Path:
        # The key holds no secret, but may hold characters that do not belong in a file name.
        return self.directory / f"{hashlib.sha256(key.encode()).hexdigest()}.json"


def main() -> int:
    try:
        with OctoxLabs.from_env(token_cache=FileTokenCache(CACHE_DIRECTORY)) as octox:
            user = octox.me()
    except OctoxLabsError as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    print(f"Signed in as {user.username}. Run again: the cached access token is reused until it expires.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
