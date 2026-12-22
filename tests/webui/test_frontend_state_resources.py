from __future__ import annotations

import subprocess
import textwrap

import pytest

from tests.webui._frontend_state_test_support import (
    STATIC_ROOT,
    read_static,
    extract_function,
    extract_function_declaration,
)

def test_identity_is_bound_to_the_current_execution_context() -> None:
    source = read_static("device-resource.js")

    assert "this.identityContext = null;" in source
    assert "function sameContext(left, right)" in source
    context_snapshot = extract_function(source, "function contextSnapshot(context)")
    assert 'mode: context?.mode || null' in context_snapshot
    assert 'resource: context?.resource || null' in context_snapshot
    assert 'model_id: context?.model_id || null' in context_snapshot
    assert "this.clearIdentity();" in source
    assert "changed(true);" in source
    assert "setIdentity(identity, associatedContext = this.context())" in source
    assert "sameContext(this.context(), associatedContext)" in source
    changed = extract_function(source, "changed(forceIdentityClear = false)")
    assert "if (forceIdentityClear || contextChanged)" in changed
    assert "this.clearIdentity();" in changed

def test_live_context_and_controls_use_detected_identity() -> None:
    execution_context = read_static("execution-context.js")
    app_source = read_static("app.js")
    html = read_static("index.html")
    english = read_static("locale_en.js")
    chinese = read_static("locale_zh_tw.js")

    assert 'model_id: mode === "live" ? null : elements.model.value' in execution_context
    assert 'const state = createInitialState();' in app_source
    assert 'let context = state.executionContext;' in app_source
    availability = extract_function(app_source, "function commandAvailable(command)")
    assert 'if (command === "identify") return true;' in availability
    assert "deviceResource?.hasCurrentIdentity(context)" in availability
    assert 'id="detected-model"' in html
    assert 'data-command="identify"' not in html
    assert '"command.identify": "Read device information"' in english
    assert '"description.identify": "Read instrument identification information"' in english
    assert '"command.identify": "讀取裝置資訊"' in chinese
    assert '"description.identify": "讀取儀器識別資訊"' in chinese

