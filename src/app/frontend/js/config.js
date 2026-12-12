// Settings and the one shared state object.

/* =========================================================================
   EverFit.ai frontend.

   It shows the agent's AgentResponse (the frontend.json format):
     incident_id, model_version, executive_summary, findings[], experiments[],
     plots[], recommendation{action, summary, rationale, expected_benefit,
     risks[], requires_approval}, evidence_refs[]

   Where the API is:
     - served by the frontend container (nginx): "/api", forwarded to the API container
     - opened as a local file: http://localhost:8080
     - or set window.TURBO_API_URL before this script

   API it expects (all but /health and /auth/login need a session cookie):
     POST /auth/login {email,password}     -> {user, workspace} + session cookie
     GET  /auth/me                         -> {user, workspace:{connection, production_model, active_job}}
     POST /connection {url,key,table}      -> {connection, warnings}   DELETE /connection
     POST /models/demo                     -> {model_version, ...}
     GET  /health                          -> {status:"ok"}
     POST /models/upload       (file)      -> {model_version, model_uri}
     POST /evaluations                     -> {job_id}   (runs python -m agentic_monitoring.main)
     POST /experiments                     -> {job_id}   (runs it again)
     GET  /jobs/{job_id}                   -> {status:"running"|"done"|"error", result?:AgentResponse, error?}
     POST /decisions           {decision:"approve"|"reject", incident_id, experiment_id}
                                           -> {production_model_version, model_promoted}

   ========================================================================= */
const API_URL = (window.TURBO_API_URL
    || (location.protocol.startsWith("http") ? "/api" : "http://localhost:8080")).replace(/\/$/, "");

const state = { modelVersion: null, evaluation: null, experiment: null, decision: null,
                user: null, workspace: null };
