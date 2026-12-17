# WebUI Change Rules

This document is the maintainer and agent-facing contract for Scopes Tool
WebUI changes. It complements `AGENTS.md` and the [WebUI README](README.md);
it is not an operator guide.

## Authority Boundaries

- Core owns instrument identity, capabilities, validation, drivers, SCPI,
  simulator behavior, and hardware semantics.
- WebUI owns presentation, interaction, browser state, and result display. It
  remains a parallel adapter to the CLI and must not import the CLI.
- Do not create a second SCPI or capability policy in the browser or WebUI
  backend. Presentation limits must be projected from Core-owned metadata.
- Live execution trusts the identity detected through `*IDN?`. A browser or
  planning model must never override a detected Live device. Simulate and
  Dry-run may use an explicitly selected registered planning model.

## Command Exposure

- A public Core operation is not automatically a WebUI command. Expose it only
  when the browser has a clear, safe interaction and result presentation.
- Internal helpers may remain callable by WebUI workflows while hidden from
  the Command workbench. `list-resources` is the discovery example.
- User-facing information and diagnostic commands may remain explicit Read or
  Run actions and should present normalized structured results.
- Do not automatically run consuming or destructive diagnostics such as an
  error-queue read.

## State And Readback

- Operator command and resource-management surfaces share foreground execution
  admission; do not start a second foreground job while one is active.
- Command selection and presentation-only navigation must not perform
  instrument I/O. Reads require an explicit user action or execution
  verification.
- Stateful settings use read current state, edit, Apply, and verification
  readback. Keep the existing Core query/set contract behind that interaction.
- Unapplied dirty input must not be overwritten by automatic readback. Keep
  workspace state and results scoped to command, execution mode, resource,
  detected Live model, and planning model as applicable.
- Readback results may update an editor only while the originating presentation
  context is still current.
- Prefer existing aggregate Core queries. Do not create one hardware job per
  field when Core already returns a coherent state object.

## Capability Presentation

- The frontend consumes the capability projection returned with command
  metadata. Live uses detected capabilities; Simulate and Dry-run use planning
  capabilities.
- UI constraints improve admission and clarity, but Core and backend
  validation remain authoritative.
- Unsupported commands should remain visible and disabled with a short reason
  where practical.
- A control that is part of a shared command form must not be removed solely
  because the selected model cannot use it. Preserve its normal field slot and
  disable it when practical so model changes do not reflow otherwise-shared
  form layout.
- Conditional visibility that is part of command interaction semantics, such
  as `visible_if`, and genuinely different model-specific command schemas may
  still hide controls.
- Nested editors should preserve established paired or shared layout slots for
  unsupported controls when doing so is safe. Unsupported nested controls must
  not be read or submitted.
- Do not maintain a frontend model database.

## Results

- Workspace Result presents the latest successful result for the current
  command and execution context. A later failure does not erase that result.
- Prefer dedicated or generic structured presentation for normalized public
  fields. Keep raw diagnostic fields in Raw Result Detail.
- Job lifecycle and bounded Result History remain independent of whether a
  command has a visible workbench entry.

## Localization

- Follow the [WebUI Localization Contract](localization-contract.md) when
  changing user-facing text or locale behavior.
- Add English and Traditional Chinese text for user-facing labels, help,
  support reasons, actions, and structured result field names.
- Do not translate command IDs, model IDs, VISA resources, SCPI, protocol
  tokens, artifact filenames, or raw instrument values.


## HTTP Endpoints

The WebUI backend (`app.py`) exposes these routes; keep the bilingual README
HTTP API section in sync when adding, removing, or changing one:

- `GET /` (browser UI entry page), `GET /api/health`, `GET /api/commands` (`include_hidden`), `GET /api/models`,
  `GET /api/supported-devices` (`backend`)
- `POST /api/sequence/validate`, `POST /api/sequence/validate-text`
- `POST /api/pc-output/select-folder`, `POST /api/pc-output/open-folder`
  (Windows-only; unavailable facilities return `503`)
- `POST /api/jobs` (`202` on acceptance; payload fields `command`, `mode`
  defaulting to `live`, `parameters`, `resource`, `model_id` defaulting to
  `keysight-dsox4024a` for Simulate/Dry-run, `pc_output_dir`, `visa_library`)
- `GET /api/jobs/{job_id}` (`after_sequence`, `release_monitor`),
  `POST /api/jobs/{job_id}/cancel`, `GET /api/jobs/{job_id}/events` (SSE),
  `GET /api/jobs/{job_id}/artifacts/{name}`
- `GET /static/...`, including offline Help under `/static/help/`

Preserve the established status-code meanings: `400` invalid request or
business validation failure, `422` framework parameter type/shape validation, `404` unknown job or artifact, `409` cancellation not
accepted, `503` local facility unavailable. New endpoints need the same
admission, capability, and no-hardware test treatment as existing routes; do
not add a parallel route for behavior an existing endpoint already owns.

## DOM IDs

- Contract DOM IDs in `index.html` and the static JavaScript are stable
  machine identifiers, written in kebab-case (for example `locale-toggle`,
  `supported-devices-panel`). Do not rename one for localization, wording, or
  cosmetic reasons.
- Renaming or removing an ID is a contract change: update every
  `querySelector`/`getElementById` caller and the frontend contract tests in
  the same change, and prefer adding a new ID over repurposing an existing one
  with different meaning.
- New IDs describe the control or region they identify, stay unique in the
  document, and must not encode translated text, model IDs, or other values
  that change with locale or selection.

## Documentation Sync

- Update English and Traditional Chinese documentation together and keep them
  semantically aligned: `README.md` with `README.zh-TW.md`, and
  `USER_GUIDE.md` with `USER_GUIDE.zh-TW.md`.
- `USER_GUIDE.md` / `USER_GUIDE.zh-TW.md` are offline Help sources. After
  changing them, regenerate the bundled Help HTML following
  [Help Maintenance](../help/README.md) and commit the regenerated outputs in
  the same change. Never hand-edit the generated Help HTML.
- Endpoint, command-exposure, mode-availability (including the Dry-run
  command list), and folder-action platform changes must be reflected in both
  READMEs; operator-visible behavior changes also belong in both user guides.

## Testing

- Test WebUI-only changes with no-hardware API, simulator, and frontend
  contract tests. Do not require a real instrument for presentation work.
- Instrument semantics and SCPI changes belong in Core and require Core-owned
  tests and explicit approval under `AGENTS.md`.
- Run focused WebUI tests first, then the complete no-hardware WebUI suite.
  Check modified JavaScript with `node --check`, compile modified Python, and
  run `git diff --check`.
- WebUI index and static assets deliberately prevent stale browser caching:
  entry CSS/JS URLs are versioned with the file mtime and all static responses
  use `Cache-Control: no-store`. Keep this policy when adding or serving
  assets.
- Tests should protect durable ownership and behavior, not incidental prose,
  private helper names, or visual pixel details.
- Name the focused test files for the surface you changed, for example:
  `tests/webui/test_webui_api.py` (HTTP routes and job payloads),
  `tests/webui/test_pc_output.py` (folder actions),
  `tests/webui/test_i18n_contract.py` (locale catalogs and bindings),
  `tests/webui/test_frontend_state_catalog.py`,
  `tests/webui/test_frontend_state_forms.py`,
  `tests/webui/test_frontend_state_workspaces.py`, and
  `tests/webui/test_frontend_state_results.py` (browser state and DOM
  contracts), `tests/webui/test_workbench_consistency.py` (command exposure),
  and `tests/webui/test_webui_docs_ownership.py` (documentation layout).
