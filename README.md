<p align="center">
  <img src="app/static/imgs/icons/nexora_mark.svg" alt="Nexora logo" width="120">
</p>

<h1 align="center">Nexora</h1>

<p align="center">
  <strong>Build it. Style it. Stream it.</strong><br>
  A Django platform for creating, customizing, and managing browser overlays for OBS.
</p>

<p align="center">
  <img alt="Version" src="https://img.shields.io/badge/version-1.5.0-7c3aed?style=for-the-badge">
  <img alt="Python" src="https://img.shields.io/badge/Python-3.12%2B-3776AB?style=for-the-badge&logo=python&logoColor=white">
  <img alt="Django" src="https://img.shields.io/badge/Django-6.1.3-092E20?style=for-the-badge&logo=django&logoColor=white">
  <img alt="OBS" src="https://img.shields.io/badge/OBS-Browser_Source-302E31?style=for-the-badge&logo=obsstudio&logoColor=white">
</p>

---

## ✨ What is Nexora?

**Nexora** turns configurable web components into stream-ready overlays. Design an overlay in the browser, copy its generated URL, and add it to OBS as a **browser source**.

Content and design changes are managed directly in Nexora. The browser-source URL in your OBS scene remains unchanged.

> **One platform. One link. Your stream design.**

## 🚀 Features

### 🎵 Spotify overlay

Create a freely positioned now-playing overlay for your Spotify playback.

- Drag-and-drop visual editor
- Configurable canvas dimensions
- Custom colors, opacity, borders, and corner radii
- Freely combinable elements:
  - Artwork
  - Track title
  - Artist
  - Album
  - Progress bar
  - Elapsed time
  - Total duration
  - Playback status
- Spotify connection through OAuth
- One shared Spotify connection per account
- Encrypted access and refresh tokens
- Shared short-lived playback cache across Spotify overlays
- Public OBS browser-source URL
- Live playback updates

### 🏆 Win Challenge overlay

Manage challenges for one or more games and display their progress live on stream.

- Custom challenge titles
- Up to **20 games** per challenge
- Separate current wins and target wins for each game
- Direct win increment and decrement controls
- Rename and delete games
- Automatic total-win calculation
- Per-game progress indicators
- Automatic pagination for larger game lists
- Three design presets:
  - Minimal
  - Glass
  - Neon
- Configurable colors, spacing, font sizes, borders, and shadows
- Flexible overlay width and optional fixed height
- Public browser-source URL with live updates

### 🎯 Score HUD overlay

Track and display live scores for two or more players or teams during a stream.

- Drag-and-drop visual editor
- Two to eight participants per HUD
- Broadcast duel and broadcast list layout presets plus a freely arranged custom canvas
- Per-participant name, accent color, and optional image
- One-click score increment and decrement per participant, with optional negative scores
- Reset a single participant or the whole scoreboard at once
- Configurable canvas size, background, opacity, border, and corner radius
- Public browser-source URL with live updates
- Duplicate and JSON import/export support

### ⏱️ Stream Timer overlay

Create a persistent countdown or stopwatch and control it live without replacing the OBS browser source.

- Countdown and stopwatch modes
- Start, pause, and reset controls
- Server-persisted runtime that survives browser reloads
- Hours, minutes, and seconds configuration
- Optional label and progress bar
- Add or remove minutes live, in the editor or from a Stream Deck
- Subathon mode: Twitch subs, gifted subs and bits extend a running countdown
- End text plus pulse or confetti effect when the countdown reaches zero
- Three design presets:
  - Minimal
  - Glass
  - Neon
- Configurable colors, opacity, borders, sizes, and shadows
- Public OBS browser-source URL with smooth local time updates
- Duplicate and JSON import/export support

### 💜 Twitch Goal overlay

Show one live Twitch milestone per overlay and celebrate it automatically when it is reached.

- Follower goals through `moderator:read:followers`
- Active subscription or subscription-point goals through `channel:read:subscriptions`
- Absolute totals and resettable campaign growth goals
- One encrypted Twitch OAuth connection shared by all overlays of an account
- Four responsive presets plus a freely arranged custom canvas
- Drag, resize, layer, show and hide title, channel, avatar, values, bar/ring, logo and icon
- Confetti, fireworks, neon burst, bounce/pulse and particle-rain celebrations
- Built-in, royalty-free Web Audio chime, fanfare, arcade-win and sparkle sounds
- Shared 15-second metric cache while public OBS sources poll Nexora every two seconds
- Last-known-good display during temporary Twitch failures
- Public browser-source URL with proportional scaling at any viewport size

### 💬 Twitch Chat overlay

Show your Twitch chat on stream, including the emotes your community actually uses.

- Reads the public chat anonymously over Twitch IRC, so no Twitch login or token is needed
- Native Twitch emotes plus 7TV (including zero-width emotes), BetterTTV and FrankerFaceZ, each switchable
- Global and channel badges (subscriber months, moderator, VIP, …)
- Messages deleted, timed out or cleared by moderators disappear from the overlay too
- Optional sub, resub, gift, raid and announcement highlights
- Hide bots and other users by name, and hide `!commands`
- Maximum message count and optional auto-hide after a set number of seconds
- Minimal, glass and neon designs; one-line or stacked layout; newest message at the top or bottom
- Slide, fade or no entry animation (respects reduced motion)
- Colors, opacity, border, corner radius, text and emote size, spacing, text shadow, Twitch or fixed name colors
- Live editor preview with sample messages and the real chat of the configured channel

