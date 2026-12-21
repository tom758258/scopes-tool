# Scopes Tool WebUI

The Scopes Tool WebUI is a localhost-only browser adapter over
`scopes_tool_core`. It does not import or depend on the CLI adapter, and it
does not own VISA, SCPI, instrument identity, capability, or safety behavior.

For step-by-step browser and Desktop operation, use the
[WebUI / Desktop User Guide](USER_GUIDE.md). This README covers WebUI behavior,
API, development, and maintainer boundaries.

Import package: `scopes_tool_webui`

Maintainers should read [WebUI Change Rules](web-ui-change-rules.md) before
changing command exposure, browser state, capability presentation, or result
behavior.

Contents: [Installation](#installation) · [Start the WebUI](#start-the-webui) ·
[Device and Resource](#device-and-resource) ·
[Basic Controls and Commands](#basic-controls-and-commands) ·
[Live Data](#live-data) · [Jobs, results, and artifacts](#jobs-results-and-artifacts) ·
[HTTP API](#http-api) · [Core coverage boundary](#core-coverage-boundary) ·
[Language, Help, and current limitations](#language-help-and-current-limitations)

## Installation

From the repository root, create or reuse the local virtual environment and
install the optional WebUI dependencies:

```powershell
uv venv .venv
uv sync --extra webui --link-mode=copy
```

The extra provides FastAPI and Uvicorn. The WebUI remains part of the single
`scopes-tool` distribution.

## Start the WebUI

The server entry point binds directly to `127.0.0.1:8025` by default. A fixed
server port fails if it is unavailable:

```powershell
.\.venv\Scripts\scopes-tool-webui.exe
.\.venv\Scripts\scopes-tool-webui.exe --port 8030
```

The Launcher is the recommended local browser entry point:

```powershell
.\.venv\Scripts\scopes-tool-webui-launcher.exe
.\.venv\Scripts\scopes-tool-webui-launcher.exe --port 8030
```

Without an explicit port, the Launcher tries up to 100 ports beginning at
8025. It automatically falls back for port-in-use and permission-denied
conflicts, waits for `GET /api/health` to verify the `scopes-tool-webui` service
identity, and opens the browser only after readiness succeeds. If all automatic
candidates are unavailable, it provides a manual-port fallback. An explicit
`--port` is fixed unless `--auto-port` is also supplied.

Remote binding is not supported.

## Device and Resource

The default execution mode is **Live**. Open the settings gear in the
Device / Resource panel to select Live, Simulate, or Dry-run.

- Live requires an explicit VISA resource. The detected model is read-only;
  Core obtains identity from the instrument `*IDN?` and uses it for capability
  validation.
- Simulate and Dry-run use an explicitly registered Core model profile. The
  default planning model is `keysight-dsox4024a`.
- WebUI Simulate keeps a separate virtual-instrument state snapshot for each
  planning physical model for the lifetime of the WebUI server. Each job still
  opens a fresh simulated SCPI session, so session history, timeout, and close
  state are not reused. Restarting the WebUI resets these snapshots. Standalone CLI simulation remains
  one-shot; a Worker retains successful simulated state within its own runtime.
- Core/CLI raw `list-resources` remains available as host VISA resource
  discovery. WebUI Scan Device is a separate Live-mode-only action that
  requests `live_only` discovery with bounded `*IDN?` probes.
- Simulate and Dry-run keep the Scan Device button disabled. Direct WebUI
  `list-resources` API jobs in Simulate return one virtual resource for the
  selected planning model, using Core's simulator without accessing VISA.
  Dry-run `list-resources` requests are rejected before job creation.
  Live discovery does not require a selected resource or instrument lock.

The settings gear selects **System VISA** (default) or **pyvisa-py (@py)** for Live use.

- System VISA requires an installed IVI runtime and never falls back to @py.
- The `@py` backend and its LAN discovery dependencies are included in ordinary installations and Windows
  packages; see [installation prerequisites](../../README.md#install). The WebUI does not switch backends
  automatically.
- Simulate and Dry-run ignore this setting.

Product Live support is exact by detected model, transport, and backend.

- PyVISA-py commands, Basic Controls, and Live Data are available only for the approved DSOX4024A,
  DSOX4034A, and TBS2074 TCPIP connections.
- The same Core policy rejects unapproved requests submitted directly to the API.
- Changing the backend clears the selected device's identification and scan display without connecting;
  identity, editor/result caches, and snapshots remain scoped to backend, mode, resource, and model.
- Late results from another backend cannot replace the current device state.

**Supported devices** displays the Core Product-open connections for each backend, grouped by vendor.

- System VISA includes the seven registered models with their approved USB/TCPIP transports; the @py tab
  shows the three approved TCPIP connections. Other `@py` connections are not Product-open.
- Display tabs do not switch the current connection backend or authorize commands.

For API clients, `POST /api/jobs` accepts an optional top-level `visa_library`: `null`, `""`, or
`"system_visa"` selects System VISA; `"@py"` selects pyvisa-py.

- Omitted values default to System VISA. Planning modes discard the selection.
- Each job stores its submitted backend internally without adding response fields or changing job
  lifecycle, cancellation, or HTTP status semantics.
- `GET /api/supported-devices` preserves its list response and includes the Core registry `model_id` on
  each entry; optional `?backend=%40py` returns the Product-open `@py` connection entries.
- The browser uses this Core-owned connection projection to disable Live actions for unapproved model,
  backend, and transport combinations, while allowing Identify and resource discovery.
- This display endpoint does not authorize operations; Core continues to reject unapproved direct API,
  CLI, and Worker execution.

Math/FFT readback first identifies the active operation family for a Math function slot.

- Reading a different editor (for example Math Visualization while the slot is currently FFT) reports the
  active family and operation as an informational completed result instead of treating that valid
  instrument operation as a malformed response.
- Known instrument operations that do not have a WebUI editor, such as bus timing or bus state, are
  reported as another active MATH operation rather than as malformed data. Unknown operation readbacks
  remain errors.

## Basic Controls and Commands

Basic Controls provides Acquisition (Run, Stop, Single), Trigger (Force Trigger), and Screenshot
(black-background and white-background shortcuts).

- These are shortcuts that submit the same command jobs used by the Command Workbench. It also owns the
  WebUI's single **PC output folder** setting. A blank input uses the default `data` root.
- **Select Folder** opens the Windows folder picker and leaves the current value unchanged when
  cancelled.
- **Open Folder** creates the effective folder when needed and opens it through the Windows shell; this
  is the primary WebUI entry point for viewing host-side outputs.
- **Select Folder** and **Open Folder** are Windows-only: on non-Windows hosts they are unavailable
  (the API returns `503`) and the folder path must be typed manually.
- The value is browser-session state only and is snapshotted when each job is submitted.

The setting applies to host-side artifacts created by `screenshot`, `capture`, `serial-lister-export`,
`segmented-capture`, `capture-batch`, `capture-until`, `capture-monitor`, `measure-log`, `measure-until`,
`triggered-measure-loop`, `triggered-capture-series`, and `sequence`.

- `smoke` uses this root only when its Diagnostics option to save diagnostic artifacts is enabled.
- Their command workspaces show the current shared folder but do not add another path control.
- Serial Lister Export accepts a filename only; its WebUI field cannot select or escape the shared
  folder.

Command Workbench Single + Wait supports Live and Simulate.

- Trigger timeout is shown in seconds and defaults to 5.0 s; force-on-timeout is an unchecked checkbox.
- The Advanced disclosure is closed by default and contains only the 100 ms poll interval.
- Validation requires a finite positive timeout that maps to at least 1 ms and a positive poll interval
  no greater than the timeout.
- The result is command status using the existing trigger-wait fields and has no artifacts.

Autoscale is an explicit Live/Simulate state-changing command.

- Source Channels, Acquire mode (`normal` or `current`), and Channels mode (`all` or `displayed`) are
  optional.
- Source Channels accepts only model-supported analog channel numbers; leaving it unset runs Autoscale
  without an explicit source list.
- When sources are selected, the instrument enables those sources, hides the others, and performs
  Autoscale using displayed channels.
- Autoscale can change channel display/scaling, timebase/delay, and trigger level, and may turn off
  cursors, measurements, Math waveforms, and reference waveforms.
- The WebUI adds no readback, rollback, or browser-side SCPI behavior for this operation.

The Command Workbench exposes the following categories:

| Category | Commands and workspaces |
| --- | --- |
| System Information | Read-only presentation view under the System category; its Read system information action runs the hidden `system-information-snapshot` command. The `identify` backend remains responsible for live resource/model detection and capability gating. |
| Acquisition | Acquisition Control combines `run`, `single`, `single-wait`, `stop-acquisition`, and `force-trigger` in one workspace using the existing commands and validation; Acquisition Settings is the existing `acquisition` query/apply command; `autoscale` remains independent. |
| Timebase | `timebase-scale`; Time Offset (`timebase-position`) with Div quick-fill based on the current time/div after a successful read; `timebase-reference`. |
| Channel | Vertical Scale / Range (`channel-scale-range`) combines `channel-scale` and `channel-range` in one presentation workspace, while the underlying commands remain available to CLI and Worker execution; Vertical Offset (`channel-offset`) offers Div quick-fill based on the selected channel's current scale after a successful read; `channel-display`, `channel-summary`, `channel-label`, `channel-coupling`, `channel-probe`, `channel-bandwidth-limit`, `channel-impedance`, `channel-invert`, `channel-units`, `channel-vernier`, `channel-probe-skew`. |
| Display | `display-label`, `display-clear`, `display-persistence`, `display-intensity`, and `display-vectors`. `display-vectors` (Display vectors: draw lines between adjacent acquired points) is hidden from the Command Browser and remains available to API/backend callers in Live/Simulate; it supports query and enable only (no disable), and is unsupported on TBS2074. |
| Measurement | Single Measurement combines `measure` with the persistent `measure-window` setting, using the canonical `channel` field and canonical measurement item names (`phase` and `delay` also require `reference_channel`).<br>Multiple Measurements runs selected measurements across model-projected analog channels and optional channel pairs, with Dry-run using the existing Core planner.<br>Front Panel Measurements combines `measure-install`, `measure-results`, `measure-show`, and `measure-clear`, and offers an explicit action that opens the instrument Measurement page (`measure-menu`); a successful install refreshes displayed results when batch result queries are supported, and installation remains available on models without that query capability.<br>On capability-supported 3000X and 4000X models, Advanced Measurement Statistics uses Results Mode fixed to All: independent instrument statistics display, Infinite or 2..2000 maximum count, relative standard deviation, reset, explicit Read statistics, and the instrument-accumulated statistics table; reading statistics is read-only, Apply is available after a successful readback, and it does not poll automatically or compute statistics in the browser. The 2000X profile does not expose this section.<br>Measurement markers are always on for 2000X/3000X models; 4000X models support showing or hiding them.<br>The `measure-source` backend helper remains available to existing API clients but is not shown in the normal Command Workbench. |
| Capture | `screenshot`, `capture`. |
| Reference | A Reference waveform workspace over `reference-save`, `reference-clear`, and `reference-query`; a separate Reference waveform display workspace over `reference-display` for slots 1 and 2; plus a separate Reference labels workspace over `reference-label` and the shared `display-label` visibility. |
| Save / Export | Three independent visible commands, Save Image (`save-image`), Save Waveform (`save-waveform`), and Save Setup (`setup-save`), sharing the dedicated Save / Export editor (`editor: save-export`). Low-level save settings stay hidden and are read or applied through the editor; `setup-recall` stays hidden from the Command Browser and is not exposed through the Save Setup UI. |
| System | A Diagnostics workspace combining the `doctor` operation (does not change scope configuration, checks for an existing instrument error before taking the snapshot, proceeds only when no pre-existing error is found, and still performs a final system-error check afterward) and the full `smoke` workflow, plus `check-error`, `system-status-byte`, `system-operation-status`, `system-clear-status`, `system-opc`, `system-standard-event`, `system-options`. |
| DVM | `dvm-enable`, `dvm-source`, `dvm-mode`, `dvm-auto-range`, `dvm-query`. The underlying `dvm-current` command remains available to backend callers but is hidden from the Command Browser. |
| FFT / MATH | Capability-driven `fft` with basic controls on all supported models and Advanced FFT controls on 4000X, plus `math-display`, `math-vertical`, `math-operator`, `math-transform`, `math-filter`, `math-visualization`, `math-composite-source`, and `math-clear`. |
| Trigger | A dedicated Trigger editor over the existing Edge, external, glitch/pulse-width, runt, transition, delay, setup/hold, edge-burst, TV, pattern/OR, sweep, reject, coupling, and holdoff commands. |
| Search | A dedicated Search editor covering independent Search state, mode, and count commands, capability-gated Search event navigation, and Serial Search over UART/I2C/SPI/CAN with Bus selection. |
| Serial | Three task workspaces — Serial Decode (bus, current and pending protocol, display, and UART/I2C/SPI/CAN configuration with one ordered Apply), Serial Trigger (current decode protocol plus its trigger criteria with Apply and a mode re-check), and a Serial Lister workspace (decoded-bus display, reference, and host-side export) — over the existing hidden Serial building-block commands. |
| Segmented Memory | A dedicated state view for explicit Read current state, Enter, Exit, segment selection, and current Time Tag readback over `segmented-memory`. It owns the target segment count; Enter/Apply uses it for Segmented mode. |
| Segmented Capture | A dedicated capture view over `segmented-capture` with channel, points, format, and Start capture. It has no editable segment count: Live/Simulate reads the configured segment count from Segmented Memory when capture starts and passes that same value to the capture command. That prerequisite read is execution-only and does not replace the Segmented Memory workspace result or cached state. Dry-run instead keeps a planning-only segment input because there is no instrument state. |
| Cursor | A dedicated Cursor editor for explicit Read cursor state (`cursor-query`), manual cursor configuration (`cursor-set`), turning cursors off (`cursor-off`), and current state readback. |
| Annotation | A dedicated Annotation editor for explicit Read annotation settings (`annotation-query`), annotation text/color/background editing (`annotation-set`), on/off/clear actions (`annotation-on`, `annotation-off`, `annotation-clear`), and current state readback, with slot and position controls projected from Core capabilities. |
| WGEN | A dedicated Waveform Generator editor for explicit Read generator settings through the aggregate `wgen-query` and independent output, function, frequency, amplitude, offset, and load settings; settings never switch the output on. |
| DEMO | A dedicated Demo Signals editor for explicit Read demo settings through the aggregate `demo-query` and independent output, function, and phase settings; function options are projected from the model's `demo_functions` capability and settings never switch the output on. |
| Workflow | `capture-batch`, `capture-until`, `capture-monitor`, `measure-log`, `measure-until`, `triggered-measure-loop`, and `triggered-capture-series`, plus Generic Sequence v1 under Automation. |

Resource scanning uses the internal `list-resources` command. Its jobs remain
in Result History, but it is not shown in the Command Workbench. This command
uses real VISA only in Live mode; Simulate returns a planning-model virtual
resource and Dry-run rejects the request.

### Command Browser grouping

The Command Browser keeps Category as its first level.

- Commands with group metadata are shown under Category → Group → Commands sections, while commands
  without group metadata use the plain Category → Commands list.
- Groups start expanded and can be collapsed and reopened; collapse state lives only in the current page
  session and resets to all-expanded after a reload. The command filter still applies only to the active
  category.
- While a filter matches commands in a group, that group temporarily stays expanded; clearing the filter
  restores the previous collapse state.
- Selecting a command inside a collapsed group expands that group first.

Grouping is presentation only: it does not change Core command semantics,
model or capability gating, or the metadata-driven forms. Dedicated editors
use the existing groups where described below.

### Reference waveforms

Selecting Reference waveform opens one workspace for saving and controlling
the selected reference waveform.

**Save and display** executes the existing commands in order:

1. Run `reference-save`.
2. Run `reference-display` only after the save completes.
3. Refresh the selected reference waveform state with `reference-query`.

Other behavior:

- `reference-query` continues to return the selected waveform's display and label state;
  the Reference waveform workspace uses that readback for its waveform controls.
- The shared reference waveform selector is visible before Live identity is available
  and is then limited by the detected model's projected capabilities.
- Selection is passive; Read reference state reads the selected waveform state.
- Reference waveform Clear remains an independent action.

### Reference waveform display

Selecting Reference waveform display opens a separate workspace with one
checkbox per reference slot (1 and 2).

| Action | Behavior |
| --- | --- |
| Read current settings | Queries each slot through `reference-display`. |
| Run | Applies the checkbox state through `reference-display` and then re-reads both slots. |

Enabling one reference may change the other on the instrument.

### Reference labels

Selecting Reference labels opens the separate label workspace.

- It uses the selected reference slot for `reference-label` and reads the current reference state through
  `reference-query`.
- Shared instrument label visibility is read and applied through `display-label`. That visibility setting
  is instrument-wide and is not specific to Reference 1 or Reference 2.
- Channel label also offers the shared Label visibility control with explicit Apply using the existing
  `display-label` query/set readback; reading follows the workspace top Read action. This instrument-wide
  setting remains available under Display.

### Workflow workspaces

Selecting `measure-log`, `triggered-measure-loop`, `capture-batch`, `measure-until`, `capture-until`,
`capture-monitor`, or `triggered-capture-series` opens a command-named workflow workspace backed by the
shared Workflow editor.

- Each workspace keeps the selected command's own name and description.
- `measure-log` and `triggered-measure-loop` provide model-projected channel and measurement choices,
  channel-pair rows, shared pair measurements, and the command's existing run limits.
- `capture-batch`, `measure-until`, and `triggered-capture-series` use the same dedicated editor with
  their workflow-specific configuration panels.
- Capture Until provides selected capture channels, a condition channel limited to that selection,
  points, format, one metric/operator/threshold, `1..255` matches, one whole-workflow timeout, and a
  relative interval.
- A match saves the exact multi-channel acquisition that was evaluated; it does not capture again.

### Waveform acquisition prerequisites

The standalone waveform `capture` command and the non-triggered waveform workflows `capture-batch`,
`capture-until`, and `capture-monitor` read waveform data that is already available on the oscilloscope.

- Their WebUI controls remind the operator to enable the selected channels and complete a valid
  acquisition before reading waveform data.
- `triggered-capture-series` and `segmented-capture` do not use this prerequisite note because those
  operations start and wait for their own acquisition before waveform transfer.

### Capture Monitor

Capture Monitor provides channels, points, format, finite capture count, relative interval, retention
points, and **Save results to files**.

- Before a run, the editor explains that the retained waveform is bounded per channel, overflow drops
  oldest complete captures, metrics cover all observed samples, the plot and saved CSV cover only
  retained history, and repeated acquisitions are not a continuous time-domain waveform.
- Saving is enabled by default; disabling it runs without host-side workflow artifacts.
- Selection and editing are browser-local and passive; Run submits one job through shared foreground
  execution admission.

### Generic Sequence

Selecting Sequence under Workflow / Automation opens the Generic Sequence v1 editor.

- It loads and saves `.sequence.json`/JSON documents and edits the seven Core actions `wait`, `single`,
  `wait-trigger`, `measure`, `capture`, `screenshot`, and `cleanup`.
- Load, Save, and Execute validate through Core; dry-run delegates to `plan_sequence()`, while Live and
  Simulate delegate to `run_sequence()` through the normal job, progress, cancellation, result, and
  artifact infrastructure.
- The editor exposes `Save results to files` (default enabled, using `field.save_results`); when disabled
  no host-side run directory, manifest, or `scpi.log` is created and the result shows no `Files`,
  `Output dir`, `Manifest`, or `SCPI log` paths.
- This disabled mode is not supported when the document contains `capture` or `screenshot` steps.
- The editor does not execute steps itself and does not provide arbitrary SCPI.
- A Sequence `capture` step shows the same existing-waveform prerequisite note as the standalone and
  non-triggered workflow capture surfaces because it delegates to the same Core capture operation.

Documents use `1..255` steps and `loop_count` `1..255`, with at most 65,025
total step executions. A document may contain at most 10 combined capture and
screenshot steps per loop, which naturally permits at most 2,550 such
executions at 255 loops. These are Scopes Tool product limits, not oscilloscope
hardware limits.

### Trigger editor

Selecting a Trigger command opens the dedicated Trigger editor instead of a plain command form.

- The Command Browser remains the only Trigger navigation: Category → Group → Commands. The editor does
  not add a second set of tabs.
- Selecting a Trigger command shows only that command's form in the workspace.
- Group metadata is navigation-only and does not cause sibling commands to render together.
- The editor presents the selected command's existing settings for editing; it does not report or change
  which trigger type the instrument currently uses. Selection and query-selector changes are
  presentation-only.
- The Read trigger settings action reads only the selected command's setting commands, and a successful
  Apply is followed by a selected-command readback.
- Editor reads and applies are serialized; the Apply and Read trigger settings actions stay disabled
  until the current readback or write finishes.
- Each command keeps its own metadata-driven form and its own independent Apply over the existing WebUI
  command; there is no Apply All, no transaction, and no merged payload.
- Informational commands such as `external-trigger-settings` keep their explicit Read action.
- Switching commands or groups discards unapplied edits without confirmation, and Read trigger settings
  re-reads the selected command while keeping unapplied edits.
- Model capability presentation continues to come from the shared Core capability projection; unsupported
  commands stay disabled in the Command Browser and are omitted from the editor view.

### Search editor

Selecting a Search command opens the dedicated Search editor instead of a plain command form.

- Search commands are ungrouped: selecting one renders only that command, and navigation between commands
  is presentation-only.
- Each setting keeps its own metadata-driven form and its own independent Apply over the existing WebUI
  command; there is no Apply All, no transaction, and no merged payload.
- `search-count` is query-only and keeps its explicit Read action with a read-only count and no Apply.
- Event exposes capability-gated event navigation: models without Search event navigation show an
  unavailable note instead of controls, a reported current event of 0 displays verbatim as readback, and
  Apply keeps the existing Core validation rather than turning a displayed 0 into an editable target.
- Selecting any Serial Search command opens the Serial Search view for that protocol with a Bus selector
  projected from the model's serial bus count; the clicked command chooses the protocol and there is no
  separate Protocol selector.
- Switching Bus or commands discards unapplied edits and changes presentation without querying; explicit
  Read serial settings reads only the active protocol and bus.
- A Serial Search Apply submits exactly one existing `serial-search-*` write with the selected bus and
  the metadata-driven criteria form — no separate `search-state`/`search-mode` writes and no Serial
  decode mode recheck — and then syncs the form and the status row from that Apply result without further
  queries.
- There is no Apply All, transaction, frontend capability database, or SCPI generation in the editor, and
  non-Serial Search criteria editors remain out of scope.

### Serial workspaces

Selecting a Serial workspace opens one of three task entries instead of a plain command form: Serial
Decode (`serial-decode`), Serial Trigger (`serial-trigger`), and Serial Lister (`serial-lister`).

- The underlying Serial commands remain executable building blocks but are hidden from normal Command
  Browser navigation.
- The workspaces project the model's serial bus count and available protocols from Core capabilities.
- Serial Decode shows the instrument-reported current protocol read-only next to a pending protocol
  selector, keeps display and protocol configuration in the same workspace, and applies them with one
  Apply decode settings action that writes only dirty sections in mode, display, then
  guarded-configuration order before a Decode-only readback; a pending target-protocol draft survives the
  mode change, while an externally changed bus mode still skips stale writes.
- Serial Trigger shows the current decode protocol without its own protocol selector, reads only the mode
  guard plus the active protocol trigger state, and applies through the existing trigger command with the
  same mode re-check.
- When the bus reports another recognized protocol such as LIN, FlexRay, or A429, the workspaces show the
  current protocol with an unsupported-configuration note instead of issuing protocol-specific reads.
- Switching Bus asks for confirmation before discarding unapplied edits, and changing the pending Decode
  protocol asks before discarding the previous protocol's configuration draft; Bus and Protocol
  navigation does not query the instrument.
- The Serial Lister workspace is independent of the active protocol, but its selected Lister target
  depends on the corresponding Serial Decode Display state: explicit Lister Read reads the existing
  `serial-lister-query` plus each available Bus's `serial-display` state, and does not enable or change
  any setting.
- Display and reference settings apply through their existing commands, and Export performs the existing
  host-side raw CSV retrieval with its registered job artifact.
- Its filename-only field writes under the shared PC output folder selected in Basic Controls and fails
  rather than overwriting an existing file with that name.

### Cursor, Annotation, WGEN, and DEMO

Selecting a Cursor, Annotation, WGEN, or DEMO command opens the matching dedicated editor instead of a
plain command form.

- The Command Browser remains the only navigation; the editors add no second tab layer.
- Cursor offers explicit Read cursor state (`cursor-query`), manual cursor configuration (`cursor-set`:
  source channel plus model-supported X1/X2/Y1/Y2 positions; only supplied position registers are
  written), and Turn off cursors (`cursor-off`), plus current state readback (mode, positions, deltas,
  and DYDX where the instrument reports it).
- Core chooses the active cursor mode from the model and requested axes.
- TBS2074 additionally exposes an optional function selector for the five first-generation Tektronix
  TBS2000 values `off`, `screen`, `waveform`, `vbars`, and `hbars`; an explicit selection wins, and `off`
  and `waveform` switch the mode without requiring positions or a source channel.
- TBS2074 supports combined X/Y and shows a notice that applying retains the selected/displayed source
  and can reset acquisition when selection is needed.
- Existing Keysight Manual behavior and the older Tek single-axis subset are retained.
- Annotation offers explicit Read annotation settings (`annotation-query`), text/color/background editing
  (`annotation-set`, which never switches the annotation on), on/off actions (`annotation-on`,
  `annotation-off`), clearing only the annotation text (`annotation-clear`), and current state readback;
  the slot selector is hidden on single-slot models and X/Y position controls appear only where Core
  capabilities report position support.
- Selecting a WGEN command shows only that command's form.
- The Read generator settings action reads the whole generator state through the single aggregate
  `wgen-query`; output, function, frequency, amplitude, offset, and load each keep an independent Apply
  over their existing command, and applying a setting never switches the output on.
- Selecting a DEMO command shows only that command's form.
- The Read demo settings action reads the whole DEMO state through the single aggregate `demo-query`;
  output, function, and phase each keep an independent Apply over their existing command, and applying a
  setting never switches the output on.
- Unsupported commands stay disabled in the Command Browser with the existing capability reason.

### Save and export

Selecting Save / Export exposes three independent commands: Save Image (`save-image`), Save Waveform
(`save-waveform`), and Save Setup (`setup-save`).

- Each uses the dedicated Save / Export editor (`editor: save-export`) with a mode fixed by the selected
  command (image, waveform, or setup).
- `setup-recall` remains hidden from the Command Browser and is not exposed through this interface.
- Bottom-level save settings (`save-pwd`, `save-image-format`, `save-image-palette`,
  `save-image-ink-saver`, `save-image-factors`, `save-waveform-format`, `save-waveform-length`,
  `save-waveform-length-max`, `save-filename`) stay hidden and are read or applied through the editor.

Save Image and Save Waveform each use the instrument-side Save / Export editor with a shared
instrument-side path, a per-save filename, an independent Apply, a full-width destination preview, and
advanced base filename settings.

- Each requires its own explicit filename.
- Save Waveform additionally requires a source channel on TBS2074, offering CH1..CH4 according to Core
  capabilities; the source field is hidden on Keysight. Each submits only its existing instrument-side
  Save command.
- They do not inherit or update `save-filename`; the editor makes this filename separation explicit. They
  do not add filename extensions, refresh unrelated settings, or create local output files on the host
  computer.
- Screenshot uses native PNG with black background on TBS2074 and BMP on TDS2024B; TBS1052B uses JPEG
  over USBTMC.
- TDS2024B and TBS1052B do not expose Setup, Reference Memory, or instrument-side storage
  commands/settings.
- Screenshot and Capture remain separate host-side retrieval paths that register downloadable artifacts.
- The Basic Controls PC output folder does not change `save-pwd`, `save-filename`, or any other
  instrument-side `:SAVE:*` behavior.

Save Setup is an independent command targeting an instrument slot (Keysight 0 through 9; TBS2074 1
through 9) or, on supported Keysight models, an instrument-side file such as `\usb\baseline.scp`.

- Setup files do not use the shared Save PWD or Filename workflow.
- The Save Setup UI only provides Save; the `setup-recall` backend command still exists but stays hidden
  from the Command Browser and is not exposed through this interface.
- Like other saves, setup targets are instrument-side storage, not PC downloads.

### Command forms and readback

The command form uses simple metadata-driven controls for ordinary values, enums, numbers, booleans,
multi-select lists, and small conditional field groups.

- Multiple Measurements uses the Measurement editor for model-projected channel and measurement choices,
  structured Source and Reference pair rows, and shared pair-measurement choices.
- For `measure-log` and `triggered-measure-loop`, the dedicated Workflow editor provides the
  corresponding workflow controls.
- Periodic Capture (`capture-batch`), Measure Until, and Triggered Capture Series use the dedicated
  Workflow editor.
- Trigger, Search, Serial, Segmented Memory, Workflow, Cursor, Annotation, WGEN, and DEMO commands use
  only the conditional visibility needed by their existing Core parameter semantics.

Commands that expose the existing Core `query` / `set` contract as an instrument setting use a
read-edit-Apply workflow in the browser.

- Command selection and presentation-only navigation are passive.
- The Read current settings action reads the current setting values; Apply submits the existing set
  action, and the set result's Core readback refreshes the editor. Unsaved field edits are not
  overwritten by later readback.
- Information and diagnostic commands remain explicit Read or Run actions.

Model-aware command availability and field limits are projected from Core capabilities.

- Live uses the detected physical model; Simulate and Dry-run use the selected planning model.
- The command workspace shows the latest successful result for that exact command and execution context,
  while Result History and raw Result Detail retain the full job and diagnostic views.
- Successful System and Workflow command results use operator-readable semantic summaries in the
  Workspace; full structured and raw payloads remain available in Result Detail.

Timebase scale, position, and reference use the same
read-edit-Apply-verification pattern. Reference accepts Left, Center, or Right.
Core does not currently expose public Timebase mode controls, so the WebUI does
not invent them. Display persistence uses explicit Minimum, Infinite, and Timed
modes instead of requiring a magic string.

The added instrument-setting commands use Live or Simulate mode and the existing Core capability and
validation boundaries.

- They do not add new WebUI-specific SCPI behavior. FFT and Math commands use flat forms.
- The 4000X FFT form projects the Core-owned operation, start/stop, gate, phase reference, and detector
  controls by capability.
- Math transform, filter, and visualization also use flat metadata-driven forms.
- Their operation and source choices come from Core constants and model capabilities.
- 2000X/3000X Trend uses source and measurement fields, while 4000X Trend selects an existing measurement
  slot.
- Cascaded Math sources remain subject to Core's lower-numbered function rule.

Dry-run is limited to the 11 commands with existing Core planners: `acquisition`, `measure`, `measure-sweep`, `capture`, `segmented-capture`, `capture-until`, `capture-monitor`, `measure-until`, `triggered-measure-loop`, `triggered-capture-series`, and `sequence`. Acquisition Dry-run is
**query** only.

- WebUI resource discovery is not available in Dry-run. Dry-run acquisition `set` is rejected before a
  job is queued.
- The additional instrument commands are not advertised in Dry-run because no corresponding Core planner
  exists. Dry-run does not open an instrument backend.
- Simulate uses Core's deterministic simulator; Live opens the explicit resource through Core.

## Live Data

Live Data keeps the existing WebUI, command, and Live status indicators and adds a small read-only
summary of analog channels, horizontal settings, acquisition memory mode, acquisition processing type,
and the common trigger state, presented as channel cards with channel identity colors plus Horizontal,
Trigger, and Acquisition cards.

- **Read live data** is an explicit foreground action that uses the same Core-backed job admission as
  other commands.
- Selecting a live resource after identification, or selecting a simulator model that supports the
  snapshot, automatically reads live data once; the manual button remains available for retries on
  supported models.
- Live requires a selected resource with confirmed identity. In Simulate, the same panel is named
  Simulation Data and reads the Core simulator; Dry-run reports the summary as unavailable.
- Entering Simulate or selecting a supported simulated model reads the summary once. After successful
  simulated instrument operations (except identity and system-information reads), WebUI attaches a
  supplemental `simulation_summary` to the existing execution result using the same simulated session.
  The retained instrument state is captured before the supplemental read. The original command result,
  artifacts, and Job outcome are unchanged by a supplemental read failure.
- Simulation Data includes the simulator's current run state (running, stopped, or single).
  No new Live queries or background polling are introduced. Failed or cancelled simulated operations,
  or failed supplemental reads, leave the previous snapshot marked as potentially stale.

`acquisition.mode` is realtime, segmented, equivalent_time or unknown, derived from an explicit fixed
Core profile or a matching query.

- `acquisition.type` separately reports normal, average, peak, high_resolution or unknown through the
  driver's acquisition-type query.
- A failed read affects only its own field; the UI does not infer either value from the vendor or the
  other field.

The summary is cleared when its mode, resource, detected model, or planning model changes.

- A failed Read live data action leaves the previous successful summary visible for the same context.
- Live State shows the completion time of the latest successful Live Data snapshot in the browser's local
  time.
- Failed refreshes retain the previous successful time, while context changes clear it with the summary.
  Live Data does not poll automatically or stream waveform data.

## Jobs, results, and artifacts

Command submission returns a job ID.

- The browser receives job snapshots through Server-Sent Events (SSE) at `/api/jobs/{job_id}/events`; the
  existing REST API continues to submit, inspect, and cancel jobs.
- Jobs report `queued`, `running`, `completed`, `failed`, or `cancelled` and expose structured Core
  results, errors, and diagnostic lines.
- Workflow commands present compact, command-specific summaries in Result.
- Measurement workflows also show their final measurement when available, while capture workflows show
  only the small counters needed to understand completion or retention.
- Standalone waveform capture likewise shows only the selected channels, actual versus requested points,
  transfer format, and output-file count.
- Waveform preamble values, byte-order flags, per-capture metadata, cycle/step detail, artifact paths,
  and raw diagnostics remain in Result Detail and the existing workflow files.
- Waveform-transfer timeouts are summarized in user-facing language in Result while the original
  VISA/SCPI diagnostic remains available in Result Detail.
- Complete sample history is not copied into the terminal job result; when saving is enabled, existing
  workflow files retain their persistence role.

Diagnostics uses the existing Doctor and Smoke Core operations.

- Doctor does not change scope configuration. It checks for an existing instrument error before taking
  the snapshot, proceeds with the snapshot only when no pre-existing error is found, and still performs a
  final system-error check afterward.
- Smoke drains stale system errors before validation and always runs its doctor snapshot, CH1
  measurements, 1000-point BYTE waveform transfer, screenshot transfer, and final system error check.
- The WebUI defaults to not saving Smoke artifacts; this still keeps the compact structured result in
  Result History but creates no Smoke output directory or files.
- Enabling **Save diagnostic artifacts** writes the existing Smoke report, SCPI log, waveform CSV and
  metadata, and screenshot under the shared PC output root.
- The Diagnostics workspace shows the latest Doctor or Smoke result for the current execution context
  directly below the controls; Result History is kept unchanged.
- A failed Smoke run keeps its partial diagnostic result, including the measurement timeout reason when a
  measurement query times out.

While `capture-monitor` runs, the SSE connection sends only transient updates newer than the browser's
last sequence.

- Each normal update contains one completed capture chunk plus compact counters and all-session metrics.
- Backend and frontend runtime state both discard oldest complete chunks at the configured retention
  boundary, so they do not retain unbounded waveform history or resend the full retained window on every
  event.
- A bounded reset is used only when a client has fallen behind the retained update window.
- The browser reconnects with the last event ID; disconnecting does not cancel the job.
- A terminal window remains available until the terminal snapshot is acknowledged through the existing
  status GET.
- If a new monitor supersedes it before acknowledgment, the older terminal window remains replayable for
  at least 15 seconds after completion or the last SSE disconnect, rejected subscription or recovery
  status read.
- This covers both a late first subscription and native EventSource reconnect. Active subscriptions
  continue to protect delivery.
- A consuming status GET defers physical release while SSE subscriptions to that terminal job are active;
  subsequent consuming GETs report the window as released.
- Recovery status reads use `release_monitor=false` so a lost response cannot consume the retained
  window.
- Superseded windows are reclaimed after terminal acknowledgment or expiry with no active subscription,
  without requiring another monitor submission.
- A stale replay cursor after expiry receives a reset with an empty retained window.
- The local server allows four concurrent SSE responses to leave HTTP/1.1 browser connections available
  for REST controls.
- Excess subscriptions receive HTTP 503; the WebUI uses its existing status recovery and retries SSE.
- Transient waveform arrays are WebUI-runtime data only: they are not copied into the final job result,
  CLI JSON, or Common Worker result and need not survive job completion.
- The run and retention summary shows the current monitor runtime state.
- Channel statistics cover all observed samples, while the waveform chart displays only the retained
  window.
- The rolling plot uses global sample index on X and pixel-aware min/max display decimation for large
  retained windows. Hover resolves exact retained raw sample values.
- Each capture's `time_s` remains local; repeated acquisitions stay separate rather than forming one
  continuous time-domain acquisition, and gaps may exist between them.

Queued jobs can be cancelled immediately.

- Running jobs accept a cooperative cancellation request and remain running until Core execution and
  session cleanup finish; blocking VISA I/O is not forcibly interrupted.
- Segmented Capture keeps the Core terminal result authoritative: a stop request that arrives after every
  requested segment has been exported does not replace `completed`, and a Core partial/error result is
  not relabeled as cancelled.
- Closing the Launcher or stopping the standalone server first stops accepting jobs, requests
  cancellation, and waits for running jobs to finish and close their own sessions before stopping
  Uvicorn.
- This shutdown has a timeout; if jobs do not finish or a session close fails, the Launcher displays
  **Shutdown incomplete** and remains available so Quit can be retried.
- The standalone server reports shutdown errors rather than claiming successful cleanup. No implicit Safe
  Cleanup is run.
- For a save-enabled Capture Monitor job cancelled after at least one successful capture, Core writes the
  stopped final retained window and the WebUI keeps the job cancelled. It does not re-capture or present
  cancellation as natural completion.
- Cancellation before the first successful capture creates no empty waveform CSV; with saving disabled it
  creates no workflow artifacts.
- Screenshot and waveform capture jobs register their generated artifacts.
- Instrument-side `save-image` and `save-waveform` commands return the Core save result but do not create
  host WebUI artifacts.
- The Result UI keeps structured result details but does not add artifact download links; use
  **Open Folder** in Basic Controls to view host-side files.
- Backend artifact registration and the job-scoped download API remain available, and downloads resolve
  only exact files registered by that job.
- Resolved artifacts must also remain inside its submitted output root.

The submitted PC output folder is the actual host-side output root.

- Screenshots and waveform captures write directly under that root using the existing Core/CLI timestamp
  naming convention. Serial Lister Export uses its explicit filename.
- Multi-file workflows retain their existing command-specific and timestamped output directories beneath
  the root.
- Jobs that do not create host-side artifacts do not create or validate the PC output folder, and Dry-run
  only plans paths without creating them.
- Both absolute and relative roots are accepted and created when an output command needs them; creation
  or write failures are reported instead of falling back.

During finite workflow execution, the central Result History shows the current completed work and elapsed
time for the active job.

- When a workflow has a fixed total, it additionally shows the completed/total count in the same summary.
- The `capture-monitor` workflow keeps its own waveform and metrics runtime presentation, and Generic
  Sequence keeps its own step-execution progress; these remain separate from the generic workflow
  progress shown in Result History.

## HTTP API

The local server exposes the following HTTP routes. They are a localhost adapter
contract for the browser UI and local API clients; command semantics, capability
gating, and validation remain owned by Core and the WebUI backend.

| Method and path | Purpose |
| --- | --- |
| `GET /` | Browser UI entry page (HTML). |
| `GET /api/health` | Liveness and identity: returns `status`, `package`, and `version`. |
| `GET /api/commands` | Command catalog metadata. `include_hidden=true` also returns browser-hidden commands (for example `display-vectors` and `list-resources`); the default is `false`. |
| `GET /api/models` | Registered planning-model catalog. |
| `GET /api/supported-devices` | Product-open connections per backend. Query `backend` is `system_visa` (default) or `@py`; any other value returns `400`. |
| `POST /api/sequence/validate` | Validate and normalize a Sequence document object; returns `ok` and the normalized `document`, or `400` on a validation error. |
| `POST /api/sequence/validate-text` | Validate Sequence JSON text sent as `{"text": "..."}` with the strict Core parser; returns `ok` and `document`, or `400` when `text` is not a string or parsing/validation fails. |
| `POST /api/pc-output/select-folder` | Open the Windows folder picker; returns `selected` and `folder_path` (`selected: false` when cancelled). Returns `503` when the picker is unavailable, including on non-Windows hosts. |
| `POST /api/pc-output/open-folder` | Create the effective folder when needed and open it through the Windows shell. Body `pc_output_dir` defaults to `data` (blank also means `data`); a non-string value returns `400`, and an unavailable shell opener (including non-Windows) returns `503`. |
| `POST /api/jobs` | Submit a command job (payload below). Success returns `202` with `ok`, `job_id`, and `status`. |
| `GET /api/jobs/{job_id}` | Job status/result snapshot. Query `after_sequence` (default `0`) limits monitor updates to those after that sequence; `release_monitor` (default `true`) controls whether retained monitor updates are released by this consuming read — pass `release_monitor=false` for a non-consuming recovery read. Unknown job returns `404`. |
| `POST /api/jobs/{job_id}/cancel` | Request cancellation. Unknown job returns `404`; a job that cannot accept cancellation returns `409`. |
| `GET /api/jobs/{job_id}/events` | Server-Sent Events stream of job snapshots. Supports `after_sequence` and the `Last-Event-ID` header for replay; unknown job returns `404`, and excess concurrent subscriptions return `503` (retry after a status recovery read). |
| `GET /api/jobs/{job_id}/artifacts/{name}` | Download one artifact file registered by that exact job; unknown job or artifact returns `404`. |
| `GET /static/...` | Static assets with `Cache-Control: no-store`, including the offline Help pages under `/static/help/` (`webui.html`, `webui.zh-TW.html`, and the supported-models pages). |

`POST /api/jobs` accepts the following JSON object fields. Unknown top-level fields return
`400` before job creation. For Live requests, parameters that can be rejected
independently of the instrument are checked before connecting. The detected
model determines the applicable channel, capability, and option limits.

| Field | Meaning |
| --- | --- |
| `command` | Required command ID from the catalog; an unsupported command returns `400`. |
| `mode` | `live`, `simulate`, or `dry-run`; defaults to `live`. A mode the command does not offer returns `400`. |
| `parameters` | Command parameter object; defaults to `{}`. Unknown parameters and invalid values return `400`. |
| `resource` | Explicit VISA resource. Required for Live execution except `list-resources`; when provided it must be a non-empty string. |
| `model_id` | Registered planning model for Simulate/Dry-run; defaults to `keysight-dsox4024a`. Ignored for Live, where the detected `*IDN?` model is authoritative. |
| `pc_output_dir` | Host output root; defaults to `data`. Must be a non-empty string unless the command's `save_results` is `false` where that option exists. |
| `visa_library` | `system_visa`, `@py`, or empty/omitted for the default. Only `@py` in Live mode selects PyVISA-py; other accepted values use System VISA. Any other value returns `400`. |

Status codes used by these routes: `202` job accepted; `400` invalid request,
payload, or business validation failure; `422` request parameter type or shape
rejected by framework validation before business validation; `404` unknown job or artifact; `409`
cancellation not accepted for the job's current state; `503` a local facility is
unavailable (folder picker/shell opener, job manager shutting down, or excess
SSE subscriptions).

## Core coverage boundary

The Command Workbench intentionally exposes operator-facing settings, captures, finite workflows, and
structured information commands that have a clear browser interaction.

- Resource discovery uses the hidden `list-resources` helper.
- System Information is a read-only presentation view under the System category in the Command Workbench.
  It has no standalone main-page section; its Read system information action runs the hidden
  `system-information-snapshot` command.
- The underlying `identify` backend remains responsible for resource/model detection and capability
  gating.

Advanced or diagnostic CLI paths are not automatically browser commands.

- Current intentional omissions include direct SCPI sending, broad cleanup operations, and
  worker/hardware-report tooling.
- Standalone low-level acquisition query commands are not exposed in the WebUI.
- Current sample rate, acquisition points, and record length are surfaced only through the read-only
  System Information workspace using Core's capability-aware acquisition readouts.
- No setter or direct control interface exists for these query-only values. These omissions avoid
  exposing a Core operation without an appropriate interaction, capability, and result model.
- Basic FFT unit and window values remain Core-validated text until Core exposes public option metadata
  that the WebUI can project without duplicating it.

## Language, Help, and current limitations

The existing Help button opens `/static/help/webui.html` or `/static/help/webui.zh-TW.html` according to
the current UI locale, in a new browser tab with `noopener`.

- Help assets use the existing no-store static-file service.
- System, Light, and Dark use the existing theme cookie; the current preference is passed in the Help
  URL.
- Electron opens only allowlisted same-origin local Help pages in the system browser and continues to
  deny other popups.
- Desktop shares WebUI Help and requires the local Host while those pages are read.
- CLI Help instead opens a bundled file directly, without a server.

Browser Launcher and Electron Desktop startup, directory builds, and their
shared `_internal` layout are documented in the [root README](../../README.md).
Offline Help maintenance is documented in [Help Maintenance](../help/README.md).


The browser UI supports English and Traditional Chinese (`zh-TW`).

- The selected locale is remembered locally. The Launcher itself is English-only.
- Command IDs, model IDs, VISA resources, SCPI, JSON keys, and raw diagnostics remain unchanged.
- For localization development and maintenance, see the
  [WebUI Localization Contract](localization-contract.md).

The WebUI does not include remote access, authentication, multi-instrument
sessions, WebSockets, general live waveform streaming, automatic Live Data
polling, dedicated FFT or Advanced Math
editors, or conditional editors for features not exposed by the current Core
APIs. Dry-run remains
limited to commands with existing Core planners; `capture-batch` and
`measure-log` are Live/Simulate only.
