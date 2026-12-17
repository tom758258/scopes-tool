# CLI Integration

Scope: this note covers only how the CLI package adapts parser inputs to
Core calls and owns Worker command adaptation. Command usage belongs in the
[CLI README](README.md), operator guidance in the
[CLI User Guide](USER_GUIDE.md), and wire formats in the
[Scopes CLI JSONL Contract](../contracts/scopes-cli-jsonl-contract.md) and
[Scopes Worker Contract](../contracts/scopes-worker-contract.md).

The CLI package adapts `argparse.Namespace` inputs into Core run-mode,
planning, and operation calls. Keep parser-only naming and compatibility fields
in this package.

## Worker adapter ownership

Worker command adaptation is owned by `scopes_tool_cli.worker_commands`. It
contains the Worker command inventory, Worker request validation, and conversion
into the existing CLI namespace, and delegates per-domain argument
normalization, including the Serial trigger namespace adaptation, to the private
`scopes_tool_cli._worker_commands_*` modules. `scopes_tool_cli.worker` remains
the compatibility entry point for existing Worker callers while owning Worker
server/runtime and lifecycle behavior.

Worker HTTP client behavior is owned by `scopes_tool_cli.worker_client`. It
contains the lifecycle client requests, HTTP transport, response validation,
JSON/text output handling, client errors, and status-to-exit-code mapping.
These modules preserve the existing Worker protocol and CLI/Core adapter
semantics; they do not define a new shared command registry or validation
framework.

CLI-only fields include:

- `measurement_cli_name`
- command names such as `measure-log`, `measure-until`, `capture-batch`,
  `capture-until`, `capture-monitor`, `triggered-measure-loop`,
  `triggered-capture-series`, `sequence`, and `hardware-report`
- process return-code behavior
- stderr SCPI diagnostic handling
- parser validation messages

## Command families

### DVM

DVM adapter commands are `dvm-enable`, `dvm-source`,
`dvm-mode`, `dvm-auto-range`, `dvm-current`, and `dvm-query`. Boolean
configuration uses canonical `--enabled true|false`; `dvm-current` and
`dvm-query` require `--query`. The adapter does not expose DVM frequency,
independent Counter, or `:MEASure:COUNter` commands.

### WGEN

WGEN adapter commands are `wgen-query`, `wgen-output`,
`wgen-function`, `wgen-frequency`, `wgen-voltage`, `wgen-offset`, and
`wgen-load`. The selected model profile determines the concrete `:WGEN` or
`:WGEN1` SCPI root. The adapter does not expose a generator selector.

### Serial

