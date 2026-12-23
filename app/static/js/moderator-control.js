(() => {
    const root = document.querySelector("[data-mod-control]");
    if (!root) return;
    const panels = root.querySelector("[data-mod-panels]");
    const status = root.querySelector("[data-mod-status]");
    const csrfToken = root.querySelector("[name=csrfmiddlewaretoken]").value;
    const POLL_MS = 2000;
    let request = 0;
    let revoked = false;

    const live = (node) => Array.from(node.querySelectorAll("[data-live]"));
    const skeleton = (node) => {
        const copy = node.cloneNode(true);
        live(copy).forEach((value) => { value.textContent = ""; });
        copy.querySelectorAll("button").forEach((button) => button.removeAttribute("disabled"));
        return copy.innerHTML;
    };

    // Replace only the numbers when nothing else changed, so a poll never swallows a click.
    const show = (html) => {
        const fresh = document.createElement("div");
        fresh.innerHTML = html;
        if (skeleton(fresh) === skeleton(panels)) {
            const values = live(fresh);
            live(panels).forEach((node, index) => { node.textContent = values[index].textContent; });
            return;
        }
        const focused = Array.from(panels.querySelectorAll("button")).indexOf(document.activeElement);
        panels.replaceChildren(...fresh.childNodes);
        panels.querySelectorAll("button")[focused]?.focus();
    };

    const load = async (body) => {
        request += 1;
        const current = request;
        try {
            const response = await fetch(root.dataset.stateUrl, body ? {
                method: "POST", headers: {"X-CSRFToken": csrfToken}, body,
            } : {});
            // A 404 on a plain poll means the link itself is gone.
            if (response.status === 404 && !body) {
                revoked = true;
                panels.replaceChildren();
                status.textContent = status.dataset.revoked;
                status.hidden = false;
                return;
            }
            if (!response.ok) throw new Error(`HTTP ${response.status}`);
            const html = await response.text();
            status.hidden = true;
            if (current === request) show(html);
        } catch {
            status.textContent = status.dataset.offline;
            status.hidden = false;
        }
    };

    panels.addEventListener("click", async (event) => {
        const button = event.target.closest("[data-action]");
        if (!button) return;
        const {key, action, target} = button.dataset;
        button.disabled = true;
        await load(new URLSearchParams({key, action, target}));
        button.disabled = false;
        if (button.isConnected) button.focus();
    });

    const poll = async () => {
        // Skip while an action is running: its own answer brings the new state.
        if (!document.hidden && !panels.querySelector("button:disabled")) await load();
        if (!revoked) window.setTimeout(poll, POLL_MS);
    };
    window.setTimeout(poll, POLL_MS);
})();
