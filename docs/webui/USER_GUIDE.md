# Scopes Tool WebUI and Desktop User Guide

The browser WebUI and Electron Desktop share the same controls and this guide.
They use Core's model, capability, and safety rules. Check
[Supported Models](../core/supported-models.md) for the exact supported
model/backend/transport combinations and optional feature limits.

## What the graphical interface can do

Use the WebUI or Desktop to inspect oscilloscope settings, control acquisition
and triggering, configure channels and measurements, retrieve screenshots and
waveforms to the PC, save to instrument storage, and run supported logging,
capture, or sequence workflows. Optional functions such as serial decoding,
segmented memory, and waveform generation depend on the connected model and
installed options. Both interfaces run locally on the instrument-connected PC;
neither is a cloud or remote-control service.

## Choose Your Interface

The Windows release includes three user-facing executables. They share the same
Core; Browser WebUI and Desktop use the same graphical interface.

| Executable | Interface | Best for |
| --- | --- | --- |
| `scopes-tool.exe` | CLI | Commands, scripts, and automation |
| `scopes-tool-webui-launcher.exe` | Browser WebUI | Graphical operation in a local browser |
| `Scopes Tool.exe` | Desktop | Graphical operation in an application window |

This guide covers Browser WebUI and Desktop. To open the bundled CLI guide,
open PowerShell in the extracted release folder and run
`.\scopes-tool.exe user-guide --lang en`. For a Python installation, use
`scopes-tool user-guide --lang en`.

## Start and close the application

For a Windows directory package, keep all extracted files together, including
the single shared `_internal` directory. Start `Scopes Tool.exe` for Desktop,
or `scopes-tool-webui-launcher.exe` for the browser Launcher. An already
installed Python application provides `scopes-tool-webui-launcher`.

The browser Launcher starts a localhost server and opens the browser after its identity and readiness
checks succeed.

- It begins at port 8025 and tries up to 100 ports when no port was explicitly selected. If necessary,
  enter a manual port in the Launcher.
- An explicitly selected occupied port fails without an automatic fallback.
- The direct `scopes-tool-webui` server defaults to `127.0.0.1:8025`; it does not provide the Launcher
  window.

Close the Launcher to stop its server; closing a browser tab alone does not stop it.

- Close the Desktop window to request Host shutdown. Both wait for active work and session cleanup.
- If **Shutdown incomplete** or a cleanup warning appears, leave the application available and retry
  closing after the operation finishes. Blocking VISA I/O is not forcibly interrupted. Shutdown does not
  implicitly run Safe Cleanup.

## Screen overview

| Area | What you use it for |
| --- | --- |
| Page header | Change language or theme and open Help. |
| Device / Resource | Select the VISA resource, scan for devices, and inspect the detected model. Use Settings (gear) to select the execution mode and backend or planning model. |
| Supported devices | Inspect the currently supported connections. Its backend tabs filter the list; they do not change the active VISA backend. |
| Live Data / Simulation Data | Read a snapshot of channels, horizontal settings, trigger, and acquisition. |
| Basic Controls | Run, Stop, Single, Force Trigger, screenshot shortcuts, and the shared PC output folder. |
| Commands | Use Show more commands to open the Command Browser and workspace. Choose a category, group (where provided), and command; edit parameters in the selected workspace. |
| Workspace Result | Review the latest successful result for the selected command and execution context. |
| Result / Result History | Follow submitted jobs, progress, and completion or failure. |
| Result Detail | Inspect full results and raw diagnostic information for the selected job. |

## Language, theme, and offline Help

Use the page header to choose English or 繁體中文 and cycle System, Light,
and Dark themes. Language is remembered in browser local storage; theme uses
the existing local cookie. The Launcher itself is English-only. Command IDs,
model IDs, SCPI, VISA resources, JSON keys, and raw diagnostics stay unchanged.

**Help** opens the bundled guide in the current interface language and passes the current theme
preference.

- Browser WebUI opens a new tab.
- Desktop opens the same local WebUI Help in the system default browser; keep the Desktop running while
  reading it. No separate Desktop Help bundle exists.
- Help needs no Internet connection, but WebUI-served pages need the local server to remain running.

## Select a mode and device

Start with **Simulate** to practice without hardware.

- Choose a registered planning model; the Core simulator supplies its identity and capabilities.
  Simulated outputs are still files when saving is enabled.