### 🔔 Twitch Alert overlay

Play follow, subscription, gift, cheer and raid alerts as they happen on your channel.

- Delivered by Twitch EventSub webhooks with HMAC-verified signatures
- Uses the same encrypted Twitch connection as the goal overlays
- Each alert type switchable, with minimum bits and minimum raid viewers
- Custom alert texts with `{name}` and `{amount}` placeholders, optional user message
- Minimal, glass and neon designs with pop, slide or fade animation
- Built-in alert sounds with adjustable volume and alert duration
- Own sound (MP3, OGG, WAV) and own image or GIF for each alert type, with a preview in the editor
- Test alerts in the editor, so the design can be tried without a live event

### 🏅 Latest Events overlay

Show who followed, subscribed, cheered or raided last.

- Latest follower, sub, gifted subs, cheer and raid, each switchable with its own label
- Side by side, as a list, or one after another
- Uses the same EventSub webhooks as the alerts; the newest event of each type stays after the 24-hour cleanup, without its message

### 🎡 Chat Games overlay

Let viewers join a wheel of fortune or a raffle in chat, and let moderators control overlays with commands.

- Viewers join with `!join`; you or a moderator draw with `!draw` and start over with `!reset` (all commands can be changed)
- Up to six own commands such as `!win` or `!death` that count wins and scores, control timers or switch scenes
- Reads the chat anonymously in OBS; the names of the entrants stay in OBS
- The OBS link can run the configured commands, so keep it private and renew it if it leaks

### 🛡️ Moderator access

Let moderators control chosen score, timer, scene and Win Challenge overlays without an account.

- One link per person or group, with exactly the overlays you pick
- Works on phones and shows the live state
- Revoke a link at any time; it stops working immediately

### 🎬 Stream Scenes overlay

A full-screen 1920 × 1080 scene for the start, breaks, and end of a stream.

- Starting soon, Be right back and Stream ending scenes in one overlay
- Separate headline and message per scene
- Optional countdown for the starting and break scenes, restarted on every switch
- Minimal, glass and neon designs with configurable colors, sizes, border and shadow
- Switch scenes live from the editor or a remote-control URL

### 🌍 Platform

- German and English user interface
- Responsive glass-style design
- Light and dark themes
- User accounts with private overlay libraries
- Optional central sign-in through Keycloak (OpenID Connect), including back-channel logout
- Owner-based access control for all management pages and actions
- Public OBS overlay URLs protected by hard-to-guess UUID tokens
- Regeneratable public OBS URLs for immediate revocation
- Conditional state requests with overlap prevention and error backoff
- Remote-control URLs for Score HUD, Stream Timer, Stream Scenes and Win Challenge actions,
  e.g. for a Stream Deck
- Duplicate and JSON import/export for every overlay type
- Template gallery: save an overlay's branding and style as a preset and apply it to any type
- Automatic version history with the 30 most recent distinct states and one-click restore
- Built-in font presets including Arial, Verdana, Georgia, Times New Roman, and Courier New
- Reusable custom fonts, logos, and background images across all overlay types
- Validated image uploads (PNG, JPEG, GIF, WebP up to 5 MB), font uploads (WOFF, WOFF2, TTF, OTF up to 3 MB) and sound uploads (MP3, OGG, WAV up to 5 MB)
- Automatic adoption of existing ownerless overlays by the first registered account
- SQLite database for local development
- Version display based on the `VERSION` file

## 🧭 How it works

```text
Create an account
      ↓
Create an overlay
      ↓
Customize its design and content
      ↓
Copy the browser-source URL
      ↓
Add the URL to OBS
      ↓
Update values in Nexora whenever needed
```

Management pages require an authenticated account. Public UUID-based overlay URLs remain accessible to OBS without a login.

## 🛠️ Local installation

### Requirements

- Python 3.12 or newer
- `pip`
- Git when cloning the repository
- A Spotify Developer app when using the Spotify overlay
- A Twitch Developer application when using Twitch Goal or Twitch Alert overlays
- A Keycloak realm only when using central sign-in

### 1. Prepare the project

```bash
git clone <YOUR-REPOSITORY-URL>
cd Nexora
```

You can also download and extract the project as a ZIP archive.

### 2. Create a virtual environment

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

**Linux / macOS**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure environment variables

Copy the example environment file:

**Windows PowerShell**

```powershell
Copy-Item .env.example .env
```

**Linux / macOS**

```bash
cp .env.example .env
```

Update the values in `.env`:

```env
DJANGO_SECRET_KEY=replace-with-a-long-random-secret
DJANGO_DEBUG=true
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=http://127.0.0.1:8000
SQLITE_PATH=
DJANGO_MEDIA_ROOT=

SPOTIFY_CLIENT_ID=your-spotify-client-id
SPOTIFY_CLIENT_SECRET=your-spotify-client-secret
SPOTIFY_REDIRECT_URI=http://127.0.0.1:8000/spotify/callback/
SPOTIFY_TOKEN_ENCRYPTION_KEY=
SPOTIFY_PLAYBACK_CACHE_SECONDS=8

NEXORA_OAUTH_TOKEN_ENCRYPTION_KEY=
TWITCH_CLIENT_ID=your-twitch-client-id
TWITCH_CLIENT_SECRET=your-twitch-client-secret
TWITCH_REDIRECT_URI=http://localhost:8000/goals/twitch/callback/
TWITCH_METRIC_CACHE_SECONDS=15
```

