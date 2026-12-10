"""Tags, notes and owners: context added to the records of any inventory.

A record is named by its id in its inventory: the hostname for devices, the name for certificates, the ``Id`` field
of search results for applications and vulnerabilities, and ``PrimaryKey`` for the rest. It is the same id
:meth:`InventoryResource.get <octoxlabs.resources.InventoryResource.get>` takes.

The platform writes tags and notes to the records in the background, so a search shows them a few seconds later.

A record's ``Owner`` and ``OwnerGroup`` fields hold the email of a user and of a team. Each discovery fills them
from the inventory's owner source fields, then from the owner rules of saved queries, then from assignments made
by hand: a later step wins.
"""

from __future__ import annotations

import builtins
from collections.abc import Iterator, Sequence
from datetime import datetime
from typing import Any

from octoxlabs._pagination import Page
from octoxlabs.models import Inventory, Note, OwnerAssignment, OwnerRule, OwnerSource, Tag
from octoxlabs.resources._base import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    UNSET,
    ModelResource,
    Unset,
    changes,
    compact,
    expect_object,
)

__all__ = [
    "NotesResource",
    "OwnerAssignmentsResource",
    "OwnerRulesResource",
    "OwnerSourcesResource",
    "TagsResource",
]


def _inventory(inventory: Inventory | str | None) -> int | None:
    return Inventory(inventory).query_type if inventory is not None else None