- **Dry-run** only plans the 11 commands that have Core planners: `acquisition` (query only),
  `measure`, `measure-sweep`, `capture`, `segmented-capture`, `capture-until`, `capture-monitor`,
  `measure-until`, `triggered-measure-loop`, `triggered-capture-series`, and `sequence`. Most
  workflows can be planned this way, but Periodic Capture (`capture-batch`) and Measurement log
  (`measure-log`) cannot; many settings are also unavailable, and no instrument session is opened.

For **Live**:

1. Check probes, input ratings, DUT, acquisition, and trigger conditions.
2. In Device / Resource settings select System VISA or PyVISA-py. System VISA
   requires separately installed Keysight IO Libraries or NI-VISA and never
   silently falls back to `@py`.
3. Enter your exact VISA resource or explicitly scan for resources. A scan
   uses live-only discovery and can open listed resources to query `*IDN?`.
   Do not guess instrument addresses or use an example placeholder as a device.
4. Select the intended resource and wait for identification. The detected
   `*IDN?` model is authoritative; a planning model cannot override it.
5. Use Supported Devices and the command availability explanation to confirm
   the selected connection is Product-open before running operations.

System VISA USB is Product-open for all seven registered models. System VISA
TCPIP and `@py` TCPIP are open only for DSOX4024A, DSOX4034A, and TBS2074.
`@py` USB is not Product-open. Bluetooth, GPIB, ASRL, and custom backends do
not gain Product support. Identification and discovery are diagnostics and do
not authorize other operations.

Changing mode, resource, or planning model changes the result context. A
previous context's values must not be used as the current instrument state.
An initial Live Data snapshot can run after a supported device is selected;
Live Data does not continuously poll or stream waveforms.

The initial mode is Live. Scan Device is unavailable in Simulate and Dry-run;
choose a planning model in Settings instead. Changing the VISA backend clears
the displayed scan results and identification; confirm the resource and its
identity again before running a Live command. The Supported devices list is
informational, not permission to run every command on that instrument.

## First simulated run

1. Open the Desktop app or browser Launcher and select **Simulate** in Device / Resource.
2. Choose a registered planning model. Do not use Scan Device for this hardware-free check.
3. In Command Browser, select an available read-only measurement and use its **Read** or **Run** action.
4. Check **Workspace Result** for the result and **Result History** for completion. If you later save a capture, set **PC output folder** and use **Open Folder** to find it.

## First live operation

Follow the Live connection steps above. Before operating the instrument, make
sure no other CLI, WebUI, Desktop, or external application is controlling the
same physical oscilloscope. Verify the detected model and connection, then use
Read live data to inspect the existing setup. Open Show more commands and
select a supported read-only measurement, choose a displayed channel with a
valid acquired signal, and read the result. Check Result History for success.
Only change settings or start an acquisition when the probe, DUT, and trigger
conditions are safe. Autoscale is not required to establish communication.

## Live Data

Live Data (Live mode) and Simulation Data (Simulate mode) show a read-only
snapshot, not a continuously refreshed trace.
Channel cards summarize the available channel state; Horizontal shows scale
and position, Trigger shows available type, source, level, slope and sweep,
and Acquisition separates memory mode from processing type (such as normal,
average or peak).

In Live mode, use **Read live data** after changing settings or when you need a
fresh snapshot. A supported Live resource can trigger one initial read; Live
requires confirmed identity.

In Simulate mode, entering the mode or selecting a supported simulated model
reads the snapshot once. Successful simulated instrument operations update
Simulation Data, including the simulator's Run, Stop or Single acquisition
state. Use **Read simulation data** to refresh manually. Simulation Data is not
physical instrument readback. Dry-run has no snapshot and changes no instrument
state.

Live State or Simulation State shows the local time of the last successful
snapshot. A failed refresh or failed/cancelled simulated operation can leave
the previous values and time visible with a warning; check the status before
using them. Changing the device or mode clears the snapshot. If segmented
memory is no longer needed, return to realtime mode explicitly.

## Commands and settings

Click **Show more commands**. Choose a category, then a group if present and
a command. The filter searches the current category only. Selecting a command
or changing a selector for display does not perform instrument I/O. Commands
not offered in the current mode may be absent; unsupported commands or
controls can be disabled with a reason. A supported connection or a readable
setting does not guarantee every setter or optional function is available.