> `.env` contains sensitive credentials and must never be committed to Git.
>
> `.env.example` is prepared for the Docker server. For local development, use
> the values above: `DJANGO_DEBUG=true` and an empty `SQLITE_PATH` keep using the
> local `db.sqlite3`.

### 5. Prepare the database

```bash
python manage.py migrate
```

You can optionally create an administrator account for the Django admin:

```bash
python manage.py createsuperuser
```

### 6. Start the development server

```bash
python manage.py runserver
```

Nexora is now available at:

```text
http://127.0.0.1:8000/
```

Create a regular Nexora account at:

```text
http://127.0.0.1:8000/accounts/signup/
```

The first registered account automatically becomes the owner of existing overlays that do not yet have an owner.

## 🎧 Spotify setup

1. Create an app in the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard).
2. Open the Spotify app settings.
3. Add this exact redirect URI:

```text
http://127.0.0.1:8000/spotify/callback/
```

4. Add the Spotify `Client ID` and `Client Secret` to `.env`.
5. Restart the Django server.
6. Open a Spotify overlay in Nexora and select **Connect with Spotify**.

For a production domain, `SPOTIFY_REDIRECT_URI` must use the same public HTTPS URL in both `.env` and the Spotify Developer Dashboard.

Spotify tokens are encrypted before they are stored. If
`SPOTIFY_TOKEN_ENCRYPTION_KEY` is empty, Nexora derives a stable key from
`DJANGO_SECRET_KEY`. For production, set a dedicated Fernet key before applying
migration `0011` for the first time, then keep it stable across deployments.
Changing either the configured encryption key or its `DJANGO_SECRET_KEY`
fallback afterwards makes existing Spotify tokens unreadable and requires users
to reconnect Spotify:

```bash
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

`NEXORA_OAUTH_TOKEN_ENCRYPTION_KEY` is the preferred shared key for new
installations. It falls back to `SPOTIFY_TOKEN_ENCRYPTION_KEY` for existing
deployments. If both variables are set, they must contain the same value so
stored Spotify tokens remain readable.

## 💜 Twitch setup

1. Create an application in the [Twitch Developer Console](https://dev.twitch.tv/console/apps).
2. Add `http://localhost:8000/goals/twitch/callback/` as an OAuth redirect URL.
3. Put the Client ID, Client Secret and exact redirect URL into `.env`.
4. Restart Nexora, create a Twitch Goal and select **Connect Twitch**.

Nexora asks only for the scope required by the selected metric and extends an
existing authorization when another goal needs an additional scope. In
production, run the required token validation once per hour, for example from
cron or a scheduler:

```bash
python manage.py validate_twitch_tokens
```

The editor also validates actively used connections at least hourly. Revoked or
invalid credentials are marked for reconnection; public overlays never expose
tokens, scopes or internal Twitch errors.

Twitch Alert and Latest Events overlays and the subathon timer additionally need the `bits:read` scope for cheers and a
public HTTPS address: Twitch only delivers EventSub webhooks to
`https://<your-host>/twitch/eventsub/`, derived from the origin of
`TWITCH_REDIRECT_URI`. Locally, use the test alerts in the editor instead.

## 🔑 Keycloak sign-in (optional)

Nexora can sign users in through a Keycloak realm with the OpenID Connect code
flow (PKCE). It is enabled as soon as issuer, client ID and client secret are set:

```env
OIDC_ISSUER=https://keycloak.example/realms/your-realm
OIDC_CLIENT_ID=nexora
OIDC_CLIENT_SECRET=your-client-secret
OIDC_REQUIRED_GROUP=
OIDC_ONLY=false
```

1. Create a confidential client in Keycloak with the redirect URI
   `https://<your-host>/accounts/oidc/callback/`.
2. Set **Backchannel logout URL** to `https://<your-host>/accounts/oidc/backchannel-logout/`
   and enable **Backchannel logout session required**, so signing out of Keycloak
   anywhere also ends the Nexora session.
3. Add a `groups` claim to the ID token if group rules should apply: members of
   `admins` become Nexora staff, and `OIDC_REQUIRED_GROUP` limits sign-in to one group.

Users are matched by their Keycloak subject, linked once to an existing account
by verified email, and created otherwise. With `OIDC_ONLY=true` Keycloak is the
only login: sign-up and password reset are off, and the password form stays
available to staff as a break-glass login.

## 📧 Email setup (password reset)

Nexora sends password reset links by email. For local development, no
configuration is required: `DJANGO_EMAIL_BACKEND` defaults to Django's console
backend while `DJANGO_DEBUG=true`, so reset emails are printed to the
`runserver` console instead of being sent.

For production, configure an SMTP provider in `.env`:

