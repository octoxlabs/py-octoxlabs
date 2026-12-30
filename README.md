# Octox Labs Python SDK

[![PyPI](https://img.shields.io/pypi/v/octoxlabs)](https://pypi.org/project/octoxlabs/)
[![Python](https://img.shields.io/pypi/pyversions/octoxlabs)](https://pypi.org/project/octoxlabs/)
[![CI](https://github.com/octoxlabs/py-octoxlabs/actions/workflows/ci.yml/badge.svg)](https://github.com/octoxlabs/py-octoxlabs/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

The official Python client for the [Octox Labs](https://octoxlabs.com) Cyber Asset Attack Surface Management
platform: search the asset inventories, and manage adapters, discoveries, saved queries and more.

```python
from octoxlabs import OctoxLabs

with OctoxLabs.from_env() as octox:
    for device in octox.inventory.devices.scroll("OS.Type = windows", fields=["Hostname", "IpAddresses"]):
        print(device["Hostname"])
```

- Typed: every public function is annotated, and the package ships `py.typed`.
- Errors you can act on: failures raise exceptions that carry the HTTP status and the server's reason.
- Lazy pagination: iterate over any listing or search, and pages are fetched only as you consume them.

## Installation

```shell
pip install octoxlabs
```

Python 3.11 or newer is required.

## Authentication

The SDK authenticates with an API token. Every user creates their own, and the token sees what its user is
allowed to see.

1. In Octox Labs, click your avatar at the top right and open **Account Settings**.
2. Under **My API Token**, set the token's lifetime in days and click **Generate**.
3. Copy the new token, shown below the button, and store it somewhere safe. It is shown only once: when you come
   back to this page, it is no longer displayed.

To give a script different permissions than your own, create a user for it and make the token as that user:

1. Open **Settings → Users** and click **Create User**, and choose the user's role:

   | Role    | The token can                   |
   |---------|---------------------------------|
   | Admin   | do everything                   |
   | Auditor | only read                       |
   | Normal  | do what the user's groups allow |

2. Sign in as the new user and follow the steps above to generate its API token.

## Creating a client

```python
from octoxlabs import OctoxLabs

octox = OctoxLabs(url="https://octox.example.com", token="<api-token>")
```

`url` is the address of your Octox Labs instance, the same one you open in the browser. Creating a client does not
contact the server; the first request does.

Or read the settings from the environment:

```python
octox = OctoxLabs.from_env()
```

| Variable               | Required | Description                                                       |
|------------------------|----------|-------------------------------------------------------------------|
| `OCTOXLABS_URL`        | yes      | The address of the instance, such as `https://octox.example.com` |
| `OCTOXLABS_TOKEN`      | yes      | The API token                                                     |
| `OCTOXLABS_VERIFY_SSL` | no       | `false` to skip TLS certificate verification (default `true`)    |

Other options of the constructor:

| Option        | Default    | Description                                                                         |
|---------------|------------|-------------------------------------------------------------------------------------|
| `verify`      | `True`     | `False` to skip TLS verification, or the path of a CA bundle to verify against      |
| `timeout`     | `(10, 60)` | Seconds: one number, or a `(connect, read)` pair                                    |
| `proxy`       | none       | An HTTP(S) proxy URL. `HTTPS_PROXY` and `NO_PROXY` are honored without it           |
| `max_retries` | `2`        | Retries of `GET` requests after a connection failure or a 502/503/504               |
| `user_agent`  | none       | A product token, such as `my-tool/1.2`, sent ahead of the SDK's own `User-Agent`    |
| `token_cache` | none       | Keeps access tokens between processes; see [Token caching](#token-caching)          |

The client keeps a connection pool. Close it with `octox.close()`, or use the client as a context manager.

### Token caching

The client exchanges the API token for an access token that lasts a few minutes, on its first request. The server
rate-limits these exchanges per IP address, so a program that starts many times a minute, such as a command-line
tool or a script run from a scheduler, should keep the access token between runs. Pass any object with `get`,
`set` and `delete` methods, the `octoxlabs.TokenCache` protocol:

```python
class MyCache:
    def get(self, key: str) -> str | None: ...
    def set(self, key: str, access_token: str, expires_at: float | None) -> None: ...
    def delete(self, key: str) -> None: ...


octox = OctoxLabs.from_env(token_cache=MyCache())
```

Keys never contain the API token. Access tokens are credentials until they expire: store them where only their
owner can read them. A failing cache is logged and otherwise ignored.

## Searching the inventories

Each asset inventory is a resource under `octox.inventory`:

| Attribute         | Name            | Attribute        | Name           |
|-------------------|-----------------|------------------|----------------|
| `devices`         | `device`        | `ais`            | `ai`           |
| `users`           | `user`          | `domains`        | `domain`       |
| `applications`    | `application`   | `licenses`       | `license`      |
| `vulnerabilities` | `vulnerability` | `policies`       | `policy`       |
| `certificates`    | `certificate`   | `webapps`        | `webapp`       |
| `services`        | `service`       | `data`           | `data`         |
| `source_codes`    | `source_code`   | `cryptographies` | `cryptography` |
| `products`        | `product`       |                  |                |

Reach one by attribute, `octox.inventory.devices`, or by name, `octox.inventory["device"]`.

Queries use the Octox Labs query language, the same one used in the web interface. Records are dictionaries: their
fields depend on your adapters, and `fields()` lists them.

```python
devices = octox.inventory.devices

# One page of results
page = devices.search("OS.Type = windows", fields=["Hostname", "OS.Type"], ordering=["-Hostname"], size=50)
print(page.count, "matches")
for device in page:
    print(device["Hostname"])

# Every match, fetched in batches as you iterate
for device in devices.scroll("Adapters = active-directory"):
    ...

# Only the number of matches
devices.count("InternetFacing = true")

# One record by id: the hostname for devices
device = devices.get("dc01.example.com")

# The fields of the inventory
for name, field in devices.fields().items():
    print(name, field.value_type)
```

Searches read the most recent completed discovery. Pass `discovery_id=` to read an earlier one.

`search()` pages through at most 50,000 records of a result. Use `scroll()` to read more. A scroll expires if it is
not continued within two minutes, which raises `ScrollExpiredError`.

`scroll()` keeps the scroll between batches inside its iterator. A caller that fetches each batch in a separate run,
such as a playbook command, uses `scroll_page()` and passes back the `scroll_id` it returns:

```python
batch = devices.scroll_page("Adapters = active-directory")
while batch.items:
    ...
    batch = devices.scroll_page("Adapters = active-directory", scroll_id=batch.scroll_id)
```

### Columns

Each user chooses the fields the web interface shows for an inventory. A search without `fields` returns them.

```python
octox.inventory.devices.columns()  # ["Hostname", "OS.Type", ...]
octox.inventory.devices.set_columns(["Hostname", "OS.Type", "LastSeen"])
octox.inventory.devices.reset_columns()  # back to the defaults
```

### Tags and notes

Records of every inventory can carry tags and one note. A record is named by the same id `get()` takes: the hostname
for devices, the name for certificates, the `Id` field of search results for applications and vulnerabilities, and
`PrimaryKey` for the rest.

```python
octox.tags.attach("prod", ["web-01", "web-02"])  # creates the tag if the inventory has none
octox.tags.attach("admins", ["S-1-5-21-..."], inventory="user")
octox.tags.detach("prod", ["web-02"])
tag = octox.tags.find("prod")
octox.tags.update(tag.id, name="production", description="Production servers")
octox.tags.delete(tag.id)  # and takes it off every record

octox.notes.set("web-01", "Decommission in Q1")  # replaces the note the record has
octox.notes.of("web-01")  # the record's note, or None
octox.notes.delete(octox.notes.of("web-01").id)
```

Tags and notes reach the records in the background: a search shows them a few seconds later. A record that matches
a saved query with a tag keeps the tag after `detach()`.

### Device relations and merge recommendations

Only devices have them. A relation merges devices that are one machine but reach the inventory under several
hostnames; discoveries suggest such devices as merge recommendations. Relations take effect at the next discovery.

```python
for recommendation in octox.merge_recommendations.iter("type = ip"):
    print(recommendation.keys, recommendation.hostnames)

relation = octox.merge_recommendations.merge(recommendation, primary="web-01")
octox.device_relations.create(["web-02", "web-02.example.com"], primary="web-02")
octox.device_relations.update(relation.id, note="Same server")
octox.device_relations.delete(relation.id)
```

## Other resources

| Resource            | Operations                                                         |
|---------------------|--------------------------------------------------------------------|
| `octox.adapters`    | `list`, `iter`, `get`, `find(slug)`, `options`                     |
| `octox.connections` | `list`, `iter`, `get`, `create`, `update`, `replace`, `set_enabled`, `delete`, `test`, `test_many`, `test_job`, `wait_test_job` |
| `octox.connectors`  | `list`, `iter`, `get`, `create`, `update`, `delete`, `test`        |
| `octox.discoveries` | `list`, `iter`, `get`, `last`, `connections`, `steps`, `start`, `wait`, `download_logs`, `download_logs_to` |
| `octox.activities`  | `list`, `iter`, `get`, `verbs`, `system_logs`, `iter_system_logs`, `clear_system_logs`; all take `since` and `until` |
| `octox.queries`     | `list`, `iter`, `get`, `find(name)`, `create`, `update`, `delete`  |
| `octox.query_folders` | `list`, `walk`, `find(path)`, `contents`, `queries`, `create`, `rename`, `move`, `deletion`, `delete` |
| `octox.tags`        | `list`, `iter`, `get`, `find(name)`, `attach`, `detach`, `update`, `delete` |
| `octox.device_relations` | `list`, `iter`, `get`, `find(hostname)`, `create`, `update`, `delete`, `delete_many` |
| `octox.merge_recommendations` | `list`, `iter`, `find(id)`, `merge` |
| `octox.notes`       | `list`, `iter`, `get`, `of(asset_id)`, `set`, `delete`             |
| `octox.dashboards`  | `list`, `iter`, `get`, `find(name)`, `create`, `update`, `delete`, `charts`, `widgets`, `data` |
| `octox.charts`      | `get`, `create`, `update`, `delete`                                |
| `octox.widgets`     | `get`, `create`, `update`, `delete`, `options(slug)`               |
| `octox.users`       | `list`, `iter`, `get`, `find(username)`, `create`, `update`, `delete` |
| `octox.groups`      | `list`, `iter`, `get`, `find(name)`, `create`, `update`, `delete`  |
| `octox.permissions` | `list`, `iter`                                                     |
| `octox.companies`   | `list`, `iter`, `get`, `find(name)`                                |
| `octox.domains`     | `list`, `iter`, `get`, `find(domain)`, `create`, `update`, `delete` |
| `octox.company_admins` | `list`, `iter`, `get`                                           |
| `octox.system`      | `info`                                                             |
| `octox.license`     | `get`, `apply`                                                     |
| `octox.discovery_schedules` | `list`, `iter`, `get`, `create`, `update`, `delete`        |
| `octox.advanced_configuration` | `get`, `update`                                         |
| `octox.ldap_configuration` | `get`                                                       |
| `octox.smtp`        | `get`, `update`, `test`                                            |
| `octox.syslog`      | `get`, `update`, `test`                                            |
| `octox.avm`         | `get`, `update`, `test`                                            |
| `octox.owner_sources` | `list`, `get`, `of(inventory)`, `set`, `delete`                  |
| `octox.owner_rules` | `list`, `iter`, `get`, `of(query_id)`, `create`, `update`, `set`, `move`, `delete`, `apply` |
| `octox.owner_assignments` | `list`, `iter`, `get`, `of(asset_id)`, `assign`, `delete`  |
| `octox.export_import` | `export`, `export_file`, `export_to`, `import_file`, `import_data`, `import_status`, `wait_import` |
| `octox.cases`       | `list`, `iter`, `counts`, `get`, `preview`, `create`, `job`, `wait_for_job`, `update`, `delete`, `split`, `items`, `add_items`, `resolve_items`, `remove_items`, `comments`, `add_comment`, `history`, … |
| `octox.case_labels` | `list`, `iter`, `get`, `find(name)`, `create`, `update`, `delete`  |
| `octox.case_rules`  | `list`, `iter`, `get`, `create`, `update`, `delete`, `run`         |
| `octox.teams`       | `list`, `iter`, `get`, `find(name)`, `create`, `update`, `delete`  |
| `octox.reports`     | `list`, `iter`, `get`, `create`, `wait`, `download`, `download_to`, `download_many`, `download_many_to`, `delete` |
| `octox.report_schedules` | `list`, `iter`, `get`, `create`, `update`, `delete`           |

Connection settings are checked against `adapters.options()` before they are sent. `connections.update()` changes
only what it is given; changing a setting that names a host, such as `host` or `url`, needs the connection's secrets
again, so that they are not sent to a new host unasked:

```python
octox.connections.update(13, options={"page_size": 500, "proxy": None})
octox.connections.update(13, options={"host": "dc02.example.com", "password": secret})
job = octox.connections.test_many(adapter_slugs=["active-directory"], enabled_only=True)
for result in octox.connections.wait_test_job(job.id).results:
    print(result.connection_name, result.ok, result.message)
```

`users`, `groups` and `permissions` manage the platform's user accounts, not the user inventory. `companies`,
`domains` and `company_admins` are available only on the root company's address.

Some actions need a browser session, whatever the token's role, and are left to the web interface: changing
companies, making a domain primary and renaming or moving a primary domain, adding and removing company admins,
changing the LDAP configuration, and in user management, creating active users or administrators,
activating users, setting passwords, changing the username, email or OTP of a user, and deactivating or deleting the
token's own user. Users created with a token start inactive. The server refuses these actions with a
`PermissionDeniedError` whose `code` is `"session_only"`.

```python
from octoxlabs.models import DiscoveryStatus

last = octox.discoveries.last()
if last and last.status is DiscoveryStatus.DONE:
    print(f"Discovery {last.id} finished at {last.ended_at:%Y-%m-%d %H:%M}")

discovery = octox.discoveries.start()
discovery = octox.discoveries.wait(discovery.id, interval=15, timeout=3600)
print(discovery.status.name)  # DONE or ERROR

query = octox.queries.create(name="Windows servers", text="OS.IsWindowsServer = true", inventory="device")
octox.queries.update(query.id, description="Servers to patch first")

result = octox.connections.test(5)
print("reachable" if result.ok else f"failed: {result.message}")
```

`connections.test()` works like the Test button of the web app: the server saves the settings it tests and
records the result as the connection's status. Pass `options={"host": "dc02"}` to change settings before testing;
without it the saved settings stay as they are. A source that cannot be reached is a result with `ok` set to
`False`, not an exception.

Settings are single records, changed one field at a time:

```python
from datetime import time, timedelta

octox.discovery_schedules.create(at=time(4), days=[1, 2, 3, 4, 5])  # 0 is Sunday
octox.discovery_schedules.create(every=timedelta(hours=6))
octox.advanced_configuration.update({"log_keep_days": 30})
octox.syslog.update(host="logs.example.com", protocol="tcp")
octox.smtp.test(["soc@example.com"])
print(octox.license.get().remaining_days, octox.system.info().disk_usage)
```

`smtp.update()` keeps the stored password unless one is given, even when the host changes: give it again when
pointing the platform at another mail server. `smtp.test()` sends a test mail with the stored settings. The license
model leaves out the license text and its key.

Cases track device and vulnerability records. A case takes its id or key wherever a case is named:

```python
from octoxlabs.models import CasePriority, CaseStatus

team = octox.teams.find("SOC")
created = octox.cases.create(
    "Patch the web servers",
    team_id=team.id,
    priority=CasePriority.HIGH,
    query="OS.Type = Linux and Hostname = web*",
)
if created.job_id:  # large selections are created in the background
    job = octox.cases.wait_for_job(created.job_id)
    cases = list(octox.cases.iter(keys=job.case_ids))
else:
    cases = created.cases

octox.cases.add_comment("OCM-12", "<p>Rebooted, waiting for the next discovery.</p>")
octox.cases.update("OCM-12", status=CaseStatus.VERIFICATION)
```

A vulnerability source (`inventory="vulnerability"`) tracks the devices the vulnerabilities are on, one item per
vulnerability and device; `cases.preview()` counts them without creating anything. Descriptions and comments are
HTML limited to paragraphs, headings, lists, links, emphasis and code.

Saved queries can be kept in folders, each for the queries of one inventory:

```python
folder = octox.query_folders.find("Security/EDR", inventory="device")
if folder is None:
    security = octox.query_folders.create("Security", inventory="device")
    folder = octox.query_folders.create("EDR", inventory="device", parent_id=security.id)

query = octox.queries.create(name="No EDR", text="NOT Adapters = crowdstrike", folder_id=folder.id)
octox.query_folders.move(None, query_ids=[query.id])  # back to the root

going = octox.query_folders.deletion(folder.id)  # deleting a folder deletes the folders and queries in it
print(len(going.folders), len(going.queries), going.affected)
```

Reports are made in the background, then downloaded as a zip of their files:

```python
from octoxlabs.models import ReportStatus

report = octox.reports.create(
    "Linux servers", report_format="csv", query="OS.Type = Linux", fields=["Hostname", "IpAddresses"]
)
report = octox.reports.wait(report.id)
if report.status is ReportStatus.DONE:
    path = octox.reports.download(report.id, "reports/")  # reports/octox_Linux-servers_..._7.zip
```

Dashboards hand out the data of their charts and widgets, to draw them elsewhere. Charts and widgets are the
server's JSON objects as they are, since their data depends on their type:

```python
data = octox.dashboards.data(2)
for chart in data.charts:
    print(chart["name"], [(row["label"], row["count"]) for row in chart["rows"]])

before = octox.dashboards.data(2, discovery_id=150)  # as saved when discovery 150 finished
```

Charts and widgets are created, changed and deleted by id. A chart shows either rows, which count saved queries, or the
values of a field; the server finds a free place on the dashboard for a new one:

```python
from octoxlabs.models import ChartRow

chart = octox.charts.create(
    2, name="Coverage", chart_type="bar", rows=[ChartRow(query_id="68d3dcf0-d6fd", label="EDR", color="#4b7bec")]
)
octox.charts.create(2, name="By OS", chart_type="pie", group_by_field="OS.Type")

rows = [ChartRow.from_api(row) for row in chart["rows"]]
octox.charts.update(chart["id"], rows=[*rows, ChartRow(query_id="a81be2c4-11aa", label="Antivirus")])

for option in octox.widgets.options("query-trend"):
    print(option.name, option.type, option.required, option.choices)
octox.widgets.create(2, "query-trend", options={"benchmark_query": "68d3dcf0-d6fd", "target": 90, "query_type": 1})
```

`octox.me()` returns the user the API token belongs to, with the role, groups and permissions the token acts with.

The [examples](https://github.com/octoxlabs/py-octoxlabs/tree/main/examples) folder has scripts to start from: exporting
devices to CSV, scrolling one batch per run, reading a dashboard's data, making CSV, Health Check (PDF) and CBOM
(CycloneDX) reports, and caching the access token in a file.

Records are frozen dataclasses from `octoxlabs.models`. Each one also keeps the API's JSON object in `raw`.

## Pagination

`list()` returns a `Page` holding one page of records: `items`, `count` (the total across all pages), `page`, `size`
and `has_next`. A `Page` can be iterated directly.

`iter()` yields every record and fetches the next page only when the current one is used up:

```python
from itertools import islice

first_hundred = list(islice(octox.adapters.iter(), 100))  # stops fetching after 100
```

## Errors

Every exception derives from `octoxlabs.OctoxLabsError`:

| Exception               | Raised when                                                                  |
|-------------------------|------------------------------------------------------------------------------|
| `ConfigurationError`    | The client was given unusable settings, such as a URL without `https://`     |
| `APIConnectionError`    | The server could not be reached (DNS, TCP, TLS or proxy failure)             |
| `APITimeoutError`       | The server did not answer in time                                            |
| `InvalidResponseError`  | The server answered with something other than the Octox Labs API             |
| `ScrollExpiredError`    | A scroll was not continued in time                                           |
| `WaitTimeoutError`      | A job did not finish within the time given to `wait()`; `last` holds it      |
| `APIError`              | The API answered with an error. Subclasses: `BadRequestError` (400), `AuthenticationError` (401, or the token was refused), `PermissionDeniedError` (403), `NotFoundError` (404), `RateLimitError` (429), `ServerError` (5xx) |

`APIError` carries `status_code`, `message`, `method`, `url`, the decoded error `body`, and `code` when the server
gave a machine-readable reason:

```python
from octoxlabs import BadRequestError, NotFoundError

try:
    octox.queries.create(name="Broken", text="OS.Type = (")
except BadRequestError as error:
    print(error.message)  # the server's reason
```

An API token acts with its user's role and permissions, so `PermissionDeniedError` usually means the user lacks a
permission. A few actions, such as managing API tokens or two-factor authentication, need a browser session
whatever the role; they raise `PermissionDeniedError` with `code` set to `"session_only"`.

## Logging

The SDK logs each request, without credentials, on the `octoxlabs` logger at `DEBUG` level:

```python
import logging

logging.basicConfig()
logging.getLogger("octoxlabs").setLevel(logging.DEBUG)
```

## Upgrading from 0.x

Version 1.0 is a rewrite with a new interface. The main changes:

- The client takes the instance address instead of an IP: `OctoxLabs(url="https://octox.example.com", token=...)`.
  The SDK no longer reads `OCTOXLABS_URL` on its own; call `OctoxLabs.from_env()` for that.
- TLS certificates are verified by default. Pass `verify=False` to keep the 0.x behavior.
- Operations are grouped by resource and return typed records instead of tuples.
- Failures raise exceptions instead of returning them.

| 0.x                                                    | 1.0                                                                 |
|--------------------------------------------------------|---------------------------------------------------------------------|
| `OctoxLabs(ip, token, https_proxy, no_verify)`         | `OctoxLabs(url, token, proxy=..., verify=...)`                      |
| `count, adapters = octox.get_adapters()`               | `page = octox.adapters.list()`, then `page.count`, `page.items`     |
| `octox.get_connections(adapter_id=...)`                | `octox.connections.list(adapter_id=...)`                            |
| `octox.get_discoveries()`, `get_last_discovery()`      | `octox.discoveries.list()`, `octox.discoveries.last()`              |
| `octox.search_devices(query, ...)`                     | `octox.inventory.devices.search(query, ...)`                        |
| `octox.search_scroll_devices(query, scroll_id=...)`    | `octox.inventory.devices.scroll_page(query, scroll_id=...)`, or `.scroll(query)`, an iterator of every match |
| `octox.get_device_detail(hostname)`                    | `octox.inventory.devices.get(hostname)`                             |
| `search_users`, `search_applications`, `search_avm`, … | `octox.inventory.users`, `.applications`, `.vulnerabilities`, …     |
| `get_queries`, `get_query_by_id`, `get_query_by_name`  | `octox.queries.list()`, `.get(id)`, `.find(name)`                   |
| `get_companies`, `get_company_by_name`, …              | `octox.companies.list()`, `.find(name)`, …                          |
| `get_users`, `get_groups`, `get_permissions`           | `octox.users`, `octox.groups`, `octox.permissions`                  |
| `get_dashboards`, `get_dashboard_by_id`                | `octox.dashboards.list()`, `.get(id)`                               |
| `get_charts(dashboard_id=...)`, `get_chart_by_id`      | `octox.dashboards.charts(dashboard_id)`, or `.data(dashboard_id)`   |
| `connection.connection_test()`                         | `octox.connections.test(connection_id)`                             |
| `create_*`, `update_*`, `delete_*` returning messages  | `create`, `update`, `delete` returning the record, raising on error |
| `discovery_id=` / `discovery=` arguments               | `discovery_id=`                                                     |
| `NoDiscoveryError`, `NotFound`, `CantCreate`, …        | `None` results, `NotFoundError`, `APIError` subclasses              |

Charts and widgets are JSON objects. Create and change them with `octox.charts` and `octox.widgets`.

## Security

Please report vulnerabilities privately, as described in [SECURITY.md](SECURITY.md).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
