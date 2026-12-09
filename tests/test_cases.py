"""Case management: cases, their items, comments and history, labels, rules and teams."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
import responses
from responses import matchers

from octoxlabs import UNSET, InvalidResponseError, OctoxLabs, WaitTimeoutError
from octoxlabs.models import (
    CaseItem,
    CaseJob,
    CasePriority,
    CaseStatus,
    Inventory,
    NamedRef,
)
from octoxlabs.resources.cases import parse_case_id
from tests.conftest import BASE_URL

CASES_URL = f"{BASE_URL}/cases/cases"
LABELS_URL = f"{BASE_URL}/cases/labels"
RULES_URL = f"{BASE_URL}/cases/rules"
TEAMS_URL = f"{BASE_URL}/users/teams"
ADMIN = {"id": 1, "username": "admin", "first_name": "Ada", "last_name": "Admin"}


def json_body(expected: dict[str, Any]) -> list[Any]:
    return [matchers.json_params_matcher(expected, strict_match=True)]


def query(expected: dict[str, str]) -> list[Any]:
    return [matchers.query_param_matcher(expected)]


def case(case_id: int = 12, **fields: Any) -> dict[str, Any]:
    return {
        "id": case_id,
        "key": f"OCM-{case_id}",
        "title": "Patch the web servers",
        "description": "<p>Before Friday</p>",
        "status": "in_progress",
        "priority": 3,
        "assignee": ADMIN,
        "team": {"id": 4, "name": "SOC"},
        "due_date": "2027-01-31",
        "completed_at": None,
        "labels": [{"id": 2, "name": "prod", "color": "#64748B"}],
        "progress": {"resolved": 1, "total": 3},
        "asset_count": 3,
        "related_cases": None,
        "rule": None,
        "external_issue": None,
        "user": ADMIN,
        "created_at": "2026-12-09T10:00:00Z",
        "updated_at": "2026-12-09T11:00:00Z",
        **fields,
    }


def page(*results: dict[str, Any], count: int | None = None) -> dict[str, Any]:
    return {"count": len(results) if count is None else count, "results": list(results)}


# -- Case ids -----------------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("value", "case_id"), [(12, 12), ("12", 12), ("OCM-12", 12), (" ocm-7 ", 7)])
def test_parse_case_id(value: int | str, case_id: int) -> None:
    assert parse_case_id(value) == case_id


@pytest.mark.parametrize("value", ["OCM-", "ABC-12", "twelve", ""])
def test_parse_case_id_refuses_other_text(value: str) -> None:
    with pytest.raises(ValueError, match="not a case id or key such as OCM-12"):
        parse_case_id(value)


# -- Cases --------------------------------------------------------------------------------------------------------


def test_case_model(api: responses.RequestsMock, client: OctoxLabs) -> None:
    related = [{"id": 13, "key": "OCM-13", "title": "Split", "status": "todo", "asset_count": 1}]
    issue = {"service": {"id": 1, "name": "Jira", "provider": "jira_cloud"}, "key": "SEC-4", "url": "https://j/4"}
    api.get(
        f"{CASES_URL}/12",
        json=case(related_cases=related, rule={"id": 5, "name": "Critical"}, external_issue=issue),
    )

    got = client.cases.get("OCM-12")

    assert (got.id, got.key, got.status, got.priority) == (12, "OCM-12", CaseStatus.IN_PROGRESS, CasePriority.HIGH)
    assert got.status.is_open
    assert got.assignee == NamedRef(id=1, name="admin")
    assert got.team == NamedRef(id=4, name="SOC")
    assert got.due_date == date(2027, 1, 31)
    assert [label.name for label in got.labels] == ["prod"]
    assert (got.resolved_items, got.total_items, got.asset_count) == (1, 3, 3)
    assert [(ref.id, ref.name) for ref in got.related_cases] == [(13, "OCM-13")]
    assert got.rule == NamedRef(id=5, name="Critical")
    assert (got.external_issue_key, got.external_issue_url) == ("SEC-4", "https://j/4")
    assert got.created_by == NamedRef(id=1, name="admin")


def test_case_model_tolerates_missing_and_new_values(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        f"{CASES_URL}/5",
        json={"id": 5, "status": "archived", "priority": 9, "due_date": "soon", "assignee": None, "team": "x"},
    )

    got = client.cases.get(5)

    assert (got.key, got.status.value, got.status.is_open, int(got.priority)) == ("OCM-5", "archived", True, 9)
    assert (got.due_date, got.assignee, got.team, got.labels, got.total_items) == (None, None, None, [], 0)
    assert not CaseStatus.DONE.is_open


def test_case_model_without_a_due_date(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{CASES_URL}/5", json=case(5, due_date=None))

    assert client.cases.get(5).due_date is None


def test_a_status_is_text() -> None:
    with pytest.raises(ValueError, match="5 is not a valid CaseStatus"):
        CaseStatus(5)  # type: ignore[arg-type]


def test_unset_reads_well() -> None:
    assert repr(UNSET) == "UNSET"


def test_list_sends_the_filters(api: responses.RequestsMock, client: OctoxLabs) -> None:
    expected = {
        "status": "todo,in_progress",
        "priority": "3,4",
        "assignee": "1,none",
        "assignee_scope": "me",
        "team": "4",
        "labels": "2,3",
        "key__in": "12,13",
        "is_open": "true",
        "search": "web",
        "ordering": "-priority",
        "page": "2",
        "size": "10",
    }
    api.get(CASES_URL, match=query(expected), json=page(case(), count=11))

    result = client.cases.list(
        status=[CaseStatus.TODO, "in_progress"],
        priority=[CasePriority.HIGH, 4],
        assignee_ids=[1],
        unassigned=True,
        mine=True,
        team_ids=[4],
        label_ids=[2, 3],
        keys=["OCM-12", 13],
        is_open=True,
        search="web",
        ordering="-priority",
        page=2,
        size=10,
    )

    assert (result.count, [item.key for item in result]) == (11, ["OCM-12"])


def test_iter_pages_through_the_cases(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(CASES_URL, match=query({"assignee": "none", "page": "1", "size": "1"}), json=page(case(1), count=2))
    api.get(CASES_URL, match=query({"assignee": "none", "page": "2", "size": "1"}), json=page(case(2), count=2))

    assert [item.id for item in client.cases.iter(unassigned=True, page_size=1)] == [1, 2]


def test_counts(api: responses.RequestsMock, client: OctoxLabs) -> None:
    counts = {"backlog": 1, "todo": 0, "in_progress": 2, "verification": 0, "done": 5, "cancelled": 0, "x": "y"}
    api.get(f"{CASES_URL}/counts", match=query({"team": "4"}), json=counts)

    got = client.cases.counts(team_ids=[4])

    assert got[CaseStatus.DONE] == 5
    assert len(got) == 6


def test_preview(api: responses.RequestsMock, client: OctoxLabs) -> None:
    answer = {
        "source_count": 2,
        "item_count": 5,
        "target_count": 4,
        "sample": [{"primary_key": "web-01", "source_key": "CVE-2024-1"}, "x"],
        "per_source": [{"id": "CVE-2024-1", "count": 3}],
    }
    api.post(
        f"{CASES_URL}/resolve-targets",
        match=json_body({"source": {"inventory": 4, "asset_ids": ["CVE-2024-1", "PT-2"]}}),
        json=answer,
    )

    got = client.cases.preview(inventory="vulnerability", asset_ids=["CVE-2024-1", "PT-2", "CVE-2024-1"])

    assert (got.source_count, got.item_count, got.target_count) == (2, 5, 4)
    assert got.sample == [{"primary_key": "web-01", "source_key": "CVE-2024-1"}]


def test_preview_needs_a_source(client: OctoxLabs) -> None:
    with pytest.raises(ValueError, match="give one of asset_ids, query and query_id"):
        client.cases.preview()


@pytest.mark.parametrize(
    ("arguments", "message"),
    [
        ({"asset_ids": ["a"], "query": "x"}, "give one of asset_ids, query and query_id"),
        ({"inventory": "certificate", "query": "x"}, "cases track devices or vulnerabilities, not certificate"),
        ({"asset_ids": []}, "asset_ids is empty"),
        ({"mode": "per_target"}, "the per_target mode needs records"),
    ],
)
def test_create_refuses_a_bad_source(client: OctoxLabs, arguments: dict[str, Any], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        client.cases.create("t", team_id=4, **arguments)


def test_create_a_case_without_records(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        CASES_URL,
        match=json_body({"title": "Review", "team": 4, "mode": "single"}),
        status=201,
        json=case(13, title="Review"),
    )

    created = client.cases.create("Review", team_id=4)

    assert (created.job_id, [item.key for item in created.cases]) == (None, ["OCM-13"])


def test_create_cases_per_record(api: responses.RequestsMock, client: OctoxLabs) -> None:
    expected = {
        "title": "Patch",
        "description": "<p>Now</p>",
        "status": "todo",
        "priority": 4,
        "assignee": 1,
        "team": 4,
        "due_date": "2027-01-31",
        "labels": [2],
        "source": {"inventory": 1, "query_id": "q-1"},
        "mode": "per_target",
    }
    api.post(CASES_URL, match=json_body(expected), status=201, json=[case(20), case(21), "x"])

    created = client.cases.create(
        "Patch",
        assignee_id=1,
        team_id=4,
        description="<p>Now</p>",
        status=CaseStatus.TODO,
        priority=CasePriority.CRITICAL,
        due_date=date(2027, 1, 31),
        label_ids=[2, 2],
        query_id="q-1",
        mode="per_target",
    )

    assert [item.id for item in created.cases] == [20, 21]


def test_create_returns_the_job_of_a_large_selection(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        CASES_URL,
        match=json_body({"title": "All", "team": 4, "source": {"inventory": 1, "query_text": ""}, "mode": "single"}),
        status=202,
        json={"job_id": "ab" * 16},
    )

    created = client.cases.create("All", team_id=4, query="")

    assert (created.cases, created.job_id) == ([], "ab" * 16)


@pytest.fixture
def no_sleep(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    sleeps: list[float] = []
    clock = iter(range(0, 1000, 1))

    class Clock:
        @staticmethod
        def monotonic() -> float:
            return float(next(clock))

        @staticmethod
        def sleep(seconds: float) -> None:
            sleeps.append(seconds)

    monkeypatch.setattr("octoxlabs._waiting.time", Clock)
    return sleeps


def test_wait_for_job(api: responses.RequestsMock, client: OctoxLabs, no_sleep: list[float]) -> None:
    job_url = f"{CASES_URL}/jobs/{'ab' * 16}"
    api.get(job_url, json={"status": "processing"})
    api.get(job_url, json={"status": "completed", "case_ids": [20, 21]})
    seen: list[CaseJob] = []

    job = client.cases.wait_for_job("ab" * 16, interval=3, on_update=seen.append)

    assert (job.status, job.case_ids, job.is_finished) == ("completed", [20, 21], True)
    assert [item.status for item in seen] == ["processing", "completed"]
    assert no_sleep == [3]


def test_wait_for_job_gives_up(api: responses.RequestsMock, client: OctoxLabs, no_sleep: list[float]) -> None:
    api.get(f"{CASES_URL}/jobs/{'ab' * 16}", json={"status": "processing"})

    with pytest.raises(WaitTimeoutError, match=f"Case job {'ab' * 16} did not finish within 1 seconds") as caught:
        client.cases.wait_for_job("ab" * 16, timeout=1)

    assert isinstance(caught.value.last, CaseJob)


def test_update_sends_only_what_changes(api: responses.RequestsMock, client: OctoxLabs) -> None:
    expected = {
        "title": "New",
        "description": "<p>d</p>",
        "status": "done",
        "priority": 1,
        "labels": [],
        "assignee": None,
        "due_date": "2027-02-01",
    }
    api.patch(f"{CASES_URL}/12", match=json_body(expected), json=case(status="done"))

    got = client.cases.update(
        "OCM-12",
        title="New",
        description="<p>d</p>",
        status="done",
        priority=1,
        label_ids=[],
        assignee_id=None,
        due_date=date(2027, 2, 1),
    )

    assert got.status is CaseStatus.DONE
    assert not got.status.is_open


def test_update_clears_the_due_date(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.patch(f"{CASES_URL}/12", match=json_body({"due_date": None, "team": 5}), json=case())

    client.cases.update(12, due_date=None, team_id=5)


def test_delete(api: responses.RequestsMock, client: OctoxLabs) -> None:
    deleted = api.delete(f"{CASES_URL}/12", status=204)

    client.cases.delete("OCM-12")

    assert deleted.call_count == 1


def test_split(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        f"{CASES_URL}/12/split",
        match=json_body({"assignee": 1, "query_text": "Hostname = web*"}),
        status=201,
        json={"case": case(12), "created": case(13)},
    )

    kept, created = client.cases.split("OCM-12", assignee_id=1, query="Hostname = web*")

    assert (kept.id, created.id) == (12, 13)


def test_split_by_items(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        f"{CASES_URL}/12/split",
        match=json_body({"assignee": 1, "item_ids": [3, 4]}),
        status=201,
        json={"case": case(12)},
    )

    with pytest.raises(InvalidResponseError, match="did not hold both cases"):
        client.cases.split(12, assignee_id=1, item_ids=[3, 4, 3])


@pytest.mark.parametrize("arguments", [{}, {"item_ids": [1], "query": "x"}])
def test_split_needs_one_selection(client: OctoxLabs, arguments: dict[str, Any]) -> None:
    with pytest.raises(ValueError, match="give one of item_ids and query"):
        client.cases.split(12, assignee_id=1, **arguments)


# -- Items, comments and history ----------------------------------------------------------------------------------


ITEM = {
    "id": 7,
    "inventory": 1,
    "primary_key": "web-01",
    "display_name": "web-01",
    "source_inventory": 4,
    "source_key": "CVE-2024-1",
    "finding_id": None,
    "finding_title": "",
    "is_resolved": True,
    "resolved_at": "2026-12-09T12:00:00Z",
    "resolved_by": ADMIN,
    "missing_since": None,
    "verification": None,
    "owner": "ops@example.com",
    "owner_group": None,
}


def test_items(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(
        f"{CASES_URL}/12/items",
        match=query({"search": "web", "is_resolved": "true", "page": "1", "size": "20"}),
        json=page(ITEM),
    )

    items = client.cases.items("OCM-12", search="web", is_resolved=True, size=20)

    [item] = list(items)
    assert isinstance(item, CaseItem)
    assert (item.inventory, item.source_inventory, item.source_key) == (
        Inventory.DEVICE,
        Inventory.VULNERABILITY,
        "CVE-2024-1",
    )
    assert item.resolved_by == NamedRef(id=1, name="admin")
    assert item.owner == "ops@example.com"


def test_iter_items(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{CASES_URL}/12/items", json=page(ITEM, ITEM | {"id": 8, "inventory": None}))

    items = list(client.cases.iter_items(12))

    assert [(item.id, item.inventory) for item in items] == [(7, Inventory.DEVICE), (8, None)]


def test_a_page_without_results(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{CASES_URL}/12/items", json={"count": 0})

    with pytest.raises(InvalidResponseError, match="returned a page without results"):
        client.cases.items(12)


def test_add_items(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        f"{CASES_URL}/12/items",
        match=json_body({"inventory": 4, "items": [{"primary_key": "CVE-2024-1"}]}),
        json={"added": 2},
    )

    assert client.cases.add_items(12, asset_ids=["CVE-2024-1"], inventory="vulnerability") == 2


def test_add_items_needs_records(client: OctoxLabs) -> None:
    with pytest.raises(ValueError, match="asset_ids is empty"):
        client.cases.add_items(12, asset_ids=[])


def test_resolve_and_remove_items(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(
        f"{CASES_URL}/12/items/resolve", match=json_body({"item_ids": [7], "is_resolved": False}), json={"updated": 1}
    )
    api.post(f"{CASES_URL}/12/items/remove", match=json_body({"item_ids": [7, 8]}), json={"removed": 2})

    assert client.cases.resolve_items(12, [7], resolved=False) == 1
    assert client.cases.remove_items(12, [7, 8]) == 2


COMMENT = {
    "id": 3,
    "body": "<p>Done?</p>",
    "parent": None,
    "thread_resolved": False,
    "author": ADMIN,
    "created_at": "2026-12-09T12:00:00Z",
    "updated_at": "2026-12-09T12:00:00Z",
    "replies": [{"id": 4, "body": "<p>Yes</p>", "parent": 3, "author": ADMIN}],
}


def test_comments(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(f"{CASES_URL}/12/comments", json=page(COMMENT))

    [comment] = list(client.cases.comments(12))
    [reply] = comment.replies

    assert (comment.id, comment.author.name if comment.author else None) == (3, "admin")
    assert (reply.id, reply.parent_id, reply.replies) == (4, 3, [])
    assert [item.id for item in client.cases.iter_comments(12)] == [3]


def test_add_update_and_delete_a_comment(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.post(f"{CASES_URL}/12/comments", match=json_body({"body": "<p>Yes</p>", "parent": 3}), json=COMMENT)
    api.patch(f"{CASES_URL}/12/comments/3", match=json_body({"body": "<p>No</p>"}), json=COMMENT)
    deleted = api.delete(f"{CASES_URL}/12/comments/3", status=204)

    assert client.cases.add_comment("OCM-12", "<p>Yes</p>", parent_id=3).id == 3
    assert client.cases.update_comment(12, 3, "<p>No</p>").id == 3
    client.cases.delete_comment(12, 3)
    assert deleted.call_count == 1


def test_history(api: responses.RequestsMock, client: OctoxLabs) -> None:
    entry = {
        "id": 9,
        "field": "assignee",
        "origin": "user",
        "old_value": ADMIN,
        "new_value": None,
        "user": ADMIN,
        "created_at": "2026-12-09T12:00:00Z",
    }
    api.get(f"{CASES_URL}/12/history", json=page(entry))

    [got] = list(client.cases.history(12))

    assert (got.field, got.old_value, got.new_value, got.origin) == ("assignee", ADMIN, None, "user")
    assert [item.id for item in client.cases.iter_history("OCM-12")] == [9]


# -- Labels, rules and teams --------------------------------------------------------------------------------------


def test_labels(api: responses.RequestsMock, client: OctoxLabs) -> None:
    label = {"id": 2, "name": "Prod", "color": "#ff0000", "case_count": 4}
    api.get(LABELS_URL, match=query({"search": "prod", "page": "1", "size": "500"}), json=page(label))
    api.get(LABELS_URL, match=query({"search": "nope", "page": "1", "size": "500"}), json=page())
    api.get(f"{LABELS_URL}/2", json=label)
    api.post(LABELS_URL, match=json_body({"name": "Prod", "color": "#ff0000"}), status=201, json=label)
    api.patch(f"{LABELS_URL}/2", match=json_body({"name": "Live"}), json=label | {"name": "Live"})
    deleted = api.delete(f"{LABELS_URL}/2", status=204)

    assert client.case_labels.find(" prod ") == client.case_labels.get(2)
    assert client.case_labels.find("nope") is None
    assert client.case_labels.create("Prod", color="#ff0000").case_count == 4
    assert client.case_labels.update(2, name="Live").name == "Live"
    client.case_labels.delete(2)
    assert deleted.call_count == 1


def test_label_list(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(LABELS_URL, json=page({"id": 2, "name": "prod"}))

    assert [label.color for label in client.case_labels.list()] == [""]
    assert [label.id for label in client.case_labels.iter()] == [2]


RULE = {
    "id": 5,
    "name": "Critical vulnerabilities",
    "enabled": True,
    "query": "q-1",
    "mode": "per_target",
    "title": "{query}: {count}",
    "description": "",
    "priority": 4,
    "assignee": None,
    "team": 4,
    "due_in_days": 7,
    "labels": [2],
    "last_run_at": "2026-12-09T04:00:00Z",
    "last_run_result": {"created": 3},
    "open_case_count": 3,
}


def test_rules(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(RULES_URL, match=query({"enabled": "true", "page": "1", "size": "500"}), json=page(RULE))
    api.get(f"{RULES_URL}/5", json=RULE | {"last_run_result": None})
    created_body = {
        "name": "Critical vulnerabilities",
        "query": "q-1",
        "title": "{query}: {count}",
        "mode": "per_target",
        "priority": 4,
        "team": 4,
        "due_in_days": 7,
        "labels": [2],
        "enabled": False,
    }
    api.post(RULES_URL, match=json_body(created_body), status=201, json=RULE)
    api.patch(f"{RULES_URL}/5", match=json_body({"enabled": True, "team": None, "assignee": 1}), json=RULE)
    ran = api.post(f"{RULES_URL}/5/run", status=202, json={"detail": "queued"})
    deleted = api.delete(f"{RULES_URL}/5", status=204)

    [rule] = list(client.case_rules.iter(enabled=True))
    assert (rule.query_id, rule.priority, rule.label_ids, rule.last_run_result) == (
        "q-1",
        CasePriority.CRITICAL,
        [2],
        {"created": 3},
    )
    assert client.case_rules.get(5).last_run_result == {}
    client.case_rules.create(
        "Critical vulnerabilities",
        query_id="q-1",
        title="{query}: {count}",
        mode="per_target",
        priority=CasePriority.CRITICAL,
        team_id=4,
        due_in_days=7,
        label_ids=[2],
        enabled=False,
    )
    client.case_rules.update(5, enabled=True, team_id=None, assignee_id=1)
    client.case_rules.run(5)
    client.case_rules.delete(5)
    assert (ran.call_count, deleted.call_count) == (1, 1)


def test_rule_list(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(RULES_URL, match=query({"search": "crit", "page": "1", "size": "100"}), json=page(RULE))

    assert client.case_rules.list(search="crit").count == 1


TEAM = {
    "id": 4,
    "name": "SOC",
    "email": "soc@example.com",
    "parent": None,
    "lead": ADMIN,
    "members": [{"id": 2, "username": "ali"}, "x"],
    "member_count": 2,
}


def test_teams(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(TEAMS_URL, match=query({"search": "SOC", "page": "1", "size": "500"}), json=page(TEAM))
    api.post(
        TEAMS_URL,
        match=json_body({"name": "SOC", "email": "soc@example.com", "parent": 1, "lead": 1, "members": [2]}),
        status=201,
        json=TEAM,
    )
    api.patch(f"{TEAMS_URL}/4", match=json_body({"members": [], "lead": None}), json=TEAM)
    deleted = api.delete(f"{TEAMS_URL}/4", status=204)

    team = client.teams.find("SOC")
    assert team is not None
    assert (team.lead.name if team.lead else None, [member.name for member in team.members]) == ("admin", ["ali"])
    assert client.teams.create("SOC", email="soc@example.com", parent_id=1, lead_id=1, member_ids=[2]).id == 4
    client.teams.update(4, member_ids=[], lead_id=None)
    client.teams.delete(4)
    assert deleted.call_count == 1


def test_team_list_and_detail(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(TEAMS_URL, match=query({"page": "1", "size": "100"}), json=page(TEAM))
    api.get(f"{TEAMS_URL}/4", json=TEAM | {"lead": None, "members": None})

    assert client.teams.list().count == 1
    team = client.teams.get(4)
    assert (team.lead, team.members) == (None, [])


def test_team_iter(api: responses.RequestsMock, client: OctoxLabs) -> None:
    api.get(TEAMS_URL, match=query({"page": "1", "size": "500"}), json=page(TEAM))

    assert [team.id for team in client.teams.iter()] == [4]
