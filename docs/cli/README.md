# Scopes Tool CLI

Command-line adapter for the registered Keysight InfiniiVision and Tektronix
oscilloscopes through Core and PyVISA. Model-specific limits are defined in
[Supported Models](../core/supported-models.md).

For normal operation, start with the [CLI User Guide](USER_GUIDE.md). This README
covers commands, development, automation, and maintainer-facing behavior.

Distribution: `scopes-tool`

Console script: `scopes-tool`

Module entry point: `python -m scopes_tool_cli.cli`

## Install For Development

From the repository root:

```powershell
uv sync --all-extras --link-mode=copy
```

## Basic Usage

After the editable install, prefer the Windows virtual-environment console
wrapper for normal CLI operations:

```powershell
.\.venv\Scripts\scopes-tool.exe identify --simulate --json
```

The module form remains supported as a development or fallback entry point:

```powershell
.\.venv\Scripts\python.exe -m scopes_tool_cli.cli identify --simulate --json
```

Instrument commands expose Live and supported Simulate / Dry-run modes;
availability depends on the operation and model. Agents and automation should use dry-run and simulate before requesting
real hardware access. JSON payloads include `schema_version: 2` and
`timestamp_utc`.

- Scopes Worker uses Common schema `3` with `v3-only` compatibility and
  `multi_job` / `startup` execution. Manifest and ordinary CLI JSON retain schema
  `2`.
- The Manifest declares `common.async_jobs` version 1 and the optional
  `common.streaming` version 1.
- Ordinary Workers adopt only Async Jobs and
  retain their existing behavior.
- `scopes-tool worker --streaming --simulate
  --model keysight-dsox4024a --format jsonl` enables a one-time deferred
  read-only numeric Measure Stream via the existing `POST /command`, followed
  by continuous multi-channel `sample` JSONL events; the command and payload
  are described in the [Worker contract](../contracts/scopes-worker-contract.md).
- Finite cycles or indefinite measurement until `POST /stop` are supported.
- There is no v2 fallback or Common job cancellation.

Shared machine contracts remain at root:

- `docs/contracts/common-cli-jsonl-contract.md`
- `docs/contracts/scopes-cli-jsonl-contract.md`
- `docs/contracts/common-worker-protocol.md`
- `docs/contracts/scopes-worker-contract.md`
- `docs/contracts/common-orchestrator-workflows.md`
- `docs/contracts/scopes-orchestrator-workflows.md`

CLI integration notes remain in [CLI Integration](cli-integration.md).

## Implemented Scope

Current implemented scope:

- List VISA resource strings reported by the selected backend.
- Filter that list to resources that can be opened and respond to `*IDN?`.
- Verify basic communication by querying and parsing `*IDN?`.
- Select runtime capabilities through the canonical physical model registry.
  `--model` accepts a registered canonical physical model ID. A raw model name
  or a model string that merely resembles a supported series is rejected.
- Support canonical IDs `keysight-dsox2004a`, `keysight-dsox3024a`,
  `keysight-dsox4024a`, and `keysight-dsox4034a`, corresponding to physical
  models DSOX2004A, DSOX3024A, DSOX4024A, and DSOX4034A; also
  `tektronix-tbs2074`, `tektronix-tds2024b`, and `tektronix-tbs1052b` for
  TBS2074, TDS2024B, and TBS1052B. The instrument-command examples below use
  the Keysight dialect unless explicitly identified as Tektronix. They do not
  extend Tektronix support beyond the Supported Models matrix.
- Read one or more entries from the system error queue with
  `:SYSTem:ERRor?`.
- Send basic acquisition control commands: `:STOP`, `:RUN`, and `:SINGle`.
- Configure or query acquisition type and average count with
  `:ACQuire:TYPE` and `:ACQuire:COUNt`.
- Query the current analog acquisition sample rate in Hz with
  `:ACQuire:SRATe?`.
- Query the current analog acquisition points with `:ACQuire:POINts?`.
  This command is read-only and separate from waveform transfer point count
  controlled by `capture --points`.
- Query the current analog acquisition record length with `:ACQuire:RLENgth?`.
  This command is read-only and separate from acquisition points and waveform
  transfer point count controlled by `capture --points`. Available on 4000X
  profiles only; unsupported on 2000X and 3000X.
- Enable, disable, or query analog channel display state with
  `:CHANnel<n>:DISPlay`.
- Set or query analog channel labels with `:CHANnel<n>:LABel`. 2000X/3000X
  profiles allow up to 10 printable ASCII characters; 4000X profiles allow up
  to 32. Text is sent as supplied and is not uppercased or truncated.
- Set or query analog channel scale and offset with `:CHANnel<n>:SCALe` and
  `:CHANnel<n>:OFFSet`.
- Set or query analog channel coupling, probe ratio, and bandwidth limit with
  `:CHANnel<n>:COUPling`, `:CHANnel<n>:PROBe`, and
  `:CHANnel<n>:BWLimit`.
- Set or query analog channel impedance, invert, full-scale range, units,
  vernier, and probe skew with `:CHANnel<n>:IMPedance`,
  `:CHANnel<n>:INVert`, `:CHANnel<n>:RANGe`, `:CHANnel<n>:UNITs`,
  `:CHANnel<n>:VERNier`, and `:CHANnel<n>:PROBe:SKEW`.
- Set or query horizontal timebase scale, position, and reference with
  `:TIMebase:SCALe`, `:TIMebase:POSition`, and `:TIMebase:REFerence`.
- Configure or query analog edge trigger source, level, and slope with
  `:TRIGger:MODE EDGE` and `:TRIGger:EDGE:*`.
- Configure or query Edge Trigger coupling and reject-filter settings with
  `:TRIGger:EDGE:COUPling` and `:TRIGger:EDGE:REJect`.
- Configure or query common trigger sweep, noise reject, and high-frequency
  reject settings with `:TRIGger:SWEep`, `:TRIGger:NREJect`, and
  `:TRIGger:HFReject`.
- Configure or query analog-channel pulse-width trigger settings with
  `:TRIGger:MODE GLITch` and `:TRIGger:GLITch:*`.
- Configure or query analog-channel runt trigger settings with
  `:TRIGger:MODE RUNT`, `:TRIGger:RUNT:*`, and shared
  `:TRIGger:LEVel:LOW/HIGH` threshold commands.
- Configure or query analog-channel transition trigger settings with
  `:TRIGger:MODE TRANsition`, `:TRIGger:TRANsition:*`, and shared
  `:TRIGger:LEVel:LOW/HIGH` threshold commands.
- Configure or query DSO analog-channel Edge Then Edge / Delay trigger
  settings with `:TRIGger:MODE DELay` and `:TRIGger:DELay:*`.
- Configure or query DSO analog-channel setup-hold trigger settings with
  `:TRIGger:MODE SHOLd` and `:TRIGger:SHOLd:*`.
- Configure or query DSO analog-channel Nth Edge Burst trigger settings with
  `:TRIGger:MODE EBURst`, `:TRIGger:EBURst:*`, and optional source-qualified
  `:TRIGger:EDGE:LEVel`.
- Configure or query DSO analog-channel basic TV / video trigger settings with
  `:TRIGger:MODE TV` and `:TRIGger:TV:*`.
- Configure or query DSO analog ASCII pattern trigger settings with
  `:TRIGger:MODE PATTern`, `:TRIGger:PATTern:FORMat ASCii`,
  `:TRIGger:PATTern "<pattern>"`, and
  `:TRIGger:PATTern:QUALifier ENTered`.
- Configure or query DSO analog-only OR trigger settings with
  `:TRIGger:MODE OR` and `:TRIGger:OR "<pattern>"`. Pattern width follows the
  selected registered model's analog-channel capability. The currently
  registered Keysight models are all four-channel models, with OR trigger bit
  assignment CH4, CH3, CH2, CH1.
- Enable, disable, or query display labels with `:DISPlay:LABel`; clear
  waveform display data with `:DISPlay:CLEar`; set/query display persistence,
  waveform intensity, and vector display with `:DISPlay:PERSistence`,
  `:DISPlay:INTensity:WAVeform`, and `:DISPlay:VECTors`; set, clear, or query
  display annotations with `:DISPlay:ANNotation`. 4000X annotation commands use
  indexed slots `1..10` and support `X1Position`/`Y1Position`.
- Query, hide, or configure manual cursors; set/query trigger holdoff; run
  explicit autoscale; save/recall setup slots or `.scp` files; and configure
  FFT math functions.
- Query read-only Vpp, frequency, period, display average voltage, display
  DC RMS voltage, minimum, maximum, rise time, fall time, amplitude, top, base,
  overshoot, preshoot, positive width, negative width, duty cycle, negative
  duty cycle, area (3000X/4000X), edge count, pulse count, parameterized time,
  phase, and safe 4000X delay measurements with explicit invalid-sentinel
  handling.
- Dump the currently displayed front-panel measurement results without
  clearing, installing, or reconfiguring measurements with `measure-results`
  on 3000X and 4000X.
- Install one supported simple measurement on the front panel with
  `measure-install`; this does not clear existing measurements or query a
  measurement value.
- Rebuild front-panel quick measurements and query measurement statistics with
  `measure-stats` on 3000X and 4000X.
- Control common measurement subsystem state with `measure-clear`,
  `measure-show`, `measure-source`, and `measure-window`. Open the
  instrument Measurement interface with `measure-menu`.
- Save, display, label, clear, or query reference waveform slots 1 and 2 with
  `reference-save`, `reference-display`, `reference-label`,
  `reference-clear`, and `reference-query`.
- Enable, disable, or query basic waveform search state; select a guarded
  search mode; query the current search event count; and select search events with `search-state`,
  `search-mode`, `search-count`, and `search-event`.
- Configure/query common instrument-side SAVE settings and start image or
  waveform saves with the instrument-side save commands. These commands make the
  oscilloscope write to its own current save directory or storage device; they
  do not create host-side files.
- Query or configure the option-dependent built-in DEMO subsystem with
  `demo-query`, `demo-output`, `demo-function`, and `demo-phase`.
- Query or configure waveform generator output, function, frequency, amplitude,
  offset, and load with the `wgen-*` commands.
- Show Serial bus status and configure or show basic UART, I2C, SPI, and CAN
  serial decode settings with `serial-status`, `serial-uart-set`,
  `serial-uart-show`, `serial-i2c-set`, `serial-i2c-show`, `serial-spi-set`,
  `serial-spi-show`, `serial-can-set`, and `serial-can-show`.
- Collect read-only diagnostic snapshots with `doctor`.
- Query multi-channel and optional pair measurement sweeps with
  continue-and-summarize failure handling.
- Log a finite batch of read-only measurements with `measure-log`, writing a
  CSV, `manifest.json`, and `scpi.log` into one run directory by default.
- Query one read-only measurement until a finite numeric condition matches or
  fails with timeout through `measure-until`.
- Capture and analyze waveforms in RAM through `capture-until`, saving only
  exact matching acquisitions and preserving all selected channels on a match.
- Run finite `capture-monitor` sessions with bounded per-channel waveform
  retention and all-session running metrics.
- Use `--no-save` with `capture-monitor`, `measure-log`, `measure-until`,
  `triggered-measure-loop`, or `sequence` to skip their host-side result
  files while retaining a compact structured result. Saving remains enabled by
  default. Standalone `capture` remains artifact-producing and has no
  `--no-save` option.
- Run strict finite Generic Sequence v1 JSON documents with `sequence`, using
  the same Core validation and execution used by the WebUI, with deterministic
  capture/screenshot artifacts.
- Run capture-safe hardware smoke checks that write a report directory with
  JSON, SCPI log, waveform CSV, metadata, and screenshot artifacts.
- Capture one or more analog channel waveforms in BYTE or WORD format and
  export CSV plus JSON metadata, with optional PNG plot output, an optional
  default timestamped CSV path under `data`, and optional explicit triggered
  capture via `capture --wait-trigger`.
- Run the Periodic Capture product workflow through `capture-batch`, writing
  per-capture CSV and metadata files, `manifest.json`, and `scpi.log` into one
  run directory.
- Run Triggered Capture Series through `triggered-capture-series`, waiting for
  each natural trigger before writing waveform artifacts into one run directory.
- Capture finite segmented waveforms from one analog channel with
  `segmented-capture`, writing one CSV per exported segment plus a shared
  `manifest.json` and `scpi.log`.
- Capture the current oscilloscope screen as a PNG, BMP, or BMP8bit image,
  with an optional default timestamped output path under `data`.
- Provide hardware-free tests through `FakeBackend`.
- Force one trigger event explicitly with `force-trigger` / `:TRIGger:FORCe`,
  without changing the standalone `single` or default `capture` behavior.

The package does not send `*RST`, does not change VISA timeout defaults, and
does not perform return-to-local behavior. State-changing commands are exposed
only through explicit CLI commands; `doctor`, `smoke`, and `acquisition-check`
do not call the new cursor, holdoff, autoscale, setup, statistics, or FFT paths.

No acquisition run-state query is currently exposed. `:RSTate?` is not used by
the CLI.

## Development

From PowerShell, change into the project directory, create or reuse the local
virtual environment, install the package with development dependencies, then
run the default hardware-free tests:

```powershell
cd path\to\scopes-tool
```

```powershell
uv venv .venv
```

```powershell
uv sync --all-extras --link-mode=copy
```

This repository uses a committed `uv.lock` for dependency synchronization. It
is not configured as a `uv` workspace. For CI or strict local checks, use:

```powershell
uv sync --all-extras --locked --link-mode=copy
```

Run the hardware-free test suite from the root directory:

```powershell
New-Item -ItemType Directory -Force .tmp_tests | Out-Null
.\.venv\Scripts\python.exe -m pytest -q --basetemp .tmp_tests\full
```

This runs the repository hardware-free tests, including `tests/core`,
`tests/cli`, `tests/webui`, and `tests/tooling`. Use a repository-local pytest temporary directory to avoid
Windows shared-temp permission conflicts; remove it after a successful run.
Additional pytest arguments can be passed directly to pytest.

Without `--visa-library`, or with a blank or `system_visa` selector, Core explicitly requests
`pyvisa.ResourceManager("@ivi")` and verifies the loaded library is an IVI backend.

- A missing or failed IVI runtime fails closed; `PYVISA_LIBRARY=@py` cannot change this selection.
- Other explicit `--visa-library` selectors pass unchanged to PyVISA, so `@py` is recognized as the
  `pyvisa_py` identity, `@bt` as `pyvisa_bt`, and other non-empty selectors as `custom_visa`.

Workers accept `--visa-library` at startup, including `--visa-library @py`.
The selected backend is fixed for all jobs, including Serial Trigger jobs;
requests cannot override it. Omitting it retains System VISA. Worker Live
identity checks and Core Product Support Policy apply unchanged. Ready and
Status do not add a backend field.

