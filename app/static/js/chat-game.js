(() => {
    const STORAGE_MS = 12 * 60 * 60 * 1000;
    const SAMPLE_NAMES = ["NovaWaves", "PixelPanda", "KiloBloom", "StreamFan42", "MidnightCrew", "Lumi", "RetroRex", "Zoey"];
    const SHADES = [0, .22, .42];
    // More names than this are unreadable on the wheel; the segments still count.
    const MAX_LABELS = 60;

    // Every open source must show the same winner, so the draw uses the random id (UUID v4)
    // that Twitch gives the moderator's message instead of a local random number.
    const drawIndex = (messageId, count) => (
        Number(BigInt(`0x${messageId.replaceAll("-", "")}`) % BigInt(count))
    );

    const hexChannels = (color) => [1, 3, 5].map((offset) => Number.parseInt((color || "#9146ff").slice(offset, offset + 2), 16) || 0);

    const createGame = (overlay, initialState, storageKey) => {
        const canvas = overlay.querySelector("[data-game-canvas]");
        const slot = overlay.querySelector("[data-game-slot]");
        const winnerNode = overlay.querySelector("[data-game-winner]");
        const context = canvas.getContext("2d");
        let settings = initialState.settings;
        let design = {};
        let entries = new Map();
        let winners = new Set();
        let lastWinner = null;
        let drawing = false;
        let timers = [];

        const save = () => {
            if (!storageKey) return;
            try {
                window.localStorage.setItem(storageKey, JSON.stringify({
                    at: Date.now(), entries: [...entries], winners: [...winners],
                }));
            } catch { /* Without storage only a reload of the source loses the entrants. */ }
        };

        const restore = () => {
            try {
                const stored = JSON.parse(window.localStorage.getItem(storageKey) || "null");
                if (stored && Date.now() - stored.at < STORAGE_MS) {
                    entries = new Map(stored.entries);
                    winners = new Set(stored.winners);
                }
            } catch { /* A broken entry counts as none. */ }
        };

        const drawWheel = () => {
            const names = [...entries.values()];
            const count = names.length || 6;
            const channels = hexChannels(design.accent_color);
            const step = (2 * Math.PI) / count;
            const size = canvas.width;
            const center = size / 2;
            const radius = center - 6;
            context.clearRect(0, 0, size, size);
            for (let index = 0; index < count; index += 1) {
                // The last segment touches the first one, so it never reuses its shade.
                const shade = SHADES[index === count - 1 && index % 3 === 0 && count > 1 ? 1 : index % 3];
                const color = channels.map((channel) => Math.round(channel * (1 - shade)));
                const start = index * step - Math.PI / 2;
                context.beginPath();
                context.moveTo(center, center);
                context.arc(center, center, radius, start, start + step);
                context.closePath();
                context.globalAlpha = names.length ? 1 : .45;
                context.fillStyle = `rgb(${color.join(",")})`;
                context.fill();
                context.globalAlpha = 1;
                if (names.length && count <= MAX_LABELS) {
                    const luminance = (color[0] * .299 + color[1] * .587 + color[2] * .114) / 255;
                    context.save();
                    context.translate(center, center);
                    context.rotate(start + step / 2);
                    context.fillStyle = luminance > .6 ? "#111113" : "#ffffff";
                    context.font = `700 ${Math.max(12, Math.min(40, step * radius * .5))}px ${getComputedStyle(overlay).fontFamily}`;
                    context.textAlign = "right";
                    context.textBaseline = "middle";
                    context.fillText(names[index], radius - 20, 0, radius * .72);
                    context.restore();
                }
            }
        };

        const render = () => {
            overlay.querySelector("[data-game-title]").textContent = settings.title;
            overlay.querySelector("[data-game-count]").textContent = entries.size.toLocaleString();
            overlay.dataset.mode = settings.mode;
            if (drawing) return;
            // The winner leaves the wheel only now, so the pointer kept showing the right name.
            if (lastWinner && settings.remove_winner && entries.delete(lastWinner)) {
                overlay.querySelector("[data-game-count]").textContent = entries.size.toLocaleString();
            }
            canvas.style.transition = "none";
            canvas.style.transform = "none";
            drawWheel();
        };

        const stop = () => {
            timers.forEach(window.clearTimeout);
            timers = [];
            drawing = false;
        };

        const finish = (login, name) => {
            stop();
            lastWinner = login;
            if (settings.remove_winner) winners.add(login);
            slot.textContent = name;
            winnerNode.querySelector("strong").textContent = name;
            winnerNode.hidden = false;
            save();
        };

        const draw = (messageId) => {
            if (drawing) return;
            render();
            lastWinner = null;
            if (!entries.size) return;
            const list = [...entries].sort(([first], [second]) => (first < second ? -1 : 1));
            const [login, name] = list[drawIndex(messageId, list.length)];
            const duration = settings.spin_seconds * 1000;
            drawing = true;
            winnerNode.hidden = true;

            if (settings.mode === "wheel") {
                const position = [...entries.keys()].indexOf(login);
                const turns = Math.max(3, Math.round(settings.spin_seconds * .8));
                void canvas.offsetWidth;
                canvas.style.transition = `transform ${duration}ms cubic-bezier(.12, .7, .1, 1)`;
                canvas.style.transform = `rotate(${turns * 360 - ((position + .5) * 360) / entries.size}deg)`;
            } else {
                // Names flick past, slower and slower.
                let at = 0;
                for (let step = 0; at < duration - 400; step += 1) {
                    timers.push(window.setTimeout(() => {
                        slot.textContent = list[Math.floor(Math.random() * list.length)][1];
                    }, at));
                    at += 60 + 340 * (at / duration) ** 2;
                }
            }
            timers.push(window.setTimeout(() => finish(login, name), duration + 100));
        };

        const join = (login, name) => {
            if (entries.has(login) || winners.has(login) || entries.size >= settings.max_entries) return;
            entries.set(login, name);
            save();
            render();
        };

        const leave = (login) => {
            // While drawing, the order on the wheel must not change.
            if (!drawing && entries.delete(login)) {
                save();
                render();
            }
        };

        const reset = () => {
            stop();
            entries.clear();
            winners.clear();
            lastWinner = null;
            slot.textContent = "?";
            winnerNode.hidden = true;
            save();
            render();
        };

        const apply = (state) => {
            settings = {...settings, ...state.settings};
            design = {...design, ...state.design};
            overlay.dataset.template = design.template || "glass";
            overlay.dataset.shadow = String(design.shadow_enabled !== false);
            Object.entries({
                "--game-background": design.background_rgba,
                "--game-text": design.text_color,
                "--game-accent": design.accent_color,
                "--game-border": design.border_color,
                "--game-border-width": `${Number(design.border_width) || 0}px`,
                "--game-radius": `${Number(design.corner_radius) || 0}px`,
                "--game-font-size": `${Number(design.font_size) || 24}px`,
            }).forEach(([name, value]) => overlay.style.setProperty(name, value));
            if ("font_family" in state.design) window.NexoraBranding?.apply(overlay, design);
            render();
        };

        if (storageKey) restore();
        apply(initialState);
        return {apply, draw, join, leave, reset, settings: () => settings};
    };

    const overlay = document.querySelector("[data-game-overlay]");
    const initialStateNode = document.getElementById("chat-game-initial-state");
    if (!overlay || !initialStateNode) return;
    const initialState = JSON.parse(initialStateNode.textContent);

    const source = document.querySelector("[data-game-source]");
    if (source) {
        const game = createGame(overlay, initialState, source.dataset.storageKey);
        const isModerator = ({tags}) => tags.mod === "1"
            || (tags.badges || "").split(",").some((badge) => /^(broadcaster|moderator|lead_moderator)\//.test(badge));

        const onMessage = (irc) => {
            const {command, tags, prefix, trailing} = irc;
            if (command === "CLEARCHAT" && trailing) {
                // Timed out or banned viewers leave the game.
                game.leave(trailing.toLowerCase());
                return;
            }
            if (command !== "PRIVMSG") return;
            const settings = game.settings();
            const word = trailing.trim().split(/\s+/)[0].toLowerCase();
            const login = prefix.split("!")[0].toLowerCase();
            const playing = settings.mode !== "commands";
            if (playing && word === settings.join_command) {
                game.join(login, tags["display-name"] || login);
                return;
            }
            if (!isModerator(irc) || !tags.id) return;
            if (playing && word === settings.draw_command) game.draw(tags.id);
            else if (playing && word === settings.reset_command) game.reset();
            else if (settings.commands.includes(word)) {
                fetch(source.dataset.commandUrl, {
                    method: "POST",
                    body: new URLSearchParams({command: word, message_id: tags.id}),
                }).catch(() => {});
            }
        };

        const client = window.NexoraTwitchIrc.createClient({onMessage, onStatus: () => {}});
        client.setChannel(initialState.channel);
        let version = initialState.updated_at;
        window.NexoraPolling?.start({
            url: source.dataset.stateUrl,
            interval: 5000,
            hiddenInterval: 15000,
            onData: (state) => {
                if (state.updated_at === version) return;
                version = state.updated_at;
                game.apply(state);
                client.setChannel(state.channel);
            },
        });
        return;
    }

    const form = document.querySelector("[data-game-form]");
    if (!form) return;
    const game = createGame(overlay, initialState);
    const defaultTitle = initialState.settings.title;

    const updatePreview = () => {
        const value = (name) => form.elements.namedItem(name)?.value || "";
        const checked = (name) => Boolean(form.elements.namedItem(name)?.checked);
        const opacity = Math.min(Math.max(Number(value("background_opacity")) || 0, 0), 100) / 100;
        game.apply({
            settings: {
                mode: value("mode"),
                title: value("title").trim()
                    || defaultTitle.replace(initialState.settings.join_command, value("join_command")),
                spin_seconds: Math.min(Math.max(Number(value("spin_seconds")) || 8, 2), 20),
                remove_winner: false,
            },
            design: {
                template: value("design_template"),
                background_rgba: `rgba(${hexChannels(value("background_color")).join(", ")}, ${opacity})`,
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
    SAMPLE_NAMES.forEach((name) => game.join(name.toLowerCase(), name));
    document.querySelector("[data-game-test]")?.addEventListener("click", () => {
        game.draw(Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte) => byte.toString(16).padStart(2, "0")).join(""));
    });
})();
