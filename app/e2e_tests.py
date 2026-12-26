import json
import re
import uuid
import wave
from io import BytesIO

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.staticfiles.testing import StaticLiveServerTestCase
from django.test import override_settings
from django.urls import reverse
from PIL import Image
from playwright.sync_api import expect, sync_playwright

from app.models import (
    ChatGameOverlay,
    ChatOverlay,
    RecentEventsOverlay,
    SceneOverlay,
    ScoreOverlay,
    SpotifyOverlay,
    TimerOverlay,
    TwitchAlertOverlay,
    TwitchGoalOverlay,
    WinChallenge,
    WinChallengeGame,
)


class OverlayEditorBrowserTests(StaticLiveServerTestCase):
    """Browser-level checks for editor state and OBS browser-source pages."""

    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="browser-user",
            password="browser-test-password",
        )
        self.spotify = SpotifyOverlay.objects.create(
            owner=self.user,
            name="Browser Spotify",
        )
        self.timer = TimerOverlay.objects.create(
            owner=self.user,
            name="Browser Timer",
        )
        self.score = ScoreOverlay.objects.create(owner=self.user, name="Browser score")
        self.goal = TwitchGoalOverlay.objects.create(
            owner=self.user,
            name="Browser Twitch Goal",
        )
        self.challenge = WinChallenge.objects.create(
            owner=self.user,
            title="Browser Challenge",
        )
        WinChallengeGame.objects.create(
            challenge=self.challenge,
            name="Browser Game",
            wins=2,
            target_wins=5,
        )
        self.scene = SceneOverlay.objects.create(
            owner=self.user,
            name="Browser Scenes",
        )
        self.chat = ChatOverlay.objects.create(
            owner=self.user,
            name="Browser Chat",
        )
        self.alerts = TwitchAlertOverlay.objects.create(
            owner=self.user,
            name="Browser Alerts",
        )
        self.recent_events = RecentEventsOverlay.objects.create(
            owner=self.user,
            name="Browser Events",
        )

        self.chat_wins = WinChallenge.objects.create(owner=self.user, title="Chat Wins")
        chess = WinChallengeGame.objects.create(challenge=self.chat_wins, name="Chess")
        self.chat_game = ChatGameOverlay.objects.create(
            owner=self.user,
            channel="nexora",
            spin_seconds=2,
            commands=[
                {"text": "!win", "action": f"winchallenge:{self.chat_wins.pk}|plus|{chess.pk}"},
            ],
        )

        self.client.force_login(self.user)
        session_cookie = self.client.cookies[settings.SESSION_COOKIE_NAME]

        # Start Playwright only after synchronous Django setup has finished. Its
        # sync API owns an asyncio loop, which Django correctly rejects for ORM work.
        self.playwright = sync_playwright().start()
        self.browser = self.playwright.chromium.launch(headless=True)
        self.context = self.browser.new_context(
            viewport={"width": 1440, "height": 1000},
            device_scale_factor=1,
        )
        self.context.add_cookies(
            [
                {
                    "name": settings.SESSION_COOKIE_NAME,
                    "value": session_cookie.value,
                    "url": self.live_server_url,
                }
            ]
        )

        self.csp_violations = []
        self.context.on(
            "console",
            lambda message: (
                self.csp_violations.append(message.text)
                if "Content Security Policy" in message.text
                else None
            ),
        )

    def tearDown(self):
        self.assertEqual(self.csp_violations, [])
        self.context.close()
        self.browser.close()
        self.playwright.stop()

    def block_external_requests(self, context):
        # The chat page loads emotes and badges from third-party APIs; keep tests offline.
        context.route(
            "**/*",
            lambda route: (
                route.continue_()
                if route.request.url.startswith(self.live_server_url)
                else route.abort()
            ),
        )

    def test_pages_do_not_violate_the_content_security_policy(self):
        # tearDown checks the collected violations.
        self.block_external_requests(self.context)
        page = self.context.new_page()
        paths = [
            reverse("home"),
            reverse("about"),
            reverse("privacy_policy"),
            reverse("overlay_dashboard"),
            reverse("timer_manage", args=[self.timer.pk]),
            reverse("score_manage", args=[self.score.pk]),
            reverse("twitch_goal_manage", args=[self.goal.pk]),
            reverse("winchallenge_manage", args=[self.challenge.pk]),
            reverse("scene_manage", args=[self.scene.pk]),
            reverse("chat_manage", args=[self.chat.pk]),
            reverse("twitch_alert_manage", args=[self.alerts.pk]),
            reverse("recent_events_manage", args=[self.recent_events.pk]),
            reverse("chat_game_manage", args=[self.chat_game.pk]),
        ]
        for path in paths:
            response = page.goto(self.live_server_url + path)
            self.assertEqual(response.status, 200, path)
        self.context.clear_cookies()
        for path in [reverse("login"), reverse("admin:login")]:
            response = page.goto(self.live_server_url + path)
            self.assertEqual(response.status, 200, path)

    def test_spotify_drag_autosave_undo_and_redo(self):
        page = self.context.new_page()
        page.goto(self.live_server_url + reverse("spotify_manage", args=[self.spotify.pk]))
        expect(page.locator("[data-spotify-editor]")).to_be_visible()

        elements_input = page.locator("[data-elements-input]")
        before_drag = json.loads(elements_input.input_value())
        before_title = next(element for element in before_drag if element["id"] == "title")

        title = page.locator('[data-element-id="title"]')
        title.scroll_into_view_if_needed()
        box = title.bounding_box()
        self.assertIsNotNone(box)
        page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        page.mouse.down()
        page.mouse.move(
            box["x"] + box["width"] / 2 + 70,
            box["y"] + box["height"] / 2 + 35,
            steps=8,
        )
        page.mouse.up()

        page.wait_for_function(
            """
            ([elementId, oldX, oldY]) => {
                const input = document.querySelector('[data-elements-input]');
                const element = JSON.parse(input.value).find((item) => item.id === elementId);
                return element.x !== oldX || element.y !== oldY;
            }
            """,
            arg=["title", before_title["x"], before_title["y"]],
        )
        expect(page.locator("[data-editor-save-status]")).to_have_attribute(
            "data-state",
            "saved",
            timeout=7_000,
        )
        saved_elements = elements_input.input_value()

        page.reload()
        persisted_elements = page.locator("[data-elements-input]").input_value()
        self.assertEqual(json.loads(persisted_elements), json.loads(saved_elements))

        name_input = page.locator("#id_name")
        original_name = name_input.input_value()
        changed_name = "Browser Spotify Autosaved"
        name_input.fill(changed_name)
        expect(page.locator("[data-editor-undo]")).to_be_enabled(timeout=2_000)

        page.locator("[data-editor-undo]").click()
        expect(name_input).to_have_value(original_name)
        expect(page.locator("[data-editor-redo]")).to_be_enabled()

        page.locator("[data-editor-redo]").click()
        expect(name_input).to_have_value(changed_name)
        expect(page.locator("[data-editor-save-status]")).to_have_attribute(
            "data-state",
            "saved",
            timeout=7_000,
        )

        page.reload()
        expect(page.locator("#id_name")).to_have_value(changed_name)

    def test_public_overlays_render_as_transparent_obs_browser_sources(self):
        obs_context = self.browser.new_context(
            viewport={"width": 1920, "height": 1080},
            device_scale_factor=1,
        )
        self.block_external_requests(obs_context)
        sources = (
            (
                reverse("spotify_overlay", args=[self.spotify.public_token]),
                "[data-spotify-overlay-source]",
                "[data-spotify-canvas]",
            ),
            (
                reverse("timer_overlay", args=[self.timer.public_token]),
                "[data-timer-source]",
                "[data-timer-overlay]",
            ),
            (
                reverse("winchallenge_overlay", args=[self.challenge.public_token]),
                "[data-overlay-source]",
                "[data-winchallenge-overlay]",
            ),
            (
                reverse("twitch_goal_overlay", args=[self.goal.public_token]),
                "[data-twitch-goal-source]",
                "[data-twitch-goal-canvas]",
            ),
            (
                reverse("scene_overlay", args=[self.scene.public_token]),
                "[data-scene-source]",
                "[data-scene-overlay]",
            ),
            (
                reverse("chat_overlay", args=[self.chat.public_token]),
                "[data-chat-source]",
                "[data-chat-overlay]",
            ),
            (
                reverse("twitch_alert_overlay", args=[self.alerts.public_token]),
                "[data-alert-source]",
                "[data-alert-overlay]",
            ),
            (
                reverse("chat_game_overlay", args=[self.chat_game.public_token]),
                "[data-game-source]",
                "[data-game-overlay]",
            ),
            (
                reverse("recent_events_overlay", args=[self.recent_events.public_token]),
                "[data-events-source]",
                "[data-events-overlay]",
            ),
        )

        for path, source_selector, overlay_selector in sources:
            with self.subTest(path=path):
                page = obs_context.new_page()
                page_errors = []
                page.on(
                    "pageerror",
                    lambda error, errors=page_errors: errors.append(error),
                )

                response = page.goto(self.live_server_url + path)
                self.assertIsNotNone(response)
                self.assertEqual(response.status, 200)
                expect(page.locator(source_selector)).to_be_attached()
                expect(page.locator(overlay_selector)).to_be_visible()
                expect(page.locator('meta[name="robots"]')).to_have_attribute(
                    "content",
                    "noindex",
                )
                background = page.evaluate("window.getComputedStyle(document.body).backgroundColor")
                self.assertEqual(background, "rgba(0, 0, 0, 0)")
                page.wait_for_timeout(250)
                self.assertEqual(page_errors, [])
                page.close()

        obs_context.close()

    def test_scene_live_control_switches_editor_and_public_overlay(self):
        page = self.context.new_page()
        page.goto(self.live_server_url + reverse("scene_manage", args=[self.scene.pk]))
        expect(page.locator("[data-scene-editor]")).to_be_visible()

        brb_button = page.locator('[data-scene-controls] [data-scene-action="brb"]')
        brb_button.click()

        expect(brb_button).to_have_attribute("aria-pressed", "true")
        expect(
            page.locator('[data-scene-controls] [data-scene-action="starting"]')
        ).to_have_attribute("aria-pressed", "false")

        public_page = self.context.new_page()
        public_page.goto(
            self.live_server_url + reverse("scene_overlay", args=[self.scene.public_token])
        )
        expect(public_page.locator("[data-scene-overlay]")).to_have_attribute("data-scene", "brb")

    def test_chat_editor_preview_renders_test_messages_without_a_channel(self):
        self.block_external_requests(self.context)
        page = self.context.new_page()
        page_errors = []
        page.on("pageerror", lambda error: page_errors.append(error))
        page.goto(self.live_server_url + reverse("chat_manage", args=[self.chat.pk]))

        messages = page.locator("[data-chat-overlay] .chat-message")
        expect(messages).to_have_count(4)
        expect(page.locator("[data-chat-status]")).to_have_attribute("data-state", "offline")

        page.locator("[data-chat-test-message]").click()

        expect(messages).to_have_count(5)
        expect(messages.last).to_contain_text("Nexora")
        self.assertEqual(page_errors, [])

    def test_preset_font_updates_preview_and_public_overlay(self):
        page = self.context.new_page()
        page.goto(self.live_server_url + reverse("spotify_manage", args=[self.spotify.pk]))

        font_select = page.locator("#id_font_family")
        font_select.select_option(SpotifyOverlay.FONT_GEORGIA)
        expect(page.locator("[data-spotify-canvas]")).to_have_css(
            "font-family",
            "Georgia, serif",
        )
        expect(page.locator("[data-editor-save-status]")).to_have_attribute(
            "data-state",
            "saved",
            timeout=7_000,
        )

        page.reload()
        expect(page.locator("#id_font_family")).to_have_value(SpotifyOverlay.FONT_GEORGIA)

        public_page = self.context.new_page()
        public_page.goto(
            self.live_server_url + reverse("spotify_overlay", args=[self.spotify.public_token])
        )
        expect(public_page.locator("[data-spotify-canvas]")).to_have_css(
            "font-family",
            "Georgia, serif",
        )

    def test_editor_surfaces_empty_assets_and_responsive_actions_are_consistent(self):
        editor_pages = (
            (
                reverse("spotify_manage", args=[self.spotify.pk]),
                ".spotify-panel",
            ),
            (
                reverse("timer_manage", args=[self.timer.pk]),
                ".timer-panel",
            ),
            (
                reverse("winchallenge_manage", args=[self.challenge.pk]),
                ".editor-panel--surface",
            ),
            (
                reverse("twitch_goal_manage", args=[self.goal.pk]),
                ".goal-panel",
            ),
        )

        for path, panel_selector in editor_pages:
            with self.subTest(path=path):
                page = self.context.new_page()
                page.goto(self.live_server_url + path)

                expect(page.locator(panel_selector).first).to_have_css(
                    "border-radius",
                    "20px",
                )
                branding = page.locator("[data-overlay-branding-controls]")
                expect(branding).to_have_css("border-top-width", "1px")

                asset_selects = page.locator("[data-branding-field]")
                self.assertEqual(asset_selects.count(), 3)
                for index in range(asset_selects.count()):
                    select = asset_selects.nth(index)
                    self.assertTrue(select.is_disabled())
                    self.assertEqual(select.locator("option").count(), 1)

                page.close()

        timer_page = self.context.new_page()
        timer_page.set_viewport_size({"width": 760, "height": 900})
        timer_page.goto(self.live_server_url + reverse("timer_manage", args=[self.timer.pk]))
        back_button = timer_page.locator(".timer-hero > .btn")
        box = back_button.bounding_box()
        self.assertIsNotNone(box)
        self.assertLessEqual(box["height"], 48)
        timer_page.close()

    def test_twitch_goal_editor_and_public_source_scale_without_horizontal_clipping(self):
        page = self.context.new_page()
        editor_url = self.live_server_url + reverse("twitch_goal_manage", args=[self.goal.pk])

        for width in (1440, 760, 390):
            with self.subTest(width=width):
                page.set_viewport_size({"width": width, "height": 960})
                page.goto(editor_url)
                expect(page.locator("[data-twitch-goal-editor]")).to_be_visible()
                expect(page.locator("[data-twitch-goal-canvas]")).to_be_visible()
                has_horizontal_overflow = page.evaluate(
                    "document.documentElement.scrollWidth > document.documentElement.clientWidth + 1"
                )
                self.assertFalse(has_horizontal_overflow)

        page.close()

        for width, height in ((900, 160), (450, 80), (1920, 1080)):
            with self.subTest(source=(width, height)):
                source_context = self.browser.new_context(
                    viewport={"width": width, "height": height},
                    device_scale_factor=1,
                )
                source = source_context.new_page()
                source.goto(
                    self.live_server_url
                    + reverse("twitch_goal_overlay", args=[self.goal.public_token])
                )
                canvas_box = source.locator("[data-twitch-goal-canvas]").bounding_box()
                self.assertIsNotNone(canvas_box)
                self.assertGreaterEqual(canvas_box["x"], -0.5)
                self.assertGreaterEqual(canvas_box["y"], -0.5)
                self.assertLessEqual(canvas_box["x"] + canvas_box["width"], width + 0.5)
                self.assertLessEqual(canvas_box["y"] + canvas_box["height"], height + 0.5)
                source_context.close()

    def test_twitch_goal_editor_uses_eight_direction_resize_handles(self):
        page = self.context.new_page()
        page.goto(self.live_server_url + reverse("twitch_goal_manage", args=[self.goal.pk]))

        selected = page.locator(".twitch-goal-element.is-selected")
        expect(selected).to_be_visible()
        handles = selected.locator(".goal-resize-handle")
        self.assertEqual(handles.count(), 8)
        self.assertEqual(
            set(handles.evaluate_all("nodes => nodes.map((node) => node.dataset.resizeHandle)")),
            {"n", "ne", "e", "se", "s", "sw", "w", "nw"},
        )
        expect(selected).to_have_css("overflow", "visible")

        elements_input = page.locator("[data-elements-input]")
        selected_id = selected.get_attribute("data-element-id")
        before = next(
            element
            for element in json.loads(elements_input.input_value())
            if element["id"] == selected_id
        )
        northwest = selected.locator(".goal-resize-handle--nw")
        handle_box = northwest.bounding_box()
        self.assertIsNotNone(handle_box)
        page.mouse.move(
            handle_box["x"] + handle_box["width"] / 2,
            handle_box["y"] + handle_box["height"] / 2,
        )
        page.mouse.down()
        page.mouse.move(
            handle_box["x"] + handle_box["width"] / 2 + 18,
            handle_box["y"] + handle_box["height"] / 2 + 18,
            steps=5,
        )
        page.mouse.up()

        page.wait_for_function(
            """
            ([elementId, oldX, oldY]) => {
                const input = document.querySelector('[data-elements-input]');
                const element = JSON.parse(input.value).find((item) => item.id === elementId);
                return element.x > oldX && element.y > oldY;
            }
            """,
            arg=[selected_id, before["x"], before["y"]],
        )
        after = next(
            element
            for element in json.loads(elements_input.input_value())
            if element["id"] == selected_id
        )
        self.assertGreater(after["x"], before["x"])
        self.assertGreater(after["y"], before["y"])
        self.assertLess(after["width"], before["width"])
        self.assertLess(after["height"], before["height"])

    def test_timer_free_canvas_starts_at_classic_positions_and_saves_drags(self):
        page = self.context.new_page()
        page.goto(self.live_server_url + reverse("timer_manage", args=[self.timer.pk]))
        overlay = page.locator("[data-timer-editor] [data-timer-overlay]")
        time_block = overlay.locator('[data-element-id="time"]')
        classic_box = time_block.locator("time").bounding_box()

        page.select_option("[data-layout-mode-field]", "custom")

        self.assertEqual(overlay.get_attribute("data-layout-mode"), "custom")
        custom_box = time_block.bounding_box()
        self.assertAlmostEqual(custom_box["x"], classic_box["x"], delta=1)
        self.assertAlmostEqual(custom_box["y"], classic_box["y"], delta=1)

        page.mouse.move(custom_box["x"] + 20, custom_box["y"] + 20)
        page.mouse.down()
        page.mouse.move(custom_box["x"] + 20, custom_box["y"] - 30, steps=5)
        page.mouse.up()
        expect(page.locator("[data-editor-save-status]")).to_have_attribute(
            "data-state", "saved", timeout=10000
        )

        elements = json.loads(page.locator("[data-layout-elements]").input_value())
        saved_time = next(element for element in elements if element["id"] == "time")
        self.assertEqual(len(elements), len(TimerOverlay.LAYOUT_BLOCKS))
        self.assertLess(saved_time["y"], custom_box["y"] - overlay.bounding_box()["y"])

        source = self.context.new_page()
        source.goto(self.live_server_url + reverse("timer_overlay", args=[self.timer.public_token]))
        expect(source.locator("[data-timer-overlay]")).to_have_attribute(
            "data-layout-mode", "custom"
        )

    def test_twitch_goal_arrow_keys_keep_focus_across_repeated_nudges(self):
        page = self.context.new_page()
        page.goto(self.live_server_url + reverse("twitch_goal_manage", args=[self.goal.pk]))

        selected = page.locator(".twitch-goal-element.is-selected")
        selected_id = selected.get_attribute("data-element-id")
        elements_input = page.locator("[data-elements-input]")
        before = next(
            element
            for element in json.loads(elements_input.input_value())
            if element["id"] == selected_id
        )

        selected.focus()
        for _ in range(3):
            page.keyboard.press("ArrowRight")

        after = next(
            element
            for element in json.loads(elements_input.input_value())
            if element["id"] == selected_id
        )
        self.assertEqual(after["x"], before["x"] + 3)
        expect(page.locator(f'[data-element-id="{selected_id}"]')).to_be_focused()

    def test_grid_toggles_are_yf_components_switches(self):
        page = self.context.new_page()
        for url_name, overlay in (
            ("twitch_goal_manage", self.goal),
            ("spotify_manage", self.spotify),
            ("score_manage", self.score),
        ):
            with self.subTest(editor=url_name):
                page.goto(self.live_server_url + reverse(url_name, args=[overlay.pk]))
                toggle = page.locator(".yf-switch", has=page.locator("[data-grid-toggle]"))
                checkbox = toggle.locator("[data-grid-toggle]")
                expect(checkbox).to_have_css("width", "40px")
                # --yf-soft and --yf-text in light mode
                expect(checkbox).to_have_css("background-color", "rgba(17, 17, 17, 0.035)")
                toggle.locator("span").first.click()
                expect(checkbox).to_be_checked()
                expect(checkbox).to_have_css("background-color", "rgb(17, 17, 17)")

    def test_spotify_opacity_range_and_number_stay_in_sync(self):
        page = self.context.new_page()
        page.goto(self.live_server_url + reverse("spotify_manage", args=[self.spotify.pk]))
        slider = page.locator("[data-background-opacity-range]")
        number = page.locator("#id_background_opacity")

        number.fill("40")
        expect(slider).to_have_value("40")
        self.assertEqual(slider.evaluate("e => e.style.getPropertyValue('--yf-range-pct')"), "40%")
        slider.fill("70")
        expect(number).to_have_value("70")

    @override_settings(
        STORAGES={
            **settings.STORAGES,
            "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
        }
    )
    def test_alert_plays_an_uploaded_sound_and_image(self):
        gif = BytesIO()
        Image.new("RGB", (40, 40), (145, 70, 255)).save(gif, format="GIF")
        sound = BytesIO()
        with wave.open(sound, "wb") as writer:
            writer.setparams((1, 2, 8000, 0, "NONE", ""))
            writer.writeframes(bytes(8000))

        page = self.context.new_page()
        page.add_init_script(
            "window.played = [];"
            "HTMLMediaElement.prototype.play = function () {"
            "  window.played.push([new URL(this.src).pathname, this.volume]);"
            "  return Promise.resolve();"
            "};"
        )
        page.goto(self.live_server_url + reverse("twitch_alert_manage", args=[self.alerts.pk]))
        for kind, name, content in (
            ("image", "raid.gif", gif.getvalue()),
            ("audio", "raid.wav", sound.getvalue()),
        ):
            page.locator("#id_asset-name").fill(name)
            page.locator("#id_asset-kind").select_option(kind)
            page.locator("#id_asset-file").set_input_files(
                {"name": name, "mimeType": "application/octet-stream", "buffer": content}
            )
            with page.expect_navigation():
                page.locator('button[form="overlay-asset-upload-form"]').click()

        page.locator("#id_raid_image_asset").select_option(label="raid.gif")
        page.locator("#id_raid_sound_asset").select_option(label="raid.wav")
        page.locator("#id_sound_volume").fill("40")
        page.locator('[data-alert-preview="raid"]').click()

        image = page.locator("[data-alert-image]")
        expect(image).to_be_visible()
        expect(page.locator("[data-alert-icon]")).to_be_hidden()
        self.assertEqual(image.evaluate("e => e.naturalWidth"), 40)
        sound_url = page.locator("#id_raid_sound_asset option:checked").get_attribute(
            "data-asset-url"
        )
        self.assertEqual(page.evaluate("window.played"), [[sound_url, 0.4]])

    def test_twitch_goal_celebration_replays_once_and_respects_reduced_motion(self):
        editor = self.context.new_page()
        editor.goto(self.live_server_url + reverse("twitch_goal_manage", args=[self.goal.pk]))
        editor.locator("#id_animation_type").select_option("neon")
        editor.locator("#id_animation_duration").fill("3")
        editor.locator("#id_sound_type").select_option("chime")
        expect(editor.locator("[data-editor-save-status]")).to_have_attribute(
            "data-state",
            "saved",
            timeout=7_000,
        )

        fake_audio_context = """
            window.__goalSoundPlayCount = 0;
            window.AudioContext = class {
                constructor() {
                    window.__goalSoundPlayCount += 1;
                    this.currentTime = 0;
                    this.destination = {};
                }
                createOscillator() {
                    return {
                        type: 'sine', frequency: {value: 0},
                        connect(target) { return target; }, start() {}, stop() {},
                    };
                }
                createGain() {
                    return {
                        gain: {
                            setValueAtTime() {},
                            exponentialRampToValueAtTime() {},
                        },
                        connect(target) { return target; },
                    };
                }
                close() { return Promise.resolve(); }
            };
        """
        public = self.context.new_page()
        public.add_init_script(fake_audio_context)
        public.goto(
            self.live_server_url + reverse("twitch_goal_overlay", args=[self.goal.public_token])
        )

        editor.locator("[data-replay-obs]").click()
        public.wait_for_function(
            "() => document.querySelector('[data-twitch-goal-canvas]').classList.contains('is-celebrating-neon')",
            timeout=6_000,
        )
        self.assertEqual(public.evaluate("window.__goalSoundPlayCount"), 1)

        public.reload()
        public.wait_for_timeout(2_300)
        self.assertFalse(
            public.locator("[data-twitch-goal-canvas]").evaluate(
                "node => node.classList.contains('is-celebrating-neon')"
            )
        )
        self.assertEqual(public.evaluate("window.__goalSoundPlayCount"), 0)

        expect(editor.locator("[data-replay-obs]")).to_be_enabled(timeout=5_000)
        editor.locator("[data-replay-obs]").click()
        public.wait_for_function("() => window.__goalSoundPlayCount === 1", timeout=6_000)
        self.assertEqual(public.evaluate("window.__goalSoundPlayCount"), 1)

        reduced_context = self.browser.new_context(
            viewport={"width": 900, "height": 160},
            reduced_motion="reduce",
        )
        reduced = reduced_context.new_page()
        reduced.goto(
            self.live_server_url + reverse("twitch_goal_overlay", args=[self.goal.public_token])
        )
        expect(editor.locator("[data-replay-obs]")).to_be_enabled(timeout=5_000)
        editor.locator("[data-replay-obs]").click()
        reduced.wait_for_function(
            "() => document.querySelector('[data-twitch-goal-canvas]').classList.contains('is-goal-flash')",
            timeout=6_000,
        )
        self.assertFalse(
            reduced.locator("[data-twitch-goal-canvas]").evaluate(
                "node => node.classList.contains('is-celebrating-neon')"
            )
        )
        reduced_context.close()

    def test_app_motion_plays_and_switches_off_for_reduced_motion(self):
        dashboard_url = self.live_server_url + reverse("overlay_dashboard")
        animation_of = "node => getComputedStyle(node).animationName"

        page = self.context.new_page()
        page.goto(dashboard_url)
        self.assertEqual(page.locator(".dashboard-hero").evaluate(animation_of), "yf-rise")
        page.locator(".account-menu summary").click()
        self.assertEqual(page.locator(".account-menu__panel").evaluate(animation_of), "pop-in")

        reduced_context = self.browser.new_context(reduced_motion="reduce")
        reduced_context.add_cookies(self.context.cookies())
        reduced = reduced_context.new_page()
        reduced.goto(dashboard_url)
        self.assertEqual(reduced.locator(".dashboard-hero").evaluate(animation_of), "none")
        reduced.locator(".account-menu summary").click()
        self.assertEqual(reduced.locator(".account-menu__panel").evaluate(animation_of), "none")
        reduced_context.close()

    def test_score_name_survives_autosave_undo_and_participants(self):
        page = self.context.new_page()
        url = self.live_server_url + reverse("score_manage", args=[self.score.pk])
        page.goto(url)
        name = page.locator("[data-score-form] #id_name")
        status = page.locator("[data-editor-save-status]")
        radius = page.locator("#id_corner_radius")

        # Participant fields sit inside the HUD form and are called "name" as well.
        add_form = page.locator("[data-participant-add-form]")
        add_form.locator("[name=name]").fill("Nova")
        page.locator("[data-add-participant]").click()
        row = page.locator("[data-participant-row]").last
        expect(row.locator("[name=name]")).to_have_value("Nova")

        old_radius = radius.input_value()
        radius.fill("7")
        expect(status).to_have_attribute("data-state", "unsaved")
        expect(status).to_have_attribute("data-state", "saved", timeout=5_000)
        page.locator("[data-editor-undo]").click()
        expect(radius).to_have_value(old_radius)
        expect(name).to_have_value("Browser score")
        expect(status).to_have_attribute("data-state", "saved", timeout=5_000)

        page.goto(url)
        expect(name).to_have_value("Browser score")
        page.locator("[data-score-form] button[type=submit]:not([form])").click()
        page.wait_for_load_state()
        page.goto(url)
        expect(name).to_have_value("Browser score")
        expect(row.locator("[name=name]")).to_have_value("Nova")
        page.close()

    def test_yf_components_follow_editor_state(self):
        page = self.context.new_page()
        page_errors = []
        page.on("pageerror", lambda error: page_errors.append(error))
        page.goto(self.live_server_url + reverse("timer_manage", args=[self.timer.pk]))

        # The select is a YFComponents dropdown and undo reaches its trigger.
        trigger = page.locator("#id_design_template-control")
        before = trigger.inner_text()
        trigger.click()
        page.locator('.yf-select-option[aria-selected="false"]').first.click()
        expect(trigger).not_to_have_text(before)
        expect(page.locator("[data-editor-undo]")).to_be_enabled(timeout=2_000)
        page.locator("[data-editor-undo]").click()
        expect(trigger).to_have_text(before)

        # The color picker updates field, hex label and live preview; undo brings the label back.
        color = page.locator("#id_text_color")
        label = page.locator(".yf-color", has=color).locator(".yf-color-value")
        old_hex = color.input_value()
        color.click()
        page.locator(".yf-colorpicker .yf-cp-hex").fill("#ff0000")
        expect(color).to_have_value("#ff0000")
        expect(label).to_have_text("#ff0000")
        expect(page.locator("[data-timer-editor] [data-timer-overlay]")).to_have_css(
            "color", "rgb(255, 0, 0)"
        )
        page.keyboard.press("Escape")
        page.wait_for_timeout(300)
        page.locator("[data-editor-undo]").click()
        expect(label).to_have_text(old_hex)
        self.assertEqual(page_errors, [])
        page.close()

    def test_chat_game_draws_a_winner_and_runs_moderator_commands(self):
        chat = []
        page = self.context.new_page()
        # Stands in for the Twitch chat server.
        page.route_web_socket(
            "wss://irc-ws.chat.twitch.tv/**",
            lambda socket: socket.on_message(
                lambda text: chat.append(socket) if text.startswith("JOIN #nexora") else None
            ),
        )
        url = self.live_server_url + reverse(
            "chat_game_overlay", args=[self.chat_game.public_token]
        )
        page.goto(url)
        for _attempt in range(50):
            if chat:
                break
            page.wait_for_timeout(100)

        def say(login, text, badges=""):
            tags = f"@badges={badges};display-name={login.title()};id={uuid.uuid4()};mod=0"
            chat[-1].send(f"{tags} :{login}!{login}@x.tmi.twitch.tv PRIVMSG #nexora :{text}\r\n")

        count = page.locator("[data-game-count]")
        winner = page.locator("[data-game-winner] strong")
        for login in ("anna", "ben", "cleo", "anna"):
            say(login, "!join")
        expect(count).to_have_text("3")

        # Viewers can neither draw nor run commands.
        say("ben", "!draw")
        say("ben", "!win")
        page.wait_for_timeout(2500)
        expect(page.locator("[data-game-winner]")).to_be_hidden()

        with page.expect_response("**/command/") as command:
            say("mod", "!win", badges="moderator/1")
        self.assertEqual(command.value.status, 200)
        say("nexora", "!draw", badges="broadcaster/1")
        expect(winner).to_have_text(re.compile("Anna|Ben|Cleo"), timeout=6000)

        # The entrants survive a reload of the browser source, the winner is out.
        page.reload()
        expect(count).not_to_have_text("0")

        state = page.request.get(
            self.live_server_url
            + reverse("winchallenge_overlay_state", args=[self.chat_wins.public_token])
        )
        self.assertIn('"wins": 1', state.text())
        page.close()
