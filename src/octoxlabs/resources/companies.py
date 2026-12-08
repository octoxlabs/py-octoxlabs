from __future__ import annotations

from collections.abc import Iterator

from octoxlabs._pagination import Page
from octoxlabs.models import Company, Domain
from octoxlabs.resources._base import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, ModelResource, compact

# Creating, changing and deleting companies and domains needs a browser session, so API tokens can only read them.

__all__ = ["CompaniesResource", "DomainsResource"]


class CompaniesResource(ModelResource[Company]):
    """Tenants of a multi-tenant installation, read-only.

    Available only on the root company's domain, to administrators.
    """

    path = "/companies/companies"
    parse = Company.from_api

    def list(self, *, search: str | None = None, page: int = 1, size: int = DEFAULT_PAGE_SIZE) -> Page[Company]:
        return self._list(page=page, size=size, params=compact(search=search or None))

    def iter(self, *, search: str | None = None, page_size: int = MAX_PAGE_SIZE) -> Iterator[Company]:
        return self._iter(page_size=page_size, params=compact(search=search or None))

    def get(self, company_id: int) -> Company:
        return self._get(company_id)

    def find(self, name: str) -> Company | None:
        """The company with exactly this name, or ``None``."""
        return self._find(lambda company: company.name == name, search=name)


class DomainsResource(ModelResource[Domain]):
    """The domain names companies are served on, read-only. Available only on the root company's domain."""

    path = "/companies/domains"
    parse = Domain.from_api

    def list(
        self,
        *,
        company_id: int | None = None,
        search: str | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[Domain]:
        return self._list(page=page, size=size, params=compact(tenant=company_id, search=search or None))

    def iter(
        self, *, company_id: int | None = None, search: str | None = None, page_size: int = MAX_PAGE_SIZE
    ) -> Iterator[Domain]:
        return self._iter(page_size=page_size, params=compact(tenant=company_id, search=search or None))

    def get(self, domain_id: int) -> Domain:
        return self._get(domain_id)

    def find(self, domain: str) -> Domain | None:
        """The domain record for exactly this domain name, or ``None``."""
        return self._find(lambda record: record.domain == domain, search=domain)
