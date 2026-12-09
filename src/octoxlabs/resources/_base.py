from __future__ import annotations

from collections.abc import Callable, Iterator
from typing import TYPE_CHECKING, Any, Final, Generic, TypeVar
from urllib.parse import quote

from octoxlabs._pagination import Page, iterate_pages
from octoxlabs.exceptions import InvalidResponseError

if TYPE_CHECKING:
    from octoxlabs._http import HTTPClient
    from octoxlabs.models import JSON

T = TypeVar("T")

MAX_PAGE_SIZE: Final = 500
DEFAULT_PAGE_SIZE: Final = 100


def check_page(page: int, size: int) -> None:
    """Reject paging arguments the server would reject or silently change.

    The server caps ``size`` at 500 without saying so; a larger value would make page arithmetic skip records.
    """
    if page < 1:
        raise ValueError(f"page must be 1 or greater, got {page}")
    if not 1 <= size <= MAX_PAGE_SIZE:
        raise ValueError(f"size must be between 1 and {MAX_PAGE_SIZE}, got {size}")


def bool_param(value: bool | None) -> str | None:
    """A boolean query parameter as the API's filters expect it."""
    return None if value is None else str(value).lower()


def compact(**values: Any) -> dict[str, Any]:
    """The given values without the ones that are ``None``: for request bodies that change only what is given."""
    return {key: value for key, value in values.items() if value is not None}


class Unset:
    """The default of an argument that can be set to ``None``: leave the value as it is."""

    def __repr__(self) -> str:
        return "UNSET"


UNSET: Final = Unset()


def changes(**values: Any) -> dict[str, Any]:
    """The given values without the ones left :data:`UNSET`; ``None`` stays, to clear a value."""
    return {key: value for key, value in values.items() if value is not UNSET}


def path_segment(value: str | int) -> str:
    """Quote an identifier for use as a single URL path segment."""
    return quote(str(value), safe="")


def expect_object(data: Any, what: str) -> JSON:
    if not isinstance(data, dict):
        raise InvalidResponseError(f"Expected {what} as a JSON object, got {type(data).__name__}")
    return data


class Resource:
    """Base of the API resources: holds the HTTP client."""

    def __init__(self, http: HTTPClient) -> None:
        self._http = http


class ModelResource(Resource, Generic[T]):
    """A REST resource whose records are parsed into a model, with the standard list and detail endpoints."""

    path: str
    parse: Callable[[JSON], T]

    def _list(self, *, page: int, size: int, params: dict[str, Any] | None = None) -> Page[T]:
        check_page(page, size)
        data = expect_object(
            self._http.get(self.path, params={**(params or {}), "page": page, "size": size}), "a page"
        )
        results = data.get("results")
        if not isinstance(results, list):
            raise InvalidResponseError(f"GET {self.path} returned a page without results")
        return Page(
            items=[self.parse(item) for item in results], count=int(data.get("count", 0)), page=page, size=size
        )

    def _iter(self, *, page_size: int, params: dict[str, Any] | None = None) -> Iterator[T]:
        check_page(1, page_size)
        return iterate_pages(lambda page, size: self._list(page=page, size=size, params=params), page_size)

    def _find(self, matches: Callable[[T], bool], *, search: str, params: dict[str, Any] | None = None) -> T | None:
        """The first record the server's search returns that ``matches`` exactly; the search alone is fuzzy."""
        return next(
            (
                item
                for item in self._iter(page_size=MAX_PAGE_SIZE, params={**(params or {}), "search": search})
                if matches(item)
            ),
            None,
        )

    def _detail_path(self, record_id: str | int) -> str:
        return f"{self.path}/{path_segment(record_id)}"

    def _get(self, record_id: str | int) -> T:
        return self.parse(expect_object(self._http.get(self._detail_path(record_id)), "a record"))

    def _create(self, payload: dict[str, Any]) -> T:
        return self.parse(expect_object(self._http.post(self.path, json=payload), "the created record"))

    def _update(self, record_id: str | int, payload: dict[str, Any]) -> T:
        return self.parse(expect_object(self._http.patch(self._detail_path(record_id), json=payload), "a record"))

    def _delete(self, record_id: str | int) -> None:
        self._http.delete(self._detail_path(record_id))