For settings, use **Read current settings** (or the workspace's Read action),
edit the desired fields, then **Apply** and review the readback. Unapplied
edits are not overwritten by a later read of the same setting; some workspaces
discard edits when you switch commands or selectors. Information uses Read;
actions and workflows use Run or the specific action button. Only one
foreground operation, including device management, can run at a time.

### Basic Controls and Acquisition

| Control | Purpose |
| --- | --- |
| Run | Start continuous acquisition on the instrument. |
| Stop | Stop instrument acquisition; not the same as cancelling a WebUI job. |
| Single | Arm one acquisition; does not guarantee that a trigger has occurred. |
| Force Trigger | Force an armed acquisition to trigger; does not wait for acquisition completion. |
| Screenshot (Black Background) / Screenshot (White Background) | Retrieve an image to the PC where the selected background is supported. |
| Single + Wait (Acquisition Control) | Arm and wait for completion within a finite timeout (default 5 s). Force-on-timeout is optional and off by default; Advanced contains the polling interval. |

Acquisition Settings lets you read and apply supported acquisition processing
types and averaging counts. The allowed choices vary by model. Autoscale
automatically adjusts the instrument to the signal; Keysight models may offer
source/channel and acquisition options, while the registered Tektronix models
offer only the basic action. Autoscale can change channels, timebase, trigger,
cursors, Math, measurements and reference display and has no automatic
rollback. Review its effects before using it.

### System Information and diagnostics

In System, open System Information and Read to inspect device identity and
available acquisition information, including sample rate, acquisition points
or record length where supported. These values are read-only, not controls
for changing acquisition memory or sample rate. Diagnostic actions are
explained in Jobs, results, and stopping below.

### Channel and Timebase

| Setting | Purpose |
| --- | --- |
| Channel display | Enable or hide a selected analog channel. Enable channels needed for capture. |
| Vertical Scale / Range | Set voltage per division or full acquisition range where supported. |
| Channel Offset | Adjust the channel's vertical voltage offset. Read first to use the division shortcuts based on the current scale. |
| Channel coupling, Channel probe ratio, Channel bandwidth limit | Choose AC/DC coupling, probe attenuation and bandwidth limiting as supported. Match the actual probe and signal. |
| Channel impedance, Channel invert, Channel units, Channel vernier, Channel probe skew, Channel label | Adjust additional supported channel settings; confirm safe input impedance before applying. |
| Read Channel Information | Read the available settings for a selected channel. |
| Timebase scale | Adjust seconds per division. |
| Timebase position | Shift horizontal position; read first to use division shortcuts based on current time/div. |
| Timebase reference | Select Left, Center or Right where available. |

Choose the channel or timebase command, read the existing values, edit only
the intended fields, Apply, then check the readback. TBS2074 Timebase position
requires Horizontal Delay Mode already ON; Scopes Tool does not switch it
automatically. Tektronix does not expose the normalized full-range or
timebase-reference settings. Use Supported Models for exact limits.

### Trigger and Display

Trigger commands are grouped by purpose, including Edge, Pulse width,
Runt, Transition, Delay, Setup / Hold, Edge burst, TV, Type / Pattern / OR and External
where supported. The Pulse width group contains Glitch / pulse-width trigger.
Choose the actual trigger type separately from
editing its settings. Selecting a command does not change the active type.
Use Read trigger settings, edit the relevant source, level, slope, timing or
condition fields, then Apply that command. Sweep, coupling, reject and
holdoff have separate settings. There is no Apply All; switching commands or
groups discards unapplied Trigger edits without confirmation.

Display controls adjust supported label visibility, waveform persistence
(Minimum, Infinite or Timed where available), waveform intensity, or clear
the display. Read settings before Apply; clear is an explicit action. Not
every display setting is offered on every model.

Display vectors (`display-vectors`, drawing lines between adjacent acquired
points) has no separate Command Browser entry; it remains available to
API/backend callers in Live/Simulate for query and enable only — it cannot be
turned off through this command, and TBS2074 does not support it.

### Measurement

| Workspace | Purpose and operation |
| --- | --- |
| Single Measurement | Choose a channel and measurement item; Phase or Delay also needs a reference channel where supported. Select the measurement window where offered, then read the measurement. |
| Multiple Measurements | Select channels and measurement items. Add source/reference pairs for supported pair measurements, then Run to obtain the combined results. |
| Front Panel Measurements | Install one measurement at a time on the oscilloscope; read results, manage marker display or clear installed measurements where supported. Open Instrument Measurement Page explicitly when available. |
| Advanced Measurement Statistics | On supported 3000X/4000X models, configure and read instrument statistics (details below). |

For Advanced Measurement Statistics, read the settings first, configure
statistics display, Infinite or a maximum count of 2–2000, or relative
standard deviation where offered, then Apply and use Read statistics to read
the accumulated instrument statistics. Reset Statistics clears the
accumulated statistics.

Use an acquired signal on the intended channel and check the returned value
and units. The statistics are calculated by the instrument, not by the
browser, and are not polled automatically. 2000X does not offer advanced
statistics. Registered Tektronix models support a model-specific subset of
single-source measurements and front-panel installation, not the same
pair-measurement, result-query or advanced-statistics controls as Keysight.
Exact items and limits are listed in Supported Models.

### Cursor, FFT / MATH and Reference

- Cursor: read cursor state, choose a supported source and enter X1/X2 time
  or Y1/Y2 voltage positions as needed, then use Apply to submit the manual configuration.
  Readback shows available positions and deltas; Turn off cursors is a separate
  action. TBS2074 offers a function selector and selecting a cursor source
  can reset acquisition. Older registered Tektronix models support single-axis
  subsets.
- FFT / MATH: select the function and supported source(s) and read current
  settings before applying. FFT settings include Center frequency (Hz), Frequency span (Hz) and
  Window where available; 4000X offers additional controls. Math can provide
  display, vertical settings, arithmetic operators, transforms, filters,
  visualization or composite sources according to model. When reading a
  different Math family, the result may report the currently active operation
  instead of settings for the selected family. These use ordinary parameter
  forms, not a separate waveform analysis application.
- Reference waveform: select a supported reference slot and source, then use
  Save and display to save, display and read back the reference. Read reference state inspects the selected slot; Clear is separate. Reference waveform display
  controls visibility of slots 1 and 2 where supported. Reference labels edits
  the selected label; its label-visibility setting is global to the instrument,
  not just that reference. TDS2024B and TBS1052B do not expose Reference Memory.

### Annotation, DVM, WGEN and Demo Signals

- Annotation: select Annotation state and use Read annotation settings to
  inspect current values. Select Set annotation, edit text, color, background
  and supported slot/position fields, then Apply. Editing does not turn the
  annotation on; use Turn on annotation or Turn off annotation. Clear annotation text removes text.
- DVM: select the supported source and measurement mode, set auto range or
  enable where available, then read the DVM value. The feature can require
  an installed option.
- WGEN: select Waveform generator state and use Read generator settings.
  Select Generator function, Generator frequency, Generator amplitude, Generator offset
  or Generator load as supported, and Apply the individual setting.
  Setting a value does not turn the output on.
- Demo Signals: select Demo Signals state and use Read demo settings. Select
  Demo function or Demo phase as supported, and Apply the individual setting. Setting a value does not enable the output.

Use Generator output or Demo output only after checking the DUT,
wiring, load and signal levels. These functions are not available on every
model and a planning profile does not establish that an option is installed.

### Serial and Search

For serial analysis where supported, choose the Bus in Serial Decode, read
the current settings, select the intended protocol and configure its display
and protocol-specific fields. Apply decode settings writes the changed
settings and reads back the result. Supported configuration protocols include
UART, I2C, SPI and CAN according to the model. A recognized but unsupported
protocol may be displayed without an editable configuration.

Serial Trigger uses the bus's current decode protocol; configure the trigger
criteria for that protocol rather than choosing another protocol in the
trigger workspace. Serial Lister reads the display/reference state and
exports decoded data as CSV. Enable the intended decode display as needed;
reading the Lister does not enable it. Enter a filename for export under the
shared PC output folder. Switching Serial buses or the pending Decode
protocol asks before discarding relevant unapplied edits.

Search offers state, mode, count, event navigation where supported, and
serial search criteria. Read the selected command before editing; count is
read-only. For serial search, select the protocol command and Bus, then
Read serial settings, edit criteria and Apply. This does not separately
enable search or change decode mode. Switching Search commands or Bus
discards unapplied edits; navigation alone does not query the instrument.

### Segmented Memory

Read the current segmented-memory state. Where supported, set the segment
count and use Enter Segmented or Apply Count to select segmented mode. Select a segment to inspect
its state and available time tag. Segmented capture uses the configured
segment count in Live/Simulate, and starts and waits for its own acquisition.
Choose channels, points and format and start the capture. Dry-run instead
uses a planning count. Use Exit Segmented to return from segmented memory when finished;
do not assume capture or cancellation automatically exits the mode.

Recall Setup and arbitrary SCPI are not exposed in the Command Browser.

## Output folders and saved data

Set the shared **PC output folder** in Basic Controls. Blank means `data`.
**Select Folder** uses the Windows folder picker; cancelling leaves the value
unchanged. **Open Folder** creates the effective directory if needed and opens
it through the Windows shell. On non-Windows hosts both actions are
unavailable, so type the folder path manually. The setting is browser-session
state and is captured with each submitted job.

Screenshot and waveform capture write host files under this root.

- Workflows use their own subdirectories.
- Export Serial Lister requires a filename and will not overwrite an existing file.
- Output failures are reported instead of silently using another folder.
- Jobs without host artifacts do not create or validate the folder; Dry-run only plans paths.

Save image, Save waveform, and Save Setup use instrument-side storage.

- They do not create PC downloads and do not inherit the PC output folder.
- Image and waveform saves need explicit per-save filenames; setup saves use a slot or instrument-side
  file.
- TDS2024B and TBS1052B do not expose setup, reference memory, or instrument-side storage.
- TBS2074 supports native black PNG screenshots; TDS2024B BMP and TBS1052B JPEG have their own limits.
- Waveform capture on Tektronix uses displayed channels, BYTE, and at most 1000 requested points. It does
  not enable hidden channels automatically.

### Retrieve a screenshot or waveform

Choose a screenshot shortcut in Basic Controls or the Screenshot command in
Capture and use the supported background/format. Select at least one channel for Waveform Capture. First
enable the intended channels and complete a valid acquisition on the
instrument. Select the channels, requested points and supported transfer
format, then Run. Standalone waveform capture reads existing acquired data;
it does not start a new triggered acquisition or enable hidden channels.
Review the actual versus requested points and file count in the result,
then use Open Folder to inspect the PC files.

### Save to instrument storage

In Save / Export select Save image, Save waveform or Save Setup. Read the
available save settings, apply only needed settings, enter the explicit
destination and review the preview before saving. Image and waveform use
an instrument-side path and separate filename; extensions are not added
automatically. TBS2074 waveform saving also requires a source channel.
Setup uses a supported instrument slot or file and does not inherit the
image/waveform path. The Save Setup workspace saves only, not recalls.

## Workflows and Generic Sequence

Open Workflow in the Command Browser. Select the task, then configure the
supported channels, measurements, counts, intervals, conditions, trigger
timeouts and saving options shown for that task. Start with small finite
counts when checking a new setup.

| Workflow | When to use it |
| --- | --- |
| Measurement log | Record repeated measurements at the configured Measurement interval (s); choose supported Analog channels and Measurements or Channel pairs (optional). Set Row count, Logging duration (s), or both as needed. |
| Measure until | Monitor whether the selected measurement meets the condition using Comparison, Threshold and Workflow timeout (s). |
| Periodic Capture | Read waveform data repeatedly at the configured Capture interval (s) for a finite Capture count. |
| Capture until | Capture repeatedly until the waveform condition matches (details below). |
| Capture monitor | View repeated waveform records and session statistics in a bounded rolling window. |
| Triggered measurement loop | Repeatedly wait for trigger and measure using the selected measurement items, Trigger cycle count, Trigger timeout per cycle (s) and Cycle interval (s). |
| Triggered capture series | Start and wait for successive triggered acquisitions and retrieve their waveforms using Triggered capture count, Trigger timeout per capture (s) and Capture interval (s). |

For Capture until, choose Analog channels, Condition channel, Points per
capture and Format; evaluate the waveform using Condition metric, Comparison
and Threshold; and set Target match count (1–255), Workflow timeout (s) and
Capture interval (s). A match saves the same multi-channel acquisition that
was evaluated when saving is enabled, not a new capture.

Periodic Capture, Capture until and Capture monitor read already acquired
waveforms; enable the selected channels and acquire valid data first.
Triggered capture series and Segmented capture start and wait for their own
acquisition. Most workflows offer Dry-run planning; Periodic Capture
(`capture-batch`) and Measurement log (`measure-log`) are the exceptions and
are Live/Simulate only. Use
**Save results to files** where offered; standalone capture always saves.

### Capture monitor

Select Analog channels, Points per capture, Format, a finite Capture count,
relative Capture interval (s) and Retention points per channel. Saving is on by default; turn it off for an on-screen
run without workflow files. Run and follow the capture count, retention
summary, chart and channel statistics. The retention limit applies per
channel: oldest complete capture records are discarded when necessary.
Statistics cover all observed samples; the chart and saved CSV cover only
retained history. The horizontal plot uses a global sample index, not one
continuous acquisition time axis; successive records may have gaps. Hover
over the chart to inspect retained samples. This is not continuous real-time
waveform streaming.

### Generic Sequence

Under Workflow / Automation select Sequence. Add steps in order, set their
parameters and the loop count. Load or save a reusable .sequence.json/JSON
document; the sequence editor validates the document before execution.

| Action | Purpose |
| --- | --- |
| wait | Wait for the configured duration. |
| single | Start a single acquisition. |
| wait-trigger | Wait for a trigger within the configured limit. |
| measure | Read a supported measurement. |
| capture | Retrieve already acquired waveform data. |
| screenshot | Save an instrument screen image to the PC. |
| cleanup | Request the supported cleanup action explicitly; review its effects. |

Sequence allows 1–255 steps, 1–255 loops, at most 65,025 step executions and
at most 10 combined capture/screenshot steps per loop. The action choices
depend on model capability. Save results to files is enabled by default;
it cannot be disabled when capture or screenshot steps are present. Execute
submits the whole sequence as one job; review step progress and Result Detail.
Use Dry-run to validate a plan without hardware. Sequence cannot execute
arbitrary SCPI or automatically roll back all settings.

## Jobs, results, and stopping

Result History shows job progress and the states Queued, Running, Completed,
Failed, and Cancelled. Successful Dry-run jobs show **Planned**.

- Workspace Result shows the most recent successful result for the exact command and execution context. A
  later failure does not erase it.
- Use Result Detail for complete structured payloads and raw diagnostics; use Open Folder to view files.
  The UI does not add artifact download links.

Cancel job removes queued jobs immediately.

- Running jobs accept a cooperative stop request and remain running until Core execution and cleanup
  finish.
- Completed work can remain in artifacts; cancellation does not automatically restore every setting or
  run Safe Cleanup. Do not mistake a stop request for a completed shutdown.
- Segmented Capture keeps the actual Core terminal result, including a completion that occurs before a
  late cancellation request.

Doctor checks pre-existing status before its read-only snapshot and performs a final status check.

- Reading status may consume an error entry.
- Smoke performs measurements, waveform and screenshot transfers, and final status checks.
- Its WebUI **Save diagnostic artifacts** option is off by default; enabling it uses the shared PC output
  root.
- Run these diagnostics explicitly after considering their effects.

## Troubleshooting and limits

| Symptom | Action |
| --- | --- |
| Launcher cannot start | Check the selected local port; use the manual-port fallback when offered. |
| Resource appears but commands are disabled | Check detected identity, backend, transport, execution mode, and the support explanation. |
| System VISA fails | Install or repair the external IVI runtime. Selecting `@py` only works for its approved connections. |
| Settings show old values | Confirm the execution context, explicitly Read, and review unapplied edits before Apply. |
| Capture or screenshot fails | Check displayed channels, model format/point limits, instrument storage, and PC permissions. |
| Help fails to load | Keep the local server/Desktop running and verify the extracted installation is complete. |
| Shutdown remains incomplete | Wait for VISA I/O and cleanup, then retry closing; review the warning. |

- WebUI is localhost-only and provides no remote access or authentication,
  multi-instrument sessions, WebSockets, general waveform streaming, or
  automatic Live Data polling.
- FFT and Advanced Math use metadata-driven forms;
  there are no dedicated editors for every Core feature.
- Use CLI or documented
  integration APIs for operations intentionally omitted from the UI.
- Before
  sharing logs or saved files, remove private resource addresses and serial numbers.
