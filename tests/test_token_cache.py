from __future__ import annotations

import logging

import pytest
import responses
from responses import matchers

from octoxlabs import OctoxLabs, TokenCache
from tests.conftest import API_TOKEN, BASE_URL, INSTANCE_URL, TOKEN_URL, make_jwt

PING_URL = f"{BASE_URL}/api/ping"


class MemoryCache:
    """A token cache shared between clients, standing in for one that outlives the process."""

    def __init__(self) -> None:
        self.tokens: dict[str, str] = {}
        self.expiries: dict[str, float | None] = {}

    def get(self, key: str) -> str | None:
        return self.tokens.get(key)

    def set(self, key: str, access_token: str, expires_at: float | None) -> None:
        self.tokens[key] = access_token
        self.expiries[key] = expires_at

    def delete(self, key: str) -> None:
        self.tokens.pop(key, None)


class BrokenCache:
    def get(self, key: str) -> str | None:
        raise OSError("disk full")

    def set(self, key: str, access_token: str, expires_at: float | None) -> None:
        raise OSError("disk full")

    def delete(self, key: str) -> None:
        raise OSError("disk full")


def new_client(cache: TokenCache) -> OctoxLabs:
    return OctoxLabs(url=INSTANCE_URL, token=API_TOKEN, token_cache=cache)


def bearer(token: str) -> list[object]:
    return [matchers.header_matcher({"Authorization": f"Bearer {token}"})]


def test_memory_cache_satisfies_the_protocol() -> None:
    assert isinstance(MemoryCache(), TokenCache)


def test_cached_access_token_is_reused_by_a_new_client(mocked: responses.RequestsMock) -> None:
    cache = MemoryCache()
    access = make_jwt()
    exchange = mocked.post(TOKEN_URL, json={"access": access}, status=201)
    mocked.get(PING_URL, json={"pong": "ok"}, match=bearer(access))

    with new_client(cache) as first:
        first.ping()
    with new_client(cache) as second:
        second.ping()

    assert exchange.call_count == 1
    [key] = cache.tokens
    assert API_TOKEN not in key
    assert cache.expiries[key] is not None


def test_cache_keys_differ_by_token_and_url(mocked: responses.RequestsMock) -> None:
    cache = MemoryCache()
    mocked.post(TOKEN_URL, json={"access": make_jwt()}, status=201)
    mocked.post("https://other.test/api/api/token/token", json={"access": make_jwt()}, status=201)
    mocked.get(PING_URL, json={"pong": "ok"})
    mocked.get("https://other.test/api/api/ping", json={"pong": "ok"})

    OctoxLabs(url=INSTANCE_URL, token="one", token_cache=cache).ping()
    OctoxLabs(url=INSTANCE_URL, token="two", token_cache=cache).ping()
    OctoxLabs(url="https://other.test", token="one", token_cache=cache).ping()

    assert len(cache.tokens) == 3


def test_expiring_cached_token_is_replaced(mocked: responses.RequestsMock) -> None:
    cache = MemoryCache()
    fresh = make_jwt()
    with new_client(cache) as client:
        cache.tokens[client._http._cache_key] = make_jwt(expires_in=10)
        mocked.post(TOKEN_URL, json={"access": fresh}, status=201)
        mocked.get(PING_URL, json={"pong": "ok"}, match=bearer(fresh))

        client.ping()

    assert list(cache.tokens.values()) == [fresh]


def test_refused_cached_token_is_deleted_and_replaced(mocked: responses.RequestsMock) -> None:
    cache = MemoryCache()
    revoked, fresh = make_jwt(claims={"jti": "revoked"}), make_jwt(claims={"jti": "fresh"})
    with new_client(cache) as client:
        cache.tokens[client._http._cache_key] = revoked
        mocked.get(PING_URL, status=401, json={"detail": "Token is invalid or expired"}, match=bearer(revoked))
        mocked.post(TOKEN_URL, json={"access": fresh}, status=201)
        mocked.get(PING_URL, json={"pong": "ok"}, match=bearer(fresh))

        client.ping()

    assert list(cache.tokens.values()) == [fresh]


def test_failing_cache_does_not_fail_requests(
    mocked: responses.RequestsMock, caplog: pytest.LogCaptureFixture
) -> None:
    mocked.post(TOKEN_URL, json={"access": make_jwt()}, status=201)
    mocked.get(PING_URL, json={"pong": "ok"})

    with caplog.at_level(logging.WARNING, logger="octoxlabs"), new_client(BrokenCache()) as client:
        assert client.ping() is True

    assert "Token cache get failed" in caplog.text
    assert "Token cache set failed" in caplog.text
