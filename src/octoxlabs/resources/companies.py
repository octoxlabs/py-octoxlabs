from __future__ import annotations

from collections.abc import Iterator

from octoxlabs._pagination import Page
from octoxlabs.models import Company, CompanyAdmin, Domain
from octoxlabs.resources._base import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, ModelResource, compact

# Creating, changing and deleting companies, making a domain primary and adding or removing company admins need a
# browser session; API tokens are refused them.

__all__ = ["CompaniesResource", "CompanyAdminsResource", "DomainsResource"]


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
    """The domain names companies are served on. Available only on the root company's domain, to administrators.

    A domain is made primary, and a primary domain is renamed or moved, only from the web interface: the primary
    domain is where switching to a company sends the browser, with a sign-in token.
    """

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

    def create(self, company_id: int, domain: str) -> Domain:
        """Serve a company on another domain name. The new domain is not primary.

        Raises:
            BadRequestError: The domain name is taken or not valid.
        """
        return self._create({"domain": domain, "tenant": company_id, "is_primary": False})

    def update(self, domain_id: int, *, domain: str | None = None, company_id: int | None = None) -> Domain:
        """Rename a domain, or move it to another company.

        Raises:
            PermissionDeniedError: The domain is primary, belongs to the root company or is the one this client
                uses; or ``company_id`` is the root company.
        """
        fields = compact(domain=domain, tenant=company_id)
        if not fields:
            raise ValueError("Nothing to change: give domain or company_id")
        return self._update(domain_id, fields)

    def delete(self, domain_id: int) -> None:
        """Stop serving a company on a domain name.

        Raises:
            PermissionDeniedError: The domain is primary, is the one this client uses, or belongs to the root company.
        """
        self._delete(domain_id)


class CompanyAdminsResource(ModelResource[CompanyAdmin]):
    """The root company users who administer each company, read-only. Available only on the root company's domain,
    to administrators. They are added and removed from the web interface."""

    path = "/companies/admins"
    parse = CompanyAdmin.from_api

    def list(
        self,
        *,
        company_id: int | None = None,
        user_id: int | None = None,
        search: str | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[CompanyAdmin]:
        """List company admins.

        Args:
            company_id: Only the admins of this company.
            user_id: Only the companies this root company user administers.
            search: Words to look for in the username and the company's name.
        """
        return self._list(page=page, size=size, params=_admin_filters(company_id, user_id, search))

    def iter(
        self,
        *,
        company_id: int | None = None,
        user_id: int | None = None,
        search: str | None = None,
        page_size: int = MAX_PAGE_SIZE,
    ) -> Iterator[CompanyAdmin]:
        return self._iter(page_size=page_size, params=_admin_filters(company_id, user_id, search))

    def get(self, admin_id: int) -> CompanyAdmin:
        return self._get(admin_id)


def _admin_filters(company_id: int | None, user_id: int | None, search: str | None) -> dict[str, object]:
    return compact(company=company_id, original_user=user_id, search=search or None)
