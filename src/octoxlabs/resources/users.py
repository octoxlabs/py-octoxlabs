from __future__ import annotations

from collections.abc import Iterator, Sequence
from typing import Literal

from octoxlabs._pagination import Page
from octoxlabs.models import Group, Permission, User
from octoxlabs.resources._base import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, ModelResource, compact

__all__ = ["GroupsResource", "PermissionsResource", "Role", "UsersResource"]

Role = Literal["admin", "auditor", "normal"]


def _ids(values: Sequence[int] | None) -> list[int] | None:
    return list(values) if values is not None else None


class UsersResource(ModelResource[User]):
    """User accounts of the platform. Managing them requires administrator rights."""

    path = "/users/users"
    parse = User.from_api

    def list(
        self,
        *,
        search: str | None = None,
        role: Role | None = None,
        page: int = 1,
        size: int = DEFAULT_PAGE_SIZE,
    ) -> Page[User]:
        """List users.

        Args:
            search: Matches username, first and last name, and email.
            role: Only users with this role.
        """
        return self._list(page=page, size=size, params=compact(search=search or None, role=role))

    def iter(
        self, *, search: str | None = None, role: Role | None = None, page_size: int = MAX_PAGE_SIZE
    ) -> Iterator[User]:
        """Iterate over all users, fetching pages as needed. Takes the same filters as :meth:`list`."""
        return self._iter(page_size=page_size, params=compact(search=search or None, role=role))

    def get(self, user_id: int) -> User:
        return self._get(user_id)

    def find(self, username: str) -> User | None:
        """The user with exactly this username, or ``None``."""
        return self._find(lambda user: user.username == username, search=username)

    def create(
        self,
        *,
        username: str,
        email: str,
        first_name: str,
        last_name: str,
        password: str | None = None,
        role: Role | None = None,
        group_ids: Sequence[int] | None = None,
        is_ldap: bool = False,
    ) -> User:
        """Create a user. The user is created inactive; an administrator activates it in the web interface.

        An API token cannot create active users, nor administrators: the server answers
        :class:`~octoxlabs.PermissionDeniedError` with ``code`` set to ``"session_only"``.

        Args:
            password: Required unless ``is_ldap``; the server checks it against its password rules.
            role: ``auditor`` or ``normal``.
            group_ids: The groups of a ``normal`` user.
            is_ldap: The user signs in with its directory password, through the LDAP configuration, and has no
                password of its own.
        """
        if is_ldap and password is not None:
            raise ValueError("an LDAP user signs in with its directory password and takes no password")
        return self._create(
            compact(
                username=username,
                email=email,
                first_name=first_name,
                last_name=last_name,
                password=password,
                password2=password,
                role=role,
                group_ids=_ids(group_ids),
                is_ldap=True if is_ldap else None,
                # Users default to active, which only a browser session may create.
                is_active=False,
            )
        )

    def update(
        self,
        user_id: int,
        *,
        username: str | None = None,
        email: str | None = None,
        first_name: str | None = None,
        last_name: str | None = None,
        is_active: bool | None = None,
        role: Role | None = None,
        group_ids: Sequence[int] | None = None,
    ) -> User:
        """Change a user. Only the arguments given are changed.

        An API token cannot make a user an administrator, activate a user, change the username or email a user
        signs in with, nor deactivate its own user: the server answers :class:`~octoxlabs.PermissionDeniedError`
        with ``code`` set to ``"session_only"``. Sending a user's current values is allowed.
        """
        if username is None:
            # Older servers cannot validate an update that leaves the username out, so send the current one.
            username = self.get(user_id).username
        return self._update(
            user_id,
            compact(
                username=username,
                email=email,
                first_name=first_name,
                last_name=last_name,
                is_active=is_active,
                role=role,
                group_ids=_ids(group_ids),
            ),
        )

    def delete(self, user_id: int) -> None:
        """Delete a user. An API token cannot delete its own user (``session_only``)."""
        self._delete(user_id)


class GroupsResource(ModelResource[Group]):
    """User groups, which grant permissions and adapter access. Managing them requires administrator rights."""

    path = "/users/groups"
    parse = Group.from_api

    def list(self, *, search: str | None = None, page: int = 1, size: int = DEFAULT_PAGE_SIZE) -> Page[Group]:
        """List groups. Search matches group and permission names."""
        return self._list(page=page, size=size, params=compact(search=search or None))

    def iter(self, *, search: str | None = None, page_size: int = MAX_PAGE_SIZE) -> Iterator[Group]:
        return self._iter(page_size=page_size, params=compact(search=search or None))

    def get(self, group_id: int) -> Group:
        """Return a group, with its permission ids."""
        return self._get(group_id)

    def find(self, name: str) -> Group | None:
        """The group with exactly this name, or ``None``."""
        return self._find(lambda group: group.name == name, search=name)

    def create(self, *, name: str, permission_ids: Sequence[int] = ()) -> Group:
        return self._create({"name": name, "permissions": list(permission_ids)})

    def update(
        self,
        group_id: int,
        *,
        name: str | None = None,
        permission_ids: Sequence[int] | None = None,
        user_ids: Sequence[int] | None = None,
        adapter_ids: Sequence[int] | None = None,
    ) -> Group:
        """Change a group. Only the arguments given are changed; a list given replaces the current one."""
        return self._update(
            group_id,
            compact(
                name=name,
                permissions=_ids(permission_ids),
                user_ids=_ids(user_ids),
                adapter_ids=_ids(adapter_ids),
            ),
        )

    def delete(self, group_id: int) -> None:
        self._delete(group_id)


class PermissionsResource(ModelResource[Permission]):
    """The permissions that can be granted to groups. Read-only."""

    path = "/users/permissions"
    parse = Permission.from_api

    def list(self, *, search: str | None = None, page: int = 1, size: int = DEFAULT_PAGE_SIZE) -> Page[Permission]:
        """List permissions. Search matches name, codename and app."""
        return self._list(page=page, size=size, params=compact(search=search or None))

    def iter(self, *, search: str | None = None, page_size: int = MAX_PAGE_SIZE) -> Iterator[Permission]:
        return self._iter(page_size=page_size, params=compact(search=search or None))
