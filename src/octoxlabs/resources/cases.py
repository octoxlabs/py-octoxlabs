"""Case management: cases, their items and comments, labels, rules and teams. Licensed by its own module."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Sequence
from datetime import date
from typing import TYPE_CHECKING, Any, Final, Literal, TypeVar

from octoxlabs._pagination import Page, iterate_pages
from octoxlabs._waiting import wait_until
from octoxlabs.exceptions import InvalidResponseError
from octoxlabs.models import (
    Case,
    CaseComment,
    CaseCreation,
    CaseHistoryEntry,
    CaseItem,
    CaseJob,
    CaseLabel,
    CasePriority,
    CaseRule,
    CaseStatus,
    CaseTargets,
    Inventory,
    Team,
)
from octoxlabs.resources._base import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    UNSET,
    ModelResource,
    Unset,
    bool_param,
    changes,
    check_page,
    compact,
    expect_object,
    path_segment,
)

if TYPE_CHECKING:
    from octoxlabs._http import HTTPClient
    from octoxlabs.models import JSON

__all__ = [
    "CaseLabelsResource",
    "CaseMode",
    "CaseRulesResource",
    "CasesResource",
    "TeamsResource",
    "parse_case_id",
]

T = TypeVar("T")

CaseMode = Literal["single", "per_target", "per_owner"]
"""``single``: one case for every record. ``per_target``: one case per record (at most 500). ``per_owner``: one case
per owner of the records, assigned to that owner."""

CASE_INVENTORIES: Final = (Inventory.DEVICE, Inventory.VULNERABILITY)
_CASE_KEY = re.compile(r"(?:OCM-)?(\d+)", re.IGNORECASE)


def parse_case_id(case: int | str) -> int:
    """A case's id from its id or its key, such as ``OCM-12``.

    Raises:
        ValueError: ``case`` is neither.
    """
    if isinstance(case, int):
        return case
    match = _CASE_KEY.fullmatch(case.strip())
    if match is None:
        raise ValueError(f"{case!r} is not a case id or key such as OCM-12")
    return int(match[1])


def _source(
    inventory: Inventory | str,
    asset_ids: Sequence[str] | None,
    query: str | None,
    query_id: str | None,
) -> dict[str, Any] | None:
    given = [value for value in (asset_ids, query, query_id) if value is not None]
    if not given:
        return None
    if len(given) > 1:
        raise ValueError("give one of asset_ids, query and query_id")
    chosen = Inventory(inventory)
    if chosen not in CASE_INVENTORIES:
        raise ValueError(f"cases track devices or vulnerabilities, not {chosen.value} records")
    source: dict[str, Any] = {"inventory": chosen.query_type}
    if asset_ids is not None:
        ids = list(dict.fromkeys(asset_ids))
        if not ids:
            raise ValueError("asset_ids is empty")
        source["asset_ids"] = ids
    elif query is not None:
        source["query_text"] = query
    else:
        source["query_id"] = query_id
    return source


def _ids(values: Sequence[int] | None) -> list[int] | None:
    return list(dict.fromkeys(values)) if values is not None else None


def _joined(values: Sequence[Any] | None) -> str | None:
    return ",".join(str(value) for value in values) if values else None


def _date(value: date | Unset | None) -> str | Unset | None:
    return value.isoformat() if isinstance(value, date) else value


class CasesResource(ModelResource[Case]):
    """Cases: work on inventory records, assigned to a user or a team.

    Every method that takes a case accepts its id or its key, such as ``"OCM-12"``. A case the token's user cannot
    see is a :class:`~octoxlabs.NotFoundError`.
    """

    path = "/cases/cases"
    parse = Case.from_api

    def list(
        self,
        *,
        status: Sequence[CaseStatus | str] | None = None,
        priority: Sequence[CasePriority | int] | None = None,
        assignee_ids: Sequence[int] | None = None,
        unassigned: bool = False,
        mine: bool = False,
        team_ids: Sequence[int] | None = None,
        label_ids: Sequence[int] | None = None,
        keys: Sequence[int | str] | None = None,
        is_open: bool | None = None,
        search: str | None = None,
        ordering: str | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[Case]:
        """List the cases the token's user can see, newest first.

        Args:
            status: Only cases with one of these statuses.
            priority: Only cases with one of these priorities.
            assignee_ids: Only cases assigned to one of these users.
            unassigned: Only cases without an assignee; with ``assignee_ids``, those too.
            mine: Only cases assigned to the token's user.
            team_ids: Only cases of one of these teams.
            label_ids: Only cases with one of these labels.
            keys: Only these cases, by id or key.
            is_open: Only open cases (not done or cancelled), or only closed ones.
            search: Matches the title, the description and the key.
            ordering: ``priority``, ``due_date``, ``status``, ``created_at`` or ``updated_at``; prefix ``-`` to
                reverse.
        """
        params = self._filters(
            status=status,
            priority=priority,
            assignee_ids=assignee_ids,
            unassigned=unassigned,
            mine=mine,
            team_ids=team_ids,
            label_ids=label_ids,
            keys=keys,
            is_open=is_open,
            search=search,
        )
        return self._list(page=page, size=size, params=compact(**params, ordering=ordering))

    def iter(
        self,
        *,
        status: Sequence[CaseStatus | str] | None = None,
        priority: Sequence[CasePriority | int] | None = None,
        assignee_ids: Sequence[int] | None = None,
        unassigned: bool = False,
        mine: bool = False,
        team_ids: Sequence[int] | None = None,
        label_ids: Sequence[int] | None = None,
        keys: Sequence[int | str] | None = None,
        is_open: bool | None = None,
        search: str | None = None,
        ordering: str | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[Case]:
        """Iterate over the cases the token's user can see. Takes the same filters as :meth:`list`."""
        params = self._filters(
            status=status,
            priority=priority,
            assignee_ids=assignee_ids,
            unassigned=unassigned,
            mine=mine,
            team_ids=team_ids,
            label_ids=label_ids,
            keys=keys,
            is_open=is_open,
            search=search,
        )
        return self._iter(page_size=page_size, params=compact(**params, ordering=ordering))

    def counts(
        self,
        *,
        assignee_ids: Sequence[int] | None = None,
        unassigned: bool = False,
        mine: bool = False,
        team_ids: Sequence[int] | None = None,
        label_ids: Sequence[int] | None = None,
        search: str | None = None,
    ) -> dict[CaseStatus, int]:
        """How many cases the token's user can see, per status. Takes filters of :meth:`list`."""
        params = self._filters(
            assignee_ids=assignee_ids,
            unassigned=unassigned,
            mine=mine,
            team_ids=team_ids,
            label_ids=label_ids,
            search=search,
        )
        data = expect_object(self._http.get(f"{self.path}/counts", params=params), "the case counts")
        return {CaseStatus(status): int(count) for status, count in data.items() if isinstance(count, int)}

    def get(self, case: int | str) -> Case:
        """A case with its related cases."""
        return self._get(parse_case_id(case))

    def preview(
        self,
        *,
        inventory: Inventory | str = Inventory.DEVICE,
        asset_ids: Sequence[str] | None = None,
        query: str | None = None,
        query_id: str | None = None,
    ) -> CaseTargets:
        """What a case source resolves to, without creating anything. Takes the source arguments of
        :meth:`create`; a vulnerability source counts the devices the vulnerabilities are on."""
        source = _source(inventory, asset_ids, query, query_id)
        if source is None:
            raise ValueError("give one of asset_ids, query and query_id")
        data = self._http.post(f"{self.path}/resolve-targets", json={"source": source})
        return CaseTargets.from_api(expect_object(data, "the case targets"))

    def create(
        self,
        title: str,
        *,
        assignee_id: int | None = None,
        team_id: int | None = None,
        description: str | None = None,
        status: CaseStatus | str | None = None,
        priority: CasePriority | int | None = None,
        due_date: date | None = None,
        label_ids: Sequence[int] | None = None,
        inventory: Inventory | str = Inventory.DEVICE,
        asset_ids: Sequence[str] | None = None,
        query: str | None = None,
        query_id: str | None = None,
        mode: CaseMode = "single",
    ) -> CaseCreation:
        """Create cases, for records of the device or vulnerability inventory or for none.

        A case needs an assignee or a team, and an assignee must be a member or the lead of the team; the
        ``per_owner`` mode, and the auto-assign setting, assign cases to the records' owners instead.

        A vulnerability source tracks the devices the vulnerabilities are on: one item per vulnerability and device.
        Selections of more than 500 items, or 20 cases, are created in the background: the result then holds no
        cases but a ``job_id`` to pass to :meth:`wait_for_job`.

        Args:
            title: With ``per_target`` and ``per_owner``, each case's title adds the record or the owner.
            description: Rich text: HTML limited to paragraphs, headings, lists, links, emphasis and code.
            inventory: The inventory of the source, devices or vulnerabilities.
            asset_ids: Records by id: hostnames, or vulnerability ids (CVEs, and ``PT-`` ids of pentest findings).
            query: The records that match a query of the inventory.
            query_id: The records that match a saved query, which must belong to ``inventory``.
            mode: How the records are split into cases; the grouped modes need a source.
        """
        source = _source(inventory, asset_ids, query, query_id)
        if mode != "single" and source is None:
            raise ValueError(f"the {mode} mode needs records: give asset_ids, query or query_id")
        payload = compact(
            title=title,
            description=description,
            status=status,
            priority=int(priority) if priority is not None else None,
            assignee=assignee_id,
            team=team_id,
            due_date=due_date.isoformat() if due_date is not None else None,
            labels=_ids(label_ids),
            source=source,
            mode=mode,
        )
        data = self._http.post(self.path, json=payload)
        if isinstance(data, dict) and "job_id" in data and "id" not in data:
            return CaseCreation(cases=[], job_id=str(data["job_id"]))
        created = data if isinstance(data, list) else [expect_object(data, "the created case")]
        return CaseCreation(cases=[Case.from_api(item) for item in created if isinstance(item, dict)], job_id=None)

    def job(self, job_id: str) -> CaseJob:
        """A background case creation, by the ``job_id`` :meth:`create` returned."""
        data = self._http.get(f"{self.path}/jobs/{path_segment(job_id)}")
        return CaseJob.from_api(job_id, expect_object(data, "the case job"))

    def wait_for_job(
        self,
        job_id: str,
        *,
        interval: float = 2,
        timeout: float | None = None,
        on_update: Callable[[CaseJob], None] | None = None,
    ) -> CaseJob:
        """Wait for a background case creation to end, and return it: check its ``status``.

        Raises:
            WaitTimeoutError: The job did not end within ``timeout`` seconds; ``last`` holds it as last seen.
        """
        return wait_until(
            lambda: self.job(job_id),
            lambda job: job.is_finished,
            interval=interval,
            timeout=timeout,
            on_update=on_update,
            what=f"Case job {job_id}",
        )

    def update(
        self,
        case: int | str,
        *,
        title: str | None = None,
        description: str | None = None,
        status: CaseStatus | str | None = None,
        priority: CasePriority | int | None = None,
        assignee_id: int | Unset | None = UNSET,
        team_id: int | Unset | None = UNSET,
        due_date: date | Unset | None = UNSET,
        label_ids: Sequence[int] | None = None,
    ) -> Case:
        """Change a case. Only the arguments given change; ``None`` clears the assignee, the team or the due date.

        Moving a case to ``done`` resolves its open items. ``label_ids`` replaces the labels.
        """
        payload = compact(
            title=title,
            description=description,
            status=status,
            priority=int(priority) if priority is not None else None,
            labels=_ids(label_ids),
        ) | changes(assignee=assignee_id, team=team_id, due_date=_date(due_date))
        return self._update(parse_case_id(case), payload)

    def delete(self, case: int | str) -> None:
        self._delete(parse_case_id(case))

    def split(
        self,
        case: int | str,
        *,
        assignee_id: int,
        item_ids: Sequence[int] | None = None,
        query: str | None = None,
    ) -> tuple[Case, Case]:
        """Move items of a case to a new case, and return the case and the new one.

        The new case keeps the team; its assignee must be a member or the lead of the team. A done or cancelled
        case cannot be split, and at least one item must stay.

        Args:
            item_ids: The items to move.
            query: Move the items whose records match this query.
        """
        if (item_ids is None) == (query is None):
            raise ValueError("give one of item_ids and query")
        payload = compact(assignee=assignee_id, item_ids=_ids(item_ids), query_text=query)
        data = expect_object(
            self._http.post(f"{self._detail_path(parse_case_id(case))}/split", json=payload), "the split cases"
        )
        try:
            return Case.from_api(data["case"]), Case.from_api(data["created"])
        except (KeyError, TypeError) as exc:
            raise InvalidResponseError("The split answer did not hold both cases") from exc

    # -- Items --------------------------------------------------------------------------------------------------

    def items(
        self,
        case: int | str,
        *,
        search: str | None = None,
        is_resolved: bool | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[CaseItem]:
        """List the records a case tracks.

        Args:
            search: Matches the record, the vulnerability, a pentest finding's title and the owner.
            is_resolved: Only resolved items, or only open ones.
        """
        params = compact(search=search or None, is_resolved=bool_param(is_resolved))
        return _page(self._http, self._items_path(case), CaseItem.from_api, page=page, size=size, params=params)

    def iter_items(
        self,
        case: int | str,
        *,
        search: str | None = None,
        is_resolved: bool | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[CaseItem]:
        """Iterate over the records a case tracks. Takes the filters of :meth:`items`."""
        params = compact(search=search or None, is_resolved=bool_param(is_resolved))
        path = self._items_path(case)
        return iterate_pages(
            lambda page, size: _page(self._http, path, CaseItem.from_api, page=page, size=size, params=params),
            page_size,
        )

    def add_items(self, case: int | str, *, asset_ids: Sequence[str], inventory: Inventory | str = "device") -> int:
        """Add records to a case, and return how many were added; records it already tracks are skipped."""
        chosen = Inventory(inventory)
        ids = list(dict.fromkeys(asset_ids))
        if not ids:
            raise ValueError("asset_ids is empty")
        payload = {"inventory": chosen.query_type, "items": [{"primary_key": asset_id} for asset_id in ids]}
        data = expect_object(self._http.post(self._items_path(case), json=payload), "the added items")
        return int(data.get("added", 0))

    def resolve_items(self, case: int | str, item_ids: Sequence[int], *, resolved: bool = True) -> int:
        """Mark items resolved, or open again, and return how many changed.

        Resolving every item moves an open case to ``verification``; resolving some moves a ``backlog`` or
        ``todo`` case to ``in_progress``.
        """
        payload = {"item_ids": _ids(item_ids), "is_resolved": resolved}
        data = expect_object(self._http.post(f"{self._items_path(case)}/resolve", json=payload), "the resolved items")
        return int(data.get("updated", 0))

    def remove_items(self, case: int | str, item_ids: Sequence[int]) -> int:
        """Stop tracking items, and return how many were removed."""
        data = expect_object(
            self._http.post(f"{self._items_path(case)}/remove", json={"item_ids": _ids(item_ids)}),
            "the removed items",
        )
        return int(data.get("removed", 0))

    # -- Comments and history -----------------------------------------------------------------------------------

    def comments(self, case: int | str, *, page: int = 1, size: int = DEFAULT_PAGE_SIZE) -> Page[CaseComment]:
        """The comment threads of a case, oldest first, each with its replies."""
        return _page(self._http, self._comments_path(case), CaseComment.from_api, page=page, size=size)

    def iter_comments(self, case: int | str, *, page_size: int = MAX_PAGE_SIZE) -> Iterator[CaseComment]:
        path = self._comments_path(case)
        return iterate_pages(
            lambda page, size: _page(self._http, path, CaseComment.from_api, page=page, size=size), page_size
        )

    def add_comment(self, case: int | str, body: str, *, parent_id: int | None = None) -> CaseComment:
        """Comment on a case, or reply to a thread. Commenting subscribes the token's user to the case.

        Args:
            body: Rich text, as a case's description.
            parent_id: The top-level comment to reply to.
        """
        payload = compact(body=body, parent=parent_id)
        return CaseComment.from_api(
            expect_object(self._http.post(self._comments_path(case), json=payload), "the comment")
        )

    def update_comment(self, case: int | str, comment_id: int, body: str) -> CaseComment:
        """Change a comment of the token's user."""
        data = self._http.patch(f"{self._comments_path(case)}/{comment_id}", json={"body": body})
        return CaseComment.from_api(expect_object(data, "the comment"))

    def delete_comment(self, case: int | str, comment_id: int) -> None:
        """Delete a comment of the token's user, with its replies."""
        self._http.delete(f"{self._comments_path(case)}/{comment_id}")

    def history(self, case: int | str, *, page: int = 1, size: int = DEFAULT_PAGE_SIZE) -> Page[CaseHistoryEntry]:
        """The changes to a case, newest first."""
        path = f"{self._detail_path(parse_case_id(case))}/history"
        return _page(self._http, path, CaseHistoryEntry.from_api, page=page, size=size)

    def iter_history(self, case: int | str, *, page_size: int = MAX_PAGE_SIZE) -> Iterator[CaseHistoryEntry]:
        path = f"{self._detail_path(parse_case_id(case))}/history"
        return iterate_pages(
            lambda page, size: _page(self._http, path, CaseHistoryEntry.from_api, page=page, size=size), page_size
        )

    def _items_path(self, case: int | str) -> str:
        return f"{self._detail_path(parse_case_id(case))}/items"

    def _comments_path(self, case: int | str) -> str:
        return f"{self._detail_path(parse_case_id(case))}/comments"

    @staticmethod
    def _filters(
        *,
        status: Sequence[CaseStatus | str] | None = None,
        priority: Sequence[CasePriority | int] | None = None,
        assignee_ids: Sequence[int] | None = None,
        unassigned: bool = False,
        mine: bool = False,
        team_ids: Sequence[int] | None = None,
        label_ids: Sequence[int] | None = None,
        keys: Sequence[int | str] | None = None,
        is_open: bool | None = None,
        search: str | None = None,
    ) -> dict[str, Any]:
        assignees = [str(assignee) for assignee in assignee_ids or ()] + (["none"] if unassigned else [])
        return compact(
            status=_joined(status),
            priority=_joined([int(value) for value in priority] if priority else None),
            assignee=_joined(assignees),
            assignee_scope="me" if mine else None,
            team=_joined(team_ids),
            labels=_joined(label_ids),
            key__in=_joined([parse_case_id(key) for key in keys] if keys else None),
            is_open=bool_param(is_open),
            search=search or None,
        )


def _page(
    http: HTTPClient,
    path: str,
    parse: Callable[[JSON], T],
    *,
    page: int,
    size: int,
    params: dict[str, Any] | None = None,
) -> Page[T]:
    check_page(page, size)
    data = expect_object(http.get(path, params={**(params or {}), "page": page, "size": size}), "a page")
    results = data.get("results")
    if not isinstance(results, list):
        raise InvalidResponseError(f"GET {path} returned a page without results")
    return Page(items=[parse(item) for item in results], count=int(data.get("count", 0)), page=page, size=size)


class CaseLabelsResource(ModelResource[CaseLabel]):
    """Labels put on cases. Anyone who sees cases can use them; changing them requires administrator rights."""

    path = "/cases/labels"
    parse = CaseLabel.from_api

    def list(self, *, search: str | None = None, page: int = 1, size: int = DEFAULT_PAGE_SIZE) -> Page[CaseLabel]:
        return self._list(page=page, size=size, params=compact(search=search or None))

    def iter(self, *, search: str | None = None, page_size: int = MAX_PAGE_SIZE) -> Iterator[CaseLabel]:
        return self._iter(page_size=page_size, params=compact(search=search or None))

    def get(self, label_id: int) -> CaseLabel:
        return self._get(label_id)

    def find(self, name: str) -> CaseLabel | None:
        """The label with this name, compared case-insensitively as the server keeps names unique."""
        return self._find(lambda label: label.name.casefold() == name.strip().casefold(), search=name.strip())

    def create(self, name: str, *, color: str | None = None) -> CaseLabel:
        """Create a label. ``color`` is a hex color such as ``#64748B``, the default."""
        return self._create(compact(name=name, color=color))

    def update(self, label_id: int, *, name: str | None = None, color: str | None = None) -> CaseLabel:
        return self._update(label_id, compact(name=name, color=color))

    def delete(self, label_id: int) -> None:
        """Delete a label; the cases keep everything else."""
        self._delete(label_id)


class CaseRulesResource(ModelResource[CaseRule]):
    """Rules that open cases for the records of a saved query after every discovery. Administrators only."""

    path = "/cases/rules"
    parse = CaseRule.from_api

    def list(
        self, *, enabled: bool | None = None, search: str | None = None, page: int = 1, size: int = DEFAULT_PAGE_SIZE
    ) -> Page[CaseRule]:
        return self._list(page=page, size=size, params=compact(enabled=bool_param(enabled), search=search or None))

    def iter(
        self, *, enabled: bool | None = None, search: str | None = None, page_size: int = MAX_PAGE_SIZE
    ) -> Iterator[CaseRule]:
        return self._iter(page_size=page_size, params=compact(enabled=bool_param(enabled), search=search or None))

    def get(self, rule_id: int) -> CaseRule:
        return self._get(rule_id)

    def create(
        self,
        name: str,
        *,
        query_id: str,
        title: str,
        mode: CaseMode = "single",
        description: str | None = None,
        priority: CasePriority | int | None = None,
        assignee_id: int | None = None,
        team_id: int | None = None,
        due_in_days: int | None = None,
        label_ids: Sequence[int] | None = None,
        enabled: bool = True,
    ) -> CaseRule:
        """Create a rule. Its cases open after the next discovery, or when it is :meth:`run`.

        Args:
            query_id: A saved query of the device or vulnerability inventory.
            title: The case title; ``{count}`` and ``{query}`` are filled in.
            due_in_days: Each case is due this many days after it opens.
        """
        return self._create(
            compact(
                name=name,
                query=query_id,
                title=title,
                mode=mode,
                description=description,
                priority=int(priority) if priority is not None else None,
                assignee=assignee_id,
                team=team_id,
                due_in_days=due_in_days,
                labels=_ids(label_ids),
                enabled=enabled,
            )
        )

    def update(
        self,
        rule_id: int,
        *,
        name: str | None = None,
        query_id: str | None = None,
        title: str | None = None,
        mode: CaseMode | None = None,
        description: str | None = None,
        priority: CasePriority | int | None = None,
        assignee_id: int | Unset | None = UNSET,
        team_id: int | Unset | None = UNSET,
        due_in_days: int | Unset | None = UNSET,
        label_ids: Sequence[int] | None = None,
        enabled: bool | None = None,
    ) -> CaseRule:
        """Change a rule. Only the arguments given change; ``None`` clears the assignee, team or due days."""
        payload = compact(
            name=name,
            query=query_id,
            title=title,
            mode=mode,
            description=description,
            priority=int(priority) if priority is not None else None,
            labels=_ids(label_ids),
            enabled=enabled,
        ) | changes(assignee=assignee_id, team=team_id, due_in_days=due_in_days)
        return self._update(rule_id, payload)

    def delete(self, rule_id: int) -> None:
        """Delete a rule; the cases it opened stay."""
        self._delete(rule_id)

    def run(self, rule_id: int) -> None:
        """Run a rule now, in the background: it opens cases for matches no open case of the rule holds."""
        self._http.post(f"{self._detail_path(rule_id)}/run")


class TeamsResource(ModelResource[Team]):
    """Teams cases are assigned to. Teams form a tree: a lead sees the cases of every team below."""

    path = "/users/teams"
    parse = Team.from_api

    def list(self, *, search: str | None = None, page: int = 1, size: int = DEFAULT_PAGE_SIZE) -> Page[Team]:
        return self._list(page=page, size=size, params=compact(search=search or None))

    def iter(self, *, search: str | None = None, page_size: int = MAX_PAGE_SIZE) -> Iterator[Team]:
        return self._iter(page_size=page_size, params=compact(search=search or None))

    def get(self, team_id: int) -> Team:
        return self._get(team_id)

    def find(self, name: str) -> Team | None:
        """The team with exactly this name, or ``None``."""
        return self._find(lambda team: team.name == name, search=name)

    def create(
        self,
        name: str,
        *,
        email: str | None = None,
        parent_id: int | None = None,
        lead_id: int | None = None,
        member_ids: Sequence[int] | None = None,
    ) -> Team:
        """Create a team.

        Args:
            email: The team's address; cases are assigned to the team whose address owns their records.
            parent_id: The team above it.
            lead_id: The user who leads it, a member without being listed.
        """
        return self._create(compact(name=name, email=email, parent=parent_id, lead=lead_id, members=_ids(member_ids)))

    def update(
        self,
        team_id: int,
        *,
        name: str | None = None,
        email: str | None = None,
        parent_id: int | Unset | None = UNSET,
        lead_id: int | Unset | None = UNSET,
        member_ids: Sequence[int] | None = None,
    ) -> Team:
        """Change a team. Only the arguments given change; ``None`` clears the parent or the lead.

        ``member_ids`` replaces the members.
        """
        payload = compact(name=name, email=email, members=_ids(member_ids)) | changes(parent=parent_id, lead=lead_id)
        return self._update(team_id, payload)

    def delete(self, team_id: int) -> None:
        """Delete a team. A team with sub-teams or open cases cannot be deleted."""
        self._delete(team_id)
