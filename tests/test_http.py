from __future__ import annotations

import json
import logging
import warnings

import pytest
import requests
import responses
import urllib3
from responses import matchers

from octoxlabs import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    ConfigurationError,
    InvalidResponseError,
    NotFoundError,
    OctoxLabs,
    PermissionDeniedError,
    RateLimitError,
    ServerError,
)
from octoxlabs._http import HTTPClient, normalize_base_url, redact
from tests.conftest import API_TOKEN, BASE_URL, INSTANCE_URL, TOKEN_URL, make_jwt

PING_URL = f"{BASE_URL}/api/ping"


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://octox.example.com", "https://octox.example.com/api"),
        ("https://octox.example.com/", "https://octox.example.com/api"),
        ("https://octox.example.com/api", "https://octox.example.com/api"),
        ("https://octox.example.com/api/", "https://octox.example.com/api"),
        ("  https://octox.example.com  ", "https://octox.example.com/api"),
        ("https://10.0.0.5:8443", "https://10.0.0.5:8443/api"),
        ("https://example.com/octox", "https://example.com/octox/api"),
        ("http://localhost:8000", "http://localhost:8000/api"),
    ],
)
def test_normalize_base_url(url: str, expected: str) -> None:
    assert normalize_base_url(url) == expected


@pytest.mark.parametrize(
    "url",
    ["octox.example.com", "ftp://octox.example.com", "https://", "", "https://octox.example.com/?a=1", "https://x/#f"],
)
def test_normalize_base_url_rejects_unusable_urls(url: str) -> None:
    with pytest.raises(ConfigurationError, match="Invalid Octox Labs URL"):
        normalize_base_url(url)


def test_empty_token_is_rejected() -> None:
    with pytest.raises(ConfigurationError, match="API token is required"):
        HTTPClient(url=INSTANCE_URL, token="")


def test_construction_does_not_contact_the_server(mocked: responses.RequestsMock) -> None:
    OctoxLabs(url=INSTANCE_URL, token=API_TOKEN).close()
    assert len(mocked.calls) == 0


def test_token_is_exchanged_once_and_sent_as_bearer(
    mocked: responses.RequestsMock, client: OctoxLabs, access_token: str
) -> None:
    exchange = mocked.post(
        TOKEN_URL,
        json={"access": access_token},
        status=201,
        match=[matchers.json_params_matcher({"token": API_TOKEN}), matchers.header_matcher({})],
    )
    ping = mocked.get(
        PING_URL, json={"pong": "ok"}, match=[matchers.header_matcher({"Authorization": f"Bearer {access_token}"})]
    )

    assert client.ping() is True
    assert client.ping() is True

    assert exchange.call_count == 1
    assert ping.call_count == 2
    assert "Authorization" not in mocked.calls[0].request.headers


def test_expiring_access_token_is_renewed(mocked: responses.RequestsMock, client: OctoxLabs) -> None:
    expiring, fresh = make_jwt(expires_in=30), make_jwt(expires_in=3600)
    mocked.post(TOKEN_URL, json={"access": expiring}, status=201)
    mocked.post(TOKEN_URL, json={"access": fresh}, status=201)
    mocked.get(PING_URL, json={"pong": "ok"}, match=[matchers.header_matcher({"Authorization": f"Bearer {expiring}"})])
    mocked.get(PING_URL, json={"pong": "ok"}, match=[matchers.header_matcher({"Authorization": f"Bearer {fresh}"})])

    client.ping()
    client.ping()


def test_access_token_without_readable_expiry_is_kept(mocked: responses.RequestsMock, client: OctoxLabs) -> None:
    exchange = mocked.post(TOKEN_URL, json={"access": "not-a-jwt"}, status=201)
    mocked.get(PING_URL, json={"pong": "ok"})

    client.ping()
    client.ping()

    assert exchange.call_count == 1


def test_refused_access_token_is_renewed_and_the_request_retried_once(
    mocked: responses.RequestsMock, client: OctoxLabs
) -> None:
    stale, fresh = make_jwt(), make_jwt(claims={"jti": "fresh"})
    mocked.post(TOKEN_URL, json={"access": stale}, status=201)
    mocked.post(TOKEN_URL, json={"access": fresh}, status=201)
    mocked.get(PING_URL, status=401, json={"detail": "Token is invalid or expired"})
    mocked.get(PING_URL, json={"pong": "ok"}, match=[matchers.header_matcher({"Authorization": f"Bearer {fresh}"})])

    assert client.ping() is True


