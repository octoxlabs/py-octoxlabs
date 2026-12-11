"""Activities: what users did, and the platform's own logs."""

from __future__ import annotations

import builtins
from collections.abc import Iterator, Sequence
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Final, TypeAlias

from octoxlabs._pagination import Page, iterate_pages
from octoxlabs.exceptions import BadRequestError, InvalidResponseError, UnsupportedError
from octoxlabs.models import Activity, ActivityLevel, ActivityVerb, SystemLog
from octoxlabs.resources._base import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    ModelResource,
    check_page,
    compact,
    expect_object,
)

if TYPE_CHECKING:
    from octoxlabs._http import HTTPClient

__all__ = ["LOG_LEVELS", "ActivitiesResource", "Moment"]

Moment: TypeAlias = date | datetime
"""A bound of a date range. A date alone covers the whole day: from its start as ``since``, to its end as ``until``.
A datetime without a time zone is in the server's time zone."""

VERBS_PATH: Final = "/activities/verbs"
SYSTEM_PATH: Final = "/activities/system"
LOG_LEVELS: Final = ("DEBUG", "INFO", "WARNING", "ERROR")


class ActivitiesResource(ModelResource[Activity]):
    """What users did, newest first, and the platform's system logs."""

    path = "/activities/activities"
    parse = Activity.from_api

    def __init__(self, http: HTTPClient) -> None:
        super().__init__(http)
        self._ranges_checked: set[str] = set()

    def list(
        self,
        *,
        user_ids: Sequence[int] | None = None,
        anonymous: bool = False,
        level: ActivityLevel | int | None = None,
        verb: int | None = None,
        search: str | None = None,
        since: Moment | None = None,
        until: Moment | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[Activity]:
        """List activities, newest first.

        Args:
            user_ids: Only these users' activities.
            anonymous: Only activities without a user: requests that were not signed in, and every activity of a
                deleted user.
            level: Only activities of this level.
            verb: Only activities of this kind; :meth:`verbs` lists them.
            search: Words that must all appear in the activity: its user, address, text or record.
            since: Only activities from this moment on; see :data:`Moment`.
            until: Only activities up to this moment; see :data:`Moment`.

        Raises:
            UnsupportedError: ``since`` or ``until`` is given and the server cannot filter by date.
        """
        params = _activity_filters(user_ids, anonymous, level, verb, search) | self._range(self.path, since, until)
        return self._list(page=page, size=size, params=params)

    def iter(
        self,
        *,
        user_ids: Sequence[int] | None = None,
        anonymous: bool = False,
        level: ActivityLevel | int | None = None,
        verb: int | None = None,
        search: str | None = None,
        since: Moment | None = None,
        until: Moment | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[Activity]:
        params = _activity_filters(user_ids, anonymous, level, verb, search) | self._range(self.path, since, until)
        return self._iter(page_size=page_size, params=params)

    def get(self, activity_id: int) -> Activity:
        """An activity, with the record it was about as it was."""
        return self._get(activity_id)

    def verbs(self, *, search: str | None = None) -> builtins.list[ActivityVerb]:
        """The kinds of activity, such as ``created`` or ``logged in successfully``."""
        data = self._http.get(VERBS_PATH, params=compact(search=search or None))
        if not isinstance(data, builtins.list):
            raise InvalidResponseError(f"GET {VERBS_PATH} returned {type(data).__name__}, not a list")
        return [ActivityVerb.from_api(item) for item in data]

    def system_logs(
        self,
        *,
        level: str | None = None,
        source: str | None = None,
        module: str | None = None,
        discovery_id: int | None = None,
        text: str | None = None,
        since: Moment | None = None,
        until: Moment | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[SystemLog]:
        """List the platform's logs, newest first.

        Args:
            level: Only logs of this level: ``DEBUG``, ``INFO``, ``WARNING`` or ``ERROR``.
            source: Only logs of this adapter, by its slug, or of this part of the platform, such as ``discovery``.
            module: Only logs of this module.
            discovery_id: Only the logs of this discovery.
            text: Only logs whose message holds this phrase.
            since: Only logs from this moment on; see :data:`Moment`.
            until: Only logs up to this moment; see :data:`Moment`.

        Raises:
            UnsupportedError: ``since`` or ``until`` is given and the server cannot filter by date.
        """
        check_page(page, size)
        params = (
            _log_filters(level, source, module, discovery_id, text)
            | self._range(SYSTEM_PATH, since, until)
            | {"page": page, "size": size}
        )
        data = expect_object(self._http.get(SYSTEM_PATH, params=params), "a page")
        results = data.get("results")
        if not isinstance(results, builtins.list):
            raise InvalidResponseError(f"GET {SYSTEM_PATH} returned a page without results")
        return Page(
            items=[SystemLog.from_api(item) for item in results],
            count=int(data.get("count", 0)),
            page=page,
            size=size,
        )

    def iter_system_logs(
        self,
        *,
        level: str | None = None,
        source: str | None = None,
        module: str | None = None,
        discovery_id: int | None = None,
        text: str | None = None,
        since: Moment | None = None,
        until: Moment | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[SystemLog]:
        """Every log the filters match, newest first. Logs of a discovery download whole with
        :meth:`DiscoveriesResource.download_logs`."""
        return iterate_pages(
            lambda page, size: self.system_logs(
                level=level,
                source=source,
                module=module,
                discovery_id=discovery_id,
                text=text,
                since=since,
                until=until,
                page=page,
                size=size,
            ),
            page_size,
        )

    def clear_system_logs(
        self,
        *,
        level: str | None = None,
        source: str | None = None,
        module: str | None = None,
        discovery_id: int | None = None,
        text: str | None = None,
        since: Moment | None = None,
        until: Moment | None = None,
    ) -> None:
        """Delete the system logs the filters match; with none, every system log. They are deleted in the
        background, after this returns.

        Raises:
            UnsupportedError: ``since`` or ``until`` is given and the server cannot filter by date. Nothing is
                deleted: such a server would delete the logs of every date.
        """
        params = _log_filters(level, source, module, discovery_id, text) | self._range(SYSTEM_PATH, since, until)
        self._http.request("DELETE", SYSTEM_PATH, params=params)

    def _range(self, path: str, since: Moment | None, until: Moment | None) -> dict[str, Any]:
        """The date range parameters, once the server is known to read them.

        A server that does not know them ignores them and answers as if no range were given, which would list, or
        delete, records of every date. So the first range sent to each endpoint is preceded by one with an invalid
        bound: a server that reads the parameters refuses it.
        """
        params = compact(since=_moment(since), until=_moment(until))
        if not params or path in self._ranges_checked:
            return params
        try:
            self._http.get(path, params={"since": "-", "page": 1, "size": 1})
        except BadRequestError as error:
            if isinstance(error.body, dict) and "since" in error.body:
                self._ranges_checked.add(path)
                return params
            raise
        raise UnsupportedError(
            f"This server cannot filter {path} by date (since, until); it needs a newer Octoxlabs version"
        )


def _activity_filters(
    user_ids: Sequence[int] | None,
    anonymous: bool,
    level: ActivityLevel | int | None,
    verb: int | None,
    search: str | None,
) -> dict[str, Any]:
    if anonymous and user_ids:
        # The server would AND them, and no activity both has these users and has none.
        raise ValueError("Give user_ids or anonymous, not both")
    return compact(
        user__in=",".join(map(str, user_ids)) if user_ids else None,
        user__isnull="true" if anonymous else None,
        level=int(level) if level is not None else None,
        verb=verb,
        search=search or None,
    )


def _moment(value: Moment | None) -> str | None:
    if value is None:
        return None
    if not isinstance(value, date):
        raise TypeError(f"A date range bound must be a date or a datetime, not {type(value).__name__}")
    return value.isoformat()


def _log_filters(
    level: str | None, source: str | None, module: str | None, discovery_id: int | None, text: str | None
) -> dict[str, Any]:
    if level is not None and level.upper() not in LOG_LEVELS:
        raise ValueError(f"Unknown log level {level!r}; the levels are {', '.join(LOG_LEVELS)}")
    return compact(
        level=level.upper() if level else None,
        adapter_slug=source or None,
        module=module or None,
        discovery_id=discovery_id,
        text=text or None,
    )
