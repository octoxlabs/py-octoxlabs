from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any

from octoxlabs._pagination import Page
from octoxlabs.exceptions import OctoxLabsError
from octoxlabs.models import Inventory, Query
from octoxlabs.resources._base import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, ModelResource, bool_param, compact
from octoxlabs.resources.query_folders import QueryFoldersResource

__all__ = ["QueriesResource"]


class QueriesResource(ModelResource[Query]):
    """Saved queries. Users see public queries and their own."""

    path = "/queries/queries"
    parse = Query.from_api

    def list(
        self,
        *,
        search: str | None = None,
        inventory: Inventory | str | None = None,
        temporary: bool | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[Query]:
        """List saved queries, newest first.

        Args:
            search: Matches id, name, text, description, owner and tag names.
            inventory: Only queries of this inventory.
            temporary: Only temporary queries (``True``) the platform saved on its own, or only the rest
                (``False``).
        """
        return self._list(page=page, size=size, params=self._filters(search, inventory, temporary))

    def iter(
        self,
        *,
        search: str | None = None,
        inventory: Inventory | str | None = None,
        temporary: bool | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[Query]:
        """Iterate over all saved queries, fetching pages as needed. Takes the same filters as :meth:`list`."""
        return self._iter(page_size=page_size, params=self._filters(search, inventory, temporary))

    def get(self, query_id: str) -> Query:
        return self._get(query_id)

    def find(self, name: str, *, inventory: Inventory | str | None = None) -> Query | None:
        """The saved query with exactly this name, or ``None``."""
        return self._find(lambda query: query.name == name, search=name, params=self._filters(None, inventory, None))

    def create(
        self,
        *,
        name: str,
        text: str,
        inventory: Inventory | str = Inventory.DEVICE,
        description: str | None = None,
        is_public: bool = True,
        tag_ids: Sequence[int] | None = None,
        folder_id: str | None = None,
    ) -> Query:
        """Save a query.

        Args:
            folder_id: The folder to put it in, one of the same inventory; see ``octox.query_folders``. The API saves
                every query at the root, so this takes a second request. When that one fails, the query stays saved
                at the root, and a note on the exception gives its id.

        Raises:
            BadRequestError: The query text is not valid, a tag belongs to another inventory, or the folder does not
                exist or is of another inventory.
        """
        query = self._create(
            compact(
                name=name,
                text=text,
                type=Inventory(inventory).query_type,
                description=description,
                is_public=is_public,
                tag=list(tag_ids) if tag_ids is not None else None,
            )
        )
        if folder_id is not None:
            try:
                QueryFoldersResource(self._http).move(folder_id, query_ids=[query.id])
            except OctoxLabsError as error:
                error.add_note(f"The query was saved as {query.id}, but it is at the root, not in folder {folder_id}.")
                raise
        return query

    def update(
        self,
        query_id: str,
        *,
        name: str | None = None,
        text: str | None = None,
        description: str | None = None,
        is_public: bool | None = None,
        tag_ids: Sequence[int] | None = None,
    ) -> Query:
        """Change a saved query. Only the arguments given are changed."""
        return self._update(
            query_id,
            compact(
                name=name,
                text=text,
                description=description,
                is_public=is_public,
                tag=list(tag_ids) if tag_ids is not None else None,
            ),
        )

    def delete(self, query_id: str) -> None:
        self._delete(query_id)

    @staticmethod
    def _filters(search: str | None, inventory: Inventory | str | None, temporary: bool | None) -> dict[str, Any]:
        return compact(
            search=search or None,
            type=Inventory(inventory).query_type if inventory is not None else None,
            temporary=bool_param(temporary),
        )