```env
DJANGO_EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend
DJANGO_EMAIL_HOST=smtp.example.com
DJANGO_EMAIL_PORT=587
DJANGO_EMAIL_HOST_USER=your-smtp-username
DJANGO_EMAIL_HOST_PASSWORD=your-smtp-password
DJANGO_EMAIL_USE_TLS=true
DJANGO_EMAIL_USE_SSL=false
DJANGO_DEFAULT_FROM_EMAIL=Nexora <noreply@your-domain.example>
```

`DJANGO_EMAIL_USE_TLS` and `DJANGO_EMAIL_USE_SSL` must not both be `true`. A
user only receives a reset email if an email address was added under
**Account settings**; requesting a reset for an unknown or missing address
shows the same confirmation message so existing accounts cannot be discovered
through the form.

## 🛡️ Rate limiting

Sign-in, account creation, and password reset requests are throttled per
client IP address using Django's cache framework, with no extra service
required:

```env
DJANGO_LOGIN_RATE_LIMIT_ATTEMPTS=10
DJANGO_LOGIN_RATE_LIMIT_WINDOW_SECONDS=300
DJANGO_SIGNUP_RATE_LIMIT_ATTEMPTS=10
DJANGO_SIGNUP_RATE_LIMIT_WINDOW_SECONDS=300
DJANGO_PASSWORD_RESET_RATE_LIMIT_ATTEMPTS=5
DJANGO_PASSWORD_RESET_RATE_LIMIT_WINDOW_SECONDS=300
```

Set an `_ATTEMPTS` value to `0` to disable that limit. Once the limit is hit,
login and signup show a generic form error and password reset silently
redirects to the same "check your email" page as a real request, so none of
the three endpoints reveals that it is throttled. The counters live in
Django's default in-process cache (`LocMemCache`), so the Docker deployment runs
Gunicorn with one worker process and 8 threads. More worker processes would each
count on their own; add a shared cache before raising `--workers`. IPv6 visitors
are counted per /64 network.

## 🎥 Add an overlay to OBS

1. Create or open an overlay in Nexora.
2. Copy its browser-source URL.
3. Open your OBS scene.
4. Select `+` in the **Sources** panel.
5. Choose **Browser**.
6. Paste the Nexora URL into the **URL** field.
7. Apply the recommended width and height shown in Nexora.
8. Optionally enable **Refresh browser when scene becomes active**.

Future changes made in Nexora are picked up by the overlay without recreating the source in OBS.

Each editor also keeps a server-side history of saved states. Restoring an older
state first preserves the current state, so the operation remains reversible.
Uploaded branding files belong to the signed-in account and are selected through
random token URLs that work in OBS without exposing the media directory itself.

## 📁 Project structure

```text
Nexora/
├── app/
│   ├── management/          # Custom manage.py commands (e.g. validate_twitch_tokens)
│   ├── migrations/          # Database migrations
│   ├── static/              # CSS, JavaScript, images, and icons
│   ├── templates/           # Pages, editors, authentication, and overlays
│   ├── forms.py             # Forms and input validation
│   ├── models.py            # Overlay, OAuth connection, and runtime models
│   ├── oidc.py              # Keycloak sign-in (OpenID Connect code flow)
│   ├── oidc_backchannel.py  # Keycloak back-channel logout token verification
│   ├── overlay_presets.py   # Template gallery: cross-type style presets
│   ├── overlay_transfer.py  # JSON export/import and duplication
│   ├── overlay_versions.py  # Version snapshots, retention, and restore logic
│   ├── spotify_api.py       # Spotify OAuth and playback API client
│   ├── twitch_api.py        # Twitch OAuth, Helix cache, goal state, and EventSub
│   ├── upload_validators.py # Image and font upload validation
│   ├── urls.py              # Application routes
│   ├── views/               # Feature-oriented HTTP views
│   │   ├── account.py       # Account settings and deletion
│   │   ├── chat.py          # Twitch Chat editor and public overlay views
│   │   ├── chat_game.py     # Wheel, raffle, and chat command endpoint
│   │   ├── common.py        # Shared OBS, ETag, export, and response helpers
│   │   ├── dashboard.py     # Shared overlay dashboard and imports
│   │   ├── moderators.py    # Moderator links and their control page
│   │   ├── oidc.py          # Keycloak login, callback, and logout views
│   │   ├── pages.py         # Public pages and authentication
│   │   ├── presets.py       # Template gallery views
│   │   ├── recent_events.py # Latest Events editor and public views
│   │   ├── scene.py         # Stream Scenes editor, control, and public views
│   │   ├── score.py         # Score HUD management and overlay views
│   │   ├── spotify.py       # Spotify management and public overlay views
│   │   ├── timer.py         # Timer management and public overlay views
│   │   ├── twitch_alert.py  # Twitch Alert editor, EventSub callback, and public views
│   │   ├── twitch_goal.py   # Twitch Goal editor and public views
│   │   ├── twitch_oauth.py  # Shared Twitch OAuth connect and disconnect
│   │   └── winchallenge.py  # Win Challenge management and overlay views
│   └── e2e_tests.py         # Playwright editor and OBS browser tests
├── locale/                  # German and English translations
├── nexora/                  # Django project configuration
├── compose.yml              # Docker Compose service
├── Dockerfile               # Production container image
├── docker-entrypoint.sh     # Migrations and static collection on startup
├── .env.example             # Environment variable template
├── manage.py
├── .github/                 # CI workflow and Dependabot configuration
├── LICENSE                  # MIT license
├── pyproject.toml           # Ruff and Coverage configuration
├── requirements.txt         # Runtime dependencies
├── requirements-dev.txt     # Development and test dependencies
└── VERSION
```

