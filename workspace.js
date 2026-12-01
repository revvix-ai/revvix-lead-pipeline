(() => {
    const feedback = document.querySelector("#interaction-feedback");
    const announcement = document.querySelector("#live-announcement");
    const toolbar = document.querySelector(".live-toolbar");
    const refreshState = document.querySelector("#refresh-state");
    const refreshNow = document.querySelector("#refresh-now");
    const toggle = document.querySelector("#refresh-toggle");
    const dirtyForms = new Set();
    const confirmation = document.querySelector("#action-confirm");
    let submitting = false;
    let refreshing = false;
    let paused = false;
    let timer;
    let feedbackTimer;
    let organizationRequest;

    function remember(key, value) {
        try {
            if (value === undefined) return sessionStorage.getItem(key);
            if (value === null) sessionStorage.removeItem(key);
            else sessionStorage.setItem(key, value);
        } catch {
            // The workspace still works when browser storage is unavailable.
        }
        return null;
    }

    const current = new URL(location.href);
    let displayedURL = current.href;
    const section = current.searchParams.get("view") || "review";
    const contextKeys = ["q", "specialty", "page", "campaign", "email", "outbox_page", "inbox_page", "jobs_page", "return_id"];

    function scrollPositions(container = document) {
        return Array.from(container.querySelectorAll("[data-scroll]"), region =>
            [region.dataset.scroll, region.scrollLeft, region.scrollTop]);
    }

    function restoreRegions(positions, container = document) {
        const offsets = new Map(positions.map(([key, x, y]) => [key, [x, y]]));
        for (const region of container.querySelectorAll("[data-scroll]")) {
            const offset = offsets.get(region.dataset.scroll);
            if (offset) region.scrollTo(...offset);
        }
    }

    function destination(url) {
        return url.pathname + url.search;
    }

    function restorePosition(position) {
        restoreRegions(position.regions);
        if (position.y === undefined) return;
        const savedForm = Array.from(document.forms).find(form =>
            form.elements.namedItem("action")?.value === position.action &&
            form.elements.namedItem("id")?.value === position.formId);
        const button = savedForm?.querySelector("button");
        const y = button && position.buttonTop >= 0 && position.buttonTop < window.innerHeight
            ? window.scrollY + button.getBoundingClientRect().top - position.buttonTop : position.y;
        window.scrollTo(position.x, y);
        if (position.focused) button?.focus({preventScroll: true});
    }

    const pendingScroll = remember("revvix.pending-scroll");
    if (pendingScroll) {
        remember("revvix.pending-scroll", null);
        try {
            const position = JSON.parse(pendingScroll);
            if (position.destination === destination(current)) {
                const restore = () => restorePosition(position);
                if (document.readyState === "complete") requestAnimationFrame(restore);
                else window.addEventListener("load", () => requestAnimationFrame(restore), {once: true});
            }
        } catch {
            // Ignore invalid or outdated scroll state.
        }
    }

    const reviewLink = document.querySelector('nav a[href="/?view=review"]');
    function rememberReview(url, lead) {
        if (section !== "review") return;
        const saved = new URL("/?view=review", location.origin);
        for (const key of ["q", "specialty", "page", "campaign", "email"]) {
            if (url.searchParams.has(key)) saved.searchParams.set(key, url.searchParams.get(key));
        }
        if (lead) {
            saved.searchParams.set("id", lead);
            saved.searchParams.set("resume", "1");
        }
        remember("revvix.review", saved.pathname + saved.search);
        reviewLink.href = saved;
    }
    rememberReview(current, document.querySelector("[data-lead-id]")?.dataset.leadId);
    const savedReview = remember("revvix.review");
    if (savedReview && savedReview.startsWith("/?view=review")) reviewLink.href = savedReview;

    async function switchOrganization(url, selectedLink, fromHistory = false) {
        const pane = document.querySelector("#organization-pane");
        organizationRequest?.abort();
        const controller = new AbortController();
        organizationRequest = controller;
        const timeout = setTimeout(() => controller.abort(), 8000);
        document.querySelector(".queue-items [data-loading]")?.removeAttribute("data-loading");
        selectedLink?.setAttribute("data-loading", "");
        pane.inert = true;
        pane.setAttribute("aria-busy", "true");
        try {
            const endpoint = new URL(url);
            endpoint.searchParams.set("fragment", "organization");
            const response = await fetch(endpoint, {cache: "no-store", signal: controller.signal});
            if (!response.ok) throw new Error("Organization unavailable");
            const incoming = new DOMParser().parseFromString(await response.text(), "text/html");
            const next = incoming.querySelector("#organization-pane");
            if (controller.signal.aborted || organizationRequest !== controller) return;
            if (!next) throw new Error("Organization missing from response");
            const position = scrollPositions(pane);
            const x = window.scrollX;
            const y = window.scrollY;
            pane.replaceChildren(...next.childNodes);
            restoreRegions(position, pane);
            const leadId = url.searchParams.get("id");
            for (const card of document.querySelectorAll(".queue-items a")) {
                const selected = new URL(card.href).searchParams.get("id") === leadId;
                card.classList.toggle("active", selected);
                if (selected) card.setAttribute("aria-current", "true");
                else card.removeAttribute("aria-current");
            }
            if (!fromHistory && destination(url) !== destination(new URL(location.href))) {
                history.pushState(history.state, "", url);
            }
            displayedURL = location.href;
            rememberReview(url, leadId);
            if (selectedLink && window.matchMedia("(max-width: 590px)").matches) {
                pane.scrollIntoView({block: "start"});
            } else {
                window.scrollTo(x, y);
            }
            announcement.textContent = pane.querySelector("h2")?.textContent || "";
        } catch {
            if (organizationRequest !== controller) return;
            if (fromHistory) history.replaceState(history.state, "", displayedURL);
            showFeedback("Couldn’t open that organization. Try selecting it again.", true);
        } finally {
            clearTimeout(timeout);
            if (organizationRequest === controller) {
                organizationRequest = null;
                selectedLink?.removeAttribute("data-loading");
                pane.inert = false;
                pane.removeAttribute("aria-busy");
            }
        }
    }

    document.addEventListener("click", event => {
        const card = event.target.closest?.(".queue-items a");
        if (!card || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        if (!document.querySelector("#organization-pane")) return;
        if (submitting || confirmation?.open) {
            event.preventDefault();
            return;
        }
        if (dirtyForms.size) return; // Native navigation preserves the unsaved-changes prompt.
        event.preventDefault();
        const next = new URL(card.href);
        if (!organizationRequest && card.getAttribute("aria-current") === "true") return;
        switchOrganization(next, card);
    });

    window.addEventListener("popstate", async () => {
        const next = new URL(location.href);
        if (!document.querySelector("#organization-pane") || destination(next) === destination(new URL(displayedURL))) return;
        if (submitting || confirmation?.open) {
            history.replaceState(history.state, "", displayedURL);
            return;
        }
        if (dirtyForms.size) {
            if (!await confirmAction(["Leave this organization and discard your unsaved edits?"])) {
                history.replaceState(history.state, "", displayedURL);
                return;
            }
            dirtyForms.clear();
            window.removeEventListener("beforeunload", warnOnExit);
        }
        switchOrganization(next, null, true);
    });

    const researchReturn = document.querySelector("[data-research-return]");
    const savedReturn = remember("revvix.research-return");
    if (researchReturn && savedReturn?.startsWith("/?")) {
        const source = new URL(savedReturn, location.origin);
        if (source.searchParams.get("id") === current.searchParams.get("return_id")) {
            researchReturn.href = source.pathname + source.search;
        }
    }

    function warnOnExit(event) {
        event.preventDefault();
        event.returnValue = "";
    }

    function trackEdits(event) {
        const form = event.target.form;
        if (form?.method !== "post") return;
        const inline = form.querySelector(".field-error");
        if (inline && event.target.getAttribute("aria-describedby") === inline.id) {
            event.target.removeAttribute("aria-invalid");
            event.target.removeAttribute("aria-describedby");
            inline.remove();
        }
        if (!dirtyForms.has(form)) {
            const marker = document.createElement("small");
            marker.className = "unsaved";
            marker.textContent = "Unsaved changes";
            form.append(marker);
        }
        dirtyForms.add(form);
        window.addEventListener("beforeunload", warnOnExit);
    }

    document.addEventListener("input", trackEdits);
    document.addEventListener("change", trackEdits);

    function showFeedback(message, error = false, temporary = false) {
        clearTimeout(feedbackTimer);
        document.querySelector("[data-feedback]")?.remove();
        const snack = document.createElement("div");
        snack.className = error ? "snackbar snackbar-error" : "snackbar";
        const notice = document.createElement("p");
        notice.setAttribute("role", error ? "alert" : "status");
        notice.textContent = message;
        const dismiss = document.createElement("button");
        dismiss.type = "button";
        dismiss.textContent = "Dismiss";
        dismiss.addEventListener("click", () => snack.remove());
        snack.append(notice, dismiss);
        feedback.replaceChildren(snack);
        if (temporary) {
            feedbackTimer = setTimeout(() => {
                if (!snack.contains(document.activeElement)) snack.remove();
            }, 6400);
        }
    }

    const initialNotice = document.querySelector("[data-feedback]");
    if (initialNotice) {
        const error = initialNotice.getAttribute("role") === "alert";
        showFeedback(initialNotice.textContent, error, !error);
        if (current.searchParams.has("notice")) {
            current.searchParams.delete("notice");
            history.replaceState(null, "", current);
            displayedURL = location.href;
        }
    }

    function confirmAction(messages) {
        if (!confirmation?.showModal) return Promise.resolve(window.confirm(messages.join("\n")));
        return new Promise(resolve => {
            document.querySelector("#confirm-message").textContent = messages.join(" ");
            confirmation.returnValue = "";
            confirmation.addEventListener("close", () => resolve(confirmation.returnValue === "continue"), {once: true});
            confirmation.showModal();
        });
    }

    function clearFieldError(form) {
        for (const control of form.querySelectorAll('[aria-invalid="true"]')) {
            control.removeAttribute("aria-invalid");
            control.removeAttribute("aria-describedby");
        }
        form.querySelector(".field-error")?.remove();
    }

    function showFieldError(form, field, message) {
        const control = form.elements.namedItem(field);
        const label = control?.closest?.("label");
        if (!label) return;
        const error = document.createElement("span");
        error.className = "field-error";
        error.id = "active-field-error";
        error.textContent = message;
        label.append(error);
        control.setAttribute("aria-invalid", "true");
        control.setAttribute("aria-describedby", error.id);
        control.focus();
    }

    async function updateInPlace(next, action, discarded, position, form, capturePosition) {
        const response = await fetch(next, {cache: "no-store", signal: AbortSignal.timeout(8000)});
        if (!response.ok) return false;
        const incoming = new DOMParser().parseFromString(await response.text(), "text/html");
        const content = incoming.querySelector("#page-content");
        if (!content) return false;
        const partial = !discarded.length && (
            action === "draft" || action === "generate" ? "#draft-panel" :
            action === "research" ? "#research-panel" : null
        );
        const newEdits = [...dirtyForms].filter(item => item !== form && !discarded.includes(item));
        if (newEdits.length && (!partial || newEdits.some(item => item.closest(partial)))) {
            showFeedback("Saved. Your other edits are still open. Refresh after saving them to see the latest results.", true);
            return true;
        }

        // Read the live viewport immediately before updating, in case the user scrolled during the request.
        const latest = capturePosition();
        if (latest.y !== position.y) position = latest;
        else position.regions = latest.regions;
        const selectors = partial
            ? [partial, "#organization-heading", '[data-live="organization-count"]', '[data-live="organizations"]']
            : ["#page-content"];
        for (const selector of selectors) {
            const panel = document.querySelector(selector);
            const updated = incoming.querySelector(selector);
            if (panel && updated && panel.innerHTML !== updated.innerHTML) {
                panel.replaceChildren(...updated.childNodes);
            }
        }
        const message = incoming.querySelector("[data-feedback]")?.textContent || next.searchParams.get("notice");
        next.searchParams.delete("notice");
        next.hash = location.hash;
        if (next.href !== location.href) history.replaceState(history.state, "", next);
        displayedURL = location.href;
        restorePosition(position);
        if (message) showFeedback(message, false, true);

        if (action === "generate") {
            const editor = document.querySelector("#draft-editor");
            editor?.focus({preventScroll: true});
            const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
            editor?.scrollIntoView({behavior: reduced ? "instant" : "smooth", block: "start"});
        }
        return true;
    }

    async function submit(event) {
        const form = event.target;
        if (form.method !== "post" || event.defaultPrevented) return;
        event.preventDefault();
        if (submitting || confirmation?.open) return;

        const fields = new FormData(form);
        const action = fields.get("action");
        const otherEdits = [...dirtyForms].filter(edited => edited !== form && edited.isConnected);
        if (action === "send_mail" && otherEdits.some(edited => ["draft", "generate", "website", "contact", "track"]
                .includes(edited.elements.namedItem("action")?.value))) {
            showFeedback("Save your organization edits and approve the draft again before sending.", true);
            return;
        }
        const warnings = [form.dataset.confirm, otherEdits.length && "Another form has unsaved edits. Continuing will discard them."].filter(Boolean);
        if (warnings.length && !await confirmAction(warnings)) return;
        clearFieldError(form);
        const restoring = action === "restore_backup";
        const body = restoring ? fields.get("backup_file") : new URLSearchParams(fields);
        const button = event.submitter || form.querySelector("button");
        const capturePosition = () => ({
            x: window.scrollX, y: window.scrollY, regions: scrollPositions(), action,
            formId: fields.get("id"), buttonTop: button.getBoundingClientRect().top,
            focused: document.activeElement === button,
        });
        const scroll = capturePosition();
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
        const unlock = () => {
            controls.forEach(control => { control.disabled = false; });
            button.textContent = originalLabel;
            form.removeAttribute("aria-busy");
            submitting = false;
        };
        let error;
        let field;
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
                    if (action === "research" && current.searchParams.has("id")) {
                        current.searchParams.delete("notice");
                        remember("revvix.research-return", current.pathname + current.search);
                    }
                    if (next.searchParams.get("id") === current.searchParams.get("id") &&
                            next.searchParams.has("id")) {
                        next.searchParams.set("view", section);
                    }
                    if (next.searchParams.get("view") === section) {
                        for (const key of contextKeys) {
                            if (current.searchParams.has(key) && !next.searchParams.has(key)) {
                                next.searchParams.set(key, current.searchParams.get(key));
                            }
                        }
                        if (!next.searchParams.has("id") && current.searchParams.has("id")) {
                            next.searchParams.set("id", current.searchParams.get("id"));
                        }
                    }
                    dirtyForms.delete(form);
                    for (const edited of otherEdits) dirtyForms.delete(edited);
                    if (!dirtyForms.size) window.removeEventListener("beforeunload", warnOnExit);
                    if (next.searchParams.get("view") === section) {
                        try {
                            if (await updateInPlace(next, action, otherEdits, scroll, form, capturePosition)) {
                                form.querySelector(".unsaved")?.remove();
                                unlock();
                                return;
                            }
                        } catch {
                            // The POST succeeded. A normal navigation can recover the saved results.
                        }
                        remember("revvix.pending-scroll", JSON.stringify({...scroll, destination: destination(next)}));
                    }
                    location.assign(next);
                    return;
                }
                error = result.error || "The workspace could not complete this action.";
                field = result.field;
            }
        } catch {
            error = "The workspace didn’t confirm this action. Your inputs are still here. Check the current status before retrying.";
        }
        unlock();
        showFeedback(error, true);
        if (field) showFieldError(form, field, error);
    }

    document.addEventListener("submit", submit);

    function schedule(delay = 5000) {
        clearTimeout(timer);
        if (!paused && !document.hidden) timer = setTimeout(refresh, delay);
    }

    async function refresh(manual = false) {
        clearTimeout(timer);
        if (refreshing || submitting || organizationRequest || document.hidden || (paused && !manual)) {
            schedule();
            return;
        }
        refreshing = true;
        refreshNow.disabled = true;
        if (manual) refreshState.textContent = "Refreshing…";
        let delay = 5000;
        try {
            const view = location.href;
            const response = await fetch(view, {cache: "no-store", signal: AbortSignal.timeout(8000)});
            if (!response.ok) throw new Error("Refresh failed");
            const incoming = new DOMParser().parseFromString(await response.text(), "text/html");
            if (organizationRequest || view !== location.href || (paused && !manual) || document.hidden) return;
            let changed = false;
            let deferred = false;
            for (const panel of document.querySelectorAll("[data-live]")) {
                if (!panel.isConnected) continue;
                const next = incoming.querySelector(`[data-live="${panel.dataset.live}"]`);
                if (!next || next.innerHTML === panel.innerHTML) continue;
                if (submitting || panel.contains(document.activeElement) ||
                        [...dirtyForms].some(form => panel.contains(form))) {
                    deferred = true;
                    continue;
                }
                const offsets = scrollPositions(panel);
                panel.replaceChildren(...next.childNodes);
                restoreRegions(offsets, panel);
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
