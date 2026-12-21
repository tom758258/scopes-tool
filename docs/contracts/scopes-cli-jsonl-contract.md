# Scopes CLI JSON / JSONL Contract

Worker schema version: `3`

Manifest schema version: `2`; ordinary CLI schema version: `2`.

Compatibility policy: `v3-only`

This document defines Scopes-specific CLI JSON and JSONL payloads. Shared
envelope rules are defined in
[Common CLI JSON / JSONL Contract](common-cli-jsonl-contract.md). Scopes worker
behavior and artifacts are defined in
[Scopes Worker Contract](scopes-worker-contract.md).

Worker HTTP and JSONL use exact integer schema 3, without fallback or
version negotiation. Directly forwarded Worker responses retain schema 3.
Ordinary one-shot CLI JSON, client-owned errors and dry-run previews, Manifest,
and capabilities keep schema 2. Domain artifact schemas remain independent.

Common fields such as `event`, `schema_version`, `timestamp_utc`, `run_id`,
`ok`, `message`, `fatal_error`, and `exit_code` keep their Common meanings
when present. This document lists only the Scopes-specific event fields,
command result fields, client fields, and artifact fields currently emitted by
`scopes-tool`.

## Contents

- [Worker JSONL Events](#worker-jsonl-events)
- [Worker Client JSON](#worker-client-json)
- [Single-Response JSON](#single-response-json)
- [Offline Tool Introspection](#offline-tool-introspection)
- [One-Shot Live Selection](#one-shot-live-selection)
- [Command Result Fields](#command-result-fields)
- [Artifact JSON](#artifact-json)
- [Compatibility Rules](#compatibility-rules)

## Worker JSONL Events

`scopes-tool worker --format jsonl` writes one JSON object per stdout line.
Human diagnostics belong on stderr or in text mode. The worker emits:

- `ready`: emitted after `/command`, `/status`, and `/stop` are reachable.
- `job_started`: emitted when a queued job begins execution.
- `job_finished`: emitted when a queued job reaches a terminal state.
- `summary`: emitted on controllable worker exit paths after the runtime
  has been created (including a bind failure after runtime creation).
  Startup validation that fails before runtime creation emits no `ready` or
  `summary` JSONL event; it reports only on stderr and exits `2`.

All runtime events include `schema_version: 3`, `timestamp_utc`, and the same
`run_id`. The Scopes `ready` event includes `service: "scopes-tool"`,
`host`, `port`, `mode`, `model`, `resource`, `command_url`, `status_url`,
`stop_url`, and `features: {"common.async_jobs": {"contract_version": 1}}`.
It means `/command`, `/status`, and `/stop` are reachable. It does not include
`trigger_url`.

`job_started` includes `job_id`, `worker_job_id`, and `command`. `job_finished`
includes `job_id`, `worker_job_id`, `command`, `state`, `ok`, `exit_code`,
`result`, `files`, and `error`.
`state` is one of `succeeded`, `failed`, or `cancelled`; only `succeeded` may
use `ok: true`. `result` carries the command's structured domain result and is
null when none exists, such as for queued jobs cancelled by `/stop`.
Terminal `exit_code` mirrors the one-shot command execution code for the job
(so a Core-precedence `succeeded` terminal can retain a non-zero mirrored
code); cooperative cancellation is reported with exit code `3`, and an
exception escaping command execution also uses `3`.
Success requires `ok: true` and `error: null`; failure requires `ok: false` and
a Common Error. Cancellation uses `ok: false` and retains cancellation
diagnostics. Common Error includes `category`, `code`, `message`, and
`details`. `details.domain_error` is present only on the exception/error
path, when an original domain error exists, with separate
`details.cancellation_error` when both diagnostics exist. A result-type
failure carried by `result` status alone (for example a workflow
`instrument_error` with no domain error) may therefore have an empty
`details` object; consumers must not require `details.domain_error`.
When existing Core precedence establishes success despite an adapter error,
Common `error` is null and optional terminal `domain_error` retains that
diagnostic for the consumer's shutdown and workflow assessment. `files`
lists artifacts present at completion. Terminal `timestamp_utc`, result, files,
and error are captured once and remain stable across later status polling.
`summary` includes
`accepted`, `succeeded`, `failed`, `cancelled`, `ok`, `fatal_error`, and
`exit_code`. An optional JSONL `status` contains `worker_state`, `fatal_error`,
`active_job`, and `last_job` under Common Status. Fatal Worker error events
include Common Error, `scope: "worker"`, and `fatal: true`.
Summary reports the Worker result; ordinary job failure need not fail a
multi-job Worker. Consumers continue through later cleanup/error evidence,
stdout EOF, and actual exit. Neither summary nor exit 0 clears known failure.
Worker exits retain `0/2/3` and interruption `130`; no additional `stopping`
event is required on natural completion.

### Optional native numeric stream events

When the Worker is explicitly started with `--streaming`, runtime
`features` additionally declares `common.streaming` version 1 with exactly
`["deferred_start"]`. Its ready event contains
`stream: {"lifecycle":"deferred_start"}` but no state. JSONL status and
HTTP status contain `stream.state` (`waiting`, `active`, or `ended`).
Ordinary Workers retain their existing Async Job event shapes with no
stream metadata.

The Scopes-specific `sample` event is one fully completed Measure cycle:
`index` is an integer increasing from 1 per runtime, `elapsed_seconds`
is seconds since this source started its read loop, and `values` maps stable
measurement IDs to objects with `value` (finite JSON number or null),
`unit` (string), `valid` (boolean), and `reason` (string or null).
`timestamp_utc` retains the Common event's UTC requirement. Invalid
items preserve a null value with a reason; an interrupted partial cycle
does not generate a sample. A natural or requested source end emits JSONL
`status` with `stream.state: "ended"` after the final sample and
before the normal Summary.

Streaming Summary retains Common terminal fields and existing Job counters,
and adds `stream_summary` with `completed_cycles`, `expected_cycles`
(integer or null), `invalid_measurements`, `stop_reason`, and
`data_integrity` (`unknown` before source start, `no_loss_detected` or `incomplete`).
A natural ended state alone does not prove complete data or worker shutdown.
See [Scopes Worker Contract](scopes-worker-contract.md#native-measure-streaming-optional)
for command schema, source readiness, admission, Stop, and process-exit rules.

## Worker Client JSON

`scopes-tool send-command`, `status`, `stop`, and `wait-ready` emit one
JSON object when called with `--json`.

Forwarded Worker JSON retains `schema_version: 3`; locally generated client
errors and dry-run previews use CLI `schema_version: 2`. Both include
`timestamp_utc`. A preview embeds a schema-3 Worker request in `request`.
`send-command` uses the worker command name in `command`; `status`, `stop`, and
`wait-ready` use the lifecycle CLI command name.

The Common client diagnostic fields from
[Common CLI JSON / JSONL Contract](common-cli-jsonl-contract.md) may appear
when knowable, including `client_command`, `method`, `url`, `endpoint`,
`timeout_ms`, `elapsed_ms`, `request_sent`, `reachable`, `http_status`, and
`error_phase`.

`send-command` sends the Common `/command` envelope with Scopes command names
from [Scopes Worker Contract](scopes-worker-contract.md). Successful responses
include the worker response fields, including `status`, `command`, `job_id`,
and `worker_job_id` when accepted. Validation and admission
failures merge the worker response envelope into client JSON, including
`command`, `job_id`, `reason`, `error`, and `message` when present.

`status` and `wait-ready` use the same status payload schema. Successful
responses include `service: "scopes-tool"`, `status`, `run_id`, `mode`,
`model`, `resource`, `queue`, `active_job`, `last_job`, `urls`,
`fatal_error`, and `timestamp_utc`. `run_id` must match the `ready` event from
the same worker session.

`status` and `wait-ready` include `worker_state` and runtime `features`.
Top-level `command_url`, `status_url`, and `stop_url` match ready; the nested
`urls` object preserves the same fields for existing consumers. No trigger
endpoint is declared. `wait-ready` requires a valid schema, non-empty runtime
identity, UTC timestamp, supported runtime features and same-origin control
URLs, `worker_state: "running"`, and `fatal_error: null`; HTTP 200 alone is
insufficient. An identity change while polling is a protocol failure.
HTTP 500 status-handler failures contain `status: "error"` and a Common Error,
not a Common Status snapshot.

Worker HTTP `400` is a validation failure and exits `2`. Runtime errors,
connection errors, timeouts, invalid responses, HTTP request failures, worker
HTTP `409`/`429`, and fatal worker failures exit `3`.
Accepted `/command` responses exit `0`, but accepted does not mean the Scopes
job succeeded; consume the worker's `job_finished` JSONL event for the terminal
outcome. `GET /status.last_job` exposes the same in-memory terminal view for
the most recent finished job.

Worker execution context is startup-bound. Startup `--model` maps to
`expected_model_id` in live mode and `planning_model_id` in simulate mode;
detected live identity remains authoritative. Scopes clients do not add a
request-level `context` to `/command`, and command arguments cannot override
startup mode, model, or resource.

## Single-Response JSON

Commands that accept `--json` write exactly one JSON object to stdout. SCPI
debug logs from `--log-scpi` go to stderr and are not part of the JSON
contract.

Top-level fields currently used by Scopes:

- `schema_version`: exact integer schema version `2`.
- `timestamp_utc`: UTC ISO 8601 timestamp with offset.
- `ok`: boolean result. `false` means the command failed or reported an
  instrument/system-error condition.
- `command`: CLI command name.
- `mode`: `dry_run`, `simulate`, or `live`.
- `resource`: VISA resource, simulator resource, dry-run resource, or
  environment-derived resource.
- `backend`: backend display name when known.
- `idn`: parsed `*IDN?` object when known.
- `capabilities`: model capability object when known. This object describes
  the runtime-supported and guarded feature surface for the detected model; it
  does not report live hardware validation status.
- `scpi`: object with `planned` and `sent` command lists.
- `result`: command-specific structured result.
- `files`: list of artifact descriptors with `kind` and `path`.
- `system_error`: latest system error object when queried.
- `error`: structured error object with `type` and `message`, or `null`.

Single-response one-shot JSON does not include worker-only fields such as
`event`, `run_id`, `message`, `fatal_error`, or `exit_code` unless a future
command explicitly documents them. Consumers should use process return code
plus `ok` and command-specific status fields. One-shot process exit codes
are: `0` success; `1` domain, instrument, or system-error failure (including
result-type workflow failures such as `condition_timeout`); `2` usage or
validation failure (including argparse errors, a missing required resource,
and unknown capabilities model IDs); `3` live identity mismatch in JSON
execution; and `130` cooperative workflow cancellation or
`KeyboardInterrupt`. These one-shot codes are distinct from Worker process
and Worker-client exit codes.

## Offline Tool Introspection

`scopes-tool manifest --json` and `scopes-tool capabilities --json` are offline
introspection commands for orchestrators. They create no VISA ResourceManager,
perform no resource discovery, open no instrument connection, start no Worker
or HTTP server, write no files, and never detect live identity. Success emits
exactly one JSON object on stdout with exit code `0`.

`manifest --json` reports static tool identity and Worker protocol support:

- `event`: `"tool_manifest"`.
- `schema_version`: exact integer `2`.
- `tool_id`: `"scopes"`.
- `tool_version`: installed distribution version.
- `worker_protocol`: object with the supported Worker protocol
  `schema_versions` (from the existing Worker schema version source) and the
  fixed `compatibility_policy: "v3-only"`, with `schema_versions: [3]`.
- `execution`: `model: "multi_job"`, `context_binding: "startup"`.
- `features`: `common.async_jobs` with `contract_version: 1`, plus optional
  `common.streaming` with `contract_version: 1` and
  `lifecycles: ["deferred_start"]`.

The domain Command Inventory defines ordinary `/command` entries as
`async_job`, including `stop-acquisition`. `measure-stream-start` is a
one-time `control`, not an Async Job; its response `kind` is `control`
whether or not the Worker opted in to streaming, and sending it to a Worker
started without `--streaming` is a validation failure (HTTP `400`). The Manifest
itself does not enumerate commands. `common.job_cancel` is not advertised.
Manifest support for `common.streaming` does not imply runtime adoption;
only a Worker explicitly started with `--streaming` adopts the feature.

It does not report per-model capabilities; use `capabilities` for that.

`capabilities --json` reports registered-model capability data read from the
Core canonical model registry:

- `event`: `"capabilities"`.
- `schema_version`: exact integer `2`.
- `timestamp_utc`: UTC ISO 8601 timestamp.
- `selection`: `requested_model` (null when omitted) and `source`
  (`requested_model` or `default_policy`). Without `--model`, the command uses
  the existing CLI planning-model default.
- `runtime_identity`: `detection_performed` is always `false`; this payload is
  registry planning data, not detected instrument identity.
- `model`: canonical identity fields (`model_id`, `vendor_id`,
  `canonical_model`, `display_name`, `series`, `driver_id`).
- `capabilities`: the same documented Capability JSON object used by other
  single-response commands.

Blank, unknown, unregistered, or mismatched model IDs fail closed with no fallback to
another model: text mode reports the error on stderr and JSON mode emits one
structured error object (`event: "error"`, `ok: false`, typed `error`, and
`exit_code: 2`), both exiting `2` per the Common usage-failure exit code.
The capabilities error object does not include `timestamp_utc`; only the
successful capabilities payload carries that field.

## One-Shot Live Selection

For one-shot commands, an explicit `--resource` or
`SCOPES_TOOL_RESOURCE` selects and opts in to that single live instrument.

`list-resources --live-only` is the separate discovery path that may open each
enumerated resource and query `*IDN?`. Live worker startup is governed by the
Scopes Worker Contract and still requires `--live --resource`.

## Command Result Fields

The field lists below are not exhaustive: they document the result fields
consumers may rely on for the listed commands, and commands or fields not
listed here may still emit additional result data. The authoritative field
set for a given run is the emitted `result` object itself; consumers must
ignore unknown fields. The Worker `/command` inventory in the
[Scopes Worker Contract](scopes-worker-contract.md) is authoritative for
which commands a Worker accepts, not this list.

Discovery and identification:

- `manifest`: offline `tool_manifest` identity object; see
  [Offline Tool Introspection](#offline-tool-introspection).
- `capabilities`: offline registered-model capability object; see
  [Offline Tool Introspection](#offline-tool-introspection).
- `list-resources`: `backend`, `resources`, `live_only`, `live_resources`.
  With `--live-only --json`, each `result.live_resources[]` entry preserves
  `resource` and `idn` and adds `model_id`: the Core registry's canonical physical
  model ID string for a registered vendor/model, or `null` for an unknown or
  unregistered identity. Unknown responders remain listed. Ordinary discovery
  remains passive; this field requires no additional `*IDN?` query.
- `identify`: `idn`, `capabilities`, `backend`, `timeout_ms`.
  With `--json`, both top-level `idn` and `result.idn` additionally contain
  canonical `model_id`, resolved by Core from the IDN already obtained.
  When existing identify policy permits an unknown or unregistered identity,
  `model_id` is `null`; existing rejection and exit-code behavior is unchanged.
  These additions retain ordinary CLI schema version `2` and all existing fields.
- `check-error`: `drain`, `max_reads`, `entries`; top-level `system_error`
  records the latest queried entry.
- `system-clear-status`: `operation: "clear"`, `command: "*CLS"`, and
  `cleared: true`.
- `system-opc`: `operation: "query"`, `command: "*OPC?"`, `complete: true`,
  and preserved `raw`.
- `system-status-byte`, `system-standard-event`, and
  `system-operation-status`: `operation: "query"`, exact `command`, bounded
  integer `value`, preserved `raw`, and low-to-high integer `set_bits`.
  `system-standard-event` is the destructive `*ESR?` read;
  `system-operation-status` uses `:OPERegister:CONDition?`, not `:RSTate?`.
- `system-options`: `operation: "query"`, `command: "*OPT?"`, preserved
  `raw`, and trimmed comma-separated `options`. A raw `0` remains visible and
  produces `options: ["0"]`.
- `cleanup`: `profile`, ordered `actions`, reported `skipped` actions with
  reasons, and `final_error_queue_clean`. Dry-run reports planned actions and
  uses `null` for the final error state. Native-status models also leave
  `final_error_queue_clean` null and return `post_command_status`; this field
  does not assert normalized queue cleanliness. `errors` is present only when
  the final error check reports an instrument error.
- `doctor`: `backend`, `timeout_ms`, `acquisition`, `channels`, `timebase`,
  and `edge_trigger` when a snapshot is taken. On Keysight, Doctor reads
  one system-error entry before the snapshot. If it reports an error, Doctor fails immediately with
  `result.failure_reason: "preexisting_system_error"`, preserves that entry in
  the outer `system_error`, and omits the snapshot fields. It does not clear
  status or drain the error queue. Otherwise, the snapshot and final
  system-error check proceed as usual. Tektronix uses its native workflow
  status preflight and final checkpoint instead. A preexisting error retains
  the same failure reason, with outer `system_error: null` and the native
  status in `result.post_command_status`. Non-edge or non-analog trigger
  details are nullable with `edge_trigger.unavailable_reason`; the snapshot
  does not change trigger type/source to obtain those details.

Control and setup:

- `run`, `stop-acquisition`, `single`: `action`, `command`.
- `single-wait`: `operation: "single-wait"` plus the existing trigger-wait
  fields: `wait_enabled`, `arm_command`, `poll_source`, `poll_command`,
  `timeout_ms`, `poll_interval_ms`, `force_on_timeout`, `force_command`,
  `outcome`, `forced`, `timed_out`, `poll_count`, `elapsed_ms`,
  `condition_values`, `raw_values`, `capture_allowed`,
  `capture_block_reason`, and `error`. It has no files or artifacts.
  Poll/arm/force metadata comes from the Core driver: Keysight retains
  operation_condition / :OPERegister:CONDition?; Tektronix uses busy / BUSY?.
- `reference-query`: actual `displayed` and `raw_displayed`, with `label` and
  `raw_label` nullable when the instrument has no reference label readback.
  Keysight continues to return its existing string labels.
- `force-trigger`: `operation`, `forced`, `scpi_command`, and
  `human_output`.
- `channel-*`: `channel`, `operation`, `command`, and the setting value such as
  `display`, `text`, `volts_per_division`, `volts`, `coupling`,
  `probe_ratio`, or `bandwidth_limit`.
- `channel-summary`: `channels`, with one read-only analog-channel entry
  containing `channel`, `display`, `label`, `scale`, `range`, `offset`,
  `coupling`, `impedance`, `invert`, `bandwidth_limit`, `units`, `vernier`,
  `probe_ratio`, and `probe_skew`. An unparseable optional field is `null`.
- `display-label`: `operation`, `command`, and `display_label`.
- `display-clear`: `operation: "display-clear"` and target-only `command`
  `:DISPlay:CLEar`.
- `display-persistence`: `operation: "display-persistence"`, target-only
  `command`, `mode`, and `seconds`; query results also include `raw_value`.
  `mode` is `minimum`, `infinite`, or `null`; `seconds` is a number or `null`.
  Numeric finite persistence uses `mode: null` and `seconds: <number>`.
- `display-intensity`: `operation: "display-intensity"`, target-only
  `command`, and integer `value`; query results also include `raw_value`.
  The shared 2000X/3000X/4000X waveform intensity SCPI path is
  `:DISPlay:INTensity:WAVeform`.
- `display-vectors`: `operation: "display-vectors"`, target-only `command`,
  and boolean `value`; query results also include `raw_value`. Setting OFF is
  unsupported in the common display surface.
- `annotation`: `operation`, `commands`, `slot`, `enabled`, `text`, `color`,
  `background`, `x`, and `y`. Query results always include `x` and `y`; they
  are `null` for models without annotation position support. Annotation query
  results preserve instrument semantics using canonical SCPI enum values, not
  raw readback strings or CLI input aliases. Value forms are distinct:
  CLI input aliases include `white`, `marker`, and `transparent`; SCPI command
  tokens include `WHITE`, `MARKer`, and `OPAQ`; query canonical enums include
  `WHITE`, `MARK`, `DIG`, `OPAQ`, and `TRAN`. Color readback abbreviations
  such as `WHIT` are accepted and normalized to stable canonical values such as
  `WHITE`; background readback canonical values remain `OPAQ`, `INV`, and
  `TRAN`.
- `timebase-*`: `operation`, `command`, and `seconds_per_division` or
  `position_seconds`.
- `trigger-edge`: `operation`, `commands`, `source_channel`, `level_volts`,
  `slope`.
- `trigger-edge-source`: `operation`, `command`, `source`, and
  `source_channel`. Configure results use `operation: "set"`; `source` is
  `analog-channel`, `external`, or `line`, and `source_channel` is null for
  external/line. Query results use `operation: "query"` and additionally
  preserve stripped `raw_source`; unsupported, digital, WaveGen, `NONE`, and
  unknown readbacks use null `source` and null `source_channel`.
- `trigger-edge-slope`: `operation` and `command`. Configure results include
  canonical `slope` (`positive`, `negative`, `either`, or `alternate`). Query
  results include normalized nullable `slope` plus stripped `raw_slope`; an
  unknown readback preserves `raw_slope` and has null `slope`.
- `trigger-edge-level`: `operation`, `command`, and `source_channel`.
  Configure results include finite `level_volts`. Query results include finite
  parsed `level_volts` and stripped `raw_level`. The command always names the
  analog source channel and does not use an active-source implicit level form.
- `external-trigger-range`: `operation` and `command`. Configure results
  include finite positive `range_volts`. Query results include finite parsed
  `range_volts` and stripped `raw_range` from `:EXTernal:RANGe?`.
- `trigger-edge-external-level`: `operation` and `command`. Configure results
  include finite `level_volts`. Query results include finite parsed
  `level_volts` and stripped `raw_level`; all SCPI is External-qualified and
  does not use an active-source implicit level form.
- `external-trigger-probe`: `operation` and `command`. Configure results
  include finite positive `attenuation`. Query results include finite parsed
  `attenuation` and stripped `raw_attenuation` from `:EXTernal:PROBe?`.
- `external-trigger-units`: `operation` and `command`. Configure results
  include canonical `units` (`volts` or `amps`). Query results include nullable
  normalized `units` and stripped `raw_units`; unknown future readbacks remain
  raw with null normalized units.
- `external-trigger-settings`: query-only `operation: "query"` and `command:
  ":EXTernal?"`; results include nullable `probe_attenuation`, `range_value`,
  `units`, `bandwidth_limit_enabled`, and stripped `raw_response`.
- `trigger-mode`: query results include `operation: "query"`, `command`,
  canonical `mode`, and preserved `raw_mode`. Configure results include
  `operation: "configure"`, `command`, canonical `mode`, and
  `state_changing: true`. Some Tektronix modes require multiple SCPI commands;
  `command` names the first business command, while top-level `scpi` remains
  authoritative for the complete sent/planned sequence. Dry-run results retain
  the existing driver planning shape rather than implying instrument readback.
- `trigger-sweep`: `operation` and `command`. Configure results include
  normalized `mode` (`auto` or `normal`) and `state_changing: true`. Query
  results include normalized `mode` and preserved `raw_value`.
- `trigger-noise-reject`: `operation` and `command`. Configure results include
  boolean `enabled` and `state_changing: true`. Query results include
  normalized boolean `enabled` and preserved `raw_value`.
- `trigger-hf-reject`: `operation` and `command`. Configure results include
  boolean `enabled` and `state_changing: true`. Query results include
  normalized boolean `enabled` and preserved `raw_value`.
- WGEN commands return `operation` and concrete `command`.
  Configure results include the canonical configured field and
  `state_changing: true`; query results include normalized values and raw
  readbacks. `wgen-query` returns ordered `commands`, `enabled`/`output_raw`,
  nullable `function` plus `function_raw`, `frequency_hz`/`frequency_raw`,
  `amplitude_volts`/`voltage_raw`, `offset_volts`/`offset_raw`, and
  `load`/`load_raw`. Unknown function readbacks use `function: null`.
- `serial-status`: `operation: "status"`, ordered `commands`, integer `bus`,
  nullable canonical `mode` with preserved `raw_mode`, boolean `display`,
  nullable `protocol` (`uart`, `i2c`, `spi`, or `can`), and nullable `config`.
  When the bus mode is one of the four CLI-supported protocols, status queries
  that protocol's decode settings and `config` carries the same canonical and
  `raw_*` fields as the matching `serial-<protocol>-show` result, minus the
  duplicated `bus`/`mode`/`raw_mode`. Any other mode uses `protocol: null`
  and `config: null` without querying unrelated subsystems. A failed mode,
  display, or protocol query fails the whole status; `null` never marks a
  partial success.
- `serial-mode`: `operation`, `command`, integer `bus`, nullable canonical
  `mode`, and nullable `raw_mode`. Configure results use the configured mode,
  `raw_mode: null`, and `state_changing: true`; query results preserve
  `raw_mode`. A `NONE` readback uses `mode: null`.
- `serial-enable` and `serial-disable`: `operation: "configure"`, `command`,
  integer `bus`, boolean `enabled`, nullable `raw_state` (always `null` for
  configure results), and `state_changing: true`. There is no display query
  spelling; display state is read through `serial-status`.
- `serial-uart-set`, `serial-i2c-set`, `serial-spi-set`, and `serial-can-set`:
  `operation: "configure"`, ordered `commands`, integer `bus`, supplied
  canonical protocol fields with `null` raw fields, and `state_changing:
  true`. The matching `serial-uart-show`, `serial-i2c-show`,
  `serial-spi-show`, and `serial-can-show` commands return `operation:
  "query"`, query `MODE?` first, preserve raw values, and fail before
  protocol fields when the current mode does not match. Sources are
  `channelN` or `external`; I2C is represented by the instrument `IIC`
  token, and CAN uses `difl` as the canonical differential signal value.
- `serial-trigger-uart-set` and `serial-trigger-uart-show`: `operation`,
  `mode`/`raw_mode`, `selected`, `trigger_mode`/`raw_trigger_mode`, and
  UART trigger `type`/`raw_type`. Data trigger results also include
  `data`/`raw_data` and `qualifier`/`raw_qualifier`; these fields are null for
  non-data types or when the bus is not currently in UART mode, and
  `selected` is false for a non-UART bus. Query returns
  the current bus and global trigger modes first and does not send
  UART-specific queries for a non-UART bus. Configure results include
  `state_changing: true`, write all criteria before the final
  `:TRIGger:MODE SBUS<n>` selection, and preserve actual raw readbacks. The
  user must configure the UART bus through Serial configuration first; this
  command does not modify decode settings or run, single, wait, or capture.
  The supported UART trigger subset excludes burst, idle-time, 9-bit,
  pattern-sequence, and other protocol triggers.
- `serial-trigger-i2c-set`, `serial-trigger-i2c-show`,
  `serial-trigger-spi-set`, `serial-trigger-spi-show`,
  `serial-trigger-can-set`, and `serial-trigger-can-show`:
  `operation`, protocol, integer `bus`, `mode`/`raw_mode`, `selected`,
  `trigger_mode`/`raw_trigger_mode`, canonical `type`/`raw_type`, and
  protocol-specific canonical/raw fields. Configure results include
  `state_changing: true`; criteria writes precede the final
  `:TRIGger:MODE SBUS<n>` write. Query returns `null` protocol-specific fields
  and `selected: false` for a nonmatching Bus mode without sending
  protocol-specific queries. Dry-run query `commands` contain only
  `:SBUS<n>:MODE?` and `:TRIGger:MODE?`. These commands require Serial
  configuration first, do not change decode settings or display, and do not
  run, single, wait, or capture.
- `serial-lister-status`: `operation: "query"`, ordered `commands`, canonical
  `display` and `reference`, and preserved `raw_display` and `raw_reference`.
  The aggregate query does not request `:LISTer:DATA?`.
- `serial-lister-display`: `operation`, `command`, canonical `display`, and
  nullable `raw_display`. Configure results include `state_changing: true`.
- `serial-lister-reference`: `operation`, `command`, canonical `reference`,
  and nullable `raw_reference`. Configure results include
  `state_changing: true`.
- `serial-data`: `operation: "export"`, `command: ":LISTer:DATA?"`,
  `output_path`, and `bytes_written`. The host CSV is listed in the existing
  top-level `files` artifact list; CSV bytes are not embedded in JSON. Dry-run
  results do not claim transferred bytes and use the existing null/omitted
  dry-run convention.
- `search-state`: `operation` and `command`. Configure results include boolean
  `enabled`, `raw_state: null`, and `state_changing: true`. Query results
  include normalized boolean `enabled` and preserve `raw_state`.
- `search-mode`: configure results include `operation: "configure"`, ordered
  `commands` with `:SEARch:STATe 1` before `:SEARch:MODE`, canonical `mode`,
  `enabled: true`, `raw_mode: null`, and `state_changing: true`. Query results
  include `operation: "query"`, `command`, nullable canonical `mode`, boolean
  `enabled`, and preserved `raw_mode`; an `OFF` readback uses `mode: null` and
  `enabled: false`.
- `search-count`: query-only results include `operation: "query"`, `command`,
  integer `count`, and preserved `raw_count`.
- `search-event`: results include `operation`, `command`, `event`, and optional
  `raw` for queries or `state_changing: true` for configuration.
- `serial-search-uart`, `serial-search-i2c`, `serial-search-spi`, `serial-search-can`: configure results include `operation: "configure"`, `protocol`, `bus`, `mode`, canonical ordered business `commands`, and `state_changing: true`; configure `commands` exclude session-level `*IDN?` and `:SYSTem:ERRor?`. Query results include `operation: "query"`, `protocol`, `bus`, `search_enabled`, trimmed `raw_search_state`, `search_mode`, trimmed `raw_search_mode`, `selected`, `mode`, `raw_mode`, plus protocol-specific canonical/raw fields. The only successful nullable protocol modes are the documented 4000X-only I2C/CAN readbacks; other malformed readbacks fail with `SearchResponseError`.
- Save/export setting queries include `instrument_side: true`,
  `operation: "query"`, the target `command`, a canonical lowercase or boolean
  value, and preserved `raw_response`. Configure results use
  `operation: "configure"`, the canonical input value, and
  `state_changing: true`.
  `save-waveform` accepts optional `--source-channel N`; Tek requires a model-valid
  analog channel, while Keysight retains filename-only behavior. This input does
  not change the save result schema. For `save-waveform-format`, Keysight
  public values are `ascii-xy`, `csv`, and `binary`; on TBS2074 the only
  public settable value is `csv` (native SPREADSheet), and a query may read
  back `internal`, which is not a settable public value.
  `save-image` and `save-waveform` results use `instrument_side: true`, their
  command name as `operation`, explicit `filename`, executed `command`,
  `operation_complete: true`, and preserved `raw_operation_complete`. These
  commands create no host-side command files.
- `trigger-edge-coupling`: `operation` and `command`. Configure results include
  `coupling` (`ac`, `dc`, or `lf-reject`). Query results include normalized
  `coupling` and preserved `raw_value`.
- `trigger-edge-reject`: `operation` and `command`. Configure results include
  `reject` (`off`, `lf-reject`, or `hf-reject`). Query results include normalized
  `reject` and preserved `raw_value`.
- `trigger-pulse-width`: `operation` and `commands`. Configure results include
  `channel`, `source`, `polarity`, `qualifier`, optional `time_seconds`,
  optional `min_time_seconds`/`max_time_seconds`, optional `level_volts`, and
  `state_changing: true`. Query results include normalized `mode`, `source`,
  `source_kind`, `channel`, `digital`, `polarity`, `qualifier`,
  `greater_than_seconds`, `less_than_seconds`, `range_min_seconds`,
  `range_max_seconds`, `level_volts`, and preserved `raw` readbacks.
- `trigger-runt`: `operation` and `commands`. Configure results include
  `channel`, `source`, `polarity`, `qualifier`, `time_seconds`,
  `low_level_volts`, `high_level_volts`, and `state_changing: true`.
  `time_seconds` is `null` for `qualifier: "none"`. Query results include
  normalized `mode`, `source`, `source_kind`, `channel`, `polarity`,
  `qualifier`, `time_seconds`, `low_level_volts`, `high_level_volts`, and
  preserved `raw` readbacks. Query mode reads LOW/HIGH levels only when the
  source readback safely parses as an analog channel.
- `trigger-transition`: `operation` and `commands`. Configure results include
  `channel`, `source`, `slope`, `qualifier`, `time_seconds`,
  `low_level_volts`, `high_level_volts`, and `state_changing: true`.
  Query results include normalized `mode`, `source`, `source_kind`, `channel`,
  `slope`, `qualifier`, `time_seconds`, `low_level_volts`,
  `high_level_volts`, and preserved `raw` readbacks. Query mode reads LOW/HIGH
  levels only when the source readback safely parses as an analog channel.
- `trigger-setup-hold`: `operation` and `commands`. Configure results include
  `mode: "setup-hold"`, `clock_source`, `clock_channel`,
  `clock_source_kind`, `data_source`, `data_channel`, `data_source_kind`,
  `slope`, `setup_time_seconds`, `hold_time_seconds`, and
  `state_changing: true`. Query results include normalized `mode`, `raw_mode`,
  clock/data source raw and parsed fields, slope raw and parsed fields,
  setup/hold time raw and parsed fields, and preserved `raw` readbacks. The
  configure surface is DSO analog-channel-only; query tolerates digital or
  unknown source readback by leaving parsed analog channels null.
- `trigger-edge-burst`: `operation` and `commands`. Configure results include
  `mode: "edge-burst"`, `source_channel`, `source`, `slope`, `count`,
  `idle_time`, optional `level_volts`, and `state_changing: true`. Query
  results include normalized `mode`, nullable `source_channel`, nullable
  `slope`, nullable `count`, nullable `idle_time`, nullable `level_volts`, and
  preserved `raw_mode`, `raw_source`, `raw_slope`, `raw_count`,
  `raw_idle_time`, and `raw_level` readbacks. Query mode reads analog edge
  level only when the source readback safely parses as an analog channel.
- `trigger-tv`: `operation` and `commands`. Configure results include
  `mode: "tv"`, `source_raw`, `source_channel`, `standard_raw`, normalized
  `standard`, `tv_mode_raw`, normalized `tv_mode`, `line_raw`, nullable
  `line`, `polarity_raw`, normalized `polarity`, and
  `state_changing: true`. Query results include the same normalized and raw
  readback fields. Query preserves digital, external, extended-standard,
  unsupported TV mode, non-integer line, and unknown polarity readbacks without
  failing solely because they are outside the configure surface.
- `trigger-pattern`: `operation` and `commands`. Configure results include
  `mode: "pattern"`, `format: "ascii"`, `pattern`, `qualifier: "entered"`, and
  `state_changing: true`. Query results include normalized `mode`, `format`,
  `pattern`, `qualifier`, optional `edge_source_raw`, optional `edge_raw`,
  `raw_pattern_response`, and preserved `raw` readbacks.
- `trigger-or`: `operation` and `commands`. Configure results include
  `mode: "or"`, uppercase `pattern`, `raw_pattern`, and
  `state_changing: true`. Query results include normalized `mode`, `raw_mode`,
  normalized uppercase `pattern` when the OR readback is a common valid quoted
  or unquoted `R/F/E/X` string, `raw_pattern`, and preserved `raw` readbacks.
  The mapping is DSO analog-only: pattern positions are CH4, CH3, CH2, CH1
  on 4-channel DSO models and CH2, CH1 on 2-channel DSO models. MSO/digital OR
  trigger mapping is not implemented.
- `trigger-holdoff`: query results include `operation: "query"`, `command:`
  `:TRIGger:HOLDoff?`, and `seconds`. Configure results include `operation:`
  `set`, final fixed-holdoff `command`, ordered `commands`, and `seconds`.
  On 4000X profiles `commands` contain `:TRIGger:HOLDoff:RANDom OFF` followed
  by `:TRIGger:HOLDoff <seconds>`. On 2000X/3000X profiles `commands` contain
  only `:TRIGger:HOLDoff <seconds>`.
- `cursor`: `operation`, `commands`, `source_channel`, `x1_seconds`,
  `x2_seconds`, `y1_volts`, `y2_volts`, `function`, `auto_timebase`,
  `auto_vertical`, and `diagnostic`. `source_channel`, `x1_seconds`, `x2_seconds`,
  `y1_volts`, `y2_volts`, and `function` are nullable. `function` is present on
  Tektronix configure results and absent on Keysight ones. Keysight configure
  results report requested
  positions, with omitted positions `null`; Tek configure results report actual
  active-axis readbacks and inactive/unestablished axes as `null`.
  Core `cursor_source_selection` describes source behavior. With `independent`
  selection, existing source isolation and supported axis subsets apply. With
  `selected-waveform` selection (TBS2074), setting cursors leaves the requested
  source selected and displayed. Selecting/enabling it resets acquisition and
  may replace waveform data; no selection write is sent when already selected
  and displayed. Without an explicit `--function`, X-only uses VBArs, Y-only
  HBArs, and combined X/Y SCREEN. An explicit `function` of `off`, `screen`,
  `waveform`, `vbars`, or `hbars`
  overrides that derivation, and the reported `function` field carries the
  effective value. `off` and `waveform` switch the function only, take no
  positions, and require no source channel; `vbars` accepts only X positions
  and `hbars` only Y positions. Requested axes use seconds/physical volts,
  and only supplied position registers are written. Changing source, mode or
  units can alter the presentation of omitted positions. Auto-timebase follows
  the model's horizontal span; auto-vertical remains unsupported on Tek.
  TBS2074 validates physical volts through `CH<x>:YUNit?` on CH1-CH4, so
  CH3/CH4 cursor validation does not mutate the waveform transfer source.
  Hardware errors or a later unit-check failure can leave earlier authorized
  selection/scale changes in place. Query/off do not select or enable a
  front-panel source.
- `acquisition`: `operation`, `commands`, `type`, `scpi_type`, `count`.
- `sample-rate`: `operation`, `sample_rate_hz` for current-rate queries,
  `query_kind` and `maximum_sample_rate_hz` for maximum-rate queries,
  `raw_value`, `unit`, `scpi_command`, and `human_output`.
- `acquisition-points`: `operation`, `acquisition_points`, `raw_value`,
  `unit`, `scpi_command`, and `human_output`.
- `record-length`: `operation`, `record_length_points`, `raw_value`, `unit`,
  `scpi_command`, and `human_output`. Available only for 4000X profiles.
- `segmented-memory`: query results retain `operation: "query"`, normalized
  `mode`, nullable `configured_segments`, `acquired_segments`,
  `selected_segment`, and `time_tag_s`, plus preserved raw readbacks.
  Configure results are minimal: enable reports `operation: "enable"`,
  `mode: "segmented"`, and `configured_segments`; disable reports
  `operation: "disable"`, `mode: "realtime"`, and nullable
  `configured_segments`. Query realtime mode leaves segmented-specific fields
  null, and zero acquired segments leaves selected segment and time tag null.
  Configuration does not start acquisition, capture data, or export artifacts.
- `segmented-capture`: results include `operation: "segmented-capture"`,
  `status` (`completed`, `cancelled`, `partial`, `failed`, or dry-run `planned`),
  `output_dir`, `manifest_path`, `scpi_log_path`, `channel`,
  `requested_segments`, `configured_segments`, `acquired_segments`,
  `exported_segments`, `points`, `format`, `initial_mode`, `final_mode`,
  `vertical_unit`, and polling metadata. The top-level `files` list contains the
  manifest, SCPI log,
  and successfully written per-segment CSV files. Samples are not embedded in
  JSON; cancelled, partial, or failed runs preserve already written CSV artifacts.
- `autoscale`: `operation`, `commands`, `source_channels`, optional
  `fallback`.
- `setup-save` and `setup-recall`: `operation`, `command`, `slot`, `file`.
- `fft`: `operation`, `commands` or query fields, `function`,
  `source_channel`, `units`, `window`, `center_hz`, `span_hz`, `display`.
  `fft --query` reports the CLI action as `operation: "query"` and the
  raw instrument math operation as `fft_operation`. It additionally reports
  canonical `fft_operation_canonical`. Configure results add canonical
  `fft_operation_canonical`; on 4000X they can also include `start_hz`,
  `stop_hz`, `gate`, `phase_reference`, `detection_type`, and
  `detection_points`. Query results
  add `start_hz`, `stop_hz`, `gate`, `detection_type`, `detection_points`,
  `bin_size_hz`, `sample_rate_hz`, `resolution_bandwidth_hz`, and nullable
  `phase_reference`. The 4000X-only fields are null for basic-series queries.
- `math-display`: configure results include `operation: "set"`, `function`,
  boolean `enabled`, and executed `command`. Query results include
  `operation: "query"`, `function`, boolean `enabled`, and stripped `raw`.
- `math-vertical`: configure results include `operation: "set"`, `function`,
  nullable `scale`, `range`, and `offset`, plus ordered executed `commands`.
  Query results include `operation: "query"`, `function`, and numeric `scale`,
  `range`, and `offset`.
- `math-operator`: configure results include `operation: "set"`, `function`,
  canonical `math_operation`, canonical analog-channel `source1` and `source2`,
  and ordered executed `commands`. Query results include `operation: "query"`,
  `function`, canonical `math_operation`, `source1`, and `source2`, plus
  stripped `operation_raw`, `source1_raw`, and `source2_raw` readbacks.
- `math-composite-source`: configure results include `operation: "set"`,
  canonical `math_operation`, canonical analog `source1` and `source2`, and
  ordered executed `commands`. Query results include `operation: "query"`,
  canonical `math_operation`, `source1`, and `source2`, plus stripped
  `operation_raw`, `source1_raw`, and `source2_raw` readbacks. This global
  2000X/3000X command has no `function` field.
- `math-transform`: configure results include `operation: "set"`, `function`,
  canonical `math_operation`, canonical `source`, nullable
  `input_offset`, `gain`, and `linear_offset`, plus ordered executed
  `commands`. Query results include `operation: "query"`, `function`,
  canonical `math_operation` and `source`, stripped `operation_raw` and
  `source_raw`, and the same nullable operation-specific numeric fields.
- `math-filter`: configure results include `operation: "set"`, `function`,
  canonical `math_operation` and `source`, nullable `cutoff_hz`,
  `average_count`, and `smooth_points`, plus ordered executed `commands`.
  Query results include `operation: "query"`, `function`, canonical
  `math_operation` and `source`, stripped `operation_raw` and `source_raw`,
  and the same nullable operation-specific numeric fields.
- `math-visualization`: configure results include `operation: "set"`,
  `function`, canonical `math_operation`, nullable canonical `source`,
  `source2`, `measurement`, and integer `measurement_slot`, plus ordered
  executed `commands`. Query results include `operation: "query"`, `function`,
  canonical `math_operation`, nullable canonical `source`, `source2`,
  `measurement`, and `measurement_slot`, plus nullable stripped
  `operation_raw`, `source_raw`, `source2_raw`, and `measurement_raw`
  readbacks. Non-applicable fields are `null`.
- `math-clear`: results include `operation: "clear"`, `function`,
  `cleared: true`, and executed `command`.
  It applies to 4000X `average`, `max-hold`, and `min-hold` accumulations.
  Visualization source may be `composite` on 2000X/3000X or a lower-numbered
  canonical `math1` through `math3` on 4000X.

These Math result shapes are instrument-side contracts. No bus-operation result
shape, host-side Math execution mode, waveform Math artifact, or generic
expression result is defined.

Tektronix composed workflows use a native status checkpoint after each unit
of work. The outer `system_error` remains null; `result.post_command_status`
contains `source: "tektronix-sesr"`, integer `value`, SESR `raw`, `event_raw`,
`events` (code/message/category), `complete`, `destructive_read: true`, and
`is_error`. Sample, measurement and step records expose the same status beside
`system_error: null` where applicable. These fields describe a consumed native
SESR/event cohort, not a normalized system-error queue. Invalid responses,
overflow or incomplete status fail closed. Preflight stale events are reported;
Doctor stops on preexisting errors, while other workflows may proceed after a
complete preflight. See the [Tektronix status boundary](../core/README.md#native-workflow-status).

Acquisition-check reports unsupported profile modes as skipped. For native
status models, requested restoration includes a status checkpoint and actual
readback in `restore`; `succeeded` requires both to pass. Sequence accepts only
Core's `supported_sequence_actions` and validates every step before writes.
These result additions do not change JSONL lifecycle or exit-code meanings.

Measurement and artifact-producing flows:

- `measure`: `item`, `channel`, optional `reference_channel`, `value`, `unit`,
  `valid`, `raw_value`, `reason`, `parameters`, and `command`.
  Tektronix single-source measurements temporarily configure immediate TYPE/SOURCE
  and restore both even after a query failure. measure/capture use the driver
  post-command status seam; Tek SESR is reported as result.post_command_status
  with outer system_error null, rather than a normalized error-queue entry.
- `measure-install`: `operation: "install"`, ordered `commands`, canonical
  `item`, and `source_channel`.
- `measure-results`: `operation: "query"`, `command` set to
  `":MEASure:RESults?"`, preserved `raw`, and best-effort `items` containing
  `label` and numeric-or-string `value`. Recognized
  `label,current,min,max,mean,stddev,count` responses additionally populate
  `statistics_items` with numeric-or-null statistics and an integer-or-null
  `count`; invalid instrument sentinel values normalize to null.
- `measure-stats`: `channel`, `items`, `mode`, `reset`, `max_count`,
  `settle_seconds`, and `records`.
- `measure-sweep`: `channels`, `items`, `pairs`, `pair_items`,
  `measurements`, and `summary`.
- `measure-log`: `status`, `channels`, `items`, `pairs`, `pair_items`,
  `interval_seconds`, `requested_count`, `requested_duration_seconds`,
  `completed_rows`, `csv_path`, `manifest_path`, `scpi_log_path`, and compact
  row records. Measurement values are written to CSV.
- `measure-until`: `status`, `channel`, canonical `item`, `operator`,
  `threshold`, `timeout_seconds`, `interval_seconds`, `completed_count`,
  `matched`, nullable compact `matched_sample`, nullable `termination_reason`,
  artifact paths, and nullable `error`. Measurement values are written to CSV;
  normal invalid responses are represented as `NaN`. A matching condition uses
  `condition_met`; an unmet timeout is an error using `condition_timeout` and
  one-shot exit code `1`.
- `triggered-measure-loop`: `status`, `channels`, `items`, `pairs`,
  `pair_items`, `requested_count`, `completed_count`,
  `trigger_timeout_seconds`, `interval_seconds`, compact completed cycle
  summaries, artifact paths, and nullable `error`. Measurement values are
  written to CSV; normal invalid responses are represented as `NaN`.
- `triggered-capture-series`: `status`, `channels`, `points`, `format`,
  `requested_count`, `completed_count`, `trigger_timeout_seconds`,
  `interval_seconds`, compact committed `cycles`, `output_dir`,
  `manifest_path`, `scpi_log_path`, and nullable `error`. Raw waveform data is
  written to per-cycle CSV and metadata artifacts.
- `capture`: `channels`, `requested_points`, `actual_points`, `format`,
  `files`, compact per-channel waveform summaries including each capture's
  `vertical_unit` (`"V"` or `"A"`), optional
  `time_axis_tolerance`, and optional `trigger` when `--wait-trigger` is used.
  Trigger metadata includes `wait_enabled`, `arm_command`, `poll_source`,
  `poll_command`, `timeout_ms`, `poll_interval_ms`, `force_on_timeout`,
  `force_command`, `outcome`, `forced`, `timed_out`, `poll_count`,
  `elapsed_ms`, `condition_values`, `raw_values`, `capture_allowed`,
  `capture_block_reason`, and `error`. Runtime `outcome` is one of
  `natural`, `forced`, `timeout`, or `unknown`; dry-run payloads may use the
  same schema with `outcome: "unknown"` and `capture_block_reason: "dry_run"`.
  `timeout` and `unknown` outcomes do not write waveform artifacts.
- `capture-batch`: `status`, `channels`, `format`, `requested_count`,
  `completed_count`, `manifest_path`, `scpi_log_path`, and compact capture
  entries, plus nullable `error`.
- `capture-until`: `status`, `channels`, `condition_channel`, `points`,
  `format`, `metric`, `operator`, `threshold`, matching `requested_count` and
  `completed_count`, total waveform `capture_count`, `timeout_seconds`,
  `interval_seconds`, nullable `termination_reason`, artifact paths, and
  nullable `error`. A successful match uses `condition_met`; an unmet
  whole-workflow timeout uses `condition_timeout` and exit code `1`. Waveform
  samples and discarded evaluation history are omitted.
- `capture-monitor`: `status`, `channels`, `points`, `format`,
  `requested_count`, `completed_count`, `interval_seconds`, per-channel
  `retention_points`, `total_observed_points`, `retained_points`,
  `dropped_points`, first and last retained capture indexes, compact
  per-channel all-session `metrics`, `retention_policy: "drop_oldest"`, time
  axis semantics, `save_results`, artifact paths, and nullable `error`.
  Waveform samples are omitted from final JSON.
- `sequence`: `status`, document `version`, `loop_count`, `step_count`,
  `total_step_executions`, `completed_loops`,
  `completed_step_executions`, nullable `failed_step`, bounded per-document
  `steps` summaries, `files`, `output_dir`, `manifest_path`, `scpi_log_path`,
  and nullable `error`. By default saving remains enabled and `files` contains
  `manifest` and `scpi.log`; with `save_results=false` / `--no-save` `files` is
  `[]` and `output_dir`, `manifest_path`, and `scpi_log_path` are `null`. A
  sequence containing `capture` or `screenshot` steps does not accept
  `save_results=false` / `--no-save`. `failed_step` identifies the one-based
  loop and step, action, and a structured error. Repeated execution records
  remain in the sequence manifest rather than expanding the one-shot result.
- `screenshot` capture: `format`, `palette`, `background`, `ink_saver`,
  `layout`, canonical `options`, `byte_count`, `timeout_ms`, `image_path`,
  optional `png_path`, and `files`. Query-only `--query-hardcopy` instead
  returns `operation: "query"`
  and `hardcopy` with canonical and raw area, ink saver, palette, layout, and
  format fields; it returns no files.
- `smoke`: `status`, `save_artifacts`, `output_dir`, `report_path`,
  `scpi_log_path`, `files`,
  `doctor`, `measurements`, `capture`, `screenshot`, `warnings`, and optional
  `error`.
- `acquisition-check`: `status`, `output_dir`, `report_path`, `scpi_log_path`,
  `average_count`, `check_only`, `stopped_on_error`, `initial_acquisition`,
  `restore`, `termination_reason`, `steps`, `final_acquisition`, and `files`.

For `segmented-capture`, `measure-log`, `measure-until`,
`capture-batch`, `capture-until`, `capture-monitor`,
`triggered-measure-loop`, `triggered-capture-series`, and `sequence`,
cooperative cancellation uses
`status: "cancelled"`, `error: null`, and one-shot Core/CLI exit code `130`.
Already persisted rows or captures remain in the result and artifacts; an
uncommitted partial measurement row is omitted. Finite termination precedence
is `instrument_error > completed > cancelled`: cancellation is reported only
while work remains, and a stop request observed after count, duration, or
measurement-condition completion does not replace `completed`. For
`segmented-capture`, an established `partial` or `failed` result likewise
is not relabeled as cancelled by a later stop request.
`KeyboardInterrupt` remains distinct as `status: "interrupted"`,
`error: "KeyboardInterrupt"`, and exit code `130`.
A Worker maps cooperative cancellation to its existing terminal
`state: "cancelled"`, exit code `3`, and top-level cancelled error.

A workflow `scpi.log` records SCPI activity produced while its Core operation
is executing. Adapter-level resource opening, live identity validation, driver
selection, and other CLI or Worker preflight are outside this boundary and are
not guaranteed to appear. It is not a complete process or session trace.

Dry-run payloads include concrete planned SCPI commands and queries in
`scpi.planned`, plus planned artifact paths. Conditional intent that cannot be
resolved without instrument state is represented in structured result fields;
for example, screenshot temporary ink saver restoration is described by
`result.ink_saver_plan` rather than a non-SCPI placeholder in `scpi.planned`.
Simulate and live payloads include sent SCPI history when available. Live JSON
output with `--log-scpi` includes the recorded sent SCPI history. Raw waveform
sample arrays are intentionally omitted from top-level JSON; use artifact files
for raw data. Standalone `capture` remains artifact-producing; workflow-owned
RAM analysis and Capture Monitor's `--no-save` option do not add a standalone
capture no-save mode.

`triggered-measure-loop` dry-run reports one representative cycle only:
`:SINGle`, the Operation Status Condition Run-bit query, selected measurement
queries, and one `:SYSTem:ERRor?`. It also reports the requested finite count;
the repeated runtime polling and cycles are not expanded into a static list.

`triggered-capture-series` dry-run likewise reports one representative cycle:
`:SINGle`, one Operation Status Condition query, the selected waveform capture
SCPI, and one `:SYSTem:ERRor?`. It reports the finite requested count without
statically repeating trigger polling or cycle SCPI.

`measure-until` dry-run reports one representative polling iteration only:
the selected canonical measurement query and one `:SYSTem:ERRor?`. It reports
the finite timeout and relative interval without statically expanding polls.

`capture-until` and `capture-monitor` dry-runs each report one representative
waveform retrieval and system-error check. They report their requested finite
counts and expected artifact/result shape without repeating possible captures.
Capture Monitor with saving disabled reports no planned files.

Capability JSON currently includes `series`, `analog_channels`,
`default_waveform_points`, `safe_max_waveform_points`,
`supports_word_format`, `supports_raw_points_mode`, `supports_measurements`,
`supports_delay_measurement`, `supports_measure_results_dump`,
`supports_area_measurement`, `supports_measure_statistics`,
`supports_demo`, ordered `demo_functions`, `math_function_count`,
ordered `math_filter_operations` and `math_visualization_operations`,
`supports_advanced_fft`, `reference_waveforms`,
`supports_50_ohm_impedance`, ordered `screenshot_formats`,
`supports_screenshot_hardcopy_controls`,
  `supports_segmented_memory`, `segmented_max_segments`,
  `supports_segmented_waveform_all`, `supports_serial_decode`, `serial_bus_count`,
and ordered canonical `serial_modes`,
`supports_channel_label`, `channel_label_max_length`,
`supports_display_label`, `supports_annotation`,
`supports_annotation_position`, `annotation_slots`, and
`supports_indexed_annotation`. Consumers must ignore unknown future capability
fields under schema version `2`. Optional, model-specific `measurement_items`
and `pulse_width_qualifiers` report ordered canonical immediate measurement
items and pulse-width qualifiers, respectively. Search additionally reports
`supports_search_basic`, `supports_search_event_navigation`, and ordered
canonical `search_modes`.
Math additionally reports `supports_math_goft`, `supports_math_cascade`, and
ordered canonical operation lists. WGEN additionally reports `supports_wgen`
and the model's `wgen_scpi_root`.

Acquisition additionally reports `acquisition_modes` (an array of canonical
string mode names) and `average_counts` (an array of supported integer average
counts). Both come solely from the registered model's Core Capability Profile.
These lists describe supported values, not the current instrument settings.
For integer ranges, `average_counts` enumerates every supported integer; it
does not report only bounds or suggested presets. Missing or `null` fields
mean capability information is unknown, not that all values are supported.
Consumers should allow user selections only when supported by the published
capability data. These are backward-compatible additions under schema version
`2`; consumers must continue to ignore unknown fields.

Setup and workflow choices additionally report:

- `direct_measurement_items`: an array of canonical string items from Core's
  direct single-channel query definitions, filtered through the existing
  measurement validation for the selected profile. Each item needs only
  `channel` and `item` for `measure`. Pair and parameterized measurements are
  excluded, including parameterized items that have internal defaults.
  `supports_measurements`, model-specific `measurement_items`, and applicable
  area restrictions retain their existing validation meanings. An empty array
  means no direct items are available. A Core `measurement_items` value of
  `None` means no explicit item allowlist, not that measurements are unsupported;
  the existing JSON field remains omitted in that case.
- `capture_point_options`: an array of integers from Core's
  `SUPPORTED_WAVEFORM_POINTS`, retaining only values at or below
  `safe_max_waveform_points`. Capture validation and the existing default point
  count are unchanged.
- `trigger_edge_slopes`: an array of canonical strings using the profile's
  explicit slope subset when present, otherwise Core's general canonical edge
  slope choices. `trigger_edge_slopes_source` is `"model_profile"` for an
  explicit subset (including an empty array), or `"core_validation"` for the
  general choices. General choices describe parameter legality; they do not
  guarantee support on the selected physical instrument.
- `channel_coupling_choices`: an array of Core's canonical input coupling
  strings (`"ac"`, `"dc"`). `channel_units_choices`: an array of Core's
  canonical channel unit strings (`"volt"`, `"amp"`). Both describe general
  parameter legality, not independently confirmed per-model hardware support.
- `channel_units_channels`: an array of integers or `null`, preserving the
  profile's existing channel restriction for channel units. An explicit array
  restricts the operation to those channels; an empty array admits none.
  `null` means no additional units-channel restriction is declared, not a
  hardware support guarantee. Channel numbers still use `analog_channels`.
- `supported_operations`: a sorted array of operation name strings or `null`,
  directly from the Core profile used by `operation_supported()`. An explicit
  array admits only listed operations; an empty array admits none. `null`
  means this profile imposes no operation allowlist restriction. It is neither
  an empty list nor a complete set of confirmed supported operations. Admission
  remains subject to feature and parameter validation; screenshot additionally
  requires a non-empty `screenshot_formats` list. This field is profile
  admission data, not the Worker command determination: it neither enumerates
  the Worker `/command` inventory (which includes adapter aliases and excludes
  some listed operations) nor replaces Worker request validation.

Channel display, bandwidth limit, and waveform invert retain boolean controls.
Channel scale, probe ratio, and timebase scale retain Core's finite positive
number validation. Channel offset, timebase position, and trigger level retain
finite number validation; atomic Edge Trigger level also requires a real
numeric value rather than a boolean. These rules do not assert physical
instrument bounds, and no per-model numeric limits are added.

These fields are additive under schema version `2`, in the existing shared
Capability JSON object. Existing fields and their meanings are preserved;
consumers must ignore unknown fields. Offline capabilities are registered
planning and validation data, not evidence of live identity detection or
physical instrument validation. Use operation admission, feature restrictions,
and option data together; general legal choices alone do not establish model
support.

`screenshot_formats` lists the supported host image encodings; an empty list
means no screenshot capture. This list is the sole format capability source.
PNG workflows require PNG support, while the screenshot command can
use an explicitly requested supported format. Optional hardcopy controls and
transport restrictions remain validated by Core.

## Artifact JSON

Scopes artifact JSON is machine-readable and should be preferred over human
text:

- Worker HTTP responses and JSONL runtime events use exact integer
  `schema_version: 3`; their envelopes follow the Common contracts, while
  command result fields follow the corresponding domain contract. Manifest,
  ordinary one-shot CLI JSON, CLI-owned errors, and dry-run previews retain
  `schema_version: 2`. Domain artifacts retain their independent versions.
- Capture metadata JSON records resource, IDN, waveform format, preamble, point
  counts, and `vertical_unit`; multi-channel metadata records the unit in each
  ordered channel entry. CSV waveform columns use `ch<n>_v` for volts and
  `ch<n>_a` for amps, and multi-channel files may contain mixed units.
- Segmented-capture `manifest.json` is independently versioned at
  `schema_version: 2` and records the run's top-level `vertical_unit`.
- Capture-batch `manifest.json` remains independently versioned at
  `schema_version: 1` and records run
  status, resource, backend, IDN, channels, format, requested count, completed
  captures, artifact paths, per-capture system error, and nullable error.
- Sequence `manifest.json` is independently versioned at `schema_version: 1`
  and records the normalized version-1 document, detected execution context,
  total and completed counts, completed step records, deterministic artifact
  paths, nullable failed-step details, terminal status, and nullable error.
  Core admits `1..255` steps, `loop_count` `1..255`, no more than 65,025 total
  step executions, and no more than 10 combined capture/screenshot steps per
  document loop.
- Measure-log `manifest.json` remains independently versioned at
  `schema_version: 1` and records status,
  resource, backend, IDN, requested row constraints, completed rows, row
  metadata, system errors, and nullable error.
- Triggered-measure-loop, triggered-capture-series, measure-until,
  capture-until, and capture-monitor `manifest.json` files are each
  independently versioned at `schema_version: 1` and record status, resource,
  backend, IDN, the workflow request, completed counts or cycles, artifact
  paths, and nullable error. Capture Monitor with saving disabled writes no
  manifest.
- All of these schema-1 workflow manifests (capture-batch, sequence,
  measure-log, triggered-measure-loop, triggered-capture-series,
  measure-until, capture-until, and capture-monitor) use `cancelled` for
  cooperative cancellation and `interrupted` for `KeyboardInterrupt` without
  changing their schema version.
- Smoke `report.json` is independently versioned at `schema_version: 2` and
  records status, `save_artifacts`, resource, backend, IDN, doctor data,
  measurement records, capture metadata including `vertical_unit`, screenshot
  metadata, warnings, files, and errors.
- Acquisition-check `report.json` remains independently versioned at
  `schema_version: 1` and records status,
  resource, backend, IDN, initial/final acquisition state, restore metadata,
  step records, system errors, files, and errors.

## Compatibility Rules

Consumers must ignore unknown fields. New optional fields may be added under
Worker schema version `3` or independent CLI schema version `2`, as applicable;
independently versioned Scopes domain artifacts retain their documented versioning. Removing required fields or changing
required field types requires a major schema version bump.

Human-readable stdout, stderr, Markdown summaries, and SCPI log text are
diagnostic output, not the agent contract.
