"""Python SDK for the Octox Labs platform.

Quick start::

    from octoxlabs import OctoxLabs

    with OctoxLabs(url="https://octox.example.com", token="...") as octox:
        octox.ping()
"""

from octoxlabs._client import OctoxLabs
from octoxlabs._pagination import Page, ScrollPage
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
from octoxlabs.resources.adapters import MASK
from octoxlabs.token_cache import TokenCache

__all__ = [
    "MASK",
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
    "ScrollPage",
    "ServerError",
    "TokenCache",
    "UnsupportedError",
    "WaitTimeoutError",
    "__version__",
]
