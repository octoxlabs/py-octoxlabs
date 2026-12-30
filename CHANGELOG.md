# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project adheres to
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.3.0] - 2026-12-31

### Added

- `octox.query_folders`: the folders of saved queries. `list`, `walk` (every folder with its path), `find(path)`,
  `contents`, `queries`, `create`, `rename`, `move`, `deletion` (what deleting a folder would take with it) and
  `delete`. Deleting a folder deletes the folders and queries in it.
- `queries.create(folder_id=...)` puts the new query in a folder.

## [1.2.0] - 2026-12-31

### Added

- `octox.charts`: `get`, `create`, `update` and `delete` the charts of dashboards. A chart shows either rows, given as
  `ChartRow`s, or the values of a field with `group_by_field`. `update()` changes only what it is given: the API
  replaces a chart's content whole, so it reads the chart and sends the rest back. Charts on an inventory's page
  cannot be changed.
- `octox.widgets`: `get`, `create`, `update` and `delete` the widgets of dashboards, and `options(slug)`, the options
  a type of widget takes.
- `discoveries.steps(discovery_id, status=None)`: the operations that build the inventories once the connections are
  fetched, a `DiscoveryStep` each, with its status, duration and time in the queue.
- `octox.inventory.products` and `Inventory.PRODUCT`: the Internal Products inventory. Saved queries, tags and reports
  of it now have their `inventory` set instead of `None`.

## [1.1.0] - 2026-12-12

### Added

- `CurrentUser.company_name`: the name of the user's company, from `/api/me`. `company_schema` is the tenant's
  internal name, `public` for the root company, and is not meant for people. `company_name` is `None` on a server
  that does not return it.

## [1.0.0] - 2026-12-12