## 🔗 Important routes

| Area | Route | Access |
|---|---|---|
| Home | `/` | Public |
| About | `/about/` | Public |
| Sign in | `/accounts/login/` | Public |
| Create account | `/accounts/signup/` | Public |
| Keycloak sign-in | `/accounts/oidc/login/` | Public |
| Overlay dashboard | `/overlays/` | Authenticated |
| Template gallery | `/presets/` | Authenticated |
| Spotify overlays | `/spotify/` | Authenticated |
| New Spotify overlay | `/spotify/new/` | Authenticated |
| Twitch Goal overlays | `/goals/` | Authenticated |
| New Twitch Goal | `/goals/new/` | Authenticated |
| Score HUDs | `/scores/` | Authenticated |
| New Score HUD | `/scores/new/` | Authenticated |
| Stream timers | `/timers/` | Authenticated |
| New stream timer | `/timers/new/` | Authenticated |
| Win Challenges | `/winchallenges/` | Authenticated |
| New Win Challenge | `/winchallenges/new/` | Authenticated |
| Chat overlays | `/chats/` | Authenticated |
| New chat overlay | `/chats/new/` | Authenticated |
| Twitch Alert overlays | `/alerts/` | Authenticated |
| New Twitch Alert overlay | `/alerts/new/` | Authenticated |
| Stream Scenes | `/scenes/` | Authenticated |
| New Stream Scenes overlay | `/scenes/new/` | Authenticated |
| Twitch EventSub callback | `/twitch/eventsub/` | Twitch (signed) |
| Django admin | `/admin/` | Staff |

Public OBS routes and remote-control URLs are generated individually for each
overlay and use UUID tokens.

## 🌐 Update translations

Extract translatable strings after changing Python or template text:

```bash
python manage.py makemessages -l de
python manage.py makemessages -l en
```

Edit the generated `django.po` files and compile them:

```bash
python manage.py compilemessages
```

## ✅ Quality checks

Install the development dependencies once:

```bash
pip install -r requirements-dev.txt
```

Run formatting, linting, unit tests, and the 80% branch-coverage gate:

```bash
ruff format .
ruff check .
coverage run manage.py test
coverage report
```

Run the Chromium editor and OBS browser-source tests separately:

```bash
python -m playwright install chromium
python manage.py test app.e2e_tests
```

Audit the pinned runtime dependencies:

```bash
pip-audit --requirement requirements.txt
```

GitHub Actions runs Ruff, coverage, migration checks, `collectstatic`, the
dependency audit, Playwright, and a complete Docker image build for every pull
request and every push to `main`. Dependabot checks Python, Actions, and Docker
dependencies weekly.

## ✅ Project checks

Run the Django system check:

```bash
python manage.py check
```

Run the automated test suite:

```bash
python manage.py test
```

Check for missing model migrations:

```bash
python manage.py makemigrations --check --dry-run
```

## Docker-Bereitstellung im Heimnetz

Die Docker-Konfiguration startet Nexora mit Gunicorn, stellt statische Dateien
über WhiteNoise bereit und speichert SQLite dauerhaft unter
`~/services/nexora/data/db.sqlite3`. Auf dem Linux-Server werden Docker Engine,
das Compose-Plugin und Git benötigt.

Der Code liegt als Git-Klon in `src/`. Compose-Datei, `.env`, Daten und
Update-Skript liegen daneben, damit ein Update sie nie überschreibt:

```text
~/services/nexora/
├── compose.yaml   # baut ./src, bindet ./data ein
├── .env           # Serverwerte, nicht im Repository
├── backup.sh      # vom systemd-Timer jede Nacht ausgeführt
├── backups/       # die 14 neuesten Backup-Archive
├── data/          # SQLite-Datenbank und hochgeladene Dateien
├── src/           # Git-Klon dieses Repositorys, nicht von Hand ändern
└── update.sh      # vom systemd-Timer alle 5 Minuten ausgeführt
```

### Erstinstallation

Mit `BENUTZERNAME` ist der Linux-Benutzer auf dem Server gemeint:

```bash
ssh BENUTZERNAME@192.168.178.175

mkdir -p ~/services/nexora/data
cd ~/services/nexora
git clone https://github.com/YannikFroehlich/Nexora.git src

cp src/.env.example .env
nano .env
```

Lege daneben `compose.yaml` an:

```yaml
services:
  web:
    build: ./src
    container_name: nexora
    restart: unless-stopped
    env_file: .env
    ports:
      - "0.0.0.0:8001:8000"
    volumes:
      - ./data:/app/data
```

Starte anschließend den Container:

```bash
docker compose up -d --build
docker compose ps
docker compose logs -f web
```

