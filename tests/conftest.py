from __future__ import annotations

import base64
import json
import time
from collections.abc import Iterator

import pytest
import responses

from octoxlabs import OctoxLabs

INSTANCE_URL = "https://octox.test"
BASE_URL = "https://octox.test/api"
TOKEN_URL = f"{BASE_URL}/api/token/token"
API_TOKEN = "api-token"


def make_jwt(*, expires_in: float = 3600, claims: dict[str, object] | None = None) -> str:
    """Build an unsigned JWT; the SDK only reads its claims."""

    def encode(part: dict[str, object]) -> str:
        return base64.urlsafe_b64encode(json.dumps(part).encode()).rstrip(b"=").decode()

    payload = {"exp": int(time.time() + expires_in), **(claims or {})}
    return f"{encode({'alg': 'HS256', 'typ': 'JWT'})}.{encode(payload)}.signature"


@pytest.fixture
def mocked() -> Iterator[responses.RequestsMock]:
    """Mock every HTTP request; an unexpected request fails the test, and so does an expected one never sent."""
    with responses.RequestsMock(assert_all_requests_are_fired=True) as mock:
        yield mock


@pytest.fixture
def access_token() -> str:
    return make_jwt()


@pytest.fixture
def api(mocked: responses.RequestsMock, access_token: str) -> responses.RequestsMock:
    """``mocked``, with the token exchange answered once."""
    mocked.post(TOKEN_URL, json={"access": access_token}, status=201)
    return mocked


@pytest.fixture
def client() -> Iterator[OctoxLabs]:
    with OctoxLabs(url=INSTANCE_URL, token=API_TOKEN) as octox:
        yield octox
