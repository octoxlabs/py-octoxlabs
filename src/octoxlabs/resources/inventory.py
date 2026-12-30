from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import TYPE_CHECKING, Any, Final

from octoxlabs._pagination import Page, ScrollPage
from octoxlabs.exceptions import (
    BadRequestError,
    InvalidResponseError,
    NotFoundError,
    ScrollExpiredError,
    UnsupportedError,
)
from octoxlabs.models import FieldInfo, Inventory
from octoxlabs.resources._base import MAX_PAGE_SIZE, Resource, check_page, compact, expect_object, path_segment

if TYPE_CHECKING:
    from octoxlabs._http import HTTPClient
    from octoxlabs.models import JSON

__all__ = ["InventoryNamespace", "InventoryResource"]

DEFAULT_SEARCH_SIZE: Final = 50
FIELD_MAP_PATH: Final = "/configurations/discovery"
COLUMNS_PATH: Final = "/assets/columns"

_PATHS: Final[dict[Inventory, str]] = {
    Inventory.DEVICE: "/devices/devices",
    Inventory.USER: "/userinventory/users",
    Inventory.APPLICATION: "/appinventory/applications",
    Inventory.VULNERABILITY: "/avm/vulnerabilities",
    Inventory.CERTIFICATE: "/certificates/certificates",
    Inventory.SERVICE: "/services/services",
    Inventory.SOURCE_CODE: "/sourcecodes/sourcecodes",
    Inventory.AI: "/ais/ais",
    Inventory.DOMAIN: "/domains/domains",
    Inventory.LICENSE: "/licenses/licenses",
    Inventory.POLICY: "/policyinventory/policies",
    Inventory.WEBAPP: "/webapps/webapps",
    Inventory.DATA: "/datas/datas",
    Inventory.CRYPTOGRAPHY: "/cryptographies/cryptographies",
    Inventory.PRODUCT: "/products/products",
}


def _ordering(ordering: Sequence[str] | None) -> list[dict[str, str]]:
    """``["-Hostname", "OS.Type"]`` → the API's ``[{"field": "Hostname", "order": "desc"}, ...]``."""
    return [
        {"field": item[1:], "order": "desc"} if item.startswith("-") else {"field": item, "order": "asc"}
        for item in ordering or ()
    ]


