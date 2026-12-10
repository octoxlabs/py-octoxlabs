from __future__ import annotations

import base64
import binascii
import hashlib
import html
import json
import logging
import platform
import re
import threading
import time
import warnings
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Final
from urllib.parse import urlsplit, urlunsplit

import requests
import urllib3
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from octoxlabs._version import __version__
from octoxlabs.exceptions import (
    APIConnectionError,
    APITimeoutError,
    AuthenticationError,
    ConfigurationError,
    InvalidResponseError,
    error_class_for_status,
)

if TYPE_CHECKING:
    from octoxlabs.token_cache import TokenCache

__all__ = ["DEFAULT_TIMEOUT", "HTTPClient", "Timeout", "normalize_base_url"]

logger = logging.getLogger("octoxlabs")

Timeout = float | tuple[float, float]
"""Seconds to wait: one number for both connecting and reading, or a ``(connect, read)`` pair."""

DEFAULT_TIMEOUT: Final[tuple[float, float]] = (10.0, 60.0)
DEFAULT_MAX_RETRIES: Final = 2

API_PREFIX: Final = "/api"
TOKEN_EXCHANGE_PATH: Final = "/api/token/token"  # noqa: S105 - an endpoint, not a secret
# Renew the access token this many seconds before it expires, so a request never carries a token that runs out
# on its way to the server.
TOKEN_EXPIRY_MARGIN: Final = 60.0
RETRY_STATUSES: Final = frozenset({502, 503, 504})
# Only requests that are safe to send twice are retried. Searches are POSTs and are not retried.
RETRY_METHODS: Final = frozenset({"GET", "HEAD", "OPTIONS"})
ERROR_TEXT_LIMIT: Final = 500
DEBUG_BODY_LIMIT: Final = 2000
REDACTED: Final = "***"
# Keys whose values are secrets, in request and response bodies written to the debug log.
_SECRET_KEY = re.compile(r"pass|secret|token|key|access|refresh|credential|auth|certificate|keytab|private", re.I)


def normalize_base_url(url: str, api_prefix: str = API_PREFIX) -> str:
    """Turn the address of an Octox Labs instance into the base URL of its API.

    The API is served under ``/api`` on the same address as the web interface. The prefix is appended unless the
    URL already ends with it, and trailing slashes are dropped, so ``https://octox.example.com``,
    ``https://octox.example.com/`` and ``https://octox.example.com/api`` all give ``https://octox.example.com/api``.

    Args:
        url: The address of the instance.
        api_prefix: The path the API is served under. ``""`` for a server that serves the API at its root, such as
            the backend's development server.

    Raises:
        ConfigurationError: The URL has no ``http``/``https`` scheme or host, or carries a query or fragment.
    """
    parts = urlsplit(url.strip())
    if parts.scheme not in ("https", "http") or not parts.netloc:
        raise ConfigurationError(
            f"Invalid Octox Labs URL {url!r}: expected the address of the instance, such as https://octox.example.com"
        )
    if parts.query or parts.fragment:
        raise ConfigurationError(f"Invalid Octox Labs URL {url!r}: it must not contain a query or fragment")
    path = parts.path.rstrip("/")
    prefix = api_prefix.rstrip("/")
    if prefix and not prefix.startswith("/"):
        raise ConfigurationError(f"Invalid API prefix {api_prefix!r}: it must start with /, such as /api")
    if not path.endswith(prefix):
        path += prefix
    return urlunsplit((parts.scheme, parts.netloc, path, "", ""))


