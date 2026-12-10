"""Activities: what users did, and the platform's own logs."""

from __future__ import annotations

import builtins
from collections.abc import Iterator, Sequence
from typing import Any, Final

from octoxlabs._pagination import Page, iterate_pages
from octoxlabs.exceptions import InvalidResponseError
from octoxlabs.models import Activity, ActivityLevel, ActivityVerb, SystemLog
from octoxlabs.resources._base import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    ModelResource,
    check_page,
    compact,
    expect_object,
)

__all__ = ["LOG_LEVELS", "ActivitiesResource"]

VERBS_PATH: Final = "/activities/verbs"
SYSTEM_PATH: Final = "/activities/system"
LOG_LEVELS: Final = ("DEBUG", "INFO", "WARNING", "ERROR")


class ActivitiesResource(ModelResource[Activity]):
    """What users did, newest first, and the platform's system logs."""

    path = "/activities/activities"
    parse = Activity.from_api

    def list(
        self,
        *,
        user_ids: Sequence[int] | None = None,
        anonymous: bool = False,
        level: ActivityLevel | int | None = None,
        verb: int | None = None,
        search: str | None = None,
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
        """
        return self._list(page=page, size=size, params=_activity_filters(user_ids, anonymous, level, verb, search))

    def iter(
        self,
        *,
        user_ids: Sequence[int] | None = None,
        anonymous: bool = False,
        level: ActivityLevel | int | None = None,
        verb: int | None = None,
        search: str | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[Activity]:
        return self._iter(page_size=page_size, params=_activity_filters(user_ids, anonymous, level, verb, search))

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
        """
        check_page(page, size)
        params = _log_filters(level, source, module, discovery_id, text) | {"page": page, "size": size}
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
    ) -> None:
        """Delete the system logs the filters match; with none, every system log. They are deleted in the
        background, after this returns."""
        self._http.request("DELETE", SYSTEM_PATH, params=_log_filters(level, source, module, discovery_id, text))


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