def _timestamp(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


class TagsResource(ModelResource[Tag]):
    """Tags of inventory records. Tag names are unique within an inventory and hold letters, digits and ``_``."""

    path = "/contexts/tags"
    parse = Tag.from_api

    def list(
        self,
        *,
        inventory: Inventory | str | None = None,
        search: str | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[Tag]:
        """List tags, the newest first.

        Args:
            inventory: Only the tags of this inventory. Tags of inventories the user cannot see are never listed.
            search: Matches tag names and the ids of the records they were attached to.
        """
        return self._list(page=page, size=size, params=self._filters(inventory, search))

    def iter(
        self,
        *,
        inventory: Inventory | str | None = None,
        search: str | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[Tag]:
        """Iterate over all tags, fetching pages as needed. Takes the same filters as :meth:`list`."""
        return self._iter(page_size=page_size, params=self._filters(inventory, search))

    def get(self, tag_id: int) -> Tag:
        return self._get(tag_id)

    def find(self, name: str, *, inventory: Inventory | str = Inventory.DEVICE) -> Tag | None:
        """The tag with exactly this name in an inventory, or ``None``."""
        kind = Inventory(inventory)
        return self._find(
            lambda tag: tag.name == name and tag.inventory is kind, search=name, params=self._filters(kind, None)
        )

    def attach(
        self,
        name: str,
        asset_ids: Sequence[str],
        *,
        inventory: Inventory | str = Inventory.DEVICE,
        description: str | None = None,
        expires_at: datetime | None = None,
    ) -> Tag:
        """Attach a tag to records, creating the tag if the inventory has none of this name.

        ``description`` and ``expires_at`` apply only to a tag this call creates; change an existing tag with
        :meth:`update`. With no ``asset_ids``, the tag is only created.

        Raises:
            BadRequestError: The name holds characters other than letters, digits and ``_``.
        """
        return self._create(
            compact(
                tag=name,
                inventory=_inventory(inventory),
                asset_ids=list(asset_ids) or None,
                description=description,
                expired_date=_timestamp(expires_at),
            )
        )

    def detach(self, name: str, asset_ids: Sequence[str], *, inventory: Inventory | str = Inventory.DEVICE) -> None:
        """Take a tag off records it was attached to, one request per record.

        A record that matches a saved query with the tag keeps it.

        Raises:
            NotFoundError: The inventory has no tag of this name.
        """
        for asset_id in asset_ids:
            self._http.post(
                f"{self.path}/delete", json={"tag": name, "inventory": _inventory(inventory), "asset_id": asset_id}
            )

    def update(
        self,
        tag_id: int,
        *,
        name: str | None = None,
        description: str | None = None,
        expires_at: datetime | None = None,
    ) -> Tag:
        """Rename a tag or change its description or expiry. Only the arguments given are changed.

        Raises:
            BadRequestError: The inventory has another tag of the new name.
        """
        return self._update(tag_id, compact(tag=name, description=description, expired_date=_timestamp(expires_at)))

    def delete(self, tag_id: int) -> None:
        """Delete a tag and take it off every record."""
        self._delete(tag_id)

    @staticmethod
    def _filters(inventory: Inventory | str | None, search: str | None) -> dict[str, Any]:
        return compact(inventory=_inventory(inventory), search=search or None)


class NotesResource(ModelResource[Note]):
    """Notes of inventory records. A record has one note at most."""

    path = "/contexts/notes"
    parse = Note.from_api

    def list(
        self,
        *,
        inventory: Inventory | str | None = None,
        asset_id: str | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[Note]:
        """List notes, the newest first.

        Args:
            inventory: Only the notes of this inventory. Notes of inventories the user cannot see are never listed.
            asset_id: Only the note of the record with this id.
        """
        return self._list(page=page, size=size, params=self._filters(inventory, asset_id))

    def iter(
        self,
        *,
        inventory: Inventory | str | None = None,
        asset_id: str | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[Note]:
        """Iterate over all notes, fetching pages as needed. Takes the same filters as :meth:`list`."""
        return self._iter(page_size=page_size, params=self._filters(inventory, asset_id))

    def get(self, note_id: int) -> Note:
        return self._get(note_id)

    def of(self, asset_id: str, *, inventory: Inventory | str = Inventory.DEVICE) -> Note | None:
        """The note of a record, or ``None`` when it has none."""
        notes = self.list(inventory=inventory, asset_id=asset_id, size=1)
        return notes.items[0] if notes.items else None

    def set(self, asset_id: str, text: str, *, inventory: Inventory | str = Inventory.DEVICE) -> Note:
        """Write the note of a record, replacing the one it has."""
        current = self.of(asset_id, inventory=inventory)
        if current is not None:
            return self._update(current.id, {"note": text})
        return self._create({"note": text, "primary_key": asset_id, "inventory": _inventory(inventory)})

    def delete(self, note_id: int) -> None:
        """Delete a note and take it off its record."""
        self._delete(note_id)

    @staticmethod
    def _filters(inventory: Inventory | str | None, asset_id: str | None) -> dict[str, Any]:
        return compact(inventory=_inventory(inventory), primary_key=asset_id)


def _owners(owner_id: int | Unset | None, team_id: int | Unset | None) -> dict[str, Any]:
    return changes(owner=owner_id, owner_group=team_id)


def _need_an_owner(owner_id: int | Unset | None, team_id: int | Unset | None) -> None:
    if owner_id in (None, UNSET) and team_id in (None, UNSET):
        raise ValueError("give an owner, a team or both")


class OwnerSourcesResource(ModelResource[OwnerSource]):
    """The fields of each inventory's records that ``Owner`` and ``OwnerGroup`` are copied from on every discovery.
    An inventory has one source at most."""

    path = "/contexts/owner-sources"
    parse = OwnerSource.from_api

    def list(self) -> builtins.list[OwnerSource]:
        """The sources of every inventory that has one."""
        return list(self._iter(page_size=MAX_PAGE_SIZE))

    def get(self, source_id: int) -> OwnerSource:
        return self._get(source_id)

    def of(self, inventory: Inventory | str) -> OwnerSource | None:
        """The source of an inventory, or ``None`` when it has none."""
        found = self._list(page=1, size=1, params={"inventory": _inventory(inventory)})
        return found.items[0] if found.items else None

    def set(
        self, inventory: Inventory | str, *, owner_field: str | None = None, team_field: str | None = None
    ) -> OwnerSource:
        """Set the fields an inventory's owner and team are copied from. Only the fields given change; an empty
        string stops copying one. The server checks that the fields are fields of the inventory."""
        payload = compact(owner_field=owner_field, owner_group_field=team_field)
        if not payload:
            raise ValueError("give owner_field, team_field or both")
        current = self.of(inventory)
        if current is not None:
            return self._update(current.id, payload)
        return self._create({"inventory": _inventory(inventory), **payload})

    def delete(self, source_id: int) -> None:
        """Delete a source: the next discovery copies no owner from the inventory's fields."""
        self._delete(source_id)


class OwnerRulesResource(ModelResource[OwnerRule]):
    """Owners given to the records a saved query matches, in order: the rule higher in the list wins."""

    path = "/contexts/owner-rules"
    parse = OwnerRule.from_api

    def list(self, *, query_id: str | None = None, page: int = 1, size: int = DEFAULT_PAGE_SIZE) -> Page[OwnerRule]:
        """List the rules in order, the one that wins first."""
        return self._list(page=page, size=size, params=compact(query=query_id))

    def iter(self, *, query_id: str | None = None, page_size: int = MAX_PAGE_SIZE) -> Iterator[OwnerRule]:
        return self._iter(page_size=page_size, params=compact(query=query_id))

    def get(self, rule_id: int) -> OwnerRule:
        return self._get(rule_id)

    def of(self, query_id: str) -> OwnerRule | None:
        """The rule of a saved query, or ``None`` when it has none."""
        found = self.list(query_id=query_id, size=1)
        return found.items[0] if found.items else None

    def create(self, query_id: str, *, owner_id: int | None = None, team_id: int | None = None) -> OwnerRule:
        """Give the records of a saved query an owner (a user id), a team (a team id) or both; the rule goes last.

        The user and the team need an email address, the value records get.
        """
        _need_an_owner(owner_id, team_id)
        return self._create({"query": query_id, **compact(owner=owner_id, owner_group=team_id)})

    def update(
        self, rule_id: int, *, owner_id: int | Unset | None = UNSET, team_id: int | Unset | None = UNSET
    ) -> OwnerRule:
        """Change a rule's owner or team; ``None`` takes one off, as long as the other stays."""
        payload = _owners(owner_id, team_id)
        if not payload:
            raise ValueError("give owner_id, team_id or both")
        return self._update(rule_id, payload)

    def set(
        self, query_id: str, *, owner_id: int | Unset | None = UNSET, team_id: int | Unset | None = UNSET
    ) -> OwnerRule:
        """Create the rule of a saved query, or change the one it has."""
        current = self.of(query_id)
        if current is not None:
            return self.update(current.id, owner_id=owner_id, team_id=team_id)
        _need_an_owner(owner_id, team_id)
        return self._create({"query": query_id, **compact(**_owners(owner_id, team_id))})

    def move(self, rule_id: int, *, after: int | None = None, before: int | None = None) -> OwnerRule:
        """Place a rule between two rules, right after ``after`` or right before ``before``; with neither, last."""
        payload = compact(after=after, before=before)
        return self.parse(expect_object(self._http.post(f"{self._detail_path(rule_id)}/move", json=payload), "a rule"))

    def delete(self, rule_id: int) -> None:
        """Delete a rule. Records keep the owner it gave until the next discovery, or :meth:`apply`."""
        self._delete(rule_id)

    def apply(self) -> str:
        """Write the owners onto the last discovery now, in the background, rather than at the next discovery."""
        answer = self._http.post(f"{self.path}/apply", json={})
        return str(answer.get("detail") or "") if isinstance(answer, dict) else ""


class OwnerAssignmentsResource(ModelResource[OwnerAssignment]):
    """Owners picked by hand for single records. They are written to the last discovery at once."""

    path = "/contexts/owner-assignments"
    parse = OwnerAssignment.from_api

    def list(
        self,
        *,
        inventory: Inventory | str | None = None,
        asset_id: str | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[OwnerAssignment]:
        """List assignments, the newest first. Those of inventories the user cannot see are never listed."""
        return self._list(page=page, size=size, params=self._filters(inventory, asset_id))

    def iter(
        self,
        *,
        inventory: Inventory | str | None = None,
        asset_id: str | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[OwnerAssignment]:
        return self._iter(page_size=page_size, params=self._filters(inventory, asset_id))

    def get(self, assignment_id: int) -> OwnerAssignment:
        return self._get(assignment_id)

    def of(self, asset_id: str, *, inventory: Inventory | str = Inventory.DEVICE) -> OwnerAssignment | None:
        """The assignment of a record, or ``None`` when its owner was not picked by hand."""
        found = self.list(inventory=inventory, asset_id=asset_id, size=1)
        return found.items[0] if found.items else None

    def assign(
        self,
        asset_ids: Sequence[str],
        *,
        inventory: Inventory | str = Inventory.DEVICE,
        owner_id: int | None = None,
        team_id: int | None = None,
    ) -> builtins.list[OwnerAssignment]:
        """Pick the owner (a user id), the team (a team id) or both of up to 1,000 records, replacing what they had
        picked by hand. The user and the team need an email address."""
        ids = list(dict.fromkeys(asset_ids))
        if not ids:
            raise ValueError("give at least one record id")
        _need_an_owner(owner_id, team_id)
        payload = {
            "inventory": _inventory(inventory),
            "asset_ids": ids,
            **compact(owner=owner_id, owner_group=team_id),
        }
        answer = self._http.post(self.path, json=payload)
        return [self.parse(expect_object(item, "an assignment")) for item in answer or []]

    def delete(self, assignment_id: int) -> None:
        """Take a record's owner off. It has none until the next discovery, or
        :meth:`OwnerRulesResource.apply`, fills it from the sources and the rules."""
        self._delete(assignment_id)

    @staticmethod
    def _filters(inventory: Inventory | str | None, asset_id: str | None) -> dict[str, Any]:
        return compact(inventory=_inventory(inventory), primary_key=asset_id)
