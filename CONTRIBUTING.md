# Contributing

Thank you for contributing.

## Development setup

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
PYTHONPATH=src python -m unittest discover -s tests -v
```

The runtime intentionally uses the Python standard library. Discuss new production dependencies before adding them.

## Pull requests

- Keep changes focused and explain the user-visible behavior.
- Add or update tests for parsing, configuration, matching, and error handling.
- Do not include real Steam/Notion identifiers, API responses from personal accounts, screenshots of private libraries, `.env`, or `.tag-cache.json`.
- Preserve the field-ownership rule: automated sync must not overwrite personal fields unless the user explicitly configures it.
- Make network-writing operations idempotent wherever possible.
- Update documentation when configuration or schema changes.

## Testing network changes

Automated tests should use sanitized fixtures and mocked responses. A pull request must not require maintainers to expose personal API credentials. Live-account checks belong in manual, opt-in testing only.

