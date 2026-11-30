// Talking to the Turbo API: requests, job polling, and the four backend calls.

// ---------------------------------------------------------------- API layer
async function api(path, opts = {}) {
    let res;
    try {
        res = await fetch(API_URL + path, opts);
    } catch (e) {
        throw new Error("Can’t reach the Turbo server. Check that the API is running.");
    }
    const body = await res.json().catch(() => ({}));
    if (!res.ok) throw new Error(body.detail || `HTTP ${res.status}`);
    return body;
}
const postJSON = (path, data) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });

// Long jobs: the API answers at once with a job id; we ask every 3 s until it is done.
async function waitForJob(jobId, onTick) {
    const t0 = Date.now();
    while (true) {
        const j = await api(`/jobs/${encodeURIComponent(jobId)}`);
        if (j.status === "done") return j.result;
        if (j.status === "error") throw new Error(j.error || "The agent run failed.");
        onTick && onTick(Math.round((Date.now() - t0) / 1000));
        await sleep(3000);
    }
}

const backend = {
    async upload(file) {
        const fd = new FormData(); fd.append("file", file);
        return api("/models/upload", { method: "POST", body: fd });
    },
    async evaluate(modelVersion, onTick) {
        const job = await postJSON("/evaluations", { model_version: modelVersion });
        return waitForJob(job.job_id, onTick);
    },
    async experiment(incidentId, run, onTick) {
        const job = await postJSON("/experiments", { incident_id: incidentId });
        return waitForJob(job.job_id, onTick);
    },
    async decide(incidentId, experimentId, decision) {
        return postJSON("/decisions", { incident_id: incidentId, experiment_id: experimentId, decision });
    }
};
