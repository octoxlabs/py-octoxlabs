# Examples

Each example is a script you can run as it is. They read the instance's address and the API token from the
environment:

```shell
pip install octoxlabs
export OCTOXLABS_URL=https://octox.example.com
export OCTOXLABS_TOKEN=<your API token>
python examples/inventory_summary.py
```

| Example | What it shows |
|---------|---------------|
| [`inventory_summary.py`](inventory_summary.py) | The most recent discovery, and how many records each inventory holds: `discoveries.last()`, `count()`. |
| [`export_devices.py`](export_devices.py) | Every device matching a query as CSV, however many there are: `scroll()`. |
| [`scroll_in_batches.py`](scroll_in_batches.py) | One batch per run, for playbooks and scheduled jobs that cannot keep an iterator: `scroll_page()`. |
| [`dashboard_data.py`](dashboard_data.py) | The data behind a dashboard's charts and widgets, now or for a past discovery: `dashboards.data()`. |
| [`make_report.py`](make_report.py) | A CSV report of the devices matching a query, made on the server, waited for and downloaded: `reports.create()`, `wait()`, `download()`. |
| [`health_check_report.py`](health_check_report.py) | The platform's Health Check report as a PDF: license, system resources, discoveries and inventories. Administrators only. |
| [`cbom_report.py`](cbom_report.py) | The PQC Inventory's cryptographic assets as a CycloneDX 1.6 CBOM (JSON), whole or narrowed by a query. |
| [`file_token_cache.py`](file_token_cache.py) | Keeping the access token in a file between runs, so that frequent runs are not rate-limited: `TokenCache`. |

All of them only read, except the three report examples, which leave the report they make on the server, under
Reports in the web interface.
