import { cancelJob, getJob, openJobEvents, submitJob } from "/static/api.js";

const TERMINAL = new Set(["completed", "failed", "cancelled"]);

export async function runJob(command, parameters, context, onUpdate) {
  const submitted = await submitJob({ command, parameters, ...context });
  onUpdate({
    job_id: submitted.job_id,
    command,
    status: submitted.status || "queued",
  });

  return new Promise((resolve, reject) => {
    let monitorSequence = 0;
    let source = null;
    let retry = null;
    let finished = false;

    function closeSource() {
      if (source) source.close();
      source = null;
    }

    function finish(job) {
      finished = true;
      closeSource();
      clearTimeout(retry);
      // A terminal monitor snapshot remains replayable until the client has
      // consumed it. The existing GET releases the transient buffer.
      if (job.monitor_runtime) {
        void getJob(submitted.job_id, monitorSequence).catch(() => {});
      }
      resolve(job);
    }

    function accept(job) {
      const runtime = job.monitor_runtime;
      if (runtime) {
        const reset = runtime.reset && runtime.sequence > monitorSequence;
        job = {
          ...job,
          monitor_runtime: {
            ...runtime,
            reset,
            updates: reset ? runtime.updates : runtime.updates.filter(
              (update) => update.sequence > monitorSequence,
            ),
          },
        };
        monitorSequence = Math.max(monitorSequence, runtime.sequence);
      }
      try {
        onUpdate(job);
      } catch (error) {
        finished = true;
        closeSource();
        clearTimeout(retry);
        reject(error);
        return;
      }
      if (TERMINAL.has(job.status)) finish(job);
    }

    // Native EventSource retries transient disconnects with Last-Event-ID.
    // A closed connection requires a status reconciliation, not a new job.
    async function recover() {
      closeSource();
      try {
        // A lost recovery response must not consume the terminal retained window.
        const job = await getJob(submitted.job_id, monitorSequence, false);
        accept(job);
      } catch (error) {
        if (error.status === 404) {
          finished = true;
          reject(error);
          return;
        }
      }
      if (!finished) retry = setTimeout(connect, 1000);
    }

    function connect() {
      if (finished) return;
      const connection = openJobEvents(submitted.job_id, monitorSequence);
      source = connection;
      connection.onmessage = (event) => {
        if (source !== connection || finished) return;
        let job;
        try {
          job = JSON.parse(event.data);
        } catch {
          void recover();
          return;
        }
        if (job?.job_id !== submitted.job_id
            || (!TERMINAL.has(job.status) && !["queued", "running"].includes(job.status))) {
          void recover();
          return;
        }
        accept(job);
      };
      connection.onerror = () => {
        if (source === connection && !finished && connection.readyState === 2) {
          void recover();
        }
      };
    }

    connect();
  });
}

export async function requestCancel(jobId) {
  return cancelJob(jobId);
}
