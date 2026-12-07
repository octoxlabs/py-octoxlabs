"""Keeping access tokens between processes.

The SDK exchanges the API token for an access token that is valid for a few minutes. The server limits how often
the exchange may happen, so a program that starts often, such as a command-line tool, should keep the access
token between runs instead of exchanging the API token every time. Pass a :class:`TokenCache` to the client for
that::

    octox = OctoxLabs(url=..., token=..., token_cache=MyCache())

Without a cache, the client keeps the access token in memory for its own lifetime.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

__all__ = ["TokenCache"]


@runtime_checkable
class TokenCache(Protocol):
    """Storage for access tokens, keyed by an opaque string.

    The key is derived from the API's URL and a hash of the API token; it never contains the token itself. The
    access token is a credential until it expires: store it where only its owner can read it.

    The client never lets a cache failure stop a request: an exception from a cache method is logged and the
    client goes on as if the cache were empty.
    """

    def get(self, key: str) -> str | None:
        """The access token stored under ``key``, or ``None``."""

    def set(self, key: str, access_token: str, expires_at: float | None) -> None:
        """Store an access token; ``expires_at`` is a Unix timestamp, or ``None`` when unknown."""

    def delete(self, key: str) -> None:
        """Forget the access token under ``key``, because the server refused it."""