Ersetze in `.env` insbesondere den Beispielwert von `DJANGO_SECRET_KEY`. Einen
sicheren Wert kannst du ohne eine systemweite Django-Installation mit Python
erzeugen:

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(64))"
```

Falls auf dem Server noch kein Python 3 installiert ist, funktioniert alternativ
das offizielle Python-Image:

```bash
docker run --rm python:3.15-slim python -c "import secrets; print(secrets.token_urlsafe(64))"
```

Die wesentlichen Serverwerte in `.env` sind:

```env
DJANGO_DEBUG=false
DJANGO_ALLOWED_HOSTS=192.168.178.175,localhost,127.0.0.1
DJANGO_CSRF_TRUSTED_ORIGINS=http://192.168.178.175:8001
SQLITE_PATH=/app/data/db.sqlite3
DJANGO_MEDIA_ROOT=/app/data/media

DJANGO_SECURE_SSL_REDIRECT=false
DJANGO_SESSION_COOKIE_SECURE=false
DJANGO_CSRF_COOKIE_SECURE=false
DJANGO_SECURE_HSTS_SECONDS=0

SPOTIFY_REDIRECT_URI=
SPOTIFY_TOKEN_ENCRYPTION_KEY=
SPOTIFY_PLAYBACK_CACHE_SECONDS=8
```

Der Container läuft als Benutzer mit UID/GID `1000`. Bei einem abweichenden
Server-Benutzer und einem Berechtigungsfehler kann der Datenordner einmalig
angepasst werden:

```bash
sudo chown -R 1000:1000 ~/services/nexora/data
```

Nexora ist anschließend unter
`http://192.168.178.175:8001` erreichbar.

### Betrieb und Administration

```bash
cd ~/services/nexora

docker compose ps
docker compose logs -f web
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py check
docker compose restart
docker compose down
```

`docker compose down` entfernt den Container und das Netzwerk, aber nicht die
per Bind-Mount gespeicherte Datenbank und Branding-Dateien im lokalen
`data`-Ordner.

### Automatische Updates

`~/services/nexora/update.sh` holt `origin/main` (oder den Branch aus
`NEXORA_BRANCH`) und baut den Container nur neu, wenn sich der Branch seit dem
letzten erfolgreichen Deploy bewegt hat. Dessen Commit steht in `.deployed`. Scheitert
ein Build, versucht es der nächste Lauf erneut. Die Sperrdatei `.deploy.lock` teilt es mit dem nächtlichen
Datenabgleich der Dev-Instanz:

```sh
#!/bin/sh
# Pull origin/$NEXORA_BRANCH (default main) and rebuild only when it moved since the last
# successful deploy (.deployed). A failed build is retried by the next run.
# Run by nexora-update.timer (prod) and nexora-dev-update.timer (dev, NEXORA_BRANCH=develop).
set -e
cd "$(dirname "$0")"
BRANCH="${NEXORA_BRANCH:-main}"
exec 9>.deploy.lock
flock 9
git -C src fetch -q origin "$BRANCH"
COMMIT="$(git -C src rev-parse "origin/$BRANCH")"
[ "$(cat .deployed 2>/dev/null)" = "$COMMIT" ] && exit 0
git -C src merge --ff-only -q "origin/$BRANCH"
echo "Updating to $(git -C src log -1 --format="%h %s")"
docker compose up -d --build
echo "$COMMIT" > .deployed
docker image prune -f
```

Ein systemd-Timer führt das Skript zwei Minuten nach dem Booten und danach alle
fünf Minuten aus. `/etc/systemd/system/nexora-update.service`:

```ini
[Unit]
Description=Update Nexora from origin/main
After=network-online.target docker.service
Wants=network-online.target

[Service]
Type=oneshot
User=BENUTZERNAME
ExecStart=/home/BENUTZERNAME/services/nexora/update.sh
```

`/etc/systemd/system/nexora-update.timer`:

```ini
[Unit]
Description=Check Nexora main every 5 minutes

[Timer]
OnBootSec=2min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
```

```bash
chmod +x ~/services/nexora/update.sh
sudo systemctl daemon-reload
sudo systemctl enable --now nexora-update.timer
```

Ein Merge nach `main` ist damit nach spätestens etwa fünf Minuten live.
Migrationen und `collectstatic --noinput` laufen bei jedem neu gestarteten
Container automatisch vor Gunicorn. Da das Skript nur per Fast-Forward
aktualisiert, schlägt es fehl, sobald in `src/` lokal etwas geändert wurde.

```bash
systemctl list-timers nexora-update.timer
journalctl -u nexora-update.service -n 50

# Update sofort einspielen, ohne auf den Timer zu warten
~/services/nexora/update.sh
```

### Dev-Instanz (`develop`)

Seit 27. November 2026 läuft neben der Produktion eine Dev-Instanz unter
`https://nexora-dev.yfserver.de` (hinter Cloudflare Access, nur freigegebene E-Mail-Adressen).
Ablauf: Feature-Branch → Pull Request auf `develop` → auf der Dev-Instanz prüfen → Pull
Request `develop` → `main`.

- Verzeichnis `~/services/nexora-dev/` mit eigenem `src/` (Branch `develop`), `data/`, `.env`
  und `compose.yaml` (Container `nexora-dev`, nur `127.0.0.1:8002`). Die Route
  `nexora-dev.yfserver.de` → `http://localhost:8002` liegt im Tunnel `lunora-yfsrv1`.