def test_access_token_refused_twice_raises(mocked: responses.RequestsMock, client: OctoxLabs) -> None:
    mocked.post(TOKEN_URL, json={"access": make_jwt()}, status=201)
    mocked.post(TOKEN_URL, json={"access": make_jwt()}, status=201)
    mocked.get(PING_URL, status=401, json={"detail": "Token is invalid or expired"})
    mocked.get(PING_URL, status=401, json={"detail": "Token is invalid or expired"})

    with pytest.raises(AuthenticationError, match="Token is invalid or expired") as excinfo:
        client.ping()
    assert excinfo.value.status_code == 401


@pytest.mark.parametrize("status", [401, 403])
def test_refused_api_token_raises_authentication_error(
    mocked: responses.RequestsMock, client: OctoxLabs, status: int
) -> None:
    mocked.post(TOKEN_URL, status=status, json={"detail": "Token has expired."})

    with pytest.raises(AuthenticationError, match=r"The API token was refused: Token has expired\.") as excinfo:
        client.ping()
    assert excinfo.value.status_code == status
    assert excinfo.value.body == {"detail": "Token has expired."}


@pytest.mark.parametrize("body", [{}, {"access": ""}, ["access"]])
def test_exchange_without_access_token_raises(mocked: responses.RequestsMock, client: OctoxLabs, body: object) -> None:
    mocked.post(TOKEN_URL, json=body, status=201)

    with pytest.raises(InvalidResponseError, match="did not return an access token"):
        client.ping()


@pytest.mark.parametrize(
    ("status", "error_class"),
    [
        (400, BadRequestError),
        (403, PermissionDeniedError),
        (404, NotFoundError),
        (405, APIError),
        (429, RateLimitError),
        (500, ServerError),
        (503, ServerError),
    ],
)
def test_error_statuses_map_to_exceptions(
    api: responses.RequestsMock, client: OctoxLabs, status: int, error_class: type[APIError]
) -> None:
    api.get(PING_URL, status=status, json={"detail": "Nope."})

    with pytest.raises(error_class) as excinfo:
        client.ping()

    error = excinfo.value
    assert type(error) is error_class
    assert (error.status_code, error.method, error.url, error.message) == (status, "GET", PING_URL, "Nope.")
    assert str(error) == f"{status}: Nope."


def test_error_code_is_read_from_body(api: responses.RequestsMock, client: OctoxLabs) -> None:
    detail = "This action needs a browser session; API tokens cannot perform it."
    api.get(PING_URL, status=403, json={"detail": detail, "code": "session_only"})

    with pytest.raises(PermissionDeniedError) as excinfo:
        client.ping()

    assert (excinfo.value.code, excinfo.value.message) == ("session_only", detail)


@pytest.mark.parametrize("body", [{"detail": "Nope."}, {"code": ["This field is required."]}, "Forbidden"])
def test_error_code_is_none_without_a_string_code(
    api: responses.RequestsMock, client: OctoxLabs, body: dict[str, object] | str
) -> None:
    api.get(PING_URL, status=403, **({"json": body} if isinstance(body, dict) else {"body": body}))

    with pytest.raises(PermissionDeniedError) as excinfo:
        client.ping()

    assert excinfo.value.code is None


def test_field_errors_are_named_in_the_message(api: responses.RequestsMock, client: OctoxLabs) -> None:
    body = {"password": ["Too short.", "No digit."], "email": "Taken."}
    api.get(PING_URL, status=400, json=body)

    with pytest.raises(BadRequestError) as excinfo:
        client.ping()

    assert excinfo.value.body == body
    assert excinfo.value.message == "password: Too short. No digit.; email: Taken."


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"items": {"0": {"detail": ["A query is required."]}}}, "items: A query is required."),
        (
            {"items": [{"title": ["Too long."], "options": {"field": "Unknown."}}]},
            "items.title: Too long.; items.options.field: Unknown.",
        ),
        ({"source": {"non_field_errors": ["Give one."]}, "title": "Blank."}, "source: Give one.; title: Blank."),
    ],
)
def test_nested_field_errors_are_named_by_their_path(
    api: responses.RequestsMock, client: OctoxLabs, body: dict[str, object], message: str
) -> None:
    api.get(PING_URL, status=400, json=body)

    with pytest.raises(BadRequestError) as excinfo:
        client.ping()

    assert excinfo.value.message == message


