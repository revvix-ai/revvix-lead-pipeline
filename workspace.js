(() => {
    const feedback = document.querySelector("#interaction-feedback");
    const announcement = document.querySelector("#live-announcement");
    const toolbar = document.querySelector(".live-toolbar");
    const refreshState = document.querySelector("#refresh-state");
    const refreshNow = document.querySelector("#refresh-now");
    const toggle = document.querySelector("#refresh-toggle");
    const dirtyForms = new Set();
    let submitting = false;
    let refreshing = false;
    let paused = false;
    let timer;

    function warnOnExit(event) {
        event.preventDefault();
        event.returnValue = "";
    }

    function trackEdits(event) {
        const form = event.target.form;
        if (form?.method !== "post") return;
        dirtyForms.add(form);
        window.addEventListener("beforeunload", warnOnExit);
    }

    document.addEventListener("input", trackEdits);
    document.addEventListener("change", trackEdits);

    function showFeedback(message, error = false) {
        document.querySelector("[data-feedback]")?.remove();
        const notice = document.createElement("p");
        notice.className = error ? "notice notice-error" : "notice";
        notice.setAttribute("role", error ? "alert" : "status");
        notice.textContent = message;
        if (error) {
            notice.tabIndex = -1;
            feedback.replaceChildren(notice);
            notice.focus();
        } else {
            feedback.replaceChildren(notice);
        }
    }

    async function submit(event) {
        const form = event.target;
        if (form.method !== "post" || event.defaultPrevented) return;
        event.preventDefault();
        if (submitting) return;
        const warning = form.dataset.confirm;
        const otherEdits = [...dirtyForms].some(edited => edited !== form && edited.isConnected);
        if (warning && !window.confirm(warning)) return;
        if (otherEdits && !window.confirm("Another form has unsaved edits. Continue and discard those edits?")) return;

        const fields = new FormData(form);
        const action = fields.get("action");
        const restoring = action === "restore_backup";
        const body = restoring ? fields.get("backup_file") : new URLSearchParams(fields);
        const button = event.submitter || form.querySelector("button");
        const controls = Array.from(form.elements).filter(control => !control.disabled);
        const originalLabel = button.textContent;
        const progress = ["research", "batch", "collect", "retry", "send_mail", "test_mail"].includes(action)
            ? "Queueing…" : action === "generate" ? "Generating…" : "Working…";
        const spinner = document.createElement("span");
        spinner.className = "spinner";
        spinner.setAttribute("aria-hidden", "true");
        button.replaceChildren(spinner, progress);
        form.setAttribute("aria-busy", "true");
        controls.forEach(control => { control.disabled = true; });
        submitting = true;
        showFeedback(progress);
        let error;
        try {
            const headers = {Accept: "application/json"};
            if (restoring) headers["X-CSRF-Token"] = fields.get("token");
            const response = await fetch(restoring ? "/restore" : location.pathname, {
                method: "POST",
                headers,
                body,
            });
            if (!response.headers.get("content-type")?.includes("application/json")) {
                if (response.status === 403) {
                    error = "This page’s session expired. Copy any unsaved edits, then reload to continue.";
                } else if (response.status === 413) {
                    error = "This submission is too large. Try a smaller batch.";
                } else {
                    throw new Error("Unexpected response");
                }
            } else {
                const result = await response.json();
                if (response.ok && result.location) {
                    const next = new URL(result.location, location.origin);
                    const current = new URL(location.href);
                    if (next.searchParams.get("id") === current.searchParams.get("id") &&
                            next.searchParams.has("id")) {
                        for (const key of ["view", "q", "specialty", "page", "campaign"]) {
                            if (current.searchParams.has(key)) next.searchParams.set(key, current.searchParams.get(key));
                        }
                    }
                    dirtyForms.clear();
                    window.removeEventListener("beforeunload", warnOnExit);
                    location.assign(next);
                    return;
                }
                error = result.error || "The workspace could not complete this action.";
            }
        } catch {
            error = "The workspace didn’t confirm this action. Your inputs are still here. Check the current status before retrying.";
        }
        controls.forEach(control => { control.disabled = false; });
        button.textContent = originalLabel;
        form.removeAttribute("aria-busy");
        submitting = false;
        showFeedback(error, true);
    }

    document.addEventListener("submit", submit);

    function schedule(delay = 5000) {
        clearTimeout(timer);
        if (!paused && !document.hidden) timer = setTimeout(refresh, delay);
    }

    async function refresh(manual = false) {
        clearTimeout(timer);
        if (refreshing || submitting || document.hidden || (paused && !manual)) {
            schedule();
            return;
        }
        refreshing = true;
        refreshNow.disabled = true;
        if (manual) refreshState.textContent = "Refreshing…";
        let delay = 5000;
        try {
            const response = await fetch(location.href, {cache: "no-store", signal: AbortSignal.timeout(8000)});
            if (!response.ok) throw new Error("Refresh failed");
            const incoming = new DOMParser().parseFromString(await response.text(), "text/html");
            if ((paused && !manual) || document.hidden) return;
            let changed = false;
            let deferred = false;
            for (const panel of document.querySelectorAll("[data-live]")) {
                const next = incoming.querySelector(`[data-live="${panel.dataset.live}"]`);
                if (!next || next.innerHTML === panel.innerHTML) continue;
                if (submitting || panel.contains(document.activeElement) ||
                        [...dirtyForms].some(form => panel.contains(form))) {
                    deferred = true;
                    continue;
                }
                panel.replaceChildren(...next.childNodes);
                changed = true;
            }
            const label = paused ? "Auto-refresh paused" : "Auto-refresh on";
            refreshState.textContent = deferred ? `${label} · updates held while you edit or use a panel` : label;
            if (manual || changed) {
                announcement.textContent = "";
                requestAnimationFrame(() => {
                    announcement.textContent = changed ? "Workspace status updated." :
                        deferred ? "Updates held for an active panel." : "Workspace is up to date.";
                });
            }
        } catch {
            refreshState.textContent = paused ? "Refresh unavailable · auto-refresh paused" : "Refresh unavailable · retrying";
            announcement.textContent = "Live updates unavailable. The last results are still displayed.";
            delay = 15000;
        } finally {
            refreshing = false;
            refreshNow.disabled = false;
            schedule(delay);
        }
    }

    if (document.querySelector("[data-live]")) {
        toolbar.hidden = false;
        refreshState.textContent = "Auto-refresh on";
        refreshNow.addEventListener("click", () => refresh(true));
        toggle.addEventListener("click", () => {
            paused = !paused;
            toggle.setAttribute("aria-pressed", String(paused));
            toggle.textContent = paused ? "Resume auto-refresh" : "Pause auto-refresh";
            refreshState.textContent = paused ? "Auto-refresh paused" : "Auto-refresh on";
            if (paused) clearTimeout(timer);
            else refresh();
        });
        document.addEventListener("visibilitychange", () => {
            if (document.hidden) clearTimeout(timer);
            else if (!paused) refresh();
        });
        schedule();
    }
})();
