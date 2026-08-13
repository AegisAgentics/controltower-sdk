# Aegis ControlTower Python SDK

`aegis-controltower` is the typed Python client for the public Aegis ControlTower SDK API.
It supports synchronous and asynchronous GraphQL requests and streaming uploads without buffering
entire files in memory.

## Requirements

- Python 3.10 or newer
- An Aegis ControlTower SDK API key beginning with `aegis_sdk_`

## Transport usage

Configuration reads `AEGIS_CONTROLTOWER_API_KEY` and optionally
`AEGIS_CONTROLTOWER_BASE_URL`. Explicit constructor values take precedence.

```python
from aegis_controltower import ClientConfig, GraphQLTransport

config = ClientConfig()
with GraphQLTransport(config) as transport:
    identity = transport.execute(
        "CurrentIdentity",
        "query CurrentIdentity { me { userId organizationId keyId expiresAt } }",
        {},
    )
```

Use `AsyncGraphQLTransport` with `async with` and await its `execute` and `upload` methods.
GraphQL failures raise typed `ControlTowerError` subclasses carrying safe request metadata. API
keys, authorization values, and delegated upload tokens are redacted from exceptions and object
representations.

## Development

Create a Python 3.12 virtual environment and install the editable development dependencies:

```shell
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -e '.[dev]'
```

Run the local quality gates:

```shell
pytest -q
ruff check .
ruff format --check .
mypy src
python -m build
```

This repository does not publish packages from CI.
