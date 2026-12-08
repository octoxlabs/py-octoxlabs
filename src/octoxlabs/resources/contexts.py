"""Tags and notes: context added to the records of any inventory.

A record is named by its id in its inventory: the hostname for devices, the name for certificates, the ``Id`` field
of search results for applications and vulnerabilities, and ``PrimaryKey`` for the rest. It is the same id
:meth:`InventoryResource.get <octoxlabs.resources.InventoryResource.get>` takes.

The platform writes tags and notes to the records in the background, so a search shows them a few seconds later.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from datetime import datetime
from typing import Any

from octoxlabs._pagination import Page
from octoxlabs.models import Inventory, Note, Tag
from octoxlabs.resources._base import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, ModelResource, compact

__all__ = ["NotesResource", "TagsResource"]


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
