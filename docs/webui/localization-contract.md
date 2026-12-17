# WebUI Localization Contract

## Purpose and Scope

The Scopes Tool browser WebUI maintains English (`en`) and Traditional
Chinese (`zh-TW`). English is the source and fallback locale. Localization
owns browser presentation only; it does not change Core, CLI, Worker,
hardware behavior, or public API and artifact contracts.

Follow [WebUI Change Rules](web-ui-change-rules.md) for ownership,
interaction, capability presentation, and safety boundaries.

## Locale Resolution and Language Control

The locale identifiers are exactly `en` and `zh-TW`. The browser stores
manual selection in localStorage under `scopes-tool-webui-locale`.

Initial selection uses this order:

1. Use the saved value only if it is exactly one of the maintained locales.
2. Otherwise inspect the first non-empty string in `navigator.languages`,
   falling back to `navigator.language` when necessary.
3. Trim the browser language, replace underscores with hyphens, and compare
   case-insensitively. Exact `zh-TW` or `zh-Hant`, or either followed by a
   hyphen and a suffix, selects `zh-TW`; all other results select `en`.

Do not search later browser-language preferences after the first usable
string. Other Chinese language tags do not select Traditional Chinese.
Initial detection does not persist a preference. Unavailable browser
language or storage access must not prevent initialization or switching.

The toolbar language button toggles the two maintained locales. It displays
the current language name (English or 繁體中文) with the matching `lang`
attribute; its accessible name and title describe the destination language.
Switching updates presentation immediately without reloading the page,
updates the document language, and attempts to persist the selection.
Appearance remains a separate preference.

## Runtime and Catalogs

The locale-related modules under the WebUI static directory are:

- [locale_en.js](../../src/scopes_tool_webui/static/locale_en.js) exports `en`.
- [locale_zh_tw.js](../../src/scopes_tool_webui/static/locale_zh_tw.js) exports `zhTW`.
- [i18n.js](../../src/scopes_tool_webui/static/i18n.js) owns locale resolution,
  lookup, interpolation, and static bindings.
- [app.js](../../src/scopes_tool_webui/static/app.js) owns the language
  control and dynamic presentation refresh.

The runtime API is:

| Function | Behavior |
| --- | --- |
| `locale()` | Return the current locale. |
| `setLocale(value)` | Select the exact supported locale or English for an invalid value, attempt persistence, and apply the locale. |
| `translate(key, values = {})` | Look up a non-empty translation in the current catalog, then English, otherwise return the key; replace supplied named placeholders. |
| `hasTranslation(key)` | Check for a truthy entry in the current or English catalog. |
| `translateJobStatus(status)` | Translate known job status values through their presentation keys; otherwise use the status as the lookup key. |
| `initializeI18n()` | Apply the initially resolved locale without saving it. |

Applying a locale updates `document.documentElement.lang`, static bindings
and the document title, and dispatches `localechange` on the document with
the current locale as event detail.

## Translation Keys and Presentation

Use semantic, namespaced keys consistent with the existing catalogs.

Existing key forms are mixed and are not retroactively renamed: namespaces and
segments variously use camelCase (for example `device.visaBackend`,
`pcOutput.label`), snake_case (for example `supported_devices.pending`,
`live_data.simulationHeading`), and kebab-case (for example
`command.display-vectors`, `save-export.editor.title`), sometimes within one
key. Do not rename an existing key only to normalize its form. A new key
belongs to the namespace of the UI surface it serves: reuse that surface's
existing namespace (for example `device.*` for device controls, `help.*` for
field help, `results.*` for result presentation) and match the segment style
already used in that namespace where practical.

Add or update English and Traditional Chinese entries together; the key
sets must remain equal. English fallback is a resilience mechanism, not
permission to omit a maintained translation. Use the existing
`{{name}}` interpolation syntax and keep named placeholders consistent.
Interpolation produces text; never treat translated content or interpolated
values as trusted HTML.

Static presentation uses the existing `data-i18n`, `data-i18n-placeholder`,
`data-i18n-title`, and `data-i18n-aria-label` bindings. Use textContent or
safe attribute assignments. Dynamic presentation should use the same
catalogs for labels, help, support reasons, command and option display names,
known job states, structured result field labels, and accessibility text.
Preserve unknown raw diagnostics rather than inventing translated meanings.

## State Preservation

Locale switching is a presentation action, not an instrument operation.
The existing `localechange` handler saves the command-form draft and
refreshes the language control, cached presentation, command catalog,
specialized editors, Live Data, and result views. Preserve the applicable
drafts, selected device and command, execution mode, resource, planning
model, output settings, job state, and results across language changes.
Do not introduce a page reload, new instrument read, command submission,
cancellation, or a change in execution admission as part of localization.

## Non-Translatable Machine Contracts

Translated labels must not become inputs to validation, capability selection,
Product support, command routing, or runtime comparisons. Core remains
authoritative for instrument behavior, and browser localization must not
change the following:

| Contract area | Preserve |
| --- | --- |
| Identity and execution | Command IDs, model IDs, execution modes, capability and support values, job status values |
| Communication | VISA resource, transport/backend identifiers, SCPI tokens |
| HTTP and data | Endpoint paths, request/response fields, JSON/JSONL schemas, SSE event names and payloads |
| Forms and storage | Canonical option values, form names, contract DOM IDs, workflow fields and stored data |
| Results and artifacts | Units, raw instrument values, raw diagnostics, artifact filenames and CSV/JSON/JSONL content |

Translate only the presentation of recognized values. Unknown or raw
diagnostics and machine-readable values remain intact.

## Desktop and Help

Desktop shares the same WebUI and has no separate localization catalog.
The browser Launcher remains English-only. The WebUI Help button selects
the English or Traditional Chinese local Help page according to the current
locale. Help is maintained from the localized Markdown sources, not from
the JavaScript catalog. See [Help Maintenance](../help/README.md) for
generation and bilingual source rules.

## Testing and Maintenance

Follow [Testing Guidelines](../testing-guidelines.md) and use the existing
[test_i18n_contract.py](../../tests/webui/test_i18n_contract.py) for
catalog parity, initial selection, unavailable storage, language switching,
static bindings, and known command/result labels. Node.js is required for
the existing browser-runtime contract case. When changing presentation
behavior, test the affected state-preservation and machine-value boundaries
at the narrowest relevant layer, without real hardware. Check changed
JavaScript with `node --check` when applicable.

Keep this document aligned with the actual runtime and tests. Do not
introduce a new translation framework or duplicate Core rules for
localization changes.