Serial bus commands are `serial-status`, `serial-mode`, `serial-enable`, and
`serial-disable`. Every command requires `--bus`. `serial-status` composes the
bus mode, display, and active-protocol decode configuration into one readable
status block; it does not expose the raw aggregate subsystem response.
`serial-mode` accepts `--query` or `--mode`, while `serial-enable` and
`serial-disable` are configure-only and never run as a side effect of protocol
configuration. Simulation and dry-run use the selected model profile to
validate bus count and settable mode before backend open; live workers use
their startup model for the same strict pre-open validation. A normal live
one-shot opens the requested resource, queries `*IDN?`, and then validates
Serial bus and mode support from the detected model before sending any
`:SBUS...` command; `--model` does not override that detected identity.
Serial protocol configuration provides `serial-uart-set`, `serial-i2c-set`,
`serial-spi-set`, and `serial-can-set` for basic protocol source and decode
settings, plus matching `serial-uart-show`, `serial-i2c-show`,
`serial-spi-show`, and `serial-can-show` readers. Each set command requires
one or more protocol options and writes the protocol mode before the supplied
settings. Each show command queries `MODE?` first and fails before
protocol-specific queries when the current mode does not match. Sources use
`channelN` (bounded by the model's analog-channel capability) or `external`;
I2C emits the instrument `IIC` token, and CAN uses `difl` as the canonical
differential signal value. Capability profiles determine bus count and
available protocol modes; instrument licenses may still be required.

Those set/show commands cover decode configuration only. Trigger criteria,
Lister state, and host-side export are separate command families, not part
of protocol set/show:

| Family | Commands | Scope |
| --- | --- | --- |
| Bus | `serial-status`, `serial-mode`, `serial-enable`, `serial-disable` | Mode, decode display, composed status |
| Decode set/show | `serial-{uart,i2c,spi,can}-set`, `serial-{uart,i2c,spi,can}-show` | Basic protocol source/decode settings |
| Trigger | `serial-trigger-{uart,i2c,spi,can}-set`, `serial-trigger-{uart,i2c,spi,can}-show` | Trigger criteria on an already-configured bus |
| Lister/export | `serial-lister-status`, `serial-lister-display`, `serial-lister-reference`, `serial-data` | Global Lister display/reference and host-side CSV export |

Search configuration and Serial Search are documented below.

### Search

Search adapter commands are `search-state`, `search-mode`, `serial-search-uart`, `serial-search-i2c`, `serial-search-spi`, `serial-search-can`,
query-only `search-count`, and 4000X `search-event`. Boolean configuration uses canonical
`--enabled true|false`; search modes use lowercase canonical values and are
validated against the selected model capability profile before search SCPI.
Mode configuration enables search before selecting the mode.

## Workflows and artifacts

These fields are adapter behavior, not Core schema. Core receives normalized
requests and returns runtime data; the CLI decides how to render human text,
JSON stdout, stderr logs, and exit codes.

`segmented-capture`, `measure-log`, `measure-until`, `capture-batch`,
`capture-until`, `capture-monitor`, `triggered-measure-loop`, and
`triggered-capture-series` execution is Core-owned. Their CLI adapters
normalize arguments into the corresponding Core request, including
`CaptureUntilRequest` and
`CaptureMonitorRequest`, open
the selected run-mode session, invoke the Core operation, and render its
`OperationResult`. Internal JSON dispatch accepts an optional cancellation
predicate so the Worker can reuse the same operations; normal direct CLI calls
use the no-op default. The CLI does not maintain a parallel batch loop or
workflow scheduler.

Capture-until planning delegates one representative capture and system-error
check to `plan_capture_until()`. Runtime delegates capture, in-RAM analysis,
exact-match persistence, one whole-workflow timeout, and cooperative
cancellation to `run_capture_until()`. The adapter never queries waveform data
again after a match and never copies samples into machine results.

Capture-monitor planning delegates one representative capture to
`plan_capture_monitor()`. Runtime delegates bounded complete-chunk retention,
all-session metrics, final retained-window persistence, and C1 cancellation
saving to `run_capture_monitor()`. The optional sample callback is used only by
WebUI runtime polling; final CLI and Worker results remain compact.
`--no-save` is shared by five workflows — `capture-monitor`, `measure-log`,
`measure-until`, `triggered-measure-loop`, and `sequence` — and in each case
only skips that workflow's host-side result files; it does not change
standalone `capture`, which always produces artifacts.

Measure-until dry-run delegates one representative query and system-error
check to `plan_measure_until()`. Runtime delegates timeout-bounded polling to
`run_measure_until()`. Direct CLI may provide `--output-dir`. The Worker
requires caller-supplied `output_dir` when `save_results` is `true` (the
default); it may be omitted when `save_results` is `false`. The Worker
rejects `log_scpi`.

Triggered measurement dry-run delegates one representative cycle to
`plan_triggered_measure_loop()`. Runtime delegates the finite acquisition loop
to `run_triggered_measure_loop()`. Direct CLI may provide `--output-dir`. The
Worker requires caller-supplied `output_dir` when `save_results` is `true`
(the default); it may be omitted when `save_results` is `false`. The Worker
rejects `log_scpi`.

Triggered capture dry-run delegates one representative cycle to
`plan_triggered_capture_series()`. Runtime delegates the finite trigger and
waveform loop to `run_triggered_capture_series()`. Direct CLI may provide
`--output-dir`; the Worker requires caller-supplied `output_dir` and rejects
`log_scpi` and `save_results` request fields.

For these Worker workflows, artifact destinations are caller-owned. The
Worker validates destinations and guards against overwriting existing
artifacts; Core creates the output directory and writes domain artifacts
inside it under the existing workflow contracts. The Worker never chooses
a destination or allocates a job artifact directory. When `save_results` is
`false`, `measure-until` and `triggered-measure-loop` create no output directory
or domain artifacts and return an empty `files` list.

`sequence` loads a strict JSON document before opening a scope, builds a
`SequenceRequest`, and delegates planning or execution to Core. Dry-run uses
`plan_sequence()` and writes no artifacts. Simulate and live execution use
`run_sequence()`; the CLI does not implement a parallel step loop. Sequence is
direct-CLI-only in v1 and is not added to the Worker command allowlist.

Workflow `scpi.log` files cover SCPI activity produced during the Core
operation. Resource opening, live identity validation, driver selection, and
other CLI or Worker preflight before that call are outside the workflow log
boundary and are not guaranteed to appear. The CLI does not wrap the operation
in a second logging lifecycle, and the artifact is not a complete process or
session trace.

## Entry points and contracts

For one-shot commands, an explicit `--resource <RESOURCE>` or
`SCOPES_TOOL_RESOURCE` selects one live instrument. Worker startup remains a
separate lifecycle path that requires
`--live --resource <RESOURCE>`; `list-resources --live-only` remains the only
discovery path that opens each enumerated resource.

The installed console script remains:

```text
scopes-tool = scopes_tool_cli.cli:main
```

The module form remains supported as a development or fallback entry point
(equivalent to the console script, not a separate interface):

```powershell
python -m scopes_tool_cli.cli
python -m scopes_tool_cli
```

CLI JSON behavior is documented by the
[Scopes CLI JSONL Contract](../contracts/scopes-cli-jsonl-contract.md).
Ordinary one-shot CLI JSON,
CLI-owned errors, and dry-run previews use `schema_version: 2`; forwarded
Worker lifecycle responses retain `schema_version: 3`. Both envelope
versions include `timestamp_utc`. A dry-run preview may embed a schema-3
Worker request in `request`.
