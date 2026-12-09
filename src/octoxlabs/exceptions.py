"""Exceptions raised by the SDK.

Every exception derives from :class:`OctoxLabsError`, so ``except OctoxLabsError`` catches anything the SDK raises.

.. code-block:: text

    OctoxLabsError
    ├── ConfigurationError          the client was given unusable settings
    ├── APIConnectionError          the server could not be reached
    │   └── APITimeoutError         the server did not answer in time
    ├── InvalidResponseError        the server answered with something that is not the Octox Labs API
    ├── ScrollExpiredError          a scroll was not continued before the server dropped it
    └── APIError                    the API answered with an error status
        ├── BadRequestError         400
        ├── AuthenticationError     401, or the API token was refused
        ├── PermissionDeniedError   403
        ├── NotFoundError           404
        ├── RateLimitError          429
        └── ServerError             5xx
"""

from __future__ import annotations

from typing import Any

__all__ = [
    "APIConnectionError",
    "APIError",
    "APITimeoutError",
    "AuthenticationError",
    "BadRequestError",
    "ConfigurationError",
    "InvalidResponseError",
    "NotFoundError",
    "OctoxLabsError",
    "PermissionDeniedError",
    "RateLimitError",
    "ScrollExpiredError",
    "ServerError",
]


class OctoxLabsError(Exception):
    """Base class of every exception raised by the SDK."""


class ConfigurationError(OctoxLabsError):
    """The client was given settings it cannot work with, such as a URL without a scheme."""


class APIConnectionError(OctoxLabsError):
    """The request never got an answer: DNS, TCP, TLS or proxy failure."""


class APITimeoutError(APIConnectionError):
    """The server did not answer within the configured timeout."""


class InvalidResponseError(OctoxLabsError):
    """The server answered, but not with a JSON document from the Octox Labs API.

    This usually means the configured URL points at something else, such as a web server or proxy page.
    """


class ScrollExpiredError(OctoxLabsError):
    """The server dropped the scroll context because it was not continued in time."""


class UnsupportedError(OctoxLabsError):
    """The server does not support the operation yet: the platform needs an update."""


class WaitTimeoutError(OctoxLabsError):
    """A job did not finish within the time given to wait for it.

    Attributes:
        last: The job as it was last seen, still unfinished.
    """

    def __init__(self, message: str, *, last: Any) -> None:
        super().__init__(message)
        self.last = last


class APIError(OctoxLabsError):
    """The API answered with an error status.

    Attributes:
        status_code: The HTTP status code.
        method: The HTTP method of the failed request.
        url: The URL of the failed request.
        body: The decoded JSON error body, or the raw text when the body is not JSON.
        code: The machine-readable reason the server gave in the body's ``code`` field, such as
            ``"session_only"``; ``None`` when it gave none.
    """

    def __init__(self, message: str, *, status_code: int, method: str, url: str, body: Any = None) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.method = method
        self.url = url
        self.body = body
        code = body.get("code") if isinstance(body, dict) else None
        self.code: str | None = code if isinstance(code, str) else None

    def __str__(self) -> str:
        return f"{self.status_code}: {self.message}"


class BadRequestError(APIError):
    """400: the request was rejected, usually by validation. ``body`` holds the field errors."""


class AuthenticationError(APIError):
    """401, or the API token was refused while exchanging it for an access token."""


class PermissionDeniedError(APIError):
    """403: the user behind the token lacks the permission, or the action needs a browser session.

    ``code`` is ``"session_only"`` for actions that API tokens can never perform, such as managing API tokens or
    two-factor authentication, whatever the user's role.
    """


class NotFoundError(APIError):
    """404: the resource does not exist."""


class RateLimitError(APIError):
    """429: too many requests."""


class ServerError(APIError):
    """5xx: the server failed to handle the request."""


_STATUS_ERRORS: dict[int, type[APIError]] = {
    400: BadRequestError,
    401: AuthenticationError,
    403: PermissionDeniedError,
    404: NotFoundError,
    429: RateLimitError,
}


def error_class_for_status(status_code: int) -> type[APIError]:
    """Return the most specific :class:`APIError` subclass for an HTTP status code."""
    if status_code >= 500:
        return ServerError
    return _STATUS_ERRORS.get(status_code, APIError)