class InventoryResource(Resource):
    """Search and read the records of one inventory.

    Records are plain dictionaries: their fields depend on the adapters and field map of the installation. Use
    :meth:`fields` to see which fields exist.

    Searches read a discovery's snapshot: the most recent completed discovery, unless ``discovery_id`` names
    another one.
    """

    def __init__(self, http: HTTPClient, inventory: Inventory) -> None:
        super().__init__(http)
        self.inventory = inventory
        self.path = _PATHS[inventory]

    def search(
        self,
        query: str = "",
        *,
        fields: Sequence[str] | None = None,
        ordering: Sequence[str] | None = None,
        page: int = 1,
        size: int = DEFAULT_SEARCH_SIZE,
        discovery_id: int | None = None,
    ) -> Page[JSON]:
        """Return one page of records matching a query.

        Paging is limited to the first 50,000 records of a result; use :meth:`scroll` to read beyond them.

        Args:
            query: A query in the Octox Labs query language, such as ``OS.Type = windows``. Empty matches all.
            fields: The fields to return; the inventory's default columns when omitted.
            ordering: Fields to sort by, each optionally prefixed with ``-`` for descending order.
            page: The 1-based page number.
            size: Records per page, 1 to 500.
            discovery_id: Search this discovery instead of the most recent completed one.
        """
        check_page(page, size)
        data = self._post_search(
            self._search_body(query, fields=fields, ordering=ordering, discovery_id=discovery_id)
            | {"page": page, "size": size}
        )
        return Page(items=self._results(data), count=int(data.get("count", 0)), page=page, size=size)

    def count(self, query: str = "", *, discovery_id: int | None = None) -> int:
        """Count the records matching a query, without fetching them."""
        data = self._post_search(self._search_body(query, discovery_id=discovery_id) | {"size": 0})
        return int(data.get("count", 0))

    def scroll(
        self,
        query: str = "",
        *,
        fields: Sequence[str] | None = None,
        ordering: Sequence[str] | None = None,
        batch_size: int = MAX_PAGE_SIZE,
        discovery_id: int | None = None,
    ) -> Iterator[JSON]:
        """Iterate over every record matching a query, however many there are.

        Records are fetched in batches as the iterator is consumed; stop consuming to stop fetching. The server
        keeps the scroll for two minutes between batches: if the caller pauses longer, the next batch raises
        :class:`ScrollExpiredError`.

        Takes the same arguments as :meth:`search`, with ``batch_size`` (1 to 500) in place of paging.
        """
        body = self._scroll_body(
            query, fields=fields, ordering=ordering, batch_size=batch_size, discovery_id=discovery_id
        )
        return self._scroll(body)

    def scroll_page(
        self,
        query: str = "",
        *,
        scroll_id: str | None = None,
        fields: Sequence[str] | None = None,
        ordering: Sequence[str] | None = None,
        batch_size: int = MAX_PAGE_SIZE,
        discovery_id: int | None = None,
    ) -> ScrollPage[JSON]:
        """Fetch one batch of a scroll, for callers that cannot keep :meth:`scroll`'s iterator between calls.

        Start without ``scroll_id``, then pass the returned :attr:`ScrollPage.scroll_id` with the same query and
        arguments to fetch the next batch, until a batch comes back empty. The server keeps the scroll for two
        minutes between batches.

        Raises:
            ScrollExpiredError: The scroll named by ``scroll_id`` has expired or does not exist.
        """
        body = self._scroll_body(
            query, fields=fields, ordering=ordering, batch_size=batch_size, discovery_id=discovery_id
        )
        return self._scroll_page(body, scroll_id)

    def get(self, record_id: str, *, fields: Sequence[str] | None = None, discovery_id: int | None = None) -> JSON:
        """Return one record.

        Args:
            record_id: The record's id: the hostname for devices, the name for certificates, the ``Id`` field of
                search results for applications, the CVE id for vulnerabilities, and ``PrimaryKey`` for the rest.
            fields: The fields to return; all fields when omitted.
            discovery_id: Read this discovery, which must be completed, instead of the most recent one.

        Raises:
            NotFoundError: No such record, or no such completed discovery.
        """
        body = compact(fields=list(fields) if fields else None, index_id=discovery_id)
        data = self._http.post(f"{self.path}/{path_segment(record_id)}", json=body)
        return expect_object(data, "a record")

    def fields(self) -> dict[str, FieldInfo]:
        """The fields of this inventory, by name, from the installation's field map."""
        data = expect_object(self._http.get(FIELD_MAP_PATH), "the field maps")
        key = "field_map" if self.inventory is Inventory.DEVICE else f"{self.inventory.value}_field_map"
        field_map = data.get(key)
        if not isinstance(field_map, dict):
            raise InvalidResponseError(f"GET {FIELD_MAP_PATH} returned no {key}")
        return {
            name: FieldInfo(
                name=name, value_type=str(info.get("value_type", "")), has_keyword=bool(info.get("has_keyword"))
            )
            for name, info in field_map.items()
            if isinstance(info, dict)
        }

    def columns(self) -> list[str]:
        """The fields the token's user shows for this inventory in the web interface, in order."""
        data = expect_object(self._http.get(COLUMNS_PATH), "the column settings")
        return self._column_list(data)

    def set_columns(self, fields: Sequence[str]) -> list[str]:
        """Set the fields the token's user shows for this inventory, in order, and return them.

        Raises:
            ValueError: ``fields`` is empty.
            BadRequestError: A field is not in the inventory's field map.
        """
        chosen = list(dict.fromkeys(fields))
        if not chosen:
            raise ValueError("give at least one field")
        data = expect_object(self._http.patch(COLUMNS_PATH, json={self._column_key: chosen}), "the column settings")
        return self._column_list(data)

    def reset_columns(self) -> list[str]:
        """Set the fields the token's user shows for this inventory back to the default ones, and return them.

        Raises:
            UnsupportedError: The server resets only the devices inventory's columns. It reset those instead, and
                they were set back as they were.
        """
        if self.inventory is Inventory.DEVICE:
            return self._column_list(expect_object(self._http.delete(COLUMNS_PATH), "the column settings"))
        before = expect_object(self._http.get(COLUMNS_PATH), "the column settings")
        data = expect_object(
            self._http.request("DELETE", COLUMNS_PATH, params={"inventory": self.inventory.value}),
            "the column settings",
        )
        if self._column_key in data:
            return self._column_list(data)
        # A server without per-inventory resets ignores the parameter and resets the device columns.
        if isinstance(devices := before.get("columns"), list) and data.get("columns") != devices:
            self._http.patch(COLUMNS_PATH, json={"columns": devices})
        raise UnsupportedError(
            f"this server resets only the devices inventory's columns, not the {self.inventory.value} ones; "
            "update the platform"
        )

    @property
    def _column_key(self) -> str:
        return "columns" if self.inventory is Inventory.DEVICE else f"{self.inventory.value}_inv_columns"

    def _column_list(self, data: JSON) -> list[str]:
        columns = data.get(self._column_key)
        if not isinstance(columns, list):
            raise InvalidResponseError(f"{COLUMNS_PATH} returned no {self._column_key}")
        return [str(column) for column in columns]

    def _search_body(
        self,
        query: str,
        *,
        fields: Sequence[str] | None = None,
        ordering: Sequence[str] | None = None,
        discovery_id: int | None = None,
    ) -> dict[str, Any]:
        return {
            "query": query,
            "fields": list(fields) if fields else None,
            "ordering": _ordering(ordering),
            "index_id": discovery_id,
        }

    def _post_search(self, body: dict[str, Any]) -> JSON:
        return expect_object(self._http.post(self.path, json=body), "search results")

    def _results(self, data: JSON) -> list[JSON]:
        results = data.get("results")
        if not isinstance(results, list):
            raise InvalidResponseError(f"POST {self.path} returned no results")
        return results

    def _scroll_body(
        self,
        query: str,
        *,
        fields: Sequence[str] | None,
        ordering: Sequence[str] | None,
        batch_size: int,
        discovery_id: int | None,
    ) -> dict[str, Any]:
        check_page(1, batch_size)
        return self._search_body(query, fields=fields, ordering=ordering, discovery_id=discovery_id) | {
            "size": batch_size,
            "scrollable": True,
        }

    def _scroll_page(self, body: dict[str, Any], scroll_id: str | None) -> ScrollPage[JSON]:
        if scroll_id is None:
            data = self._post_search(body)
        else:
            try:
                # The query is sent again with every batch: the server recounts the matches from it.
                data = self._post_search(body | {"scroll_id": scroll_id})
            except (BadRequestError, NotFoundError) as exc:
                raise ScrollExpiredError(f"The scroll could not be continued: {exc.message}") from exc
        next_id = data.get("scroll_id")
        return ScrollPage(
            items=self._results(data), count=int(data.get("count", 0)), scroll_id=str(next_id) if next_id else None
        )

    def _scroll(self, body: dict[str, Any]) -> Iterator[JSON]:
        batch = self._scroll_page(body, None)
        yield from batch.items
        while batch.has_next:
            batch = self._scroll_page(body, batch.scroll_id)
            yield from batch.items

    def __repr__(self) -> str:
        return f"<{type(self).__name__} {self.inventory.value}>"


