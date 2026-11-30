const HEALTH_PATH = "/api/health";
const COMMANDS_PATH = "/api/commands";
const JOBS_PATH = "/api/jobs";
const PC_OUTPUT_FOLDER_PATH = "/api/pc-output/select-folder";
const PC_OUTPUT_OPEN_FOLDER_PATH = "/api/pc-output/open-folder";
const SEQUENCE_VALIDATE_PATH = "/api/sequence/validate";

export async function getHealth() {
  return getJson(HEALTH_PATH);
}

export async function getCommands(includeHidden = false) {
  return getJson(includeHidden ? `${COMMANDS_PATH}?include_hidden=true` : COMMANDS_PATH);
}

export async function submitJob(payload) {
  return requestJson(JOBS_PATH, "POST", payload);
}

export async function validateSequence(document) {
  return requestJson(SEQUENCE_VALIDATE_PATH, "POST", document);
}

export async function validateSequenceText(text) {
  return requestJson("/api/sequence/validate-text", "POST", { text });
}

export async function selectPcOutputFolder() {
  return requestJson(PC_OUTPUT_FOLDER_PATH, "POST", {});
}

export async function openPcOutputFolder(pcOutputDir) {
  return requestJson(PC_OUTPUT_OPEN_FOLDER_PATH, "POST", { pc_output_dir: pcOutputDir });
}

export async function getJob(jobId, afterSequence = 0, releaseMonitor = true) {
  const query = new URLSearchParams();
  if (afterSequence > 0) query.set("after_sequence", afterSequence);
  if (!releaseMonitor) query.set("release_monitor", "false");
  const suffix = query.size ? `?${query}` : "";
  return getJson(`${JOBS_PATH}/${encodeURIComponent(jobId)}${suffix}`);
}

export function openJobEvents(jobId, afterSequence = 0) {
  const query = afterSequence > 0 ? `?after_sequence=${afterSequence}` : "";
  return new EventSource(`${JOBS_PATH}/${encodeURIComponent(jobId)}/events${query}`);
}

export async function cancelJob(jobId) {
  return requestJson(`${JOBS_PATH}/${encodeURIComponent(jobId)}/cancel`, "POST", {});
}

export function artifactUrl(jobId, name) {
  return `${JOBS_PATH}/${encodeURIComponent(jobId)}/artifacts/${encodeURIComponent(name)}`;
}

async function getJson(path) {
  const response = await fetch(path, { headers: { Accept: "application/json" } });
  if (!response.ok) {
    const error = new Error(await responseError(response));
    error.status = response.status;
    throw error;
  }
  return response.json();
}

async function requestJson(path, method, payload) {
  const response = await fetch(path, {
    method,
    headers: {
      Accept: "application/json",
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });
  if (!response.ok) {
    throw new Error(await responseError(response));
  }
  return response.json();
}

async function responseError(response) {
  try {
    const payload = await response.json();
    return payload.detail || `Request failed with HTTP ${response.status}.`;
  } catch {
    return `Request failed with HTTP ${response.status}.`;
  }
}
