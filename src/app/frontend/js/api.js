// Talking to the EverFit.ai API: requests, job polling, and the backend calls.

// ---------------------------------------------------------------- API layer
// Called when the server says the session is missing or expired (set by session.js).
let onSignedOut = () => {};

async function api(path, opts = {}) {
    let res;
    const headers = { "X-EverFit-Request": "1", ...(opts.headers || {}) };
    try {
        res = await fetch(API_URL + path, { credentials: "same-origin", ...opts, headers });
    } catch (e) {
        throw new Error("Can’t reach the EverFit.ai server. Check that the API is running.");
    }
    const body = await res.json().catch(() => ({}));
    if (res.status === 401 && !path.startsWith("/auth/login")) onSignedOut();
    if (!res.ok) {
        const err = new Error(typeof body.detail === "string" ? body.detail : `HTTP ${res.status}`);
        err.status = res.status;
        throw err;
    }
    return body;
}
const postJSON = (path, data) => api(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data ?? {}) });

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
    me: () => api("/auth/me"),
    login: (email, password) => postJSON("/auth/login", { email, password }),
    logout: () => postJSON("/auth/logout"),
    connect: (url, key, table) => postJSON("/connection", { url, key, table }),
    disconnect: () => api("/connection", { method: "DELETE" }),
    useDemoModel: () => postJSON("/models/demo"),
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
