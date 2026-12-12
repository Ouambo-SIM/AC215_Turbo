// Generic screen pieces: toast notifications, the step list, the loading screen.

// ---------------------------------------------------------------- toasts
function toast(message, kind = "info", { sticky = false } = {}) {
    const el = document.createElement("div");
    el.className = "toast " + (kind === "loading" ? "" : kind);
    el.innerHTML = (kind === "loading" ? '<div class="spinner"></div>' : "") + `<div class="msg">${esc(message)}</div>`;
    $("toastWrap").appendChild(el);
    const handle = {
        update(msg) { el.querySelector(".msg").textContent = msg; },
        close() { el.remove(); }
    };
    if (!sticky) setTimeout(() => el.remove(), 4500);
    return handle;
}

// ---------------------------------------------------------------- stepper
function setStep(n) {
    document.querySelectorAll("#stepper .step").forEach((li) => {
        const s = +li.dataset.step;
        li.classList.toggle("done", s < n);
        li.classList.toggle("active", s === n);
    });
}

// ---------------------------------------------------------------- loading screen
function showLoading(on, title, text) {
    $("loadingState").classList.toggle("hidden", !on);
    if (on) {
        $("emptyState").classList.add("hidden");
        $("evaluationView").classList.add("hidden");
        $("loadingTitle").textContent = title;
        $("loadingText").textContent = text;
    }
}