def _token_expiry(access_token: str) -> float | None:
    """Read the ``exp`` claim of a JWT without verifying it; the server verifies. ``None`` when unreadable."""
    try:
        payload = access_token.split(".")[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        return float(claims["exp"])
    except (IndexError, ValueError, KeyError, TypeError, binascii.Error):
        return None


def _expiring(expiry: float | None) -> bool:
    """Whether an access token with this expiry should be renewed. A token of unknown expiry is kept until the
    server refuses it."""
    return expiry is not None and time.time() >= expiry - TOKEN_EXPIRY_MARGIN


def _default_user_agent() -> str:
    return f"py-octoxlabs/{__version__} python-requests/{requests.__version__} Python/{platform.python_version()}"


def _error_message(response: requests.Response, body: Any) -> str:
    # DRF puts the reason in "detail": a string, or a list when a serializer raised it; a serializer's own
    # validation puts it in "non_field_errors". Inventory searches put Elasticsearch failures in "errors".
    for key in ("detail", "non_field_errors", "errors"):
        if isinstance(body, dict) and body.get(key):
            reason = body[key]
            return "; ".join(map(str, reason)) if isinstance(reason, list) else str(reason)
    messages = _field_messages(body, "") if isinstance(body, dict) else None
    if messages:
        # A serializer's field errors, nested for nested serializers: {"password": ["Too short.", "No digit."]},
        # {"items": {"0": {"detail": ["A query is required."]}}}.
        return "; ".join(f"{path}: {message}" if path else message for path, message in messages)
    if isinstance(body, dict | list):
        return json.dumps(body, ensure_ascii=False)
    return _django_error_summary(response.text) or response.reason or f"HTTP {response.status_code}"


def _field_messages(value: Any, path: str) -> list[tuple[str, str]] | None:
    """``(field path, message)`` pairs of a serializer's errors, or ``None`` when ``value`` is not made of them.

    Item numbers and the ``detail`` and ``non_field_errors`` keys are left out of the path: they say nothing a
    reader needs.
    """
    if isinstance(value, str):
        return [(path, value)]
    if isinstance(value, list) and value and all(isinstance(item, str) for item in value):
        return [(path, " ".join(value))]
    if isinstance(value, list) and value:
        entries: list[tuple[str, Any]] = [("", item) for item in value]
    elif isinstance(value, dict) and value:
        entries = list(value.items())
    else:
        return None
    messages: list[tuple[str, str]] = []
    for key, item in entries:
        name = str(key)
        inner = path if not name or name.isdigit() or name in ("detail", "non_field_errors") else _join(path, name)
        found = _field_messages(item, inner)
        if found is None:
            return None
        messages.extend(found)
    return messages


def _join(path: str, name: str) -> str:
    return f"{path}.{name}" if path else name


def _decode_body(response: requests.Response) -> Any:
    """The JSON body of a response, or its text (trimmed) when it is not JSON.

    The page Django shows for an unhandled exception when the server runs with ``DEBUG`` on is summarized to the
    exception and where it was raised, instead of the first few hundred characters of its HTML.
    """
    try:
        return response.json()
    except ValueError:
        text = response.text
        return _django_error_summary(text) or text[:ERROR_TEXT_LIMIT] or None


_DJANGO_TITLE = re.compile(r"<title>\s*(.*?)\s*</title>", re.S)
_DJANGO_VALUE = re.compile(r'<pre class="exception_value">(.*?)</pre>', re.S)
_DJANGO_LOCATION = re.compile(
    r"<th[^>]*>\s*Exception Location:\s*</th>\s*<td>\s*<span class=\"fname\">(.*?)</span>,\s*line (\d+)", re.S
)


def _django_error_summary(text: str) -> str | None:
    """``ValueError: invalid literal for int() (connection.py:126)`` from Django's debug error page, or ``None``."""
    value = _DJANGO_VALUE.search(text)
    if value is None:
        return None
    title = _DJANGO_TITLE.search(text)
    exception = title.group(1).split(" at ", 1)[0] if title else "Server error"
    summary = f"{exception}: {html.unescape(value.group(1)).strip()}"
    location = _DJANGO_LOCATION.search(text)
    if location:
        summary += f" ({location.group(1).rsplit('/', 1)[-1]}:{location.group(2)})"
    return summary


def redact(value: Any) -> Any:
    """A copy of a request or response body with its secrets replaced, for logging.

    Values under keys that name a secret are replaced, and so are the values of ``{"name": ..., "value": ...}``
    pairs whose name does, as connection settings are sent.
    """
    if isinstance(value, dict):
        named = isinstance(value.get("name"), str) and _SECRET_KEY.search(value["name"]) and "value" in value
        return {
            key: REDACTED
            if (_SECRET_KEY.search(str(key)) or (named and key == "value")) and item not in (None, "")
            else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


@dataclass(frozen=True, slots=True)
class Form:
    """A multipart form body: text fields, and files as ``(name, content, content type)``. The content is bytes, so
    the form can be sent again after the access token is renewed."""

    fields: dict[str, str] = field(default_factory=dict)
    files: dict[str, tuple[str, bytes, str]] = field(default_factory=dict)

    def describe(self) -> str:
        """The form for debug logs: its fields, and its files' names and sizes rather than their content."""
        files = {key: f"<{name}, {len(content)} bytes>" for key, (name, content, _) in self.files.items()}
        return str({**self.fields, **files})


def _debug_body(body: Any) -> str:
    text = json.dumps(redact(body), ensure_ascii=False, default=str)
    return text if len(text) <= DEBUG_BODY_LIMIT else f"{text[:DEBUG_BODY_LIMIT]}… ({len(text)} characters)"


class HTTPClient:
    """Sends requests to the Octox Labs API and turns failures into SDK exceptions.

    Authentication: the API token is exchanged at ``/api/token/token`` for a short-lived access token (a JWT),
    which is sent as ``Authorization: Bearer``. The exchange happens on the first request, not on construction,
    and again shortly before the access token expires. A request refused with 401 is retried once with a fresh
    access token; such a request was refused before the server acted on it, so sending it again is safe.

    The server rate-limits the exchange. A ``token_cache`` lets access tokens outlive the process, so programs
    that start often do not exchange the API token on every run.
    """

    def __init__(
        self,
        *,
        url: str,
        token: str,
        verify: bool | str = True,
        timeout: Timeout = DEFAULT_TIMEOUT,
        proxy: str | None = None,
        max_retries: int = DEFAULT_MAX_RETRIES,
        user_agent: str | None = None,
        token_cache: TokenCache | None = None,
        api_prefix: str = API_PREFIX,
    ) -> None:
        if not token:
            raise ConfigurationError("An API token is required")
        self.base_url = normalize_base_url(url, api_prefix)
        self.timeout = timeout
        self._token = token
        self._access_token: str | None = None
        self._access_token_expiry: float | None = None
        self._token_lock = threading.Lock()
        self._token_cache = token_cache
        # A fast hash is enough here: API tokens are 160-bit random values, which cannot be brute-forced from the
        # key. Slow password hashes are for secrets that people choose.
        self._cache_key = hashlib.sha256(f"{self.base_url}\n{token}".encode()).hexdigest()

        if verify is False:
            # Turning verification off is the caller's explicit choice; do not warn about it on every request.
            warnings.filterwarnings("ignore", category=urllib3.exceptions.InsecureRequestWarning)

        self._session = requests.Session()
        self._session.verify = verify
        if proxy:
            self._session.proxies = {"https": proxy, "http": proxy}
        self._session.headers.update(
            {
                "Accept": "application/json",
                "User-Agent": f"{user_agent} {_default_user_agent()}" if user_agent else _default_user_agent(),
            }
        )
        retry = Retry(
            total=max_retries,
            backoff_factor=0.5,
            status_forcelist=RETRY_STATUSES,
            allowed_methods=RETRY_METHODS,
            respect_retry_after_header=True,
            raise_on_status=False,
        )
        adapter = HTTPAdapter(max_retries=retry)
        self._session.mount("https://", adapter)
        self._session.mount("http://", adapter)

    def close(self) -> None:
        """Close the pooled connections."""
        self._session.close()

    # -- Requests ---------------------------------------------------------------------------------------------

    def get(self, path: str, *, params: dict[str, Any] | None = None) -> Any:
        return self.request("GET", path, params=params)

    def post(self, path: str, *, json: Any = None) -> Any:
        return self.request("POST", path, json=json)

    def patch(self, path: str, *, json: Any = None) -> Any:
        return self.request("PATCH", path, json=json)

    def put(self, path: str, *, json: Any = None) -> Any:
        return self.request("PUT", path, json=json)

    def delete(self, path: str) -> Any:
        return self.request("DELETE", path)

    def request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json: Any = None,
        form: Form | None = None,
        authenticated: bool = True,
    ) -> Any:
        """Send a request and return its decoded JSON body, or ``None`` when the body is empty.

        Args:
            method: The HTTP method.
            path: The endpoint path below the API base URL, starting with ``/``.
            params: Query parameters; parameters whose value is ``None`` are left out.
            json: The JSON request body.
            form: A multipart form body, with files; not with ``json``.
            authenticated: Whether to send the access token.
        """
        url = f"{self.base_url}{path}"
        response = self._send(method, url, params=params, json=json, form=form, authenticated=authenticated)
        if response.status_code == 401 and authenticated:
            logger.debug("Access token refused; exchanging the API token again")
            self._invalidate_access_token()
            response = self._send(method, url, params=params, json=json, form=form, authenticated=True)
        return self._handle(response, method, url)

    @contextmanager
    def stream(
        self, method: str, path: str, *, params: dict[str, Any] | None = None, json: Any = None
    ) -> Iterator[requests.Response]:
        """Send a request and yield its response unread, to read a large body in chunks. Failures raise as for
        :meth:`request`; the response is closed when the block ends."""
        url = f"{self.base_url}{path}"
        response = self._send(method, url, params=params, json=json, authenticated=True, stream=True)
        if response.status_code == 401:
            response.close()
            logger.debug("Access token refused; exchanging the API token again")
            self._invalidate_access_token()
            response = self._send(method, url, params=params, json=json, authenticated=True, stream=True)
        try:
            if response.status_code >= 400:
                self._handle(response, method, url)
            yield response
        finally:
            response.close()

    def _send(
        self,
        method: str,
        url: str,
        *,
        params: dict[str, Any] | None,
        json: Any,
        authenticated: bool,
        form: Form | None = None,
        stream: bool = False,
    ) -> requests.Response:
        headers = {"Authorization": f"Bearer {self._get_access_token()}"} if authenticated else None
        if json is not None and logger.isEnabledFor(logging.DEBUG):
            logger.debug("%s %s request body: %s", method, url, _debug_body(json))
        if form is not None and logger.isEnabledFor(logging.DEBUG):
            logger.debug("%s %s form: %s", method, url, form.describe())
        started = time.monotonic()
        try:
            response = self._session.request(
                method,
                url,
                params=params,
                json=json,
                data=form.fields if form is not None else None,
                files=form.files if form is not None else None,
                headers=headers,
                timeout=self.timeout,
                stream=stream,
            )
        except requests.Timeout as exc:
            raise APITimeoutError(f"{method} {url} timed out after {self.timeout} seconds") from exc
        except requests.exceptions.SSLError as exc:
            raise APIConnectionError(
                f"TLS verification failed for {url}: {exc}. Provide the CA bundle that signed the server's "
                "certificate with verify='/path/to/ca.pem', or disable verification with verify=False."
            ) from exc
        except requests.RequestException as exc:
            raise APIConnectionError(f"Could not reach {url}: {exc}") from exc
        logger.debug(
            "%s %s -> %s (%.0f ms)", method, response.url, response.status_code, (time.monotonic() - started) * 1000
        )
        if not stream and response.content and logger.isEnabledFor(logging.DEBUG):
            body = _decode_body(response)
            logger.debug("Response body: %s", _debug_body(body) if isinstance(body, dict | list) else body)
        return response

    def _handle(self, response: requests.Response, method: str, url: str) -> Any:
        if response.status_code >= 400:
            body = _decode_body(response)
            error_class = error_class_for_status(response.status_code)
            raise error_class(
                _error_message(response, body), status_code=response.status_code, method=method, url=url, body=body
            )
        if not response.content:
            return None
        try:
            return response.json()
        except ValueError as exc:
            content_type = response.headers.get("Content-Type", "unknown content type")
            raise InvalidResponseError(
                f"{method} {url} answered {response.status_code} with {content_type} instead of JSON. "
                "Check that the URL is the address of an Octox Labs instance."
            ) from exc

    # -- Access token -----------------------------------------------------------------------------------------

    def _get_access_token(self) -> str:
        with self._token_lock:
            if self._access_token is None:
                self._load_cached_access_token()
            if self._access_token is None or _expiring(self._access_token_expiry):
                self._access_token, self._access_token_expiry = self._exchange_token()
                self._call_cache("set", self._cache_key, self._access_token, self._access_token_expiry)
            return self._access_token

    def _load_cached_access_token(self) -> None:
        cached = self._call_cache("get", self._cache_key)
        if isinstance(cached, str) and cached:
            expiry = _token_expiry(cached)
            if not _expiring(expiry):
                logger.debug("Using the cached access token")
                self._access_token, self._access_token_expiry = cached, expiry

    def _invalidate_access_token(self) -> None:
        with self._token_lock:
            self._access_token = None
            self._access_token_expiry = None
            self._call_cache("delete", self._cache_key)

    def _call_cache(self, method: str, *args: Any) -> Any:
        """Call a method of the token cache, if there is one; a failing cache must not fail the request."""
        if self._token_cache is None:
            return None
        try:
            return getattr(self._token_cache, method)(*args)
        except Exception:
            logger.warning("Token cache %s failed; continuing without it", method, exc_info=True)
            return None

    def _exchange_token(self) -> tuple[str, float | None]:
        url = f"{self.base_url}{TOKEN_EXCHANGE_PATH}"
        response = self._send("POST", url, params=None, json={"token": self._token}, authenticated=False)
        if response.status_code in (401, 403):
            body = _decode_body(response)
            raise AuthenticationError(
                f"The API token was refused: {_error_message(response, body)}",
                status_code=response.status_code,
                method="POST",
                url=url,
                body=body,
            )
        data = self._handle(response, "POST", url)
        access = data.get("access") if isinstance(data, dict) else None
        if not isinstance(access, str) or not access:
            raise InvalidResponseError(f"POST {url} did not return an access token")
        return access, _token_expiry(access)