class InventoryNamespace:
    """The asset inventories.

    Reach one as an attribute, ``octox.inventory.devices``, or by name, ``octox.inventory["device"]``.
    """

    def __init__(self, http: HTTPClient) -> None:
        self._resources = {inventory: InventoryResource(http, inventory) for inventory in Inventory}
        self.devices = self._resources[Inventory.DEVICE]
        self.users = self._resources[Inventory.USER]
        self.applications = self._resources[Inventory.APPLICATION]
        self.vulnerabilities = self._resources[Inventory.VULNERABILITY]
        self.certificates = self._resources[Inventory.CERTIFICATE]
        self.services = self._resources[Inventory.SERVICE]
        self.source_codes = self._resources[Inventory.SOURCE_CODE]
        self.ais = self._resources[Inventory.AI]
        self.domains = self._resources[Inventory.DOMAIN]
        self.licenses = self._resources[Inventory.LICENSE]
        self.policies = self._resources[Inventory.POLICY]
        self.webapps = self._resources[Inventory.WEBAPP]
        self.data = self._resources[Inventory.DATA]
        self.cryptographies = self._resources[Inventory.CRYPTOGRAPHY]
        self.products = self._resources[Inventory.PRODUCT]

    def __getitem__(self, inventory: Inventory | str) -> InventoryResource:
        """The inventory with this name, such as ``"device"``.

        Raises:
            KeyError: No inventory has this name.
        """
        try:
            return self._resources[Inventory(inventory)]
        except ValueError:
            raise KeyError(inventory) from None

    def __iter__(self) -> Iterator[InventoryResource]:
        return iter(self._resources.values())
