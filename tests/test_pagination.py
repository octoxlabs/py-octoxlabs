from __future__ import annotations

from collections.abc import Callable
from itertools import islice

from octoxlabs import Page
from octoxlabs._pagination import iterate_pages


def numbers(total: int) -> tuple[list[tuple[int, int]], Callable[[int, int], Page[int]]]:
    """A fake paginated listing of ``range(total)`` that records each ``(page, size)`` it was asked for."""
    requests: list[tuple[int, int]] = []

    def fetch(page: int, size: int) -> Page[int]:
        requests.append((page, size))
        start = (page - 1) * size
        return Page(items=list(range(start, min(start + size, total))), count=total, page=page, size=size)

    return requests, fetch


def test_page_has_next() -> None:
    assert Page(items=[1, 2], count=5, page=1, size=2).has_next
    assert not Page(items=[5], count=5, page=3, size=2).has_next
    assert not Page(items=[], count=0, page=1, size=2).has_next


def test_page_is_iterable_and_sized() -> None:
    page = Page(items=["a", "b"], count=10, page=1, size=2)

    assert list(page) == ["a", "b"]
    assert len(page) == 2


def test_iterate_pages_yields_every_record() -> None:
    requests, fetch = numbers(7)

    assert list(iterate_pages(fetch, page_size=3)) == list(range(7))
    assert requests == [(1, 3), (2, 3), (3, 3)]


def test_iterate_pages_stops_on_exact_boundary() -> None:
    requests, fetch = numbers(6)

    assert list(iterate_pages(fetch, page_size=3)) == list(range(6))
    assert requests == [(1, 3), (2, 3)]


def test_iterate_pages_is_lazy() -> None:
    requests, fetch = numbers(1000)

    assert list(islice(iterate_pages(fetch, page_size=10), 15)) == list(range(15))
    assert requests == [(1, 10), (2, 10)]


def test_iterate_pages_stops_on_empty_page_even_if_count_says_more() -> None:
    def fetch(page: int, size: int) -> Page[int]:
        return Page(items=[], count=100, page=page, size=size)

    assert list(iterate_pages(fetch, page_size=10)) == []
