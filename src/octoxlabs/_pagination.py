from __future__ import annotations

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import Generic, TypeVar

T = TypeVar("T")

__all__ = ["Page", "ScrollPage", "iterate_pages"]


@dataclass(frozen=True, slots=True)
class Page(Generic[T]):
    """One page of a list or search result.

    Attributes:
        items: The records on this page.
        count: The total number of records the server reports across all pages.
        page: The 1-based number of this page.
        size: The page size that was requested.
    """

    items: list[T]
    count: int
    page: int
    size: int

    @property
    def has_next(self) -> bool:
        """Whether a page after this one holds more records."""
        return self.page * self.size < self.count

    def __iter__(self) -> Iterator[T]:
        return iter(self.items)

    def __len__(self) -> int:
        return len(self.items)


@dataclass(frozen=True, slots=True)
class ScrollPage(Generic[T]):
    """One batch of a scroll, with the id that fetches the next one.

    Attributes:
        items: The records of this batch. An empty batch ends the scroll.
        count: The total number of records matching the query.
        scroll_id: Pass it back to fetch the next batch; ``None`` when the server ended the scroll.
    """

    items: list[T]
    count: int
    scroll_id: str | None

    @property
    def has_next(self) -> bool:
        """Whether the scroll can be continued with :attr:`scroll_id`."""
        return bool(self.items) and self.scroll_id is not None

    def __iter__(self) -> Iterator[T]:
        return iter(self.items)

    def __len__(self) -> int:
        return len(self.items)


def iterate_pages(fetch: Callable[[int, int], Page[T]], page_size: int) -> Iterator[T]:
    """Yield every record of a paginated listing, fetching one page at a time as the caller consumes them.

    Pages are requested by number. The ``next`` links in the server's responses are never followed: behind the
    web server's ``/api`` prefix they point at the wrong path.

    Args:
        fetch: Called with ``(page, size)``; returns that page.
        page_size: Records per request.
    """
    page = 1
    while True:
        current = fetch(page, page_size)
        yield from current.items
        if not current.items or not current.has_next:
            return
        page += 1
