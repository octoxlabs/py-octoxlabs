"""Python SDK for the Octox Labs platform.

Quick start::

    from octoxlabs import OctoxLabs

    with OctoxLabs(url="https://octox.example.com", token="...") as octox:
        octox.ping()
"""

from octoxlabs._client import OctoxLabs
from octoxlabs._pagination import Page
from octoxlabs._version import __version__
from octoxlabs.exceptions import (
    APIConnectionError,
    APIError,
    APITimeoutError,
    AuthenticationError,
    BadRequestError,
    ConfigurationError,
    InvalidResponseError,
    NotFoundError,
    OctoxLabsError,
    PermissionDeniedError,
    RateLimitError,
    ScrollExpiredError,
    ServerError,
    UnsupportedError,
    WaitTimeoutError,
)
from octoxlabs.resources._base import UNSET
from octoxlabs.token_cache import TokenCache

__all__ = [
    "UNSET",
    "APIConnectionError",
    "APIError",
    "APITimeoutError",
    "AuthenticationError",
    "BadRequestError",
    "ConfigurationError",
    "InvalidResponseError",
    "NotFoundError",
    "OctoxLabs",
    "OctoxLabsError",
    "Page",
    "PermissionDeniedError",
    "RateLimitError",
    "ScrollExpiredError",
    "ServerError",
    "TokenCache",
    "UnsupportedError",
    "WaitTimeoutError",
    "__version__",
]
