(() => {
    const ICONS = {follow: "♥", subscription: "★", gift: "✦", cheer: "◆", raid: "➤"};
    const ROTATE_MS = 6000;
    const SAMPLES = {
        follow: {name: "NovaWaves", amount: 0},
        subscription: {name: "PixelPanda", amount: 6},
        gift: {name: "KiloBloom", amount: 5},
        cheer: {name: "StreamFan42", amount: 500},
        raid: {name: "MidnightCrew", amount: 42},
    };

    const createOverlay = (overlay, initialState) => {
        const list = overlay.querySelector("[data-events-entries]");
        let entries = initialState.entries || [];
        let design = {};
        let position = 0;
        let knownIds = new Map(entries.map((entry) => [entry.type, entry.id]));

        const amountText = (entry) => (
            ["gift", "cheer", "raid"].includes(entry.type) && entry.amount
                ? ` · ${entry.amount.toLocaleString()}`
                : ""
        );

        // Names come from Twitch viewers and only ever become text nodes.
        const createEntry = (entry) => {
            const node = document.createElement("div");
            node.className = "events-entry";
            node.dataset.type = entry.type;
            if (design.show_icons) {
                const icon = document.createElement("span");
                icon.className = "events-entry__icon";
                icon.setAttribute("aria-hidden", "true");
                icon.textContent = ICONS[entry.type] || "★";
                node.append(icon);
            }
            const copy = document.createElement("div");
            const label = document.createElement("span");
            const name = document.createElement("strong");
            copy.className = "events-entry__copy";
            label.className = "events-entry__label";
            name.className = "events-entry__name";
            label.textContent = entry.label;
            name.textContent = entry.name ? `${entry.name}${amountText(entry)}` : "—";
            copy.append(label, name);
            node.append(copy);
            return node;
        };

        const render = () => {
            let shown = entries;
            if (design.layout === "rotate" && entries.length) {
                const filled = entries.filter((entry) => entry.name);
                const pool = filled.length ? filled : entries.slice(0, 1);
                shown = [pool[position % pool.length]];
            }
            list.replaceChildren(...shown.map(createEntry));
        };

        const applyDesign = (nextDesign = {}) => {
            design = {...design, ...nextDesign};
            overlay.dataset.layout = design.layout || "bar";
            overlay.dataset.template = design.template || "glass";
            overlay.dataset.shadow = String(design.shadow_enabled !== false);
            Object.entries({
                "--events-background": design.background_rgba,
                "--events-text": design.text_color,
                "--events-accent": design.accent_color,
                "--events-border": design.border_color,
                "--events-border-width": `${Number(design.border_width) || 0}px`,
                "--events-radius": `${Number(design.corner_radius) || 0}px`,
                "--events-font-size": `${Number(design.font_size) || 22}px`,
            }).forEach(([name, value]) => overlay.style.setProperty(name, value));
            if ("font_family" in nextDesign) {
                window.NexoraBranding?.apply(overlay, design);
            }
        };

        const applyState = (state) => {
            const fresh = (state.entries || []).filter(
                (entry) => entry.id && entry.id !== knownIds.get(entry.type) && knownIds.has(entry.type),
            );
            entries = state.entries || [];
            knownIds = new Map(entries.map((entry) => [entry.type, entry.id]));
            applyDesign(state.design);
            if (fresh.length && design.layout === "rotate") {
                position = entries.filter((entry) => entry.name)
                    .findIndex((entry) => entry.type === fresh[0].type);
            }
            render();
            fresh.forEach((entry) => {
                list.querySelector(`[data-type="${entry.type}"]`)?.classList.add("is-new");
            });
        };

        window.setInterval(() => {
            if (design.layout !== "rotate") return;
            position += 1;
            render();
        }, ROTATE_MS);

        applyDesign(initialState.design);
        render();
        return {applyState};
    };

    const overlay = document.querySelector("[data-events-overlay]");
    const initialStateNode = document.getElementById("recent-events-initial-state");
    if (!overlay || !initialStateNode) return;
    const initialState = JSON.parse(initialStateNode.textContent);
    const events = createOverlay(overlay, initialState);

    const source = document.querySelector("[data-events-source]");
    if (source) {
        window.NexoraPolling?.start({
            url: source.dataset.stateUrl,
            interval: 3000,
            onData: events.applyState,
        });
        return;
    }

    const form = document.querySelector("[data-events-form]");
    if (!form) return;
    const saved = new Map((initialState.entries || []).map((entry) => [entry.type, entry]));

    const updatePreview = () => {
        const value = (name) => form.elements.namedItem(name)?.value || "";
        const checked = (name) => Boolean(form.elements.namedItem(name)?.checked);
        const color = value("background_color") || "#0b1020";
        const channels = [1, 3, 5].map((offset) => Number.parseInt(color.slice(offset, offset + 2), 16) || 0);
        const opacity = Math.min(Math.max(Number(value("background_opacity")) || 0, 0), 100) / 100;
        events.applyState({
            entries: Object.entries(SAMPLES).filter(([type]) => checked(`show_${type}`)).map(([type, sample]) => {
                const label = form.elements.namedItem(`${type}_label`);
                const real = saved.get(type);
                return {
                    type,
                    id: 0,
                    label: label.value.trim() || label.placeholder,
                    ...(real?.name ? {name: real.name, amount: real.amount} : sample),
                };
            }),
            design: {
                layout: value("layout"),
                template: value("design_template"),
                show_icons: checked("show_icons"),
                background_rgba: `rgba(${channels.join(", ")}, ${opacity})`,
                text_color: value("text_color"),
                accent_color: value("accent_color"),
                border_color: value("border_color"),
                border_width: value("border_width"),
                corner_radius: value("corner_radius"),
                font_size: value("font_size"),
                shadow_enabled: checked("shadow_enabled"),
            },
        });
    };
    ["input", "change", "nexora:editor-restore"].forEach((type) => form.addEventListener(type, updatePreview));
    updatePreview();
})();
