from __future__ import annotations

import pytest
import responses

from octoxlabs import ConfigurationError, InvalidResponseError, OctoxLabs
from octoxlabs.models import NamedRef
from tests.conftest import BASE_URL


def test_from_env_reads_url_token_and_verification() -> None:
    environ = {"OCTOXLABS_URL": "https://octox.example.com", "OCTOXLABS_TOKEN": "t", "OCTOXLABS_VERIFY_SSL": "false"}

    with OctoxLabs.from_env(environ=environ, timeout=3) as octox:
        assert octox.base_url == "https://octox.example.com/api"
        assert octox._http._session.verify is False
        assert octox._http.timeout == 3


@pytest.mark.parametrize(
    ("value", "expected"), [("", True), ("TRUE", True), ("1", True), ("no", False), ("Off", False)]
)
def test_from_env_parses_verify_ssl(value: str, expected: bool) -> None:
    environ = {"OCTOXLABS_URL": "https://octox.example.com", "OCTOXLABS_TOKEN": "t", "OCTOXLABS_VERIFY_SSL": value}

    with OctoxLabs.from_env(environ=environ) as octox:
        assert octox._http._session.verify is expected


def test_from_env_rejects_invalid_verify_ssl() -> None:
    environ = {"OCTOXLABS_URL": "https://octox.example.com", "OCTOXLABS_TOKEN": "t", "OCTOXLABS_VERIFY_SSL": "maybe"}

    with pytest.raises(ConfigurationError, match="OCTOXLABS_VERIFY_SSL must be true or false"):
        OctoxLabs.from_env(environ=environ)


def test_from_env_names_missing_variables() -> None:
    with pytest.raises(ConfigurationError, match="OCTOXLABS_URL, OCTOXLABS_TOKEN"):
        OctoxLabs.from_env(environ={})


def test_from_env_reads_os_environ(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("OCTOXLABS_URL", "https://octox.example.com/api/")
    monkeypatch.setenv("OCTOXLABS_TOKEN", "t")
    monkeypatch.delenv("OCTOXLABS_VERIFY_SSL", raising=False)

    with OctoxLabs.from_env() as octox:
        assert octox.base_url == "https://octox.example.com/api"


def test_repr_shows_url_but_not_token() -> None:
    octox = OctoxLabs(url="https://octox.example.com", token="secret-token")

    assert repr(octox) == "OctoxLabs(url='https://octox.example.com/api')"
    assert "secret-token" not in repr(octox)


def test_me_returns_the_token_owner(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        f"{BASE_URL}/api/me",
        json={
            "id": 7,
            "username": "ci-bot",
            "email": "ci@example.com",
            "first_name": "CI",
            "last_name": "Bot",
            "role": "auditor",
            "is_company_admin": False,
            "is_ldap": False,
            "otp_enabled": False,
            "groups": [{"id": 2, "name": "Readers"}],
            "permissions": ["adapters.view_adapter"],
            "adapters": ["aws-eks"],
            "all_adapters": False,
            "company_schema": "public",
            "company_name": "Example Corp",
        },
    )

    me = client.me()

    assert (me.id, me.username, me.full_name, me.role) == (7, "ci-bot", "CI Bot", "auditor")
    assert me.groups == [NamedRef(id=2, name="Readers")]
    assert (me.permissions, me.adapters, me.all_adapters, me.company_schema, me.company_name) == (
        ["adapters.view_adapter"],
        ["aws-eks"],
        False,
        "public",
        "Example Corp",
    )


def test_me_on_a_server_without_the_company_name(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/api/me", json={"id": 7, "username": "ci-bot", "company_schema": "public"})

    assert client.me().company_name is None


def test_me_rejects_a_body_that_is_not_an_object(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/api/me", json=[])

    with pytest.raises(InvalidResponseError, match="the current user"):
        client.me()
