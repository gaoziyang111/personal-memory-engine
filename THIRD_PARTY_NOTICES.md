# Third-Party Notices

Personal Memory Engine depends on open-source Python packages installed by the user's package manager. The project does not vendor these packages in this repository.

## Direct runtime dependencies

| Package | Tested version | License |
|---|---:|---|
| `mcp` | 1.30.0 | MIT |
| `httpx` | 0.29.0 | BSD-3-Clause |
| `pydantic` | 2.14.4 | MIT |

## Direct development dependencies

| Package | Tested version | License |
|---|---:|---|
| `build` | resolved by environment | MIT |
| `pytest` | 9.2.0 | MIT |
| `pytest-cov` | 7.1.0 | MIT |
| `ruff` | 0.17.6 | MIT |

`build` is development-only and is not a runtime dependency.

## Key transitive dependencies observed during release audit

| Package | Tested version | License |
|---|---:|---|
| `anyio` | 4.16.0 | MIT |
| `jsonschema` | 4.26.0 | MIT |
| `pydantic-settings` | 2.16.4 | MIT |
| `pyjwt` | 2.15.1 | MIT |
| `python-multipart` | 0.0.34 | Apache-2.0 |
| `starlette` | 1.10.0 | BSD-3-Clause |
| `uvicorn` | 0.55.0 | BSD-3-Clause |
| `sse-starlette` | 3.7.1 | BSD-3-Clause |
| `cryptography` | 51.0.1 | Apache-2.0 OR BSD-3-Clause |
| `certifi` | 2026.11.20 | MPL-2.0 |
| `idna` | 3.21 | BSD-3-Clause |
| `h11` | 0.16.0 | MIT |

## Distribution note

When distributing a built application or bundled environment, preserve the license and notice files of every bundled dependency. The exact dependency set can change with version ranges in `pyproject.toml`; rerun the license audit for release artifacts.
