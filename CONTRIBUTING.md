# Contributing to py-octoxlabs

Thanks for helping improve the SDK. Bug reports and pull requests are welcome on
[GitHub](https://github.com/octoxlabs/py-octoxlabs).

## Development setup

The SDK supports Python 3.11 and newer; develop on the newest release.

```shell
git clone git@github.com:octoxlabs/py-octoxlabs.git
cd py-octoxlabs
python3 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
pre-commit install
```

## Checks

Every pull request runs the same checks as below, on Python 3.11 to 3.14:

```shell
ruff check .            # lint
ruff format .           # format
mypy                    # type check (strict)
pytest --cov            # tests; coverage must stay at or above 95%
```

Tests never reach a real server: HTTP is mocked with [responses](https://github.com/getsentry/responses).

## Pull requests

1. Open an issue first for anything beyond a small fix, so the change can be discussed.
2. Keep a pull request to one change, with tests for it.
3. Add a line to the `Unreleased` section of [CHANGELOG.md](CHANGELOG.md) for anything users would notice.
4. Public functions and classes need type hints and a docstring.

## Releasing

Maintainers release from GitHub:

1. Set the version in `src/octoxlabs/_version.py` and move the `Unreleased` changelog entries under it.
2. Merge to `main`.
3. Publish a GitHub release tagged `v<version>`, such as `v1.0.0`. The release workflow builds the package and
   publishes it to PyPI through Trusted Publishing.