@pytest.mark.parametrize("body", [{"hostnames": ["a"], "relations": [1]}, {"name": []}, {"rows": [{"a": 1}]}])
def test_other_error_bodies_are_the_message_as_json(
    api: responses.RequestsMock, client: OctoxLabs, body: dict[str, object]
) -> None:
    api.get(PING_URL, status=400, json=body)

    with pytest.raises(BadRequestError) as excinfo:
        client.ping()

    assert excinfo.value.message == json.dumps(body)


def test_non_json_error_uses_reason_phrase(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(PING_URL, status=404, body="<html>Not Found</html>", content_type="text/html")

    with pytest.raises(NotFoundError) as excinfo:
        client.ping()

    assert excinfo.value.message == "Not Found"
    assert excinfo.value.body == "<html>Not Found</html>"


def test_non_json_success_raises_invalid_response(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(PING_URL, status=200, body="<!doctype html>", content_type="text/html")

    with pytest.raises(InvalidResponseError, match="text/html instead of JSON"):
        client.ping()


def test_empty_body_decodes_to_none(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.delete(f"{BASE_URL}/thing/1", status=204)

    assert client._http.delete("/thing/1") is None


def test_none_query_parameters_are_left_out(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/things", json={}, match=[matchers.query_string_matcher("page=2")])

    client._http.get("/things", params={"page": 2, "search": None})


def test_timeout_raises_api_timeout_error(mocked: responses.RequestsMock, client: OctoxLabs) -> None:
    mocked.post(TOKEN_URL, body=requests.ConnectTimeout("slow"))

    with pytest.raises(APITimeoutError, match="timed out"):
        client.ping()


def test_tls_failure_explains_how_to_fix_it(mocked: responses.RequestsMock, client: OctoxLabs) -> None:
    mocked.post(TOKEN_URL, body=requests.exceptions.SSLError("certificate verify failed"))

    with pytest.raises(APIConnectionError, match=r"verify='/path/to/ca\.pem'"):
        client.ping()


def test_connection_failure_raises_api_connection_error(mocked: responses.RequestsMock, client: OctoxLabs) -> None:
    mocked.post(TOKEN_URL, body=requests.ConnectionError("refused"))

    with pytest.raises(APIConnectionError, match="Could not reach"):
        client.ping()


def test_user_agent_identifies_sdk_and_caller(api: responses.RequestsMock) -> None:
    api.get(PING_URL, json={"pong": "ok"})

    with OctoxLabs(url=INSTANCE_URL, token=API_TOKEN, user_agent="octoxlabs-cli/1.0") as octox:
        octox.ping()

    user_agent = api.calls[-1].request.headers["User-Agent"]
    assert user_agent.startswith("octoxlabs-cli/1.0 py-octoxlabs/")


def test_session_settings() -> None:
    http = HTTPClient(url=INSTANCE_URL, token=API_TOKEN, verify="/etc/ca.pem", proxy="http://proxy:3128", timeout=5)

    assert http._session.verify == "/etc/ca.pem"
    assert http._session.proxies == {"https": "http://proxy:3128", "http": "http://proxy:3128"}
    assert http.timeout == 5


def test_disabling_verification_silences_insecure_request_warning() -> None:
    HTTPClient(url=INSTANCE_URL, token=API_TOKEN, verify=False)

    with warnings.catch_warnings(record=True) as caught:
        warnings.warn("insecure", urllib3.exceptions.InsecureRequestWarning, stacklevel=1)
    assert caught == []


def test_ping_reports_unexpected_answer(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(PING_URL, json={"pong": "no"})

    assert client.ping() is False


# -- API prefix ---------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "prefix", "expected"),
    [
        ("http://localhost:8000", "", "http://localhost:8000"),
        ("http://localhost:8000/", "", "http://localhost:8000"),
        ("https://octox.example.com/gateway", "/octox/api/", "https://octox.example.com/gateway/octox/api"),
    ],
)
def test_normalize_base_url_with_another_prefix(url: str, prefix: str, expected: str) -> None:
    assert normalize_base_url(url, prefix) == expected


def test_normalize_base_url_rejects_a_relative_prefix() -> None:
    with pytest.raises(ConfigurationError, match="must start with /"):
        normalize_base_url("http://localhost:8000", "api")


def test_a_server_without_a_prefix(mocked: responses.RequestsMock) -> None:
    mocked.post("http://localhost:8000/api/token/token", json={"access": make_jwt()})
    mocked.get("http://localhost:8000/api/ping", json={"pong": "ok"})

    with OctoxLabs(url="http://localhost:8000", token=API_TOKEN, api_prefix="") as octox:
        assert octox.base_url == "http://localhost:8000"
        assert octox.ping()


# -- Requests to any endpoint -------------------------------------------------------------------------------------


def test_request_to_any_endpoint(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        f"{BASE_URL}/discoveries/discoveries",
        json={"id": 9},
        match=[matchers.query_string_matcher("a=1"), matchers.json_params_matcher({"x": 1})],
    )

    assert client.request("post", "discoveries/discoveries", params={"a": 1, "b": None}, json={"x": 1}) == {"id": 9}


def test_request_needs_a_path(client: OctoxLabs) -> None:
    with pytest.raises(ValueError, match="path must name an endpoint"):
        client.request("GET", " ")


def test_stream_any_endpoint(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/files/1", body=b"abc", match=[matchers.query_string_matcher("v=2")])

    with client.stream("GET", "/files/1", params={"v": 2}) as response:
        assert response.content == b"abc"


# -- Debug output -------------------------------------------------------------------------------------------------

DJANGO_PAGE = """<html><head><title>ValueError at /adapters/connections/5</title></head><body>
<pre class="exception_value">invalid literal for int() with base 10: &#x27;abc&#x27;</pre>
<table><tr><th scope="row">Exception Location:</th>
<td><span class="fname">/app/applications/adapters/models/connection.py</span>, line 126, in typed_value</td></tr>
</table></body></html>"""


def test_django_debug_page_is_summarized(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{BASE_URL}/adapters/connections/5", status=500, body=DJANGO_PAGE, content_type="text/html")

    with pytest.raises(ServerError) as caught:
        client.connections.get(5)

    assert "ValueError: invalid literal for int() with base 10: 'abc' (connection.py:126)" in str(caught.value)


def test_django_debug_page_without_title_or_location(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(PING_URL, status=500, body='<pre class="exception_value">boom</pre>', content_type="text/html")

    with pytest.raises(ServerError, match="Server error: boom"):
        client.ping()


def test_redact_hides_secrets() -> None:
    body = {
        "token": "t",
        "name": "x",
        "nested": [{"password": "p", "keep": 1, "empty_secret": ""}],
        "option_connections": [{"name": "api_key", "value": "k"}, {"name": "host", "value": "h"}],
    }

    assert redact(body) == {
        "token": "***",
        "name": "x",
        "nested": [{"password": "***", "keep": 1, "empty_secret": ""}],
        "option_connections": [{"name": "api_key", "value": "***"}, {"name": "host", "value": "h"}],
    }


def test_debug_log_shows_redacted_bodies(
    api: responses.RequestsMock, client: OctoxLabs, caplog: pytest.LogCaptureFixture
) -> None:
    api.post(f"{BASE_URL}/x", json={"access": "secret-access", "items": list(range(1000))})
    api.get(f"{BASE_URL}/y", status=404, body="missing", content_type="text/plain")

    with caplog.at_level(logging.DEBUG, logger="octoxlabs"):
        client.request("POST", "/x", json={"password": "hunter2", "name": "n"})
        with pytest.raises(NotFoundError):
            client.request("GET", "/y")

    text = caplog.text
    assert 'request body: {"password": "***", "name": "n"}' in text
    assert "hunter2" not in text
    assert "secret-access" not in text
    assert "characters)" in text
    assert "Response body: missing" in text
