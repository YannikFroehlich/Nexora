(() => {
    // Anonymous, read-only Twitch chat: no token is needed to read a public channel.
    const IRC_URL = "wss://irc-ws.chat.twitch.tv:443";

    // IRC message tags escape spaces, semicolons, backslashes and line breaks.
    const TAG_ESCAPES = {s: " ", ":": ";", "\\": "\\", r: "\r", n: "\n"};
    const unescapeTag = (value) => value.replace(/\\(.)/g, (_, char) => TAG_ESCAPES[char] ?? char);

    const parseIrcLine = (line) => {
        let rest = line;
        const tags = {};
        if (rest.startsWith("@")) {
            const end = rest.indexOf(" ");
            rest.slice(1, end).split(";").forEach((pair) => {
                const separator = pair.indexOf("=");
                if (separator === -1) tags[pair] = "";
                else tags[pair.slice(0, separator)] = unescapeTag(pair.slice(separator + 1));
            });
            rest = rest.slice(end + 1);
        }

        let prefix = "";
        if (rest.startsWith(":")) {
            const end = rest.indexOf(" ");
            prefix = rest.slice(1, end);
            rest = rest.slice(end + 1);
        }

        let trailing = "";
        const trailingAt = rest.indexOf(" :");
        if (trailingAt !== -1) {
            trailing = rest.slice(trailingAt + 2);
            rest = rest.slice(0, trailingAt);
        }

        const [command = "", ...params] = rest.split(" ").filter(Boolean);
        return {tags, prefix, command, params, trailing};
    };

    const createTwitchClient = ({onMessage, onStatus}) => {
        let socket = null;
        let channel = null;
        let retries = 0;
        let retryTimer;

        const connect = () => {
            window.clearTimeout(retryTimer);
            if (socket) {
                socket.onclose = null;
                socket.close();
                socket = null;
            }
            if (!channel) {
                onStatus("offline");
                return;
            }

            onStatus("connecting");
            const current = new WebSocket(IRC_URL);
            socket = current;
            current.onopen = () => {
                current.send("CAP REQ :twitch.tv/tags twitch.tv/commands");
                current.send("PASS SCHMOOPIIE");
                current.send(`NICK justinfan${Math.floor(10000 + Math.random() * 80000)}`);
                current.send(`JOIN #${channel}`);
            };
            current.onmessage = (event) => {
                String(event.data).split("\r\n").forEach((line) => {
                    if (!line) return;
                    const message = parseIrcLine(line);
                    if (message.command === "PING") {
                        current.send(`PONG :${message.trailing}`);
                        return;
                    }
                    if (message.command === "RECONNECT") {
                        current.close();
                        return;
                    }
                    if (message.command === "ROOMSTATE") {
                        retries = 0;
                        onStatus("live");
                    }
                    onMessage(message);
                });
            };
            current.onclose = () => {
                if (socket !== current) return;
                socket = null;
                onStatus("connecting");
                retryTimer = window.setTimeout(connect, Math.min(1000 * 2 ** retries, 30000));
                retries += 1;
            };
        };

        return {
            setChannel(nextChannel) {
                if (nextChannel === channel) return;
                channel = nextChannel;
                retries = 0;
                connect();
            },
        };
    };

    window.NexoraTwitchIrc = {createClient: createTwitchClient};
})();