- `.env` stammt aus der produktiven, mit eigenem `DJANGO_SECRET_KEY`, eigenem
  `NEXORA_OAUTH_TOKEN_ENCRYPTION_KEY`, Dev-Hostname, Dev-Redirect-URIs für Spotify und Twitch,
  Console-Mail-Backend und `NEXORA_TITLE_SUFFIX=-dev`. Damit Spotify/Twitch auf Dev
  verbunden werden können, müssen die Dev-Redirect-URIs in den jeweiligen Entwicklerkonsolen
  eingetragen sein.
- `nexora-dev-update.timer` (alle zwei Minuten) startet dasselbe `update.sh` mit
  `Environment=NEXORA_BRANCH=develop`.
- `nexora-dev-refresh.timer` startet täglich um 03:00 (Europe/Berlin)
  `~/services/nexora-dev/refresh.sh`: Dev-Container anhalten, die produktive SQLite-Datenbank
  per SQLite-Backup-API nur lesend kopieren, `data/media/` per `rsync --delete` spiegeln, die
  kopierten Spotify- und Twitch-Tokens leeren (Dev darf nie mit den Konten der Nutzer
  arbeiten) und den Container wieder starten. Das Skript bricht ab, solange die Dev-`.env`
  nicht das Console-Mail-Backend setzt. Änderungen auf Dev gehen beim nächsten Abgleich
  verloren; die Produktion wird nur gelesen.

### Twitch-Tokens stündlich prüfen

`validate_twitch_tokens` muss in Produktion einmal pro Stunde laufen. Ein
zweiter systemd-Timer führt den Befehl im laufenden Container aus.
`/etc/systemd/system/nexora-twitch-tokens.service`:

```ini
[Unit]
Description=Validate Nexora Twitch tokens
After=docker.service

[Service]
Type=oneshot
User=BENUTZERNAME
WorkingDirectory=/home/BENUTZERNAME/services/nexora
ExecStart=/usr/bin/docker compose exec -T web python manage.py validate_twitch_tokens
```

`/etc/systemd/system/nexora-twitch-tokens.timer`:

```ini
[Unit]
Description=Validate Nexora Twitch tokens every hour

[Timer]
OnBootSec=5min
OnUnitActiveSec=1h

[Install]
WantedBy=timers.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now nexora-twitch-tokens.timer

systemctl list-timers nexora-twitch-tokens.timer
journalctl -u nexora-twitch-tokens.service -n 50
```

Ist der Container gerade gestoppt, etwa während eines Updates, schlägt dieser
Lauf fehl. Der nächste stündliche Lauf holt die Prüfung nach.

### Automatische Backups

`~/services/nexora/backup.sh` sichert jede Nacht die SQLite-Datenbank und die
hochgeladenen Dateien nach `~/services/nexora/backups/` und behält die 14
neuesten Archive. Die Datenbank wird über die Backup-API von SQLite im laufenden
Container kopiert, der Container muss dafür also nicht gestoppt werden:

```sh
#!/bin/sh
# Nightly Nexora backup: online SQLite copy plus uploads, keeps the 14 newest.
# Run by nexora-backup.timer. Needs the web container to be running.
set -e
cd "$(dirname "$0")"
mkdir -p backups
docker compose exec -T web python -c "import sqlite3; d = sqlite3.connect('/app/data/backup.sqlite3'); sqlite3.connect('/app/data/db.sqlite3').backup(d); d.close()"
tar -czf "backups/nexora-$(date +%Y%m%d-%H%M%S).tar.gz" \
    --exclude=./db.sqlite3 --exclude=./db.sqlite3-wal --exclude=./db.sqlite3-shm -C data .
rm -f data/backup.sqlite3
ls -1t backups/nexora-*.tar.gz | tail -n +15 | xargs -r rm -f
```

`/etc/systemd/system/nexora-backup.service`:

```ini
[Unit]
Description=Back up Nexora SQLite database and uploads
After=docker.service

[Service]
Type=oneshot
User=BENUTZERNAME
ExecStart=/home/BENUTZERNAME/services/nexora/backup.sh
Nice=10
```

`/etc/systemd/system/nexora-backup.timer`:

```ini
[Unit]
Description=Back up Nexora every night

[Timer]
OnCalendar=*-*-* 03:00:00 Europe/Berlin
Persistent=true
RandomizedDelaySec=10m

[Install]
WantedBy=timers.target
```

```bash
chmod +x ~/services/nexora/backup.sh
sudo systemctl daemon-reload
sudo systemctl enable --now nexora-backup.timer

# Backup sofort erstellen, ohne auf den Timer zu warten
sudo systemctl start nexora-backup.service
journalctl -u nexora-backup.service -n 50
```

Ein Archiv enthält die Datenbank als `backup.sqlite3` sowie den Ordner `media/`.
Wiederherstellen, mit gestopptem Update-Timer, damit er den Container nicht
zwischendurch startet:

```bash
cd ~/services/nexora
sudo systemctl stop nexora-update.timer
docker compose stop web
mkdir -p /tmp/nexora-restore
tar -xzf backups/nexora-DATUM.tar.gz -C /tmp/nexora-restore
cp /tmp/nexora-restore/backup.sqlite3 data/db.sqlite3
rm -f data/db.sqlite3-wal data/db.sqlite3-shm
cp -a /tmp/nexora-restore/media/. data/media/
rm -rf /tmp/nexora-restore
docker compose start web
sudo systemctl start nexora-update.timer
```

Die Archive liegen nur auf diesem Server. Bewahre zusätzliche Kopien außerhalb
davon auf.

### Bestehende lokale Datenbank auf den Server kopieren

Stoppe zuerst auf dem Server den Container, damit während des Austauschs keine
Schreibzugriffe stattfinden:

```bash
ssh BENUTZERNAME@192.168.178.175
sudo systemctl stop nexora-update.timer
cd ~/services/nexora
docker compose stop web
```

Kopiere danach auf deinem lokalen Windows-Rechner in PowerShell die vorhandene
Datenbank an das persistente Ziel:

```powershell
scp .\db.sqlite3 BENUTZERNAME@192.168.178.175:~/services/nexora/data/db.sqlite3
```

Starte den Container anschließend auf dem Server wieder. Der Entrypoint wendet
noch fehlende Migrationen an:

```bash
cd ~/services/nexora
docker compose start web
docker compose logs --tail=100 web
sudo systemctl start nexora-update.timer
```

Eine vorhandene Serverdatenbank sollte vor dem Überschreiben wie oben beschrieben
gesichert werden. Die lokale `db.sqlite3` wird durch `.dockerignore` ausdrücklich
nicht in das Image kopiert.

### Spotify konfigurieren

Aus Sicht von Nexora liegt der Callback beim aktuellen Zugriff im Heimnetz unter:

```text
http://192.168.178.175:8001/spotify/callback/
```

Spotify akzeptiert HTTP-Redirects jedoch nur für Loopback-Adressen wie
`127.0.0.1`, nicht für eine private LAN-IP. Für dauerhaftes Spotify OAuth benötigt
die Server-Bereitstellung deshalb eine HTTPS-Domain vor einem Reverse Proxy. Die
HTTPS-Callback-URI muss dann in `.env` und im Spotify Developer Dashboard exakt
identisch eingetragen werden.

Bis dahin lässt sich Spotify über einen einmaligen SSH-Tunnel verbinden. Trage dazu
in der Server-`.env` und im Spotify Developer Dashboard dieselbe Loopback-URI ein.
Port `8001` kollidiert nicht mit einem lokalen Entwicklungsserver auf `8000`; im
Dashboard können beide URIs parallel eingetragen sein:

```env
SPOTIFY_REDIRECT_URI=http://127.0.0.1:8001/spotify/callback/
```

Trage außerdem `SPOTIFY_CLIENT_ID` und `SPOTIFY_CLIENT_SECRET` aus der Spotify-App
in `.env` ein. Änderungen an `.env` werden erst übernommen, wenn der Container neu
erstellt wird (`docker compose restart` reicht dafür nicht):

```bash
docker compose up -d
```

Öffne dann auf dem eigenen PC einen Tunnel zum Server:

```bash
ssh -L 8001:127.0.0.1:8001 BENUTZERNAME@192.168.178.175
```

Rufe Nexora jetzt über `http://127.0.0.1:8001` auf, melde dich dort an (die Session
gilt nur für diese Adresse) und verbinde Spotify im Overlay-Editor. Spotify leitet
nach dem Login auf `127.0.0.1:8001` zurück, der Tunnel reicht den Callback an den
Server weiter. Danach kann der Tunnel geschlossen werden: Die Verbindung bleibt
gespeichert, der Server erneuert die Tokens selbst, und Editor sowie OBS laufen
weiter über `http://192.168.178.175:8001`. Erneut nötig ist der Tunnel nur, wenn
Spotify neu verbunden werden muss.

Bei der HTTPS-Bereitstellung müssen `SPOTIFY_REDIRECT_URI`,
`DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` und die optionalen
Cookie-/HTTPS-Sicherheitseinstellungen gemeinsam auf die HTTPS-Adresse umgestellt
werden.

## 🔐 Production notes

The configuration supports both local development and the Docker deployment
described above. Before exposing Nexora publicly, at minimum:

- Set `DJANGO_DEBUG=false`
- Use a long, unique `DJANGO_SECRET_KEY`
- Configure `ALLOWED_HOSTS`
- Serve the application exclusively over HTTPS
- Enable secure session and CSRF cookies
- Configure HSTS and HTTPS redirects carefully
- Use a production-ready database and backup strategy
- Put the application behind a maintained HTTPS reverse proxy
- Keep Spotify credentials outside the repository
- Keep `SPOTIFY_TOKEN_ENCRYPTION_KEY` stable and outside the repository
- Protect open registration with invitations, email verification, or rate limiting when required
- Configure a real SMTP backend so password reset emails are actually delivered

## 🗺️ Possible next steps

- Additional overlay types such as counters and lower thirds
- WebSocket- or Server-Sent Events-based live updates
- Visual regression snapshots for multiple overlay themes and resolutions

## 🤝 Contributing

Ideas, bug reports, and improvements are welcome.

1. Fork the repository.
2. Create a focused feature branch.
3. Implement and test your changes.
4. Create a concise, meaningful commit.
5. Open a pull request with a description and relevant screenshots.

## 📄 License

Nexora is distributed under the [MIT License](LICENSE).

---

<p align="center">
  <strong>Nexora</strong><br>
  Create. Connect. Go live. ✦
</p>