The first stable release of version 1. From this version the public API follows Semantic Versioning: a breaking
change waits for version 2. It holds no change beyond 1.0.0rc13; the release-candidate sections below list what is new
since 0.5.1. Version 1.0 is a rewrite: see [Upgrading from 0.x](README.md#upgrading-from-0x) in the README.

## [1.0.0rc13] - 2026-12-12

### Added

- `Adapter.mappings`, the fields an adapter fills by inventory, and `Adapter.fills(field_name, inventory=None)`. A
  field counts as filled when the adapter maps it, a field it belongs to or a field within it: an adapter that maps
  `WindowsFeatures` fills `WindowsFeatures.Name`.
- `discoveries.connections(discovery_id, status=None, inventory=None)`: how each connection fared in a discovery, a
  `DiscoveryConnection` per connection and inventory, with its status, duration, time in the queue and last logged
  error. `DiscoveryConnection.has_errors` is true for a connection that failed, and for one that succeeded with an
  error logged, when some of its targets failed.

## [1.0.0rc12] - 2026-12-11

### Added

- `octox.domains.create()`, `update()` and `delete()`: serve a company on another domain name, rename a domain or
  move it to another company, and remove it. Making a domain primary needs a browser session.
- `octox.company_admins`: the root company users who administer each company, filtered by company or user.
- `since` and `until` on `activities.list()`, `iter()`, `system_logs()`, `iter_system_logs()` and
  `clear_system_logs()`: a date covers the whole day. On a server that cannot filter by date they raise
  `UnsupportedError` instead of listing, or deleting, records of every date.
- `ImportJob.inactive_users`: the users an import made with an API token created inactive.

## [1.0.0rc11] - 2026-12-10

### Added

- `AdaptersResource.options()`: the settings an adapter's connections take, with their types, defaults and choices,
  and which are required or secret. `list()` and `iter()` filter by `categories` and `configured`.
- `ConnectionsResource.update()` changes a connection: name, description, enabled, connector and settings. Only what
  is given changes; the other settings keep their values. `replace()` sets every setting at once.
- Connection settings are checked against the adapter's options before they are sent: unknown settings, values of
  the wrong type, values outside a setting's choices and, on create, missing required settings raise `ValueError`.
  Lists may be given as lists. Changing a host setting needs the connection's secrets again.
- `Connection.options`: a connection's settings, with secrets masked as `MASK`.
- `ConnectionsResource.set_enabled()`, `test_many()`, `test_job()` and `wait_test_job()`: enable or disable the
  connections of an adapter or of the installation, and test many connections in the background.
- `ConnectionsResource.list()` filters by `connector_id` and by `passing`, the result of the last test.
- `octox.connectors`: list, read, add, change, delete and test connectors.
- `octox.activities`: what users did, filtered by user, level, kind or words, with the kinds in `verbs()`; the
  platform's system logs with `system_logs()` and `iter_system_logs()`, and `clear_system_logs()`.
- `DiscoveriesResource.download_logs()` and `download_logs_to()`: a discovery's logs as a text file.
- `octox.report_schedules.create()`, `update()` and `delete()`: schedule a report weekly, every few weeks or
  monthly, change its name, timing or whether it runs, and delete it. `reports.list(schedule_id=...)` lists what
  a schedule made.
- `reports.create()` mails the report with `mail_to`, `mail_cc`, `mail_subject` and `mail_body`.
- `reports.download_many()` and `download_many_to()`: several reports' files as one zip.
- `octox.avm`: read and change the AVM configuration, and test it. The token is never kept on the model or in
  its `raw`.
- `octox.owner_sources`, `owner_rules` and `owner_assignments`: the fields owners are copied from, the owners saved
  queries give their records, in order, and owners picked by hand for single records of any inventory.
- `octox.export_import`: export records of a kind (dashboards, queries, workflows, profiles, policies, report
  schedules, tags, notes, groups or users) as a JSON file, and import such a file. Files over 4 MB go up in chunks;
  `wait_import()` follows the import, and shows it as `queued` until a worker picks it up.
- `OctoxLabs.request()` and `OctoxLabs.stream()`: call any endpoint, with the client's authentication and errors.
- `api_prefix`: talk to a server that serves the API under another path, or at its root (`""`), such as the
  backend's development server.
- The debug log shows request and response bodies, with secrets replaced.
- Examples: an inventory summary, scrolling one batch per run, a dashboard's data, CSV, Health Check (PDF) and CBOM
  (CycloneDX 1.6) reports, and a file-based token cache. `examples/README.md` lists them.

### Changed

- A server error page that Django shows with `DEBUG` on is reduced to the exception and where it was raised.

### Fixed

- `connections.test()` sent list settings back as the text of a Python list (`['a', 'b']`); they are sent as the
  comma-separated text the server stores.
- `reports.download()` saves under a name that is valid on every platform: the server names reports after their
  titles, and a title such as `Devices: Linux` held a character Windows refuses.
- Downloaded files keep the server's whole name: a `/` in it becomes `_` instead of dropping what came before it.

## [1.0.0rc10] - 2026-12-09

### Added

- `InventoryResource.scroll_page()` and `ScrollPage`: one batch of a scroll with the id that fetches the next, for
  callers that cannot keep `scroll()`'s iterator between calls.
- `DashboardsResource.charts()`, `widgets()` and `data()`: the charts and widgets of a dashboard with their data, as
  the server returns them, now or as saved for a discovery.

## [1.0.0rc9] - 2026-12-09

### Changed

- `reset_columns()` resets every inventory's columns. A platform that resets only the devices inventory's columns
  raises the new `UnsupportedError`, after the device columns it reset are set back.

## [1.0.0rc8] - 2026-12-09

### Added

- `InventoryResource.reset_columns()`: sets the devices inventory's columns back to the defaults. The server resets
  no other inventory's columns yet, so other inventories raise `ValueError`.

## [1.0.0rc7] - 2026-12-09

### Added

- `InventoryResource.columns()` and `set_columns()`: the fields the token's user shows for an inventory.
- Case management: `octox.cases` (list, counts, get, preview, create, wait for a background creation, update,
  delete, split; items, comments and history), `octox.case_labels`, `octox.case_rules` and `octox.teams`. Cases
  are created for device and vulnerability records, by id, by query or by saved query.
- `octoxlabs.UNSET`: the default of update arguments that `None` clears, for passing "no change" on.
- Reports: `octox.reports` (list, iter, get, create, wait, download to a file or a stream, delete) and
  `octox.report_schedules` (list, iter, get). `Inventory.report_name` is the name reports use for an inventory.

### Changed

- Errors of nested serializer fields are named by their path, such as `items: A query is required.`, instead of
  being shown as JSON.

## [1.0.0rc6] - 2026-12-09

### Added

- Settings: `octox.system` (server and Elasticsearch state), `octox.license` (read, and apply a new license),
  `octox.discovery_schedules`, `octox.advanced_configuration`, `octox.ldap_configuration` (read-only),
  `octox.smtp` and `octox.syslog` (read, change, and send a test).
- The `SystemInfo`, `License`, `DiscoverySchedule`, `LdapConfiguration`, `SmtpConfiguration` and
  `SyslogConfiguration` models.

## [1.0.0rc5] - 2026-12-09

### Added

- `users.create(is_ldap=True)` creates a user that signs in with its directory password.
- A group fetched alone has its `permissions`, `users` and `adapters`.

### Changed

- Errors name the fields a request was refused for, such as `password: This password is too short.`, rather than
  the whole response body.

## [1.0.0rc4] - 2026-12-08

### Added

- `octox.device_relations`: list, create, change and delete the relations that merge devices into one.
- `octox.merge_recommendations`: list the devices discoveries suggest merging, and merge them.
- The `DeviceRelation` and `MergeRecommendation` models.

### Changed

- Errors name the reason a serializer gave in `non_field_errors`, rather than the whole response body.

## [1.0.0rc3] - 2026-12-08

### Added

- `octox.tags`: list, find, attach to and detach from records, rename, change and delete the tags of any inventory.
- `octox.notes`: read, write and delete the note of a record of any inventory.
- The `Tag` and `Note` models.

## [1.0.0rc2] - 2026-12-08

### Added

- `connections.test()`: test whether a connection reaches its source, optionally with changed settings.
- `OctoxLabs.me()`: the user an API token belongs to, with its role, groups and permissions.
- `discoveries.wait()`: wait for a discovery to finish, checking its status at an interval and passing each check
  to an optional `on_update` callback. `WaitTimeoutError` when it takes longer than the given timeout.
- `Discovery.is_finished`: the discovery is neither pending nor running.
- `APIError.code`: the machine-readable reason the server gave, such as `session_only` for actions that need a
  browser session.

### Changed

- `users.create()` creates users inactive, since API tokens cannot create active users.

### Removed

- `create`, `update` and `delete` of `companies` and `domains`: they need a browser session.

## [1.0.0rc1] - 2026-12-07

Version 1.0 is a rewrite. See [Upgrading from 0.x](README.md#upgrading-from-0x) in the README.

### Added

- `OctoxLabs.from_env()` reads `OCTOXLABS_URL`, `OCTOXLABS_TOKEN` and `OCTOXLABS_VERIFY_SSL`.
- Resources grouped under the client: `inventory`, `adapters`, `connections`, `discoveries`, `queries`,
  `dashboards`, `users`, `groups`, `permissions`, `companies` and `domains`.
- All fourteen asset inventories, from devices to cryptographies, with `search`, `scroll`, `count`, `get` and
  `fields`.
- Lazy pagination: `list()` returns a `Page`, `iter()` and `scroll()` fetch as they are consumed.
- Typed records in `octoxlabs.models`, each keeping the API's JSON in `raw`.
- An exception hierarchy rooted at `OctoxLabsError`; HTTP errors carry the status code and the server's reason.
- Request timeouts, retries of idempotent requests, connection pooling and a `User-Agent`.
- `token_cache`: keep access tokens between processes, for programs that start often, since the server
  rate-limits token exchanges.
- Debug logging of requests on the `octoxlabs` logger.
- Type hints throughout, and a `py.typed` marker.

### Changed

- The client takes the instance address (`url`) instead of an IP, and adds the API's `/api` prefix.
- TLS certificates are verified by default; `verify` also accepts a CA bundle path.
- The access token is obtained on the first request instead of when the client is created, and renewed before it
  expires.
- Failures raise exceptions instead of being returned.
- Python 3.11 or newer is required.

### Removed

- Charts and connection tests: the server does not serve them to API tokens.
- The SDK no longer silences `InsecureRequestWarning` for the whole process on import; it does so only when
  verification is turned off.

## [0.5.1] - 2025-04-17

Last release of the 0.x interface.

[Unreleased]: https://github.com/octoxlabs/py-octoxlabs/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/octoxlabs/py-octoxlabs/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/octoxlabs/py-octoxlabs/compare/v1.0.0rc13...v1.0.0
[1.0.0rc13]: https://github.com/octoxlabs/py-octoxlabs/compare/v1.0.0rc12...v1.0.0rc13
[1.0.0rc12]: https://github.com/octoxlabs/py-octoxlabs/compare/v1.0.0rc11...v1.0.0rc12
[1.0.0rc11]: https://github.com/octoxlabs/py-octoxlabs/compare/v1.0.0rc10...v1.0.0rc11
[1.0.0rc10]: https://github.com/octoxlabs/py-octoxlabs/compare/v1.0.0rc9...v1.0.0rc10
[1.0.0rc9]: https://github.com/octoxlabs/py-octoxlabs/compare/v1.0.0rc8...v1.0.0rc9
[1.0.0rc8]: https://github.com/octoxlabs/py-octoxlabs/compare/v1.0.0rc7...v1.0.0rc8
[1.0.0rc7]: https://github.com/octoxlabs/py-octoxlabs/compare/v1.0.0rc6...v1.0.0rc7
[1.0.0rc6]: https://github.com/octoxlabs/py-octoxlabs/compare/v1.0.0rc5...v1.0.0rc6
[1.0.0rc5]: https://github.com/octoxlabs/py-octoxlabs/compare/v1.0.0rc4...v1.0.0rc5
[1.0.0rc4]: https://github.com/octoxlabs/py-octoxlabs/compare/v1.0.0rc3...v1.0.0rc4
[1.0.0rc3]: https://github.com/octoxlabs/py-octoxlabs/compare/v1.0.0rc2...v1.0.0rc3
[1.0.0rc2]: https://github.com/octoxlabs/py-octoxlabs/compare/v1.0.0rc1...v1.0.0rc2
[1.0.0rc1]: https://github.com/octoxlabs/py-octoxlabs/compare/v0.5.1...v1.0.0rc1
[0.5.1]: https://github.com/octoxlabs/py-octoxlabs/releases/tag/v0.5.1
