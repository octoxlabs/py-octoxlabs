from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any

from octoxlabs._pagination import Page, iterate_pages
from octoxlabs.exceptions import InvalidResponseError
from octoxlabs.models import Inventory, Query, QueryFolder, QueryFolderDeletion
from octoxlabs.resources._base import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    Resource,
    bool_param,
    check_page,
    compact,
    expect_object,
    path_segment,
)

__all__ = ["QueryFoldersResource"]


class QueryFoldersResource(Resource):
    """Folders of saved queries. A folder belongs to one inventory and holds queries and folders of that inventory.

    Where a folder is asked for, ``None`` stands for the root, which holds what is in no folder.
    """

    path = "/folders/queries"

    def contents(
        self,
        folder_id: str | None = None,
        *,
        inventory: Inventory | str | None = None,
        search: str | None = None,
        temporary: bool | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[QueryFolder | Query]:
        """What is directly in a folder: its folders first, then its queries, the newest first.

        Args:
            folder_id: The folder; the root when ``None``.
            inventory: Only folders and queries of this inventory.
            search: Only folders whose name holds this, and queries it matches. At the root, the search covers every
                folder.
            temporary: Only temporary queries (``True``) the platform saved on its own, or only the rest (``False``).
                Folders are returned either way.
        """
        check_page(page, size)
        params = compact(
            type=Inventory(inventory).query_type if inventory is not None else None,
            search=search or None,
            temporary=bool_param(temporary),
        )
        path = self._detail_path(folder_id) if folder_id is not None else self.path
        data = expect_object(self._http.get(path, params={**params, "page": page, "size": size}), "a page")
        results = data.get("results")
        if not isinstance(results, list):
            raise InvalidResponseError(f"GET {path} returned a page without results")
        items = [
            QueryFolder.from_api(entry["data"]) if entry["type"] == "folder" else Query.from_api(entry["data"])
            for entry in results
        ]
        return Page(items=items, count=int(data.get("count", 0)), page=page, size=size)

    def list(self, parent_id: str | None = None, *, inventory: Inventory | str | None = None) -> list[QueryFolder]:
        """The folders directly in a folder, or at the root."""
        folders: list[QueryFolder] = []
        # Folders come before queries, so the first query ends them.
        for item in self._iter(parent_id, page_size=DEFAULT_PAGE_SIZE, inventory=inventory, temporary=False):
            if not isinstance(item, QueryFolder):
                break
            folders.append(item)
        return folders

    def walk(self, *, inventory: Inventory | str | None = None) -> Iterator[tuple[str, QueryFolder]]:
        """Every folder with its path, such as ``"Security/EDR"``; a folder comes before the ones in it.

        The API lists one folder at a time, so this sends a request for each folder that holds others.
        """
        yield from self._walk(None, "", inventory)

    def find(self, path: str, *, inventory: Inventory | str | None = None) -> QueryFolder | None:
        """The folder at exactly this path, such as ``"Security/EDR"``, or ``None``.

        Folders of different inventories can have the same path; without ``inventory`` the first one is returned.
        """
        return next((folder for found, folder in self.walk(inventory=inventory) if found == path), None)

    def queries(
        self,
        folder_id: str | None = None,
        *,
        inventory: Inventory | str | None = None,
        search: str | None = None,
        temporary: bool | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[Query]:
        """The saved queries directly in a folder, or in none, fetching pages as needed.

        Takes the same filters as :meth:`contents`.
        """
        items = self._iter(folder_id, page_size=page_size, inventory=inventory, search=search, temporary=temporary)
        return (item for item in items if isinstance(item, Query))

    def create(
        self, name: str, *, inventory: Inventory | str = Inventory.DEVICE, parent_id: str | None = None
    ) -> QueryFolder:
        """Create a folder.

        Args:
            inventory: The inventory of the queries it will hold; give the parent's for a folder in another one.
            parent_id: The folder to create it in; the root when ``None``.

        Raises:
            BadRequestError: The parent has a folder with this name, or does not exist.
        """
        payload = compact(name=name, type=Inventory(inventory).query_type, parent=parent_id)
        return QueryFolder.from_api(expect_object(self._http.post(self.path, json=payload), "the created folder"))

    def rename(self, folder_id: str, name: str) -> QueryFolder:
        """Give a folder another name.

        Raises:
            BadRequestError: Its parent has another folder with this name.
        """
        data = self._http.patch(self._detail_path(folder_id), json={"name": name})
        return QueryFolder.from_api(expect_object(data, "a folder"))

    def move(self, folder_id: str | None, *, query_ids: Sequence[str] = (), folder_ids: Sequence[str] = ()) -> None:
        """Move queries and folders into a folder, out of the ones they are in.

        Args:
            folder_id: The folder to move them into; the root when ``None``.

        Raises:
            ValueError: There is nothing to move.
            BadRequestError: One of them does not exist or is of another inventory than the folder, or a folder would
                end up in itself.
        """
        for name, value in (("query_ids", query_ids), ("folder_ids", folder_ids)):
            if isinstance(value, str):
                raise ValueError(f"{name} takes a list of ids, not one")
        if not query_ids and not folder_ids:
            raise ValueError("give query_ids or folder_ids to move")
        payload: dict[str, Any] = {"target_folder_id": folder_id}
        if query_ids:
            payload["item_ids"] = [*query_ids]
        if folder_ids:
            payload["folder_ids"] = [*folder_ids]
        self._http.post(f"{self.path}/move", json=payload)

    def deletion(self, folder_id: str) -> QueryFolderDeletion:
        """What :meth:`delete` would delete with the folder, and what uses the queries in it. Deletes nothing.

        Raises:
            LookupError: There is no such folder.
        """
        data = expect_object(
            self._http.post(f"{self.path}/dependencies", json={"folder_ids": [folder_id]}), "the preview"
        )
        for entry in data.get("source_ids") or []:
            if folder_id in entry:
                return QueryFolderDeletion.from_api(entry[folder_id])
        raise LookupError(f"there is no query folder {folder_id}")

    def delete(self, folder_id: str) -> None:
        """Delete a folder with every folder and saved query in it, other users' private queries included.

        See what would go with :meth:`deletion` first. To keep the queries, :meth:`move` them out before.
        """
        self._http.delete(self._detail_path(folder_id))

    def _detail_path(self, folder_id: str) -> str:
        return f"{self.path}/{path_segment(folder_id)}"

    def _iter(self, folder_id: str | None, *, page_size: int, **filters: Any) -> Iterator[QueryFolder | Query]:
        check_page(1, page_size)
        return iterate_pages(lambda page, size: self.contents(folder_id, page=page, size=size, **filters), page_size)

    def _walk(
        self, parent_id: str | None, prefix: str, inventory: Inventory | str | None
    ) -> Iterator[tuple[str, QueryFolder]]:
        for folder in self.list(parent_id, inventory=inventory):
            path = f"{prefix}{folder.name}"
            yield path, folder
            if folder.folder_count:
                yield from self._walk(folder.id, f"{path}/", inventory)
