# Monorepo Layout

Last updated: 2026-12-17

```text
.
|-- AGENTS.md
|-- CHANGELOG.md
|-- README.md / README.zh-TW.md
|-- desktop/
|-- docs/
|   |-- architecture/
|   |-- cli/
|   |-- contracts/
|   |-- core/
|   |-- help/
|   |-- webui/
|-- examples/
|-- pyproject.toml
|-- scripts/
|-- src/
|   |-- scopes_tool_cli/
|   |-- scopes_tool_core/
|   |-- scopes_tool_webui/
|-- tests/
|   |-- cli/
|   |-- core/
|   |-- packaging/
|   |-- tooling/
|   |-- webui/
```

Root-level documents are for repository orientation, architecture, and shared
contracts. Area-specific documents under `docs/core/`, `docs/cli/`, and
`docs/webui/` are the canonical place for public import package behavior and
adapter guidance. The root `pyproject.toml` is the only package metadata file.

## Documentation Publication Boundary

Only Git-tracked documents are canonical and available in a public clone.
Repository-wide policy and shared contracts belong in tracked root documents
or `docs/`; package-specific behavior belongs in the owning package README or
docs directory.

`Local/` is an ignored, local-only workspace. Its `publication-hold/`
directory may contain private historical snapshots, but those files are not
current instructions or public documentation. Documentation ownership tests
must not depend on `Local/` existing or require historical/private filenames
to be absent. Do not move a document into an ignored path to satisfy a test.

## Package Module Ownership

Within `src/scopes_tool_cli/`, Worker ownership is split by responsibility:
`worker.py` owns the Worker server, runtime, queue, job, lifecycle, and artifact
execution path; `worker_commands.py` owns the Worker command inventory,
request validation, and CLI namespace adaptation, and delegates per-domain
argument normalization to the private `_worker_commands_workflows.py`,
`_worker_commands_trigger.py`, `_worker_commands_serial_search.py`, and
`_worker_commands_math.py` modules; and `worker_client.py` owns the Worker HTTP
client requests, response handling, output, and client exit-code mapping. The
command and client modules remain CLI adapters and do not introduce new Core or
Worker protocol abstractions.

Within `src/scopes_tool_webui/`, request admission, live parameter shape
validation, and capability gating stay in `command_validation.py`, which
delegates per-domain parameter validation to the private
`_validation_shared.py`, `_validation_controls.py`, `_validation_analysis.py`,
and `_validation_advanced.py` modules. These modules remain WebUI adapters over
Core-owned validation and do not introduce a command registry, schema framework,
or second capability policy.
