"""Resources only the device inventory has: device relations and merge recommendations.

A relation merges devices that are one machine but reach the inventory under several hostnames, such as a server
that one adapter names by its FQDN and another by its short name. Discoveries suggest such devices as merge
recommendations; merging one creates a relation. Relations take effect at the next discovery.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Any

from octoxlabs._pagination import Page, iterate_pages
from octoxlabs.exceptions import InvalidResponseError
from octoxlabs.models import DeviceRelation, MergeRecommendation
from octoxlabs.resources._base import (
    DEFAULT_PAGE_SIZE,
    MAX_PAGE_SIZE,
    ModelResource,
    Resource,
    check_page,
    compact,
    expect_object,
)

__all__ = ["DeviceRelationsResource", "MergeRecommendationsResource"]


class DeviceRelationsResource(ModelResource[DeviceRelation]):
    """Device relations: sets of hostnames that discoveries merge into one device."""

    path = "/devices/relations"
    parse = DeviceRelation.from_api

    def list(
        self,
        *,
        search: str | None = None,
        ordering: str | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[DeviceRelation]:
        """List relations, the newest first.

        Args:
            search: Matches the primary hostname and the hostnames of relations.
            ordering: ``id`` or ``primary``, with a ``-`` in front to reverse.
        """
        return self._list(page=page, size=size, params=compact(search=search, ordering=ordering))

    def iter(
        self, *, search: str | None = None, ordering: str | None = None, page_size: int = MAX_PAGE_SIZE
    ) -> Iterator[DeviceRelation]:
        """Iterate over all relations, fetching pages as needed. Takes the same filters as :meth:`list`."""
        return self._iter(page_size=page_size, params=compact(search=search, ordering=ordering))

    def get(self, relation_id: int) -> DeviceRelation:
        return self._get(relation_id)

    def find(self, hostname: str) -> DeviceRelation | None:
        """The relation a hostname belongs to, or ``None``."""
        return self._find(lambda relation: hostname in relation.hostnames, search=hostname)

    def create(
        self, hostnames: Sequence[str], *, primary: str, note: str | None = None, merge_id: str | None = None
    ) -> DeviceRelation:
        """Merge devices into one at the next discovery.

        Args:
            hostnames: Two or more hostnames of devices in the last discovery; none may belong to a relation.
            primary: The hostname the merged device keeps; one of ``hostnames``.
            merge_id: The merge recommendation this relation accepts; :meth:`MergeRecommendationsResource.merge`
                passes it.

        Raises:
            BadRequestError: A hostname is in no device, or belongs to another relation; the body names them under
                ``missing_hostnames``, or ``hostnames`` and ``relations``.
        """
        return self._create(compact(hostnames=list(hostnames), primary=primary, note=note, merge_id=merge_id))

    def update(
        self,
        relation_id: int,
        *,
        hostnames: Sequence[str] | None = None,
        primary: str | None = None,
        note: str | None = None,
    ) -> DeviceRelation:
        """Change a relation. Only the arguments given change.

        The server checks the hostnames and the primary together, so the relation is read first and sent whole.
        """
        current = self.get(relation_id)
        payload: dict[str, Any] = {
            "hostnames": list(hostnames) if hostnames is not None else current.hostnames,
            "primary": primary if primary is not None else current.primary,
        }
        if note is not None:
            payload["note"] = note
        return self._update(relation_id, payload)

    def delete(self, relation_id: int) -> None:
        """Delete a relation: the next discovery shows its devices apart again."""
        self._delete(relation_id)

    def delete_many(self, relation_ids: Sequence[int]) -> None:
        """Delete several relations in one request."""
        if relation_ids:
            self._http.post(f"{self.path}/bulk-delete", json={"ids": list(relation_ids)})


class MergeRecommendationsResource(Resource):
    """Merge recommendations: devices of the last discovery that share a value and may be one device.

    Recommendations that were merged are not listed.
    """

    path = "/devices/recommendations"

    def list(
        self, query: str | None = None, *, page: int = 1, size: int = DEFAULT_PAGE_SIZE
    ) -> Page[MergeRecommendation]:
        """List recommendations.

        Args:
            query: A query in the Octox Labs query language over the fields ``hostnames``, ``key`` and ``type``,
                such as ``type = ip``.
        """
        check_page(page, size)
        data = self._http.get(self.path, params=compact(text=query, page=page, size=size))
        if isinstance(data, list):
            # The server answers [] when it has no recommendations to search yet.
            return Page(items=[], count=0, page=page, size=size)
        page_data = expect_object(data, "a page")
        results = page_data.get("results")
        if not isinstance(results, list):
            raise InvalidResponseError(f"GET {self.path} returned a page without results")
        return Page(
            items=[MergeRecommendation.from_api(item) for item in results],
            count=int(page_data.get("count", 0)),
            page=page,
            size=size,
        )

    def iter(self, query: str | None = None, *, page_size: int = MAX_PAGE_SIZE) -> Iterator[MergeRecommendation]:
        """Iterate over all recommendations, fetching pages as needed."""
        check_page(1, page_size)
        return iterate_pages(lambda page, size: self.list(query, page=page, size=size), page_size)

    def find(self, recommendation_id: str) -> MergeRecommendation | None:
        """The recommendation with this id, or ``None``. The server has no lookup by id, so this reads the list."""
        return next((item for item in self.iter() if item.id == recommendation_id), None)

    def merge(
        self,
        recommendation: MergeRecommendation,
        *,
        primary: str,
        hostnames: Sequence[str] | None = None,
        note: str | None = None,
    ) -> DeviceRelation:
        """Accept a recommendation: create a relation of its devices, and mark it merged.

        Args:
            primary: The hostname the merged device keeps.
            hostnames: Only some of the recommendation's hostnames; all of them by default.
        """
        return DeviceRelationsResource(self._http).create(
            hostnames if hostnames is not None else recommendation.hostnames,
            primary=primary,
            note=note,
            merge_id=recommendation.id,
        )
