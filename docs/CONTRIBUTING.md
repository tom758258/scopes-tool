# Contributing to Scopes Tool

Contributions are welcome: issue reports, focused bug fixes, documentation,
tests, simulator improvements, and model or operation support. Keep each pull
request focused. Describe any change to public contracts, instrument safety,
or live support explicitly, and avoid unrelated refactoring.

## Development Setup

Work from the repository root. The [root README](../README.md) describes
installation, entry points, source-mode Desktop startup, and build commands.
Python 3.10 or newer is required; the root [pyproject.toml](../pyproject.toml)
owns distribution metadata and the committed [uv.lock](../uv.lock) defines
development and CI dependencies. With uv installed, use PowerShell:

~~~powershell
uv venv .venv
uv sync --all-extras --locked --link-mode=copy
~~~

Do not introduce component-local distributions. Use the existing environment
and focused tests rather than rebuilding packages for ordinary changes.

## Architecture and Ownership

Scopes Tool is one distribution with three independent import packages:

- `scopes_tool_core` owns identity, capabilities, model-specific drivers,
  SCPI/VISA, acquisition, native status, safety, Stop, and cleanup.
- `scopes_tool_cli` owns the CLI and Worker adapters.
- `scopes_tool_webui` owns the browser and HTTP adapter; Desktop is an
  Electron shell around the local WebUI.

CLI and WebUI depend on Core, not on each other; Core imports neither adapter.
Do not duplicate model-specific behavior or support policy in an adapter.
WebUI controls provide guidance, not authorization. See
[Monorepo Layout](architecture/monorepo-layout.md) and
[Agent Instructions](../AGENTS.md) for repository boundaries.

## Testing Expectations

Follow the [Testing Guidelines](testing-guidelines.md). Run pytest from the
repository root, selecting the narrowest relevant no-hardware tests first.
Run broader no-hardware tests when the change warrants them. Prefer
simulators or fake instruments for hardware-facing logic and protect durable
contracts rather than incidental wording or implementation details.

For example, for WebUI documentation ownership changes:

~~~powershell
.\.venv\Scripts\python.exe -m pytest tests/webui/test_webui_docs_ownership.py -q -p no:cacheprovider
git diff --check
~~~

Keep intentional test artifacts under `.tmp_tests/`. Report what passed,
failed, was skipped, was blocked, or was not run. Documentation-only changes
normally need relevant document checks, not hardware or release builds.

For formal Windows release acceptance, use `scripts/release-acceptance.ps1`
from clean committed HEAD. Every run executes the complete no-hardware test
suite once before building from a snapshot of that commit; earlier results are
never reused and no GitHub connection is required. See the
[root README](../README.md) for prerequisites and artifact handoff rules.

## Real-Instrument Validation

Changes affecting SCPI, VISA timeouts, trigger/wait strategy, acquisition,
waveform defaults, return-to-local, or cleanup require maintainer approval
before changing those behaviors. Live validation is explicit, bounded, and
requires operator approval and an exact operator-supplied VISA resource.
Never infer or guess resources or perform unattended scans. Do not run broad
state-changing operations such as reset, preset, Autoscale, or setup recall
by default. Ensure that no other controlling client is using the instrument.

Use the maintained [no-hardware CLI preflight](../scripts/preflight-cli.ps1)
before authorized live validation. For example:

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\preflight-cli.ps1 -Target "<MODEL_ID>"
~~~

Choose the applicable maintained live validation script for the operation
and model. The [baseline CLI harness](../scripts/live-cli-check.ps1) accepts
an explicit target, connection (`usb` or `tcpip`), and resource:

~~~powershell
powershell.exe -NoProfile -ExecutionPolicy Bypass -File .\scripts\live-cli-check.ps1 `
  -Target "<MODEL_ID>" -Connection "<usb|tcpip>" -Resource "<EXPLICIT_VISA_RESOURCE>"
~~~

Parameters:

- `-Target`: registered model ID.
- `-Connection`: `usb` or `tcpip`.
- `-Resource`: exact operator-supplied VISA resource.
- `-Backend` (alias `-VisaLibrary`): VISA backend; omitted means System VISA.

The placeholders are not usable resource addresses. Run live scripts only
after approval, review their parameters and confirmation prompts, and use
the appropriate backend when it is in scope. One-shot Live commands require `--resource` or `SCOPES_TOOL_RESOURCE`;
Live Workers require both `--live` and `--resource`.

## New Models and Capabilities

Follow [Adding an oscilloscope model](core/adding-a-model.md) for identity,
capability, driver, simulator, adapter projection, and acceptance coverage.
Use the applicable vendor programming manual, preserve vendor-native status
and cleanup semantics, and reject unknown or mismatched identities. Live
identity comes from the actual `*IDN?`; planning models cannot override it.
Do not infer support from a similar model or series.

## Product Live Support and Evidence

The [Supported Models](core/supported-models.md) guide documents Product Live
connections and operation limits. Core owns the exact detected-model,
transport, and backend gate in
[support_policy.py](../src/scopes_tool_core/support_policy.py).
Capabilities and installed options remain independently authoritative.
Validation access is not normal Product access; simulator, dry-run, and
passing validation artifacts do not promote Product support. New Live
support requires accepted exact-scope evidence, maintainer approval, and an
explicit policy decision with corresponding tests and documentation.

For authorized live validation, record the tested commit, exact model,
transport/backend, operation coverage, outcomes (including exclusions),
native status, and cleanup results. Review redacted shareable evidence
before sharing it; never publish raw private artifacts, real VISA resources,
instrument serial numbers, private lab addresses, or personal paths. Keep
run-specific validation evidence outside tracked public documentation.

## Public Contracts

Read the relevant [public contracts](contracts/) before changing CLI,
Worker, or WebUI behavior. Preserve schemas, canonical fields, structured
machine-mode stdout, admission and rejection behavior, lifecycle, Stop,
correlation, and artifact boundaries. Obtain maintainer approval before
changing public contracts or package ownership. See
[Core Integration](core/integration.md),
[CLI Integration](cli/cli-integration.md), and the
[Scopes Worker Contract](contracts/scopes-worker-contract.md).

## WebUI and Localization

Follow [WebUI Change Rules](webui/web-ui-change-rules.md) and the
[WebUI Localization Contract](webui/localization-contract.md) for browser
presentation, state preservation, and English/Traditional Chinese text.
Keep machine-facing values unchanged and Core authoritative.

## Documentation

Keep README files as project and component entry points, this guide for
human contributors, and USER_GUIDE files focused on operator tasks.
Update existing English and Traditional Chinese document pairs together.
For changes to bundled Help sources, follow
[Help Maintenance](help/README.md) and regenerate the corresponding HTML in
the same change. Do not edit generated Help directly. Keep tracked documents
durable and free of temporary plans, validation records, and private context.

## Pull Request Checklist

- [ ] The change is focused, with relevant contracts and safety boundaries preserved.
- [ ] Relevant no-hardware tests and diff/whitespace checks have been run.
- [ ] Any failures, skipped, blocked, or unrun checks are reported.
- [ ] Documentation links and affected bilingual document pairs are aligned.
- [ ] Any applicable live validation is authorized, bounded, and redacted.
- [ ] No private resources, raw evidence, or unrelated changes are included.
