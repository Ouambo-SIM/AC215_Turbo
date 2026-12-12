// Sign-in, the workspace status in the sidebar, and the database connection window.

// ---------------------------------------------------------------- sign-in screen
const loginScreen = $("loginScreen"), loginForm = $("loginForm"), loginError = $("loginError");

function showLogin(message) {
    loginScreen.classList.remove("hidden");
    loginError.style.display = message ? "block" : "none";
    loginError.textContent = message || "";
    setTimeout(() => $("loginEmail").focus(), 0);
}
function hideLogin() { loginScreen.classList.add("hidden"); }

onSignedOut = () => {
    const wasSignedIn = !!state.user;
    state.user = null; state.workspace = null;
    showLogin(wasSignedIn ? "Your session ended. Please sign in again." : "");
};

loginForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const email = $("loginEmail").value.trim(), password = $("loginPassword").value;
    if (!email || !password) { showLogin("Enter your email and password."); return; }
    const btn = $("loginBtn");
    btn.disabled = true; btn.innerHTML = '<div class="spinner"></div>Signing in…';
    try {
        applySession(await backend.login(email, password));
        $("loginPassword").value = "";
        hideLogin();
        if (state.workspace?.active_job) resumeActiveJob(state.workspace.active_job);
    } catch (err) {
        showLogin(err.message);
    }
    btn.disabled = false; btn.textContent = "Sign in";
});

$("logoutBtn").addEventListener("click", async () => {
    try { await backend.logout(); } catch (e) { /* signing out locally is enough */ }
    location.reload();
});

// ---------------------------------------------------------------- workspace status
function applySession(body) {
    state.user = body.user;
    state.workspace = body.workspace;
    const email = body.user.email || "";
    $("userEmail").textContent = email;
    $("userEmail").title = email;
    $("userAvatar").textContent = (email[0] || "?").toUpperCase();
    $("userRole").textContent = body.user.trusted_presenter ? "Trusted presenter" : "Presenter";
    renderDbStatus();
}

async function refreshSession() {
    try { applySession(await backend.me()); } catch (e) { /* 401 is handled by onSignedOut */ }
}

function renderDbStatus() {
    const c = state.workspace?.connection;
    $("dbDot").classList.toggle("ok", !!c);
    $("dbStatusText").textContent = c ? "Connected" : "Not connected";
    $("dbStatusDetail").textContent = c ? `${c.host} · ${c.table}` + (c.privileged_key ? " · privileged key" : "") : "";
    $("connectDbBtn").textContent = c ? "🔁 Change database" : "🔌 Connect Database";
    const hasResults = !!state.evaluation;
    if (!hasResults) {
        $("emptyTitle").textContent = c ? "Choose a model to start" : "Connect your database to start";
        $("emptyUploadBtn").textContent = c ? "📤 Choose model" : "🔌 Connect Database";
    }
}

// Model upload and evaluation need a connected database (the server enforces it too).
function requireConnection() {
    if (state.workspace?.connection) return true;
    toast("Connect your database first.", "error");
    openDbModal();
    return false;
}

// ---------------------------------------------------------------- database window
const dbModal = $("dbModal"), dbFeedback = $("dbFeedback");

function setDbFeedback(kind, html) {
    dbFeedback.className = "validation-feedback-box " + (kind === "ok" ? "feedback-success" : "feedback-error");
    dbFeedback.style.display = html ? "block" : "none";
    dbFeedback.innerHTML = html || "";
}

function openDbModal() {
    const c = state.workspace?.connection;
    $("dbCurrent").classList.toggle("hidden", !c);
    $("dbCurrent").innerHTML = c ? `Connected to <strong>${esc(c.host)}</strong>, table <strong>${esc(c.table)}</strong> (key …${esc(c.key_fingerprint)})` : "";
    $("dbUrl").value = c ? `https://${c.host}` : "";
    $("dbKey").value = "";
    $("dbTable").value = c?.table || "Drift_Dataset";
    $("disconnectDbBtn").classList.toggle("hidden", !c);
    setDbFeedback(null, "");
    dbModal.classList.add("active");
    setTimeout(() => (c ? $("dbKey") : $("dbUrl")).focus(), 0);
}
function closeDbModal() { dbModal.classList.remove("active"); $("dbKey").value = ""; }

function setDbBusy(busy) {
    ["dbUrl", "dbKey", "dbTable", "submitDbBtn", "cancelDbBtn", "disconnectDbBtn"].forEach((id) => ($(id).disabled = busy));
    $("submitDbBtn").innerHTML = busy ? '<div class="spinner"></div>Connecting…' : "Connect";
}

$("connectDbBtn").addEventListener("click", openDbModal);
$("closeDbModalBtn").addEventListener("click", closeDbModal);
$("cancelDbBtn").addEventListener("click", closeDbModal);
dbModal.addEventListener("click", (e) => { if (e.target === dbModal) closeDbModal(); });
$("emptyUploadBtn").addEventListener("click", (e) => {
    if (!state.workspace?.connection) { e.stopImmediatePropagation(); openDbModal(); }
}, { capture: true });

$("dbForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const url = $("dbUrl").value.trim(), key = $("dbKey").value.trim(), table = $("dbTable").value.trim();
    if (!url || !key) { setDbFeedback("error", "Enter the Supabase URL and API key."); return; }
    setDbBusy(true);
    setDbFeedback(null, "");
    try {
        const r = await backend.connect(url, key, table || "Drift_Dataset");
        state.workspace = { ...(state.workspace || {}), connection: r.connection };
        renderDbStatus();
        closeDbModal();
        toast(`Database connected: ${r.connection.table} (${r.connection.rows_checked} rows checked).`, "success");
        (r.warnings || []).forEach((w) => toast(w, "info"));
        refreshSession();
    } catch (err) {
        setDbFeedback("error", "❌ " + esc(err.message));
    }
    setDbBusy(false);
});

$("disconnectDbBtn").addEventListener("click", async () => {
    setDbBusy(true);
    try {
        await backend.disconnect();
        state.workspace = { ...(state.workspace || {}), connection: null };
        renderDbStatus();
        closeDbModal();
        toast("Database disconnected.", "success");
    } catch (err) {
        setDbFeedback("error", "❌ " + esc(err.message));
    }
    setDbBusy(false);
});

// ---------------------------------------------------------------- start
(async function start() {
    try {
        applySession(await backend.me());
        hideLogin();
        if (state.workspace?.active_job) resumeActiveJob(state.workspace.active_job);
    } catch (err) {
        showLogin(err.status === 401 ? "" : err.message);
    }
})();
