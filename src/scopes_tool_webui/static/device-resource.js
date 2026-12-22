import { getExecutionContext } from "/static/execution-context.js";
import { translate } from "/static/i18n.js";
import { runJob } from "/static/jobs.js";

function contextSnapshot(context) {
  return {
    mode: context?.mode || null,
    visa_library: context?.mode === "live" ? context?.visa_library || null : null,
    resource: context?.resource || null,
    model_id: context?.model_id || null,
  };
}

function sameContext(left, right) {
  const a = contextSnapshot(left);
  const b = contextSnapshot(right);
  return a.mode === b.mode && a.visa_library === b.visa_library
    && a.resource === b.resource && a.model_id === b.model_id;
}

function identityLabel(identity) {
  if (!identity) return "";
  if (typeof identity === "string") return identity;
  return [identity.vendor || identity.manufacturer, identity.model].filter(Boolean).join(" ") || identity.model || "";
}

function resourceName(resource) {
  return typeof resource === "string" ? resource : resource?.name || "";
}

function resourceLabel(resource) {
  if (typeof resource === "string") return resource;
  const idn = resource?.idn || {};
  return [resourceName(resource), idn.manufacturer || idn.vendor, idn.model]
    .filter(Boolean)
    .join(" - ");
}

export class DeviceResource {
  constructor(
    elements,
    onContextChange,
    onCommandStateChange = () => {},
    onJobUpdate = () => {},
    onScanError = () => {},
    onSelectedResourceChange = () => {},
    onBusyChange = () => {},
    onModelChange = () => {},
  ) {
    this.elements = elements;
    this.onContextChange = onContextChange;
    this.onCommandStateChange = onCommandStateChange;
    this.onJobUpdate = onJobUpdate;
    this.onScanError = onScanError;
    this.onSelectedResourceChange = onSelectedResourceChange;
    this.onBusyChange = onBusyChange;
    this.onModelChange = onModelChange;
    this.resourceCount = null;
    this.scanSelection = null;
    this.statusKey = "device.ready";
    this.statusError = null;
    this.identity = null;
    this.identityContext = null;
    this.lastContext = null;
    this.scanStatus = "not-scanned";
    this.scanInProgress = false;
    this.externalBusy = false;
    elements.settings.addEventListener("click", (event) => {
      event.stopPropagation();
      this.setSettingsExpanded(elements.settingsPanel.hidden);
    });
    elements.settingsPanel.addEventListener("click", (event) => event.stopPropagation());
    document.addEventListener("click", () => this.setSettingsExpanded(false));
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape" || elements.settingsPanel.hidden) return;
      this.setSettingsExpanded(false);
      elements.settings.focus();
    });
    elements.deviceCollapse.addEventListener("click", () => this.toggleBody());
    elements.mode.forEach((input) => input.addEventListener("change", () => {
      this.changed();
      if (this.context().mode === "simulate") this.onModelChange(this.context());
    }));
    elements.model.addEventListener("change", () => {
      this.changed();
      this.onModelChange(this.context());
    });
    elements.visaLibrary?.addEventListener("change", () => this.changed());
    elements.resource.addEventListener("input", () => {
      this.scanSelection = null;
      elements.resourceList.value = "";
      this.changed();
    });
    elements.resource.addEventListener("change", () => {
      this.changed(true);
      this.onSelectedResourceChange(this.context());
    });
    elements.resourceList.addEventListener("change", () => {
      this.scanSelection = elements.resourceList.value ? elements.resourceList.selectedOptions[0] : null;
      elements.resource.value = elements.resourceList.value;
      this.changed(true);
      this.onSelectedResourceChange(this.context());
    });
    elements.scan.addEventListener("click", () => this.scan());
    this.changed();
  }

  context() {
    return getExecutionContext({
      mode: this.elements.mode.find((input) => input.checked),
      resource: this.elements.resource,
      model: this.elements.model,
      visaLibrary: this.elements.visaLibrary,
      pcOutput: this.elements.pcOutput,
    });
  }

  changed(forceIdentityClear = false) {
    const context = this.context();
    const live = context.mode === "live";
    const contextChanged = !sameContext(this.lastContext, context);
    if (this.lastContext && this.lastContext.visa_library !== contextSnapshot(context).visa_library) {
      this.resourceCount = null;
      this.scanSelection = null;
      this.showResourcePrompt("device.liveResourcePlaceholder");
      this.scanStatus = "not-scanned";
      this.statusKey = "device.ready";
      this.statusError = null;
    }
    if (forceIdentityClear || contextChanged) {
      this.clearIdentity();
      if (contextChanged && !this.scanInProgress) {
        this.scanStatus = "not-scanned";
        this.statusKey = "device.ready";
        this.statusError = null;
      }
    }
    this.syncControlAvailability(context);
    if (this.elements.modelField) this.elements.modelField.hidden = live;
    if (this.elements.detectedModelField) this.elements.detectedModelField.hidden = !live;
    this.renderMode(context);
    this.renderStatus(context);
    this.lastContext = contextSnapshot(context);
    this.onContextChange(context);
  }

  refresh() {
    this.changed();
  }

  setExternalBusy(value) {
    this.externalBusy = Boolean(value);
    this.syncControlAvailability(this.context());
  }

  syncControlAvailability(context = this.context()) {
    const live = context.mode === "live";
    const busy = this.scanInProgress || this.externalBusy;
    this.elements.mode.forEach((input) => { input.disabled = busy; });
    this.elements.model.disabled = live || busy;
    if (this.elements.visaLibrary) this.elements.visaLibrary.disabled = !live || busy;
    this.elements.resource.disabled = !live || busy;
    this.elements.resourceList.disabled = !live || busy || !this.resourceCount;
    this.elements.scan.disabled = !live || busy;
  }

  setSettingsExpanded(expanded) {
    this.elements.settingsPanel.hidden = !expanded;
    this.elements.settings.setAttribute("aria-expanded", String(expanded));
  }

  renderMode(context) {
    const labels = { live: "device.live", simulate: "device.simulate", "dry-run": "device.dryRun" };
    this.elements.modeBadge.className = `execution-mode-badge mode-${context.mode}`;
    this.elements.modeBadge.textContent = translate(labels[context.mode] || context.mode);
  }

  renderSummary(context) {
    const labels = {
      live: "device.liveMode",
      simulate: "device.simulateMode",
      "dry-run": "device.dryRunMode",
    };
    const mode = translate(labels[context.mode] || context.mode);
    let summary;
    if (context.mode === "live") {
      if (this.elements.detectedModel) {
        this.elements.detectedModel.textContent = this.hasCurrentIdentity(context)
          ? identityLabel(this.identity)
          : translate("device.modelWaiting");
      }
      const resource = context.resource || translate("device.resourceNotSelected");
      summary = translate("device.summary.live", {
        mode,
        resource,
        detection: this.detectionSummary(context),
      });
    } else {
      const model = this.elements.model.selectedOptions?.[0]?.textContent || context.model_id;
      summary = translate("device.summary.planning", { mode, model });
    }
    this.elements.summary.textContent = summary;
    this.elements.summary.title = summary;
  }

  detectionSummary(context) {
    if (this.hasCurrentIdentity(context)) {
      return translate("device.detection.detectedModel", { model: identityLabel(this.identity) });
    }
    if (this.scanStatus === "empty") return translate("device.detection.noResources");
    if (this.scanStatus === "failed") {
      return translate("device.detection.scanFailed", {
        error: this.statusError || translate("status.scanFailed"),
      });
    }
    if (this.scanStatus === "scanning") return translate("device.detection.scanning");
    if (context.resource && this.statusKey === "status.waiting") {
      return translate("device.detection.identifying");
    }
    if (context.resource && this.statusError) {
      return translate("device.detection.identifyFailed", { error: this.statusError });
    }
    if (context.resource || this.resourceCount !== null) {
      return translate("device.detection.notIdentified");
    }
    return translate("device.detection.notScanned");
  }

  renderStatus(context = this.context()) {
    if (this.resourceCount !== null) {
      this.elements.status.textContent = translate(
        this.resourceCount === 1 ? "device.resourceCount.one" : "device.resourceCount.many",
        { count: this.resourceCount },
      );
    } else {
      const message = translate(this.statusKey);
      this.elements.status.textContent = this.statusError ? `${message}: ${this.statusError}` : message;
    }
    this.renderSummary(context);
  }

  setIdentity(identity, associatedContext = this.context()) {
    if (!sameContext(this.context(), associatedContext)) {
      return false;
    }
    this.identity = identity || null;
    this.identityContext = contextSnapshot(associatedContext);
    this.statusKey = "device.ready";
    this.statusError = null;
    this.renderStatus(this.context());
    return Boolean(this.identity);
  }

  setIdentityPending(associatedContext = this.context()) {
    if (!sameContext(this.context(), associatedContext)) return false;
    this.clearIdentity();
    this.statusKey = "status.waiting";
    this.statusError = null;
    this.renderStatus(this.context());
    return true;
  }

  setIdentityError(error, associatedContext = this.context()) {
    if (!sameContext(this.context(), associatedContext)) return false;
    this.clearIdentity();
    this.statusKey = "status.identifyFailed";
    this.statusError = error || null;
    this.renderStatus(this.context());
    return true;
  }

  clearIdentity() {
    this.identity = null;
    this.identityContext = null;
  }

  hasCurrentIdentity(context = this.context()) {
    return Boolean(this.identity && this.identityContext && sameContext(context, this.identityContext));
  }

  toggleBody() {
    const expanded = !this.elements.body.hidden;
    this.elements.body.hidden = expanded;
    this.elements.deviceCollapse.setAttribute("aria-expanded", String(!expanded));
    const key = expanded ? "device.expand" : "device.collapse";
    this.elements.deviceCollapse.title = translate(key);
    this.elements.deviceCollapse.setAttribute("aria-label", translate(key));
    this.elements.deviceCollapse.textContent = expanded ? "+" : "-";
  }

  showResourcePrompt(key) {
    const option = new Option(translate(key), "");
    option.dataset.i18n = key;
    this.elements.resourceList.replaceChildren(option);
  }

  async scan() {
    const context = this.context();
    if (context.mode !== "live" || this.scanInProgress || this.externalBusy) return;
    this.scanInProgress = true;
    this.syncControlAvailability(context);
    this.onBusyChange(true);
    this.resourceCount = null;
    this.scanStatus = "scanning";
    this.showResourcePrompt("device.scanInProgress");
    this.statusKey = "status.waiting";
    this.statusError = null;
    this.renderStatus();
    this.onCommandStateChange({ status: "queued" });
    let backendJobReceived = false;
    try {
      const job = await runJob(
        "list-resources",
        { live_only: true },
        context,
        (updated) => {
          backendJobReceived = Boolean(updated.job_id);
          if (sameContext(this.context(), context)) {
            this.onCommandStateChange({ status: updated.status });
          }
          this.onJobUpdate(updated);
        },
      );
      if (!sameContext(this.context(), context)) return;
      if (job.status !== "completed") throw new Error(job.error || translate("status.scanFailed"));
      const resources = (job.result?.result?.resources || []).filter(resourceName);
      const list = this.elements.resourceList;
      const selected = this.scanSelection?.value;
      const match = resources.find((item) => resourceName(item) === context.resource);
      const keep = selected && match && selected === context.resource
        && (match.idn?.raw || resourceLabel(match)) === this.scanSelection.scanIdentity;
      this.renderResourceList(resources);
      if (keep) list.value = selected;
      else if (selected) {
        this.scanSelection = null;
        this.elements.resource.value = "";
      } else if (match?.idn && this.identity && match.idn.model !== this.identity.model) this.clearIdentity();
      this.resourceCount = resources.length;
      this.scanStatus = resources.length ? "scanned" : "empty";
      this.statusKey = "device.ready";
      this.changed();
    } catch (error) {
      if (!sameContext(this.context(), context)) return;
      this.onCommandStateChange({ status: "failed" });
      this.resourceCount = null;
      this.scanStatus = "failed";
      this.showResourcePrompt("device.scanFailed");
      this.statusKey = "status.scanFailed";
      this.statusError = error.message;
      this.renderStatus();
      if (!backendJobReceived) this.onScanError(error.message || String(error));
    } finally {
      this.scanInProgress = false;
      this.syncControlAvailability(this.context());
      this.onBusyChange(false);
    }
  }

  renderResourceList(resources) {
    this.elements.resourceList.replaceChildren();
    if (!resources.length) {
      const option = new Option(translate("device.liveResourceNoResources"), "");
      option.dataset.i18n = "device.liveResourceNoResources";
      this.elements.resourceList.append(option);
      return;
    }
    const prompt = new Option(translate("device.selectResource"), "");
    prompt.dataset.i18n = "device.selectResource";
    this.elements.resourceList.append(prompt);
    resources.forEach((resource) => {
      const name = resourceName(resource);
      if (!name) return;
      const option = new Option(resourceLabel(resource), name);
      option.scanIdentity = resource.idn?.raw || resourceLabel(resource);
      this.elements.resourceList.append(option);
    });
  }
}
