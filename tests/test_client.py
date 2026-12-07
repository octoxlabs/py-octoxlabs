from __future__ import annotations

import pytest

from octoxlabs import ConfigurationError, OctoxLabs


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