Ordinary installations and Windows packages include `pyvisa-py` and its LAN discovery dependencies (see
[installation prerequisites](../../README.md#install)).

- Product Live requires an explicitly approved detected model, transport, and backend combination.
- System VISA supports the listed USB/TCPIP connections; `@py` is Product-open only for DSOX4024A,
  DSOX4034A, and TBS2074 over TCPIP/LAN.
- Other `@py` connections, `@bt`, and custom VISA selectors (including explicit `@ivi`) are not
  Product-open.
- The default or `system_visa` selector uses the verified IVI runtime.

The `list-resources` and `identify` diagnostics can use an installed selected backend without implying
Product authorization.

- All Product operations check the requested transport before opening VISA and use actual `*IDN?`
  identity before business SCPI.
- Model capabilities and available instrument options remain separately enforced.
- See [Supported Models](../core/supported-models.md) for the exact supported paths.

Contributor hardware validation uses the hidden `--validation-allow-pending-live-support` CLI switch; the
maintained `scripts/live-*.ps1` wrappers pass it when `-Backend "@py"` is selected.

- The switch admits only exact model, transport, and backend combinations that Core already supports for
  normal operation or explicitly registers for validation. It is not restricted to `@py`.
- System VISA retains its existing supported connections, with no additional validation-only pairs; `@bt`
  and custom backends have no registered validation connections.
- The validation-only `@py` USB targets are `keysight-dsox4024a`, `keysight-dsox4034a`, and
  `tektronix-tbs2074`; they remain closed to normal operation.
- All other connections remain subject to the published connection matrix in
  [Supported Models](../core/supported-models.md).

Core rejects unregistered backend/transport combinations before VISA opens, then checks the actual
`*IDN?` model before instrument operations.

- `--model` cannot override detected identity.
- Existing capability, installed-option, instrument-status, safety, and cleanup checks remain in force.
  The switch does not grant access to unsupported operations. Worker and WebUI requests cannot select
  contributor validation.
- Validation results do not change formal support; review and explicit approval are required as described
  in the [Core README](../core/README.md).
- Direct Python calls to `Oscilloscope.open()` are not Product policy-gated.

## Agent-safe Automation

Instrument commands that accept a connection generally also accept `--json`,
`--simulate`, `--dry-run`, and `--model`; availability still depends on the
command. The Worker lifecycle commands (`worker`, `status`, `stop`,
`wait-ready`, `send-command`) and the offline utilities (`user-guide`,
`manifest`, `capabilities`, `hardware-report`, `list-resources`) have their
own option sets instead: for example, `worker` takes no `--json` or
`--dry-run`, and `status`/`stop`/`wait-ready`/`send-command` take no
`--simulate` or `--model`. See [Worker lifecycle](#worker-lifecycle).

Where `--model` is accepted for dry-run or simulation planning, it defaults
to `keysight-dsox4024a` when omitted. That default only selects the planning
profile; it never overrides a detected Live identity.

- Use `--dry-run` to validate arguments and inspect generated SCPI without opening VISA or writing files;
  add `--json` when automation needs the machine-readable payload.
- Use `--simulate --json` to run against the deterministic hardware-free simulator; capture workflows
  write fake output files for offline validation. JSON payloads include `schema_version: 2` and
  `timestamp_utc`.

Simulator commands also accept presets, JSON scenarios, repeated signal
overrides, and error injection options, but only with `--simulate`.

```text
--simulate-preset noisy-sine
--simulate-scenario path\to\scenario.json
--simulate-signal CH:shape:frequency_hz:vpp_v:offset_v:phase_deg[:noise_rms_v]
--simulate-system-error -113
--simulate-binary-transfer-failure
--simulate-invalid-measurement CH2
--simulate-display-off CH1
```

`CH` may be `CH1` or `1`.

- Supported shapes are `sine`, `square`, `ramp`, `dc`, and `noise`.
- Built-in presets are `noisy-sine`, `square-with-offset`, `phase-shifted-pair`, `dc-invalid-frequency`,
  and `trigger-misaligned`.
- Simulator configuration layers are applied in this order: built-in defaults, `--simulate-preset`,
  `--simulate-scenario`, then explicit CLI overrides such as `--simulate-signal` and error injection
  options. Scenario files are JSON only.

Agents should only access real hardware after explicit user approval. For a
one-shot command, an explicit `--resource <RESOURCE>` or
`SCOPES_TOOL_RESOURCE` opts in to that single live instrument. Live workers
still require `--live --resource <RESOURCE>`. SCPI debug logs from `--log-scpi` are written to stderr
and must not be parsed as JSON.

For dry-run and simulator modes, `--model` is the planning canonical physical model ID.

- Simulator IDN fields and capabilities come from that registry entry.
- One-shot live execution derives physical identity and capabilities from the actual `*IDN?`; its
  `--model` value does not replace the detected identity.
- For live workers, `--model` is an expected canonical physical model ID and a mismatch fails before
  command-specific SCPI.

```powershell
.\.venv\Scripts\scopes-tool.exe identify --dry-run --json
.\.venv\Scripts\scopes-tool.exe identify --simulate --json
.\.venv\Scripts\scopes-tool.exe acquisition-points --query --dry-run --json --model keysight-dsox4024a
.\.venv\Scripts\scopes-tool.exe acquisition-points --query --simulate --json --model keysight-dsox4024a
.\.venv\Scripts\scopes-tool.exe record-length --query --simulate --json --model keysight-dsox4024a
.\.venv\Scripts\scopes-tool.exe capture --simulate --json --simulate-preset phase-shifted-pair --channel 1 --channel 2 --csv .tmp_tests\preset.csv
.\.venv\Scripts\scopes-tool.exe measure --simulate --json --simulate-scenario path\to\scenario.json --channel 1 --item frequency
.\.venv\Scripts\scopes-tool.exe measure --simulate --json --simulate-signal CH1:square:1000:1.0:0:0:0.02 --channel 1 --item vpp
.\.venv\Scripts\scopes-tool.exe capture --simulate --json --simulate-binary-transfer-failure --channel 1 --csv .tmp_tests\failure.csv
.\.venv\Scripts\scopes-tool.exe capture-batch --simulate --json --channel 1 --count 2 --output-dir .tmp_tests\sim_batch
.\.venv\Scripts\scopes-tool.exe measure-log --simulate --json --channel 1 --items vpp,frequency --count 2 --output-dir .tmp_tests\sim_measure_log
.\.venv\Scripts\scopes-tool.exe measure-log --simulate --json --channel 1 --items vpp --count 2 --no-save
```

Automation and orchestrator contracts live under `docs/contracts/`; start with
`docs/contracts/scopes-worker-contract.md`,
`docs/contracts/common-cli-jsonl-contract.md`,
`docs/contracts/scopes-cli-jsonl-contract.md`, and
`docs/contracts/scopes-orchestrator-workflows.md`. Keep dry-run or simulated
checks in front of live instrument access, and use an explicit operator-selected
resource for live commands.

## Commands

This section is not an exhaustive option reference. Run
`scopes-tool --help` for the full command list and
`scopes-tool <command> --help` for one command's complete options, accepted
values, and defaults; the legal-value lists below summarize the common
choices and point back to `--help` for the full set.

| Area | Commands |
| --- | --- |
| Offline utilities | `user-guide`, `manifest`, `capabilities`, `hardware-report` |
| [Worker lifecycle](#worker-lifecycle) | `worker`, `wait-ready`, `send-command`, `status`, `stop` |
| Discovery and system | `list-resources`, `identify`, `check-error`, `system-*`, `cleanup` |
| [Acquisition control](#acquisition-control) | `run`, `stop-acquisition`, `single`, `single-wait`, `force-trigger`, `acquisition`, `sample-rate`, `acquisition-points`, `record-length`, `segmented-*`, `acquisition-check` |
| [Analog channels and labels](#analog-channels-and-labels) | `channel-*` |
| [Display and annotation](#display-and-annotation) | `display-*`, `annotation` |
| [Timebase](#timebase) | `timebase-*` |
| [Trigger](#trigger) | `trigger-*`, `external-trigger-*` |
| [Front-panel measurements](#front-panel-measurements) | `measure-clear`, `measure-menu`, `measure-install`, `measure-show`, `measure-source`, `measure-window` |
| [DVM, DEMO, and WGEN](#dvm-demo-and-wgen) | `dvm-*`, `demo-*`, `wgen-*` |
| [Serial buses](#serial-buses) | `serial-*` |
| [Reference waveforms and search](#reference-waveforms-and-search) | `reference-*`, `search-*`, `serial-search-*` |
| [Instrument-side saves](#instrument-side-saves) | `save-*` |
| [Measurement queries](#measurement-queries) | `measure`, `measure-results`, `doctor`, `measure-sweep` |
| [Measurement and capture workflows](#measurement-and-capture-workflows) | `measure-log`, `measure-until`, `capture-until`, `capture-monitor`, `triggered-*` |
| [Generic Sequence](#generic-sequence) | `sequence` |
| [Smoke check and waveform capture](#smoke-check-and-waveform-capture) | `smoke`, `capture`, `capture-batch` |
| [Additional controls](#additional-controls) | `cursor`, `trigger-holdoff`, `measure-stats`, `autoscale`, `setup-*`, `fft`, `math-*` |
| [Screenshots](#screenshots) | `screenshot` |

### Exit codes

| Code | Meaning |
| --- | --- |
| `0` | Success. For `send-command`, this means the Worker accepted (queued) the job or control, not that the job finished. |
| `1` | One-shot command failure: instrument, validation, file, workflow, or stdout delivery errors. An unknown or unregistered `--model` on an ordinary instrument command also returns `1`. `user-guide` Help/browser failures return `1`. |
| `2` | Parser usage errors (unknown option, missing required argument, invalid choice). `capabilities` with a blank, unknown, or unregistered `--model` returns `2`, unlike ordinary commands. Worker client validation failures (for example invalid `--arguments-json`) also return `2`. |
| `3` | Worker client runtime, connection, timeout, or admission failures, including when no Worker is listening at `--host`/`--port`. One-shot JSON identity mismatch also returns `3`. |
| `130` | Interrupted or cancelled finite workflow or Worker (for example `Ctrl+C` during `measure-log` or `capture-monitor`). |

Open the bundled offline CLI operator guide without VISA or a server:

```powershell
scopes-tool user-guide
scopes-tool user-guide --lang en
scopes-tool user-guide --lang zh-TW
```

English is the default. The system browser opens local HTML. Missing Help or
browser failure writes an error to stderr and returns `1`; parser usage errors
return `2`. This utility does not accept machine-output or instrument options.


Print static tool identity and Worker protocol compatibility without touching
hardware:

```powershell
.\.venv\Scripts\scopes-tool.exe manifest --json
```

`manifest` is fully offline: it creates no VISA ResourceManager, performs no
resource discovery, opens no instrument connection, starts no Worker or HTTP
server, and writes no files. With `--json`, stdout carries exactly one
machine-readable object reporting `tool_id`, `tool_version`, and the supported
Worker protocol (`schema_versions` with `compatibility_policy`), so an
orchestrator can identify this executable before any runtime session.

Print registered model capability data from Core without touching hardware:

```powershell
.\.venv\Scripts\scopes-tool.exe capabilities --json
.\.venv\Scripts\scopes-tool.exe capabilities --model keysight-dsox2004a --json
```

`capabilities` is also offline.

- It reads only the existing Core canonical model registry and reports canonical model identity plus the
  model's capability profile; it never detects live identity.
- Without `--model`, it follows the existing CLI planning-model default (`keysight-dsox4024a`).
- Unknown, unregistered, or ambiguous model IDs fail closed with usage exit code `2` instead of falling
  back to another model.
- See [Scopes CLI JSONL Contract](../contracts/scopes-cli-jsonl-contract.md) for the exact payload
  shapes.

Render one or more saved hardware report JSON files as a Markdown summary:

```powershell
.\.venv\Scripts\scopes-tool.exe hardware-report data\hardware_smoke\2026-01-01-00-00-00\report.json
.\.venv\Scripts\scopes-tool.exe hardware-report data\hardware_acquisition\2026-01-01-00-00-00\report.json data\hardware_smoke\2026-01-01-00-00-00\report.json
```

`hardware-report` is offline and text-only: it takes one or more report JSON
paths produced by `smoke` or `acquisition-check`, prints one Markdown summary
per file (type, status, model, firmware, resource, backend, commands, output
files, result, and errors), and accepts no `--json`, `--simulate`,
`--dry-run`, `--model`, or `--resource` options. A missing, unreadable, or
non-object JSON report returns `1`. The summary repeats the resource recorded
in the report, so remove private resources before sharing it.

<a id="worker-lifecycle"></a>

### Worker lifecycle

Start a Worker in one terminal. Exactly one of `--simulate` or `--live` is
required:

```powershell
.\.venv\Scripts\scopes-tool.exe worker --host 127.0.0.1 --port 8765 --simulate --model keysight-dsox4024a --queue-max 32 --format jsonl
.\.venv\Scripts\scopes-tool.exe worker --host 127.0.0.1 --port 8765 --live --resource "$env:SCOPES_TOOL_RESOURCE" --model keysight-dsox4024a --format jsonl
```

- `--host` defaults to `127.0.0.1` and `--port` defaults to `8765`.
- `--model` defaults to `keysight-dsox4024a`. In simulation it selects the
  simulator profile; for a Live Worker it is the expected canonical model ID
  and a mismatch fails before command-specific SCPI.
- A Live Worker requires both `--live` and an explicit
  `--resource <RESOURCE>`; mode, model, resource, and `--visa-library` are
  fixed at startup.
- `--queue-max` defaults to `32` and bounds the queued-job count.
- `--format` is `jsonl` (default) or `text` for the Worker's own stdout
  events. `--streaming` additionally enables the deferred Measure Stream
  described in the Worker contract.

In another terminal, wait for readiness, enqueue work, inspect status, and
stop the Worker:

```powershell
.\.venv\Scripts\scopes-tool.exe wait-ready --host 127.0.0.1 --port 8765 --timeout-ms 10000 --json
.\.venv\Scripts\scopes-tool.exe send-command --host 127.0.0.1 --port 8765 --command identify --arguments-json "{}" --job-id example-1 --timeout-ms 5000 --json
.\.venv\Scripts\scopes-tool.exe status --host 127.0.0.1 --port 8765 --timeout-ms 5000 --json
.\.venv\Scripts\scopes-tool.exe stop --host 127.0.0.1 --port 8765 --timeout-ms 5000 --json
```

- `status`, `stop`, and `wait-ready` require `--port`; `--host` defaults to
  `127.0.0.1`. Their `--timeout-ms` defaults are `5000` (`status`), `5000`
  (`stop`), and `10000` (`wait-ready`). `wait-ready` polls `/status` until
  the Worker reports `running` or the timeout expires.
- `send-command` requires `--port` and `--command <WORKER_COMMAND>`.
  `--arguments-json` defaults to `"{}"` and must decode to a JSON object;
  `--job-id` is an optional caller correlation ID; `--timeout-ms` defaults to
  `5000`. `--format text|json` and `--json` select the client output format
  on all four client commands.
- `send-command --dry-run` validates and prints the request that would be
  sent without contacting a Worker:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command identify --arguments-json "{}" --job-id example-1 --dry-run --json
```

- Acceptance is not completion: observe the Worker's `job_finished` event or
  the terminal `last_job` in `status`.
- If no Worker is listening at the given `--host`/`--port`, `status`,
  `stop`, `wait-ready`, and `send-command` return exit code `3`. Stopping an
  already-stopped Worker is therefore also exit `3` (connection refused);
  there is no `already-stopped` acknowledgement or success result.

List VISA resource strings reported by the selected backend:

```powershell
.\.venv\Scripts\scopes-tool.exe list-resources
```

This is passive discovery only: a resource string can appear here even when the
instrument is not currently reachable. Plain `list-resources` does not open
the listed resources or send SCPI.

List only resources that can be opened and queried with `*IDN?`:

```powershell
.\.venv\Scripts\scopes-tool.exe list-resources --live-only
```

This opens each listed resource and sends `*IDN?`. Resources that cannot be
opened or do not respond to `*IDN?` are omitted. Add `--log-scpi` to show the
verification query for each live check.

ASRL/RS-232 live checks use a bounded best-effort discovery path with a 1000 ms open/query timeout so a
stale serial port does not prevent later USB or TCPIP resources from being checked.

- This compatibility check is only for live discovery and does not mean the Scope runtime supports full
  RS-232 acquisition or control workflows.
- These 1000 ms timeouts apply to per-resource verification, not to the underlying
  `ResourceManager.list_resources()` enumeration.
- If the VISA backend itself fails to enumerate, the entire listing reports an error; there is no
  guaranteed fallback scan.
- Hardware mixed-transport behavior still depends on the installed VISA runtime and drivers.

For ASRL live discovery only, serial termination can be set when needed for a
specific adapter or instrument:

```powershell
.\.venv\Scripts\scopes-tool.exe list-resources --live-only --serial-read-termination CRLF --serial-write-termination NONE
```

Supported values are `CRLF`, `LF`, `CR`, and `NONE`. Omitted options leave the
PyVISA session attributes unchanged; explicit `NONE` sets the corresponding
termination attribute to `None`.

Set the operator-selected live resource once in the current PowerShell session:

```powershell
$env:SCOPES_TOOL_RESOURCE = "USB0::...::INSTR"
```

The remaining live examples assume this environment variable is set. Replace
the placeholder with the resource string selected by the operator.

Verify that one resource can be opened and queried with `*IDN?`:

```powershell
.\.venv\Scripts\scopes-tool.exe identify --resource "$env:SCOPES_TOOL_RESOURCE"
```

Add `--log-scpi` to print the SCPI command log for manual hardware checks:

```powershell
.\.venv\Scripts\scopes-tool.exe identify --resource "$env:SCOPES_TOOL_RESOURCE" --log-scpi
```

Read one system error queue entry:

```powershell
.\.venv\Scripts\scopes-tool.exe check-error --resource "$env:SCOPES_TOOL_RESOURCE" --log-scpi
```

Drain the system error queue until no error is reported or the read limit is
hit:

```powershell
.\.venv\Scripts\scopes-tool.exe check-error --resource "$env:SCOPES_TOOL_RESOURCE" --all --max-reads 30 --log-scpi
.\.venv\Scripts\scopes-tool.exe check-error --all --max-reads 30 --simulate --json
```

`--max-reads` bounds `--all` draining and defaults to `30`; it must be a
positive integer. Without `--all`, one entry is read.

Use the low-risk system and status commands in dry-run or simulation:

```powershell
.\.venv\Scripts\scopes-tool.exe system-clear-status --dry-run --json
.\.venv\Scripts\scopes-tool.exe system-opc --query --simulate --json
.\.venv\Scripts\scopes-tool.exe system-status-byte --query --simulate --json
.\.venv\Scripts\scopes-tool.exe system-standard-event --query --simulate --json
.\.venv\Scripts\scopes-tool.exe system-operation-status --query --simulate --json
.\.venv\Scripts\scopes-tool.exe system-options --query --simulate --json
```

`system-clear-status` sends `*CLS` and takes no command-specific arguments.

- The other five commands are query-only and require explicit `--query`. They send `*OPC?`, `*STB?`,
  `*ESR?`, `:OPERegister:CONDition?`, and `*OPT?`, respectively.
- Register results preserve `raw`, return an integer `value`, and list set bit indexes from low to high.
- Options preserve `raw` and return trimmed comma-separated tokens; a `0` response remains `raw: "0"`
  with an `options` entry of `"0"`.

`system-standard-event` is a destructive event-register read: `*ESR?` clears the events it returns
according to SCPI behavior.

- `system-operation-status` uses `:OPERegister:CONDition?`; `:RSTate?` remains intentionally unsupported.
- Use `check-error` to read or drain `:SYSTem:ERRor?`; these commands do not replace that command.
- The CLI keeps its normal one-entry system-error post-check after each command.

These commands use the shared Core, CLI, simulator, and Worker paths and add no
WebUI runtime behavior.

### Safe Cleanup Profiles

`cleanup` removes common automation leftovers without performing a full instrument reset.

- The default `minimal` profile clears status and transient display data, waits with `*OPC?`, and
  performs one final error check.
- The `safe` profile also turns off DVM, search, and Demo output and clears the supported primary
  annotation.
- Unsupported steps are skipped and reported; WGEN cleanup is intentionally reported as
  `wgen_not_implemented`.

```powershell
.\.venv\Scripts\scopes-tool.exe cleanup --profile minimal --dry-run --json
.\.venv\Scripts\scopes-tool.exe cleanup --profile safe --simulate --json
```

Cleanup never sends `*RST`, `:SYSTem:PRESet`, or autoscale, and it does not
reset channels, timebase, or trigger configuration. Worker `/command` accepts
the same command and optional `profile` argument through the existing CLI
routing.

<a id="acquisition-control"></a>

### Acquisition control

Send basic acquisition control commands:

```powershell
.\.venv\Scripts\scopes-tool.exe stop-acquisition --resource "$env:SCOPES_TOOL_RESOURCE" --log-scpi
.\.venv\Scripts\scopes-tool.exe run --resource "$env:SCOPES_TOOL_RESOURCE" --log-scpi
.\.venv\Scripts\scopes-tool.exe single --resource "$env:SCOPES_TOOL_RESOURCE" --log-scpi
```

The library methods `stop()`, `run()`, and `single()` each send only one SCPI
command. The CLI control commands additionally perform a transparent post-check
by querying one `:SYSTem:ERRor?` entry and printing the result. The
`:SYSTem:ERRor?` query removes the returned entry from the instrument error queue.

Start one single acquisition and wait for trigger completion:

```powershell
.\.venv\Scripts\scopes-tool.exe single-wait --resource "$env:SCOPES_TOOL_RESOURCE"
.\.venv\Scripts\scopes-tool.exe single-wait --simulate --json
.\.venv\Scripts\scopes-tool.exe single-wait --dry-run --json --force-trigger-on-timeout
```

`single-wait` sends `:SINGle` and uses the existing finite Operation Condition trigger wait.

- The defaults are a 5000 ms timeout, 100 ms polling interval, and force-on-timeout disabled.
- `--trigger-timeout-ms` and `--trigger-poll-interval-ms` must be positive, and the poll interval cannot
  exceed the timeout.
- `--force-trigger-on-timeout` uses the existing conditional `:TRIGger:FORCe` timeout path.
- The structured response uses the existing trigger-wait result fields and creates no waveform,
  measurement, or artifact output.

Force one trigger event explicitly:

```powershell
.\.venv\Scripts\scopes-tool.exe force-trigger --resource "$env:SCOPES_TOOL_RESOURCE" --log-scpi
.\.venv\Scripts\scopes-tool.exe force-trigger --dry-run --json
.\.venv\Scripts\scopes-tool.exe force-trigger --simulate --json --log-scpi
```

`force-trigger` is an explicit state-changing one-shot action.

- It first queries `*IDN?`, then sends `:TRIGger:FORCe`, then performs one `:SYSTem:ERRor?` post-check.
- It does not arm a single acquisition, does not wait for trigger or acquisition completion, does not
  capture waveform data, and does not change timebase, acquisition points, record length, acquisition
  mode, sample-rate mode, waveform points, waveform format, display state, VISA timeout, trigger source,
  trigger level, trigger slope, trigger sweep, or return-to-local behavior.
- `force-trigger` must not be combined with `capture`, `measure`, `doctor`, `smoke`, `acquisition-check`,
  `single`, `run`, `stop-acquisition`, `autoscale`, `setup-save`, or `setup-recall`.
- Worker `/command` support is available only through the explicit `force-trigger` command with
  `arguments: {}`.
- Triggered capture integration is available only through explicit `capture --wait-trigger` options; the
  standalone `force-trigger` command remains unchanged.

The long trigger force form is used for DSO-X 4000X firmware 07.20
compatibility.

Worker usage:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command force-trigger --arguments-json "{}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command single-wait --arguments-json '{"trigger_timeout_ms":5000,"trigger_poll_interval_ms":100,"force_trigger_on_timeout":false}' --json
```

Configure or query acquisition type and average count:

```powershell
.\.venv\Scripts\scopes-tool.exe acquisition --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
.\.venv\Scripts\scopes-tool.exe acquisition --resource "$env:SCOPES_TOOL_RESOURCE" --type normal --log-scpi
.\.venv\Scripts\scopes-tool.exe acquisition --resource "$env:SCOPES_TOOL_RESOURCE" --type average --count 16 --log-scpi
.\.venv\Scripts\scopes-tool.exe acquisition --resource "$env:SCOPES_TOOL_RESOURCE" --type high_resolution --log-scpi
.\.venv\Scripts\scopes-tool.exe acquisition --resource "$env:SCOPES_TOOL_RESOURCE" --type peak --log-scpi
```

The `acquisition` command first queries `*IDN?`, then sends only the requested `:ACQuire:TYPE` and
optional `:ACQuire:COUNt` commands before one `:SYSTem:ERRor?` post-check.

- `--query` reads back both acquisition type and average count.
- `--count` is only valid with average acquisition mode and must be between 2 and 65536; it is validated
  before opening connections or performing state-changing SCPI writes so an invalid count fails fast
  without modifying the acquisition type.
- Type aliases include `norm`, `aver`, `avg`, `high-resolution`, `hresolution`, `hres`, `peak_detect`,
  and `peak-detect`. This command does not change timeout defaults, trigger wait strategy, acquisition
  mode, run/stop state, or return-to-local behavior.

Query the current analog acquisition sample rate:

```powershell
.\.venv\Scripts\scopes-tool.exe sample-rate --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
```

Query the maximum analog acquisition sample rate:

```powershell
.\.venv\Scripts\scopes-tool.exe sample-rate --resource "$env:SCOPES_TOOL_RESOURCE" --query --maximum --log-scpi
```

The `sample-rate` command is query-only and requires `--query`.

- It first queries `*IDN?`, then sends `:ACQuire:SRATe?` for the current sample rate or
  `:ACQuire:SRATe? MAXimum` when `--maximum` is supplied, and performs one `:SYSTem:ERRor?` post-check.
- The response is parsed as an NR3 number and reported in Hz together with the raw readback.
- Maximum queries report `query_kind: "maximum"` and `maximum_sample_rate_hz` in JSON.
- This command does not change timebase, acquisition points, record length, acquisition mode, sample-rate
  auto/manual mode, waveform points, trigger settings, VISA timeout, or return-to-local behavior.
- The short query forms are used for DSO-X 4000X firmware 07.20 compatibility.

Worker usage requires the same query-only intent:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command sample-rate --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command sample-rate --arguments-json "{\"query\":true,\"maximum\":true}" --json
```

Query the current analog acquisition points:

```powershell
.\.venv\Scripts\scopes-tool.exe acquisition-points --query --resource "$env:SCOPES_TOOL_RESOURCE" --log-scpi
```

The `acquisition-points` command is query-only and requires `--query`.

- It first queries `*IDN?`, then sends `:ACQuire:POINts?` and performs one `:SYSTem:ERRor?` post-check.
- The response is parsed as an integer representing the current analog acquisition points, together with
  the raw readback.
- It does not configure acquisition points, record length, acquisition mode, timebase, sample-rate,
  trigger settings, waveform format, waveform points, VISA timeout, or return-to-local behavior.
- `acquisition-points --query` is separate from `capture --points`, which controls waveform transfer
  point count.

Worker usage requires the same query-only intent:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command acquisition-points --arguments-json "{\"query\":true}" --json
```

Query the current analog acquisition record length:

```powershell
.\.venv\Scripts\scopes-tool.exe record-length --query --resource "$env:SCOPES_TOOL_RESOURCE" --log-scpi
```

The `record-length` command is query-only, requires `--query`, and is available only for 4000X profiles.

- It first queries `*IDN?`, then sends `:ACQuire:RLENgth?` and performs one `:SYSTem:ERRor?` post-check.
- On 2000X and 3000X profiles the command reports unsupported before sending any record-length SCPI.
- The response is parsed as an integer representing the current analog acquisition record length,
  together with the raw readback.
- It does not configure record length, acquisition points, acquisition mode, timebase, sample-rate,
  trigger settings, waveform format, waveform points, VISA timeout, or return-to-local behavior.
- `record-length --query` is separate from `capture --points`, which controls waveform transfer point
  count.

Worker usage requires the same query-only intent:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command record-length --arguments-json "{\"query\":true}" --json
```

Query or explicitly configure segmented-memory acquisition:

```powershell
.\.venv\Scripts\scopes-tool.exe segmented-memory --query --simulate --json
.\.venv\Scripts\scopes-tool.exe segmented-memory --query --dry-run --json
.\.venv\Scripts\scopes-tool.exe segmented-memory --enable --segments 25 --simulate --json
.\.venv\Scripts\scopes-tool.exe segmented-memory --disable --dry-run --json
.\.venv\Scripts\scopes-tool.exe segmented-memory --resource "$env:SCOPES_TOOL_RESOURCE" --query --json --log-scpi
```

The `segmented-memory` command supports query, enable/count, and disable for registered Keysight 2000X,
3000X, and 4000X profiles.

- Configured and acquired counts are queried only in segmented mode, and selected index/time tag are
  queried only when acquired segments are nonzero.
- Enable sends `:ACQuire:TYPE?` first, rejects Average acquisition before any segmented write, then sends
  segmented mode and count.
- Counts are 2-250 on 2000X and 2-1000 on 3000X/4000X; the actual instrument maximum may be lower for the
  selected memory depth.
- Disable sends only `:ACQuire:MODE RTIMe` and does not reset the configured count. These commands do not
  start acquisition, capture waveform data, or export artifacts.
- Availability may depend on an SGM option or license; capability support does not claim that the option
  is installed.

Run a finite segmented capture and export each acquired segment to a host CSV:

```powershell
.\.venv\Scripts\scopes-tool.exe segmented-capture --channel 1 --segments 2 --points 1000 --format byte --timeout-ms 30000 --poll-interval-ms 100 --output-dir data\segmented_test --json --simulate
.\.venv\Scripts\scopes-tool.exe segmented-capture --channel 1 --segments 2 --dry-run --json
```

`segmented-capture` supports one analog channel, BYTE or WORD waveform transfer, finite timeout-bounded
polling, and the existing waveform decoder.

- `--timeout-ms` is the overall deadline for waiting until the requested segmented acquisition is ready
  for export, and `--poll-interval-ms` controls the interval used by the series-specific polling loop.
- Each poll uses the remaining deadline as its temporary VISA timeout.

On 2000X and 3000X, after `:SINGle`, the workflow polls
`:WAVeform:SEGMented:COUNt?` until the acquired count reaches the requested
segment count.

On 4000X, the workflow polls `:OPERegister:CONDition?` until two consecutive ready samples are observed,
then queries `:WAVeform:SEGMented:COUNt?` to verify the acquired count before export.

- Readiness requires two consecutive samples with the RUN bit clear and the remote-interface-enabled bit
  set, separated by `--poll-interval-ms`; any non-ready sample resets the streak. The WAIT TRIG bit does
  not need to clear.
- A readiness timeout does not query the acquired count or attempt partial export.

If any segmented-capture SCPI read times out, the workflow stops issuing SCPI on that session while
preserving completed CSVs, the manifest, and `scpi.log`.

- It sends one `:SINGle`, selects each ready acquired segment, queries its time tag, and writes
  `segment_0001.csv`, `segment_0002.csv`, and so on immediately after each successful waveform transfer.
- Segment CSV columns use the selected channel's `_v` or `_a` suffix.
- The directory also contains a shared `manifest.json` with schema version `2` and top-level
  `vertical_unit`, plus `scpi.log`.
- A timeout or later error returns non-zero while preserving completed CSVs and records `partial` or
  `failed` status.
- The command does not force a trigger, disable segmented mode, restore state, merge CSVs, or perform
  instrument-side save/export.
- The Common v3 Worker also exposes the same series-specific polling and read-timeout semantics through
  its strict `segmented-capture` command contract.

Worker usage accepts only these exact argument objects:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command segmented-memory --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command segmented-memory --arguments-json "{\"enable\":true,\"segments\":25}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command segmented-memory --arguments-json "{\"disable\":true}" --json
```

Run the acquisition configuration validation workflow and write a report
directory:

```powershell
.\.venv\Scripts\scopes-tool.exe acquisition-check --dry-run --json --model keysight-dsox4034a
.\.venv\Scripts\scopes-tool.exe acquisition-check --simulate --json --model keysight-dsox4034a --output-dir .tmp_tests\acquisition_check
.\.venv\Scripts\scopes-tool.exe acquisition-check --resource "$env:SCOPES_TOOL_RESOURCE" --json --log-scpi
```

- `acquisition-check` evaluates the validation sequence
  `query -> normal -> average count 16 -> query -> high_resolution -> peak ->
  final query`; capability-unsupported modes are recorded as skipped rather than
  sent to the instrument.
- It writes `report.json` and `scpi.log` under
  `data/hardware_acquisition/YYYY-MM-DD-HH-mm-ss` unless `--output-dir` is
  supplied.
- Use `--average-count N` to override the default count of 16.
- `--check-only` only queries the current acquisition configuration and
  system error, without stepping through the validation sequence:

```powershell
.\.venv\Scripts\scopes-tool.exe acquisition-check --check-only --simulate --json --output-dir .tmp_tests\acquisition_check_only
```

- The workflow intentionally leaves the instrument in `peak` acquisition mode after a
  successful run so the command sequence stays explicit and avoids a hidden
  restore write. Add `--restore-type` to restore the initial acquisition type
  after the workflow completes instead:

```powershell
.\.venv\Scripts\scopes-tool.exe acquisition-check --restore-type --dry-run --json
```

<a id="analog-channels-and-labels"></a>

### Analog channels and labels

Enable, disable, or query one analog channel display:

```powershell
.\.venv\Scripts\scopes-tool.exe channel-display --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --on --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-display --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --query --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-display --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --off --log-scpi
```

Query a compact read-only summary of all analog channels:

```powershell
.\.venv\Scripts\scopes-tool.exe channel-summary --resource "$env:SCOPES_TOOL_RESOURCE" --json --log-scpi
```

`channel-summary` aggregates common channel and probe setup from the active
model profile. It sends queries only, does not change channel state, and does
not include digital/MSO channels or extended probe inventory.

Worker `/command` accepts `channel-summary` with empty arguments and preserves
the same read-only `result.channels` shape.

The `channel-display` command first queries `*IDN?` so the channel number can be validated against the
detected model before any channel display command is sent.

- It prints the requested change or query, then performs one `:SYSTem:ERRor?` post-check.
- `--query` only reads back the current display state with `:CHANnel<n>:DISPlay?`; it should not change
  the oscilloscope screen.

Set or query one analog channel vertical scale:

```powershell
.\.venv\Scripts\scopes-tool.exe channel-scale --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --volts-per-division 0.5 --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-scale --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --query --log-scpi
```

Set or query one analog channel vertical offset:

```powershell
.\.venv\Scripts\scopes-tool.exe channel-offset --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --volts 0 --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-offset --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --query --log-scpi
```

Scale must be a positive finite number in volts per division. Offset must be a
finite number in volts. These commands first query `*IDN?` to validate the
channel number against the detected model, then perform one
`:SYSTem:ERRor?` post-check.

Set or query one analog channel input coupling:

```powershell
.\.venv\Scripts\scopes-tool.exe channel-coupling --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --coupling dc --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-coupling --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --query --log-scpi
```

Set or query one analog channel probe attenuation ratio:

```powershell
.\.venv\Scripts\scopes-tool.exe channel-probe --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --ratio 10 --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-probe --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --query --log-scpi
```

Enable, disable, or query one analog channel bandwidth limit:

```powershell
.\.venv\Scripts\scopes-tool.exe channel-bandwidth-limit --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --on --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-bandwidth-limit --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --query --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-bandwidth-limit --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --off --log-scpi
```

Channel coupling supports `ac` and `dc`. Probe ratio must be a positive finite
number. Bandwidth limit is a per-channel on/off setting. These commands first
query `*IDN?` to validate the channel number against the detected model, then
perform one `:SYSTem:ERRor?` post-check.

Set or query additional analog channel settings:

```powershell
.\.venv\Scripts\scopes-tool.exe channel-impedance --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --impedance one-meg --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-impedance --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --impedance fifty --allow-50-ohm --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-impedance --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --query --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-invert --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --on --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-invert --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --query --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-range --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --volts-full-scale 4 --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-range --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --query --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-units --resource "$env:SCOPES_TOOL_RESOURCE" --channel 4 --units amp --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-units --resource "$env:SCOPES_TOOL_RESOURCE" --channel 4 --query --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-units --resource "$env:SCOPES_TOOL_RESOURCE" --channel 4 --units volt --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-vernier --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --off --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-vernier --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --query --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-probe-skew --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --seconds 1e-9 --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-probe-skew --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --query --log-scpi
```

These commands first query `*IDN?`, validate the channel number against the detected model, send only the
requested command or query, and then perform one `:SYSTem:ERRor?` post-check.

- `channel-range --volts-full-scale` must be positive and finite.
- `channel-probe-skew --seconds` must be finite and within `-100e-9..100e-9`. Units are `volt` or `amp`;
  impedance is `one-meg` or `fifty`.
- Setting `fifty` requires `--allow-50-ohm` before any backend is opened.
- In this CLI, 50 ohm channel impedance is supported only on DSO-X 3000X and 4000X profiles.
- DSO-X 2000X channel impedance is one-meg only; even with `--allow-50-ohm`, a detected 2000X is rejected
  after `*IDN?` and before `:CHANnel<n>:IMPedance FIFTy`.

Setting `channel-units --units amp` changes the selected channel's vertical unit to amperes; use
`--query` to read it back and `--units volt` to restore voltage units.

- This setting does not turn a voltage probe into a current probe and does not perform host-side
  voltage-to-current conversion.
- Configure the probe ratio appropriate for the attached current probe.
- Unit-aware waveform captures use `_v` or `_a` CSV column suffixes for voltage and current channels,
  respectively, and report the corresponding vertical unit in capture metadata.

Worker `/command` accepts these advanced channel commands using the same option
names as JSON keys without leading dashes. For example, `channel-range` uses
`volts_full_scale`, not `volts`.

Set or query one analog channel label:

```powershell
.\.venv\Scripts\scopes-tool.exe channel-label --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --text "Input A" --log-scpi
.\.venv\Scripts\scopes-tool.exe channel-label --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --query --log-scpi
```

Channel labels accept printable ASCII text without double quotes or control
characters. The CLI validates model-specific length before sending SCPI:
2000X/3000X allow up to 10 characters, and 4000X allows up to 32. Some
instruments may normalize returned label case; JSON reports the query readback
as returned by SCPI parsing.

Enable, disable, or query front-panel label display:

```powershell
.\.venv\Scripts\scopes-tool.exe display-label --resource "$env:SCOPES_TOOL_RESOURCE" --on --log-scpi
.\.venv\Scripts\scopes-tool.exe display-label --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
```

<a id="display-and-annotation"></a>

### Display and annotation

Run common display one-shot commands:

```powershell
.\.venv\Scripts\scopes-tool.exe display-clear --resource "$env:SCOPES_TOOL_RESOURCE" --log-scpi
.\.venv\Scripts\scopes-tool.exe display-persistence --resource "$env:SCOPES_TOOL_RESOURCE" --mode minimum --log-scpi
.\.venv\Scripts\scopes-tool.exe display-persistence --resource "$env:SCOPES_TOOL_RESOURCE" --seconds 1.0 --log-scpi
.\.venv\Scripts\scopes-tool.exe display-persistence --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
.\.venv\Scripts\scopes-tool.exe display-intensity --resource "$env:SCOPES_TOOL_RESOURCE" --value 75 --log-scpi
.\.venv\Scripts\scopes-tool.exe display-intensity --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
.\.venv\Scripts\scopes-tool.exe display-vectors --resource "$env:SCOPES_TOOL_RESOURCE" --on --log-scpi
.\.venv\Scripts\scopes-tool.exe display-vectors --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
```

These commands first query `*IDN?`, then send the target display command or query, then perform one
`:SYSTem:ERRor?` post-check.

- `display-clear` clears waveform display data and resets associated measurements.
- Display persistence accepts `minimum`, `infinite`, or finite seconds from `0.1` through `60.0`.
- Waveform intensity accepts integer values from `0` through `100`.
- `display-vectors` supports query and setting ON only; setting OFF is not part of this common surface.
- `display-persistence-clear` is not supported in this common command set.

Set, clear, or query display annotations:

```powershell
.\.venv\Scripts\scopes-tool.exe annotation --resource "$env:SCOPES_TOOL_RESOURCE" --on --text "Run note" --color white --background opaque --log-scpi
.\.venv\Scripts\scopes-tool.exe annotation --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
.\.venv\Scripts\scopes-tool.exe annotation --resource "$env:SCOPES_TOOL_RESOURCE" --model keysight-dsox4024a --slot 2 --text "Run note" --x 10 --y 20 --log-scpi
```

- `annotation --query` cannot be combined with setters. Non-query annotation
  commands require at least one setter/action.
- `--clear` sends an empty annotation
  text string and cannot be combined with `--text`.
- 2000X/3000X annotation uses
  the unindexed `:DISPlay:ANNotation` commands and does not send or query X/Y
  position; JSON query results still include `x: null` and `y: null`.
- 4000X uses
  indexed `:DISPlay:ANNotation<n>` slots from 1 through 10 and validates both `--x`
  (0 through 800) and `--y` (0 through 480) before sending any `:X1Position`/`:Y1Position`
  SCPI, ensuring an invalid y parameter fails fast without writing x.
- Annotation background values are `opaque`,
  `inverted`, and `transparent`; annotation color values are `ch1`, `ch2`,
  `ch3`, `ch4`, `dig`, `math`, `ref`, `marker`, `white`, and `red`.
- Annotation text accepts printable ASCII text up to 254 characters and must not
  contain double quotes or control characters.

Annotation value forms are distinct:

- CLI input aliases: `white`, `marker`, and `transparent`.
- SCPI command tokens: `WHITE`, `MARKer`, and `OPAQ`.
- Query canonical enums: `WHITE`, `MARK`, `DIG`, `OPAQ`, and `TRAN`.

Annotation query results preserve instrument semantics using canonical SCPI
enum values. Color readback abbreviations such as `WHIT` are accepted and
normalized to stable canonical values such as `WHITE`; background readback
canonical values remain `OPAQ`, `INV`, and `TRAN`.

These one-shot commands are also accepted by the worker `/command` interface
using the same argument names as the CLI options without leading dashes.

<a id="timebase"></a>

### Timebase

Set or query the horizontal timebase scale:

```powershell
.\.venv\Scripts\scopes-tool.exe timebase-scale --resource "$env:SCOPES_TOOL_RESOURCE" --seconds-per-division 0.001 --log-scpi
.\.venv\Scripts\scopes-tool.exe timebase-scale --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
```

Set or query the horizontal timebase position:

```powershell
.\.venv\Scripts\scopes-tool.exe timebase-position --resource "$env:SCOPES_TOOL_RESOURCE" --seconds 0 --log-scpi
.\.venv\Scripts\scopes-tool.exe timebase-position --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
```

Set or query the horizontal timebase reference:

```powershell
.\.venv\Scripts\scopes-tool.exe timebase-reference --resource "$env:SCOPES_TOOL_RESOURCE" --reference center --log-scpi
.\.venv\Scripts\scopes-tool.exe timebase-reference --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
```

Timebase scale must be a positive finite number in seconds per division.

- Timebase position must be a finite number in seconds.
- On TBS2074, `timebase-position` first reads Horizontal Delay Mode and requires it to be `ON`; the
  command then uses native Delay Time seconds.
- If the mode is `OFF`, the command fails without changing the mode and does not translate the native
  percent position to seconds. The TBS2074 simulator defaults to Delay Mode `ON`.
- Real instruments must still meet this Core prerequisite; Scopes Tool does not expose or auto-enable the
  mode.

Timebase reference accepts `left`, `center`, or `right`. These commands
first query `*IDN?` to verify the connected scope model is recognized, then
perform one `:SYSTem:ERRor?` post-check.

<a id="trigger"></a>

### Trigger

Unless a command below says otherwise, Trigger configure/query commands do
not run, single, wait for a trigger, capture, autoscale, or change
acquisition state, and Worker JSON accepts only the canonical fields named
for each command: aliases, camelCase keys, unknown keys, and query/configure
mixes are rejected before enqueue, artifact creation, simulator/VISA open,
or SCPI.

#### Edge trigger

Configure or query analog edge trigger source, level, and slope with the
canonical `trigger-edge` command:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-edge --resource "$env:SCOPES_TOOL_RESOURCE" --source-channel 1 --level 0.25 --slope positive --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-edge --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-edge --dry-run --json --model keysight-dsox4024a --query
.\.venv\Scripts\scopes-tool.exe trigger-edge --simulate --json --model keysight-dsox4024a --source-channel 1 --level 0.5 --slope positive
```

The configure command sends `:TRIGger:MODE EDGE`, then sets source, level, and slope.

- Supported slopes are `positive`, `negative`, `either`, and `alternate`. Only DSO analog channel sources
  are supported. Trigger level must be a finite number in volts.
- External trigger, digital/MSO source, trigger coupling/reject, and broader trigger-tree expansion are
  not included. The old `edge-trigger` command name is not accepted.

Worker usage:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-edge --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-edge --arguments-json "{\"source_channel\":1,\"level\":0.5,\"slope\":\"positive\"}" --json
```

Worker JSON for `trigger-edge` accepts only `query`, `source_channel`,
`level`, and `slope`. Aliases and unknown fields are rejected before enqueue,
artifact creation, simulator/VISA session open, or SCPI.

Configure or query only the Edge Trigger source with the canonical
`trigger-edge-source` command:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-edge-source --dry-run --json --model keysight-dsox2004a --source-channel 1
.\.venv\Scripts\scopes-tool.exe trigger-edge-source --simulate --json --model keysight-dsox3024a --source external
.\.venv\Scripts\scopes-tool.exe trigger-edge-source --simulate --json --model keysight-dsox4024a --source line
.\.venv\Scripts\scopes-tool.exe trigger-edge-source --simulate --json --model keysight-dsox4034a --query
```

Exactly one operation is required: `--query`, `--source-channel <int>`, or `--source external|line`.

- Analog configuration maps to `:TRIGger:EDGE:SOURce CHANnel<n>`; External maps to
  `:TRIGger:EDGE:SOURce EXTernal`; AC Line maps to `:TRIGger:EDGE:SOURce LINE`; query sends
  `:TRIGger:EDGE:SOURce?`.
- The command does not send `:TRIGger:MODE EDGE` and does not change level, slope, coupling, reject,
  sweep, noise reject, HF reject, holdoff, or acquisition state.

This command is distinct from the existing `trigger-edge` command, which continues to configure analog
source, level, and slope together.

- The source-only configure surface is the documented common `CHANnel<n>`, `EXTernal`, and `LINE` values
  for target DSOX2004A, DSOX3024A, DSOX4024A, and DSOX4034A models; analog channels are checked against
  the selected model profile.
- It does not configure external level/range or WGEN, WMOD, digital/MSO sources.
- Query JSON preserves `raw_source` and normalizes only analog-channel, external, or line; `NONE`,
  WaveGen, digital, unsupported, and unknown readbacks return null normalized source fields without
  failing solely for that readback.

Worker usage accepts only canonical JSON:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-edge-source --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-edge-source --arguments-json "{\"source_channel\":1}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-edge-source --arguments-json "{\"source\":\"external\"}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-edge-source --arguments-json "{\"source\":\"line\"}" --json
```

Worker validation requires exactly one operation, lowercase `external` or
`line`, and a non-boolean integer analog channel within the selected model.
Query/configure mixes, `query: false`, aliases, camelCase keys, unknown keys,
uppercase source values, and unsupported source values are rejected before
enqueue, artifact creation, simulator/VISA session open, or SCPI.

Edge Trigger slope and analog level support adds two independent
commands. `trigger-edge-slope` accepts exactly one of `--query` or
`--slope positive|negative|either|alternate`:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-edge-slope --dry-run --json --model keysight-dsox2004a --slope positive
.\.venv\Scripts\scopes-tool.exe trigger-edge-slope --simulate --json --model keysight-dsox4034a --query
```

Its configure mappings are `positive` to `:TRIGger:EDGE:SLOPe POSitive`,
`negative` to `NEGative`, `either` to `EITHer`, and `alternate` to
`ALTernate`; query sends `:TRIGger:EDGE:SLOPe?`. Query normalizes documented
short/long readbacks (`POS`, `NEG`, `EITH`, `ALT`) while preserving
`raw_slope`; unknown values return a null normalized `slope`. It neither
queries nor changes trigger mode, and it does not redirect to TV polarity.

`trigger-edge-level` always requires `--source-channel <int>` and accepts
exactly one of `--query` or `--level-volts <number>`:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-edge-level --dry-run --json --model keysight-dsox2004a --source-channel 1 --level-volts 0.5
.\.venv\Scripts\scopes-tool.exe trigger-edge-level --simulate --json --model keysight-dsox4034a --source-channel 2 --query
```

Configure sends `:TRIGger:EDGE:LEVel <level>,CHANnel<n>` and query sends
`:TRIGger:EDGE:LEVel? CHANnel<n>`; no active-source implicit form is used.

- The named channel's stored level is addressed without switching the active source.
- Local validation checks only the selected model profile's analog channel count and a finite numeric
  level.
- The instrument enforces the dynamic level range based on current vertical range and center; this
  command makes no scale, offset, or range queries and never clamps a value.

Both commands are distinct from `trigger-edge`, which continues to configure mode, source, level, and
slope together.

- They have no aliases.
- Their canonical worker JSON forms are `{"query":true}` or `{"slope":"positive"}` for
  `trigger-edge-slope`, and `{"query":true,"source_channel":1}` or
  `{"source_channel":1,"level_volts":0.5}` for `trigger-edge-level`.
- Workers reject unknown/alias keys, aliases, query/configure mixes, uppercase or undocumented slope
  values, invalid or boolean channel values, and non-finite/non-numeric levels before enqueue, artifacts,
  simulator/VISA open, or SCPI.
- External, Line, WaveGen, WMOD, and digital/MSO levels are excluded.

#### External trigger

External Trigger range and External Edge level support provides two independent
controls. `external-trigger-range`
accepts exactly one of `--query` or `--range-volts <finite-positive-number>`:

```powershell
.\.venv\Scripts\scopes-tool.exe external-trigger-range --dry-run --json --model keysight-dsox2004a --range-volts 8.0
.\.venv\Scripts\scopes-tool.exe external-trigger-range --simulate --json --model keysight-dsox4034a --query
```

It sends only `:EXTernal:RANGe <range>` or `:EXTernal:RANGe?`; it does not query or configure
`:EXTernal:PROBe`, change Edge source/mode/level, or alter acquisition state.

- Local validation accepts any finite positive range and does not restrict input to 1.6 V or 8 V. The
  manuals document 8 V at 1:1 probe attenuation for 2000X/3000X, and 1.6 V or 8 V at 1:1 for 4000X.
- Because this command does not inspect probe attenuation, the instrument and its error queue remain
  authoritative for actual model-, firmware-, probe-, and hardware-valid range selection.
- The simulator enforces only finite-positive input and does not emulate every model/probe-dependent
  range rejection.

`trigger-edge-external-level` accepts exactly one of `--query` or
`--level-volts <finite-number>`:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-edge-external-level --dry-run --json --model keysight-dsox2004a --level-volts 0.5
.\.venv\Scripts\scopes-tool.exe trigger-edge-external-level --simulate --json --model keysight-dsox4034a --query
```

It always sends `:TRIGger:EDGE:LEVel <level>,EXTernal` or `:TRIGger:EDGE:LEVel? EXTernal`; it never uses
active-source implicit level SCPI, changes Edge source or mode, or queries/changes External range.

- This is separate from the analog-channel-only `trigger-edge-level` command.
- Local validation accepts finite positive, negative, or zero values only; it does not query the dynamic
  External range or clamp levels.
- The instrument/error queue enforces the documented current-range limit. Neither command has aliases.

Canonical worker JSON is `{"query":true}` or `{"range_volts":8.0}` for `external-trigger-range`, and
`{"query":true}` or `{"level_volts":0.5}` for `trigger-edge-external-level`.

- Workers reject empty arguments, `query: false`, query/configure mixes, unknown or alias keys, booleans,
  non-numeric and non-finite values, and zero/negative External ranges before enqueue, artifact creation,
  simulator/VISA open, or SCPI.
- These target DSOX2004A, DSOX3024A, DSOX4024A, and DSOX4034A paths retain the documented analog and
  external-source restrictions.

External Trigger input settings provide three independent common DSO-X 2000X/3000X/4000X commands.

- `external-trigger-probe` accepts exactly one of `--query` or `--attenuation <finite-positive-number>`
  and sends only `:EXTernal:PROBe?` or `:EXTernal:PROBe <attenuation>`.
- It does not apply a shared hardware attenuation range: probe, model, firmware, and AutoProbe acceptance
  remain instrument/error-queue authority.

`external-trigger-units` accepts exactly one of `--query`, `--units volts`, or `--units amps`; it sends
only `:EXTernal:UNITs?`, `:EXTernal:UNITs VOLT`, or `:EXTernal:UNITs AMPere`.

- `external-trigger-settings` is query-only and requires explicit `--query`; it sends one `:EXTernal?`
  query rather than four separate queries.
- Its JSON result preserves `raw_response` and normalizes known probe attenuation, range value, units,
  and BWL readback fields.
- Units readbacks accept `VOLT`, `AMP`, and `AMPere`; unknown readbacks are preserved without being
  presented as configure support.

Canonical worker JSON is `{"query":true}` or `{"attenuation":10}` for `external-trigger-probe`,
`{"query":true}` or `{"units":"volts"}` for `external-trigger-units`, and only `{"query":true}` for
`external-trigger-settings`.

- Workers reject empty arguments, `query: false`, operation mixes, aliases, unknown keys, incorrect JSON
  types, non-finite values, and oversized integers before enqueue, artifacts, simulator/VISA open, or
  SCPI.
- These commands do not set External BWLimit (the aggregate BWL field is compatibility/readback
  information only; use existing `trigger-hf-reject` for common high-frequency rejection), discover
  AutoProbe, query probe type, convert range/level values, modify trigger source/mode, or control
  acquisition.
- Real firmware may relate these settings, but the library issues no compensating writes; the simulator
  stores probe, units, range, and External Edge level independently to detect unintended side effects.

#### Common trigger settings

Configure or query common trigger general settings:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-sweep --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-sweep --resource "$env:SCOPES_TOOL_RESOURCE" --mode auto --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-sweep --resource "$env:SCOPES_TOOL_RESOURCE" --mode normal --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-noise-reject --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-noise-reject --resource "$env:SCOPES_TOOL_RESOURCE" --enabled true --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-noise-reject --resource "$env:SCOPES_TOOL_RESOURCE" --enabled false --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-hf-reject --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-hf-reject --resource "$env:SCOPES_TOOL_RESOURCE" --enabled true --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-hf-reject --resource "$env:SCOPES_TOOL_RESOURCE" --enabled false --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-sweep --dry-run --json --model keysight-dsox4024a --query
.\.venv\Scripts\scopes-tool.exe trigger-noise-reject --simulate --json --model keysight-dsox4024a --query
.\.venv\Scripts\scopes-tool.exe trigger-hf-reject --simulate --json --model keysight-dsox4024a --enabled true
```

`trigger-sweep` uses `:TRIGger:SWEep` and accepts only `--mode auto` or `--mode normal`.

- Query mode sends `:TRIGger:SWEep?` and reports normalized `mode` plus `raw_value` in JSON.
- `trigger-noise-reject` uses `:TRIGger:NREJect`; `trigger-hf-reject` uses `:TRIGger:HFReject`.
- Both reject commands accept only `--enabled true` or `--enabled false`; query mode normalizes `0`/`1`
  readback to boolean `enabled` and preserves `raw_value`.
- Each command rejects `--query` combined with configure options and rejects missing configure options
  when not querying.

These commands are explicit one-shot state changes or queries. They do not
change trigger holdoff, do not add generic trigger settings APIs, do not run,
stop, single, force trigger, wait for trigger, capture waveform data, or change
WebUI runtime behavior.

Worker usage:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-sweep --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-sweep --arguments-json "{\"mode\":\"normal\"}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-noise-reject --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-noise-reject --arguments-json "{\"enabled\":false}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-hf-reject --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-hf-reject --arguments-json "{\"enabled\":true}" --json
```

Worker JSON for `trigger-sweep` accepts only `query` or `mode`.

- Worker JSON for `trigger-noise-reject` and `trigger-hf-reject` accepts only `query` or `enabled`.
- `query` must be exactly JSON `true`; `enabled` must be a JSON boolean.
- Unknown fields and aliases such as `sweep`, `sweep_mode`, `trigger_sweep`, `noise_reject`, `nreject`,
  `nrej`, `state`, `on`, `enable`, `hf_reject`, `hfreject`, and `high_frequency_reject` are rejected
  before enqueue, artifact creation, simulator/VISA session open, or SCPI.

Set or query fixed trigger holdoff:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-holdoff --query --json
.\.venv\Scripts\scopes-tool.exe trigger-holdoff --seconds 1e-6 --json
.\.venv\Scripts\scopes-tool.exe trigger-holdoff --dry-run --json --model keysight-dsox4024a --seconds 1e-6
.\.venv\Scripts\scopes-tool.exe trigger-holdoff --simulate --json --model keysight-dsox4024a --query
```

`trigger-holdoff --seconds` is an explicit state-changing command.

- On 4000X profiles it disables random holdoff with `:TRIGger:HOLDoff:RANDom OFF`, then sends
  `:TRIGger:HOLDoff <seconds>`.
- On 2000X/3000X profiles it sends only `:TRIGger:HOLDoff <seconds>`.
- TBS2074 uses `TRIGger:A:HOLDOff:TIMe`; the B1 Tektronix models use `TRIGger:MAIn:HOLDOff:VALue`.
- The supported ranges are 20 ns-8 s on TBS2074, 500 ns-10 s on TDS2024B/TBS1052B, and 40 ns-10 s on
  Keysight profiles.
- `doctor`, `smoke`, and `acquisition-check` never run `trigger-holdoff`.

Worker JSON for `trigger-holdoff` accepts only `{"query": true}` or `{"seconds": 0.000001}`.

- Empty arguments, `query: false`, query combined with seconds, string/boolean/null seconds, unknown
  fields, and holdoff mode aliases are rejected before enqueue, artifact creation, simulator/VISA session
  open, or SCPI.
- Random holdoff and minimum/maximum holdoff commands are not supported.

Configure or query Keysight Edge Trigger Coupling and Reject filter settings with the canonical `trigger-edge-coupling` and `trigger-edge-reject` commands:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-edge-coupling --resource "$env:SCOPES_TOOL_RESOURCE" --coupling ac --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-edge-coupling --resource "$env:SCOPES_TOOL_RESOURCE" --coupling dc --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-edge-coupling --resource "$env:SCOPES_TOOL_RESOURCE" --coupling lf-reject --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-edge-coupling --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi

.\.venv\Scripts\scopes-tool.exe trigger-edge-reject --resource "$env:SCOPES_TOOL_RESOURCE" --reject off --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-edge-reject --resource "$env:SCOPES_TOOL_RESOURCE" --reject lf-reject --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-edge-reject --resource "$env:SCOPES_TOOL_RESOURCE" --reject hf-reject --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-edge-reject --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
```

`trigger-edge-coupling` uses `:TRIGger:EDGE:COUPling` and accepts only `--coupling ac`, `--coupling dc`, or `--coupling lf-reject`. `trigger-edge-reject` uses `:TRIGger:EDGE:REJect` and accepts only `--reject off`, `--reject lf-reject`, or `--reject hf-reject`.

Each command rejects `--query` combined with configure options and rejects missing configure options when not querying.

**Coupling Interaction Warning**: Changing Edge Trigger coupling may affect the reject filter readback,
and changing reject-filter may affect the coupling readback on the real instrument.

- The system does not attempt to force both simultaneously, automatically restore, or add hidden
  corrective/extra SCPI commands.
- Each command configures or queries only its own SCPI setting, and the simulator does not emulate all
  hardware coupling side effects.

**Distinction from existing commands**:
The common `trigger-hf-reject` command uses `:TRIGger:HFReject` and represents
a general high-frequency reject filter setting. The `trigger-edge-reject`
command is specific to the Edge Trigger surface and operates through the
separate `:TRIGger:EDGE:REJect` path. These commands are independent and do
not redirect or replace each other.

Worker usage:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-edge-coupling --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-edge-coupling --arguments-json "{\"coupling\":\"ac\"}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-edge-reject --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-edge-reject --arguments-json "{\"reject\":\"hf-reject\"}" --json
```

Worker JSON for `trigger-edge-coupling` accepts only `query` or `coupling`.

- Worker JSON for `trigger-edge-reject` accepts only `query` or `reject`.
- Invalid inputs, uppercase value strings, unknown fields, and alias commands/keys (such as
  `edge-trigger-coupling`, `edge-trigger-reject`, `couple`, `reject_mode`, `filter`, etc.) are rejected
  before enqueue, artifact creation, simulator/VISA session open, or SCPI.


#### Advanced analog triggers

Configure or query Keysight pulse-width trigger settings with the canonical
`trigger-pulse-width` command:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-pulse-width --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --polarity positive --qualifier less-than --time-seconds 1e-6 --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-pulse-width --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --polarity negative --qualifier greater-than --time-seconds 5e-6 --level-volts 0.5 --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-pulse-width --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --polarity positive --qualifier range --min-time-seconds 1e-6 --max-time-seconds 10e-6 --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-pulse-width --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
```

`trigger-pulse-width` configures and queries the Keysight Pulse Width trigger using the underlying
`:TRIGger:GLITch...` SCPI family.

- Configure mode is state-changing: it selects Pulse Width trigger mode, sets an analog source channel,
  optionally sets the trigger level, then sets polarity and the selected pulse-width qualifier.
- Range configure maps `--max-time-seconds` to the first SCPI `RANGe` parameter and `--min-time-seconds`
  to the second parameter.
- Query mode preserves raw source and level responses and tolerates current instrument state such as
  digital, external, or `NONE` source readback.

This command is analog-channel-only for configure mode. It does not run, stop,
single, force trigger, wait for a trigger, capture waveform data, or support
pattern, delay, TV, USB, serial bus, digital/MSO, zone, or other trigger types.
The command is limited to the documented analog-channel trigger surface.

Worker usage:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-pulse-width --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-pulse-width --arguments-json "{\"channel\":1,\"polarity\":\"positive\",\"qualifier\":\"less_than\",\"time_seconds\":0.000001}" --json
```

Configure or query analog runt trigger settings with the canonical
`trigger-runt` command:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-runt --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --polarity either --qualifier none --low-level-volts -0.5 --high-level-volts 0.5 --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-runt --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --polarity positive --qualifier greater-than --time-seconds 5e-6 --low-level-volts -0.25 --high-level-volts 0.75 --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-runt --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
```

`trigger-runt` configures and queries the Keysight Runt trigger using `:TRIGger:MODE RUNT`,
`:TRIGger:RUNT:*`, and shared `:TRIGger:LEVel:LOW/HIGH` threshold commands.

- Configure mode is state-changing: it selects Runt trigger mode, sets an analog source channel, sets low
  and high analog thresholds, then sets polarity and qualifier.
- The qualifier is `greater-than`, `less-than`, or `none`; only the timed qualifiers send
  `:TRIGger:RUNT:TIME`. `none` rejects `--time-seconds`.
- Query mode reads mode, source, polarity, qualifier, and stored runt time first, then reads LOW/HIGH
  levels only when the source readback safely parses as an analog `CHAN<n>` or `CHANnel<n>` source.
- Non-analog or unrecognized source readbacks are preserved in JSON with `channel`, `low_level_volts`,
  and `high_level_volts` set to `null`.

This command is analog-channel-only for configure mode. It does not run, stop,
single, force trigger, wait for a trigger, capture waveform data, or support
generic trigger configuration, transition, pattern, search, wait, force,
run/stop, capture, waveform, or WebUI runtime behavior.

Worker usage:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-runt --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-runt --arguments-json "{\"channel\":1,\"polarity\":\"either\",\"qualifier\":\"none\",\"low_level_volts\":-0.5,\"high_level_volts\":0.5}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-runt --arguments-json "{\"channel\":1,\"polarity\":\"positive\",\"qualifier\":\"greater_than\",\"time_seconds\":0.000005,\"low_level_volts\":-0.25,\"high_level_volts\":0.75}" --json
```

Configure or query analog transition trigger settings with the canonical
`trigger-transition` command:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-transition --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --slope positive --qualifier greater-than --time-seconds 5e-6 --low-level-volts -0.5 --high-level-volts 0.5 --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-transition --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --slope negative --qualifier less-than --time-seconds 2e-6 --low-level-volts -0.25 --high-level-volts 0.75 --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-transition --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
```

`trigger-transition` configures and queries the Keysight Transition trigger using
`:TRIGger:MODE TRANsition`, `:TRIGger:TRANsition:*`, and shared `:TRIGger:LEVel:LOW/HIGH` threshold
commands.

- Configure mode is state-changing: it selects Transition trigger mode, sets an analog source channel,
  sets low and high analog thresholds, then sets slope, time, and qualifier.
- The slope is `positive` or `negative`; the qualifier is `greater-than` or `less-than`;
  `--time-seconds`, `--low-level-volts`, and `--high-level-volts` are required, and low must be less than
  high.

Query mode reads mode, source, slope, qualifier, and transition time first,
then reads LOW/HIGH levels only when the source readback safely parses as an
analog `CHAN<n>` or `CHANnel<n>` source. Non-analog or unrecognized source
readbacks are preserved in JSON with `channel`, `low_level_volts`, and
`high_level_volts` set to `null`.

This command is analog-channel-only for configure mode. It does not configure
digital/MSO or external transition sources, add aliases, run, stop, single,
force trigger, wait for a trigger, capture waveform data, or support generic
trigger-tree behavior.

Worker usage:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-transition --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-transition --arguments-json "{\"channel\":1,\"slope\":\"positive\",\"qualifier\":\"greater_than\",\"time_seconds\":0.000005,\"low_level_volts\":-0.5,\"high_level_volts\":0.5}" --json
```

Configure or query analog-channel Edge Then Edge / Delay trigger settings with
the canonical `trigger-delay` command:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-delay --resource "$env:SCOPES_TOOL_RESOURCE" --arm-channel 1 --arm-slope positive --trigger-channel 2 --trigger-slope negative --time-seconds 1e-6 --count 2 --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-delay --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-delay --dry-run --json --model keysight-dsox4024a --query
.\.venv\Scripts\scopes-tool.exe trigger-delay --simulate --json --query
```

`trigger-delay` configures and queries the Keysight Edge Then Edge / Delay trigger using
`:TRIGger:MODE DELay` and the `:TRIGger:DELay:*` SCPI family.

- Configure mode is state-changing and DSO analog-channel-only: it sets an analog arm source channel, arm
  slope, delay time, Nth trigger edge count, analog trigger source channel, and trigger slope.
- Public slope values are only `positive` and `negative`; aliases such as `pos`, `neg`, `rising`,
  `falling`, `either`, and `alternate` are rejected.
- `--time-seconds` must be from `4e-9` through `10.0`, and `--count` must be an integer at least `1`.

Query mode reads `:TRIGger:MODE?`, `:TRIGger:DELay:ARM:SOURce?`, `:TRIGger:DELay:ARM:SLOPe?`,
`:TRIGger:DELay:TDELay:TIME?`, `:TRIGger:DELay:TRIGger:COUNt?`, `:TRIGger:DELay:TRIGger:SOURce?`, and
`:TRIGger:DELay:TRIGger:SLOPe?`.

- It preserves raw readbacks and tolerates digital or unknown source state; configure mode does not
  accept digital, external, level-volts, threshold, source-alias, or generic trigger-tree arguments.
- Every live or simulated command performs one `:SYSTem:ERRor?` post-check. It does not add run, stop,
  single, force-trigger, wait-trigger, or capture integration.

Worker usage:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-delay --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-delay --arguments-json "{\"arm_channel\":1,\"arm_slope\":\"positive\",\"trigger_channel\":2,\"trigger_slope\":\"negative\",\"time_seconds\":0.000001,\"count\":2}" --json
```

Configure or query DSO analog-channel setup-hold trigger settings with the
canonical `trigger-setup-hold` command:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-setup-hold --resource "$env:SCOPES_TOOL_RESOURCE" --clock-channel 1 --data-channel 2 --slope positive --setup-time 5e-9 --hold-time 5e-9 --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-setup-hold --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-setup-hold --dry-run --json --model keysight-dsox4024a --query
.\.venv\Scripts\scopes-tool.exe trigger-setup-hold --simulate --json --query
```

`trigger-setup-hold` configures and queries the Keysight Setup and Hold trigger using
`:TRIGger:MODE SHOLd` and the `:TRIGger:SHOLd:*` SCPI family.

- Configure mode is state-changing and DSO analog-channel-only: it sets analog clock and data source
  channels, clock slope, setup time, and hold time.
- Public slope values are only `positive` and `negative`; aliases such as `pos`, `neg`, `rising`, and
  `falling` are rejected.
- `--setup-time` and `--hold-time` are plain seconds values and must be positive finite numbers. It does
  not parse time suffixes.

Query mode reads `:TRIGger:MODE?`, `:TRIGger:SHOLd:SOURce:CLOCk?`, `:TRIGger:SHOLd:SOURce:DATA?`,
`:TRIGger:SHOLd:SLOPe?`, `:TRIGger:SHOLd:TIME:SETup?`, and `:TRIGger:SHOLd:TIME:HOLD?`.

- Query JSON preserves raw mode/source/slope/time readbacks, normalizes `SHOL`/`SHOLD` mode readbacks to
  `setup-hold`, normalizes common analog channel and positive/negative slope readbacks, and tolerates
  digital or unknown source readback by leaving the parsed analog channel null.
- Query does not fail only because the current trigger mode is not setup-hold.

Configure mode rejects partial configure requests, `--query` combined with configure options, non-integer
channels, channels outside the selected model profile, digital/MSO source aliases such as `D0`, `DIG0`,
`digital0`, `pod`, or `bus`, unknown source aliases, invalid slopes, and non-finite, zero, negative, or
nonnumeric setup/hold times before instrument access.

- MSO/digital and external setup-hold sources are intentionally unsupported even though the instrument
  SCPI family may support digital sources on MSO models.
- This command does not support threshold/level convenience helpers, run, stop, single, force trigger,
  wait-trigger, capture integration, signal-trigger acquisition, or a generic trigger-tree framework.

Worker usage:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-setup-hold --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-setup-hold --arguments-json "{\"clock_channel\":1,\"data_channel\":2,\"slope\":\"positive\",\"setup_time\":0.000000005,\"hold_time\":0.000000005}" --json
```

Worker JSON uses canonical keys `setup_time` and `hold_time`, matching the CLI
`--setup-time` and `--hold-time` options.

Configure or query DSO analog-channel Nth Edge Burst trigger settings with the
canonical `trigger-edge-burst` command:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-edge-burst --resource "$env:SCOPES_TOOL_RESOURCE" --source-channel 1 --slope positive --count 3 --idle-time 1e-6 --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-edge-burst --resource "$env:SCOPES_TOOL_RESOURCE" --source-channel 1 --slope positive --count 3 --idle-time 1e-6 --level-volts 0.5 --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-edge-burst --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-edge-burst --dry-run --model keysight-dsox4024a --query
.\.venv\Scripts\scopes-tool.exe trigger-edge-burst --dry-run --json --model keysight-dsox4024a --query
.\.venv\Scripts\scopes-tool.exe trigger-edge-burst --simulate --json --query
```

`trigger-edge-burst` configures and queries the Keysight Nth Edge Burst trigger using
`:TRIGger:MODE EBURst`, `:TRIGger:EBURst:SOURce`, `:TRIGger:EBURst:SLOPe`, `:TRIGger:EBURst:COUNt`, and
`:TRIGger:EBURst:IDLE`.

- Configure mode is state-changing and DSO analog-channel-only: it accepts `--source-channel`,
  `--slope positive|negative`, `--count`, `--idle-time`, and optional `--level-volts`.
- When `--level-volts` is provided, the command sends `:TRIGger:EDGE:LEVel <level>, CHANnel<n>` after the
  EBURst fields; when it is omitted, no level write is sent.

Query mode reads EBURst mode/source/slope/count/idle fields. It reads analog
edge level only when the source readback safely parses as analog `CHAN<n>` or
`CHANnel<n>`. Digital, `NONE`, and unknown source readbacks are preserved in
raw fields and do not fail query solely because the current source is outside
this configure surface.

Worker usage:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-edge-burst --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-edge-burst --arguments-json "{\"source_channel\":1,\"slope\":\"positive\",\"count\":3,\"idle_time\":0.000001}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-edge-burst --arguments-json "{\"source_channel\":1,\"slope\":\"positive\",\"count\":3,\"idle_time\":0.000001,\"level_volts\":0.5}" --json
```

Worker accepts only `query`, `source_channel`, `slope`, `count`, `idle_time`,
and optional `level_volts`;
aliases such as `channel`, `source`, `edge_count`, `idle_time_seconds`,
`time_seconds`, `trigger_level`, and `level` are not accepted. MSO/digital
source configuration, actual signal-trigger behavior, broader trigger-tree
behavior, and
capture/wait-trigger/run/stop/single workflow integration are outside this
command.

Configure or query DSO analog-channel basic TV / video trigger settings with
the canonical `trigger-tv` command:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-tv --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-tv --resource "$env:SCOPES_TOOL_RESOURCE" --source-channel 1 --standard ntsc --mode field1 --polarity negative --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-tv --resource "$env:SCOPES_TOOL_RESOURCE" --source-channel 1 --standard ntsc --mode line-field1 --line 20 --polarity negative --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-tv --resource "$env:SCOPES_TOOL_RESOURCE" --source-channel 2 --standard pal --mode line-field2 --line 400 --polarity positive --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-tv --dry-run --json --model keysight-dsox4024a --query
.\.venv\Scripts\scopes-tool.exe trigger-tv --simulate --json --query
```

`trigger-tv` configures and queries the common Keysight TV trigger subtree using `:TRIGger:MODE TV`,
`:TRIGger:TV:SOURce`, `:TRIGger:TV:STANdard`, `:TRIGger:TV:MODE`, optional `:TRIGger:TV:LINE`, and
`:TRIGger:TV:POLarity`.

- Configure mode is state-changing and DSO analog-channel-only: it accepts `--source-channel`,
  `--standard ntsc|pal|palm|secam`,
  `--mode field1|field2|all-fields|all-lines|line-field1|line-field2|line-alternate`,
  `--polarity positive|negative`, and optional `--line` only for line modes.
- Extended video standards, UDTV commands, 3000X/4000X-only `LINE` mode, digital/MSO, external, USB, NFC,
  serial/bus, and zone trigger configuration are not part of this command.

Worker usage:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-tv --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-tv --arguments-json "{\"source_channel\":1,\"standard\":\"ntsc\",\"mode\":\"field1\",\"polarity\":\"negative\"}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-tv --arguments-json "{\"source_channel\":1,\"standard\":\"ntsc\",\"mode\":\"line-field1\",\"line\":20,\"polarity\":\"negative\"}" --json
```

Worker accepts only `query`,
`source_channel`, `standard`, `mode`, `line`, and `polarity`; aliases such as
`channel`, `source`, `tv_source`, `tv_standard`, `trigger_standard`, `tv_mode`,
`trigger_mode`, `line_number`, `field`, `pol`, `trigger_polarity`,
`polarity_raw`, `sourceChannel`, and `source_channel_number` are not accepted.

Configure or query DSO analog ASCII pattern trigger settings with the canonical
`trigger-pattern` command:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-pattern --resource "$env:SCOPES_TOOL_RESOURCE" --pattern XXX1 --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-pattern --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-pattern --dry-run --json --pattern XXX1
.\.venv\Scripts\scopes-tool.exe trigger-pattern --simulate --json --query
```

`trigger-pattern` configures and queries the Keysight Pattern trigger using the DSO analog ASCII
entered-pattern surface only.

- Configure mode is state-changing and sends `:TRIGger:MODE PATTern`, `:TRIGger:PATTern:FORMat ASCii`,
  `:TRIGger:PATTern "<pattern>"`, and `:TRIGger:PATTern:QUALifier ENTered`.
- The pattern is a raw ASCII string using only `0`, `1`, and `X`; lowercase input is normalized to
  uppercase.
- The CLI rejects empty strings, whitespace, commas, quotes, `R`, `F`, `0x...`, and other characters
  before opening an instrument.
- Pattern length must match the selected model profile analog channel count.

Query mode reads `:TRIGger:MODE?`, `:TRIGger:PATTern:FORMat?`,
`:TRIGger:PATTern?`, and `:TRIGger:PATTern:QUALifier?`. JSON normalizes common
readbacks such as `ASC`/`ASCii` to `ascii`, `HEX` to `hex`, and
`ENT`/`ENTered` to `entered`, while preserving raw pattern response,
edge-source, and edge readback fields.

This command does not support HEX configure mode, digital/MSO pattern
configuration, `R`/`F`, edge source/edge configure parameters, duration
qualifiers, pattern range commands, source commands, level commands, aliases,
or generic trigger-tree behavior.

Worker usage:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-pattern --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-pattern --arguments-json "{\"pattern\":\"XXX1\"}" --json
```

Configure or query DSO analog-only OR trigger settings with the canonical
`trigger-or` command:

```powershell
.\.venv\Scripts\scopes-tool.exe trigger-or --resource "$env:SCOPES_TOOL_RESOURCE" --pattern XXXR --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-or --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-or --dry-run --json --pattern XXXR
.\.venv\Scripts\scopes-tool.exe trigger-or --simulate --json --query
```

`trigger-or` configures and queries the Keysight OR trigger using the DSO analog-only `:TRIGger:OR`
surface.

- Configure mode is state-changing and sends `:TRIGger:MODE OR` followed by `:TRIGger:OR "<pattern>"`.
- The pattern is a raw edge string using only `R` for rising edge, `F` for falling edge, `E` for either
  edge, and `X` for don't care; lowercase input is normalized to uppercase.
- The CLI rejects empty strings, whitespace, commas, quotes, digits `0`/`1`, `0x...`, and other
  characters before opening an instrument.
- Pattern length must match the selected registered model's analog-channel capability.

For DSO analog-only mapping, string order follows Keysight OR trigger bit
assignment. The registered Keysight models are all four-channel models, so
positions are CH4, CH3, CH2, CH1. CH1 rising only is `XXXR`, CH1 rising OR CH2
falling is `XXFR`, and any analog channel either edge is `EEEE`.

Query mode reads `:TRIGger:MODE?` and `:TRIGger:OR?`. JSON preserves
`raw_mode` and `raw_pattern`, normalizes common quoted or unquoted valid
readbacks to uppercase `pattern`, and tolerates non-OR current trigger mode
without failing solely because the mode is not OR.

This command does not support MSO/digital OR trigger mapping, aliases,
generic trigger-tree behavior, run, stop, single, force trigger, wait for a
trigger, or capture waveform data.

Worker usage:

```powershell
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-or --arguments-json "{\"query\":true}" --json
.\.venv\Scripts\scopes-tool.exe send-command --port 8765 --command trigger-or --arguments-json "{\"pattern\":\"XXXR\"}" --json
```

<a id="front-panel-measurements"></a>

### Front-panel measurements

Control common measurement subsystem state:

```powershell
.\.venv\Scripts\scopes-tool.exe measure-clear --simulate --json
.\.venv\Scripts\scopes-tool.exe measure-install --source-channel 1 --item frequency --simulate --json
.\.venv\Scripts\scopes-tool.exe measure-show --on --simulate --json
.\.venv\Scripts\scopes-tool.exe measure-show --query --simulate --json
.\.venv\Scripts\scopes-tool.exe measure-source --source-channel 1 --source2-channel 2 --simulate --json
.\.venv\Scripts\scopes-tool.exe measure-source --query --simulate --json
.\.venv\Scripts\scopes-tool.exe measure-window --window gate --simulate --json
.\.venv\Scripts\scopes-tool.exe measure-window --query --simulate --json
.\.venv\Scripts\scopes-tool.exe measure-menu --simulate --json
```

`measure-install` sets the selected analog source and installs exactly one supported simple measurement
with a non-query `:MEASure` command.

- It neither clears the existing front-panel list nor queries the value.
- Pair, parameterized, and power measurements are not accepted by this command. `measure-clear` clears
  installed screen measurements.
- `measure-menu` opens the instrument Measurement interface (`:SYSTem:MENU MEASure` on 2000X/3000X,
  `:DISPlay:SIDebar MEASurements` on 4000X).
- `measure-show` supports ON and query only; OFF is intentionally not exposed because the common
  2000X/3000X behavior documents always-on measurement markers.
- `measure-source` accepts one or two analog channels validated against the selected model profile.
- Digital, math/function, and reference measurement sources are not accepted.
- `--source-channel <n>` sets source1 but does not necessarily clear an existing source2 selection.
- A later query may therefore report source1 together with the preserved source2; treat that as success
  when source1 matches and the instrument error queue is clean.
- Use both `--source-channel <n>` and `--source2-channel <m>` when an explicit two-source default is
  required.
- Source2 is mainly meaningful for two-source measurements such as delay and phase.

`measure-window` accepts `main`, `zoom`, `auto`, or `gate`. `zoom` is
conditional on the oscilloscope already displaying the zoomed timebase.
Setting `zoom` while that timebase is not displayed may return
`-221,"Settings conflict"`. Use `auto` as the safer portable choice
when the current zoom state is unknown.

<a id="dvm-demo-and-wgen"></a>

### DVM, DEMO, and WGEN

Control or query DVM:

```powershell
.\.venv\Scripts\scopes-tool.exe dvm-enable --enabled true --simulate --json
.\.venv\Scripts\scopes-tool.exe dvm-enable --query --simulate --json
.\.venv\Scripts\scopes-tool.exe dvm-source --channel 1 --simulate --json
.\.venv\Scripts\scopes-tool.exe dvm-source --query --simulate --json
.\.venv\Scripts\scopes-tool.exe dvm-mode --mode dc-rms --simulate --json
.\.venv\Scripts\scopes-tool.exe dvm-mode --query --simulate --json
.\.venv\Scripts\scopes-tool.exe dvm-auto-range --enabled false --simulate --json
.\.venv\Scripts\scopes-tool.exe dvm-current --query --simulate --json
.\.venv\Scripts\scopes-tool.exe dvm-query --query --simulate --json
```

The only public modes are `dc`, `dc-rms`, and `ac-rms`; no aliases or uppercase values are accepted.

- Boolean configuration uses only `--enabled true|false`.
- DVM source is an analog channel validated against the selected model profile.
- Current and aggregate results preserve raw readbacks; sentinel or non-finite readings return
  `value: null`, `valid: false`, and a reason instead of crashing.
- The aggregate `dvm-query` result also reports the source channel's canonical unit (`volt` or `amp`).
- The standalone `dvm-current` result does not include unit metadata.
- DVM availability may depend on an instrument option or license, and live rejection flows through the
  normal instrument error handling path.

`dvm-frequency`, `:DVM:FREQuency?`, `:DVM:MODE FREQuency`, the independent
`:COUNter` subsystem, Counter CLI commands, and `:MEASure:COUNter` are
intentionally unsupported in this DVM surface.

Worker requests use the same canonical values and require `{"query": true}`
for query operations. Unknown keys, aliases, mixed query/configure payloads,
non-boolean `enabled`, and channels outside the model profile are rejected
before enqueue or artifact/session creation.

Control Demo Output:

```powershell
.\.venv\Scripts\scopes-tool.exe demo-query --simulate --json
.\.venv\Scripts\scopes-tool.exe demo-output --query --simulate --json
.\.venv\Scripts\scopes-tool.exe demo-output --enabled true --simulate --json
.\.venv\Scripts\scopes-tool.exe demo-function --query --simulate --json
.\.venv\Scripts\scopes-tool.exe demo-function --function runt --simulate --json
.\.venv\Scripts\scopes-tool.exe demo-phase --query --simulate --json
.\.venv\Scripts\scopes-tool.exe demo-phase --degrees 90 --simulate --json
```

`demo-output`, `demo-function`, and `demo-phase` require exactly one query or configure action.

- Functions use lowercase canonical names only. Phase must be a finite number from 0 through 360
  inclusive.
- Function support is checked against the selected model profile before session open.
- Aggregate `demo-query` preserves exact raw readbacks; an unknown function token produces
  `function: null` and `function_scpi: null`, while malformed output or phase readbacks fail normally.

The common/core function set is `sine`, `noisy`, `phase`, `lf-sine`, `am`, `rf-burst`, `fm-burst`,
`harmonics`, `coupling`, `ringing`, `single`, `clock`, `runt`, `transition`, `setup-hold`, `mso`,
`burst`, `glitch`, `edge-then-edge`, `i2c`, `uart`, `spi`, `can`, and `lin`.

- The 3000X and 4000X profiles additionally expose `i2s`, `can-lin`, `flexray`, `arinc`, `mil`, and
  `mil2`.
- Additional 4000X-only DEMO functions are excluded from the documented capability.

DEMO is option-/hardware-dependent. Unsupported live instruments may surface
errors through the normal post-command instrument error check. DEMO commands
remain separate from WGEN and add no WebUI runtime behavior.

Control the waveform generator:

```powershell
.\.venv\Scripts\scopes-tool.exe wgen-query --simulate --json
.\.venv\Scripts\scopes-tool.exe wgen-output --enabled true --simulate --json
.\.venv\Scripts\scopes-tool.exe wgen-output --query --simulate --json
.\.venv\Scripts\scopes-tool.exe wgen-function --function sine --simulate --json
.\.venv\Scripts\scopes-tool.exe wgen-frequency --hz 1000 --simulate --json
.\.venv\Scripts\scopes-tool.exe wgen-voltage --amplitude 0.5 --simulate --json
.\.venv\Scripts\scopes-tool.exe wgen-offset --volts 0 --simulate --json
.\.venv\Scripts\scopes-tool.exe wgen-load --load one-meg --simulate --json
```

Each focused command requires exactly one query or configure action.

- The settable functions are `sine`, `square`, `ramp`, `pulse`, `noise`, and `dc`; loads are `one-meg`
  and `fifty`.
- WGEN frequency, amplitude, and offset limits depend on the selected model series, waveform function,
  output load, and (for 4000X amplitude/offset) the current counterpart value.
- Planning and pre-enqueue validation uses the selected planning model's series envelope; live execution
  validates against the detected instrument identity before any SCPI write.
- For recognized common waveforms, live validation uses the detected model, current waveform, and output
  load, plus the current amplitude/offset where required on 4000X.
- Unknown or extended waveform readbacks fall back to the applicable model/load envelope; the 4000X
  High-Z amplitude/offset interaction guard still applies where applicable, and the instrument remains
  authoritative.
- Therefore a planning-accepted value may still be rejected by live validation when the current function,
  load, or 4000X counterpart interaction does not allow it.
- The software applies interaction protection only for the explicit High-Z (`one-meg`). The software does
  not infer a 50-ohm interaction threshold.
- Aggregate `wgen-query` queries each field individually and preserves raw readbacks.
- Unknown or extended function readbacks produce `function: null` while preserving `function_raw`.

The 2000X and 3000X use `:WGEN`; the 4000X uses generator 1 through `:WGEN1`.

- The commands do not expose generator selection, extended functions, waveform-specific range tables,
  modulation, arbitrary waveforms, or output synchronization.
- Worker queries require exactly `{"query": true}`; `{}` is rejected for both aggregate and focused
  commands.
- Configure requests require exactly their canonical value field, and WGEN output is enabled only by an
  explicit `{"enabled": true}` request.

<a id="serial-buses"></a>

### Serial buses

Serial bus status composes the bus mode, display state, and active-protocol
decode configuration into one readable block:

```powershell
.\.venv\Scripts\scopes-tool.exe serial-status --bus 1 --simulate --json
```

```text
Bus 1
Protocol   UART
Display    ON
RX         CH1
TX         OFF
Baud       115200
Bits       8
Parity     None
Polarity   Idle High
```

`serial-status` requires `--bus`. When the bus mode is UART, I2C, SPI, or
CAN, status also queries that protocol's decode settings; any other mode
reports mode and display with a null protocol and config. Trigger state is
not part of status; use the trigger show commands below.

`serial-mode` selects the bus protocol, while `serial-enable` and
`serial-disable` control the bus decode display independently of protocol
configuration:

```powershell
.\.venv\Scripts\scopes-tool.exe serial-mode --bus 1 --mode uart --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-mode --bus 1 --query --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-enable --bus 1 --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-disable --bus 1 --simulate --json
```

`serial-mode` requires exactly one of `--query` or `--mode <MODE>`. The
parser accepts 15 canonical mode values: `a429`, `can`, `cxpi`, `flexray`,
`i2s`, `i2c`, `lin`, `m1553`, `manchester`, `nrz`, `sent`, `spi`, `uart`,
`usb`, and `usb-pd`. Which of them can actually be set depends on the model
profile, and an unsupported mode is rejected before any `:SBUS...` command:

- 2000X (1 bus): `can`, `i2c`, `lin`, `spi`, `uart`.
- 3000X (2 buses): `a429`, `can`, `flexray`, `i2s`, `i2c`, `lin`, `m1553`,
  `spi`, `uart`.
- 4000X (2 buses): all 15 values above.

Basic decode configuration commands exist only for UART, I2C, SPI, and CAN;
the other modes can be selected and reported by `serial-status`, subject to
instrument licensing, but have no protocol set/show commands here. See
`serial-mode --help` for the parser's full value list.

Serial protocol configuration controls common UART, I2C, SPI, and CAN decode settings:

```powershell
.\.venv\Scripts\scopes-tool.exe serial-uart-set --bus 1 --rx-source channel1 --baud-rate 115200 --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-i2c-set --bus 1 --clock-source channel1 --data-source channel2 --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-spi-set --bus 1 --framing chip-select --word-width 8 --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-can-set --bus 1 --source channel1 --signal-definition difl --sample-point 75 --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-uart-show --bus 1 --simulate --json
```

Each set command requires `--bus` and one or more configure options.

```powershell
.\.venv\Scripts\scopes-tool.exe serial-uart-set --bus 1 --tx-source channel2 --data-bits 8 --parity none --bit-order lsb-first --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-i2c-set --bus 1 --address-size bit7 --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-spi-set --bus 1 --mosi-source channel1 --miso-source channel2 --frame-source channel3 --clock-slope positive --bit-order msb-first --simulate --json
```

- `serial-uart-set` also accepts `--rx-source`, `--tx-source`, `--baud-rate`,
  `--data-bits` (5 through 9), `--parity even|odd|none`,
  `--polarity high|low`, and `--bit-order lsb-first|msb-first`.
- `serial-i2c-set` also accepts `--clock-source`, `--data-source`, and
  `--address-size bit7|bit8`.
- `serial-spi-set` also accepts `--clock-source`, `--mosi-source`,
  `--miso-source`, `--frame-source`, `--clock-slope positive|negative`,
  `--bit-order lsb-first|msb-first`, `--word-width`, `--framing`, and
  `--clock-timeout` (see the framing rules below).
- Sources are `channelN` (bounded by the selected model's analog channels) or `external`; I2C emits
  `IIC`; CAN uses canonical signal values `canh`, `canl`, `rx`, `tx`, `difl`, and `difh`.
- Show operations read `MODE?` first and preserve raw protocol readbacks.
- Availability is controlled by capability profiles and instrument licensing.
- Serial Search and advanced protocol parameters are outside this Serial protocol configuration surface.

Serial UART Trigger configures trigger criteria on a UART bus that the user
has already configured through the matching Serial protocol command:

```powershell
.\.venv\Scripts\scopes-tool.exe serial-trigger-uart-set `
    --bus 1 `
    --type rx-data `
    --data 85 `
    --qualifier equal

.\.venv\Scripts\scopes-tool.exe serial-trigger-uart-set `
    --bus 1 `
    --type rx-start

.\.venv\Scripts\scopes-tool.exe serial-trigger-uart-show --bus 1
```

The canonical types are `rx-start`, `rx-stop`, `rx-data`, `tx-start`, `tx-stop`, `tx-data`, and
`parity-error`.

- Data triggers require the canonical qualifier `equal`, `not-equal`, `greater-than`, or `less-than`,
  plus an 8-bit unsigned `--data` value from 0 through 255.
- The command rejects a bus whose current mode is not UART before writing any UART trigger criteria; it
  does not change UART decode settings, Serial display, or Serial Bus mode.
- Successful configure operations select the corresponding Serial Bus as the global Trigger Mode. This
  command does not run, single, wait for a trigger, or capture.
- It does not include UART burst, idle time, 9-bit alert/data comparison, pattern sequence, or other UART
  trigger extensions.

Serial Trigger adds common I2C, SPI, and CAN criteria.

- Configure the target Bus through the matching Serial protocol command first; these commands do not
  modify decode settings, Serial display, or Serial Bus mode.
- Configure writes all protocol criteria and then selects the matching Serial Bus as the global Trigger
  Mode. They do not run, single, wait, or capture.
- The surface excludes 4000X-only I2C additions, CAN FD, and other extended protocol conditions.

```powershell
.\.venv\Scripts\scopes-tool.exe serial-trigger-i2c-set --bus 1 --type read-eeprom --address 0x50 --data 0x10 --qualifier equal
.\.venv\Scripts\scopes-tool.exe serial-trigger-spi-set --bus 1 --type mosi --width 8 --data 1010XX01
.\.venv\Scripts\scopes-tool.exe serial-trigger-can-set --bus 1 --type id-and-data --id 0x1 --id-mode standard --data 1010XX01 --data-length 1
.\.venv\Scripts\scopes-tool.exe serial-trigger-i2c-set --bus 1 --type read7-data2 --address 0x50 --data 0x10 --data2 0x20 --dry-run --json
```

Read the current I2C, SPI, or CAN trigger criteria back with the matching
show command. Each requires `--bus`, and the bus must already be in that
protocol's mode:

```powershell
.\.venv\Scripts\scopes-tool.exe serial-trigger-i2c-show --bus 1 --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-trigger-spi-show --bus 1 --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-trigger-can-show --bus 1 --simulate --json
```

Canonical trigger `--type` values (see each command's `--help` for the full
parser list):

- I2C: `start`, `stop`, `restart`, `read7`, `read-eeprom`, `write7`,
  `write10`, `missing-ack`, `address-no-ack`, `read7-data2`, `write7-data2`.
  The `*-data2` types take `--address`, `--data`, and `--data2` and do not
  accept `--qualifier`; other data-bearing types use `--qualifier
  equal|not-equal|greater-than|less-than`.
- SPI: `mosi`, `miso`, with `--width` and `--data`.
- CAN: `start-of-frame`, `id-and-data`, `error`, `data-frame-id`,
  `any-frame-id`, `remote-frame-id`, `all-errors`, `overload`, `ack-error`,
  with `--id`, `--id-mode standard|extended`, `--data`, and `--data-length`
  as the type requires.

I2C trigger address/data values are unsigned integer or hexadecimal values.

- SPI and CAN trigger patterns accept documented binary or `0x` hexadecimal forms with `X` don't-care
  characters.
- Query returns only fields used by the current trigger type and preserves the instrument's raw readback.
- Dry-run query plans list only `:SBUS<n>:MODE?` and `:TRIGger:MODE?` because the live Bus mode and
  trigger type are not known during planning.

For SPI, `chip-select`, `no-chip-select`, and `timeout` are the canonical
framing choices. Chip-select and no-chip-select framing must not be combined
with `--clock-timeout`; timeout framing requires `--framing timeout` in the same
configure request:

```powershell
.\.venv\Scripts\scopes-tool.exe serial-spi-set `
    --bus 2 `
    --framing chip-select `
    --word-width 8
```

```powershell
.\.venv\Scripts\scopes-tool.exe serial-spi-set `
    --bus 2 `
    --framing timeout `
    --clock-timeout 1e-6 `
    --word-width 8
```

Source availability may depend on the other configured Serial bus. If the
instrument reports a settings conflict, query both buses before changing
resources:

```powershell
.\.venv\Scripts\scopes-tool.exe serial-status --bus 1 --json
.\.venv\Scripts\scopes-tool.exe serial-status --bus 2 --json
```

Serial Lister provides global display/reference queries and a host-side CSV export.

- It does not enable Serial decode, enable an SBUS display, acquire new traffic, or parse CSV rows.
- Serial decode must already be configured and the instrument must contain decoded Lister data.
- `serial-data` queries `:LISTer:DATA?` and writes the payload to the host; it is not the instrument-side
  `:SAVE:LISTer` operation.
- The canonical display selections are `off`, `bus1`, `bus2`, and `all`.
- DSO-X 2000X does not support selecting `bus2`; DSO-X 3000X and 4000X support it.

```powershell
.\.venv\Scripts\scopes-tool.exe serial-lister-status --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-lister-display --selection bus1 --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-lister-display --query --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-lister-reference --reference previous --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-data --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-data --output data\lister.csv --simulate --json
```

`--output` is optional. When omitted, the export path defaults to
`data/<UTC+8 timestamp>-lister.csv`.

The export preserves the CSV payload bytes and line endings without
protocol-specific parsing. Query both Serial buses when diagnosing a source or
resource conflict:

```powershell
.\.venv\Scripts\scopes-tool.exe serial-status --bus 1 --json
.\.venv\Scripts\scopes-tool.exe serial-status --bus 2 --json
```

<a id="reference-waveforms-and-search"></a>

### Reference waveforms and search

Control reference waveform slots:

```powershell
.\.venv\Scripts\scopes-tool.exe reference-save --slot 1 --source-channel 1 --simulate --json
.\.venv\Scripts\scopes-tool.exe reference-display --slot 1 --state on --simulate --json
.\.venv\Scripts\scopes-tool.exe reference-label --slot 1 --text BASELINE --simulate --json
.\.venv\Scripts\scopes-tool.exe reference-query --slot 1 --simulate --json
.\.venv\Scripts\scopes-tool.exe reference-clear --slot 1 --simulate --json
```

Reference waveform support covers slots 1 and 2.

- `reference-save` accepts an analog channel source only.
- `reference-display` configures or queries slot display state, `reference-label` configures or queries a
  1-10 character printable ASCII label without double quotes, and `reference-query` reads both display
  and label state while preserving raw readbacks in JSON.
- File-based `:SAVE:WMEMory`/`:RECall:WMEMory` workflows and reference skew, offset, range, and scale
  controls are not supported.
- Enabling display for one reference slot may turn off display for the other slot; this is an
  instrument-managed interaction, not a command failure.
- The simulator tracks the two display states independently and does not emulate that interaction.

Control waveform search:

```powershell
.\.venv\Scripts\scopes-tool.exe search-state --enabled true --simulate --json
.\.venv\Scripts\scopes-tool.exe search-state --query --simulate --json
.\.venv\Scripts\scopes-tool.exe search-mode --mode serial1 --simulate --json --model keysight-dsox2004a
.\.venv\Scripts\scopes-tool.exe search-mode --mode edge --simulate --json --model keysight-dsox3024a
.\.venv\Scripts\scopes-tool.exe search-mode --mode peak --simulate --json --model keysight-dsox4034a
.\.venv\Scripts\scopes-tool.exe search-mode --query --simulate --json
.\.venv\Scripts\scopes-tool.exe search-count --query --simulate --json
.\.venv\Scripts\scopes-tool.exe search-event --event 1 --simulate --json --model keysight-dsox4034a
.\.venv\Scripts\scopes-tool.exe search-event --query --simulate --json --model keysight-dsox4034a
```

`search-state` accepts exactly one of `--query` or `--enabled true|false`.

- `search-mode` accepts exactly one of `--query` or one lowercase canonical mode.
- Configuring a mode sends `:SEARch:STATe 1` before `:SEARch:MODE <mode>`. `search-count` is query-only
  and requires `--query`.
- `search-event` requires `--query` or positive integer `--event` (supported on 4000X profile only).
- A query may return event `0` when no search event is selected or no search hits are available.

Runtime support is capability-profile guarded: 2000X supports `serial1` only; 3000X supports `edge`,
`glitch`, `runt`, `transition`, `serial1`, and `serial2`; 4000X supports those modes plus `peak`.

- Aliases such as `ser1`, `ser2`, `glit`, `tran`, and `off` are rejected. Unsupported modes are rejected
  before search SCPI is sent.
- Serial Search adds `serial-search-uart`, `serial-search-i2c`, `serial-search-spi`, and
  `serial-search-can` for protocol-specific criteria. Each requires `--bus`
  and exactly one of `--query` or `--mode <MODE>` with its criteria:

```powershell
.\.venv\Scripts\scopes-tool.exe serial-search-i2c --bus 1 --mode read7-data2 --address 80 --data 16 --data2 32 --qualifier equal --simulate --json
.\.venv\Scripts\scopes-tool.exe serial-search-uart --bus 1 --query --simulate --json
```

- Canonical search `--mode` values: UART `rx-data`, `rx-1`, `rx-0`, `rx-any`,
  `tx-data`, `tx-1`, `tx-0`, `tx-any`, `parity-error`, `any-error`; I2C
  `read7`, `write7`, `nack`, `address-nack`, `read7-data2`, `write7-data2`,
  `restart`, `eeprom-read`; SPI `mosi`, `miso`; CAN `data`, `id-data`,
  `id-either`, `id-remote`, `all-errors`, `overload`, `error`. Unlike the
  I2C trigger command, `serial-search-i2c` takes decimal integer
  `--address`/`--data`/`--data2` values and its `*-data2` modes do accept
  `--qualifier equal|not-equal|greater-than|less-than`. See each command's
  `--help` for the full parser list.
- Configure the selected Serial bus first with the matching `serial-uart-set`, `serial-i2c-set`,
  `serial-spi-set`, or `serial-can-set` command; Serial Search does not change or revalidate that bus
  configuration.
- SPI Search width is measured in bytes, and a supplied pattern must contain exactly `width * 2`
  hexadecimal/wildcard digits.
- CAN `id-data` is ID-only; use `data` to search ID, Data, and DLC.
- When both `--id` and `--id-mode` are supplied, standard IDs must be `0x000` through `0x7FF`, and
  extended IDs must be `0x00000000` through `0x1FFFFFFF`.

<a id="instrument-side-saves"></a>

### Instrument-side saves

Use instrument-side save commands for file saving:

```powershell
.\.venv\Scripts\scopes-tool.exe save-pwd --path "\usb" --simulate --json
.\.venv\Scripts\scopes-tool.exe save-pwd --query --simulate --json
.\.venv\Scripts\scopes-tool.exe save-filename --name scope_01 --simulate --json
.\.venv\Scripts\scopes-tool.exe save-image-format --format png --simulate --json
.\.venv\Scripts\scopes-tool.exe save-image-palette --palette color --simulate --json
.\.venv\Scripts\scopes-tool.exe save-image-ink-saver --enabled false --simulate --json
.\.venv\Scripts\scopes-tool.exe save-image-factors --enabled true --simulate --json
.\.venv\Scripts\scopes-tool.exe save-image --filename "\usb\screen.png" --simulate --json
.\.venv\Scripts\scopes-tool.exe save-waveform-format --format csv --simulate --json
.\.venv\Scripts\scopes-tool.exe save-waveform-length --points 1000 --simulate --json
.\.venv\Scripts\scopes-tool.exe save-waveform-length-max --query --simulate --json
.\.venv\Scripts\scopes-tool.exe save-waveform --filename "\usb\wave.csv" --simulate --json
```

Query-capable commands require exactly `--query` or their setting argument.

- Settable image formats are `png`, `bmp`, `bmp8`, and `bmp24`; palettes are `color` and `grayscale`;
  settable waveform formats are `ascii-xy`, `csv`, and `binary`.
- Format queries may return the instrument sentinel `NONE`, normalized to canonical `none`, when the
  other file-format family is selected. Boolean settings require explicit `true|false`.
- Waveform length must be an integer of at least 100 points; the actual maximum is instrument/model
  dependent. `save-waveform-length-max` is query-only.

All quoted SAVE strings must be printable ASCII and cannot contain double quotes, controls, CR/LF, or
semicolons.

- `save-filename --name` is a base name only and also rejects path and drive separators.
- Instrument paths and explicit image/waveform file specifications may contain `/`, `\`, and `:`.
- Values are not trimmed, sanitized, escaped, or given automatic extensions.
- `save-image` and `save-waveform` require an explicit filename for agent safety and wait for `*OPC?`
  after starting the save.
- `save-image` uses a bounded 15-second timeout for this completion query and then restores the prior
  session timeout; `save-waveform` retains the current session timeout on Keysight; Tek uses a temporary
  15-second completion timeout and restores it in finally.

`save-waveform --filename ... [--source-channel N]` keeps filename-only behavior on Keysight.

- TBS2074 requires `--source-channel` in its analog channel range (1..4) and retains its existing `csv`
  format control.
- TDS2024B and TBS1052B do not expose Setup, Reference Memory, instrument-side file saves,
  current-directory controls, or storage-only settings.
- Use available instrument storage and a filename valid for the model (TBS2000 uses 8.3 names).
- TBS2074 `screenshot` retrieves native PNG with black background and no appearance controls.
- TDS2024B retains `--format bmp` over USBTMC; TBS1052B supports explicit `--format jpeg` over USBTMC,
  producing native `.jpeg` host files without a USB flash drive.
- BMP remains unsupported on that model because the programmer manual has conflicting applicability
  statements.

These commands send model-specific SAVE SCPI so the oscilloscope writes to its own current save
directory, internal storage, or attached USB storage.

- They do not create or check host-side files.
- Existing `capture`, `capture-batch`, and `screenshot` continue to retrieve bytes and write PC-side
  artifacts.
- Instrument-side save does not include results, lister, mask, multi, power, arbitrary, compliance,
  segmented, setup changes, or WMEMory export.

<a id="measurement-queries"></a>

### Measurement queries

Query read-only measurements:

```powershell
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item vpp --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item frequency --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item period --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item vavg --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item vrms --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item ac_rms --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item minimum --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item maximum --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item x_at_max --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item x_at_min --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item rise_time --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item fall_time --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item amplitude --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item top --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item base --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item overshoot --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item preshoot --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item positive_width --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item negative_width --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item duty_cycle --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item negative_duty_cycle --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item area --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item positive_edges --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item negative_edges --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item positive_pulses --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item negative_pulses --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item y_at_x --time 0 --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item time_at_edge --slope positive --occurrence 1 --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item time_at_value --level 0.5 --slope positive --occurrence 1 --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --reference-channel 2 --item phase --log-scpi
.\.venv\Scripts\scopes-tool.exe measure --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --reference-channel 2 --item delay --log-scpi
```

Query the measurement results already displayed on the front panel:

```powershell
.\.venv\Scripts\scopes-tool.exe measure-results --resource "$env:SCOPES_TOOL_RESOURCE" --json --log-scpi
```

`measure-results` is read-only and sends only `:MEASure:RESults?` after identity detection.

- It preserves the raw response; simple alternating label/value responses populate `items`, while
  statistics-style `label,current,min,max,mean,stddev,count` responses may populate `statistics_items`.
- Invalid statistics sentinels are represented as null values rather than normal measurements. It does
  not clear or install measurements, change measurement sources, or change statistics mode.
- The command is supported on 3000X and 4000X only; 2000X users should use individual `measure` queries.
  This parser is unrelated to Counter or `measure-counter`.

The separate `measure` command queries one value and does not install or
change the front-panel measurement list. Use `measure-install` when the intent
is to add a real front-panel measurement.

The measurement command accepts only the following canonical item names:

| Category | Canonical item names |
| --- | --- |
| Voltage and amplitude | `vpp`, `vavg`, `vrms`, `ac_rms`, `minimum`, `maximum`, `amplitude`, `top`, `base`, `overshoot`, `preshoot` |
| Frequency and timing | `frequency`, `period`, `x_at_max`, `x_at_min`, `rise_time`, `fall_time`, `positive_width`, `negative_width`, `duty_cycle`, `negative_duty_cycle` |
| Area | `area` (3000X/4000X) |
| Edge and pulse counts | `positive_edges`, `negative_edges`, `positive_pulses`, `negative_pulses` |
| Value and time at a point | `y_at_x`, `time_at_edge`, `time_at_value` |
| Two-channel measurements | `phase` |
| Two-channel measurements | `delay` (safe subset, 4000X only) |

- `y_at_x` requires `--time`; `time_at_value` requires `--level`; `time_at_edge` and `time_at_value`
  accept `--slope positive|negative` and `--occurrence N`, defaulting to positive occurrence 1.
  Two-channel items require `--channel` and `--reference-channel`.
- Single-channel items reject `--reference-channel`.
- The command first queries `*IDN?`, validates the analog channel or channel pair, sends one read-only
  measurement query such as `:MEASure:VPP? CHANnel1`, and performs one `:SYSTem:ERRor?` post-check.
- `delay` is intentionally limited to 4000X models because the 2000X/3000X delay query depends on
  `:MEASure:DEFine` state.
- It does not change acquisition mode, trigger settings, measurement source, measurement window, display
  state, VISA timeout, or return-to-local behavior.
- Invalid measurement sentinels such as `9.9E+37` are printed as `Value: unavailable` with `Valid: false`
  and the original raw response preserved; the CLI exits non-zero so automation does not treat the
  unavailable value as usable data.

Additional item queries:

| Category | SCPI query |
| --- | --- |
| Voltage and amplitude | `:MEASure:VRMS? DISPlay,AC,CHANnelN` |
| Voltage and amplitude | `:MEASure:VAMPlitude? CHANnelN` |
| Voltage and amplitude | `:MEASure:VTOP? CHANnelN` |
| Voltage and amplitude | `:MEASure:VBASe? CHANnelN` |
| Voltage and amplitude | `:MEASure:OVERshoot? CHANnelN` |
| Voltage and amplitude | `:MEASure:PREShoot? CHANnelN` |
| Timing | `:MEASure:XMAX? CHANnelN` |
| Timing | `:MEASure:XMIN? CHANnelN` |
| Timing | `:MEASure:PWIDth? CHANnelN` |
| Timing | `:MEASure:NWIDth? CHANnelN` |
| Timing | `:MEASure:DUTYcycle? CHANnelN` |
| Timing | `:MEASure:NDUTy? CHANnelN` |
| Area | `:MEASure:AREA? CHANnelN` (3000X/4000X) |
| Edge and pulse counts | `:MEASure:PEDGes? CHANnelN` |
| Edge and pulse counts | `:MEASure:NEDGes? CHANnelN` |
| Edge and pulse counts | `:MEASure:PPULses? CHANnelN` |
| Edge and pulse counts | `:MEASure:NPULses? CHANnelN` |
| Value and time at a point | `:MEASure:VTIMe? <time>,CHANnelN` |
| Value and time at a point | `:MEASure:TEDGe? +/-<occurrence>,CHANnelN` |
| Value and time at a point | `:MEASure:TVALue? <level>,+/-<occurrence>,CHANnelN` |
| Two-channel measurements | `:MEASure:PHASe? CHANnel<src>,CHANnel<ref>` |
| Two-channel measurements | `:MEASure:DELay? AUTO,CHANnel<src>,CHANnel<ref>` |

Collect a read-only diagnostic snapshot:

```powershell
.\.venv\Scripts\scopes-tool.exe doctor --resource "$env:SCOPES_TOOL_RESOURCE" --json --log-scpi
```

`doctor` queries `*IDN?`, backend and timeout metadata, acquisition type and
count, every analog channel's display, scale, offset, coupling, probe ratio,
and bandwidth limit, horizontal scale and position, and analog edge trigger
source, level, and slope. It performs one final `:SYSTem:ERRor?` post-check and
does not drain the full error queue.

Sweep common measurements across channels:

```powershell
.\.venv\Scripts\scopes-tool.exe measure-sweep --resource "$env:SCOPES_TOOL_RESOURCE" --channel all --items vpp,frequency,period,vrms --json --log-scpi
.\.venv\Scripts\scopes-tool.exe measure-sweep --resource "$env:SCOPES_TOOL_RESOURCE" --channel all --items vpp,frequency,period,vrms,rise_time,fall_time --pair 1:2 --pair-items phase,delay --json --log-scpi
```

`measure-sweep` defaults to `--channel all` and `--items vpp,frequency,period,vrms`.

- Repeat `--channel` for explicit channels, or add `--pair SRC:REF` with `--pair-items phase,delay` for
  pair measurements.
- Each measurement record preserves validity, value, unit, raw response, reason, SCPI command, and system
  error result.
- Invalid sentinels or per-item query errors do not stop the sweep; the command returns non-zero after
  completing if any invalid or error records were observed.

<a id="measurement-and-capture-workflows"></a>

### Measurement and capture workflows

Log a finite batch of measurements:

```powershell
.\.venv\Scripts\scopes-tool.exe measure-log --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --items vpp,frequency --count 10 --interval-seconds 1 --log-scpi
.\.venv\Scripts\scopes-tool.exe measure-log --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --channel 2 --items vpp,frequency --pair 1:2 --pair-items phase --count 5 --output-dir data\measure_logs\ch1_ch2 --log-scpi
```

`measure-log` is a finite read-only measurement logger.

- It requires `--count` or `--duration-seconds` so an agent cannot accidentally start an unbounded
  recorder.
- It defaults to `--channel all`, `--items vpp,frequency`, `--pair-items phase,delay`, and
  `--interval-seconds 1.0`; pair measurements run only when `--pair SRC:REF` is supplied.
- The command opens one session, queries `*IDN?`, validates channels and measurement items, then writes
  `measurements.csv`, `manifest.json`, and `scpi.log` under `data/measure_logs/YYYY-MM-DD-HH-mm-ss`
  unless `--output-dir` is supplied.
- The output directory must not exist or must be empty.

Each CSV row contains `timestamp_iso`, `elapsed_seconds`, one column per requested measurement, and `NaN`
for invalid measurement sentinels or per-item query failures.

- One `:SYSTem:ERRor?` post-check is read after each row and recorded in the manifest.
- With `--stop-on-error`, the command stops after the row that reports an instrument error, leaves
  existing files in place, and returns non-zero.
- It does not send `*RST`, change acquisition mode, wait for a trigger, change timeout defaults, use
  background threads, or perform return-to-local behavior.
- `Ctrl+C` preserves previously completed rows, does not commit a partially collected row, writes
  manifest status `interrupted`, and returns `130`.

Measure one value until a condition matches:

```powershell
.\.venv\Scripts\scopes-tool.exe measure-until --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --item vpp --operator gt --threshold 3.3 --timeout-seconds 600 --interval-seconds 1
```

`measure-until` queries one existing non-parameterized single-channel measurement without controlling
acquisition or trigger state.

- Each successful query is followed by one system-error check and is persisted before reporting.
- Invalid measurement sentinels are written as `NaN` and remain non-matching.
- A matching committed sample exits successfully; an unmet timeout returns exit code `1` with
  `condition_timeout`.
- Direct CLI artifacts default to `data/measure_until/<timestamp>`.
- Dry-run shows one representative measurement query and one `:SYSTem:ERRor?` without opening VISA or
  writing files.
- See [`Core Integration`](../core/integration.md#measure-until-condition-v1).

Capture exact acquisitions that meet one waveform condition:

```powershell
.\.venv\Scripts\scopes-tool.exe capture-until --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --channel 2 --condition-channel 1 --points 1000 --format byte --metric max --operator gt --threshold 1.5 --count 3 --timeout-seconds 60 --interval-seconds 0
```

`capture-until` evaluates one selected analog condition channel from the already-retrieved waveform.

- The source condition is one metric and comparison, but a match writes the same acquisition for every
  selected channel through the normal waveform CSV and metadata format. It never performs a second
  capture after a match.
- Non-matches create no waveform or metadata artifacts and are not kept as waveform history.

`--count` is the number of matching acquisitions to save, defaults to `1`, and accepts `1..255` as a
Scopes Tool product limit.

- One positive finite timeout covers the entire workflow and is not reset by a match.
- A partial `condition_timeout` keeps earlier `match_NNN.csv` and `match_NNN_meta.json` artifacts,
  returns exit code `1`, and reports both matching and total capture counts.
- Direct CLI output defaults to `data/capture_until/<timestamp>` and also contains `manifest.json` and
  `scpi.log`.
- The workflow uses current waveform retrieval behavior; it does not configure or wait for a trigger.
  Dry-run shows one representative capture only.
- See [`Core Integration`](../core/integration.md#capture-until-v1).

Monitor a finite repeated capture session:

```powershell
.\.venv\Scripts\scopes-tool.exe capture-monitor --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --channel 2 --points 1000 --format byte --count 2000 --interval-seconds 0 --retention-points 250000
```

`capture-monitor` keeps at most `--retention-points` samples per channel in RAM.

- The default is `250000`; the value must be at least one capture and an integer multiple of `--points`.
  Overflow drops the oldest complete capture chunk.
- Maximum, minimum, peak-to-peak, and absolute-maximum statistics still cover every observed sample,
  including samples from dropped chunks.

Repeated captures are separate acquisitions.

- Each chunk's `time_s` is local, and acquisition or communication gaps may exist between chunks; the
  global sample index is an ordering axis, not continuous time.
- With saving enabled, only the final retained window is written to `retained_waveforms.csv` together
  with `manifest.json` and `scpi.log`; dropped history is not persisted.
- The CSV keeps capture boundaries, global and local sample indexes, local time, and one value column per
  channel. `--no-save` creates no workflow result artifacts.
- When a saved run is cancelled after at least one capture, the stopped retained window is written while
  status remains cancelled or interrupted; cancellation before the first capture creates no empty
  waveform CSV.
- See [`Core Integration`](../core/integration.md#capture-monitor-v1).

Run a finite triggered measurement loop:

```powershell
.\.venv\Scripts\scopes-tool.exe triggered-measure-loop --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --channel 2 --items vpp,frequency --pair 1:2 --pair-items phase --count 100 --trigger-timeout-seconds 5 --interval-seconds 0
```

Each cycle sends `Single`, waits for acquisition completion through the existing trigger-wait path,
queries the selected measurements, checks the instrument error queue once, and persists the completed
cycle before reporting progress.

- Invalid measurement sentinels are written as `NaN`; query, transport, parsing, system-error, and
  trigger-timeout failures are fail-fast.
- The command writes `measurements.csv`, `manifest.json`, and `scpi.log` under
  `data/triggered_measure_loops/<timestamp>` unless direct CLI supplies `--output-dir`.
- `--dry-run` shows one representative cycle and never opens VISA or writes runtime artifacts.
- See [`Core Integration`](../core/integration.md#triggered-measurement-loop-v1).

Run a finite triggered waveform capture series:

```powershell
.\.venv\Scripts\scopes-tool.exe triggered-capture-series --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --points 1000 --format byte --count 10 --trigger-timeout-seconds 5 --interval-seconds 0
```

Each cycle sends `Single`, waits for the current acquisition to complete using the existing trigger-wait
path, captures the requested waveform channels, writes CSV and metadata, checks the instrument error
queue once, commits the manifest, and then reports progress.

- It uses the trigger configuration already present on the oscilloscope and never configures or forces a
  trigger.
- Direct CLI defaults to `data/triggered_capture_series/<timestamp>`; dry-run shows one representative
  cycle without opening VISA or writing artifacts.
- See [`Core Integration`](../core/integration.md#triggered-capture-series-v1).

<a id="generic-sequence"></a>

### Generic Sequence

Run a Generic Sequence v1 document:

```powershell
.\.venv\Scripts\scopes-tool.exe sequence --dry-run --json --file workflow.json
.\.venv\Scripts\scopes-tool.exe sequence --simulate --file workflow.json --output-dir data\sequence-run
.\.venv\Scripts\scopes-tool.exe sequence --resource "$env:SCOPES_TOOL_RESOURCE" --file workflow.json
```

`sequence` accepts strict JSON version 1 and executes a positive finite `loop_count` over ordered
`steps`. A minimal `workflow.json`:

```json
{
  "version": 1,
  "loop_count": 1,
  "steps": [
    {"action": "measure", "parameters": {"channel": 1, "item": "vpp"}}
  ]
}
```

Validate it without opening a scope, then run it against the simulator
without writing result files:

```powershell
.\.venv\Scripts\scopes-tool.exe sequence --dry-run --json --file workflow.json
.\.venv\Scripts\scopes-tool.exe sequence --simulate --json --file workflow.json --no-save
```

- Supported actions are `wait`, `single`, `wait-trigger`, `measure`, `capture`, `screenshot`, and
  `cleanup`.
- Documents support `1..255` steps, `loop_count` `1..255`, and at most 65,025 total step executions.
- At most 10 steps per loop may be `capture` or `screenshot` in total; at 255 loops this naturally
  permits at most 2,550 such executions. These are Scopes Tool product limits, not oscilloscope hardware
  limits.
- `wait-trigger` waits for an acquisition already started by an earlier `single`; it does not arm or
  force a trigger.
- Execution is single-threaded and fail-fast, and cancellation never runs cleanup automatically.
- By default saving remains enabled and every runtime run writes `manifest.json` and `scpi.log`; capture
  and screenshot files use deterministic loop/step paths.
- With `--no-save` (`save_results=false`) no host-side run directory, manifest, or `scpi.log` is created
  and `files` is empty; this mode is not supported when the document contains `capture` or `screenshot`
  steps.
- `--log-scpi` remains a diagnostic echo to stderr and does not create a log file when saving is
  disabled.
- Dry-run validates the whole document without opening VISA or writing runtime artifacts.
- See [`Core Integration`](../core/integration.md#generic-sequence-v1) for the complete public schema and
  semantics.

<a id="smoke-check-and-waveform-capture"></a>

### Smoke check and waveform capture

Run a capture-safe smoke check:

```powershell
.\.venv\Scripts\scopes-tool.exe smoke --resource "$env:SCOPES_TOOL_RESOURCE" --json --log-scpi
```

`smoke` writes `report.json`, `scpi.log`, `capture.csv`, `capture_meta.json`, and `screen.png` under
`data/hardware_smoke/YYYY-MM-DD-HH-mm-ss`, appending `-2`, `-3`, and so on if a default directory already
exists.

- Use `--output-dir DIR` to choose a directory; it must not exist or must be empty.
- The default flow runs a doctor snapshot, queries CH1 `vpp` and `vrms`, captures CH1 BYTE waveform data
  at 1000 points, captures a black-background screenshot, and performs a final system error post-check.
- The Smoke report uses schema version `2`; its capture CSV, metadata, and nested capture summary retain
  the selected `vertical_unit`. For Keysight, invalid measurement sentinels are warnings. For Tektronix
  Smoke, invalid measurements fail.
- Measurement warnings 540–549 are accepted only for valid finite values with a complete status cohort
  containing only these warnings and no other SESR error bits besides Execution bit 4; native diagnostics
  are retained.
- Capture, screenshot, backend, output, or system-error failures make the command return non-zero.

Capture waveform data:

```powershell
.\.venv\Scripts\scopes-tool.exe capture --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --points 1000 --log-scpi
.\.venv\Scripts\scopes-tool.exe capture --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --points 10000 --csv data\ch1.csv --log-scpi
.\.venv\Scripts\scopes-tool.exe capture --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --points 1000 --csv data\ch1.csv --plot data\ch1.png --log-scpi
.\.venv\Scripts\scopes-tool.exe capture --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --points 1000 --format word --csv data\ch1_word.csv --log-scpi
.\.venv\Scripts\scopes-tool.exe capture --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --channel 2 --points 1000 --csv data\ch1_ch2.csv --log-scpi
.\.venv\Scripts\scopes-tool.exe capture --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --channel 2 --points 1000 --csv data\ch1_ch2.csv --allow-time-axis-tolerance --log-scpi
.\.venv\Scripts\scopes-tool.exe capture --resource "$env:SCOPES_TOOL_RESOURCE" --channel all --points 1000 --csv data\all_channels.csv --log-scpi
.\.venv\Scripts\scopes-tool.exe capture --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --points 1000 --wait-trigger --trigger-timeout-ms 5000 --trigger-poll-interval-ms 100 --log-scpi
.\.venv\Scripts\scopes-tool.exe capture --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --points 1000 --wait-trigger --trigger-timeout-ms 5000 --force-trigger-on-timeout --log-scpi
```

The capture command supports BYTE and WORD waveform formats with 1000, 5000, and 10000 requested points.

- BYTE remains the default.
- WORD capture sets `:WAVeform:BYTeorder MSBFirst` and `:WAVeform:UNSigned ON` before reading data.
- Capability flags describe the runtime-supported and guarded feature surface.
- Repeat `--channel` to capture multiple analog channels sequentially in one session.
- Use `--channel all` to capture every analog channel reported by the detected model capability profile;
  this does not query or filter by displayed channels.
- Multi-channel CSV output uses the first channel's `time_s` axis and writes vertical columns in
  requested order, such as `time_s,ch1_v,ch2_a`.
- Volts use the `_v` suffix and amps use `_a`; channels may use mixed vertical units in one CSV.
- `--channel all` cannot be combined with explicit channel numbers.
- Duplicate channels and channels outside the detected model capabilities are rejected before waveform
  SCPI is sent.
- If the captured channel time axes or sample counts do not match, the command fails instead of writing a
  misleading aligned CSV.
- For `capture` only, `--allow-time-axis-tolerance` keeps sample count checks strict but allows a small
  multi-channel time-axis drift when every non-canonical channel is within half of CH1's sample interval
  at every point when CH1 is included.
- The CSV still writes only the canonical `time_s` axis; the command does not interpolate or resample.
- Metadata and `--json` output include the canonical channel, max allowed delta, and per-channel max
  observed delta when the opt-in tolerance is enabled.
- If `--csv` is omitted, the CLI writes to `data/YYYY-MM-DD-HH-mm-ss.csv` using the `UTC+8` timezone. If
  `--csv PATH` is provided, it writes exactly to that path.
- Metadata JSON defaults to the same stem with `_meta.json` beside the CSV.
  Use `--meta <PATH>` to choose the metadata JSON path explicitly:

```powershell
.\.venv\Scripts\scopes-tool.exe capture --channel 1 --points 1000 --csv data\ch1.csv --meta data\ch1_meta.json --simulate --json
```
- Single-channel metadata keeps the existing top-level `channel` and `actual_points` fields and records
  the capture's `vertical_unit` as `"V"` or `"A"`.
- Multi-channel metadata has top-level IDN, resource, model, series, format, and requested point fields
  plus ordered `channels` entries containing each channel number, its `vertical_unit`, actual point
  count, preamble, and WORD byte-order fields where applicable.
- No host-side voltage/current conversion is performed; waveform preamble scaling is interpreted in the
  selected channel unit. The command performs one `:SYSTem:ERRor?` post-check.
- It does not change VISA timeout, acquisition mode, waveform point mode, or return-to-local behavior.
- If the CSV or metadata file cannot be written because it is open in another program or the folder is
  not writable, the CLI reports a plain `error:` message instead of a Python traceback.

`capture --wait-trigger` is an explicit state-changing triggered capture mode.

- It sends `:SINGle`, then polls only `:OPERegister:CONDition?` before waveform readout.
  `--trigger-timeout-ms` is required with `--wait-trigger`.
- `--trigger-poll-interval-ms` defaults to 100 ms and must be less than or equal to the timeout.
- `--force-trigger-on-timeout` is valid only with `--wait-trigger`; after the first finite wait times out
  it sends `:TRIGger:FORCe`, then repeats the same finite poll window before capture. The command does
  not use `:TRIGger:STATus?` or `*OPC?`.
- For DSO-X 2000X/3000X/4000X models, operation-condition classification uses the Operation Status
  Condition Run bit: Run set indicates acquisition in progress, and Run clear indicates completion.
- An unclassified operation-condition state on other series does not authorize waveform capture.

Triggered capture JSON adds `result.trigger`.

- Outcomes are `natural`, `forced`, `timeout`, or `unknown`. Only `natural` and `forced` write waveform
  artifacts.
- `timeout`, unsupported poll query, parse failure, or unclassified operation condition state returns
  non-zero, writes no capture artifacts, records raw poll values in `raw_values` and `condition_values`,
  and still performs one `:SYSTem:ERRor?` post-check when possible.
- Unsupported live operation-condition values remain unclassified and do not allow capture.

Capture a finite waveform batch:

```powershell
.\.venv\Scripts\scopes-tool.exe capture-batch --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --points 1000 --format byte --count 3 --interval-seconds 1 --log-scpi
.\.venv\Scripts\scopes-tool.exe capture-batch --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --channel 2 --points 1000 --format word --count 2 --output-dir data\captures\ch1_ch2_batch --log-scpi
.\.venv\Scripts\scopes-tool.exe capture-batch --resource "$env:SCOPES_TOOL_RESOURCE" --channel all --points 1000 --count 2
```

Periodic Capture is the product-facing workflow name; its CLI machine-facing
command remains `capture-batch`. See
[`Core Integration`](../core/integration.md#periodic-capture-v1) for the
complete v1 semantics.

`capture-batch` is a conservative finite batch capture command.

- `--count` is required and must be a positive integer.
- `--interval-seconds` defaults to `0` and must be a finite non-negative number.
- When non-zero, the wait begins after the previous capture artifacts and manifest are persisted and
  reporting is complete; it is not an absolute wall-clock cadence.
- The command opens one VISA session, queries `*IDN?`, validates the detected capabilities, channels,
  point count, and waveform format, then repeats the existing waveform capture APIs the requested number
  of times.
- It performs one `:SYSTem:ERRor?` post-check after each capture.

If `--output-dir` is omitted, output is written under `data/captures/YYYY-MM-DD-HH-mm-ss` using the
`UTC+8` timezone.

- If that default directory already exists, the CLI appends `-2`, `-3`, and so on to avoid overwriting
  prior data.
- If `--output-dir DIR` is provided, `DIR` must not exist or must be empty. This prevents new captures
  from being mixed with old files.

Each batch capture writes `waveform_0001.csv`, `waveform_0001_meta.json`, and so on, using a sequence
width of at least four digits.

- The run directory also contains `manifest.json` with run parameters, IDN fields, capture file paths,
  actual point counts, and system error results, plus `scpi.log`.
- For `capture-batch`, `scpi.log` is always written; `--log-scpi` additionally echoes the same package
  SCPI debug log to stderr for live hardware checks.

If a post-capture system error is reported, the command leaves the already
written capture files and manifest in place, stops the remaining captures, and
returns non-zero. If interrupted from Python control flow, it writes a best
effort manifest with status `interrupted` and returns `130`.

<a id="additional-controls"></a>

### Additional controls

Cursor, holdoff, autoscale, setup, FFT, and Math controls, grouped by the
Keysight series each example applies to. Do not copy a 2000X/3000X-only or
4000X-only example onto another series; to try an example without hardware,
replace `--resource "$env:SCOPES_TOOL_RESOURCE"` with
`--simulate --json --model <MODEL_ID>` for a model in that group:

```powershell
# All registered Keysight series (2000X, 3000X, 4000X)
.\.venv\Scripts\scopes-tool.exe cursor --resource "$env:SCOPES_TOOL_RESOURCE" --query --log-scpi
.\.venv\Scripts\scopes-tool.exe cursor --resource "$env:SCOPES_TOOL_RESOURCE" --source-channel 1 --x1 0 --log-scpi
.\.venv\Scripts\scopes-tool.exe cursor --resource "$env:SCOPES_TOOL_RESOURCE" --source-channel 1 --y2 0.5 --log-scpi
.\.venv\Scripts\scopes-tool.exe cursor --resource "$env:SCOPES_TOOL_RESOURCE" --source-channel 1 --x1 0 --x2 1e-3 --y1 0 --y2 0.5 --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-holdoff --resource "$env:SCOPES_TOOL_RESOURCE" --query --json --log-scpi
.\.venv\Scripts\scopes-tool.exe trigger-holdoff --resource "$env:SCOPES_TOOL_RESOURCE" --seconds 1e-6 --log-scpi
.\.venv\Scripts\scopes-tool.exe autoscale --resource "$env:SCOPES_TOOL_RESOURCE" --source-channel 1 --source-channel 2 --log-scpi
.\.venv\Scripts\scopes-tool.exe setup-save --resource "$env:SCOPES_TOOL_RESOURCE" --slot 1 --log-scpi
.\.venv\Scripts\scopes-tool.exe setup-recall --resource "$env:SCOPES_TOOL_RESOURCE" --file "\usb\setup.scp" --log-scpi
.\.venv\Scripts\scopes-tool.exe fft --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --source-channel 1 --units decibel --window hanning --center-hz 1000 --span-hz 10000 --display on --log-scpi
.\.venv\Scripts\scopes-tool.exe fft --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --source-channel 1 --display off --log-scpi
.\.venv\Scripts\scopes-tool.exe fft --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --query --log-scpi
.\.venv\Scripts\scopes-tool.exe math-display --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --on --log-scpi
.\.venv\Scripts\scopes-tool.exe math-display --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --query --json --log-scpi
.\.venv\Scripts\scopes-tool.exe math-vertical --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --scale 2 --offset 0.5 --log-scpi
.\.venv\Scripts\scopes-tool.exe math-vertical --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --range 8 --offset 0 --log-scpi
.\.venv\Scripts\scopes-tool.exe math-vertical --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --query --json --log-scpi
.\.venv\Scripts\scopes-tool.exe math-operator --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --operation subtract --source1 channel1 --source2 channel2 --log-scpi
.\.venv\Scripts\scopes-tool.exe math-operator --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --query --json --log-scpi
.\.venv\Scripts\scopes-tool.exe math-transform --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --operation integrate --source channel1 --input-offset 0 --log-scpi
.\.venv\Scripts\scopes-tool.exe math-transform --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --operation linear --source channel1 --gain 2 --linear-offset -1 --log-scpi
.\.venv\Scripts\scopes-tool.exe math-transform --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --query --json --log-scpi
.\.venv\Scripts\scopes-tool.exe math-filter --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --operation low-pass --source channel1 --cutoff-hz 1000000 --log-scpi
.\.venv\Scripts\scopes-tool.exe math-filter --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --query --json --log-scpi

# 3000X and 4000X only
.\.venv\Scripts\scopes-tool.exe measure-stats --resource "$env:SCOPES_TOOL_RESOURCE" --channel 1 --items vpp,frequency --mode all --reset --log-scpi

# 2000X and 3000X only (not 4000X)
.\.venv\Scripts\scopes-tool.exe math-composite-source --resource "$env:SCOPES_TOOL_RESOURCE" --operation subtract --source1 channel1 --source2 channel2 --log-scpi
.\.venv\Scripts\scopes-tool.exe math-composite-source --resource "$env:SCOPES_TOOL_RESOURCE" --query --json --log-scpi
.\.venv\Scripts\scopes-tool.exe math-visualization --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --operation magnify --source composite --log-scpi
.\.venv\Scripts\scopes-tool.exe math-visualization --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --operation trend --source channel1 --source2 channel2 --measurement vratio --log-scpi

# 4000X only
.\.venv\Scripts\scopes-tool.exe fft --resource "$env:SCOPES_TOOL_RESOURCE" --function 2 --source-channel 1 --fft-operation fft-phase --start-hz 100 --stop-hz 1000000 --gate zoom --phase-reference display --detection-type average --detection-points 4096 --log-scpi
.\.venv\Scripts\scopes-tool.exe math-filter --resource "$env:SCOPES_TOOL_RESOURCE" --function 2 --operation average --source math1 --average-count 64 --log-scpi
.\.venv\Scripts\scopes-tool.exe math-visualization --resource "$env:SCOPES_TOOL_RESOURCE" --function 2 --operation max-hold --source math1 --log-scpi
.\.venv\Scripts\scopes-tool.exe math-visualization --resource "$env:SCOPES_TOOL_RESOURCE" --function 2 --operation trend --measurement-slot 3 --log-scpi
.\.venv\Scripts\scopes-tool.exe math-visualization --resource "$env:SCOPES_TOOL_RESOURCE" --function 2 --query --json --log-scpi
.\.venv\Scripts\scopes-tool.exe math-clear --resource "$env:SCOPES_TOOL_RESOURCE" --function 1 --log-scpi
```

`cursor` also accepts `--auto-timebase` (widen the horizontal scale before
setting X cursors that fall outside the visible range) and `--auto-vertical`
(adjust the source channel's vertical scale/offset before setting Y cursors
when needed). Both are opt-in; without them the current scales are kept:

```powershell
.\.venv\Scripts\scopes-tool.exe cursor --source-channel 1 --x1 0 --x2 1e-3 --auto-timebase --simulate --json
.\.venv\Scripts\scopes-tool.exe cursor --source-channel 1 --y1 0 --y2 0.5 --auto-vertical --simulate --json
```

`measure-stats --max-count` accepts integers from 2 through 2000 and uses the
instrument's `:MEASure:STATistics:MCOUnt` setting. The CLI command remains the
existing rebuild-and-query workflow; the WebUI exposes the independent
instrument statistics settings without clearing installed measurements.
`--settle-seconds <SECONDS>` optionally waits that long (non-negative) after
rebuilding the measurements before querying statistics:

```powershell
.\.venv\Scripts\scopes-tool.exe measure-stats --channel 1 --items vpp --settle-seconds 0 --simulate --json
```

`autoscale` accepts repeatable `--source-channel`, plus
`--acquire-mode normal|current` and `--channels all|displayed` to select the
acquisition mode and channel set used by the autoscale:

```powershell
.\.venv\Scripts\scopes-tool.exe autoscale --acquire-mode normal --channels displayed --simulate --json
.\.venv\Scripts\scopes-tool.exe autoscale --acquire-mode current --channels all --dry-run --json
```

Math commands share these conventions unless a command below says otherwise:
they do not automatically enable Math display, change vertical settings
(except `math-vertical` itself), run autoscale, install or modify
measurements, change acquisition state, probe licenses, calculate host-side
waveforms, or export waveform data. Reference waveform, bus, and digital
sources remain unsupported, and license availability remains subject to the
live instrument error queue.

The existing `fft`, `math-display`, `math-vertical`, `math-operator`, and `math-transform`,
`math-filter`, `math-visualization`, and `math-clear` commands use the model's instrument-side Math
function layout.

- 2000X and 3000X models have one unindexed `:FUNCtion` subsystem and require `--function 1`.
- 4000X models use indexed `:FUNCtion1` through `:FUNCtion4` slots and accept `--function 1..4`.
- The global `math-composite-source` command is available only on 2000X/3000X and does not take
  `--function`.

The existing `fft` command retains its basic 2000X/3000X magnitude behavior and defaults to
`--fft-operation fft`.

- On 4000X, `--fft-operation fft-phase` selects FFT Phase.
- `--window` accepts `rectangular`, `hanning`, `flattop`, `bharris`, and
  `bartlett`; `--units` accepts `decibel` and `vrms`; `--display` accepts
  `on` and `off`. See `fft --help` for the full parser list.
- The 4000X-only optional controls are `--start-hz`, `--stop-hz`, `--gate`, `--phase-reference`,
  `--detection-type`, and `--detection-points`. `--gate` accepts `none` and
  `zoom`; `--phase-reference` accepts `trigger` and `display`;
  `--detection-type` accepts `off`, `sample`, `positive-peak`,
  `negative-peak`, `normal`, and `average`.
- Center/span and start/stop cannot be mixed in one configure request. Phase reference is accepted only
  with FFT Phase.
- `--units` applies only to magnitude FFT and must be omitted for FFT Phase.
- `fft --query` additionally reports `start_hz`, `stop_hz`, `gate`, `detection_type`, `detection_points`,
  `bin_size_hz`, `sample_rate_hz`, `resolution_bandwidth_hz`, and a nullable `phase_reference` on 4000X.
- The command does not automatically enable Math display, configure Zoom or timebase, run autoscale, or
  change acquisition state.
- The derived query fields are instrument readbacks, not host-side FFT results.

The supported per-series Math operation matrix is documented in
`../core/supported-models.md`. Math is instrument-side only. Bus timing and
bus state are not supported because MSO/digital-channel support is not enabled.
No Math command performs host-side waveform calculation.

`math-display` requires exactly one of `--on`, `--off`, or `--query`.

- `math-vertical` query mode cannot include setters.
- Configure mode requires `--scale`, `--range`, or `--offset`; scale and range are mutually exclusive,
  while either may be combined with offset.
- Vertical configuration does not automatically enable Math display, and the tool does not run autoscale.
- Instrument firmware may recalculate vertical scaling when Math display changes from OFF to ON.
- To preserve explicit vertical settings, run `math-display --function N --on` before applying the
  desired `math-vertical` scale, range, or offset setters.
- Enabling one 4000X Math slot does not actively disable another slot; any single-visible-slot behavior
  is managed by the instrument.
- Math display and vertical commands do not configure Math operations or sources, probe licenses, or
  calculate host-side Math.

`math-operator` configures or queries one instrument-side dual-source Math operator.

- Configure requires `--operation`, `--source1`, and `--source2`; query mode cannot include those
  options.
- The operator accepts `add`, `subtract`, `multiply`, and `divide`.
- Source1 and source2 must both be canonical analog channels `channel1` through `channel4` supported by
  the selected model.
- It does not automatically enable Math display, alter Math vertical settings, perform autoscale,
  calculate host-side waveforms, or probe licenses.
- Other Math operations and reference, Math, bus, digital, external, or expression sources are not
  supported.
- License availability remains subject to the live instrument error queue.

`math-transform` configures or queries one instrument-side, single-source Math transform.

- Supported operations are `differentiate`, `integrate`, `sqrt`, `absolute`, `square`, `ln`, `log10`,
  `exp`, `exp10`, and `linear`.
- Configure requires `--operation` and `--source`; sources include canonical analog channels `channel1`
  through `channel4` within the selected model's channel count.
- 2000X/3000X additionally accept `composite`, while 4000X accepts only a lower-numbered `math1` through
  `math3` source for the selected destination function. `--input-offset` is optional only for
  `integrate`.
- `--gain` and `--linear-offset` are optional only for `linear`; omitting them preserves the instrument's
  current values.
- Query mode cannot include configure options and conditionally reads integrate or linear parameters
  after identifying the current operation. It reports an error, without changing state, when the current
  operation is not a supported transform.

`math-composite-source` configures or queries the global 2000X/3000X `g(t)` source.

- Configure requires `--operation`, `--source1`, and `--source2`; supported operations are `add`,
  `subtract`, and `multiply`, and both sources must be supported analog channels. `divide` is not
  accepted. Query is exclusive with configure options.
- The canonical `composite` value is accepted by `math-transform`, `math-filter`, and supported
  `math-visualization` operations; it is not accepted by `math-operator` or as source2. GOFT is not
  exposed on the public 4000X path.

`math-filter` configures or queries an instrument-side, single-source Math filter.

- `low-pass` and `high-pass` are available on 2000X, 3000X, and 4000X and optionally accept a positive
  finite `--cutoff-hz`.
- The 4000X path also supports `average` with an optional power-of-two `--average-count` from 2 through
  65536, `smooth` with optional odd `--smooth-points` of at least 3, and `envelope` without an additional
  parameter.
- Sources reuse the single-source contract: analog channels on every series, `composite` on 2000X/3000X,
  and a lower-numbered Math function on 4000X.
- Query first reads operation and source, then reads only the parameter applicable to the current filter.
- Oversized integers that cannot be safely serialized are rejected as parameter errors.
- `math-clear --function N` is available only on 4000X and clears the selected Math accumulation without
  querying its operation or waiting for completion.

`math-visualization` configures or queries instrument-side visualization waveforms.

- All registered Keysight series support `magnify` and `trend`; 4000X also supports `maximum`, `minimum`,
  `peak`, `max-hold`, and `min-hold`.
- Non-Trend operations require one source and reuse the single-source rules: analog channels on all
  series, `composite` on 2000X/3000X, and a lower-numbered Math function on 4000X.
- For 2000X/3000X, Trend requires an analog `--source` and one canonical `--measurement`; only `vratio`
  also requires analog `--source2`.
- For 4000X, Trend instead requires `--measurement-slot 1..10`, rejects source options, and assumes that
  the compatible measurement is already installed in that slot.
- Query preserves raw operation, source, and measurement readbacks and does not issue source queries for
  4000X Trend.

`math-clear` applies to 4000X `average`, `max-hold`, and `min-hold`
accumulations. It does not inspect the current operation before issuing the
indexed clear command.

These commands are explicit user actions and are never called by `doctor`,
`smoke`, or `acquisition-check`. Some change front-panel state, such as cursor,
holdoff, autoscale, setup, FFT, Math display/vertical controls, and front-panel
measurement statistics.

`capture-batch` intentionally does not change acquisition mode, wait
for a trigger, poll for acquisition completion, change VISA timeout defaults,
perform return-to-local behavior, start background threads, or run an infinite
recorder loop.

<a id="screenshots"></a>

### Screenshots

Capture the current oscilloscope screen as an image file:

```powershell
.\.venv\Scripts\scopes-tool.exe screenshot --resource "$env:SCOPES_TOOL_RESOURCE" --log-scpi
.\.venv\Scripts\scopes-tool.exe screenshot --resource "$env:SCOPES_TOOL_RESOURCE" --output data\screen.png --log-scpi
.\.venv\Scripts\scopes-tool.exe screenshot --resource "$env:SCOPES_TOOL_RESOURCE" --background white --log-scpi
.\.venv\Scripts\scopes-tool.exe screenshot --resource "$env:SCOPES_TOOL_RESOURCE" --format png --output data\screen.png --log-scpi
.\.venv\Scripts\scopes-tool.exe screenshot --resource "$env:SCOPES_TOOL_RESOURCE" --format bmp --output data\screen.bmp --log-scpi
.\.venv\Scripts\scopes-tool.exe screenshot --resource "$env:SCOPES_TOOL_RESOURCE" --format bmp8bit --ink-saver false --palette grayscale --layout landscape --output data\screen-8bit.bmp --log-scpi
.\.venv\Scripts\scopes-tool.exe screenshot --resource "$env:SCOPES_TOOL_RESOURCE" --query-hardcopy --json --log-scpi
```

The `screenshot` command first queries `*IDN?`, sets `:HARDcopy:INKSaver` for the requested image
background, reads the current screen with `:DISPlay:DATA? PNG, COLor`, restores the previous ink saver
setting, and performs one `:SYSTem:ERRor?` post-check.

- The default background is black, matching the oscilloscope screen; `--background white` enables the
  inverted white-background hardcopy style.
- If `--output` is omitted, the CLI writes to `data/YYYY-MM-DD-HH-mm-ss.png` using the `UTC+8` timezone.
- The command validates that the returned bytes have a PNG signature.
- Because screen images are larger than normal query responses, screenshot capture temporarily sets the
  VISA timeout to 10000 ms for the image transfer and restores the previous timeout afterward.
- It does not change acquisition state, trigger settings, display state, the default timeout, or
  return-to-local behavior.

On a 4000X profile, `--format png|bmp|bmp8bit` uses `:HCOPY:SDUMp:DATA? <format>` and validates the
returned PNG or BMP signature.

- PNG output uses `.png`; BMP and BMP8bit output use `.bmp`.
- An explicit output path with the wrong extension is rejected before opening the backend.
- `--ink-saver true|false`, `--palette color|grayscale|none`, and `--layout landscape|portrait` send the
  corresponding hardcopy settings before the image query. These explicit settings remain in instrument
  state.
- When `--ink-saver` is omitted, the existing background-based temporary ink saver behavior is preserved.

`--query-hardcopy` is query-only: it returns canonical area, ink saver, palette, layout, and format state
with raw readbacks, captures no image bytes, and creates no artifact.

- It cannot be combined with capture or setting options.
- Screenshot format support is not exposed on 2000X or 3000X profiles; their existing PNG screenshot
  behavior is unchanged.
- Printer jobs, hardcopy area selection, and network printer support are outside screenshot format
  support.
- Instrument-side image saving is a separate instrument-side save workflow and does not change
  screenshot's PC-side byte retrieval behavior.

## Tests

Normal tests are hardware-free:

```powershell
New-Item -ItemType Directory -Force .tmp_tests | Out-Null
.\.venv\Scripts\python.exe -m pytest -q --basetemp .tmp_tests\full
```

This runs the repository hardware-free tests, including `tests/core`,
`tests/cli`, `tests/webui`, and `tests/tooling`.

For a filtered hardware-free run, target one area directly:

```powershell
.\.venv\Scripts\python.exe -m pytest tests/cli -q --basetemp .tmp_tests\cli
```

Always pass a repository-local `--basetemp`; the default Windows user Temp
directory can hit shared-temp permission conflicts.

Real instrument checks are manual.

- Start with `--dry-run --json`, then `--simulate --json`, and only use an explicit
  `--resource <RESOURCE>` or `SCOPES_TOOL_RESOURCE` after an operator selects the instrument. Live worker
  startup requires `--live --resource <RESOURCE>`.
- Live checks should begin with USB communication verification before running state-changing or
  artifact-writing commands.

## Real-Instrument Checks

The public test baseline is the hardware-free pytest suite. Real-instrument
checks are opt-in and should cover representative workflows for the target
instrument model and transport:

- `identify` and `check-error` for communication and error-queue behavior.
- Read-only measurement and diagnostic commands before configuration changes.
- Channel, acquisition, timebase, trigger, setup, and autoscale commands only
  when changing instrument state is acceptable.
- Waveform, screenshot, smoke, batch capture, and measurement logging commands
  with explicit output paths.

Do not scan or rotate through resources inside an active live workflow. Use one
explicit resource selected by the operator for the whole workflow.

The maintained live validation scripts use System VISA when `-Backend` is not
specified. Pass `-Backend "@py"` to run the same validation with pyvisa-py:

```powershell
# System VISA (default)
.\scripts\live-cli-check.ps1 -Target keysight-dsox4034a -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE

# pyvisa-py
.\scripts\live-cli-check.ps1 -Target keysight-dsox4034a -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE -Backend "@py"
```

System VISA and pyvisa-py are separate backend selections for each live
validation run.

All six live validation runners default to minimal artifact generation.

- Normal CLI stdout/stderr and per-invocation JSON are validated in memory rather than written to disk.
- Required waveform, screenshot, and workflow test files are created only for validation and cleaned up
  after their checks.
- After either PASS or FAIL, a completed run retains only `shareable/report.json` and
  `shareable/summary.md`. These redacted reports preserve case results, execution metadata, and failure
  diagnostics.
- Pass `-DebugArtifacts` to retain the existing private raw output, stdout/stderr, CLI JSON, workflow,
  preflight, and shareable debug artifacts.
- If shareable report generation fails in either mode, the run fails and retains only
  `private/error-summary.md` (a bounded, redacted error summary), not raw diagnostic files.
- Forced termination or Ctrl+C can still leave necessary temporary test files.
- The standalone `preflight-cli.ps1` also defaults to minimal mode; use `-DebugArtifacts` when complete
  preflight evidence is needed.

```powershell
# Default: minimal artifacts
.\scripts\live-cli-check.ps1 -Target keysight-dsox4034a -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE

# Retain detailed artifacts
.\scripts\live-cli-check.ps1 -Target keysight-dsox4034a -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE -DebugArtifacts
```

The same retention option applies to `live-workflow-check.ps1`,
`live-dvm-check.ps1`, `live-serial-check.ps1`, `live-segmented-check.ps1`, and
`live-autoscale-check.ps1`,
using their existing arguments. Run directory names and `-OutputRoot` behavior
are unchanged.

### Tektronix Live Acceptance

`cursor` accepts an optional `--function` on the TBS2074 profile.

- The five values map to the first-generation Tektronix TBS2000 cursor functions: `off`, `screen`,
  `waveform`, `vbars`, and `hbars`.
- An explicit function always wins; without it the requested axes keep the previous mapping, where X only
  uses `vbars`, Y only uses `hbars`, and X plus Y uses `screen`.
- `off` and `waveform` switch the function only and require no source channel and no positions.
- `vbars` accepts only X positions, `hbars` only Y positions, and any other combination is rejected
  before the instrument is written.

Auto hardware validation is separate; use `live-autoscale-check.ps1` as described below.
`live-cli-check.ps1` does not execute Auto or accept `-IncludeAutoscale`.

Use `live-cli-check.ps1` with one exact registered Tektronix target and an
operator-selected VISA resource. It accepts `tektronix-tbs2074`,
`tektronix-tds2024b`, or `tektronix-tbs1052b` and `usb` or `tcpip` as the
connection type. The resource must match that type. System VISA is the default;
select pyvisa-py explicitly when needed:

```powershell
.\scripts\live-cli-check.ps1 -Target tektronix-tbs2074 -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE
.\scripts\live-cli-check.ps1 -Target tektronix-tds2024b -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE -Backend "@py"
```

After a hardware-free Core profile check and simulated identify, the runner checks the detected physical
identity against the target and stops before state-changing cases on a mismatch.

- Standard cases query supported status and settings and write back current values where the public CLI
  provides a safe path. No additional action switches are required.
- All three models run `run`, `stop-acquisition`, `single`, `force-trigger`, and the
  natural/timeout-force `single-wait` cases.
- Cleanup requests stop and checks native command status; it does not independently read Running/Stopped
  or restore the original state.

Measurement checks run each item from Core `measurement_items` on displayed CH1, requiring valid finite
values and a unit.

- Signal-related invalid results are FAIL with the CLI reason; remaining items still run.
- BYTE capture requests at most 1000 points and checks CSV/JSON counts, finite waveform values, and a
  strictly increasing time axis. These host transfers also run on the legacy models that do not expose
  instrument-side storage.

Cursor setting, cursor off, measurement installation, and measurement clear run for each model's
supported subset.

- Previous cursor/measurement configurations are not restored; successful actions leave cursors off and
  measurements cleared.
- TBS2074 checks X, physical-voltage Y, combined SCREEN, and all five cursor functions (`off`, `screen`,
  `waveform`, `vbars`, `hbars`) with query/readback.
- Its cursor source selection may display a channel or restart acquisition through Core; those effects
  are not restored.
- Horizontal position uses only public `timebase-position` query/set/readback and does not switch Delay
  Mode ON/OFF.

Screenshots use native PNG on TBS2074, explicit BMP on TDS2024B over USBTMC, and explicit JPEG on
TBS1052B over USBTMC.

- Core restores temporary settings and timeouts and attempts temporary instrument-file deletion where
  applicable.
- TBS2074 storage checks save/recall setup slot 1 and save/display/query reference slot 1.
- Both slots may be overwritten; their previous contents are not preserved.
- Image and CH1 CSV waveform saves use generated 8.3 filenames in the current instrument directory, with
  OPC completion checks and timeout restoration. They remain on the instrument.
- TDS2024B/TBS1052B exclude all setup, reference, file-save, and storage-only setting commands while
  retaining host capture.

Before continuing through the operator gate, display a suitable stable CH1 signal (for example, Probe
Comp / Demo), enable TBS2074 Horizontal Delay Mode for timebase-position checks, and provide writable
TBS2074 storage with waveform save format set to CSV/SPREADSheet.

- INTERNAL is outside the public format setter subset, so the runner does not change it.
- AutoSet is validated separately; TDS2024B/TBS1052B use a temporary 10000 ms timeout for AutoSet and its
  following SESR read, restoring the prior timeout in `finally`.
- General operations retain the session timeout; Keysight Auto Scale fallback and TBS2074 AutoSet
  behavior are unchanged.

Results use the common CLI report and artifact privacy handling under `.tmp_tests/live_cli_check/`, with
timestamped runs and redacted `shareable/` reports.

- `-DebugArtifacts` also retains `private/` and detailed shareable artifacts. The presence of the runner
  is not hardware validation.
- PASS requires execution and successful validation; FAIL means execution or validation failed.
- N/A identifies an unsupported operation or a specific inapplicable instrument state.
- NOT TESTED identifies an unexecuted case or a direct check blocked by a failed prerequisite; it is
  counted separately.
- A PASS case against the specified real resource provides hardware evidence for that case.
- N/A and NOT TESTED cases remain unverified; an overall PASS means all applicable runner cases passed,
  not that every Core/WebUI operation has direct one-shot CLI evidence.
- The runner uses `trigger-mode --query` and checks a same-value mode write/readback before testing Edge
  setters.
- Edge same-value validation requires current Edge mode; combined Edge also requires an analog source.
- Runt and TV setters require their respective current modes and settings within the public setter
  subset.
- Otherwise those setters remain N/A, without switching trigger modes. Read-only supported trigger
  queries remain available.
- Other N/A cases describe unsupported model operations or current settings that cannot safely use a
  public setter.
- Edge numeric readback uses `max(1e-12, abs(expected) * 1e-3)`, matching the Keysight standard; other
  Tektronix numeric comparisons retain their existing tolerance.
- An Edge mismatch reports Before, After, Difference, and Tolerance.

### Live CLI Validation

The public runner accepts the four registered Keysight InfiniiVision targets
and the three Tektronix targets listed above. It selects the appropriate cases
before running hardware checks. For the Keysight baseline, provide an expected
model target, transport, and explicit VISA resource:

```powershell
.\scripts\live-cli-check.ps1 -Target keysight-dsox4034a -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE
```

Connect the CH1 probe to the front-panel Probe Demo or Probe Comp output, confirm that a stable waveform
is visible, and set the instrument to MAIN (normal horizontal) timebase mode before running the script.

- Do not use XY or Roll mode for the full live validator.
- After its hardware-free preflight, the runner displays the detected instrument and resource and waits
  for Enter before starting any state-changing validation. Use Ctrl+C at that gate to cancel.

The runner temporarily changes acquisition, CH1 display and coupling, timebase, Edge Trigger, and
waveform transfer settings.

- It promises to restore the acquisition type and applicable average count, CH1 display and coupling,
  timebase scale, position, and reference, Edge source and slope, and CH1 Edge level.
- Acquisition-action cases change the run/stop state; the CLI baseline does not snapshot or restore the
  original Running/Stopped state.

The original generic trigger mode is not restored by this validator, so the instrument may remain in Edge
mode.

- Waveform source, format, and points are transfer-session settings without an existing public restore
  path; they are not restored, and the transfer format may remain WORD.
- These documented limitations do not make cleanup fail, but any promised restoration failure does.
- The final system error queue must be clean or the run reports FAIL.

Hardware-free preflight and automated tests are not live validation evidence.
Run this script on the prepared instrument before claiming a live PASS.

#### Workflow Live Validation

Use `live-workflow-check.ps1` for the existing workflow suite on either a
registered Keysight target or one of the three Tektronix targets:

```powershell
# Default: minimal artifacts
.\scripts\live-workflow-check.ps1 -Target tektronix-tds2024b -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE

# Retain detailed artifacts
.\scripts\live-workflow-check.ps1 -Target tektronix-tds2024b -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE -DebugArtifacts
```

The runner performs hardware-free preflight, verifies the detected model, and waits for Enter before
acquisition actions.

- Prepare a visible, stable CH1 Probe Comp waveform and a reliable existing trigger.
- On TBS1052B and TDS2024B, also ensure Trigger View is off, display format is YT rather than XY, and the
  oscilloscope is not in Scan mode before pressing Enter.
- With AUTO trigger, use a timebase faster than 100 ms/div to avoid Scan mode.
- The suite covers `measure-sweep`, `measure-log`, `measure-until` (match and expected timeout),
  `capture-batch`, `capture-until`, `capture-monitor`, `triggered-measure-loop`,
  `triggered-capture-series`, and `sequence`.
- Measurement sweep items follow Core capabilities, so TDS2024B omits `vrms` while retaining the other
  cases.

Keysight validation restores the original Running/Stopped state and verifies the readback.

- Tektronix validation does not snapshot the original acquisition state: it sends `run` before the suite
  and `stop-acquisition` in cleanup, including after a failed start or workflow.
- Tek cleanup PASS means the stop command succeeded with clean native command status; it does not mean
  STOPPED was independently read back or the original state restored.
- The report marks the original-state snapshot and normalized error-queue checks N/A.

Tek workflow cases validate Core's native SESR/event status, including the expected timeout case.

- The runner does not add destructive status reads after workflows or substitute a Keysight error-queue
  result.
- Stale event handling belongs to Core workflow preflight; an error reported by the initial `run` command
  fails validation and still triggers stop cleanup.

Reports and artifacts use `.tmp_tests/live_workflow_check/` with the common retention policy described
above.

- DVM, Serial, and Segmented Memory live runners do not accept these Tektronix targets.
- The standalone `preflight-cli.ps1` target list and `all` selection continue to cover the four Keysight
  targets; Tek preflight is selected inside the CLI and workflow live runners.

#### DVM Live Validation

Run the optional, license-dependent DVM validation separately from the baseline:

```powershell
# Default: minimal artifacts
.\scripts\live-dvm-check.ps1 -Target keysight-dsox4024a -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE

# Retain detailed artifacts
.\scripts\live-dvm-check.ps1 -Target keysight-dsox4024a -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE -DebugArtifacts
```

Connect the CH1 probe to the front-panel Probe Demo or Probe Comp output and confirm that a stable
waveform is present before continuing through the operator gate.

- Ensure CH1 is not currently used as the oscilloscope trigger source before continuing.
- The runner temporarily changes DVM settings, and DVM Auto Range may also adjust the CH1 vertical scale
  and offset. It attempts to restore the original DVM settings and the CH1 scale and offset through the
  existing public CLI.

DVM availability depends on the instrument option or license.

- When the read-only availability probe reports the specific missing-hardware condition for an
  unavailable or unlicensed feature, the runner reports `SKIP / NOT AVAILABLE` instead of a validation
  failure and performs no state-changing DVM test.
- Transport failures, timeouts, malformed responses, and other instrument errors remain failures.

The runner's hardware-free preflight checks the required CLI paths only. It is
not live validation evidence.

#### Segmented Memory Live Validation

Run the optional, license-dependent Segmented Memory validation separately:

```powershell
# Default: minimal artifacts
.\scripts\live-segmented-check.ps1 -Target keysight-dsox4034a -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE

# Retain detailed artifacts
.\scripts\live-segmented-check.ps1 -Target keysight-dsox4034a -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE -DebugArtifacts
```

Connect the CH1 probe to the front-panel Probe Demo or Probe Comp output, confirm that a stable waveform
is visible, and ensure the oscilloscope can trigger reliably from that signal.

- The acquisition mode must be `realtime` before the runner starts.
- After identifying the instrument and checking this read-only precondition, the runner displays an
  operator gate and waits for Enter before making any Segmented Memory state change.

The runner temporarily enters Segmented Memory mode, performs a finite BYTE
capture with two segments, and writes the live capture artifacts under its run
directory. Cleanup returns the acquisition mode to `realtime`; a cleanup
failure or non-empty final system error queue makes the validation fail.

Segmented Memory availability may depend on an instrument option or license.

- When the first enable attempt reports the specific missing-hardware condition and the error queue is
  otherwise clean, the runner reports `SKIP / NOT AVAILABLE` instead of a validation failure and does not
  continue to the capture case.
- Transport failures, timeouts, malformed responses, and other instrument errors remain failures.

The runner's hardware-free preflight checks the required CLI paths only and
does not create simulated capture artifacts. It is not live validation
evidence.

#### Serial Live Validation

Run the optional, license-dependent Serial validation separately:

```powershell
# Default: minimal artifacts
.\scripts\live-serial-check.ps1 -Target keysight-dsox4034a -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE

# Retain detailed artifacts
.\scripts\live-serial-check.ps1 -Target keysight-dsox4034a -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE -DebugArtifacts
```

The maintained runner intentionally uses UART as the representative Serial protocol instead of repeating
the full UART/I2C/SPI/CAN matrix.

- Prepare Serial bus 1 for an external UART TX signal connected to CH1: 115200 baud, 8 data bits, no
  parity, idle high, LSB first, and continuously repeating data value `0x01`.
- CH2 is selected as the UART TX decode source, but live traffic on CH2 is not required for the
  representative RX/Lister case.

Search must be OFF before the runner starts; an enabled Search is a failed precondition and is not
modified.

- The operator gate appears only after the read-only availability, Search, Lister, and Edge Trigger
  checks pass. Lister export requires actual decodable UART traffic.
- `+109 No Data For Operation` means the traffic was not decoded and is a validation failure, not a skip.
- Another configured Serial bus can reserve CH1/CH2 or conflicting protocol resources and cause
  `-221 Settings conflict`; this is also a failure, not `NOT AVAILABLE`, and the runner does not change
  Serial2 automatically.

Serial Search and Serial Trigger validate UART configure/query readback only.

- They do not run, single, force, wait for, or acquire a waveform.
- Cleanup disables Search when the runner enabled it, restores the saved Lister display and reference,
  and returns the global trigger mode to Edge while restoring the saved Edge source, slope, and
  applicable analog level.
- The public CLI cannot recover an arbitrary original trigger mode, so cleanup promises Edge rather than
  the original generic trigger mode. Serial1 is intentionally not restored.
- After successful UART configuration it remains at the documented UART test baseline.
- If UART configuration fails after partial instrument changes, Serial1 may retain partial test settings.

An isolated, structured `-241` missing-option response with a normally terminated and otherwise clean
error drain reports `SKIP / NOT AVAILABLE`.

- Profile or parameter rejection, `-221`, `+109`, transport failures, timeouts, malformed responses,
  mixed error queues, and other instrument errors remain failures.
- The runner's hardware-free preflight is not live validation evidence; run the script on the prepared
  instrument before claiming a live PASS.

### Standalone Auto Scale / AutoSet live validation

Run `scripts/live-autoscale-check.ps1` with one exact registered target, an explicit VISA resource, and
an operator at the instrument.

- USB validation accepts `keysight-dsox2004a`, `keysight-dsox3024a`, `keysight-dsox4024a`,
  `keysight-dsox4034a`, `tektronix-tbs2074`, `tektronix-tds2024b`, and `tektronix-tbs1052b`.
- Each registered target accepts USB or TCPIP validation with a matching VISA resource. System VISA is
  the default; `-Backend "@py"` selects pyvisa-py.

```powershell
.\scripts\live-autoscale-check.ps1 -Target keysight-dsox4034a -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE
.\scripts\live-autoscale-check.ps1 -Target tektronix-tbs2074 -Connection usb -Resource $env:SCOPES_TOOL_RESOURCE -Backend "@py"
```

The runner parses resource syntax and checks simulated identity plus basic Auto in dry-run and simulation
before accessing hardware.

- It then checks the physical identity and shows model-specific English warnings.
- Only an empty Enter confirms; other input cancels before status clearing, snapshot queries, or Auto.
- Prepare a suitable, stable CH1 signal, match probe attenuation, and remove unknown or sensitive DUT
  signals from all inputs.
- Auto may misidentify low-frequency, weak, narrow-pulse, or unstable signals and may change channel
  display, vertical, horizontal, trigger, acquisition, and other model-dependent front-panel state.

Keysight uses the public `autoscale --source-channel 1` CLI.

- Its `auto-basic` and `auto-ch1` cases are separate: a clean fallback to bare `:AUToscale` can pass
  basic Auto, while CH1 selection is N/A and remains unverified. This basic check does not test
  acquisition-mode or channel-selection Auto options.
- Tektronix uses bare `autoscale`, verifies `AUTOSet EXECute` and native status, and sends no unsupported
  optional Auto controls.
- A PASS confirms Auto command execution and status checks; it does not prove optimal waveform scaling or
  signal recognition.

Keysight snapshots all analog channels' display, coupling, probe ratio, scale, and offset; timebase
scale/reference/position; acquisition type and active average count; and trigger mode/holdoff plus the
original Edge source, slope, and analog channel levels when the original mode is Edge.

- Restore runs after an Auto attempt even if Auto fails, uses the public CLI setters and readbacks, and
  continues through independent restore failures. A restore PASS covers only those saved settings.
- Other channel settings, inactive average count, non-Edge trigger parameters, trigger filtering/sweep,
  cursor, measurement, Math, Reference, Zoom, Save To, and Run/Stop state are not restored. Tektronix
  does not attempt automatic restore.
- Operators must review uncovered settings and restore them manually.
- Error/event reads and baseline draining/clearing consume diagnostic state; that state cannot be
  restored.
- On DSO-X 4034A, Auto may leave front-panel Save To at `Please Select`; reselect the USB destination if
  needed. This can also occur when Auto Scale is run directly from the front panel and does not mean the
  Scopes Tool SAVE function failed.

- Console results include actual Auto commands, fallback, restore results,
  limitations, and PASS/FAIL/N/A totals.
- Independent privacy-protected reports are
  written under `.tmp_tests/live_autoscale_check/run_*/shareable/`.
- Default retention
  keeps only `report.json` and `summary.md`; `-DebugArtifacts` also retains private
  raw evidence and detailed shareable artifacts. Keep private artifacts private.
- A hardware-free check provides no real-instrument evidence; N/A CH1 results do
  not prove source selection even when the overall run passes.