@pytest.mark.frontend_node
def test_live_command_gating_allows_identify_retry_until_identity_is_ready() -> None:
    app_source = read_static("app.js")
    command_available = extract_function_declaration(app_source, "function commandAvailable(command)")
    script = textwrap.dedent(
        f'''
        import assert from "node:assert/strict";
        const catalog = {{}};
        const commands = [
          {{ id: "identify", modes: ["live", "simulate"] }},
          {{ id: "run", modes: ["live", "simulate"] }},
          {{ id: "list-resources", modes: ["live", "simulate", "dry-run"] }},
        ];
        let context = {{ mode: "live", resource: "USB0::TEST::INSTR", model_id: null }};
        let identityReady = false;
        const deviceResource = {{ hasCurrentIdentity: () => identityReady }};
        {command_available}

        assert.equal(commandAvailable("list-resources"), true);
        assert.equal(commandAvailable("identify"), true);
        assert.equal(commandAvailable("run"), false);
        identityReady = true;
        assert.equal(commandAvailable("run"), true);
        context = {{ ...context, resource: null }};
        assert.equal(commandAvailable("identify"), false);
        assert.equal(commandAvailable("run"), false);
        context = {{ mode: "simulate", resource: null, model_id: "keysight-dsox4024a" }};
        assert.equal(commandAvailable("run"), true);
        '''
    )
    completed = subprocess.run(
        ["node", "--input-type=module", "--eval", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout

def test_empty_scan_has_a_distinct_compact_detection_presentation() -> None:
    source = read_static("device-resource.js")
    english = read_static("locale_en.js")
    chinese = read_static("locale_zh_tw.js")

    detection_summary = extract_function(source, "  detectionSummary(context)")
    empty_branch = 'this.scanStatus === "empty"'
    assert empty_branch in detection_summary
    assert 'translate("device.detection.noResources")' in detection_summary
    assert detection_summary.index("hasCurrentIdentity") < detection_summary.index(empty_branch)
    assert 'this.scanStatus = resources.length ? "scanned" : "empty";' in source
    assert '"device.detection.noResources": "Detection status: no resources found"' in english
    assert '"device.detection.noResources": "偵測狀態：未找到資源"' in chinese
    assert '"device.detection.notIdentified"' in detection_summary

def test_resource_controls_match_the_powers_initial_presentation() -> None:
    html = read_static("index.html")
    english = read_static("locale_en.js")
    chinese = read_static("locale_zh_tw.js")

    for key in (
        "device.resource",
        "device.liveResource",
        "device.liveResourcePlaceholder",
        "device.scan",
    ):
        assert f'data-i18n="{key}"' in html
        assert f'"{key}":' in english
        assert f'"{key}":' in chinese
    assert 'data-i18n-placeholder="device.resourcePlaceholder"' in html
    assert '"device.resourcePlaceholder":' in english
    assert '"device.resourcePlaceholder":' in chinese

@pytest.mark.frontend_node
def test_resource_controls_follow_execution_mode_and_scan_guard() -> None:
    device_path = STATIC_ROOT / "device-resource.js"
    script = textwrap.dedent(
        r'''
        import assert from "node:assert/strict";
        import fs from "node:fs";

        class FakeNode {
          constructor() {
            this.children = [];
            this.hidden = false;
            this.disabled = false;
            this.value = "";
            this.checked = true;
            this.selectedOptions = [{ textContent: "" }];
          }
          addEventListener(name, callback) { this[name] = callback; }
          replaceChildren(...nodes) { this.children = [...nodes]; }
          append(...nodes) { this.children.push(...nodes); }
          setAttribute() {}
        }

        let mode = "live";
        let visaLibrary = null;
        let submissions = 0;
        const snapshotIntents = [];
        let resolveScan;
        const runJob = async (command, parameters, context) => {
          assert.equal(command, "list-resources");
          assert.deepEqual(parameters, { live_only: true });
          assert.equal(context.mode, "live");
          submissions += 1;
          return new Promise((resolve) => { resolveScan = resolve; });
        };
        const getExecutionContext = () => ({
          mode,
          visa_library: mode === "live" ? visaLibrary : null,
          resource: null,
          model_id: "keysight-dsox4024a",
        });
        const translate = (key) => key;
        globalThis.testRunJob = runJob;
        globalThis.testGetExecutionContext = getExecutionContext;
        globalThis.testTranslate = translate;
        globalThis.document = { addEventListener() {} };
        globalThis.Option = function Option(text, value) {
          return { textContent: text, value: String(value), dataset: {} };
        };

        const source = [
          "const runJob = globalThis.testRunJob;",
          "const getExecutionContext = globalThis.testGetExecutionContext;",
          "const translate = globalThis.testTranslate;",
          fs.readFileSync(process.argv[1], "utf8"),
        ].join("\n").replace(/^import[^\n]*\r?\n/gm, "")
          .replace(/^export class /gm, "class ")
          + "\nglobalThis.deviceApi = { DeviceResource };";
        await import(`data:text/javascript;charset=utf-8,${encodeURIComponent(source)}`);

        const node = () => new FakeNode();
        const elements = {
          mode: [node()],
          model: node(),
          resource: node(),
          resourceList: node(),
          visaLibrary: node(),
          scan: node(),
          settings: node(),
          settingsPanel: node(),
          body: node(),
          deviceCollapse: node(),
          modeBadge: node(),
          summary: node(),
          status: node(),
        };
        elements.settingsPanel.hidden = true;
        const device = new globalThis.deviceApi.DeviceResource(
          elements,
          () => {},
          () => {},
          () => {},
          () => {},
          () => {},
          () => {},
          (selectedContext) => {
            if (selectedContext.mode === "simulate") snapshotIntents.push(selectedContext);
          },
        );
        const assertControls = (disabled) => {
          assert.equal(elements.resource.disabled, disabled);
          assert.equal(elements.resourceList.disabled, true);
          assert.equal(elements.scan.disabled, disabled);
        };

        assertControls(false);
        assert.equal(elements.model.disabled, true);
        assert.equal(elements.visaLibrary.disabled, false);
        device.setIdentity({model: "System device"});
        const systemContext = device.context();
        assert.equal(device.hasCurrentIdentity(), true);
        device.renderResourceList(["USB0::OLD::INSTR"]);
        visaLibrary = "@py";
        device.refresh();
        assert.equal(submissions, 0);
        assert.equal(device.hasCurrentIdentity(), false);
        assert.equal(elements.resourceList.children.length, 1);
        assert.equal(elements.resourceList.children[0].value, "");
        device.setIdentity({model: "Py device"});
        assert.equal(device.setIdentity({model: "Late system device"}, systemContext), false);
        assert.equal(device.identity.model, "Py device");

        mode = "simulate";
        elements.mode[0].change();
        assert.equal(snapshotIntents.length, 1);
        device.refresh();
        assert.equal(snapshotIntents.length, 1);
        assertControls(true);
        assert.equal(elements.model.disabled, false);
        assert.equal(elements.visaLibrary.disabled, true);
        await device.scan();
        assert.equal(submissions, 0);

        mode = "dry-run";
        elements.mode[0].change();
        assert.equal(snapshotIntents.length, 1);
        assertControls(true);
        await device.scan();
        assert.equal(submissions, 0);

        mode = "live";
        device.refresh();
        assertControls(false);

        device.setExternalBusy(true);
        assertControls(true);
        assert.equal(elements.mode[0].disabled, true);
        assert.equal(elements.visaLibrary.disabled, true);
        await device.scan();
        assert.equal(submissions, 0);
        device.setExternalBusy(false);
        assertControls(false);

        const scanPromise = device.scan();
        assert.equal(elements.resourceList.disabled, true);
        assert.equal(elements.resourceList.children[0].dataset.i18n, "device.scanInProgress");
        assert.equal(elements.scan.disabled, true);
        mode = "simulate";
        device.refresh();
        assert.equal(elements.scan.disabled, true);
        resolveScan({
          status: "completed",
          result: { result: { resources: [] } },
        });
        await scanPromise;
        assert.equal(elements.scan.disabled, true);
        assert.equal(submissions, 1);
        mode = "live";
        device.refresh();
        const oldScan = device.scan();
        visaLibrary = null;
        device.refresh();
        resolveScan({status: "completed", result: {result: {resources: ["USB0::STALE::INSTR"]}}});
        await oldScan;
        assert.equal(device.resourceCount, null);
        assert.equal(elements.resource.value, "");
        assert.equal(elements.resourceList.children[0].value, "");
        '''
    )
    completed = subprocess.run(
        ["node", "--input-type=module", "--eval", script, str(device_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout

def test_empty_scan_keeps_a_localized_non_resource_option() -> None:
    source = read_static("device-resource.js")
    render_resource_list = extract_function(source, "  renderResourceList(resources) {")

    assert "this.elements.resourceList.replaceChildren();" in render_resource_list
    assert 'if (!resources.length)' in render_resource_list
    assert 'new Option(translate("device.liveResourceNoResources"), "")' in render_resource_list
    assert 'option.dataset.i18n = "device.liveResourceNoResources";' in render_resource_list
    assert "function resourceName(resource)" in source
    assert "function resourceLabel(resource)" in source
    assert "new Option(resourceLabel(resource), name)" in render_resource_list

def test_scan_requests_live_only_and_preserves_structured_resource_identity() -> None:
    source = read_static("device-resource.js")
    english = read_static("locale_en.js")
    chinese = read_static("locale_zh_tw.js")

    scan = extract_function(source, "async scan()")
    assert '"list-resources",' in scan
    assert "{ live_only: true }," in scan
    assert '"device.liveResourceNoResources": "No resources found"' in english
    assert '"device.liveResourceNoResources": "找不到資源"' in chinese

def test_scan_uses_the_common_job_history_flow_before_resource_updates() -> None:
    device_source = read_static("device-resource.js")
    jobs_source = read_static("jobs.js")
    app_source = read_static("app.js")
    scan = extract_function(device_source, "async scan()")

    assert 'import { runJob } from "/static/jobs.js";' in device_source
    assert "const job = await runJob(" in scan
    assert '"list-resources",' in scan
    assert "this.onCommandStateChange({ status: updated.status });" in scan
    assert "this.onJobUpdate(updated);" in scan
    assert "let backendJobReceived = false;" in scan
    assert "if (!backendJobReceived) this.onScanError(error.message || String(error));" in scan
    assert "submitJob(" not in scan
    assert "getJob(" not in scan

    assert "onUpdate({" in jobs_source
    assert "job_id: submitted.job_id" in jobs_source
    assert "command," in jobs_source
    assert 'status: submitted.status || "queued"' in jobs_source
    assert '}, (scanJob) => {' in app_source
    assert 'resultPresentation = { kind: "job", job: scanJob, message: null };' in app_source
    assert '}, (scanError) => {' in app_source
    assert 'command: "list-resources"' in app_source
    assert "renderCurrentResult();" in app_source

def test_selected_resource_refresh_uses_a_formal_identify_job_flow() -> None:
    device_source = read_static("device-resource.js")
    app_source = read_static("app.js")
    refresh = extract_function(app_source, "async function evaluateResourceLiveSupport(commandContext)")
    present = extract_function(app_source, "function presentSelectedResourceJob(job, commandContext)")

    assert "onSelectedResourceChange = () => {}," in device_source
    assert "this.onSelectedResourceChange(this.context());" in device_source
    assert "refreshSelectedResourceContext(selectedContext);" in app_source
    assert "let pendingResourceLiveSupport = null;" in app_source
    assert 'runJob("identify", {}, commandContext' in refresh
    assert "sameExecutionContext(context, commandContext)" in app_source
    assert "presentSelectedResourceJob(updated, commandContext);" in refresh
    assert "updateIdentity(job, commandContext);" in present
    assert "renderCurrentResult();" in present
    assert "renderJob(elements.results, job, null);" in present
    assert "resources[1]" not in extract_function(device_source, "async scan()")

@pytest.mark.frontend_node
def test_selected_resource_snapshot_serializes_latest_requested_context() -> None:
    app_source = read_static("app.js")
    declarations = "\n".join(
        extract_function_declaration(app_source, signature)
        for signature in (
            "async function refreshSelectedResourceContext(selectedContext)",
            "async function evaluateResourceLiveSupport(commandContext)",
            "async function finishResourceLiveSupportEvaluation(jobId)",
            "async function refreshRequestedResourceLiveSupport(completed)",
            "function updateIdentity(job, commandContext)",
            "function presentSelectedResourceJob(job, commandContext)",
            "function sameExecutionContext(left, right)",
        )
    )
    script = textwrap.dedent(
        r'''
        import assert from "node:assert/strict";

        const contextFor = (resource) => ({
          mode: "live",
          resource,
          model_id: "keysight-dsox4024a",
        });
        let context = contextFor("RESOURCE-A");
        let executing = false;
        let pendingResourceLiveSupport = null;
        let resultPresentation = { kind: "empty", job: null, message: null };
        const elements = { results: {} };
        const submissions = [];
        const controllers = [];
        const states = [];
        const history = new Set();
        const currentResults = [];
        const clientErrors = [];
        const identities = [];
        const resetAutoSnapshot = () => {};
        const updateCommandSupport = () => {};
        const renderWorkspace = () => {};
        const scheduleEditorRead = () => {};
        const captureWorkspaceResult = () => {};
        const buildWorkspaceContext = () => ({});
        const renderLiveData = () => {};
        const updateAvailability = () => {};
        const renderSystemInformation = () => {};
        const setCommandState = (state) => states.push({ resource: context.resource, ...state });
        const renderCurrentResult = () => {
          const job = resultPresentation.job;
          if (job) history.add(job.job_id);
          if (resultPresentation.kind === "error") clientErrors.push(resultPresentation);
          currentResults.push({
            resource: context.resource,
            jobId: job?.job_id || null,
            status: job?.status || null,
          });
        };
        const renderJob = (_target, job) => history.add(job.job_id);
        const deviceResource = {
          setIdentity(idn, associatedContext) {
            identities.push({ resource: associatedContext.resource, model: idn.model });
          },
        };
        let resolveSubmittedB;
        const submittedB = new Promise((resolve) => { resolveSubmittedB = resolve; });
        const runJob = (command, parameters, commandContext, onUpdate) => {
          assert.equal(command, "identify");
          assert.deepEqual(parameters, {});
          submissions.push(commandContext.resource);
          if (commandContext.resource === "RESOURCE-B") resolveSubmittedB();
          const jobId = `identify-${commandContext.resource}`;
          onUpdate({ job_id: jobId, command, status: "queued" });
          onUpdate({ job_id: jobId, command, status: "running" });
          return new Promise((resolve) => controllers.push({ jobId, onUpdate, resolve }));
        };
        '''
    ) + declarations + textwrap.dedent(
        r'''

        executing = true;
        await refreshSelectedResourceContext(contextFor("RESOURCE-A"));
        assert.deepEqual(submissions, []);
        executing = false;

        const identifyA = refreshSelectedResourceContext(contextFor("RESOURCE-A"));
        assert.deepEqual(submissions, ["RESOURCE-A"]);

        context = contextFor("RESOURCE-B");
        await refreshSelectedResourceContext(context);
        assert.deepEqual(submissions, ["RESOURCE-A"]);
        assert.equal(states.at(-1).resource, "RESOURCE-B");
        assert.equal(states.at(-1).status, "queued");

        const failedA = {
          job_id: "identify-RESOURCE-A",
          command: "identify",
          status: "failed",
          error: { type: "UnsupportedModelError", message: "Unsupported physical oscilloscope model: E3646A" },
        };
        controllers[0].onUpdate(failedA);
        controllers[0].resolve(failedA);
        await submittedB;
        assert.deepEqual(submissions, ["RESOURCE-A", "RESOURCE-B"]);
        assert.notEqual(states.at(-1).status, "failed");
        assert.equal(states.at(-1).resource, "RESOURCE-B");
        assert.equal(history.has("identify-RESOURCE-A"), true);
        assert.deepEqual(identities, []);

        const completedB = {
          job_id: "identify-RESOURCE-B",
          command: "identify",
          status: "completed",
          result: { result: { idn: { model: "DSO-X 4034A" } } },
        };
        controllers[1].onUpdate(completedB);
        controllers[1].resolve(completedB);
        await identifyA;

        assert.deepEqual(submissions, ["RESOURCE-A", "RESOURCE-B"]);
        assert.equal(history.has("identify-RESOURCE-B"), true);
        assert.equal(identities.length > 0, true);
        assert.equal(
          identities.every((item) => item.resource === "RESOURCE-B" && item.model === "DSO-X 4034A"),
          true,
        );
        assert.equal(
          currentResults.some((item) => item.resource === "RESOURCE-B"
            && item.jobId === "identify-RESOURCE-A"
            && item.status === "failed"),
          false,
        );
        assert.equal(currentResults.at(-1).jobId, "identify-RESOURCE-B");
        assert.equal(states.at(-1).status, "completed");
        assert.equal(submissions.includes("RESOURCE-C"), false);
        assert.deepEqual(clientErrors, []);
        '''
    )
    completed = subprocess.run(
        ["node", "--input-type=module", "--eval", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout

@pytest.mark.frontend_node
def test_stale_snapshot_submission_failure_is_kept_before_requested_snapshot_runs() -> None:
    app_source = read_static("app.js")
    declarations = "\n".join(
        extract_function_declaration(app_source, signature)
        for signature in (
            "async function refreshSelectedResourceContext(selectedContext)",
            "async function evaluateResourceLiveSupport(commandContext)",
            "async function finishResourceLiveSupportEvaluation(jobId)",
            "async function refreshRequestedResourceLiveSupport(completed)",
            "function updateIdentity(job, commandContext)",
            "function presentSelectedResourceJob(job, commandContext)",
            "function sameExecutionContext(left, right)",
        )
    )
    script = textwrap.dedent(
        r'''
        import assert from "node:assert/strict";

        const contextFor = (resource) => ({
          mode: "live",
          resource,
          model_id: "keysight-dsox4024a",
        });
        let context = contextFor("RESOURCE-A");
        let executing = false;
        let pendingResourceLiveSupport = null;
        let resultPresentation = { kind: "empty", job: null, message: null };
        const elements = { results: {} };
        const events = [];
        const submissions = [];
        const states = [];
        const clientErrors = [];
        const backendJobs = new Set();
        const identities = [];
        const resetAutoSnapshot = () => {};
        const updateCommandSupport = () => {};
        const renderWorkspace = () => {};
        const scheduleEditorRead = () => {};
        const captureWorkspaceResult = () => {};
        const buildWorkspaceContext = () => ({});
        let rejectA;
        const renderLiveData = () => {};
        const updateAvailability = () => {};
        const renderSystemInformation = () => {};
        const setCommandState = (state) => states.push({ resource: context.resource, ...state });
        const renderCurrentResult = () => {
          if (resultPresentation.kind === "error") {
            events.push("client-error-A");
            clientErrors.push({ ...resultPresentation });
          } else if (resultPresentation.job) {
            backendJobs.add(resultPresentation.job.job_id);
          }
        };
        const renderJob = (_target, job) => backendJobs.add(job.job_id);
        const deviceResource = {
          setIdentity(idn, associatedContext) {
            identities.push({ resource: associatedContext.resource, model: idn.model });
          },
        };
        const runJob = (command, parameters, commandContext, onUpdate) => {
          assert.equal(command, "identify");
          assert.deepEqual(parameters, {});
          submissions.push(commandContext.resource);
          events.push(`submit-${commandContext.resource}`);
          if (commandContext.resource === "RESOURCE-A") {
            return new Promise((_resolve, reject) => { rejectA = reject; });
          }
          const completed = {
            job_id: "identify-RESOURCE-B",
            command,
            status: "completed",
            result: { result: { idn: { model: "DSO-X 4034A" } } },
          };
          onUpdate({ job_id: completed.job_id, command, status: "queued" });
          onUpdate(completed);
          return Promise.resolve(completed);
        };
        '''
    ) + declarations + textwrap.dedent(
        r'''

        const identifyA = refreshSelectedResourceContext(contextFor("RESOURCE-A"));
        assert.deepEqual(submissions, ["RESOURCE-A"]);
        assert.deepEqual(events, ["submit-RESOURCE-A"]);

        context = contextFor("RESOURCE-B");
        await refreshSelectedResourceContext(context);
        assert.equal(states.at(-1).resource, "RESOURCE-B");
        assert.equal(states.at(-1).status, "queued");

        rejectA(new Error("HTTP 503: temporary failure"));
        await identifyA;

        assert.deepEqual(events.slice(0, 3), ["submit-RESOURCE-A", "client-error-A", "submit-RESOURCE-B"]);
        assert.deepEqual(submissions, ["RESOURCE-A", "RESOURCE-B"]);
        assert.equal(clientErrors.length, 1);
        assert.equal(clientErrors[0].kind, "error");
        assert.equal(clientErrors[0].command, "identify");
        assert.equal(clientErrors[0].message, "HTTP 503: temporary failure");
        assert.equal(clientErrors[0].job, null);
        assert.equal("job_id" in clientErrors[0], false);
        assert.equal(
          states.some((state) => state.resource === "RESOURCE-B" && state.status === "failed"),
          false,
        );
        assert.deepEqual([...backendJobs], ["identify-RESOURCE-B"]);
        assert.equal(identities.length > 0, true);
        assert.equal(
          identities.every((item) => item.resource === "RESOURCE-B" && item.model === "DSO-X 4034A"),
          true,
        );
        assert.equal(states.at(-1).status, "completed");
        '''
    )
    completed = subprocess.run(
        ["node", "--input-type=module", "--eval", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout

@pytest.mark.frontend_node
def test_scan_completion_does_not_start_a_snapshot_for_existing_identity() -> None:
    app_source = read_static("app.js")
    declarations = "\n".join(
        extract_function_declaration(app_source, signature)
        for signature in (
            "function handleScanBusyChange(busy)",
            "function resetAutoSnapshot()",
            "function requestAutoSnapshot()",
            "function drainPendingAutoSnapshot()",
            "async function refreshLiveDataSnapshot()",
            "function isExecutionBusy()",
            "function liveDataContextKey()",
            "function syncLiveDataContext()",
        )
    )
    script = textwrap.dedent(
        r'''
        import assert from "node:assert/strict";

        let context = { mode: "live", resource: "RESOURCE-A", model_id: null };
        let executing = false;
        let pendingResourceLiveSupport = null;
        let pendingAutoSnapshotKey = null;
        let autoSnapshotIssuedKey = null;
        let identityReady = false;
        let liveDataSnapshot = { contextKey: null, value: null, error: null, loading: false };
        const calls = [];
        const currentModelId = () => "keysight-dsox4024a";
        const deviceResource = {
          scanInProgress: false,
          identity: {model_id: "keysight-dsox4024a"},
          hasCurrentIdentity: () => identityReady,
        };
        const supportedDevices = {
          supportLoaded: () => true,
          productOpen: () => true,
        };
        const commandAvailable = (command) => command === "live-data-snapshot";
        const executeCommand = async (command) => {
          calls.push({ command });
          return { status: "completed", result: { result: { live_data: {} } } };
        };
        const renderLiveData = () => {};
        const updateAvailability = () => {};
        const translate = (key) => key;
        '''
    ) + declarations + textwrap.dedent(
        r'''
        const settle = async () => {
          await new Promise((resolve) => setTimeout(resolve, 0));
          await new Promise((resolve) => setTimeout(resolve, 0));
        };

        deviceResource.scanInProgress = true;
        handleScanBusyChange(true);
        await settle();
        assert.deepEqual(calls, []);

        deviceResource.scanInProgress = false;
        identityReady = true;
        handleScanBusyChange(false);
        await settle();
        assert.deepEqual(calls, []);
        requestAutoSnapshot();
        await settle();
        assert.deepEqual(
          calls.map(({ command }) => command),
          ["live-data-snapshot"],
        );

        identityReady = false;
        handleScanBusyChange(false);
        await settle();
        assert.deepEqual(
          calls.map(({ command }) => command),
          ["live-data-snapshot"],
        );
        '''
    )
    completed = subprocess.run(
        ["node", "--input-type=module", "--eval", script],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout

@pytest.mark.frontend_node
def test_common_job_runner_reports_scan_submission_and_terminal_state() -> None:
    jobs_path = STATIC_ROOT / "jobs.js"
    script = textwrap.dedent(
        r'''
        import assert from "node:assert/strict";
        import fs from "node:fs";

        const submitJob = async (payload) => {
          assert.equal(payload.command, "list-resources");
          assert.equal(payload.visa_library, "@py");
          assert.deepEqual(payload.parameters, { live_only: true });
          return { job_id: "scan-job", status: "queued" };
        };
        const getJob = async () => { throw new Error("unexpected status GET"); };
        const cancelJob = async () => ({});
        let closed = false;
        const openJobEvents = (jobId) => {
          const source = { close: () => { closed = true; } };
          queueMicrotask(() => source.onmessage({ data: JSON.stringify({
            job_id: jobId,
            command: "list-resources",
            status: "completed",
            result: { result: { resources: ["USB0::1", "USB0::2"] } },
          }) }));
          return source;
        };
        globalThis.testSubmitJob = submitJob;
        globalThis.testGetJob = getJob;
        globalThis.testCancelJob = cancelJob;
        globalThis.testOpenJobEvents = openJobEvents;

        const source = [
          "const submitJob = globalThis.testSubmitJob;",
          "const getJob = globalThis.testGetJob;",
          "const cancelJob = globalThis.testCancelJob;",
          "const openJobEvents = globalThis.testOpenJobEvents;",
          fs.readFileSync(process.argv[1], "utf8"),
        ].join("\n").replace(/^import[^\n]*\r?\n/gm, "")
          .replace(/^export async function /gm, "async function ")
          + "\nglobalThis.jobsApi = { runJob };";
        await import(`data:text/javascript;charset=utf-8,${encodeURIComponent(source)}`);

        const updates = [];
        const job = await globalThis.jobsApi.runJob(
          "list-resources",
          { live_only: true },
          { mode: "live", visa_library: "@py", resource: null, model_id: "keysight-dsox4024a" },
          (updated) => updates.push(updated),
        );
        assert.equal(job.job_id, "scan-job");
        assert.equal(closed, true);
        assert.deepEqual(
          updates.map(({ job_id, command, status }) => ({ job_id, command, status })),
          [
            { job_id: "scan-job", command: "list-resources", status: "queued" },
            { job_id: "scan-job", command: "list-resources", status: "completed" },
          ],
        );
        '''
    )
    completed = subprocess.run(
        ["node", "--input-type=module", "--eval", script, str(jobs_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout

@pytest.mark.frontend_node
def test_scan_submit_failure_reports_raw_error_and_preserves_scan_failure_state() -> None:
    device_path = STATIC_ROOT / "device-resource.js"
    script = textwrap.dedent(
        r'''
        import assert from "node:assert/strict";
        import fs from "node:fs";

        class FakeNode {
          constructor() {
            this.children = [];
            this.hidden = false;
            this.disabled = false;
            this.value = "";
            this.checked = true;
            this.selectedOptions = [{ textContent: "" }];
          }
          addEventListener() {}
          replaceChildren(...nodes) { this.children = [...nodes]; }
          setAttribute() {}
        }

        globalThis.Option = function(text, value) { return { textContent: text, value, dataset: {} }; };
        const rawError = "HTTP 503 raw submit failure";
        const runJob = async () => { throw new Error(rawError); };
        const getExecutionContext = () => ({ mode: "live", resource: null, model_id: "keysight-dsox4024a" });
        const translate = (key) => key;
        globalThis.testRunJob = runJob;
        globalThis.testGetExecutionContext = getExecutionContext;
        globalThis.testTranslate = translate;
        globalThis.document = { addEventListener() {} };

        const source = [
          "const runJob = globalThis.testRunJob;",
          "const getExecutionContext = globalThis.testGetExecutionContext;",
          "const translate = globalThis.testTranslate;",
          fs.readFileSync(process.argv[1], "utf8"),
        ].join("\n").replace(/^import[^\n]*\r?\n/gm, "")
          .replace(/^export class /gm, "class ")
          + "\nglobalThis.deviceApi = { DeviceResource };";
        await import(`data:text/javascript;charset=utf-8,${encodeURIComponent(source)}`);

        const node = () => new FakeNode();
        const elements = {
          mode: [node()],
          model: node(),
          resource: node(),
          resourceList: node(),
          visaLibrary: node(),
          scan: node(),
          settings: node(),
          settingsPanel: node(),
          body: node(),
          deviceCollapse: node(),
          modeBadge: node(),
          summary: node(),
          status: node(),
        };
        elements.settingsPanel.hidden = true;
        const states = [];
        const errors = [];
        const device = new globalThis.deviceApi.DeviceResource(
          elements,
          () => {},
          (state) => states.push(state),
          () => {},
          (error) => errors.push(error),
        );
        await device.scan();

        assert.deepEqual(errors, [rawError]);
        assert.equal(elements.resourceList.disabled, true);
        assert.equal(elements.resourceList.children[0].dataset.i18n, "device.scanFailed");
        assert.equal(device.scanStatus, "failed");
        assert.equal(device.statusError, rawError);
        assert.equal(elements.scan.disabled, false);
        assert(states.some((state) => state.status === "failed"));
        '''
    )
    completed = subprocess.run(
        ["node", "--input-type=module", "--eval", script, str(device_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout

@pytest.mark.frontend_node
def test_only_manual_selection_notifies_identify_refresh() -> None:
    device_path = STATIC_ROOT / "device-resource.js"
    script = textwrap.dedent(
        r'''
        import assert from "node:assert/strict";
        import fs from "node:fs";

        class FakeNode {
          constructor(value = "") {
            this.children = [];
            this.listeners = {};
            this.hidden = false;
            this.disabled = false;
            this.value = value;
            this.checked = true;
            this.selectedOptions = [{ textContent: "" }];
          }
          addEventListener(name, handler) {
            (this.listeners[name] ||= []).push(handler);
          }
          dispatch(name) {
            for (const handler of this.listeners[name] || []) handler();
          }
          replaceChildren(...nodes) { this.children = [...nodes]; }
          append(...nodes) { this.children.push(...nodes); }
          setAttribute() {}
        }

        const runJob = async (_command, _parameters, _context, onUpdate) => {
          const completed = {
            job_id: "scan-job",
            command: "list-resources",
            status: "completed",
            result: { result: { resources: [
              {
                name: "ASRL7::INSTR",
                interface: "ASRL",
                idn: { manufacturer: "Agilent Technologies", model: "E3646A" },
              },
              {
                name: "USB0::A::INSTR",
                interface: "USB",
                idn: { manufacturer: "AGILENT TECHNOLOGIES", model: "DSO-X 4034A" },
              },
              {
                name: "USB0::B::INSTR",
                interface: "USB",
                idn: { manufacturer: "Agilent Technologies", model: "33512B" },
              },
            ] } },
          };
          onUpdate({ job_id: completed.job_id, command: completed.command, status: "queued" });
          onUpdate(completed);
          return completed;
        };
        const getExecutionContext = () => ({
          mode: "live",
          resource: globalThis.currentResource.value.trim() || null,
          model_id: "keysight-dsox4024a",
        });
        const translate = (key) => key;
        globalThis.currentResource = new FakeNode();
        globalThis.testRunJob = runJob;
        globalThis.testGetExecutionContext = getExecutionContext;
        globalThis.testTranslate = translate;
        globalThis.document = { addEventListener() {} };
        globalThis.Option = function Option(text, value) {
          return { textContent: text, value: String(value), dataset: {} };
        };

        const source = [
          "const runJob = globalThis.testRunJob;",
          "const getExecutionContext = globalThis.testGetExecutionContext;",
          "const translate = globalThis.testTranslate;",
          fs.readFileSync(process.argv[1], "utf8"),
        ].join("\n").replace(/^import[^\n]*\r?\n/gm, "")
          .replace(/^export class /gm, "class ")
          + "\nglobalThis.deviceApi = { DeviceResource };";
        await import(`data:text/javascript;charset=utf-8,${encodeURIComponent(source)}`);

        const node = () => new FakeNode();
        const elements = {
          mode: [node()],
          model: node(),
          resource: globalThis.currentResource,
          resourceList: node(),
          visaLibrary: node(),
          scan: node(),
          settings: node(),
          settingsPanel: node(),
          body: node(),
          deviceCollapse: node(),
          modeBadge: node(),
          summary: node(),
          status: node(),
        };
        elements.settingsPanel.hidden = true;
        const selectedResources = [];
        const device = new globalThis.deviceApi.DeviceResource(
          elements,
          () => {},
          () => {},
          () => {},
          () => {},
          (context) => selectedResources.push(context.resource),
        );

        await device.scan();
        assert.equal(elements.resource.value, "");
        assert.deepEqual(selectedResources, []);
        assert.deepEqual(
          elements.resourceList.children.map(({ value, textContent }) => ({ value, textContent })),
          [
            {
              value: "",
              textContent: "device.selectResource",
            },
            {
              value: "ASRL7::INSTR",
              textContent: "ASRL7::INSTR - Agilent Technologies - E3646A",
            },
            {
              value: "USB0::A::INSTR",
              textContent: "USB0::A::INSTR - AGILENT TECHNOLOGIES - DSO-X 4034A",
            },
            {
              value: "USB0::B::INSTR",
              textContent: "USB0::B::INSTR - Agilent Technologies - 33512B",
            },
          ],
        );

        elements.resourceList.value = "USB0::A::INSTR";
        assert.equal(elements.resourceList.disabled, false);
        elements.resourceList.selectedOptions = [elements.resourceList.children[2]];
        elements.resourceList.dispatch("change");
        assert.equal(elements.resource.value, "USB0::A::INSTR");
        device.setIdentity({ model: "DSO-X 4034A" });
        await device.scan();
        assert.equal(device.hasCurrentIdentity(), true);
        assert.equal(elements.resource.value, "USB0::A::INSTR");
        assert.deepEqual(selectedResources, ["USB0::A::INSTR"]);
        assert.equal(selectedResources.includes("USB0::B::INSTR"), false);
        '''
    )
    completed = subprocess.run(
        ["node", "--input-type=module", "--eval", script, str(device_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout

def test_list_resources_command_exposes_a_boolean_live_only_parameter() -> None:
    from scopes_tool_webui.command_catalog import COMMANDS
    from scopes_tool_webui.command_validation import WebUIRequestError, validate_job_request

    list_resources = next(entry for entry in COMMANDS if entry["id"] == "list-resources")
    assert list_resources["hidden"] is True
    live_only_field = next(field for field in list_resources["fields"] if field["name"] == "live_only")
    assert live_only_field["type"] == "boolean"
    assert live_only_field["default"] is False

    accepted_default = validate_job_request({"command": "list-resources", "mode": "live"})
    assert accepted_default["parameters"]["live_only"] is False

    accepted_true = validate_job_request({"command": "list-resources", "mode": "live", "parameters": {"live_only": True}})
    assert accepted_true["parameters"]["live_only"] is True

    with pytest.raises(WebUIRequestError, match="live_only must be a boolean"):
        validate_job_request({"command": "list-resources", "mode": "live", "parameters": {"live_only": "false"}})

def test_scan_failure_is_included_in_the_compact_device_presentation() -> None:
    source = read_static("device-resource.js")

    assert 'this.scanStatus = "failed";' in source
    assert '"device.detection.scanFailed"' in source
    assert "this.elements.summary.title = summary;" in source


@pytest.mark.frontend_node
def test_job_stream_reconnect_deduplicates_monitor_and_releases_terminal_buffer() -> None:
    script = textwrap.dedent(
        r'''
        import assert from "node:assert/strict";
        import fs from "node:fs";
        const connections = [];
        const gets = [];
        let submits = 0;
        let loseRecovery = false;
        globalThis.stubs = {
          submitJob: async () => {
            submits++;
            return { job_id: "monitor", status: "queued" };
          },
          getJob: async (id, sequence, releaseMonitor = true) => {
            gets.push([id, sequence, releaseMonitor]);
            if (loseRecovery) {
              loseRecovery = false;
              assert.equal(releaseMonitor, false);
              throw new Error("recovery response lost");
            }
            return { job_id: id, status: "completed" };
          },
          cancelJob: async () => ({}),
          openJobEvents: (id, sequence) => {
            const source = {
              id, sequence, readyState: 1, closed: false,
              close() { this.closed = true; },
              emit(job) { this.onmessage({ data: JSON.stringify(job) }); },
            };
            connections.push(source);
            return source;
          },
        };
        const code = "const { submitJob, getJob, cancelJob, openJobEvents } = globalThis.stubs;\n"
          + fs.readFileSync(process.argv[1], "utf8").replace(/^import[^\n]*\n/gm, "");
        const { runJob } = await import(
          `data:text/javascript;charset=utf-8,${encodeURIComponent(code)}`
        );
        const chunks = [];
        let done = false;
        const promise = runJob("capture-monitor", {}, {}, (job) => {
          const runtime = job.monitor_runtime;
          if (runtime?.reset) chunks.length = 0;
          if (runtime) chunks.push(...runtime.updates.map((item) => item.sequence));
        }).then((job) => { done = true; return job; });
        await Promise.resolve();
        const stream = connections[0];
        const emit = (status, sequence, updates, reset = false) => stream.emit({
          job_id: "monitor", command: "capture-monitor", status,
          monitor_runtime: { sequence, reset, updates: updates.map((n) => ({ sequence: n })) },
        });
        emit("running", 1, [1]);
        stream.readyState = 0;
        stream.onerror();
        await Promise.resolve();
        assert.equal(done, false);
        assert.deepEqual(gets, []);
        assert.equal(submits, 1);
        emit("running", 1, [1]);
        emit("running", 4, [3, 4], true);
        emit("running", 4, [3, 4], true);
        emit("completed", 5, [5]);
        assert.equal((await promise).status, "completed");
        assert.deepEqual(chunks, [3, 4, 5]);
        assert.equal(stream.closed, true);
        assert.deepEqual(gets, [["monitor", 5, true]]);
        assert.equal(connections.length, 1);

        // A closed connection reconciles status without resubmitting a job.
        const recovery = runJob("identify", {}, {}, () => {});
        await Promise.resolve();
        const second = connections[1];
        second.readyState = 2;
        second.onerror();
        assert.equal((await recovery).status, "completed");
        assert.equal(second.closed, true);
        assert.equal(submits, 2);
        assert.deepEqual(gets, [["monitor", 5, true], ["monitor", 0, false]]);

        // The first recovery response can be lost after the job has completed.
        // Reconnect with the last consumed cursor, then acknowledge the final chunk.
        const recoveredChunks = [];
        const lost = runJob("capture-monitor", {}, {}, (job) => {
          if (job.monitor_runtime) {
            recoveredChunks.push(...job.monitor_runtime.updates.map((item) => item.sequence));
          }
        });
        await Promise.resolve();
        const third = connections[2];
        const snapshot = (status, sequence) => ({
          job_id: "monitor", status,
          monitor_runtime: { sequence, reset: false, updates: [{ sequence }] },
        });
        third.emit(snapshot("running", 1));
        loseRecovery = true;
        third.readyState = 2;
        third.onerror();
        // A retry is scheduled after the failed GET; do not rely on wall-clock timing.
        const deadline = Date.now() + 4000;
        while (connections.length < 4 && Date.now() < deadline) {
          await new Promise((resolve) => setTimeout(resolve, 10));
        }
        assert.equal(connections.length, 4);
        assert.equal(connections[3].sequence, 1);
        assert.equal(submits, 3);
        assert.deepEqual(gets.at(-1), ["monitor", 1, false]);
        connections[3].emit(snapshot("completed", 2));
        assert.equal((await lost).status, "completed");
        assert.deepEqual(recoveredChunks, [1, 2]);
        assert.deepEqual(gets.at(-1), ["monitor", 2, true]);
        '''
    )
    completed = subprocess.run(
        ["node", "--input-type=module", "--eval", script, str(STATIC_ROOT / "jobs.js")],
        capture_output=True,
        text=True,
        check=False,
        timeout=10,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout
