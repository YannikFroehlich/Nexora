# Plan: Nexora im yfserver-Design (v2)

Ziel: Die Oberfläche von Nexora (alles, was von `base.html` erbt) sieht aus wie yfserver.de / my.yfserver.de.
Quelle des Designs: `yfserver-infra/design/` (`yfserver.css`, `yfserver.js`, `logo.svg`, `fonts/`, Doku in
`design/README.md`, Prototyp `design/mockup.html`). Die Login-Seite nutzt es schon
([login.html](app/templates/app/registration/login.html)), sie ist die Vorlage für alles Weitere.

## Stand (2026-12-04)

Alle PRs gehen nach `develop`, sind gestapelt (jeder baut auf dem vorigen auf), CI grün bzw. läuft, Auto-fix an.
Noch keiner ist gemergt.

- [x] 0. Design-Kopie aktualisieren – #102
- [x] 1. Fundament: Tokens, Schrift, Hintergrund, Farbmodus – #103
- [x] 2. Kopf- und Fußzeile – #104
- [x] 3. Grundbausteine (Buttons, Karten, Felder) – #105
- [x] 4. Konto-Seiten – #106
- [x] 5. Öffentliche Seiten – #107
- [x] 6. Dashboard und Listen – #108
- [x] 7. Editoren
  - [x] Timer, Scene, Chat (`timer.css`, `overlay-shared.css`) – #109
  - [x] Spotify – #110
  - [x] Score – #111
  - [x] Twitch Goal – #112
  - [x] Twitch Alerts – #113
  - [x] Win Challenge – #114
- [x] 8. Aufräumen – PR folgt (baut auf allen Design-Branches auf)
- [ ] PRs nacheinander mergen (#102 zuerst), auf nexora-dev prüfen, dann `develop` → `main`

## Leitplanken

- **OBS-Overlays bleiben unverändert.** Die `public_overlay.html`-Seiten erben nicht von `base.html` und laden
  `theme.css` nicht; sie und die Overlay-Klassen in den Editor-Vorschauen sind das Design der Nutzer. Nur die
  App-Oberfläche drumherum wird umgestellt.
- **Eine Stufe = ein PR** (`feat/design-…` → `develop` → auf nexora-dev prüfen → `develop` → `main`). Jede
  Stufe ist für sich lauffähig und sieht nicht kaputt aus, auch wenn die nächste noch fehlt.
- **Farben nur über Tokens.** Neue Styles nutzen `--yf-*`; Nexoras `--color-*` werden während des Umbaus auf
  `--yf-*` gemappt und am Ende entfernt.
- **Bestehende Klassen umstylen statt in 49 Templates umbenennen**, wo es geht (`.btn`, `.glass-design`,
  `.action-button`): kleinerer Diff, Editor-JS, das auf diese Klassen zugreift, bleibt heil.
- **`yfserver.css` bleibt eine unveränderte Kopie.** Fehlt eine Komponente, kommt sie in Nexoras CSS; passt
  sie auch für andere Seiten, gehört sie ins Infra-Repo (mit `yf-`-Präfix und README-Zeile).
- Cache: Nexora hasht statische Dateien über `CompressedManifestStaticFilesStorage`, auch `url('logo.svg')` in
  der CSS. Kein `?v=` nötig.

## Stufen

### 0. Design-Kopie aktualisieren
Nexoras Kopie in `app/static/yfserver/` ist älter als `yfserver-infra` (`origin/main`): CSS und JS weichen ab,
`logo.svg` fehlt ganz. Die neue CSS zeigt das Logo vor dem Schriftzug `.yf-mark` und braucht `logo.svg`
daneben, sonst 404.
- `yfserver.css`, `yfserver.js`, `logo.svg`, `fonts/` aus `yfserver-infra/design/` kopieren (Infra-Repo
  vorher pullen).
- Login-Seite prüfen (Logo im Kopf, Dark Mode).
- Später kopieren: `design/sync.sh` kennt Nexora nicht und pusht direkt auf `main`, das passt nicht zu
  Nexoras PR-Ablauf. Erst mal von Hand kopieren und in der CLAUDE.md notieren.

### 1. Fundament: Tokens, Schrift, Hintergrund, Farbmodus
Dateien: `base.html`, `theme.css`, `base.css`, `base.js`.
- `base.html`: Font-Preload, `yfserver.css` vor `theme.css`, `yfserver.js` im `<head>` ohne `defer` (kein
  Aufblitzen im falschen Modus), `<body class="yf-page">`, App-Farbe
  `--yf-glow: color-mix(in srgb, var(--yf-nexora) 38%, transparent)`.
- `theme.css`: die `--color-*`-Tokens auf `--yf-*` zeigen lassen (z. B. `--color-page-bg: var(--yf-bg)`,
  `--color-text: var(--yf-text)`, `--color-text-muted: var(--yf-muted)`,
  `--color-glass-border: var(--yf-line-2)`, `--color-button-bg: var(--yf-text)`). Ein Block statt zwei,
  Dark Mode kommt dann von `yfserver.css`. Danach hat schon die ganze App die neuen Farben.
- Farbmodus: `yfserver.js` übernimmt (auto → hell → dunkel, Schlüssel `yf-theme`, `data-theme` auf
  `<html>`). Theme-Code aus `base.js` und die Klassen `.theme-light`/`.theme-dark` entfernen. Die alte Wahl
  unter `nexora-theme` geht einmal verloren; „auto“ folgt dem System, das ist vertretbar.
- `base.css`: Inter → Geist (`var(--yf-font)`), Hintergrundbild `background2.jpg` und `body::before`-Overlay
  weg (das Licht oben aus `.yf-page::before` ersetzt sie), Fokus-Ring und Scrollleisten vom Design.

### 2. Kopf- und Fußzeile
Dateien: `base.html`, `base.css`, `base.js`.
- Kopf wie bei den anderen yfserver-Seiten: `.yf-top` mit `yfserver.`-Marke (→ my.yfserver.de), daneben
  „Nexora“ mit App-Logo, Navigation als `.yf-nav` (`.is-on` statt `.is-active`, `aria-current` bleibt).
- Rechts: Sprache als `.yf-seg` (DE/EN, je ein Submit-Button statt Select + „Übernehmen“), Farbmodus als
  `.yf-icon-btn[data-yf-theme]`, Konto als `.yf-avatar` mit Menü (Konto, Abmelden) bzw. „Anmelden“ /
  „Konto erstellen“ als `.yf-btn.is-inline`.
- Mobil: Nexora hat mehr Links als die anderen Seiten, das Burger-Menü aus `base.js` bleibt, wird nur
  umgestylt.
- Fuß als `.yf-foot`: Links + Version, „Teil von yfserver.de“ wie auf der Login-Seite.
- Bei der Gelegenheit: die lange `current_url == …`-Kette für „Meine Overlays“ in der Navigation durch eine
  Liste im Context-Processor ersetzen (sie fehlt schon heute für Score, Scenes, Chat, Alerts, Goals).

### 3. Grundbausteine in `base.css`
- `.btn`/`.glass-design` → Aussehen von `.yf-btn.is-inline` (Hairline, Fläche `--yf-surface`, Schatten erst
  beim Hover), `.action-button` → `.yf-btn.is-primary` (inkl. Lichtstreifen).
- Karten/Boxen: Radius 20 px, `1px solid var(--yf-line)`, kein Glas-Blur mehr außer bei Karten wie `.yf-app`.
- Formularfelder, Fehler- und Hinweisboxen an `.yf-field` / `.yf-errors` / `.yf-hint` angleichen.
- Glas-Effekt-Reste (`backdrop-filter`, `prefers-reduced-transparency`-Block) entfernen, wenn nichts sie
  mehr braucht.

### 4. Konto-Seiten wie der Login
`signup.html`, `password_reset*.html` (4 Stück), `account_settings.html`, `auth.css`.
- Die fünf Auth-Seiten bekommen das Layout der Login-Seite (`yf-page yf-auth`, `.yf-auth-box`, `.yf-field`).
  Login, Signup und Reset teilen sich dann ein kleines Basis-Template, statt das Grundgerüst zu kopieren.
- `account_settings.html` bleibt in `base.html`, Felder als `.yf-field`, Abschnitte als schlichte Karten.
- Danach ist `auth.css` größtenteils überflüssig.

### 5. Öffentliche Seiten
`home.html`/`home.css` (1192 Zeilen, ~100 feste Farben), `about`, `demo`, `imprint`, `privacy`, `legal.css`.
- Startseite: Kopf wie `.yf-head` (große, ruhige Überschrift, viel Platz), Feature-Kacheln als Karten im Stil
  von `.yf-app` mit `--app: var(--yf-nexora)`, Auftritt mit `.yf-rise`.
- Impressum/Datenschutz: `.yf-wrap.is-narrow` + `.yf-prose`, `legal.css` entfällt.
- Demo: nur der Rahmen; die Overlay-Vorschauen darin bleiben, wie sie sind.

### 6. Dashboard und Listen
`overlay_dashboard.html`/`dashboard.css`, `presets/list.html`, `spotify/list.html`, `winchallenge/list.html`.
- Overlay-Kacheln im Stil von `.yf-app` (Typ-Icon, Name, Beschreibung, Fuß mit Status / Aktionen als
  `.yf-chip`), je Overlay-Typ eine eigene `--app`-Farbe für Spotlight und Glow.
- Leere Zustände und Starter-Bereich (`_dashboard_starter.html`) schlicht, wie `.yf-hint`.

### 7. Editoren
Die größte Stufe, daher pro Editor ein PR: Timer-Layout (`timer.css`, genutzt von Timer, Scene, Chat) zuerst,
dann Spotify, Score, Twitch Goal, Twitch Alerts, Win Challenge (`winchallenge.css`, 2099 Zeilen).
- Nur die Editor-Oberfläche: Seitenleisten, Tabs, Werkzeugleiste (`_editor_state_toolbar.html`),
  Versionsverlauf, Branding- und Layout-Steuerung, Link-/Erneuern-Bereich.
- In diesen CSS-Dateien stehen Editor- und Overlay-Styles gemischt. Vor dem Umstylen pro Datei trennen, was
  OBS lädt (Overlay-Klassen, unverändert lassen) und was nur im Editor gilt. Vorher/Nachher-Screenshot der
  öffentlichen Overlay-Seite als Kontrolle, dass sie gleich bleibt.
- Canvas-Arbeitsfläche: neutrale Fläche (`--yf-soft`) mit Hairline statt farbigem Hintergrund, Auswahlrahmen
  und Griffe in Nexora-Türkis.

### 8. Aufräumen
- `--color-*`-Tokens in den verbliebenen CSS-Dateien durch `--yf-*` ersetzen und `theme.css` löschen.
- `rg "#[0-9a-f]{3,8}|rgba?\(" app/static/css` über alle Nicht-Overlay-Styles: feste Farben weg (Ausnahme:
  Overlay-Klassen).
- Ungenutzte Bilder (`imgs/background/`) und Klassen entfernen, u. a. die Styles der in Stufe 6 gelöschten
  Listen-Templates (`.spotify-list-*`, `.spotify-card*` in `spotify.css`, Listen-Klassen in `winchallenge.css`).
  Achtung: `.overview-stats` im Listen-Block von `winchallenge.css` nutzt auch die Manage-Seite, die bleibt.
  `imgs/background/background1.jpg` nutzt danach nur noch der tote Listen-Block, die `--wc-overview-*`-Variablen
  (`:root` oben in `winchallenge.css`) lassen sich dann auf das Nötige kürzen.
- Editor-Panels einheitlich auf 20px Radius (Timer/`overlay-shared-panel` stehen bewusst noch auf 24px) und
  `test_editor_surfaces_empty_assets_and_responsive_actions_are_consistent` in `e2e_tests.py` mitziehen.
- Raster-Schalter: Aus-Farbe überall gleich (Twitch Goal nutzt `#94a3b8`, den das e2e prüft; Spotify/Score
  eine Mischung aus `--yf-text`).
- CLAUDE.md: Abschnitt „Frontend“ um das Design-System ergänzen (Quelle, Kopieren, Regeln).

## Prüfen pro Stufe

- `python manage.py test`, `ruff format --check .`, `ruff check .` (CI), bei Template-Text
  `makemessages`/`compilemessages` für `de` und `en`.
- Auf nexora-dev: hell, dunkel, „auto“, mobil (375 px), Tastatur-Fokus, `prefers-reduced-motion`.
- Ab Stufe 5: eine öffentliche OBS-Overlay-Seite vor/nach vergleichen, sie darf sich nicht ändern.

## Offene Fragen

- Soll Nexora in `design/sync.sh` aufgenommen werden (dann als PR auf `develop` statt Push auf `main`)?
- Kopf: Marke `yfserver.` vorn (wie Login/Portal) oder Nexora-Logo vorn und `yfserver.` nur im Fuß?
- App-Farbe bleibt `--yf-nexora` (#14b8a6), passend zum heutigen Türkis?
