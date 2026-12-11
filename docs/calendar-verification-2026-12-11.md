# CCIL INR calendar check — 11 December 2026

Source checked: [CCIL/Clearcorp/LEI Holiday List for
2026](https://www.ccilindia.com/documents/d/ccil/holiday-list-2026#page=1).
The published list covers 2026 only. It records CCIL closures including Republic
Day (26 January) and Gandhi Jayanti (2 October); it does not publish a 2027
list. The USD/INR settlement FAQ also states that a settlement date cannot be a
holiday. This evidence supports a sourced 2026 INR profile only, not an inferred
2027 extension.

Command to verify the implementation:

```text
uv run --no-sync python -m pytest tests/test_market_data.py -q
```

Final local command output, using the isolated Python 3.11 environment because
the default `.venv` is locked by a local process:

```text
$env:UV_PROJECT_ENVIRONMENT = '.venv-ci'; uv run --no-sync python -m pytest tests/test_market_data.py tests/test_domain_calendars.py -q
..................                                                       [100%]
```

The default project virtual environment references a removed Python 3.11
installation and is locked, so `.venv-ci` was used solely for verification.

Full regression and frontend build after the calendar change:

```text
$env:UV_PROJECT_ENVIRONMENT = '.venv-ci'; uv run --no-sync python -m pytest
174 passed, 1 skipped, 1 warning in 222.54s

npm run build --prefix frontend
✓ built in 5.05s
```
