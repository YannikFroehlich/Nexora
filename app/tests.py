import base64
import copy
import hashlib
import json
import re
import struct
import uuid
import zlib
from datetime import UTC, datetime, timedelta
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock, patch
from urllib import error as urlerror

from cryptography.fernet import Fernet
from django import forms as django_forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.tokens import default_token_generator
from django.contrib.messages import get_messages
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection as database_connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from PIL import Image

from app import forms as app_forms
from app import (
    overlay_presets,
    overlay_transfer,
    overlay_versions,
    spotify_api,
    upload_validators,
)
from app.encrypted_fields import ENCRYPTED_VALUE_PREFIX, EncryptedTextField
from app.forms import (
    ScoreOverlayForm,
    SpotifyOverlayForm,
    TimerOverlayForm,
    WinChallengeCreateForm,
    WinChallengeDesignForm,
)
from app.models import (
    ChatOverlay,
    OverlayAsset,
    OverlayPreset,
    OverlayVersion,
    SceneOverlay,
    ScoreOverlay,
    ScoreParticipant,
    SpotifyConnection,
    SpotifyOverlay,
    TimerOverlay,
    TwitchAlertOverlay,
    TwitchConnection,
    TwitchGoalOverlay,
    WinChallenge,
    WinChallengeGame,
    score_elements_for_layout,
)
from app.views import presets as preset_views

User = get_user_model()


def uploaded_png(name="logo.png", color=(20, 184, 166, 255)):
    buffer = BytesIO()
    Image.new("RGBA", (4, 4), color).save(buffer, format="PNG")
    return SimpleUploadedFile(name, buffer.getvalue(), content_type="image/png")


class HomeViewTests(TestCase):
    def test_header_and_footer_expose_primary_destinations(self):
        response = self.client.get(reverse("home"))
        content = response.content.decode()

        self.assertContains(response, f'href="{reverse("overlay_dashboard")}"')
        self.assertNotContains(response, f'href="{reverse("spotify_list")}"')
        self.assertNotContains(response, f'href="{reverse("winchallenge_list")}"')
        self.assertContains(response, f'href="{reverse("demo")}"')
        self.assertContains(response, f'href="{reverse("about")}"')
        self.assertContains(response, 'class="header-logo__image"')
        self.assertContains(response, "imgs/icons/nexora_mark.svg")
        self.assertContains(response, '<span class="header-logo__text">Nexora</span>')
        self.assertEqual(content.count(f'href="{reverse("home")}"'), 2)

    def test_header_exposes_accessible_mobile_navigation(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, 'id="mobile-menu-toggle"')
        self.assertContains(response, 'aria-controls="header-menu"')
        self.assertContains(response, 'aria-expanded="false"')
        self.assertContains(response, "data-open-label=")
        self.assertContains(response, "data-close-label=")
        self.assertContains(response, 'class="header-menu" id="header-menu"')

    def test_footer_links_to_imprint_and_privacy_policy(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, f'href="{reverse("imprint")}"')
        self.assertContains(response, f'href="{reverse("privacy_policy")}"')

    def test_page_exposes_skip_link_landmarks_and_public_indexing(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, 'class="skip-link" href="#main-content"')
        self.assertContains(response, '<main id="main-content" tabindex="-1">')
        self.assertContains(response, 'aria-label="Hauptnavigation"')
        self.assertContains(response, 'aria-label="Footer-Navigation"')
        self.assertContains(response, '<meta name="robots" content="index, follow">')
        self.assertContains(response, '<link rel="canonical" href="http://testserver/">')
        self.assertContains(response, "imgs/icons/nexora_icon.png")

    def test_public_pages_expose_link_preview_image(self):
        response = self.client.get(reverse("home"))

        self.assertContains(
            response,
            '<meta property="og:image" content="http://testserver/static/imgs/og-image.png">',
        )
        self.assertContains(response, '<meta name="twitter:card" content="summary_large_image">')

        user = User.objects.create_user(username="share-preview-user")
        self.client.force_login(user)
        self.assertNotContains(self.client.get(reverse("overlay_dashboard")), "og:image")

    def test_overlay_collection_offers_every_overlay_type(self):
        user = User.objects.create_user(username="home-collection-user")
        self.client.force_login(user)

        response = self.client.get(reverse("home"))

        for create_url_name in (
            "spotify_create",
            "winchallenge_create",
            "timer_create",
            "twitch_goal_create",
            "twitch_alert_create",
            "chat_create",
            "score_create",
            "scene_create",
        ):
            self.assertContains(response, f'href="{reverse(create_url_name)}"')

    def test_anonymous_header_surfaces_signup_without_losing_destination(self):
        response = self.client.get(reverse("demo"))

        self.assertContains(
            response,
            f'href="{reverse("signup")}?next={reverse("demo")}"',
        )

    def test_header_marks_current_tool_area_as_active(self):
        user = User.objects.create_user(username="header-user")
        self.client.force_login(user)

        response = self.client.get(reverse("spotify_create"))

        self.assertRegex(
            response.content.decode(),
            rf'href="{reverse("overlay_dashboard")}"\s+aria-current="page"',
        )
        self.assertNotContains(response, "header-create-button")

    def test_header_marks_every_overlay_editor_and_templates_as_active(self):
        user = User.objects.create_user(username="header-areas")
        self.client.force_login(user)
        cases = {
            "score_create": "overlay_dashboard",
            "scene_create": "overlay_dashboard",
            "chat_create": "overlay_dashboard",
            "preset_list": "preset_list",
        }

        for page, active in cases.items():
            with self.subTest(page=page):
                content = self.client.get(reverse(page)).content.decode()

                self.assertRegex(content, rf'href="{reverse(active)}"\s+aria-current="page"')
                self.assertNotRegex(content, rf'href="{reverse("demo")}"\s+aria-current="page"')

    def test_header_shows_account_menu_with_sign_out_for_signed_in_users(self):
        user = User.objects.create_user(username="menu-user")
        self.client.force_login(user)

        response = self.client.get(reverse("home"))

        self.assertContains(response, '<details class="account-menu">')
        self.assertContains(response, f'href="{reverse("account_settings")}"')
        self.assertContains(response, f'action="{reverse("logout")}" method="post"')
        self.assertContains(response, "<strong>menu-user</strong>")

    def test_header_language_switch_marks_current_language(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"

        response = self.client.get(reverse("home"))

        self.assertRegex(
            response.content.decode(),
            r'value="en"\s+lang="en"\s+title="English"\s+class="is-on" aria-pressed="true"',
        )
        self.assertContains(response, 'value="de"')

    def test_home_uses_selected_language_for_content_and_document(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"

        response = self.client.get(reverse("home"))
        content = response.content.decode()

        self.assertContains(response, "Custom OBS overlays made simple")
        self.assertContains(response, "Now playing")
        self.assertIn('<html lang="en">', content)

    def test_anonymous_overlay_actions_explain_and_preserve_signup_destination(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, f'href="{reverse("demo")}"')
        self.assertContains(
            response,
            f'href="{reverse("signup")}?next={reverse("spotify_create")}"',
        )
        self.assertContains(
            response,
            f'href="{reverse("signup")}?next={reverse("winchallenge_create")}"',
        )
        self.assertContains(
            response,
            f'href="{reverse("signup")}?next={reverse("timer_create")}"',
        )
        self.assertContains(
            response, "Kostenloses Konto zum Speichern und f\u00fcr OBS erforderlich."
        )

    def test_authenticated_overlay_actions_open_the_selected_editor(self):
        user = User.objects.create_user(username="home-creator")
        self.client.force_login(user)

        response = self.client.get(reverse("home"))

        self.assertContains(response, f'href="{reverse("spotify_create")}"')
        self.assertContains(response, f'href="{reverse("winchallenge_create")}"')
        self.assertContains(response, f'href="{reverse("timer_create")}"')

    @override_settings(APP_VERSION="9.8.7-test")
    def test_footer_uses_configured_app_version(self):
        response = self.client.get(reverse("home"))

        self.assertContains(response, "Version 9.8.7-test")

    def test_closed_sign_up_is_announced_as_invitation_only(self):
        with self.settings(SIGNUP_ENABLED=False):
            home = self.client.get(reverse("home"))
            demo = self.client.get(reverse("demo"))

        self.assertContains(home, "auf Einladung")
        self.assertNotContains(home, "Kostenloses Konto")
        self.assertNotContains(home, "Registriere dich")
        self.assertContains(demo, "Teste Nexora ohne Konto")

    def test_times_are_shown_in_german_time(self):
        user = User.objects.create_user(username="clock-user")
        self.client.force_login(user)
        timer = TimerOverlay.objects.create(owner=user, name="Clock")
        for month, expected in ((7, "01.07.2026 12:00"), (12, "01.12.2026 11:00")):
            with self.subTest(month=month):
                TimerOverlay.objects.filter(pk=timer.pk).update(
                    updated_at=datetime(2026, month, 1, 10, tzinfo=UTC)
                )
                self.assertContains(self.client.get(reverse("overlay_dashboard")), expected)


class ErrorPageTests(TestCase):
    def test_unknown_page_uses_the_nexora_design(self):
        response = self.client.get("/does-not-exist/")

        self.assertContains(response, "Seite nicht gefunden", status_code=404)
        self.assertContains(response, 'class="yf-page yf-auth"', status_code=404)

    def test_dead_obs_link_stays_empty(self):
        response = self.client.get(reverse("timer_overlay", args=[uuid.uuid4()]))

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.content, b"")

    def test_server_error_page_is_empty_for_obs(self):
        self.client.raise_request_exception = False
        with patch("app.views.pages.render", side_effect=RuntimeError("boom")):
            page = self.client.get(reverse("about"))
        with patch("app.views.timer.get_object_or_404", side_effect=RuntimeError("boom")):
            overlay = self.client.get(reverse("timer_overlay", args=[uuid.uuid4()]))

        self.assertContains(page, "Etwas ist schiefgelaufen", status_code=500)
        self.assertEqual((overlay.status_code, overlay.content), (500, b""))


class LegalPagesTests(TestCase):
    def test_imprint_is_publicly_accessible(self):
        response = self.client.get(reverse("imprint"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "DDG")

    def test_privacy_policy_is_publicly_accessible(self):
        response = self.client.get(reverse("privacy_policy"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "sessionid")
        self.assertContains(response, "csrftoken")

    def test_legal_pages_have_no_placeholders(self):
        for name in ("imprint", "privacy_policy"):
            self.assertNotContains(self.client.get(reverse(name)), "placeholder")

    def test_analytics_sends_only_the_page_name_and_skips_account_and_overlays(self):
        user = get_user_model().objects.create_user("analytics-user", password="test-password")
        self.client.force_login(user)
        overlay = TimerOverlay.objects.create(owner=user, name="Secret title")

        page = self.client.get(reverse("timer_manage", args=[overlay.pk]))
        self.assertContains(page, 'data-path="/timer_manage"')
        self.assertNotContains(self.client.get(reverse("account_settings")), "yf-analytics.js")
        public = self.client.get(reverse("timer_overlay", args=[overlay.public_token]))
        self.assertEqual(public.status_code, 200)
        self.assertNotContains(public, "yf-analytics.js")


class DemoViewTests(TestCase):
    def test_demo_is_public_and_contains_every_interactive_preview(self):
        response = self.client.get(reverse("demo"))

        self.assertEqual(response.status_code, 200)
        for card in ("spotify", "twitch-goal", "winchallenge", "timer", "score"):
            self.assertContains(response, f'data-demo-card="{card}"')
        self.assertContains(response, 'data-demo-style="neon"', count=4)
        self.assertContains(response, "data-demo-progress")
        self.assertContains(response, 'data-demo-action="toggle"')
        for name in ("timer_create", "score_create"):
            self.assertContains(response, f'href="{reverse("signup")}?next={reverse(name)}"')

    def test_demo_signup_actions_return_to_selected_editor(self):
        response = self.client.get(reverse("demo"))

        self.assertContains(
            response,
            f'href="{reverse("signup")}?next={reverse("spotify_create")}"',
        )
        self.assertContains(
            response,
            f'href="{reverse("signup")}?next={reverse("winchallenge_create")}"',
        )

    def test_demo_is_available_in_english(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"

        response = self.client.get(reverse("demo"))

        self.assertContains(response, "Build a sample overlay in seconds")
        self.assertContains(response, "Every change updates the preview immediately.")

    def test_demo_has_breadcrumb_and_unique_meta_description(self):
        response = self.client.get(reverse("demo"))

        self.assertContains(response, 'class="breadcrumbs"')
        self.assertContains(response, 'aria-current="page">Interaktive Demo')
        self.assertContains(response, "Twitch-Ziel")


class DiscoverabilityTests(TestCase):
    def test_robots_file_keeps_private_workspaces_out_of_search(self):
        response = self.client.get(reverse("robots_txt"))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "text/plain; charset=utf-8")
        self.assertIn("Disallow: /accounts/", content)
        self.assertIn("Disallow: /control/", content)
        self.assertIn("Disallow: /overlays/", content)
        self.assertIn("Disallow: /goals/", content)
        self.assertIn("Disallow: /scores/", content)
        self.assertIn("Disallow: /spotify/", content)
        self.assertIn("Disallow: /timers/", content)
        self.assertIn("Disallow: /winchallenges/", content)
        self.assertIn("Sitemap: http://testserver/sitemap.xml", content)

    def test_root_icon_paths_serve_app_icons(self):
        expected = (
            ("/favicon.ico", "image/x-icon"),
            ("/favicon.svg", "image/svg+xml"),
            ("/apple-touch-icon.png", "image/png"),
        )
        for path, content_type in expected:
            with self.subTest(path=path):
                response = self.client.get(path)

                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], content_type)
                self.assertEqual(response["Access-Control-Allow-Origin"], "*")
                self.assertGreater(len(response.content), 0)

    def test_sitemap_contains_only_public_marketing_pages(self):
        response = self.client.get(reverse("sitemap"))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/xml; charset=utf-8")
        self.assertIn("<loc>http://testserver/</loc>", content)
        self.assertIn("<loc>http://testserver/demo/</loc>", content)
        self.assertIn("<loc>http://testserver/about/</loc>", content)
        self.assertNotIn("/accounts/", content)
        self.assertNotIn("/spotify/", content)

    def test_private_workspace_uses_noindex_and_breadcrumbs(self):
        user = User.objects.create_user(username="private-owner")
        self.client.force_login(user)

        response = self.client.get(reverse("overlay_dashboard"))

        self.assertContains(response, '<meta name="robots" content="noindex, nofollow">')
        self.assertContains(response, 'class="breadcrumbs"')
        self.assertNotContains(response, '<link rel="canonical"')


class AuthenticationAccessibilityTests(TestCase):
    def test_invalid_login_exposes_linked_error_summary(self):
        response = self.client.post(reverse("login"), {"username": "", "password": ""})

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="auth-error-summary" role="alert"')
        self.assertContains(response, 'href="#id_username"')
        self.assertContains(response, 'id="id_username_error"')
        self.assertContains(response, 'aria-invalid="true"')
        self.assertContains(response, 'aria-describedby="id_username_error"')
        self.assertContains(response, "data-error-summary")

    def test_auth_pages_share_the_yfserver_sign_in_layout(self):
        pages = (
            "login",
            "signup",
            "password_reset",
            "password_reset_done",
            "password_reset_complete",
        )

        for name in pages:
            with self.subTest(page=name):
                response = self.client.get(reverse(name))

                self.assertEqual(response.status_code, 200)
                self.assertContains(response, '<body class="yf-page yf-auth">')
                self.assertContains(response, '<h1 id="auth-title"')
                self.assertNotContains(response, 'class="site-header"')


class AboutViewTests(TestCase):
    def test_about_page_describes_products_and_links_to_tools(self):
        response = self.client.get(reverse("about"))

        self.assertContains(response, "Tools für Streams mit deiner Handschrift")
        self.assertContains(response, "Acht Tools, ein einheitlicher Workflow")
        dashboard_url = reverse("overlay_dashboard")
        for anchor in (
            "spotify",
            "winchallenge",
            "timer",
            "twitch-goal",
            "chat",
            "score",
            "scene",
        ):
            self.assertContains(response, f'href="{dashboard_url}#{anchor}-overlays"')

    def test_about_page_is_available_in_english(self):
        self.client.cookies[settings.LANGUAGE_COOKIE_NAME] = "en"

        response = self.client.get(reverse("about"))
        content = response.content.decode()

        self.assertContains(response, "Tools for streams that feel like yours")
        self.assertContains(response, "Made to stay out of your way")
        self.assertIn('<html lang="en">', content)


class OverlayDashboardTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="list-owner")
        self.client.force_login(self.user)

    CREATE_URL_NAMES = (
        "spotify_create",
        "winchallenge_create",
        "score_create",
        "timer_create",
        "twitch_goal_create",
        "scene_create",
        "chat_create",
        "twitch_alert_create",
    )

    def test_empty_dashboard_offers_starter_grid_instead_of_empty_sections(self):
        response = self.client.get(reverse("overlay_dashboard"))
        content = response.content.decode()

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="dashboard-starter"')
        self.assertContains(response, "Wähle dein erstes Overlay")
        for url_name in self.CREATE_URL_NAMES:
            self.assertEqual(content.count(f'href="{reverse(url_name)}"'), 1)
        self.assertNotContains(response, "data-dashboard-section")
        self.assertNotContains(response, 'class="dashboard-empty"')
        self.assertNotContains(response, 'class="dashboard-jumps"')
        self.assertNotContains(response, "data-dashboard-search-input")
        self.assertContains(response, 'class="dashboard-transfer"')

    def test_dashboard_with_one_overlay_shows_every_category_section(self):
        TimerOverlay.objects.create(owner=self.user, name="Starting Soon")

        response = self.client.get(reverse("overlay_dashboard"))
        content = response.content.decode()

        self.assertNotContains(response, 'class="dashboard-starter"')
        self.assertContains(response, "data-dashboard-section", count=10)
        self.assertContains(response, 'class="dashboard-empty"', count=9)
        self.assertContains(response, 'class="dashboard-jumps"')
        for url_name in self.CREATE_URL_NAMES:
            self.assertEqual(content.count(f'href="{reverse(url_name)}"'), 1)

    def test_dashboard_shows_saved_overlays_from_all_tools(self):
        spotify_overlay = SpotifyOverlay.objects.create(owner=self.user, name="Stream Music")
        challenge = WinChallenge.objects.create(owner=self.user, title="Road to Diamond")
        score_overlay = ScoreOverlay.objects.create(owner=self.user, name="Match Score")
        timer = TimerOverlay.objects.create(owner=self.user, name="Starting Soon")
        goal = TwitchGoalOverlay.objects.create(owner=self.user, name="Road to Partner")

        response = self.client.get(reverse("overlay_dashboard"))

        self.assertContains(response, spotify_overlay.display_name)
        self.assertContains(response, challenge.display_title)
        self.assertContains(response, score_overlay.display_name)
        self.assertContains(response, timer.display_name)
        self.assertContains(response, goal.display_name)
        self.assertContains(response, "spotify-dashboard-preview")
        self.assertContains(response, "challenge-dashboard-preview")
        self.assertContains(response, "score-dashboard-preview")
        self.assertContains(response, "timer-dashboard-preview")
        self.assertContains(response, "goal-dashboard-preview")
        self.assertContains(response, reverse("spotify_duplicate", args=[spotify_overlay.pk]))
        self.assertContains(response, reverse("spotify_export", args=[spotify_overlay.pk]))
        self.assertContains(response, reverse("spotify_renew_obs_link", args=[spotify_overlay.pk]))
        self.assertContains(response, reverse("winchallenge_duplicate", args=[challenge.pk]))
        self.assertContains(response, reverse("winchallenge_export", args=[challenge.pk]))
        self.assertContains(response, reverse("winchallenge_renew_obs_link", args=[challenge.pk]))
        self.assertContains(response, reverse("score_duplicate", args=[score_overlay.pk]))
        self.assertContains(response, reverse("score_export", args=[score_overlay.pk]))
        self.assertContains(response, reverse("score_renew_obs_link", args=[score_overlay.pk]))
        self.assertContains(response, reverse("timer_duplicate", args=[timer.pk]))
        self.assertContains(response, reverse("timer_export", args=[timer.pk]))
        self.assertContains(response, reverse("timer_renew_obs_link", args=[timer.pk]))
        self.assertContains(response, reverse("twitch_goal_duplicate", args=[goal.pk]))
        self.assertContains(response, reverse("twitch_goal_export", args=[goal.pk]))
        self.assertContains(response, reverse("twitch_goal_renew_obs_link", args=[goal.pk]))
        self.assertContains(response, "OBS-Link erneuern", count=5)
        self.assertContains(response, reverse("overlay_import"))
        self.assertContains(response, 'enctype="multipart/form-data"')
        self.assertEqual(response.context["overlay_count"], 5)

    def test_legacy_overview_urls_redirect_to_dashboard_sections(self):
        self.assertRedirects(
            self.client.get(reverse("spotify_list")),
            f"{reverse('overlay_dashboard')}#spotify-overlays",
            fetch_redirect_response=False,
        )
        self.assertRedirects(
            self.client.get(reverse("winchallenge_list")),
            f"{reverse('overlay_dashboard')}#winchallenge-overlays",
            fetch_redirect_response=False,
        )
        self.assertRedirects(
            self.client.get(reverse("timer_list")),
            f"{reverse('overlay_dashboard')}#timer-overlays",
            fetch_redirect_response=False,
        )
        self.assertRedirects(
            self.client.get(reverse("score_list")),
            f"{reverse('overlay_dashboard')}#score-overlays",
            fetch_redirect_response=False,
        )
        self.assertRedirects(
            self.client.get(reverse("twitch_goal_list")),
            f"{reverse('overlay_dashboard')}#twitch-goal-overlays",
            fetch_redirect_response=False,
        )


class OverlayAssetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="asset-owner")
        self.client.force_login(self.user)
        self.media_settings = override_settings(
            STORAGES={
                "default": {
                    "BACKEND": "django.core.files.storage.InMemoryStorage",
                },
                "staticfiles": {
                    "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
                },
            }
        )
        self.media_settings.enable()
        self.addCleanup(self.media_settings.disable)

    def test_branding_asset_selects_render_a_disabled_empty_choice(self):
        editor_forms = (
            WinChallengeCreateForm(asset_owner=self.user),
            SpotifyOverlayForm(asset_owner=self.user),
            ScoreOverlayForm(asset_owner=self.user),
            TimerOverlayForm(asset_owner=self.user),
        )

        for form in editor_forms:
            with self.subTest(form=form.__class__.__name__):
                for field_name in ("font_asset", "logo_asset", "background_asset"):
                    field = form.fields[field_name]
                    choices = list(field.widget.choices)

                    self.assertEqual(len(choices), 1)
                    self.assertEqual(choices[0][0], "")
                    self.assertTrue(str(choices[0][1]))
                    self.assertTrue(field.widget.attrs["disabled"])
                    self.assertEqual(field.widget.attrs["aria-disabled"], "true")

    def test_branding_asset_select_is_enabled_when_matching_assets_exist(self):
        image = OverlayAsset.objects.create(
            owner=self.user,
            name="Available logo",
            kind=OverlayAsset.KIND_IMAGE,
            file="overlay-assets/available/logo.png",
        )
        form = SpotifyOverlayForm(asset_owner=self.user)

        for field_name in ("logo_asset", "background_asset"):
            field = form.fields[field_name]
            choice_values = [str(value) for value, _label in field.widget.choices]

            self.assertNotIn("disabled", field.widget.attrs)
            self.assertEqual(choice_values, ["", str(image.pk)])

    def test_valid_image_and_font_uploads_are_private_to_the_owner(self):
        image_response = self.client.post(
            reverse("overlay_asset_upload"),
            {
                "asset-name": "Channel logo",
                "asset-kind": OverlayAsset.KIND_IMAGE,
                "asset-file": uploaded_png(),
                "next": reverse("spotify_create"),
            },
        )
        font_response = self.client.post(
            reverse("overlay_asset_upload"),
            {
                "asset-name": "Stream font",
                "asset-kind": OverlayAsset.KIND_FONT,
                "asset-file": SimpleUploadedFile(
                    "stream.woff2",
                    b"wOF2" + (b"\0" * 64),
                    content_type="font/woff2",
                ),
                "next": reverse("timer_create"),
            },
        )

        self.assertRedirects(image_response, reverse("spotify_create"))
        self.assertRedirects(font_response, reverse("timer_create"))
        self.assertEqual(
            set(OverlayAsset.objects.values_list("owner", "kind")),
            {
                (self.user.pk, OverlayAsset.KIND_IMAGE),
                (self.user.pk, OverlayAsset.KIND_FONT),
            },
        )

    def test_invalid_or_mismatched_upload_is_rejected(self):
        response = self.client.post(
            reverse("overlay_asset_upload"),
            {
                "asset-name": "Unsafe logo",
                "asset-kind": OverlayAsset.KIND_IMAGE,
                "asset-file": SimpleUploadedFile(
                    "unsafe.svg",
                    b"<svg><script>alert(1)</script></svg>",
                    content_type="image/svg+xml",
                ),
            },
        )

        self.assertRedirects(response, reverse("overlay_dashboard"))
        self.assertFalse(OverlayAsset.objects.exists())

    def test_asset_file_uses_token_url_and_safe_response_headers(self):
        self.client.post(
            reverse("overlay_asset_upload"),
            {
                "asset-name": "OBS logo",
                "asset-kind": OverlayAsset.KIND_IMAGE,
                "asset-file": uploaded_png(),
            },
        )
        asset = OverlayAsset.objects.get()
        self.client.logout()

        response = self.client.get(asset.public_url)
        content = b"".join(response.streaming_content)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertEqual(response["Cache-Control"], "public, max-age=31536000, immutable")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertTrue(content.startswith(b"\x89PNG"))

    def test_asset_from_another_account_cannot_be_selected(self):
        other_user = User.objects.create_user(username="other-asset-owner")
        foreign_asset = OverlayAsset.objects.create(
            owner=other_user,
            name="Foreign logo",
            kind=OverlayAsset.KIND_IMAGE,
            file="overlay-assets/foreign/logo.png",
        )
        overlay = SpotifyOverlay.objects.create(owner=self.user, name="Owned overlay")
        response = self.client.post(
            reverse("spotify_autosave", args=[overlay.pk]),
            {
                "name": overlay.name,
                "canvas_width": overlay.canvas_width,
                "canvas_height": overlay.canvas_height,
                "background_color": overlay.background_color,
                "background_opacity": overlay.background_opacity,
                "border_color": overlay.border_color,
                "border_width": overlay.border_width,
                "corner_radius": overlay.corner_radius,
                "elements": json.dumps(overlay.elements),
                "logo_asset": foreign_asset.pk,
            },
        )

        overlay.refresh_from_db()
        self.assertEqual(response.status_code, 400)
        self.assertIsNone(overlay.logo_asset)

    def test_uploaded_branding_is_available_in_editor_and_public_state(self):
        self.client.post(
            reverse("overlay_asset_upload"),
            {
                "asset-name": "Public logo",
                "asset-kind": OverlayAsset.KIND_IMAGE,
                "asset-file": uploaded_png(),
            },
        )
        self.client.post(
            reverse("overlay_asset_upload"),
            {
                "asset-name": "Public font",
                "asset-kind": OverlayAsset.KIND_FONT,
                "asset-file": SimpleUploadedFile(
                    "public.woff",
                    b"wOFF" + (b"\0" * 64),
                    content_type="font/woff",
                ),
            },
        )
        logo = OverlayAsset.objects.get(kind=OverlayAsset.KIND_IMAGE)
        font = OverlayAsset.objects.get(kind=OverlayAsset.KIND_FONT)
        overlay = SpotifyOverlay.objects.create(
            owner=self.user,
            name="Branded",
            font_family=SpotifyOverlay.FONT_GEORGIA,
            logo_asset=logo,
            background_asset=logo,
            font_asset=font,
        )

        editor_response = self.client.get(reverse("spotify_manage", args=[overlay.pk]))
        public_response = self.client.get(reverse("spotify_overlay", args=[overlay.public_token]))
        state_response = self.client.get(
            reverse("spotify_overlay_state", args=[overlay.public_token])
        )

        self.assertContains(editor_response, "Public logo")
        self.assertContains(editor_response, "Georgia")
        self.assertContains(editor_response, logo.public_url)
        self.assertContains(editor_response, font.public_url)
        self.assertContains(public_response, logo.public_url)
        self.assertContains(public_response, font.public_url)
        self.assertEqual(state_response.json()["logo_url"], logo.public_url)
        self.assertEqual(
            state_response.json()["background_image_url"],
            logo.public_url,
        )
        self.assertEqual(state_response.json()["font_url"], font.public_url)
        self.assertEqual(
            state_response.json()["font_family"],
            SpotifyOverlay.FONT_GEORGIA,
        )


def png_header_only(width, height):
    """A PNG that only declares its size, so huge dimensions cost no memory."""

    def chunk(kind, data):
        checksum = struct.pack(">I", zlib.crc32(kind + data))
        return struct.pack(">I", len(data)) + kind + data + checksum

    header = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IEND", b"")


class UploadValidatorTests(SimpleTestCase):
    def assert_rejected(self, uploaded_file, kind):
        with self.assertRaises(ValidationError):
            upload_validators.validate_overlay_asset(uploaded_file, kind)

    def image_bytes(self, image_format="PNG", size=(4, 4)):
        buffer = BytesIO()
        Image.new("RGB", size, (20, 184, 166)).save(buffer, format=image_format)
        return buffer.getvalue()

    def test_valid_images_are_accepted_and_rewound(self):
        for name, image_format in (
            ("logo.png", "PNG"),
            ("logo.JPG", "JPEG"),
            ("logo.jpeg", "JPEG"),
            ("logo.webp", "WEBP"),
            ("logo.gif", "GIF"),
        ):
            with self.subTest(name=name):
                uploaded = SimpleUploadedFile(name, self.image_bytes(image_format))
                upload_validators.validate_overlay_asset(uploaded, "image")
                self.assertEqual(uploaded.tell(), 0)

    def test_unknown_asset_kind_is_rejected(self):
        self.assert_rejected(SimpleUploadedFile("logo.png", self.image_bytes()), "script")

    def test_image_with_disallowed_extension_is_rejected(self):
        for name in ("logo.bmp", "logo.svg", "logo.png.html", "logo", "logo.exe"):
            with self.subTest(name=name):
                self.assert_rejected(SimpleUploadedFile(name, self.image_bytes()), "image")

    def test_image_content_must_match_an_allowed_format(self):
        for content in (
            self.image_bytes("BMP"),
            b"<svg onload=alert(1)></svg>",
            b"",
            b"\x89PNG\r\n\x1a\n" + b"\0" * 32,
        ):
            with self.subTest(content=content[:12]):
                self.assert_rejected(SimpleUploadedFile("logo.png", content), "image")

    def test_truncated_image_is_rejected(self):
        content = self.image_bytes(size=(64, 64))
        self.assert_rejected(SimpleUploadedFile("logo.png", content[:-20]), "image")

    def test_oversized_image_file_is_rejected_before_parsing(self):
        uploaded = SimpleUploadedFile("logo.png", self.image_bytes())
        uploaded.size = upload_validators.MAX_IMAGE_BYTES + 1

        with patch("app.upload_validators.Image.open") as image_open:
            self.assert_rejected(uploaded, "image")

        image_open.assert_not_called()

    def test_image_dimensions_above_the_pixel_limit_are_rejected(self):
        uploaded = SimpleUploadedFile("huge.png", png_header_only(4001, 4001))

        self.assert_rejected(uploaded, "image")

    def test_decompression_bomb_dimensions_are_rejected(self):
        # Far above Pillow's own bomb threshold, which raises a non-OSError error.
        uploaded = SimpleUploadedFile("bomb.png", png_header_only(50_000, 50_000))

        self.assert_rejected(uploaded, "image")

    def test_valid_fonts_are_accepted_and_rewound(self):
        for name, signature in (
            ("font.woff", b"wOFF"),
            ("font.woff2", b"wOF2"),
            ("font.ttf", b"\x00\x01\x00\x00"),
            ("font.TTF", b"true"),
            ("font.otf", b"OTTO"),
        ):
            with self.subTest(name=name):
                uploaded = SimpleUploadedFile(name, signature + b"\0" * 32)
                upload_validators.validate_overlay_asset(uploaded, "font")
                self.assertEqual(uploaded.tell(), 0)

    def test_font_with_wrong_extension_or_signature_is_rejected(self):
        for name, content in (
            ("font.svg", b"wOF2" + b"\0" * 32),
            ("font.exe", b"MZ\x90\x00" + b"\0" * 32),
            ("font.woff2", b"wOFF" + b"\0" * 32),
            ("font.otf", b"<html><script>"),
            ("font.ttf", b"tr"),
            ("font.woff", b""),
        ):
            with self.subTest(name=name, content=content[:8]):
                self.assert_rejected(SimpleUploadedFile(name, content), "font")

    def test_oversized_font_is_rejected(self):
        uploaded = SimpleUploadedFile("font.woff2", b"wOF2" + b"\0" * 32)
        uploaded.size = upload_validators.MAX_FONT_BYTES + 1

        self.assert_rejected(uploaded, "font")

    def test_content_type_is_derived_from_allowed_extensions_only(self):
        self.assertEqual(upload_validators.asset_content_type("LOGO.PNG"), "image/png")
        self.assertEqual(upload_validators.asset_content_type("font.woff2"), "font/woff2")
        for name in ("page.html", "image.svg", "noextension"):
            with self.subTest(name=name):
                self.assertEqual(
                    upload_validators.asset_content_type(name), "application/octet-stream"
                )


@override_settings(NEXORA_OAUTH_TOKEN_ENCRYPTION_KEY="", SPOTIFY_TOKEN_ENCRYPTION_KEY="")
class EncryptedTextFieldTests(TestCase):
    key_a = Fernet.generate_key().decode()
    key_b = Fernet.generate_key().decode()

    def setUp(self):
        self.field = EncryptedTextField()

    def test_values_are_encrypted_with_a_prefix_and_round_trip(self):
        stored = self.field.get_prep_value("secret-token")

        self.assertTrue(stored.startswith(ENCRYPTED_VALUE_PREFIX))
        self.assertNotIn("secret-token", stored)
        self.assertEqual(self.field.from_db_value(stored, None, None), "secret-token")
        self.assertEqual(self.field.to_python(stored), "secret-token")

    def test_empty_values_are_stored_unencrypted(self):
        for value in ("", None):
            with self.subTest(value=value):
                self.assertEqual(self.field.get_prep_value(value), value)
                self.assertEqual(self.field.from_db_value(value, None, None), value)

    def test_already_encrypted_values_are_not_encrypted_twice(self):
        stored = self.field.get_prep_value("secret-token")
        resaved = self.field.get_prep_value(stored)

        self.assertEqual(self.field.from_db_value(resaved, None, None), "secret-token")

    def test_legacy_plaintext_rows_are_still_readable(self):
        connection = SpotifyConnection.objects.create(owner=User.objects.create_user("legacy"))
        with database_connection.cursor() as cursor:
            cursor.execute(
                f"UPDATE {SpotifyConnection._meta.db_table} SET access_token = %s WHERE id = %s",
                ["plain-legacy-token", connection.pk],
            )

        connection.refresh_from_db()
        self.assertEqual(connection.access_token, "plain-legacy-token")

    def test_key_precedence_and_secret_key_fallback(self):
        cases = (
            ({"NEXORA_OAUTH_TOKEN_ENCRYPTION_KEY": f"  {self.key_a}  "}, self.key_a),
            ({"SPOTIFY_TOKEN_ENCRYPTION_KEY": self.key_b}, self.key_b),
        )
        for overrides, expected_key in cases:
            with self.subTest(overrides=list(overrides)), override_settings(**overrides):
                stored = self.field.get_prep_value("secret-token")
                ciphertext = stored.removeprefix(ENCRYPTED_VALUE_PREFIX).encode()
                self.assertEqual(Fernet(expected_key).decrypt(ciphertext), b"secret-token")

        with override_settings(SECRET_KEY="fallback-secret"):
            stored = self.field.get_prep_value("secret-token")
        fallback_key = base64.urlsafe_b64encode(hashlib.sha256(b"fallback-secret").digest())
        ciphertext = stored.removeprefix(ENCRYPTED_VALUE_PREFIX).encode()
        self.assertEqual(Fernet(fallback_key).decrypt(ciphertext), b"secret-token")

    def test_changed_key_raises_improperly_configured_without_leaking(self):
        with override_settings(NEXORA_OAUTH_TOKEN_ENCRYPTION_KEY=self.key_a):
            stored = self.field.get_prep_value("secret-token")

        with override_settings(NEXORA_OAUTH_TOKEN_ENCRYPTION_KEY=self.key_b):
            with self.assertRaises(ImproperlyConfigured) as raised:
                self.field.from_db_value(stored, None, None)

        self.assertNotIn("secret-token", str(raised.exception))
        self.assertNotIn(self.key_a, str(raised.exception))

    def test_corrupted_ciphertext_raises_improperly_configured(self):
        for stored in (
            f"{ENCRYPTED_VALUE_PREFIX}garbage",
            f"{ENCRYPTED_VALUE_PREFIX}",
            f"{ENCRYPTED_VALUE_PREFIX}ü-not-ascii",
        ):
            with self.subTest(stored=stored):
                with self.assertRaises(ImproperlyConfigured):
                    self.field.from_db_value(stored, None, None)

    def test_invalid_configured_key_raises_improperly_configured(self):
        for key in ("too-short", "ü" * 44, "=" * 44):
            with self.subTest(key=key), override_settings(NEXORA_OAUTH_TOKEN_ENCRYPTION_KEY=key):
                with self.assertRaises(ImproperlyConfigured):
                    self.field.get_prep_value("secret-token")


class OverlayImportValidationTests(TestCase):
    """Crafted import files must be rejected with a form error, never a 500."""

    models = (SpotifyOverlay, TimerOverlay, ScoreOverlay, WinChallenge, TwitchGoalOverlay)

    def setUp(self):
        self.user = User.objects.create_user(username="import-owner")
        self.other_user = User.objects.create_user(username="import-victim")
        self.client.force_login(self.user)
        self.score = ScoreOverlay.objects.create(owner=self.other_user, name="Score")
        participants = [
            ScoreParticipant.objects.create(overlay=self.score, name="Alice", sort_order=0),
            ScoreParticipant.objects.create(overlay=self.score, name="Bob", sort_order=1),
        ]
        self.score.elements = score_elements_for_layout(participants, self.score.layout_mode)
        self.score.save()
        self.challenge = WinChallenge.objects.create(owner=self.other_user, title="Challenge")
        WinChallengeGame.objects.create(challenge=self.challenge, name="Rocket League")
        self.exports = {
            "spotify": SpotifyOverlay.objects.create(owner=self.other_user, name="Music"),
            "timer": TimerOverlay.objects.create(owner=self.other_user, name="Timer"),
            "score": self.score,
            "winchallenge": self.challenge,
            "twitch_goal": TwitchGoalOverlay.objects.create(owner=self.other_user, name="Goal"),
        }

    def export(self, overlay_type):
        return overlay_transfer.export_payload(self.exports[overlay_type])

    def owned_counts(self):
        return [model.objects.filter(owner=self.user).count() for model in self.models]

    def post_import(self, content):
        if not isinstance(content, bytes):
            content = json.dumps(content).encode()
        upload = SimpleUploadedFile("import.json", content, content_type="application/json")
        return self.client.post(reverse("overlay_import"), {"overlay_file": upload})

    def assert_import_rejected(self, content):
        before = self.owned_counts()
        response = self.post_import(content)
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.owned_counts(), before)
        return response

    def test_every_type_round_trips_as_a_new_owned_overlay(self):
        for overlay_type in self.exports:
            with self.subTest(overlay_type=overlay_type):
                response = self.post_import(self.export(overlay_type))
                self.assertEqual(response.status_code, 302)

        self.assertEqual(self.owned_counts(), [1, 1, 1, 1, 1])

    def test_utf8_bom_is_accepted(self):
        content = "﻿".encode() + json.dumps(self.export("timer")).encode()

        self.assertEqual(self.post_import(content).status_code, 302)

    def test_files_that_are_not_a_json_object_are_rejected(self):
        for content in (
            b"[]",
            b'"text"',
            b"null",
            b"42",
            b"\xff\xfe\x00broken",
            b"{'single': 'quotes'}",
            b"[" * 50_000 + b"]" * 50_000,
        ):
            with self.subTest(content=content[:16]):
                self.assert_import_rejected(content)

    def test_oversized_file_is_rejected(self):
        payload = self.export("timer")
        payload["overlay"]["label"] = "x" * overlay_transfer.MAX_IMPORT_BYTES

        self.assert_import_rejected(payload)

    def test_envelope_must_match_exactly(self):
        def mutated(**changes):
            payload = self.export("spotify")
            for key, value in changes.items():
                if value is KeyError:
                    payload.pop(key)
                else:
                    payload[key] = value
            return payload

        for payload in (
            mutated(format="other-app"),
            mutated(version=2),
            mutated(version="1"),
            mutated(type="admin"),
            mutated(type=["spotify"]),
            mutated(type={"name": "spotify"}),
            mutated(type=None),
            mutated(overlay=KeyError),
            mutated(owner=self.user.pk),
            mutated(overlay=["not", "an", "object"]),
            mutated(overlay="text"),
        ):
            with self.subTest(payload={k: v for k, v in payload.items() if k != "overlay"}):
                self.assert_import_rejected(payload)

    def test_overlay_fields_must_match_exactly(self):
        for overlay_type in self.exports:
            for extra in ({"owner": self.other_user.pk}, {"public_token": "x"}, {"id": 1}):
                with self.subTest(overlay_type=overlay_type, extra=extra):
                    payload = self.export(overlay_type)
                    payload["overlay"].update(extra)
                    self.assert_import_rejected(payload)

    def test_imported_assets_and_runtime_state_cannot_be_smuggled_in(self):
        logo = OverlayAsset.objects.create(
            owner=self.other_user,
            name="Private logo",
            kind=OverlayAsset.KIND_IMAGE,
            file="overlay-assets/import-victim/logo.png",
        )
        asset_payload = self.export("spotify")
        asset_payload["overlay"]["logo_asset"] = logo.pk
        goal_payload = self.export("twitch_goal")
        goal_payload["overlay"]["campaign_baseline"] = 5

        self.assert_import_rejected(asset_payload)
        self.assert_import_rejected(goal_payload)

    def test_invalid_field_values_are_rejected(self):
        cases = (
            ("spotify", {"background_color": "javascript:alert(1)"}),
            ("spotify", {"elements": [{"id": "x", "type": "script"}]}),
            ("spotify", {"elements": "not a list"}),
            ("timer", {"duration_seconds": "300"}),
            ("timer", {"duration_seconds": -5}),
            ("timer", {"mode": "sideways"}),
            ("twitch_goal", {"target_value": 0}),
            ("winchallenge", {"games_per_page": 99}),
            ("score", {"canvas_width": "wide"}),
        )

        for overlay_type, changes in cases:
            with self.subTest(overlay_type=overlay_type, changes=changes):
                payload = self.export(overlay_type)
                payload["overlay"].update(changes)
                self.assert_import_rejected(payload)

    def test_score_elements_of_the_wrong_shape_are_rejected(self):
        for elements in ("text", 42, None, ["text"], [None], [{"participant_id": ["x"]}]):
            with self.subTest(elements=elements):
                payload = self.export("score")
                payload["overlay"]["elements"] = elements
                self.assert_import_rejected(payload)

    def test_score_participant_lists_of_the_wrong_shape_are_rejected(self):
        valid = self.export("score")["participants"]
        cases = (
            "not a list",
            {"public_id": "x"},
            valid[:1],
            valid * 5,
            ["text", "text"],
            [None, None],
            [valid[0], {**valid[1], "public_id": valid[0]["public_id"]}],
            [valid[0], {key: value for key, value in valid[1].items() if key != "public_id"}],
            [valid[0], {**valid[1], "score": 10**9}],
            [valid[0], {**valid[1], "overlay": self.score.pk}],
            [valid[0], {**valid[1], "accent_color": "red"}],
        )

        for participants in cases:
            with self.subTest(participants=participants):
                payload = self.export("score")
                payload["participants"] = participants
                self.assert_import_rejected(payload)

    def test_winchallenge_game_lists_of_the_wrong_shape_are_rejected(self):
        game = self.export("winchallenge")["games"][0]
        cases = (
            "not a list",
            [game] * (WinChallenge.MAX_GAMES + 1),
            ["text"],
            [None],
            [{**game, "challenge": self.challenge.pk}],
            [{**game, "wins": -1}],
            [{**game, "target_wins": "many"}],
        )

        for games in cases:
            with self.subTest(games=games if len(str(games)) < 80 else "many"):
                payload = self.export("winchallenge")
                payload["games"] = games
                self.assert_import_rejected(payload)

    def test_invalid_child_rows_roll_back_the_parent_overlay(self):
        score_payload = self.export("score")
        score_payload["participants"][1]["name"] = ""
        challenge_payload = self.export("winchallenge")
        challenge_payload["games"].append({"name": "", "wins": 0, "target_wins": 1})

        self.assert_import_rejected(score_payload)
        self.assert_import_rejected(challenge_payload)

    def test_imported_participant_ids_never_reuse_existing_ones(self):
        response = self.post_import(self.export("score"))

        imported = ScoreOverlay.objects.get(owner=self.user)
        original_ids = set(self.score.participants.values_list("public_id", flat=True))
        imported_ids = set(imported.participants.values_list("public_id", flat=True))
        self.assertEqual(response.status_code, 302)
        self.assertFalse(original_ids & imported_ids)
        self.assertEqual(
            {element["participant_id"] for element in imported.elements} - {None},
            {str(public_id) for public_id in imported_ids},
        )


class OverlayVersionTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="version-owner")
        self.client.force_login(self.user)
        self.spotify = SpotifyOverlay.objects.create(owner=self.user, name="Original")

    def spotify_form_data(self, **updates):
        data = {
            field_name: (
                getattr(self.spotify, field_name)
                if getattr(self.spotify, field_name) is not None
                else ""
            )
            for field_name in SpotifyOverlayForm.Meta.fields
        }
        data["elements"] = json.dumps(self.spotify.elements)
        data.update(updates)
        return data

    def test_editor_creates_baseline_and_autosave_keeps_distinct_versions(self):
        manage_response = self.client.get(reverse("spotify_manage", args=[self.spotify.pk]))
        changed_response = self.client.post(
            reverse("spotify_autosave", args=[self.spotify.pk]),
            self.spotify_form_data(name="Changed"),
        )
        duplicate_response = self.client.post(
            reverse("spotify_autosave", args=[self.spotify.pk]),
            self.spotify_form_data(name="Changed"),
        )

        self.assertContains(manage_response, "overlay-version-history")
        self.assertEqual(changed_response.status_code, 200)
        self.assertEqual(duplicate_response.status_code, 200)
        self.assertEqual(overlay_versions.versions_for(self.spotify).count(), 2)

    def test_restore_recovers_overlay_and_branding_state(self):
        logo = OverlayAsset.objects.create(
            owner=self.user,
            name="Logo",
            kind=OverlayAsset.KIND_IMAGE,
            file="overlay-assets/version-owner/logo.png",
        )
        baseline, _ = overlay_versions.record_version(
            self.spotify,
            OverlayVersion.REASON_CREATED,
        )
        self.spotify.name = "Changed"
        self.spotify.font_family = SpotifyOverlay.FONT_GEORGIA
        self.spotify.logo_asset = logo
        self.spotify.save()
        overlay_versions.record_version(self.spotify)

        response = self.client.post(
            reverse(
                "overlay_version_restore",
                args=["spotify", self.spotify.pk, baseline.pk],
            )
        )

        self.spotify.refresh_from_db()
        self.assertRedirects(
            response,
            reverse("spotify_manage", args=[self.spotify.pk]),
        )
        self.assertEqual(self.spotify.name, "Original")
        self.assertEqual(self.spotify.font_family, SpotifyOverlay.FONT_SYSTEM)
        self.assertIsNone(self.spotify.logo_asset)
        self.assertEqual(overlay_versions.versions_for(self.spotify).count(), 3)

    def test_live_score_changes_do_not_fill_the_history(self):
        challenge = WinChallenge.objects.create(owner=self.user, title="First")
        game = WinChallengeGame.objects.create(challenge=challenge, name="Rocket League")
        score, alice, _bob = self.create_score_overlay()
        overlay_versions.record_version(challenge, OverlayVersion.REASON_CREATED)
        overlay_versions.record_version(score, OverlayVersion.REASON_CREATED)

        for _index in range(3):
            self.client.post(
                reverse("winchallenge_game_wins", args=[challenge.pk, game.pk]), {"delta": 1}
            )
            self.client.post(
                reverse("score_participant_score", args=[score.pk, alice.public_id]), {"delta": 1}
            )

        game.refresh_from_db()
        alice.refresh_from_db()
        self.assertEqual((game.wins, alice.score), (3, 3))
        self.assertEqual(overlay_versions.versions_for(challenge).count(), 1)
        self.assertEqual(overlay_versions.versions_for(score).count(), 1)

    def test_winchallenge_restore_keeps_wins_of_renamed_games_and_revives_deleted_ones(self):
        challenge = WinChallenge.objects.create(owner=self.user)
        renamed = WinChallengeGame.objects.create(challenge=challenge, name="Old", wins=1)
        deleted = WinChallengeGame.objects.create(
            challenge=challenge, name="Gone", wins=4, sort_order=1
        )
        baseline, _ = overlay_versions.record_version(challenge, OverlayVersion.REASON_CREATED)
        renamed.name = "New"
        renamed.wins = 6
        renamed.save()
        deleted.delete()

        overlay_versions.restore_version(challenge, baseline)

        games = list(challenge.games.all())
        self.assertEqual([(g.name, g.wins) for g in games], [("Old", 6), ("Gone", 4)])
        self.assertEqual(games[0].pk, renamed.pk)

        challenge.games.filter(name="Gone").update(wins=9)
        overlay_versions.restore_version(challenge, baseline)
        self.assertEqual([g.wins for g in challenge.games.all()], [6, 9])

    def test_winchallenge_restore_matches_games_by_name_without_stored_ids(self):
        challenge = WinChallenge.objects.create(owner=self.user)
        game = WinChallengeGame.objects.create(challenge=challenge, name="Chess", wins=1)
        baseline, _ = overlay_versions.record_version(challenge, OverlayVersion.REASON_CREATED)
        del baseline.snapshot["game_ids"]
        baseline.save()
        game.wins = 5
        game.save()

        overlay_versions.restore_version(challenge, baseline)

        self.assertEqual(challenge.games.get().wins, 5)

    def test_winchallenge_restore_replaces_games(self):
        challenge = WinChallenge.objects.create(owner=self.user, title="First")
        game = WinChallengeGame.objects.create(
            challenge=challenge,
            name="Rocket League",
            wins=0,
            target_wins=3,
        )
        baseline, _ = overlay_versions.record_version(
            challenge,
            OverlayVersion.REASON_CREATED,
        )
        challenge.title = "Changed"
        challenge.save()
        game.wins = 2
        game.save()

        overlay_versions.restore_version(challenge, baseline)
        challenge.refresh_from_db()

        self.assertEqual(challenge.title, "First")
        self.assertEqual(challenge.games.get().wins, 2)

    def test_winchallenge_restore_of_older_snapshot_uses_default_design_options(self):
        challenge = WinChallenge.objects.create(owner=self.user, title="First")
        baseline, _ = overlay_versions.record_version(challenge, OverlayVersion.REASON_CREATED)
        for field_name in overlay_transfer.WINCHALLENGE_ADDED_FIELDS:
            baseline.snapshot["payload"]["overlay"].pop(field_name)
        baseline.save()
        challenge.games_per_page = 6
        challenge.label_text = "Changed"
        challenge.save()

        overlay_versions.restore_version(challenge, baseline)
        challenge.refresh_from_db()

        self.assertEqual(challenge.games_per_page, 3)
        self.assertEqual(challenge.label_text, "")

    def test_timer_restore_recovers_duration_and_design(self):
        timer = TimerOverlay.objects.create(
            owner=self.user,
            name="Break",
            duration_seconds=120,
            accent_color="#14b8a6",
        )
        baseline, _ = overlay_versions.record_version(
            timer,
            OverlayVersion.REASON_CREATED,
        )
        timer.duration_seconds = 600
        timer.accent_color = "#ff5500"
        timer.save()

        overlay_versions.restore_version(timer, baseline)
        timer.refresh_from_db()

        self.assertEqual(timer.duration_seconds, 120)
        self.assertEqual(timer.accent_color, "#14b8a6")

    def create_score_overlay(self):
        score = ScoreOverlay.objects.create(owner=self.user, name="Finals")
        alice = ScoreParticipant.objects.create(
            overlay=score, name="Alice", score=0, accent_color="#38bdf8", sort_order=0
        )
        bob = ScoreParticipant.objects.create(
            overlay=score, name="Bob", score=0, accent_color="#fb7185", sort_order=1
        )
        return score, alice, bob

    def test_score_restore_replaces_participants_and_keeps_public_ids(self):
        score, alice, bob = self.create_score_overlay()
        baseline, _ = overlay_versions.record_version(score, OverlayVersion.REASON_CREATED)
        score.name = "Changed"
        score.save()
        alice.name = "Renamed"
        alice.score = 7
        alice.save()
        ScoreParticipant.objects.create(overlay=score, name="Carol", sort_order=2)

        overlay_versions.restore_version(score, baseline)
        score.refresh_from_db()

        participants = list(score.ordered_participants)
        self.assertEqual(score.name, "Finals")
        self.assertEqual([p.name for p in participants], ["Alice", "Bob"])
        self.assertEqual([p.score for p in participants], [7, 0])
        self.assertEqual(
            [p.public_id for p in participants],
            [alice.public_id, bob.public_id],
        )

    def test_score_restore_rejects_invalid_participant_count_without_changes(self):
        score, _alice, _bob = self.create_score_overlay()
        baseline, _ = overlay_versions.record_version(score, OverlayVersion.REASON_CREATED)
        score.name = "Changed"
        score.save()

        for participants in ([], "not-a-list", [{"name": "Solo"}] * 9):
            with self.subTest(participants=participants):
                baseline.snapshot["payload"]["participants"] = participants
                baseline.save()

                with self.assertRaises(overlay_versions.OverlayVersionError):
                    overlay_versions.restore_version(score, baseline)

                score.refresh_from_db()
                self.assertEqual(score.name, "Changed")
                self.assertEqual(score.participants.count(), 2)

    def test_score_restore_rolls_back_on_invalid_participant_data(self):
        score, alice, _bob = self.create_score_overlay()
        baseline, _ = overlay_versions.record_version(score, OverlayVersion.REASON_CREATED)
        alice.score = 5
        alice.save()
        score.name = "Changed"
        score.save()
        baseline.snapshot["payload"]["participants"][1]["accent_color"] = "not-a-color"
        baseline.save()
        versions_before = overlay_versions.versions_for(score).count()

        with self.assertRaises(overlay_versions.OverlayVersionError):
            overlay_versions.restore_version(score, baseline)

        score.refresh_from_db()
        alice.refresh_from_db()
        self.assertEqual(score.name, "Changed")
        self.assertEqual(alice.score, 5)
        self.assertEqual(score.participants.count(), 2)
        self.assertEqual(overlay_versions.versions_for(score).count(), versions_before)

    def test_score_restore_rejects_invalid_overlay_design(self):
        score, _alice, _bob = self.create_score_overlay()
        baseline, _ = overlay_versions.record_version(score, OverlayVersion.REASON_CREATED)
        baseline.snapshot["payload"]["overlay"]["background_color"] = "not-a-color"
        baseline.save()

        with self.assertRaises(overlay_versions.OverlayVersionError):
            overlay_versions.restore_version(score, baseline)

        score.refresh_from_db()
        self.assertEqual(score.participants.count(), 2)

    def test_restore_endpoint_rejects_a_version_from_another_account(self):
        other_user = User.objects.create_user(username="other-version-owner")
        other_overlay = SpotifyOverlay.objects.create(owner=other_user, name="Private")
        foreign_version, _ = overlay_versions.record_version(other_overlay)

        response = self.client.post(
            reverse(
                "overlay_version_restore",
                args=["spotify", self.spotify.pk, foreign_version.pk],
            )
        )

        self.assertEqual(response.status_code, 404)
        self.spotify.refresh_from_db()
        self.assertEqual(self.spotify.name, "Original")

    def test_only_the_30_most_recent_distinct_versions_are_retained(self):
        for index in range(35):
            self.spotify.name = f"Version {index}"
            self.spotify.save(update_fields=["name", "updated_at"])
            overlay_versions.record_version(self.spotify)

        versions = overlay_versions.versions_for(self.spotify)
        self.assertEqual(versions.count(), 30)
        self.assertEqual(versions.first().snapshot["payload"]["overlay"]["name"], "Version 34")


class OverlayPresetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="preset-owner")
        self.other_user = User.objects.create_user(username="preset-other")
        self.client.force_login(self.user)
        self.goal = TwitchGoalOverlay.objects.create(
            owner=self.user,
            name="Goal",
            background_color="#111111",
            border_color="#222222",
            background_opacity=50,
            border_width=24,
            corner_radius=100,
            font_family=TwitchGoalOverlay.FONT_GEORGIA,
        )

    def score_with_participants(self, name="Target"):
        score = ScoreOverlay.objects.create(owner=self.user, name=name)
        ScoreParticipant.objects.create(overlay=score, name="Alice", sort_order=0)
        ScoreParticipant.objects.create(overlay=score, name="Bob", sort_order=1)
        return score

    def test_preset_applies_across_overlay_types(self):
        self.client.post(
            reverse("preset_save"),
            {"overlay_type": "twitch_goal", "pk": self.goal.pk, "name": "My Style"},
        )
        preset = OverlayPreset.objects.get(owner=self.user, name="My Style")
        score = self.score_with_participants()

        response = self.client.post(
            reverse("preset_apply", args=["score", score.pk]),
            {"preset_id": preset.pk},
        )

        score.refresh_from_db()
        self.assertRedirects(response, reverse("score_manage", args=[score.pk]))
        self.assertEqual(score.background_color, "#111111")
        self.assertEqual(score.border_color, "#222222")
        self.assertEqual(score.background_opacity, 50)
        self.assertEqual(score.font_family, TwitchGoalOverlay.FONT_GEORGIA)
        # Score allows up to 24/80, so the TwitchGoal source values fit unclamped.
        self.assertEqual(score.border_width, 24)
        self.assertEqual(score.corner_radius, 80)

    def test_every_look_is_valid_for_every_overlay_type(self):
        overlays = [
            model.objects.create(owner=self.user)
            for overlay_type, model in overlay_presets.MODEL_BY_TYPE.items()
            if overlay_type != overlay_transfer.SCORE_TYPE
        ]
        overlays.append(self.score_with_participants())
        for look in overlay_presets.LOOKS:
            for overlay in overlays:
                with self.subTest(look=look.slug, overlay=type(overlay).__name__):
                    self.assertTrue(preset_views.apply_with_history(overlay, look))
                    # The restored version must pass the overlay's own form as well.
                    version = overlay_versions.versions_for(overlay).first()
                    overlay_versions.restore_version(overlay, version)

    def test_look_applies_to_all_overlays_and_can_be_undone(self):
        logo = OverlayAsset.objects.create(
            owner=self.user, name="Logo", kind=OverlayAsset.KIND_IMAGE, file=uploaded_png()
        )
        spotify = SpotifyOverlay.objects.create(owner=self.user, logo_asset=logo)
        foreign = TimerOverlay.objects.create(owner=self.other_user)
        score = self.score_with_participants()
        before = spotify.elements

        response = self.client.post(
            reverse("preset_use"), {"look": "retro", "target": "all"}, follow=True
        )

        self.assertContains(response, "auf 3 Overlays angewendet")
        for overlay in (spotify, score, self.goal, foreign):
            overlay.refresh_from_db()
        self.assertEqual({spotify.background_color, score.background_color}, {"#1c1206"})
        self.assertEqual((self.goal.text_color, spotify.font_family), ("#ffd9a0", "courier"))
        self.assertEqual(spotify.logo_asset, logo)
        self.assertNotEqual(foreign.background_color, "#1c1206")
        progress = next(item for item in spotify.elements if item["type"] == "progress")
        self.assertEqual(progress["color"], "#ff9d2e")

        original = overlay_versions.versions_for(spotify).last()
        overlay_versions.restore_version(spotify, original)
        spotify.refresh_from_db()
        self.assertEqual(spotify.elements, before)

    def test_template_use_rejects_unknown_and_foreign_targets(self):
        foreign = TimerOverlay.objects.create(owner=self.other_user)
        foreign_preset = OverlayPreset.objects.create(owner=self.other_user, name="X", style={})
        goal = f"twitch_goal:{self.goal.pk}"
        for data in (
            {"look": "nope", "target": "all"},
            {"look": "neon", "target": f"timer:{foreign.pk}"},
            {"look": "neon"},
            {"preset_id": foreign_preset.pk, "target": goal},
            {"target": goal},
        ):
            with self.subTest(data=data):
                self.assertEqual(self.client.post(reverse("preset_use"), data).status_code, 404)

    def test_apply_clamps_values_to_the_target_types_own_bounds(self):
        preset = OverlayPreset.objects.create(
            owner=self.user,
            name="Bold",
            style=overlay_presets.capture_style(self.goal),
        )
        challenge = WinChallenge.objects.create(owner=self.user, title="Target Challenge")

        self.client.post(
            reverse("preset_apply", args=["winchallenge", challenge.pk]),
            {"preset_id": preset.pk},
        )

        challenge.refresh_from_db()
        # WinChallenge caps border_width at 12 and corner_radius at 64.
        self.assertEqual(challenge.border_width, 12)
        self.assertEqual(challenge.corner_radius, 64)

    def test_apply_records_a_pre_apply_version_for_recovery(self):
        preset = OverlayPreset.objects.create(
            owner=self.user,
            name="Bold",
            style=overlay_presets.capture_style(self.goal),
        )
        score = self.score_with_participants()
        original_color = score.background_color

        self.client.post(
            reverse("preset_apply", args=["score", score.pk]),
            {"preset_id": preset.pk},
        )

        versions = overlay_versions.versions_for(score)
        self.assertEqual(versions.count(), 2)
        pre_apply_version = versions.last()
        self.assertEqual(
            pre_apply_version.snapshot["payload"]["overlay"]["background_color"],
            original_color,
        )

    def test_another_users_preset_or_overlay_returns_404(self):
        foreign_preset = OverlayPreset.objects.create(
            owner=self.other_user,
            name="Foreign",
            style=overlay_presets.capture_style(self.goal),
        )
        foreign_score = ScoreOverlay.objects.create(owner=self.other_user, name="Foreign Score")
        own_score = ScoreOverlay.objects.create(owner=self.user, name="Own Score")

        apply_on_foreign_overlay = self.client.post(
            reverse("preset_apply", args=["score", foreign_score.pk]),
            {"preset_id": foreign_preset.pk},
        )
        apply_foreign_preset = self.client.post(
            reverse("preset_apply", args=["score", own_score.pk]),
            {"preset_id": foreign_preset.pk},
        )
        delete_foreign_preset = self.client.post(reverse("preset_delete", args=[foreign_preset.pk]))

        self.assertEqual(apply_on_foreign_overlay.status_code, 404)
        self.assertEqual(apply_foreign_preset.status_code, 404)
        self.assertEqual(delete_foreign_preset.status_code, 404)
        self.assertTrue(OverlayPreset.objects.filter(pk=foreign_preset.pk).exists())

    def test_preset_delete_removes_it_from_the_gallery(self):
        preset = OverlayPreset.objects.create(
            owner=self.user,
            name="Bold",
            style=overlay_presets.capture_style(self.goal),
        )

        response = self.client.post(reverse("preset_delete", args=[preset.pk]))

        self.assertRedirects(response, reverse("preset_list"))
        self.assertFalse(OverlayPreset.objects.filter(pk=preset.pk).exists())

    def bold_preset(self, owner=None, **style_overrides):
        return OverlayPreset.objects.create(
            owner=owner or self.user,
            name="Bold",
            style={**overlay_presets.capture_style(self.goal), **style_overrides},
        )

    def test_preset_list_shows_only_own_presets(self):
        self.bold_preset()
        OverlayPreset.objects.create(
            owner=self.other_user,
            name="Foreign Secret",
            style=overlay_presets.capture_style(self.goal),
        )

        response = self.client.get(reverse("preset_list"))

        self.assertContains(response, "Bold")
        self.assertNotContains(response, "Foreign Secret")

    def test_save_rejects_unknown_type_and_blank_name(self):
        unknown_type = self.client.post(
            reverse("preset_save"),
            {"overlay_type": "spotify_manage", "pk": self.goal.pk, "name": "X"},
        )
        blank_name = self.client.post(
            reverse("preset_save"),
            {"overlay_type": "twitch_goal", "pk": self.goal.pk, "name": "   "},
        )

        self.assertRedirects(unknown_type, reverse("preset_list"))
        self.assertRedirects(blank_name, reverse("twitch_goal_manage", args=[self.goal.pk]))
        self.assertFalse(OverlayPreset.objects.exists())

    def test_save_from_another_users_overlay_returns_404(self):
        foreign_goal = TwitchGoalOverlay.objects.create(owner=self.other_user, name="Foreign")

        response = self.client.post(
            reverse("preset_save"),
            {"overlay_type": "twitch_goal", "pk": foreign_goal.pk, "name": "Stolen"},
        )

        self.assertEqual(response.status_code, 404)
        self.assertFalse(OverlayPreset.objects.exists())

    def test_save_and_apply_with_malformed_ids_return_404(self):
        preset = self.bold_preset()
        score = self.score_with_participants()

        for pk in ("", "abc", "1.5"):
            with self.subTest(pk=pk):
                save = self.client.post(
                    reverse("preset_save"),
                    {"overlay_type": "twitch_goal", "pk": pk, "name": "X"},
                )
                apply = self.client.post(
                    reverse("preset_apply", args=["score", score.pk]),
                    {"preset_id": pk},
                )
                self.assertEqual(save.status_code, 404)
                self.assertEqual(apply.status_code, 404)

        self.assertEqual(OverlayPreset.objects.get(), preset)

    def test_apply_with_unknown_type_redirects_to_dashboard(self):
        preset = self.bold_preset()

        response = self.client.post(
            reverse("preset_apply", args=["unknown", self.goal.pk]),
            {"preset_id": preset.pk},
        )

        self.assertRedirects(response, reverse("overlay_dashboard"))

    def test_apply_of_invalid_stored_style_leaves_overlay_unchanged(self):
        preset = self.bold_preset(background_color="nope")
        score = self.score_with_participants()
        original_color = score.background_color

        response = self.client.post(
            reverse("preset_apply", args=["score", score.pk]),
            {"preset_id": preset.pk},
        )

        score.refresh_from_db()
        self.assertRedirects(response, reverse("score_manage", args=[score.pk]))
        self.assertEqual(score.background_color, original_color)

    def test_apply_ignores_branding_assets_of_another_user(self):
        foreign_logo = OverlayAsset.objects.create(
            owner=self.other_user,
            name="Foreign Logo",
            kind=OverlayAsset.KIND_IMAGE,
            file="overlay-assets/preset-other/logo.png",
        )
        preset = self.bold_preset(
            assets={"font_asset": None, "logo_asset": foreign_logo.pk, "background_asset": None}
        )
        score = self.score_with_participants()

        self.client.post(
            reverse("preset_apply", args=["score", score.pk]),
            {"preset_id": preset.pk},
        )

        score.refresh_from_db()
        self.assertIsNone(score.logo_asset_id)
        self.assertEqual(score.background_color, "#111111")

    def test_preset_routes_require_login_and_post(self):
        preset = self.bold_preset()

        get_responses = [
            self.client.get(reverse("preset_save")),
            self.client.get(reverse("preset_apply", args=["score", 1])),
            self.client.get(reverse("preset_delete", args=[preset.pk])),
        ]
        self.client.logout()
        anonymous = self.client.post(reverse("preset_delete", args=[preset.pk]))

        for response in get_responses:
            self.assertEqual(response.status_code, 405)
        self.assertRedirects(
            anonymous,
            f"{reverse('login')}?next={reverse('preset_delete', args=[preset.pk])}",
        )
        self.assertTrue(OverlayPreset.objects.filter(pk=preset.pk).exists())


class OverlayTransferTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="transfer-owner")
        self.other_user = User.objects.create_user(username="transfer-other")
        self.client.force_login(self.user)
        self.spotify = SpotifyOverlay.objects.create(
            owner=self.user,
            name="Green Room",
            canvas_width=880,
            border_color="#abcdef",
        )
        self.challenge = WinChallenge.objects.create(
            owner=self.user,
            title="Ranked Run",
            design_template=WinChallenge.TEMPLATE_NEON,
            accent_color="#ff8800",
        )
        WinChallengeGame.objects.create(
            challenge=self.challenge,
            name="Rocket League",
            wins=4,
            target_wins=7,
            sort_order=0,
        )

    def test_spotify_duplicate_shares_connection_but_not_public_url(self):
        connection = SpotifyConnection.objects.create(
            owner=self.user,
            access_token="private-access-token",
            refresh_token="private-refresh-token",
        )
        self.spotify.connection = connection
        self.spotify.save(update_fields=["connection"])

        response = self.client.post(reverse("spotify_duplicate", args=[self.spotify.pk]))

        duplicate = SpotifyOverlay.objects.exclude(pk=self.spotify.pk).get(owner=self.user)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(duplicate.canvas_width, self.spotify.canvas_width)
        self.assertEqual(duplicate.border_color, self.spotify.border_color)
        self.assertEqual(duplicate.elements, self.spotify.elements)
        self.assertNotEqual(duplicate.public_token, self.spotify.public_token)
        self.assertEqual(duplicate.connection, connection)
        self.assertNotEqual(duplicate.name, self.spotify.name)

    def test_winchallenge_duplicate_copies_design_and_games(self):
        response = self.client.post(reverse("winchallenge_duplicate", args=[self.challenge.pk]))

        duplicate = WinChallenge.objects.exclude(pk=self.challenge.pk).get(owner=self.user)
        duplicate_game = duplicate.games.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(duplicate.design_template, self.challenge.design_template)
        self.assertEqual(duplicate.accent_color, self.challenge.accent_color)
        self.assertNotEqual(duplicate.public_token, self.challenge.public_token)
        self.assertEqual(duplicate_game.name, "Rocket League")
        self.assertEqual(duplicate_game.wins, 4)
        self.assertEqual(duplicate_game.target_wins, 7)

    def test_spotify_export_is_json_and_omits_private_fields(self):
        connection = SpotifyConnection.objects.create(
            owner=self.user,
            access_token="private-access-token",
        )
        self.spotify.connection = connection
        self.spotify.save(update_fields=["connection"])

        response = self.client.get(reverse("spotify_export", args=[self.spotify.pk]))
        payload = json.loads(response.content)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/json; charset=utf-8")
        self.assertIn("attachment;", response["Content-Disposition"])
        self.assertEqual(payload["format"], "nexora-overlay")
        self.assertEqual(payload["version"], 1)
        self.assertEqual(payload["type"], "spotify")
        self.assertEqual(payload["overlay"]["name"], "Green Room")
        self.assertNotIn("owner", payload["overlay"])
        self.assertNotIn("public_token", payload["overlay"])
        self.assertNotIn("spotify_access_token", response.content.decode())

    def test_winchallenge_export_contains_ordered_games(self):
        response = self.client.get(reverse("winchallenge_export", args=[self.challenge.pk]))
        payload = json.loads(response.content)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["type"], "winchallenge")
        self.assertEqual(payload["overlay"]["title"], "Ranked Run")
        self.assertEqual(
            payload["games"],
            [{"name": "Rocket League", "wins": 4, "target_wins": 7}],
        )

    def test_spotify_export_can_be_imported_as_new_owned_overlay(self):
        export_response = self.client.get(reverse("spotify_export", args=[self.spotify.pk]))
        upload = SimpleUploadedFile(
            "green-room.json",
            export_response.content,
            content_type="application/json",
        )

        response = self.client.post(
            reverse("overlay_import"),
            {"overlay_file": upload},
        )

        imported = SpotifyOverlay.objects.exclude(pk=self.spotify.pk).get(owner=self.user)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(imported.name, self.spotify.name)
        self.assertEqual(imported.canvas_width, self.spotify.canvas_width)
        self.assertEqual(imported.elements, self.spotify.elements)
        self.assertNotEqual(imported.public_token, self.spotify.public_token)

    def test_older_export_without_preset_font_remains_importable(self):
        payload = json.loads(
            self.client.get(reverse("spotify_export", args=[self.spotify.pk])).content
        )
        payload["overlay"].pop("font_family")
        upload = SimpleUploadedFile(
            "older-export.json",
            json.dumps(payload).encode(),
            content_type="application/json",
        )

        response = self.client.post(reverse("overlay_import"), {"overlay_file": upload})

        imported = SpotifyOverlay.objects.exclude(pk=self.spotify.pk).get(owner=self.user)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(imported.font_family, SpotifyOverlay.FONT_SYSTEM)

    def test_winchallenge_export_can_be_imported_with_games(self):
        export_response = self.client.get(reverse("winchallenge_export", args=[self.challenge.pk]))
        upload = SimpleUploadedFile(
            "ranked-run.json",
            export_response.content,
            content_type="application/json",
        )

        response = self.client.post(
            reverse("overlay_import"),
            {"overlay_file": upload},
        )

        imported = WinChallenge.objects.exclude(pk=self.challenge.pk).get(owner=self.user)
        imported_game = imported.games.get()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(imported.title, self.challenge.title)
        self.assertEqual(imported.design_template, self.challenge.design_template)
        self.assertEqual(imported_game.name, "Rocket League")
        self.assertEqual(imported_game.wins, 4)

    def test_older_winchallenge_export_without_design_options_remains_importable(self):
        payload = json.loads(
            self.client.get(reverse("winchallenge_export", args=[self.challenge.pk])).content
        )
        for field_name in overlay_transfer.WINCHALLENGE_ADDED_FIELDS:
            payload["overlay"].pop(field_name)
        upload = SimpleUploadedFile(
            "older-ranked-run.json",
            json.dumps(payload).encode(),
            content_type="application/json",
        )

        response = self.client.post(reverse("overlay_import"), {"overlay_file": upload})

        imported = WinChallenge.objects.exclude(pk=self.challenge.pk).get(owner=self.user)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(imported.games_per_page, 3)
        self.assertEqual(imported.win_animation, WinChallenge.ANIMATION_NONE)
        self.assertFalse(imported.use_gradient)

    def test_invalid_or_extended_import_file_is_rejected_without_creating_data(self):
        malformed_upload = SimpleUploadedFile(
            "broken.json",
            b"{not-json",
            content_type="application/json",
        )

        malformed_response = self.client.post(
            reverse("overlay_import"),
            {"overlay_file": malformed_upload},
        )
        self.assertEqual(malformed_response.status_code, 400)
        self.assertContains(
            malformed_response,
            'aria-invalid="true"',
            status_code=400,
        )

        export_payload = json.loads(
            self.client.get(reverse("spotify_export", args=[self.spotify.pk])).content
        )
        export_payload["overlay"]["owner"] = self.other_user.pk
        extended_upload = SimpleUploadedFile(
            "extended.json",
            json.dumps(export_payload).encode(),
            content_type="application/json",
        )
        extended_response = self.client.post(
            reverse("overlay_import"),
            {"overlay_file": extended_upload},
        )

        self.assertEqual(extended_response.status_code, 400)
        self.assertEqual(SpotifyOverlay.objects.filter(owner=self.user).count(), 1)

    def test_transfer_endpoints_reject_foreign_overlays(self):
        foreign_spotify = SpotifyOverlay.objects.create(
            owner=self.other_user,
            name="Private Spotify",
        )
        foreign_challenge = WinChallenge.objects.create(
            owner=self.other_user,
            title="Private Challenge",
        )

        self.assertEqual(
            self.client.post(reverse("spotify_duplicate", args=[foreign_spotify.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("spotify_export", args=[foreign_spotify.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                reverse("winchallenge_duplicate", args=[foreign_challenge.pk])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("winchallenge_export", args=[foreign_challenge.pk])
            ).status_code,
            404,
        )


class WinChallengeModelTests(TestCase):
    def test_total_wins_are_calculated_from_games(self):
        challenge = WinChallenge.objects.create(title="Road to Diamond")
        WinChallengeGame.objects.create(
            challenge=challenge, name="Rocket League", wins=4, target_wins=6
        )
        game = WinChallengeGame.objects.create(
            challenge=challenge, name="Valorant", wins=2, target_wins=4
        )

        self.assertEqual(challenge.total_wins, 6)
        self.assertEqual(game.progress_percent, 50)
        self.assertFalse(game.is_complete)

        game.wins = game.target_wins

        self.assertTrue(game.is_complete)


class YfComponentWidgetTests(TestCase):
    """Every editor control carries its YFComponents class, so no page needs its own field styles."""

    def test_widgets_use_matching_component_class(self):
        auth_forms = {
            "LoginForm",
            "SignUpForm",
            "NexoraPasswordResetForm",
            "NexoraSetPasswordForm",
            "AccountEmailForm",
            "AccountPasswordChangeForm",
            "AccountDeleteForm",
        }  # rendered as .yf-field, which styles the bare input
        checked = 0
        for name, form_class in vars(app_forms).items():
            if (
                not isinstance(form_class, type)
                or not issubclass(form_class, django_forms.BaseForm)
                or form_class.__module__ != app_forms.__name__
                or name in auth_forms
            ):
                continue
            for field_name, field in form_class().fields.items():
                widget = field.widget
                if widget.is_hidden or isinstance(widget, django_forms.CheckboxInput):
                    continue
                with self.subTest(form=name, field=field_name):
                    if isinstance(widget, app_forms.ColorInput):
                        self.assertIn('class="yf-color"', widget.render(field_name, "#123456"))
                        self.assertIn('value="#123456"', widget.render(field_name, "#123456"))
                    else:
                        expected = "yf-input"
                        if isinstance(widget, django_forms.Select):
                            expected = "yf-select"
                        elif isinstance(widget, django_forms.FileInput):
                            expected = "yf-file"
                        elif widget.input_type == "range":
                            expected = "yf-range"
                        self.assertEqual(widget.attrs.get("class"), expected)
                    checked += 1
        self.assertGreater(checked, 100)


class WinChallengeCreateFormTests(TestCase):
    def test_title_is_optional_and_uses_default_display_title(self):
        challenge = WinChallenge()
        form = WinChallengeCreateForm(
            data={
                "title": "",
                "design_template": WinChallenge.TEMPLATE_GLASS,
                "background_color": challenge.background_color,
                "background_opacity": challenge.background_opacity,
                "text_color": challenge.text_color,
                "accent_color": challenge.accent_color,
                "border_color": challenge.border_color,
                "border_width": challenge.border_width,
                "corner_radius": challenge.corner_radius,
                "padding": challenge.padding,
                "overlay_width": challenge.overlay_width,
                "overlay_height": challenge.overlay_height,
                "label_text_size": challenge.label_text_size,
                "title_text_size": challenge.title_text_size,
                "total_text_size": challenge.total_text_size,
                "game_text_size": challenge.game_text_size,
                "game_score_text_size": challenge.game_score_text_size,
                "pager_text_size": challenge.pager_text_size,
                "page_interval_seconds": challenge.page_interval_seconds,
                "item_spacing": challenge.item_spacing,
                "shadow_enabled": "on",
                "show_games_list": "on",
                "secondary_color": challenge.secondary_color,
                "track_color": challenge.track_color,
                "track_opacity": challenge.track_opacity,
                "label_text": "",
                "show_label": "on",
                "wins_text": "",
                "show_wins_text": "on",
                "games_per_page": challenge.games_per_page,
                "win_animation": WinChallenge.ANIMATION_NONE,
            }
        )

        self.assertTrue(form.is_valid(), form.errors)

        saved_challenge = form.save()
        self.assertEqual(saved_challenge.title, "")
        self.assertEqual(saved_challenge.display_title, "Winchallenge")
        self.assertEqual(saved_challenge.display_label_text, "Win Challenge")


class WinChallengeEndpointTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="challenge-owner")
        self.client.force_login(self.user)
        self.challenge = WinChallenge.objects.create(owner=self.user, title="Road to Diamond")
        self.game = WinChallengeGame.objects.create(
            challenge=self.challenge,
            name="Rocket League",
            target_wins=3,
        )

    def test_create_page_renders_unsaved_preview(self):
        response = self.client.get(reverse("winchallenge_create"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-winchallenge-preview")
        self.assertContains(response, "winchallenge-editor-page--create")
        self.assertContains(response, "panel-heading__number", count=2)
        self.assertContains(response, 'placeholder="Winchallenge"')
        self.assertContains(response, "Optional: Standard Winchallenge")
        self.assertContains(response, "data-editor-state")
        self.assertContains(response, 'data-editor-create="true"')
        self.assertContains(response, "data-editor-state-form")
        self.assertContains(response, "data-editor-undo")
        self.assertContains(response, "data-editor-redo")
        self.assertNotContains(response, "data-autosave-url")

    def test_create_assigns_the_signed_in_user(self):
        candidate = WinChallenge()
        data = {
            field_name: (
                getattr(candidate, field_name) if getattr(candidate, field_name) is not None else ""
            )
            for field_name in WinChallengeCreateForm.Meta.fields
        }
        data.update(
            {
                "title": "Private Challenge",
                "shadow_enabled": "on",
                "show_games_list": "on",
            }
        )

        response = self.client.post(reverse("winchallenge_create"), data)

        created = WinChallenge.objects.get(title="Private Challenge")
        self.assertRedirects(response, reverse("winchallenge_manage", args=[created.pk]))
        self.assertEqual(created.owner, self.user)

    def test_manage_page_uses_the_shared_editor_design(self):
        response = self.client.get(reverse("winchallenge_manage", args=[self.challenge.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "winchallenge-editor-page--manage")
        self.assertContains(response, "editor-panel--surface", count=4)
        self.assertContains(response, "preview-panel--surface")
        self.assertContains(response, '<div class="preview-stage">')
        self.assertContains(response, "data-editor-state")
        self.assertContains(response, 'data-editor-create="false"')
        self.assertContains(response, "data-editor-state-form", count=2)
        self.assertContains(
            response,
            f'data-autosave-url="{reverse("winchallenge_autosave", args=[self.challenge.pk])}"',
            count=2,
        )

    def test_settings_autosave_updates_title(self):
        response = self.client.post(
            reverse("winchallenge_autosave", args=[self.challenge.pk]),
            {"form_type": "challenge", "title": "Autosaved Challenge"},
        )

        self.challenge.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertIn("updated_at", response.json())
        self.assertEqual(self.challenge.title, "Autosaved Challenge")

    def test_design_autosave_updates_design_without_changing_title(self):
        data = {
            field_name: (
                getattr(self.challenge, field_name)
                if getattr(self.challenge, field_name) is not None
                else ""
            )
            for field_name in WinChallengeDesignForm.Meta.fields
        }
        data.update({"form_type": "design", "accent_color": "#ff5500"})

        response = self.client.post(
            reverse("winchallenge_autosave", args=[self.challenge.pk]),
            data,
        )

        self.challenge.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertEqual(self.challenge.accent_color, "#ff5500")
        self.assertEqual(self.challenge.title, "Road to Diamond")

    def design_form_data(self, **updates):
        data = {
            field_name: (
                getattr(self.challenge, field_name)
                if getattr(self.challenge, field_name) is not None
                else ""
            )
            for field_name in WinChallengeDesignForm.Meta.fields
        }
        data.update({"form_type": "design", **updates})
        return data

    def test_design_autosave_stores_progress_text_and_animation_options(self):
        response = self.client.post(
            reverse("winchallenge_autosave", args=[self.challenge.pk]),
            self.design_form_data(
                use_gradient=True,
                secondary_color="#ff00aa",
                track_color="#000000",
                track_opacity=40,
                label_text="  Ranked Grind  ",
                show_wins_text=False,
                games_per_page=5,
                win_animation=WinChallenge.ANIMATION_GLOW,
            ),
        )

        self.challenge.refresh_from_db()
        design = self.challenge.state_payload()["design"]
        self.assertEqual(response.status_code, 200, response.content)
        self.assertEqual(self.challenge.label_text, "Ranked Grind")
        self.assertEqual(design["track_rgba"], "rgba(0, 0, 0, 0.40)")
        self.assertTrue(design["use_gradient"])
        self.assertFalse(design["show_wins_text"])
        self.assertEqual(design["games_per_page"], 5)
        self.assertEqual(design["win_animation"], WinChallenge.ANIMATION_GLOW)

    def test_design_autosave_rejects_out_of_range_games_per_page(self):
        response = self.client.post(
            reverse("winchallenge_autosave", args=[self.challenge.pk]),
            self.design_form_data(games_per_page=7, win_animation="confetti"),
        )

        self.challenge.refresh_from_db()
        errors = response.json()["errors"]
        self.assertEqual(response.status_code, 400)
        self.assertIn("games_per_page", errors)
        self.assertIn("win_animation", errors)
        self.assertEqual(self.challenge.games_per_page, 3)

    def test_public_overlay_renders_custom_texts_and_page_size(self):
        for index in range(4):
            WinChallengeGame.objects.create(
                challenge=self.challenge, name=f"Extra {index}", sort_order=index + 1
            )
        self.challenge.label_text = "Ranked Grind"
        self.challenge.show_wins_text = False
        self.challenge.games_per_page = 2
        self.challenge.use_gradient = True
        self.challenge.save()
        self.client.logout()

        response = self.client.get(
            reverse("winchallenge_overlay", args=[self.challenge.public_token])
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, ">Ranked Grind</p>")
        self.assertContains(response, 'data-games-per-page="2"')
        self.assertContains(response, "data-progress-gradient")
        self.assertContains(response, "data-current-page>1</span>")
        self.assertContains(response, "data-total-pages>3</span>")
        self.assertEqual(len(self.challenge.game_pages), 3)

    def test_autosave_rejects_unknown_form(self):
        response = self.client.post(
            reverse("winchallenge_autosave", args=[self.challenge.pk]),
            {"form_type": "games"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])

    def test_spotify_create_page_renders_visual_editor(self):
        home_response = self.client.get(reverse("home"))
        response = self.client.get(reverse("spotify_create"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "data-spotify-editor")
        self.assertContains(response, 'data-add-element="title"')
        self.assertContains(response, 'data-add-element="progress"')
        self.assertContains(response, "data-grid-toggle")
        self.assertContains(response, "data-grid-size")
        self.assertContains(response, 'value="Spotify-Overlay"')
        self.assertContains(home_response, reverse("overlay_dashboard"))

    def test_public_state_exposes_overlay_data_only(self):
        self.challenge.text_size = 20
        self.challenge.item_spacing = 14
        self.challenge.overlay_width = 640
        self.challenge.overlay_height = 360
        self.challenge.label_text_size = 11
        self.challenge.title_text_size = 24
        self.challenge.total_text_size = 16
        self.challenge.game_text_size = 18
        self.challenge.game_score_text_size = 13
        self.challenge.pager_text_size = 12
        self.challenge.page_interval_seconds = 7
        self.challenge.save()

        response = self.client.get(
            reverse("winchallenge_overlay_state", args=[self.challenge.public_token])
        )

        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["title"], "Road to Diamond")
        self.assertEqual(payload["games"][0]["name"], "Rocket League")
        self.assertEqual(payload["games"][0]["target_wins"], 3)
        self.assertFalse(payload["games"][0]["is_complete"])
        self.assertEqual(payload["design"]["overlay_width"], 640)
        self.assertEqual(payload["design"]["overlay_height"], 360)
        self.assertEqual(payload["design"]["text_size"], 20)
        self.assertEqual(payload["design"]["label_text_size"], 11)
        self.assertEqual(payload["design"]["title_text_size"], 24)
        self.assertEqual(payload["design"]["total_text_size"], 16)
        self.assertEqual(payload["design"]["game_text_size"], 18)
        self.assertEqual(payload["design"]["game_score_text_size"], 13)
        self.assertEqual(payload["design"]["pager_text_size"], 12)
        self.assertEqual(payload["design"]["page_interval_seconds"], 7)
        self.assertEqual(payload["design"]["item_spacing"], 14)
        self.assertNotIn("target_wins", payload)
        self.assertNotIn("owner", payload)

    def test_game_win_updates_do_not_go_below_zero(self):
        url = reverse("winchallenge_game_wins", args=[self.challenge.pk, self.game.pk])

        decrement_response = self.client.post(url, {"delta": -1})
        self.game.refresh_from_db()

        self.assertEqual(decrement_response.status_code, 200)
        self.assertEqual(self.game.wins, 0)

        increment_response = self.client.post(url, {"delta": 1})
        self.game.refresh_from_db()

        self.assertEqual(increment_response.status_code, 200)
        self.assertEqual(self.game.wins, 1)

    def test_game_win_updates_do_not_exceed_maximum(self):
        self.game.wins = WinChallengeGame.MAX_WINS - 1
        self.game.save(update_fields=["wins"])
        url = reverse("winchallenge_game_wins", args=[self.challenge.pk, self.game.pk])

        increment_response = self.client.post(url, {"delta": 1})
        capped_response = self.client.post(url, {"delta": 1})
        self.game.refresh_from_db()

        self.assertEqual(increment_response.status_code, 200)
        self.assertEqual(capped_response.status_code, 200)
        self.assertEqual(self.game.wins, WinChallengeGame.MAX_WINS)
        self.assertEqual(
            capped_response.json()["games"][0]["wins"],
            WinChallengeGame.MAX_WINS,
        )

    def test_reaching_target_marks_game_as_complete(self):
        self.game.wins = self.game.target_wins - 1
        self.game.save(update_fields=["wins"])
        url = reverse("winchallenge_game_wins", args=[self.challenge.pk, self.game.pk])

        response = self.client.post(url, {"delta": 1})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["games"][0]["is_complete"])

        manage_response = self.client.get(reverse("winchallenge_manage", args=[self.challenge.pk]))
        self.assertContains(manage_response, 'class="game-row is-complete"')
        self.assertContains(manage_response, 'data-game-complete="true"', count=2)

    def test_game_add_accepts_current_and_target_wins(self):
        url = reverse("winchallenge_game_add", args=[self.challenge.pk])

        response = self.client.post(
            url,
            {"name": "Valorant", "wins": 2, "target_wins": 5},
        )

        self.assertEqual(response.status_code, 200)
        game = WinChallengeGame.objects.get(name="Valorant")
        self.assertEqual(game.wins, 2)
        self.assertEqual(game.target_wins, 5)

    def test_game_add_defaults_missing_current_wins_to_zero(self):
        url = reverse("winchallenge_game_add", args=[self.challenge.pk])

        response = self.client.post(url, {"name": "Trackmania", "target_wins": 4})

        self.assertEqual(response.status_code, 200)
        game = WinChallengeGame.objects.get(name="Trackmania")
        self.assertEqual(game.wins, 0)
        self.assertEqual(game.target_wins, 4)

    def test_game_limit_is_twenty(self):
        WinChallengeGame.objects.bulk_create(
            [
                WinChallengeGame(
                    challenge=self.challenge,
                    name=f"Game {index}",
                    target_wins=1,
                )
                for index in range(19)
            ]
        )
        url = reverse("winchallenge_game_add", args=[self.challenge.pk])

        response = self.client.post(url, {"name": "Too much", "wins": 0, "target_wins": 1})

        self.assertEqual(response.status_code, 400)

    def test_manage_post_saves_settings_and_design_forms(self):
        url = reverse("winchallenge_manage", args=[self.challenge.pk])

        settings_response = self.client.post(url, {"form_type": "challenge", "title": "Renamed"})
        design_response = self.client.post(url, self.design_form_data(accent_color="#ff5500"))

        self.challenge.refresh_from_db()
        self.assertRedirects(settings_response, f"{url}#challenge", fetch_redirect_response=False)
        self.assertRedirects(design_response, f"{url}#design", fetch_redirect_response=False)
        self.assertEqual(self.challenge.title, "Renamed")
        self.assertEqual(self.challenge.accent_color, "#ff5500")
        self.assertEqual(overlay_versions.versions_for(self.challenge).count(), 2)

    def test_manage_post_rerenders_invalid_or_unknown_forms_without_saving(self):
        url = reverse("winchallenge_manage", args=[self.challenge.pk])

        responses = (
            self.client.post(url, {"form_type": "challenge", "title": "x" * 121}),
            self.client.post(
                url,
                self.design_form_data(
                    games_per_page=7, background_color="nope", track_color="#zz0000"
                ),
            ),
            self.client.post(url, {"form_type": "unknown", "title": "Ignored"}),
        )

        self.challenge.refresh_from_db()
        for response in responses:
            self.assertEqual(response.status_code, 200)
        self.assertTrue(responses[0].context["settings_form"].errors)
        self.assertTrue(responses[1].context["design_form"].errors)
        self.assertEqual(self.challenge.title, "Road to Diamond")
        self.assertEqual(self.challenge.games_per_page, 3)

    def test_delete_removes_challenge_games_and_versions(self):
        overlay_versions.record_version(self.challenge)

        response = self.client.post(reverse("winchallenge_delete", args=[self.challenge.pk]))

        self.assertRedirects(response, f"{reverse('overlay_dashboard')}#winchallenge-overlays")
        self.assertFalse(WinChallenge.objects.filter(pk=self.challenge.pk).exists())
        self.assertFalse(WinChallengeGame.objects.filter(pk=self.game.pk).exists())
        self.assertFalse(
            OverlayVersion.objects.filter(
                overlay_type=overlay_transfer.WINCHALLENGE_TYPE,
                overlay_id=self.challenge.pk,
            ).exists()
        )

    def test_game_add_rejects_invalid_data(self):
        response = self.client.post(
            reverse("winchallenge_game_add", args=[self.challenge.pk]),
            {"name": "", "wins": 0, "target_wins": 0},
        )

        errors = response.json()["errors"]
        self.assertEqual(response.status_code, 400)
        self.assertIn("name", errors)
        self.assertIn("target_wins", errors)
        self.assertEqual(self.challenge.games.count(), 1)

    def test_game_wins_rejects_invalid_delta(self):
        url = reverse("winchallenge_game_wins", args=[self.challenge.pk, self.game.pk])

        for delta in ("abc", "5", "0", "-2"):
            with self.subTest(delta=delta):
                response = self.client.post(url, {"delta": delta})
                self.assertEqual(response.status_code, 400)

        self.game.refresh_from_db()
        self.assertEqual(self.game.wins, 0)

    def test_game_wins_decrement_lowers_positive_wins(self):
        self.game.wins = 2
        self.game.save()

        response = self.client.post(
            reverse("winchallenge_game_wins", args=[self.challenge.pk, self.game.pk]),
            {"delta": -1},
        )

        self.game.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.game.wins, 1)

    def test_game_rename_updates_name_and_keeps_omitted_counts(self):
        self.game.wins = 2
        self.game.save()

        response = self.client.post(
            reverse("winchallenge_game_rename", args=[self.challenge.pk, self.game.pk]),
            {"name": "  Valorant  "},
        )

        self.game.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.game.name, "Valorant")
        self.assertEqual(self.game.wins, 2)
        self.assertEqual(self.game.target_wins, 3)
        self.assertEqual(response.json()["games"][0]["name"], "Valorant")

    def test_game_rename_rejects_blank_name_and_invalid_counts(self):
        url = reverse("winchallenge_game_rename", args=[self.challenge.pk, self.game.pk])

        blank = self.client.post(url, {"name": "   "})
        invalid = self.client.post(url, {"name": "Valorant", "target_wins": "0"})

        self.game.refresh_from_db()
        self.assertEqual(blank.status_code, 400)
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("target_wins", invalid.json()["errors"])
        self.assertEqual(self.game.name, "Rocket League")
        self.assertEqual(self.game.target_wins, 3)

    def test_game_delete_removes_only_that_game(self):
        other_game = WinChallengeGame.objects.create(challenge=self.challenge, name="Other")

        response = self.client.post(
            reverse("winchallenge_game_delete", args=[self.challenge.pk, self.game.pk])
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(self.challenge.games.all()), [other_game])

    def test_game_routes_reject_games_from_another_challenge(self):
        other_challenge = WinChallenge.objects.create(owner=self.user, title="Second")
        other_game = WinChallengeGame.objects.create(challenge=other_challenge, name="Other")

        for name, data in (
            ("winchallenge_game_wins", {"delta": 1}),
            ("winchallenge_game_rename", {"name": "Hijacked"}),
            ("winchallenge_game_delete", {}),
        ):
            with self.subTest(route=name):
                response = self.client.post(
                    reverse(name, args=[self.challenge.pk, other_game.pk]), data
                )
                self.assertEqual(response.status_code, 404)

        other_game.refresh_from_db()
        self.assertEqual(other_game.name, "Other")
        self.assertEqual(other_game.wins, 0)


class SpotifyOverlayModelTests(TestCase):
    def test_default_overlay_has_starter_elements_and_display_name(self):
        overlay = SpotifyOverlay.objects.create()

        self.assertEqual(overlay.display_name, "Spotify-Overlay")
        self.assertEqual(overlay.canvas_width, 720)
        self.assertEqual(overlay.canvas_height, 220)
        self.assertEqual(overlay.browser_source_width, 800)
        self.assertEqual(overlay.browser_source_height, 316)
        self.assertEqual(overlay.border_color, "#1ed760")
        self.assertEqual(overlay.border_width, 0)
        self.assertEqual(
            {element["type"] for element in overlay.elements},
            {"artwork", "title", "artist", "progress", "elapsed", "duration"},
        )

    def test_spotify_tokens_are_encrypted_in_the_database(self):
        owner = User.objects.create_user(username="encrypted-token-owner")
        connection = SpotifyConnection.objects.create(
            owner=owner,
            access_token="secret-access-token",
            refresh_token="secret-refresh-token",
        )

        with database_connection.cursor() as cursor:
            cursor.execute(
                "SELECT access_token, refresh_token FROM app_spotifyconnection WHERE id = %s",
                [connection.pk],
            )
            stored_access_token, stored_refresh_token = cursor.fetchone()

        self.assertTrue(stored_access_token.startswith("fernet$"))
        self.assertTrue(stored_refresh_token.startswith("fernet$"))
        self.assertNotIn("secret-access-token", stored_access_token)
        self.assertNotIn("secret-refresh-token", stored_refresh_token)

        connection.refresh_from_db()
        self.assertEqual(connection.access_token, "secret-access-token")
        self.assertEqual(connection.refresh_token, "secret-refresh-token")


class SpotifyOverlayFormTests(TestCase):
    def valid_data(self, **overrides):
        overlay = SpotifyOverlay()
        data = {
            "name": "My Spotify",
            "canvas_width": overlay.canvas_width,
            "canvas_height": overlay.canvas_height,
            "background_color": overlay.background_color,
            "background_opacity": overlay.background_opacity,
            "border_color": overlay.border_color,
            "border_width": overlay.border_width,
            "corner_radius": overlay.corner_radius,
            "elements": json.dumps(overlay.elements),
        }
        data.update(overrides)
        return data

    def test_layout_and_element_styles_are_saved(self):
        data = self.valid_data(
            background_color="#336699",
            background_opacity=42,
            border_color="#FF8800",
            border_width=7,
        )
        elements = json.loads(data["elements"])
        elements[1]["font_size"] = 42
        elements[1]["color"] = "#ABCDEF"
        elements[1]["x"] = 310
        data["elements"] = json.dumps(elements)
        form = SpotifyOverlayForm(data=data)

        self.assertTrue(form.is_valid(), form.errors)
        overlay = form.save()
        title = next(element for element in overlay.elements if element["type"] == "title")
        self.assertEqual(title["font_size"], 42)
        self.assertEqual(title["color"], "#abcdef")
        self.assertEqual(title["x"], 310)
        self.assertEqual(overlay.background_color, "#336699")
        self.assertEqual(overlay.background_opacity, 42)
        self.assertEqual(overlay.border_color, "#FF8800")
        self.assertEqual(overlay.border_width, 7)

    def test_unknown_elements_are_rejected(self):
        data = self.valid_data()
        elements = json.loads(data["elements"])
        elements[0]["type"] = "unsafe-html"
        data["elements"] = json.dumps(elements)
        form = SpotifyOverlayForm(data=data)

        self.assertFalse(form.is_valid())
        self.assertIn("elements", form.errors)

    def test_queue_element_is_accepted(self):
        data = self.valid_data()
        elements = json.loads(data["elements"])
        elements.append(
            {
                "id": "queue",
                "type": "queue",
                "x": 24,
                "y": 24,
                "width": 320,
                "height": 110,
                "font_size": 14,
                "border_radius": 8,
                "color": "#ffffff",
                "background_color": "#535353",
            }
        )
        data["elements"] = json.dumps(elements)
        form = SpotifyOverlayForm(data=data)

        self.assertTrue(form.is_valid(), form.errors)
        overlay = form.save()
        self.assertTrue(any(element["type"] == "queue" for element in overlay.elements))


class SpotifyOverlayEndpointTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="spotify-owner")
        self.client.force_login(self.user)
        self.overlay = SpotifyOverlay.objects.create(owner=self.user, name="Desk Setup")

    def spotify_form_data(self, **updates):
        data = {
            field_name: (
                getattr(self.overlay, field_name)
                if getattr(self.overlay, field_name) is not None
                else ""
            )
            for field_name in SpotifyOverlayForm.Meta.fields
        }
        data["elements"] = json.dumps(self.overlay.elements)
        data.update(updates)
        return data

    def test_effect_settings_reach_the_public_state_and_survive_transfer(self):
        self.client.post(
            reverse("spotify_autosave", args=[self.overlay.pk]),
            self.spotify_form_data(
                accent_from_cover="on",
                scroll_long_text="on",
                show_only_on_change="on",
                visible_seconds=15,
            ),
        )
        self.overlay.refresh_from_db()
        state = self.client.get(
            reverse("spotify_overlay_state", args=[self.overlay.public_token])
        ).json()
        self.assertTrue(state["accent_from_cover"] and state["show_only_on_change"])
        self.assertEqual((state["visible_seconds"], state["hide_when_paused"]), (15, False))
        page = self.client.get(reverse("spotify_overlay", args=[self.overlay.public_token]))
        self.assertContains(page, "spotify-overlay-canvas is-hidden")

        payload = overlay_transfer.spotify_export_payload(self.overlay)
        self.assertEqual(
            overlay_transfer.import_payload(payload, self.overlay.owner).visible_seconds, 15
        )
        for name in overlay_transfer.SPOTIFY_ADDED_FIELDS:
            del payload["overlay"][name]
        old = overlay_transfer.import_payload(payload, self.overlay.owner)
        self.assertEqual((old.visible_seconds, old.accent_from_cover), (10, False))

    def test_visible_seconds_are_limited(self):
        response = self.client.post(
            reverse("spotify_autosave", args=[self.overlay.pk]),
            self.spotify_form_data(visible_seconds=600),
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("visible_seconds", response.json()["errors"])

    @override_settings(SPOTIFY_CLIENT_ID="client-id", SPOTIFY_CLIENT_SECRET="client-secret")
    def test_list_and_manage_pages_show_saved_overlay(self):
        list_response = self.client.get(reverse("overlay_dashboard"))
        manage_response = self.client.get(reverse("spotify_manage", args=[self.overlay.pk]))

        self.assertContains(list_response, "Desk Setup")
        self.assertContains(manage_response, "data-spotify-editor")
        self.assertContains(manage_response, "spotify-background-settings")
        self.assertContains(manage_response, "data-background-opacity-range")
        self.assertContains(manage_response, "data-background-opacity-value")
        self.assertContains(manage_response, "data-editor-state")
        self.assertContains(manage_response, "data-editor-state-form")
        self.assertContains(manage_response, "data-editor-undo")
        self.assertContains(manage_response, "data-editor-redo")
        self.assertContains(
            manage_response,
            f'data-autosave-url="{reverse("spotify_autosave", args=[self.overlay.pk])}"',
        )
        self.assertContains(manage_response, reverse("spotify_connect", args=[self.overlay.pk]))
        self.assertContains(
            manage_response, reverse("spotify_overlay", args=[self.overlay.public_token])
        )

    def test_create_editor_uses_local_drafts_without_server_autosave(self):
        response = self.client.get(reverse("spotify_create"))

        self.assertContains(response, "data-editor-state")
        self.assertContains(response, 'data-editor-create="true"')
        self.assertContains(response, "data-editor-state-form")
        self.assertNotContains(response, "data-autosave-url")

    def test_autosave_updates_spotify_overlay(self):
        response = self.client.post(
            reverse("spotify_autosave", args=[self.overlay.pk]),
            self.spotify_form_data(name="Autosaved Spotify", canvas_width=840),
        )

        self.overlay.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["ok"])
        self.assertIn("updated_at", response.json())
        self.assertEqual(self.overlay.name, "Autosaved Spotify")
        self.assertEqual(self.overlay.canvas_width, 840)

    def test_autosave_rejects_invalid_spotify_overlay(self):
        response = self.client.post(
            reverse("spotify_autosave", args=[self.overlay.pk]),
            self.spotify_form_data(canvas_width=100),
        )

        self.overlay.refresh_from_db()
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])
        self.assertIn("canvas_width", response.json()["errors"])
        self.assertEqual(self.overlay.canvas_width, 720)

    def test_create_saves_overlay_and_redirects_to_manage(self):
        candidate = SpotifyOverlay()
        response = self.client.post(
            reverse("spotify_create"),
            {
                "name": "Stream Music",
                "canvas_width": 800,
                "canvas_height": 260,
                "background_color": candidate.background_color,
                "background_opacity": candidate.background_opacity,
                "border_color": "#ff8800",
                "border_width": 6,
                "corner_radius": candidate.corner_radius,
                "elements": json.dumps(candidate.elements),
            },
        )

        created = SpotifyOverlay.objects.get(name="Stream Music")
        self.assertRedirects(response, reverse("spotify_manage", args=[created.pk]))
        self.assertEqual(created.canvas_width, 800)
        self.assertEqual(created.border_color, "#ff8800")
        self.assertEqual(created.border_width, 6)
        self.assertEqual(created.owner, self.user)
        self.assertEqual(created.connection.owner, self.user)

    def test_public_state_does_not_expose_spotify_tokens(self):
        connection = SpotifyConnection.objects.create(
            owner=self.user,
            access_token="secret-access-token",
            refresh_token="secret-refresh-token",
            token_expires_at=timezone.now() + timedelta(hours=1),
        )
        self.overlay.connection = connection
        self.overlay.save(update_fields=["connection"])

        with patch(
            "app.spotify_api._api_request",
            return_value={
                "is_playing": True,
                "progress_ms": 1000,
                "item": {
                    "type": "track",
                    "name": "Night Drive",
                    "duration_ms": 200000,
                    "artists": [{"name": "Nova"}],
                    "album": {
                        "name": "Lights",
                        "images": [{"url": "https://example.com/cover.jpg"}],
                    },
                },
            },
        ):
            response = self.client.get(
                reverse("spotify_overlay_state", args=[self.overlay.public_token])
            )

        payload = response.json()
        self.assertEqual(payload["playback"]["title"], "Night Drive")
        self.assertEqual(payload["playback"]["artist"], "Nova")
        self.assertEqual(payload["elements"], self.overlay.elements)
        self.assertEqual(payload["browser_source_width"], 800)
        self.assertEqual(payload["browser_source_height"], 316)
        self.assertEqual(payload["background_color"], self.overlay.background_color)
        self.assertEqual(payload["background_opacity"], self.overlay.background_opacity)
        self.assertEqual(payload["border_color"], self.overlay.border_color)
        self.assertEqual(payload["border_width"], self.overlay.border_width)
        self.assertNotIn("spotify_access_token", payload)
        self.assertNotIn("spotify_refresh_token", payload)

    def test_shared_connection_reuses_cached_playback_across_overlays(self):
        connection = SpotifyConnection.objects.create(
            owner=self.user,
            access_token="secret-access-token",
            refresh_token="secret-refresh-token",
            token_expires_at=timezone.now() + timedelta(hours=1),
        )
        self.overlay.connection = connection
        self.overlay.save(update_fields=["connection"])
        second_overlay = SpotifyOverlay.objects.create(
            owner=self.user,
            connection=connection,
            name="Second layout",
        )
        playback_response = {
            "is_playing": True,
            "progress_ms": 1000,
            "item": {
                "type": "track",
                "name": "Night Drive",
                "duration_ms": 200000,
                "artists": [{"name": "Nova"}],
                "album": {"name": "Lights", "images": []},
            },
        }

        with patch("app.spotify_api._api_request", return_value=playback_response) as api_request:
            first_response = self.client.get(
                reverse("spotify_overlay_state", args=[self.overlay.public_token])
            )
            second_response = self.client.get(
                reverse("spotify_overlay_state", args=[second_overlay.public_token])
            )

        self.assertEqual(first_response.status_code, 200)
        self.assertEqual(second_response.status_code, 200)
        self.assertEqual(second_response.json()["playback"]["title"], "Night Drive")
        self.assertEqual(api_request.call_count, 2)

    def test_public_state_includes_upcoming_queue_tracks(self):
        connection = SpotifyConnection.objects.create(
            owner=self.user,
            access_token="secret-access-token",
            refresh_token="secret-refresh-token",
            token_expires_at=timezone.now() + timedelta(hours=1),
        )
        self.overlay.connection = connection
        self.overlay.save(update_fields=["connection"])

        def fake_api_request(url, access_token):
            if url == spotify_api.QUEUE_URL:
                return {
                    "queue": [
                        {"type": "track", "name": "Solar Flare", "artists": [{"name": "Nova"}]},
                        {
                            "type": "track",
                            "name": "Afterglow",
                            "artists": [{"name": "Kilo Bloom"}],
                        },
                    ]
                }
            return {
                "is_playing": True,
                "progress_ms": 1000,
                "item": {
                    "type": "track",
                    "name": "Night Drive",
                    "duration_ms": 200000,
                    "artists": [{"name": "Nova"}],
                    "album": {"name": "Lights", "images": []},
                },
            }

        with patch("app.spotify_api._api_request", side_effect=fake_api_request):
            response = self.client.get(
                reverse("spotify_overlay_state", args=[self.overlay.public_token])
            )

        self.assertEqual(
            response.json()["playback"]["queue"],
            [
                {"title": "Solar Flare", "artist": "Nova"},
                {"title": "Afterglow", "artist": "Kilo Bloom"},
            ],
        )

    def test_queue_fetch_failure_does_not_break_currently_playing(self):
        connection = SpotifyConnection.objects.create(
            owner=self.user,
            access_token="secret-access-token",
            refresh_token="secret-refresh-token",
            token_expires_at=timezone.now() + timedelta(hours=1),
        )
        self.overlay.connection = connection
        self.overlay.save(update_fields=["connection"])

        def fake_api_request(url, access_token):
            if url == spotify_api.QUEUE_URL:
                raise spotify_api.SpotifyAPIError("insufficient scope", status_code=403)
            return {
                "is_playing": True,
                "progress_ms": 1000,
                "item": {
                    "type": "track",
                    "name": "Night Drive",
                    "duration_ms": 200000,
                    "artists": [{"name": "Nova"}],
                    "album": {"name": "Lights", "images": []},
                },
            }

        with patch("app.spotify_api._api_request", side_effect=fake_api_request):
            response = self.client.get(
                reverse("spotify_overlay_state", args=[self.overlay.public_token])
            )

        payload = response.json()["playback"]
        self.assertEqual(payload["title"], "Night Drive")
        self.assertEqual(payload["queue"], [])

    def test_disconnect_clears_the_shared_connection_for_all_overlays(self):
        connection = SpotifyConnection.objects.create(
            owner=self.user,
            access_token="secret-access-token",
            refresh_token="secret-refresh-token",
        )
        self.overlay.connection = connection
        self.overlay.save(update_fields=["connection"])
        second_overlay = SpotifyOverlay.objects.create(
            owner=self.user,
            connection=connection,
            name="Second layout",
        )

        response = self.client.post(reverse("spotify_disconnect", args=[self.overlay.pk]))
        connection.refresh_from_db()
        self.overlay.refresh_from_db()
        second_overlay.refresh_from_db()

        self.assertRedirects(response, reverse("spotify_manage", args=[self.overlay.pk]))
        self.assertFalse(connection.is_connected)
        self.assertFalse(self.overlay.is_spotify_connected)
        self.assertFalse(second_overlay.is_spotify_connected)

    @override_settings(
        SPOTIFY_CLIENT_ID="client-id",
        SPOTIFY_CLIENT_SECRET="client-secret",
        SPOTIFY_REDIRECT_URI="http://testserver/spotify/callback/",
    )
    def test_connect_starts_authorization_code_flow_with_state(self):
        response = self.client.get(reverse("spotify_connect", args=[self.overlay.pk]))

        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith("https://accounts.spotify.com/authorize?"))
        self.assertIn("user-read-currently-playing", response.url)
        self.assertEqual(self.client.session["spotify_oauth"]["overlay_id"], self.overlay.pk)

    @override_settings(
        SPOTIFY_CLIENT_ID="client-id",
        SPOTIFY_CLIENT_SECRET="client-secret",
        SPOTIFY_REDIRECT_URI="http://testserver/spotify/callback/",
    )
    @patch("app.views.spotify_api.exchange_authorization_code")
    def test_callback_connects_the_overlay_after_state_validation(self, exchange):
        session = self.client.session
        session["spotify_oauth"] = {"state": "secure-state", "overlay_id": self.overlay.pk}
        session.save()

        response = self.client.get(
            reverse("spotify_callback"),
            {"state": "secure-state", "code": "authorization-code"},
        )

        self.assertRedirects(response, reverse("spotify_manage", args=[self.overlay.pk]))
        exchange.assert_called_once()

    def start_oauth_session(self, overlay_id=None, state="expected"):
        session = self.client.session
        session["spotify_oauth"] = {"state": state, "overlay_id": overlay_id or self.overlay.pk}
        session.save()

    def test_foreign_overlay_routes_return_404_without_changes(self):
        other_user = User.objects.create_user(username="spotify-intruder")
        self.client.force_login(other_user)
        public_token = self.overlay.public_token
        requests = (
            ("get", "spotify_manage"),
            ("post", "spotify_manage"),
            ("post", "spotify_delete"),
            ("post", "spotify_disconnect"),
            ("get", "spotify_connect"),
        )

        for method, name in requests:
            with self.subTest(route=name, method=method):
                url = reverse(name, args=[self.overlay.pk])
                response = getattr(self.client, method)(url, self.spotify_form_data(name="X"))
                self.assertEqual(response.status_code, 404)

        self.overlay.refresh_from_db()
        self.assertEqual(self.overlay.name, "Desk Setup")
        self.assertEqual(self.overlay.public_token, public_token)
        self.assertNotIn("spotify_oauth", self.client.session)

    def test_anonymous_users_cannot_reach_oauth_routes(self):
        self.client.logout()

        for url in (
            reverse("spotify_connect", args=[self.overlay.pk]),
            reverse("spotify_callback"),
            reverse("spotify_disconnect", args=[self.overlay.pk]),
            reverse("spotify_delete", args=[self.overlay.pk]),
        ):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_create_with_invalid_data_rerenders_without_saving(self):
        candidate = SpotifyOverlay()
        data = {
            field_name: getattr(candidate, field_name) or ""
            for field_name in SpotifyOverlayForm.Meta.fields
        }
        data.update(
            {
                "name": "Broken",
                "elements": json.dumps(candidate.elements),
                "background_color": "nope",
            }
        )

        response = self.client.post(reverse("spotify_create"), data)

        self.assertEqual(response.status_code, 200)
        self.assertIn("background_color", response.context["form"].errors)
        self.assertFalse(SpotifyOverlay.objects.filter(name="Broken").exists())

    def test_manage_post_saves_valid_and_rejects_invalid_data(self):
        url = reverse("spotify_manage", args=[self.overlay.pk])

        invalid = self.client.post(url, self.spotify_form_data(elements="not json"))
        self.assertEqual(invalid.status_code, 200)
        self.assertIn("elements", invalid.context["form"].errors)

        valid = self.client.post(url, self.spotify_form_data(name="Renamed"))
        self.overlay.refresh_from_db()
        self.assertRedirects(valid, url)
        self.assertEqual(self.overlay.name, "Renamed")
        self.assertEqual(overlay_versions.versions_for(self.overlay).count(), 2)

    def test_autosave_rejects_unknown_elements(self):
        elements = [*self.overlay.elements, {"id": "evil", "type": "script"}]

        response = self.client.post(
            reverse("spotify_autosave", args=[self.overlay.pk]),
            self.spotify_form_data(elements=json.dumps(elements)),
        )

        self.overlay.refresh_from_db()
        self.assertEqual(response.status_code, 400)
        self.assertIn("elements", response.json()["errors"])
        self.assertNotIn("evil", json.dumps(self.overlay.elements))

    def test_delete_removes_overlay_and_versions_but_keeps_the_connection(self):
        connection = SpotifyConnection.objects.create(owner=self.user, access_token="secret")
        self.overlay.connection = connection
        self.overlay.save(update_fields=["connection"])
        overlay_versions.record_version(self.overlay)

        response = self.client.post(reverse("spotify_delete", args=[self.overlay.pk]))

        self.assertRedirects(response, f"{reverse('overlay_dashboard')}#spotify-overlays")
        self.assertFalse(SpotifyOverlay.objects.filter(pk=self.overlay.pk).exists())
        self.assertFalse(
            OverlayVersion.objects.filter(
                overlay_type=overlay_transfer.SPOTIFY_TYPE,
                overlay_id=self.overlay.pk,
            ).exists()
        )
        self.assertTrue(SpotifyConnection.objects.filter(pk=connection.pk).exists())

    @override_settings(SPOTIFY_CLIENT_ID="", SPOTIFY_CLIENT_SECRET="")
    def test_connect_without_credentials_redirects_back_to_editor(self):
        response = self.client.get(reverse("spotify_connect", args=[self.overlay.pk]))

        self.assertRedirects(
            response,
            reverse("spotify_manage", args=[self.overlay.pk]),
            fetch_redirect_response=False,
        )
        self.assertNotIn("spotify_oauth", self.client.session)

    def test_callback_rejects_missing_session_and_wrong_state(self):
        dashboard_url = f"{reverse('overlay_dashboard')}#spotify-overlays"

        with patch("app.views.spotify_api.exchange_authorization_code") as exchange:
            no_session = self.client.get(
                reverse("spotify_callback"), {"state": "expected", "code": "c"}
            )
            self.start_oauth_session()
            wrong_state = self.client.get(
                reverse("spotify_callback"), {"state": "forged", "code": "c"}
            )
            replayed = self.client.get(
                reverse("spotify_callback"), {"state": "expected", "code": "c"}
            )

        for response in (no_session, wrong_state, replayed):
            self.assertRedirects(response, dashboard_url, fetch_redirect_response=False)
        exchange.assert_not_called()

    def test_callback_cannot_connect_a_foreign_overlay(self):
        other_user = User.objects.create_user(username="spotify-victim")
        foreign = SpotifyOverlay.objects.create(owner=other_user, name="Foreign")
        self.start_oauth_session(overlay_id=foreign.pk)

        with patch("app.views.spotify_api.exchange_authorization_code") as exchange:
            response = self.client.get(
                reverse("spotify_callback"), {"state": "expected", "code": "c"}
            )

        self.assertEqual(response.status_code, 404)
        exchange.assert_not_called()

    def test_callback_handles_denied_access_and_missing_code(self):
        manage_url = reverse("spotify_manage", args=[self.overlay.pk])

        for params in (
            {"state": "expected", "error": "access_denied"},
            {"state": "expected"},
        ):
            with self.subTest(params=params):
                self.start_oauth_session()
                with patch("app.views.spotify_api.exchange_authorization_code") as exchange:
                    response = self.client.get(reverse("spotify_callback"), params)

                self.assertRedirects(response, manage_url, fetch_redirect_response=False)
                exchange.assert_not_called()

    def test_callback_reports_exchange_failure_without_upstream_details(self):
        self.start_oauth_session()

        with patch(
            "app.views.spotify_api.exchange_authorization_code",
            side_effect=spotify_api.SpotifyAPIError("upstream secret detail", status_code=400),
        ):
            response = self.client.get(
                reverse("spotify_callback"), {"state": "expected", "code": "c"}
            )

        notices = [str(message) for message in get_messages(response.wsgi_request)]
        self.assertRedirects(
            response,
            reverse("spotify_manage", args=[self.overlay.pk]),
            fetch_redirect_response=False,
        )
        self.assertEqual(len(notices), 1)
        self.assertNotIn("upstream secret detail", notices[0])
        self.assertFalse(self.overlay.is_spotify_connected)

    def test_public_routes_return_404_for_unknown_tokens(self):
        self.client.logout()
        unknown = "00000000-0000-0000-0000-000000000000"

        for name in ("spotify_overlay", "spotify_overlay_state"):
            with self.subTest(route=name):
                self.assertEqual(self.client.get(reverse(name, args=[unknown])).status_code, 404)


def fake_urlopen_response(body):
    response = MagicMock()
    response.__enter__.return_value.read.return_value = body
    return response


def http_error(code, body=b""):
    return urlerror.HTTPError("https://example.com", code, "error", {}, BytesIO(body))


class SpotifyAPIClientTests(TestCase):
    track_response = {
        "is_playing": True,
        "progress_ms": 1000,
        "item": {
            "type": "track",
            "name": "Night Drive",
            "duration_ms": 200000,
            "artists": [{"name": "Nova"}],
            "album": {"name": "Lights", "images": []},
        },
    }

    def setUp(self):
        self.user = User.objects.create_user(username="spotify-api-owner")
        self.connection = SpotifyConnection.objects.create(
            owner=self.user,
            access_token="old-access",
            refresh_token="refresh-secret",
            token_expires_at=timezone.now() + timedelta(hours=1),
        )

    def expire_access_token(self):
        self.connection.token_expires_at = timezone.now() - timedelta(minutes=1)
        self.connection.save()

    def test_expired_token_is_refreshed_before_the_request(self):
        self.expire_access_token()

        with (
            patch(
                "app.spotify_api._token_request",
                return_value={"access_token": "new-access", "expires_in": 3600},
            ) as token_request,
            patch("app.spotify_api._api_request", return_value=None) as api_request,
        ):
            spotify_api.current_playback(self.connection)

        self.connection.refresh_from_db()
        token_request.assert_called_once_with(
            {"grant_type": "refresh_token", "refresh_token": "refresh-secret"}
        )
        self.assertEqual(api_request.call_args_list[0].args[1], "new-access")
        self.assertEqual(self.connection.access_token, "new-access")
        self.assertEqual(self.connection.refresh_token, "refresh-secret")
        self.assertGreater(self.connection.token_expires_at, timezone.now())

    def test_rotated_refresh_token_is_stored(self):
        self.expire_access_token()

        with (
            patch(
                "app.spotify_api._token_request",
                return_value={"access_token": "new-access", "refresh_token": "rotated"},
            ),
            patch("app.spotify_api._api_request", return_value=None),
        ):
            spotify_api.current_playback(self.connection)

        self.connection.refresh_from_db()
        self.assertEqual(self.connection.refresh_token, "rotated")

    def test_api_401_refreshes_once_and_retries(self):
        with (
            patch(
                "app.spotify_api._api_request",
                side_effect=[
                    spotify_api.SpotifyAPIError("expired", status_code=401),
                    self.track_response,
                    None,
                ],
            ) as api_request,
            patch(
                "app.spotify_api._token_request",
                return_value={"access_token": "new-access"},
            ) as token_request,
        ):
            playback = spotify_api.current_playback(self.connection)

        self.assertEqual(playback["title"], "Night Drive")
        token_request.assert_called_once()
        self.assertEqual(api_request.call_args_list[1].args[1], "new-access")

    def test_api_401_without_refresh_token_is_raised(self):
        self.connection.refresh_token = ""
        self.connection.save()

        with (
            patch(
                "app.spotify_api._api_request",
                side_effect=spotify_api.SpotifyAPIError("expired", status_code=401),
            ),
            patch("app.spotify_api._token_request") as token_request,
        ):
            with self.assertRaises(spotify_api.SpotifyAPIError):
                spotify_api.current_playback(self.connection)

        token_request.assert_not_called()

    def test_missing_tokens_raise_not_connected(self):
        self.connection.access_token = ""
        self.connection.refresh_token = ""
        self.connection.save()

        with self.assertRaises(spotify_api.SpotifyAPIError) as raised:
            spotify_api.current_playback(self.connection)

        self.assertEqual(raised.exception.status_code, 401)

    def test_token_response_without_access_token_is_rejected(self):
        with self.assertRaises(spotify_api.SpotifyAPIError):
            spotify_api._store_token_response(self.connection, {"expires_in": 3600})

        self.connection.refresh_from_db()
        self.assertEqual(self.connection.access_token, "old-access")

    def test_invalid_expires_in_falls_back_to_one_hour(self):
        spotify_api._store_token_response(
            self.connection,
            {"access_token": "new-access", "expires_in": "soon"},
        )

        remaining = self.connection.token_expires_at - timezone.now()
        self.assertGreater(remaining, timedelta(minutes=59))
        self.assertLessEqual(remaining, timedelta(hours=1))

    def test_token_refresh_clears_the_playback_cache(self):
        self.connection.playback_cache = {"playback": {"title": "Old"}}
        self.connection.playback_cached_at = timezone.now()
        self.connection.save()

        spotify_api._store_token_response(self.connection, {"access_token": "new-access"})
        self.connection.refresh_from_db()

        self.assertEqual(self.connection.playback_cache, {})
        self.assertIsNone(self.connection.playback_cached_at)

    @override_settings(SPOTIFY_PLAYBACK_CACHE_SECONDS=15)
    def test_fresh_cache_is_served_without_upstream_request(self):
        cached = {"playback": {"title": "Cached"}, "error": False, "needs_reconnect": False}
        self.connection.playback_cache = cached
        self.connection.playback_cached_at = timezone.now()
        self.connection.save()

        with patch("app.spotify_api._api_request") as api_request:
            state = spotify_api.cached_playback_state(self.connection)

        self.assertEqual(state, cached)
        api_request.assert_not_called()

    def test_refresh_lease_returns_last_known_playback_during_parallel_fetch(self):
        cached = {"playback": {"title": "Last known"}, "error": False, "needs_reconnect": False}
        self.connection.playback_cache = cached
        self.connection.playback_cached_at = timezone.now() - timedelta(minutes=1)
        self.connection.playback_refresh_started_at = timezone.now()
        self.connection.save()

        with patch("app.spotify_api._api_request") as api_request:
            state = spotify_api.cached_playback_state(self.connection)

        self.assertEqual(state, cached)
        api_request.assert_not_called()

    def test_auth_failure_is_cached_as_needs_reconnect(self):
        self.expire_access_token()

        with patch(
            "app.spotify_api._token_request",
            side_effect=spotify_api.SpotifyAPIError("invalid_grant", status_code=400),
        ):
            state = spotify_api.cached_playback_state(self.connection)

        self.connection.refresh_from_db()
        self.assertTrue(state["error"])
        self.assertTrue(state["needs_reconnect"])
        self.assertEqual(self.connection.playback_cache, state)
        self.assertIsNone(self.connection.playback_refresh_started_at)

    def test_upstream_outage_is_not_a_reconnect_and_hides_upstream_message(self):
        overlay = SpotifyOverlay.objects.create(owner=self.user, connection=self.connection)

        with patch(
            "app.spotify_api._api_request",
            side_effect=spotify_api.SpotifyAPIError("internal upstream detail", status_code=503),
        ):
            payload = spotify_api.overlay_state_payload(overlay)

        self.assertTrue(payload["error"])
        self.assertNotIn("internal upstream detail", payload["error"])
        self.assertFalse(payload["needs_reconnect"])
        self.assertEqual(payload["playback"]["is_playing"], False)

    def test_upstream_outage_keeps_the_last_track_for_a_limited_time(self):
        for minutes, expected in ((1, "Last song"), (11, spotify_api.empty_playback()["title"])):
            with self.subTest(minutes=minutes):
                fetched_at = timezone.now() - timedelta(minutes=minutes)
                self.connection.playback_cache = {
                    "playback": {
                        "title": "Last song",
                        "fetched_at": int(fetched_at.timestamp() * 1000),
                    }
                }
                self.connection.playback_cached_at = fetched_at
                self.connection.save()
                # Also covers the token refresh, which clears the stored cache.
                self.expire_access_token()

                with (
                    patch("app.spotify_api._token_request", return_value={"access_token": "fresh"}),
                    patch(
                        "app.spotify_api._api_request",
                        side_effect=spotify_api.SpotifyAPIError("down", status_code=503),
                    ),
                ):
                    state = spotify_api.cached_playback_state(self.connection)

                self.assertTrue(state["error"])
                self.assertEqual(state["playback"]["title"], expected)

    def test_episode_playback_uses_show_metadata_and_clamps_progress(self):
        episode_response = {
            "is_playing": False,
            "progress_ms": 999999,
            "item": {
                "type": "episode",
                "name": "Episode 12",
                "duration_ms": 60000,
                "show": {"name": "Dev Talk", "images": [{"url": "https://example.com/s.jpg"}]},
            },
        }

        with patch("app.spotify_api._api_request", side_effect=[episode_response, None]):
            playback = spotify_api.current_playback(self.connection)

        self.assertEqual(playback["artist"], "Dev Talk")
        self.assertEqual(playback["album"], "Dev Talk")
        self.assertEqual(playback["image_url"], "https://example.com/s.jpg")
        self.assertEqual(playback["progress_ms"], 60000)

    def test_read_json_response_maps_http_error_message_and_status(self):
        body = json.dumps({"error": {"status": 429, "message": "rate limited"}}).encode()

        with patch("app.spotify_api.urlrequest.urlopen", side_effect=http_error(429, body)):
            with self.assertRaises(spotify_api.SpotifyAPIError) as raised:
                spotify_api._read_json_response(object())

        self.assertEqual(str(raised.exception), "rate limited")
        self.assertEqual(raised.exception.status_code, 429)

    def test_read_json_response_handles_unparseable_error_body(self):
        with patch("app.spotify_api.urlrequest.urlopen", side_effect=http_error(502, b"<html>")):
            with self.assertRaises(spotify_api.SpotifyAPIError) as raised:
                spotify_api._read_json_response(object())

        self.assertNotIn("<html>", str(raised.exception))
        self.assertEqual(raised.exception.status_code, 502)

    def test_read_json_response_handles_network_failure(self):
        for failure in (urlerror.URLError("offline"), TimeoutError()):
            with self.subTest(failure=failure):
                with patch("app.spotify_api.urlrequest.urlopen", side_effect=failure):
                    with self.assertRaises(spotify_api.SpotifyAPIError) as raised:
                        spotify_api._read_json_response(object())

                self.assertIsNone(raised.exception.status_code)

    def test_read_json_response_handles_empty_and_invalid_bodies(self):
        with patch("app.spotify_api.urlrequest.urlopen", return_value=fake_urlopen_response(b"")):
            self.assertIsNone(spotify_api._read_json_response(object(), allow_empty=True))
            with self.assertRaises(spotify_api.SpotifyAPIError):
                spotify_api._read_json_response(object())

        with patch(
            "app.spotify_api.urlrequest.urlopen",
            return_value=fake_urlopen_response(b"not json"),
        ):
            with self.assertRaises(spotify_api.SpotifyAPIError):
                spotify_api._read_json_response(object())

    @override_settings(SPOTIFY_CLIENT_ID="", SPOTIFY_CLIENT_SECRET="")
    def test_token_request_requires_configured_credentials(self):
        with patch("app.spotify_api.urlrequest.urlopen") as urlopen:
            with self.assertRaises(spotify_api.SpotifyAPIError):
                spotify_api._token_request({"grant_type": "refresh_token"})

        urlopen.assert_not_called()


class TimerOverlayModelAndFormTests(TestCase):
    def test_countdown_uses_persisted_elapsed_time(self):
        started_at = timezone.now() - timedelta(seconds=12)
        timer = TimerOverlay(
            duration_seconds=60,
            accumulated_seconds=8,
            is_running=True,
            started_at=started_at,
        )

        self.assertEqual(timer.elapsed_seconds(), 20)
        self.assertEqual(timer.display_seconds(), 40)
        self.assertEqual(timer.formatted_time(), "00:40")

    def test_stopwatch_counts_up(self):
        timer = TimerOverlay(
            mode=TimerOverlay.MODE_STOPWATCH,
            accumulated_seconds=65,
        )

        self.assertEqual(timer.display_seconds(), 65)
        self.assertEqual(timer.formatted_time(), "01:05")

    def test_form_combines_duration_fields(self):
        timer = TimerOverlay()
        data = {
            "name": "Break Timer",
            "label": "Back in",
            "mode": TimerOverlay.MODE_COUNTDOWN,
            "duration_hours": 1,
            "duration_minutes": 2,
            "duration_seconds_part": 3,
            "design_template": timer.design_template,
            "background_color": timer.background_color,
            "background_opacity": timer.background_opacity,
            "text_color": timer.text_color,
            "accent_color": timer.accent_color,
            "border_color": timer.border_color,
            "border_width": timer.border_width,
            "corner_radius": timer.corner_radius,
            "overlay_width": timer.overlay_width,
            "overlay_height": timer.overlay_height,
            "label_text_size": timer.label_text_size,
            "timer_text_size": timer.timer_text_size,
            "show_progress": True,
            "shadow_enabled": True,
        }
        form = TimerOverlayForm(data=data, instance=timer)

        self.assertTrue(form.is_valid(), form.errors)
        saved_timer = form.save()
        self.assertEqual(saved_timer.duration_seconds, 3723)

    def test_form_rejects_zero_duration(self):
        timer = TimerOverlay()
        data = {
            "name": "Timer",
            "label": "",
            "mode": TimerOverlay.MODE_COUNTDOWN,
            "duration_hours": 0,
            "duration_minutes": 0,
            "duration_seconds_part": 0,
            "design_template": timer.design_template,
            "background_color": timer.background_color,
            "background_opacity": timer.background_opacity,
            "text_color": timer.text_color,
            "accent_color": timer.accent_color,
            "border_color": timer.border_color,
            "border_width": timer.border_width,
            "corner_radius": timer.corner_radius,
            "overlay_width": timer.overlay_width,
            "overlay_height": timer.overlay_height,
            "label_text_size": timer.label_text_size,
            "timer_text_size": timer.timer_text_size,
        }
        form = TimerOverlayForm(data=data, instance=timer)

        self.assertFalse(form.is_valid())
        self.assertIn("duration_seconds_part", form.errors)


class TimerOverlayEndpointTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="timer-owner")
        self.client.force_login(self.user)
        self.timer = TimerOverlay.objects.create(
            owner=self.user,
            name="Starting Soon",
            label="Live in",
            duration_seconds=300,
        )

    def timer_form_data(self, **updates):
        hours, remainder = divmod(self.timer.duration_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        data = {
            "name": self.timer.name,
            "label": self.timer.label,
            "mode": self.timer.mode,
            "duration_hours": hours,
            "duration_minutes": minutes,
            "duration_seconds_part": seconds,
            "design_template": self.timer.design_template,
            "background_color": self.timer.background_color,
            "background_opacity": self.timer.background_opacity,
            "text_color": self.timer.text_color,
            "accent_color": self.timer.accent_color,
            "border_color": self.timer.border_color,
            "border_width": self.timer.border_width,
            "corner_radius": self.timer.corner_radius,
            "overlay_width": self.timer.overlay_width,
            "overlay_height": self.timer.overlay_height,
            "label_text_size": self.timer.label_text_size,
            "timer_text_size": self.timer.timer_text_size,
            "show_progress": self.timer.show_progress,
            "shadow_enabled": self.timer.shadow_enabled,
        }
        data.update(updates)
        return data

    def test_manage_page_contains_editor_controls_and_obs_url(self):
        response = self.client.get(reverse("timer_manage", args=[self.timer.pk]))

        self.assertContains(response, "data-timer-editor")
        self.assertContains(response, "data-timer-controls")
        self.assertContains(response, 'data-timer-action="start"')
        self.assertContains(response, reverse("timer_overlay", args=[self.timer.public_token]))
        self.assertContains(response, "data-editor-state")
        self.assertContains(response, reverse("timer_autosave", args=[self.timer.pk]))

    def test_autosave_updates_timer_design_and_duration(self):
        response = self.client.post(
            reverse("timer_autosave", args=[self.timer.pk]),
            self.timer_form_data(
                duration_minutes=10,
                accent_color="#ff8800",
                timer_text_size=92,
            ),
        )

        self.timer.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.timer.duration_seconds, 600)
        self.assertEqual(self.timer.accent_color, "#ff8800")
        self.assertEqual(self.timer.timer_text_size, 92)

    def test_start_pause_and_reset_persist_timer_state(self):
        start_time = timezone.now()
        with (
            patch("app.views.timezone.now", return_value=start_time),
            patch("app.models.timezone.now", return_value=start_time),
        ):
            start_response = self.client.post(
                reverse("timer_control", args=[self.timer.pk]),
                {"action": "start"},
            )

        self.timer.refresh_from_db()
        self.assertEqual(start_response.status_code, 200)
        self.assertTrue(self.timer.is_running)
        self.assertEqual(self.timer.started_at, start_time)

        pause_time = start_time + timedelta(seconds=9)
        with (
            patch("app.views.timezone.now", return_value=pause_time),
            patch("app.models.timezone.now", return_value=pause_time),
        ):
            pause_response = self.client.post(
                reverse("timer_control", args=[self.timer.pk]),
                {"action": "pause"},
            )

        self.timer.refresh_from_db()
        self.assertEqual(pause_response.status_code, 200)
        self.assertFalse(self.timer.is_running)
        self.assertEqual(self.timer.accumulated_seconds, 9)

        reset_response = self.client.post(
            reverse("timer_control", args=[self.timer.pk]),
            {"action": "reset"},
        )
        self.timer.refresh_from_db()
        self.assertEqual(reset_response.status_code, 200)
        self.assertEqual(self.timer.accumulated_seconds, 0)
        self.assertIsNone(self.timer.started_at)

    def control(self, action):
        response = self.client.post(
            reverse("timer_control", args=[self.timer.pk]), {"action": action}
        )
        self.timer.refresh_from_db()
        return response.json()

    def test_minutes_can_be_added_and_removed_live(self):
        self.assertEqual(self.control("add5")["display_seconds"], 600)
        self.assertEqual(self.control("sub1")["display_seconds"], 540)
        self.assertEqual(self.timer.duration_seconds, 300)
        for _index in range(12):
            state = self.control("sub1")
        self.assertLessEqual(state["display_seconds"], 1)
        self.assertEqual(self.control("reset")["display_seconds"], 300)

    def test_finished_countdown_continues_with_exactly_the_added_time(self):
        TimerOverlay.objects.filter(pk=self.timer.pk).update(
            is_running=True, started_at=timezone.now() - timedelta(hours=2)
        )

        state = self.control("add1")

        self.assertEqual(state["display_seconds"], 60)
        self.assertTrue(state["is_running"])
        self.assertEqual(state["duration_seconds"], 360)

    def test_saving_the_editor_keeps_time_added_in_the_meantime(self):
        stale = TimerOverlay.objects.get(pk=self.timer.pk)
        TimerOverlay.objects.filter(pk=self.timer.pk).update(bonus_seconds=300)
        form = TimerOverlayForm(data=self.timer_form_data(name="Renamed"), instance=stale)
        self.assertTrue(form.is_valid(), form.errors)

        form.save()

        self.timer.refresh_from_db()
        self.assertEqual((self.timer.name, self.timer.bonus_seconds), ("Renamed", 300))

    def test_subathon_settings_survive_versions_and_transfer_and_old_files_get_defaults(self):
        self.client.post(
            reverse("timer_autosave", args=[self.timer.pk]),
            self.timer_form_data(
                subathon_enabled="on",
                subscription_seconds=120,
                gift_seconds="",
                bits_seconds=30,
                end_text="Danke!",
                end_effect="confetti",
            ),
        )
        self.timer.refresh_from_db()
        self.assertEqual((self.timer.subscription_seconds, self.timer.gift_seconds), (120, 0))

        payload = overlay_transfer.timer_export_payload(self.timer)
        imported = overlay_transfer.import_payload(payload, self.user)
        self.assertTrue(imported.subathon_enabled)
        self.assertEqual((imported.end_text, imported.end_effect), ("Danke!", "confetti"))

        for name in ("subathon_enabled", "gift_seconds", "end_text", "end_effect"):
            del payload["overlay"][name]
        old = overlay_transfer.import_payload(payload, self.user)
        self.assertFalse(old.subathon_enabled)
        self.assertEqual((old.gift_seconds, old.end_effect), (300, "none"))

    def test_public_state_does_not_expose_owner_or_public_token(self):
        self.client.logout()
        response = self.client.get(reverse("timer_overlay_state", args=[self.timer.public_token]))
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["mode"], TimerOverlay.MODE_COUNTDOWN)
        self.assertEqual(payload["display_seconds"], 300)
        self.assertIn("design", payload)
        self.assertNotIn("owner", payload)
        self.assertNotIn("public_token", payload)

    def test_duplicate_and_transfer_reset_runtime_state(self):
        self.timer.accumulated_seconds = 42
        self.timer.started_at = timezone.now()
        self.timer.is_running = True
        self.timer.save()

        duplicate_response = self.client.post(reverse("timer_duplicate", args=[self.timer.pk]))
        duplicate = TimerOverlay.objects.exclude(pk=self.timer.pk).get()

        self.assertRedirects(
            duplicate_response,
            f"{reverse('overlay_dashboard')}#timer-overlays",
            fetch_redirect_response=False,
        )
        self.assertEqual(duplicate.duration_seconds, self.timer.duration_seconds)
        self.assertEqual(duplicate.accumulated_seconds, 0)
        self.assertFalse(duplicate.is_running)
        self.assertNotEqual(duplicate.public_token, self.timer.public_token)

        export_response = self.client.get(reverse("timer_export", args=[self.timer.pk]))
        payload = json.loads(export_response.content)
        self.assertEqual(payload["type"], "timer")
        self.assertNotIn("started_at", payload["overlay"])
        self.assertNotIn("is_running", payload["overlay"])

        upload = SimpleUploadedFile(
            "timer.json",
            json.dumps(payload).encode("utf-8"),
            content_type="application/json",
        )
        import_response = self.client.post(reverse("overlay_import"), {"overlay_file": upload})
        imported = TimerOverlay.objects.filter(name=self.timer.name).exclude(pk=self.timer.pk).get()
        self.assertRedirects(
            import_response,
            f"{reverse('overlay_dashboard')}#timer-overlays",
            fetch_redirect_response=False,
        )
        self.assertEqual(imported.duration_seconds, self.timer.duration_seconds)
        self.assertFalse(imported.is_running)
        self.assertEqual(imported.accumulated_seconds, 0)

    def test_create_assigns_signed_in_owner(self):
        self.timer.delete()
        candidate = TimerOverlay()
        data = self.timer_form_data(name="Break", duration_minutes=2)
        response = self.client.post(reverse("timer_create"), data)

        created = TimerOverlay.objects.get(name="Break")
        self.assertRedirects(response, reverse("timer_manage", args=[created.pk]))
        self.assertEqual(created.owner, self.user)
        self.assertEqual(created.duration_seconds, 120)
        self.assertEqual(created.accent_color, candidate.accent_color)

    def test_create_with_invalid_data_rerenders_without_saving(self):
        response = self.client.post(
            reverse("timer_create"),
            self.timer_form_data(name="Broken", background_color="nope"),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn("background_color", response.context["form"].errors)
        self.assertFalse(TimerOverlay.objects.filter(name="Broken").exists())

    def test_manage_post_saves_valid_and_rejects_invalid_data(self):
        url = reverse("timer_manage", args=[self.timer.pk])

        invalid = self.client.post(url, self.timer_form_data(background_color="nope"))
        self.timer.refresh_from_db()
        self.assertEqual(invalid.status_code, 200)
        self.assertNotEqual(self.timer.background_color, "nope")

        valid = self.client.post(url, self.timer_form_data(name="Break", duration_minutes=10))
        self.timer.refresh_from_db()
        self.assertRedirects(valid, url)
        self.assertEqual(self.timer.name, "Break")
        self.assertEqual(self.timer.duration_seconds, 600)

    def test_autosave_returns_400_for_invalid_data(self):
        response = self.client.post(
            reverse("timer_autosave", args=[self.timer.pk]),
            self.timer_form_data(name="Changed", mode="sideways"),
        )

        self.timer.refresh_from_db()
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])
        self.assertIn("mode", response.json()["errors"])
        self.assertEqual(self.timer.name, "Starting Soon")

    def test_control_rejects_unknown_action(self):
        response = self.client.post(
            reverse("timer_control", args=[self.timer.pk]), {"action": "explode"}
        )

        self.timer.refresh_from_db()
        self.assertEqual(response.status_code, 400)
        self.assertFalse(self.timer.is_running)

    def test_start_after_finished_countdown_restarts_from_zero(self):
        self.timer.accumulated_seconds = self.timer.duration_seconds
        self.timer.save()

        response = self.client.post(
            reverse("timer_control", args=[self.timer.pk]), {"action": "start"}
        )

        self.timer.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertTrue(self.timer.is_running)
        self.assertEqual(self.timer.accumulated_seconds, 0)

    def test_foreign_timer_routes_return_404_without_changes(self):
        other_user = User.objects.create_user(username="timer-intruder")
        self.client.force_login(other_user)
        public_token = self.timer.public_token

        for method, name, data in (
            ("get", "timer_manage", {}),
            ("post", "timer_manage", self.timer_form_data(name="Hijacked")),
            ("post", "timer_autosave", self.timer_form_data(name="Hijacked")),
            ("post", "timer_control", {"action": "start"}),
            ("post", "timer_delete", {}),
            ("post", "timer_duplicate", {}),
            ("get", "timer_export", {}),
            ("post", "timer_renew_obs_link", {}),
        ):
            with self.subTest(route=name, method=method):
                url = reverse(name, args=[self.timer.pk])
                self.assertEqual(getattr(self.client, method)(url, data).status_code, 404)

        self.timer.refresh_from_db()
        self.assertEqual(self.timer.name, "Starting Soon")
        self.assertFalse(self.timer.is_running)
        self.assertEqual(self.timer.public_token, public_token)
        self.assertEqual(TimerOverlay.objects.count(), 1)

    def test_delete_removes_timer_and_versions(self):
        overlay_versions.record_version(self.timer)

        response = self.client.post(reverse("timer_delete", args=[self.timer.pk]))

        self.assertRedirects(response, f"{reverse('overlay_dashboard')}#timer-overlays")
        self.assertFalse(TimerOverlay.objects.filter(pk=self.timer.pk).exists())
        self.assertFalse(
            OverlayVersion.objects.filter(
                overlay_type=overlay_transfer.TIMER_TYPE,
                overlay_id=self.timer.pk,
            ).exists()
        )

    def test_renew_obs_link_invalidates_old_url_and_ignores_external_next(self):
        old_url = reverse("timer_overlay_state", args=[self.timer.public_token])

        response = self.client.post(
            reverse("timer_renew_obs_link", args=[self.timer.pk]),
            {"next": "https://evil.example/phish"},
        )

        self.timer.refresh_from_db()
        self.assertRedirects(response, reverse("overlay_dashboard"))
        self.assertEqual(self.client.get(old_url).status_code, 404)
        new_url = reverse("timer_overlay_state", args=[self.timer.public_token])
        self.assertEqual(self.client.get(new_url).status_code, 200)


class SceneOverlayEndpointTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="scene-owner")
        self.client.force_login(self.user)
        self.scene = SceneOverlay.objects.create(
            owner=self.user,
            name="Scenes",
            starting_message="Grab a drink",
            starting_countdown_minutes=5,
            brb_countdown_minutes=0,
        )

    def scene_form_data(self, **updates):
        data = {
            field_name: getattr(self.scene, field_name)
            for field_name in overlay_transfer.SCENE_FIELDS
        }
        data.update(updates)
        return data

    def test_manage_page_contains_controls_preview_and_obs_url(self):
        response = self.client.get(reverse("scene_manage", args=[self.scene.pk]))

        self.assertContains(response, "data-scene-editor")
        self.assertContains(response, 'data-scene-action="brb"')
        self.assertContains(response, reverse("scene_overlay", args=[self.scene.public_token]))
        self.assertContains(response, reverse("scene_autosave", args=[self.scene.pk]))
        self.assertContains(
            response,
            reverse("scene_remote_control", args=[self.scene.control_token, "ending"]),
        )

    def test_create_assigns_owner_and_translated_default_headlines(self):
        form_page = self.client.get(reverse("scene_create"))
        self.assertEqual(form_page.status_code, 200)

        response = self.client.post(
            reverse("scene_create"), self.scene_form_data(name="Fresh", brb_headline="Pause")
        )

        created = SceneOverlay.objects.get(name="Fresh")
        self.assertRedirects(response, reverse("scene_manage", args=[created.pk]))
        self.assertEqual(created.owner, self.user)
        self.assertEqual(created.brb_headline, "Pause")

    def test_autosave_updates_texts_and_rejects_invalid_data(self):
        url = reverse("scene_autosave", args=[self.scene.pk])

        valid = self.client.post(
            url, self.scene_form_data(ending_message="  See you  ", headline_text_size=120)
        )
        invalid = self.client.post(url, self.scene_form_data(starting_countdown_minutes=999))

        self.scene.refresh_from_db()
        self.assertEqual(valid.status_code, 200)
        self.assertEqual(self.scene.ending_message, "See you")
        self.assertEqual(self.scene.headline_text_size, 120)
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("starting_countdown_minutes", invalid.json()["errors"])

    def test_switching_scenes_starts_that_scenes_countdown(self):
        now = timezone.now()
        url = reverse("scene_control", args=[self.scene.pk])

        with patch("app.views.timezone.now", return_value=now):
            starting = self.client.post(url, {"action": "starting"})
        self.scene.refresh_from_db()
        self.assertEqual(starting.status_code, 200)
        self.assertEqual(self.scene.countdown_ends_at, now + timedelta(minutes=5))
        self.assertTrue(starting.json()["has_countdown"])

        brb = self.client.post(url, {"action": "brb"})
        self.scene.refresh_from_db()
        self.assertEqual(self.scene.active_scene, SceneOverlay.SCENE_BRB)
        self.assertIsNone(self.scene.countdown_ends_at)
        self.assertFalse(brb.json()["has_countdown"])

        unknown = self.client.post(url, {"action": "explode"})
        self.assertEqual(unknown.status_code, 400)

    def test_countdown_seconds_round_up_and_stop_at_zero(self):
        now = timezone.now()
        self.scene.countdown_ends_at = now + timedelta(seconds=90, milliseconds=200)

        self.assertEqual(self.scene.countdown_seconds(now), 91)
        self.assertEqual(self.scene.formatted_countdown(now), "01:31")
        self.assertEqual(self.scene.countdown_seconds(now + timedelta(hours=1)), 0)

    def test_public_page_and_state_work_unauthenticated_without_leaks(self):
        self.client.logout()

        page = self.client.get(reverse("scene_overlay", args=[self.scene.public_token]))
        state = self.client.get(reverse("scene_overlay_state", args=[self.scene.public_token]))
        payload = state.json()

        self.assertEqual(page.status_code, 200)
        self.assertEqual(page["Cache-Control"].split(",")[0], "no-store")
        self.assertEqual(payload["scene"], SceneOverlay.SCENE_STARTING)
        self.assertEqual(payload["headline"], "Starting soon")
        self.assertEqual(payload["message"], "Grab a drink")
        for secret in ("owner", "public_token", "control_token"):
            self.assertNotIn(secret, payload)
        self.assertEqual(
            self.client.get(
                reverse("scene_overlay_state", args=[self.scene.public_token]),
                HTTP_IF_NONE_MATCH=state["ETag"],
            ).status_code,
            304,
        )

    def test_remote_control_switches_scene_without_login(self):
        self.client.logout()

        response = self.client.get(
            reverse("scene_remote_control", args=[self.scene.control_token, "ending"])
        )
        unknown = self.client.get(
            reverse("scene_remote_control", args=[self.scene.control_token, "explode"])
        )

        self.scene.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.scene.active_scene, SceneOverlay.SCENE_ENDING)
        self.assertEqual(unknown.status_code, 404)

    def test_export_import_and_duplicate_keep_texts_but_not_runtime_state(self):
        self.scene.active_scene = SceneOverlay.SCENE_BRB
        self.scene.countdown_ends_at = timezone.now()
        self.scene.save()

        export = self.client.get(reverse("scene_export", args=[self.scene.pk]))
        payload = json.loads(export.content)
        self.assertEqual(payload["type"], "scene")
        self.assertNotIn("active_scene", payload["overlay"])
        self.assertNotIn("countdown_ends_at", payload["overlay"])

        upload = SimpleUploadedFile(
            "scene.json", json.dumps(payload).encode("utf-8"), content_type="application/json"
        )
        import_response = self.client.post(reverse("overlay_import"), {"overlay_file": upload})
        self.assertRedirects(
            import_response,
            f"{reverse('overlay_dashboard')}#scene-overlays",
            fetch_redirect_response=False,
        )
        imported = SceneOverlay.objects.exclude(pk=self.scene.pk).get()
        self.assertEqual(imported.starting_message, "Grab a drink")
        self.assertEqual(imported.active_scene, SceneOverlay.SCENE_STARTING)
        self.assertIsNone(imported.countdown_ends_at)

        self.client.post(reverse("scene_duplicate", args=[self.scene.pk]))
        duplicate = SceneOverlay.objects.latest("pk")
        self.assertTrue(duplicate.name.startswith("Scenes ("))
        self.assertNotEqual(duplicate.public_token, self.scene.public_token)

    def test_version_restore_recovers_texts(self):
        overlay_versions.record_version(self.scene)
        version = overlay_versions.versions_for(self.scene).get()
        self.scene.starting_headline = "Changed"
        self.scene.save()

        response = self.client.post(
            reverse(
                "overlay_version_restore",
                args=[overlay_transfer.SCENE_TYPE, self.scene.pk, version.pk],
            )
        )

        self.scene.refresh_from_db()
        self.assertRedirects(response, reverse("scene_manage", args=[self.scene.pk]))
        self.assertEqual(self.scene.starting_headline, "Starting soon")

    def test_foreign_scene_routes_return_404_and_anonymous_users_must_log_in(self):
        other_user = User.objects.create_user(username="scene-intruder")
        self.client.force_login(other_user)

        for method, name, data in (
            ("get", "scene_manage", {}),
            ("post", "scene_autosave", self.scene_form_data(name="Hijacked")),
            ("post", "scene_control", {"action": "ending"}),
            ("post", "scene_delete", {}),
            ("post", "scene_duplicate", {}),
            ("get", "scene_export", {}),
            ("post", "scene_renew_obs_link", {}),
        ):
            with self.subTest(route=name):
                url = reverse(name, args=[self.scene.pk])
                self.assertEqual(getattr(self.client, method)(url, data).status_code, 404)

        self.scene.refresh_from_db()
        self.assertEqual(self.scene.name, "Scenes")
        self.assertEqual(self.scene.active_scene, SceneOverlay.SCENE_STARTING)
        self.assertEqual(SceneOverlay.objects.count(), 1)

        self.client.logout()
        url = reverse("scene_manage", args=[self.scene.pk])
        self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_delete_removes_scene_and_versions(self):
        overlay_versions.record_version(self.scene)

        response = self.client.post(reverse("scene_delete", args=[self.scene.pk]))

        self.assertRedirects(response, f"{reverse('overlay_dashboard')}#scene-overlays")
        self.assertFalse(SceneOverlay.objects.exists())
        self.assertFalse(
            OverlayVersion.objects.filter(overlay_type=overlay_transfer.SCENE_TYPE).exists()
        )

    def test_dashboard_lists_scene_and_preset_applies_clamped_style(self):
        dashboard = self.client.get(reverse("overlay_dashboard"))
        self.assertContains(dashboard, 'id="scene-overlays"')
        self.assertContains(dashboard, "Scenes")

        preset = OverlayPreset.objects.create(
            owner=self.user,
            name="Wide",
            style={
                "background_color": "#101010",
                "background_opacity": 50,
                "border_color": "#ffffff",
                "border_width": 24,
                "corner_radius": 100,
            },
        )
        self.client.post(
            reverse("preset_apply", args=[overlay_transfer.SCENE_TYPE, self.scene.pk]),
            {"preset_id": preset.pk},
        )
        self.scene.refresh_from_db()
        self.assertEqual((self.scene.border_width, self.scene.corner_radius), (12, 64))


class ChatOverlayEndpointTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="chat-owner")
        self.client.force_login(self.user)
        self.chat = ChatOverlay.objects.create(owner=self.user, name="Chat", channel="nexora")

    def chat_form_data(self, **updates):
        data = {
            field_name: getattr(self.chat, field_name)
            for field_name in overlay_transfer.CHAT_FIELDS
        }
        data.update(updates)
        return data

    def test_create_starts_with_connected_twitch_channel_and_normalizes_urls(self):
        TwitchConnection.objects.create(owner=self.user, twitch_login="StreamerName")

        form_page = self.client.get(reverse("chat_create"))
        response = self.client.post(
            reverse("chat_create"),
            self.chat_form_data(name="Fresh", channel="https://www.twitch.tv/Some_Streamer/"),
        )

        self.assertContains(form_page, 'value="streamername"')
        created = ChatOverlay.objects.get(name="Fresh")
        self.assertRedirects(response, reverse("chat_manage", args=[created.pk]))
        self.assertEqual(created.channel, "some_streamer")
        self.assertEqual(overlay_versions.versions_for(created).count(), 1)

    def test_autosave_cleans_hidden_users_and_rejects_invalid_values(self):
        url = reverse("chat_autosave", args=[self.chat.pk])

        saved = self.client.post(
            url,
            self.chat_form_data(hidden_users="@NightBot,  streamelements nightbot", font_size=30),
        )
        bad_channel = self.client.post(url, self.chat_form_data(channel="not a channel!"))
        bad_user = self.client.post(url, self.chat_form_data(hidden_users="ok, <script>"))
        bad_size = self.client.post(url, self.chat_form_data(max_messages=0))

        self.chat.refresh_from_db()
        self.assertEqual(saved.json()["ok"], True)
        self.assertEqual(self.chat.hidden_users, "nightbot, streamelements")
        self.assertEqual(self.chat.hidden_user_list, ["nightbot", "streamelements"])
        self.assertEqual(self.chat.font_size, 30)
        for response, field in (
            (bad_channel, "channel"),
            (bad_user, "hidden_users"),
            (bad_size, "max_messages"),
        ):
            with self.subTest(field=field):
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.json()["errors"])
        self.assertEqual(self.chat.channel, "nexora")

    def test_public_page_and_state_work_unauthenticated_without_leaks(self):
        self.client.logout()

        page = self.client.get(reverse("chat_overlay", args=[self.chat.public_token]))
        state = self.client.get(reverse("chat_overlay_state", args=[self.chat.public_token]))
        payload = state.json()

        self.assertEqual(page.status_code, 200)
        self.assertEqual(page["Cache-Control"].split(",")[0], "no-store")
        self.assertContains(page, 'id="chat-initial-state"')
        self.assertEqual(payload["channel"], "nexora")
        self.assertIn("nightbot", payload["settings"]["hidden_users"])
        self.assertEqual(payload["design"]["template"], ChatOverlay.TEMPLATE_GLASS)
        for secret in ("owner", "public_token"):
            self.assertNotIn(secret, payload)
        self.assertEqual(
            self.client.get(
                reverse("chat_overlay_state", args=[self.chat.public_token]),
                HTTP_IF_NONE_MATCH=state["ETag"],
            ).status_code,
            304,
        )

    def test_export_import_and_duplicate_round_trip(self):
        self.chat.message_direction = ChatOverlay.DIRECTION_TOP
        self.chat.enable_ffz = False
        self.chat.save()

        export = self.client.get(reverse("chat_export", args=[self.chat.pk]))
        payload = json.loads(export.content)
        upload = SimpleUploadedFile(
            "chat.json", json.dumps(payload).encode("utf-8"), content_type="application/json"
        )
        imported_response = self.client.post(reverse("overlay_import"), {"overlay_file": upload})
        self.client.post(reverse("chat_duplicate", args=[self.chat.pk]))

        self.assertEqual(payload["type"], overlay_transfer.CHAT_TYPE)
        self.assertRedirects(
            imported_response,
            f"{reverse('overlay_dashboard')}#chat-overlays",
            fetch_redirect_response=False,
        )
        copies = ChatOverlay.objects.exclude(pk=self.chat.pk)
        self.assertEqual(copies.count(), 2)
        for chat_copy in copies:
            with self.subTest(copy=chat_copy.name):
                self.assertEqual(chat_copy.channel, "nexora")
                self.assertEqual(chat_copy.message_direction, ChatOverlay.DIRECTION_TOP)
                self.assertFalse(chat_copy.enable_ffz)
                self.assertNotEqual(chat_copy.public_token, self.chat.public_token)

    def test_version_restore_recovers_settings(self):
        overlay_versions.record_version(self.chat)
        version = overlay_versions.versions_for(self.chat).get()
        self.chat.channel = "changed"
        self.chat.save()

        response = self.client.post(
            reverse(
                "overlay_version_restore",
                args=[overlay_transfer.CHAT_TYPE, self.chat.pk, version.pk],
            )
        )

        self.chat.refresh_from_db()
        self.assertRedirects(response, reverse("chat_manage", args=[self.chat.pk]))
        self.assertEqual(self.chat.channel, "nexora")

    def test_preset_applies_style_clamped_to_chat_limits(self):
        preset = OverlayPreset.objects.create(
            owner=self.user,
            name="Wide",
            style={
                "background_color": "#101010",
                "background_opacity": 50,
                "border_color": "#ffffff",
                "border_width": 24,
                "corner_radius": 100,
            },
        )

        self.client.post(
            reverse("preset_apply", args=[overlay_transfer.CHAT_TYPE, self.chat.pk]),
            {"preset_id": preset.pk},
        )

        self.chat.refresh_from_db()
        self.assertEqual((self.chat.border_width, self.chat.corner_radius), (8, 32))
        self.assertEqual(self.chat.background_color, "#101010")

    def test_foreign_chat_routes_return_404_and_anonymous_users_must_log_in(self):
        other_user = User.objects.create_user(username="chat-intruder")
        self.client.force_login(other_user)

        for method, name, data in (
            ("get", "chat_manage", {}),
            ("post", "chat_autosave", self.chat_form_data(name="Hijacked")),
            ("post", "chat_delete", {}),
            ("post", "chat_duplicate", {}),
            ("get", "chat_export", {}),
            ("post", "chat_renew_obs_link", {}),
        ):
            with self.subTest(route=name):
                url = reverse(name, args=[self.chat.pk])
                self.assertEqual(getattr(self.client, method)(url, data).status_code, 404)

        self.chat.refresh_from_db()
        self.assertEqual(self.chat.name, "Chat")
        self.assertEqual(ChatOverlay.objects.count(), 1)

        self.client.logout()
        for name in ("chat_manage", "chat_export"):
            with self.subTest(anonymous=name):
                url = reverse(name, args=[self.chat.pk])
                self.assertRedirects(self.client.get(url), f"{reverse('login')}?next={url}")

    def test_renewing_obs_link_and_deleting_chat(self):
        previous_token = self.chat.public_token
        overlay_versions.record_version(self.chat)

        self.client.post(reverse("chat_renew_obs_link", args=[self.chat.pk]))
        self.chat.refresh_from_db()
        old_state = self.client.get(reverse("chat_overlay_state", args=[previous_token]))
        response = self.client.post(reverse("chat_delete", args=[self.chat.pk]))

        self.assertNotEqual(self.chat.public_token, previous_token)
        self.assertEqual(old_state.status_code, 404)
        self.assertRedirects(response, f"{reverse('overlay_dashboard')}#chat-overlays")
        self.assertFalse(ChatOverlay.objects.exists())
        self.assertFalse(
            OverlayVersion.objects.filter(overlay_type=overlay_transfer.CHAT_TYPE).exists()
        )


class ScoreOverlayEndpointTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="score-owner")
        self.client.force_login(self.user)
        self.overlay = ScoreOverlay.objects.create(owner=self.user, name="Finals")
        self.player_one = ScoreParticipant.objects.create(
            overlay=self.overlay,
            name="Alice",
            accent_color="#38bdf8",
            sort_order=0,
        )
        self.player_two = ScoreParticipant.objects.create(
            overlay=self.overlay,
            name="Bob",
            accent_color="#fb7185",
            sort_order=1,
        )
        self.overlay.layout_mode = ScoreOverlay.LAYOUT_CUSTOM
        self.overlay.elements = [
            {
                "id": f"participant-{self.player_one.public_id}-name",
                "type": "participant_name",
                "participant_id": str(self.player_one.public_id),
                "x": 20,
                "y": 20,
                "width": 180,
                "height": 32,
                "font_size": 20,
                "color": "#ffffff",
                "background_color": "#111827",
                "border_radius": 8,
                "text_align": "left",
            },
            {
                "id": f"participant-{self.player_one.public_id}-score",
                "type": "participant_score",
                "participant_id": str(self.player_one.public_id),
                "x": 220,
                "y": 20,
                "width": 90,
                "height": 50,
                "font_size": 38,
                "color": "#ffffff",
                "background_color": "#38bdf8",
                "border_radius": 12,
                "text_align": "center",
            },
        ]
        self.overlay.save()

    def score_form_data(self, **updates):
        data = {
            "name": self.overlay.name,
            "layout_mode": self.overlay.layout_mode,
            "canvas_width": self.overlay.canvas_width,
            "canvas_height": self.overlay.canvas_height,
            "background_color": self.overlay.background_color,
            "background_opacity": self.overlay.background_opacity,
            "border_color": self.overlay.border_color,
            "border_width": self.overlay.border_width,
            "corner_radius": self.overlay.corner_radius,
            "elements": json.dumps(self.overlay.elements),
            "font_family": self.overlay.font_family,
        }
        if self.overlay.allow_negative_scores:
            data["allow_negative_scores"] = "on"
        data.update(updates)
        return data

    def test_create_starts_with_two_zero_score_participants(self):
        candidate = ScoreOverlay()
        response = self.client.post(
            reverse("score_create"),
            {
                "name": "Grand Final",
                "player_one_name": "Team Blue",
                "player_two_name": "Team Red",
                "layout_mode": candidate.layout_mode,
                "canvas_width": candidate.canvas_width,
                "canvas_height": candidate.canvas_height,
                "background_color": candidate.background_color,
                "background_opacity": candidate.background_opacity,
                "border_color": candidate.border_color,
                "border_width": candidate.border_width,
                "corner_radius": candidate.corner_radius,
                "elements": json.dumps(candidate.elements),
                "font_family": candidate.font_family,
            },
        )

        created = ScoreOverlay.objects.get(name="Grand Final")
        participants = list(created.ordered_participants)
        self.assertRedirects(response, reverse("score_manage", args=[created.pk]))
        self.assertEqual(created.owner, self.user)
        self.assertEqual(
            [participant.name for participant in participants], ["Team Blue", "Team Red"]
        )
        self.assertEqual([participant.score for participant in participants], [0, 0])
        self.assertEqual(created.layout_mode, ScoreOverlay.LAYOUT_BROADCAST_DUEL)
        self.assertEqual(created.canvas_height, 200)
        self.assertEqual(created.background_opacity, 0)
        self.assertEqual(len(created.elements), 6)
        left_name = next(
            element for element in created.elements if element["id"] == "participant-1-name"
        )
        left_score = next(
            element for element in created.elements if element["id"] == "participant-1-score"
        )
        self.assertLessEqual(left_name["x"] + left_name["width"], left_score["x"])

    def test_manage_page_contains_canvas_controls_and_obs_url(self):
        response = self.client.get(reverse("score_manage", args=[self.overlay.pk]))

        self.assertContains(response, "data-score-editor")
        self.assertContains(response, 'data-layout-template="broadcast_duel"')
        self.assertContains(response, 'data-layout-template="broadcast_list"')
        self.assertContains(response, "data-overlay-branding-root")
        self.assertContains(response, "data-score-elements-layer")
        self.assertContains(response, reverse("score_overlay", args=[self.overlay.public_token]))
        self.assertContains(response, "data-editor-state")
        self.assertContains(response, reverse("score_autosave", args=[self.overlay.pk]))

    def test_autosave_updates_canvas_design_and_elements(self):
        response = self.client.post(
            reverse("score_autosave", args=[self.overlay.pk]),
            self.score_form_data(
                canvas_width=1120,
                border_color="#22c55e",
                elements=json.dumps(
                    [
                        {
                            **self.overlay.elements[0],
                            "x": 44,
                            "font_size": 24,
                            "text_align": "center",
                        }
                    ]
                ),
            ),
        )

        self.overlay.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.overlay.canvas_width, 1120)
        self.assertEqual(self.overlay.border_color, "#22c55e")
        self.assertEqual(self.overlay.elements[0]["x"], 44)
        self.assertEqual(self.overlay.elements[0]["text_align"], "center")

    def test_score_buttons_respect_negative_score_setting(self):
        decrease_response = self.client.post(
            reverse(
                "score_participant_score",
                args=[self.overlay.pk, self.player_one.public_id],
            ),
            {"delta": -1},
        )
        self.player_one.refresh_from_db()
        self.assertEqual(decrease_response.status_code, 200)
        self.assertEqual(self.player_one.score, 0)

        increase_response = self.client.post(
            reverse(
                "score_participant_score",
                args=[self.overlay.pk, self.player_one.public_id],
            ),
            {"delta": 1},
        )
        self.player_one.refresh_from_db()
        self.assertEqual(increase_response.status_code, 200)
        self.assertEqual(self.player_one.score, 1)

        self.overlay.allow_negative_scores = True
        self.overlay.save(update_fields=["allow_negative_scores", "updated_at"])
        self.player_one.score = 0
        self.player_one.save(update_fields=["score"])
        self.client.post(
            reverse(
                "score_participant_score",
                args=[self.overlay.pk, self.player_one.public_id],
            ),
            {"delta": -1},
        )
        self.player_one.refresh_from_db()
        self.assertEqual(self.player_one.score, -1)

    def test_participant_add_delete_and_reset_return_public_state(self):
        add_response = self.client.post(
            reverse("score_participant_add", args=[self.overlay.pk]),
            {
                "name": "Carol",
                "accent_color": "#22c55e",
                "image_asset": "",
            },
        )
        created = ScoreParticipant.objects.get(name="Carol")
        self.assertEqual(add_response.status_code, 200)
        self.assertIn(str(created.public_id), json.dumps(add_response.json()["elements"]))

        reset_response = self.client.post(reverse("score_reset_all", args=[self.overlay.pk]))
        self.assertEqual(reset_response.status_code, 200)
        self.assertTrue(
            all(participant["score"] == 0 for participant in reset_response.json()["participants"])
        )

        delete_response = self.client.post(
            reverse("score_participant_delete", args=[self.overlay.pk, created.public_id])
        )
        self.assertEqual(delete_response.status_code, 200)
        self.assertFalse(ScoreParticipant.objects.filter(pk=created.pk).exists())

    def test_structured_participant_add_switches_duel_to_list_layout(self):
        self.overlay.layout_mode = ScoreOverlay.LAYOUT_BROADCAST_DUEL
        self.overlay.elements = score_elements_for_layout(
            [self.player_one, self.player_two],
            ScoreOverlay.LAYOUT_BROADCAST_DUEL,
        )
        self.overlay.save(update_fields=["layout_mode", "elements", "updated_at"])

        response = self.client.post(
            reverse("score_participant_add", args=[self.overlay.pk]),
            {
                "name": "Carol",
                "accent_color": "#22c55e",
                "image_asset": "",
            },
        )

        self.overlay.refresh_from_db()
        payload = response.json()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.overlay.layout_mode, ScoreOverlay.LAYOUT_BROADCAST_LIST)
        self.assertEqual(self.overlay.canvas_width, 960)
        self.assertEqual(self.overlay.canvas_height, 248)
        self.assertEqual(payload["layout_mode"], ScoreOverlay.LAYOUT_BROADCAST_LIST)
        self.assertEqual(len(payload["elements"]), 9)
        self.assertTrue(
            all(
                element["x"] + element["width"] <= payload["canvas_width"]
                and element["y"] + element["height"] <= payload["canvas_height"]
                for element in payload["elements"]
            )
        )

    def test_public_state_does_not_expose_owner_or_public_token(self):
        self.client.logout()
        response = self.client.get(reverse("score_overlay_state", args=[self.overlay.public_token]))
        payload = response.json()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(payload["name"], "Finals")
        self.assertEqual(payload["layout_mode"], ScoreOverlay.LAYOUT_CUSTOM)
        self.assertIn("layout_templates", payload)
        self.assertIn("participants", payload)
        self.assertEqual(payload["participants"][0]["name"], "Alice")
        self.assertNotIn("owner", payload)
        self.assertNotIn("public_token", payload)

    def test_duplicate_and_transfer_preserve_scores_with_new_participant_ids(self):
        self.player_one.score = 3
        self.player_one.save(update_fields=["score"])

        duplicate_response = self.client.post(reverse("score_duplicate", args=[self.overlay.pk]))
        duplicate = ScoreOverlay.objects.exclude(pk=self.overlay.pk).get()

        self.assertRedirects(
            duplicate_response,
            f"{reverse('overlay_dashboard')}#score-overlays",
            fetch_redirect_response=False,
        )
        self.assertEqual(duplicate.participants.count(), 2)
        self.assertEqual(duplicate.participants.get(name="Alice").score, 3)
        self.assertNotEqual(
            set(duplicate.participants.values_list("public_id", flat=True)),
            set(self.overlay.participants.values_list("public_id", flat=True)),
        )

        export_response = self.client.get(reverse("score_export", args=[self.overlay.pk]))
        payload = json.loads(export_response.content)
        self.assertEqual(payload["type"], "score")
        self.assertEqual(payload["overlay"]["layout_mode"], ScoreOverlay.LAYOUT_CUSTOM)
        self.assertEqual(payload["participants"][0]["score"], 3)

        upload = SimpleUploadedFile(
            "score.json",
            json.dumps(payload).encode("utf-8"),
            content_type="application/json",
        )
        import_response = self.client.post(reverse("overlay_import"), {"overlay_file": upload})
        self.assertRedirects(
            import_response,
            f"{reverse('overlay_dashboard')}#score-overlays",
            fetch_redirect_response=False,
        )
        self.assertEqual(ScoreOverlay.objects.filter(name=self.overlay.name).count(), 2)

    def test_legacy_score_export_without_layout_mode_still_imports(self):
        export_response = self.client.get(reverse("score_export", args=[self.overlay.pk]))
        payload = json.loads(export_response.content)
        payload["overlay"].pop("layout_mode")

        upload = SimpleUploadedFile(
            "legacy-score.json",
            json.dumps(payload).encode("utf-8"),
            content_type="application/json",
        )
        response = self.client.post(reverse("overlay_import"), {"overlay_file": upload})
        imported = ScoreOverlay.objects.exclude(pk=self.overlay.pk).get()

        self.assertRedirects(
            response,
            f"{reverse('overlay_dashboard')}#score-overlays",
            fetch_redirect_response=False,
        )
        self.assertEqual(imported.layout_mode, ScoreOverlay.LAYOUT_CUSTOM)

    def participant_url(self, name, participant=None, overlay=None):
        overlay = overlay or self.overlay
        participant = participant or self.player_one
        return reverse(name, args=[overlay.pk, participant.public_id])

    def test_create_custom_layout_maps_slot_elements_to_new_participants(self):
        candidate = ScoreOverlay()
        response = self.client.post(
            reverse("score_create"),
            {
                **{
                    field: getattr(candidate, field)
                    for field in (
                        "canvas_width",
                        "canvas_height",
                        "background_color",
                        "background_opacity",
                        "border_color",
                        "border_width",
                        "corner_radius",
                        "font_family",
                    )
                },
                "name": "Custom Final",
                "player_one_name": "Team Blue",
                "player_two_name": "Team Red",
                "layout_mode": ScoreOverlay.LAYOUT_CUSTOM,
                "elements": json.dumps(candidate.elements),
            },
        )

        created = ScoreOverlay.objects.get(name="Custom Final")
        public_ids = {str(participant.public_id) for participant in created.participants.all()}
        referenced = {
            element["participant_id"]
            for element in created.elements
            if element.get("participant_id")
        }
        self.assertRedirects(response, reverse("score_manage", args=[created.pk]))
        self.assertEqual(created.layout_mode, ScoreOverlay.LAYOUT_CUSTOM)
        self.assertEqual(referenced, public_ids)

    def test_create_with_invalid_data_rerenders_without_saving(self):
        response = self.client.post(reverse("score_create"), {"name": "Broken"})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["form"].errors)
        self.assertFalse(ScoreOverlay.objects.filter(name="Broken").exists())

    def test_manage_post_saves_valid_and_rejects_invalid_data(self):
        url = reverse("score_manage", args=[self.overlay.pk])

        invalid = self.client.post(url, self.score_form_data(background_color="nope"))
        self.overlay.refresh_from_db()
        self.assertEqual(invalid.status_code, 200)
        self.assertNotEqual(self.overlay.background_color, "nope")

        valid = self.client.post(url, self.score_form_data(name="Renamed"))
        self.overlay.refresh_from_db()
        self.assertRedirects(valid, url)
        self.assertEqual(self.overlay.name, "Renamed")

    def test_autosave_returns_400_for_invalid_data(self):
        response = self.client.post(
            reverse("score_autosave", args=[self.overlay.pk]),
            self.score_form_data(name="Changed", elements="not json"),
        )

        self.overlay.refresh_from_db()
        self.assertEqual(response.status_code, 400)
        self.assertFalse(response.json()["ok"])
        self.assertIn("elements", response.json()["errors"])
        self.assertEqual(self.overlay.name, "Finals")

    def test_delete_removes_overlay_participants_and_versions(self):
        overlay_versions.record_version(self.overlay)

        response = self.client.post(reverse("score_delete", args=[self.overlay.pk]))

        self.assertRedirects(response, f"{reverse('overlay_dashboard')}#score-overlays")
        self.assertFalse(ScoreOverlay.objects.filter(pk=self.overlay.pk).exists())
        self.assertFalse(ScoreParticipant.objects.filter(pk=self.player_one.pk).exists())
        self.assertFalse(
            OverlayVersion.objects.filter(
                overlay_type=overlay_transfer.SCORE_TYPE,
                overlay_id=self.overlay.pk,
            ).exists()
        )

    def test_participant_add_rejects_invalid_data_and_enforces_maximum(self):
        url = reverse("score_participant_add", args=[self.overlay.pk])

        invalid = self.client.post(url, {"name": "", "accent_color": "blue", "image_asset": ""})
        self.assertEqual(invalid.status_code, 400)
        self.assertIn("name", invalid.json()["errors"])
        self.assertIn("accent_color", invalid.json()["errors"])

        ScoreParticipant.objects.bulk_create(
            [
                ScoreParticipant(overlay=self.overlay, name=f"Extra {index}", sort_order=index + 2)
                for index in range(ScoreOverlay.MAX_PARTICIPANTS - 2)
            ]
        )
        full = self.client.post(url, {"name": "Too many", "accent_color": "#22c55e"})

        self.assertEqual(full.status_code, 400)
        self.assertEqual(self.overlay.participants.count(), ScoreOverlay.MAX_PARTICIPANTS)

    def test_participant_add_rejects_another_users_image_asset(self):
        other_user = User.objects.create_user(username="score-asset-owner")
        foreign_asset = OverlayAsset.objects.create(
            owner=other_user,
            name="Private",
            kind=OverlayAsset.KIND_IMAGE,
            file="overlay-assets/score-asset-owner/private.png",
        )

        response = self.client.post(
            reverse("score_participant_add", args=[self.overlay.pk]),
            {"name": "Carol", "accent_color": "#22c55e", "image_asset": foreign_asset.pk},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("image_asset", response.json()["errors"])
        self.assertFalse(ScoreParticipant.objects.filter(name="Carol").exists())

    def test_participant_update_saves_valid_and_rejects_invalid_data(self):
        url = self.participant_url("score_participant_update")

        invalid = self.client.post(url, {"name": "", "accent_color": "#22c55e"})
        self.assertEqual(invalid.status_code, 400)

        valid = self.client.post(url, {"name": "Alicia", "accent_color": "#22c55e"})
        self.player_one.refresh_from_db()
        self.assertEqual(valid.status_code, 200)
        self.assertEqual(self.player_one.name, "Alicia")
        self.assertIn("Alicia", [p["name"] for p in valid.json()["participants"]])

    def test_participant_update_in_structured_layout_rebuilds_elements(self):
        self.overlay.layout_mode = ScoreOverlay.LAYOUT_BROADCAST_DUEL
        self.overlay.elements = []
        self.overlay.save(update_fields=["layout_mode", "elements", "updated_at"])

        response = self.client.post(
            self.participant_url("score_participant_update"),
            {"name": "Alicia", "accent_color": "#22c55e"},
        )

        self.overlay.refresh_from_db()
        self.player_one.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.overlay.elements,
            score_elements_for_layout(
                [self.player_one, self.player_two], ScoreOverlay.LAYOUT_BROADCAST_DUEL
            ),
        )

    def test_participant_delete_keeps_the_minimum_of_two(self):
        response = self.client.post(self.participant_url("score_participant_delete"))

        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.overlay.participants.count(), 2)

    def test_structured_participant_delete_switches_list_back_to_duel(self):
        carol = ScoreParticipant.objects.create(overlay=self.overlay, name="Carol", sort_order=2)
        participants = [self.player_one, self.player_two, carol]
        self.overlay.layout_mode = ScoreOverlay.LAYOUT_BROADCAST_LIST
        self.overlay.elements = score_elements_for_layout(
            participants, ScoreOverlay.LAYOUT_BROADCAST_LIST
        )
        self.overlay.save(update_fields=["layout_mode", "elements", "updated_at"])

        response = self.client.post(self.participant_url("score_participant_delete", carol))

        self.overlay.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.overlay.layout_mode, ScoreOverlay.LAYOUT_BROADCAST_DUEL)
        self.assertNotIn(str(carol.public_id), json.dumps(self.overlay.elements))

    def test_score_change_rejects_invalid_delta(self):
        url = self.participant_url("score_participant_score")

        for delta in ("abc", "5", "0", "-2"):
            with self.subTest(delta=delta):
                self.assertEqual(self.client.post(url, {"delta": delta}).status_code, 400)

        self.player_one.refresh_from_db()
        self.assertEqual(self.player_one.score, 0)

    def test_score_change_does_not_exceed_maximum(self):
        self.player_one.score = ScoreOverlay.MAX_SCORE
        self.player_one.save(update_fields=["score"])

        response = self.client.post(self.participant_url("score_participant_score"), {"delta": 1})

        self.player_one.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.player_one.score, ScoreOverlay.MAX_SCORE)

    def test_participant_reset_only_resets_that_participant(self):
        ScoreParticipant.objects.filter(overlay=self.overlay).update(score=4)

        response = self.client.post(self.participant_url("score_participant_reset"))

        self.player_one.refresh_from_db()
        self.player_two.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.player_one.score, 0)
        self.assertEqual(self.player_two.score, 4)

    def test_participant_routes_reject_participants_from_another_overlay(self):
        other_overlay = ScoreOverlay.objects.create(owner=self.user, name="Second")
        outsider = ScoreParticipant.objects.create(overlay=other_overlay, name="Outsider", score=3)
        ScoreParticipant.objects.create(overlay=self.overlay, name="Carol", sort_order=2)

        for name, data in (
            ("score_participant_update", {"name": "Hijacked", "accent_color": "#22c55e"}),
            ("score_participant_score", {"delta": 1}),
            ("score_participant_reset", {}),
            ("score_participant_delete", {}),
        ):
            with self.subTest(route=name):
                response = self.client.post(self.participant_url(name, outsider), data)
                self.assertEqual(response.status_code, 404)

        outsider.refresh_from_db()
        self.assertEqual(outsider.name, "Outsider")
        self.assertEqual(outsider.score, 3)


class PublicStateConditionalRequestTests(TestCase):
    def setUp(self):
        owner = User.objects.create_user(username="conditional-state-owner")
        self.timer = TimerOverlay.objects.create(owner=owner)
        self.state_urls = (
            reverse(
                "spotify_overlay_state",
                args=[SpotifyOverlay.objects.create(owner=owner).public_token],
            ),
            reverse(
                "timer_overlay_state",
                args=[self.timer.public_token],
            ),
            reverse(
                "score_overlay_state",
                args=[ScoreOverlay.objects.create(owner=owner).public_token],
            ),
            reverse(
                "winchallenge_overlay_state",
                args=[WinChallenge.objects.create(owner=owner).public_token],
            ),
        )

    def test_unchanged_public_states_return_not_modified(self):
        for state_url in self.state_urls:
            with self.subTest(state_url=state_url):
                first_response = self.client.get(state_url)
                conditional_response = self.client.get(
                    state_url,
                    HTTP_IF_NONE_MATCH=first_response["ETag"],
                )

                self.assertEqual(first_response.status_code, 200)
                self.assertEqual(conditional_response.status_code, 304)
                self.assertEqual(conditional_response.content, b"")

    def test_only_obs_polls_mark_every_overlay_type_as_live(self):
        overlays = [
            model.objects.create(owner=self.timer.owner)
            for model in (
                SpotifyOverlay,
                TwitchGoalOverlay,
                TwitchAlertOverlay,
                ScoreOverlay,
                TimerOverlay,
                SceneOverlay,
                ChatOverlay,
                WinChallenge,
            )
        ]
        for overlay in overlays:
            name = f"{overlay_versions.overlay_type_for(overlay).replace('-', '_')}_overlay_state"
            url = reverse(name, args=[overlay.public_token])
            with self.subTest(url=url):
                self.client.get(url, HTTP_USER_AGENT="Mozilla/5.0 Chrome/140")
                overlay.refresh_from_db()
                self.assertFalse(overlay.is_live_in_obs)

                updated_at = overlay.updated_at
                self.client.get(url, HTTP_USER_AGENT="Mozilla/5.0 Chrome/127 OBS/31.0.1")
                overlay.refresh_from_db()
                self.assertTrue(overlay.is_live_in_obs)
                self.assertEqual(overlay.updated_at, updated_at)

    def test_obs_polls_write_once_a_minute_and_the_dashboard_shows_the_status(self):
        url = reverse("timer_overlay_state", args=[self.timer.public_token])
        self.client.force_login(self.timer.owner)
        dashboard = reverse("overlay_dashboard")
        self.assertContains(self.client.get(dashboard), "Noch nicht in OBS genutzt")

        self.client.get(url, HTTP_USER_AGENT="OBS/31.0.1")
        self.timer.refresh_from_db()
        first = self.timer.obs_seen_at
        self.client.get(url, HTTP_USER_AGENT="OBS/31.0.1")
        self.timer.refresh_from_db()
        self.assertEqual(self.timer.obs_seen_at, first)
        self.assertContains(self.client.get(dashboard), "Aktiv in OBS")

        self.timer.obs_seen_at = timezone.now() - timedelta(minutes=5)
        self.timer.save(update_fields=("obs_seen_at",))
        self.assertContains(self.client.get(dashboard), "Zuletzt aktiv in OBS:")

    def test_changed_state_invalidates_the_previous_etag(self):
        state_url = reverse("timer_overlay_state", args=[self.timer.public_token])
        first_response = self.client.get(state_url)
        self.timer.label = "Updated label"
        self.timer.save(update_fields=["label", "updated_at"])

        changed_response = self.client.get(
            state_url,
            HTTP_IF_NONE_MATCH=first_response["ETag"],
        )

        self.assertEqual(changed_response.status_code, 200)
        self.assertNotEqual(changed_response["ETag"], first_response["ETag"])
        self.assertEqual(changed_response.json()["label"], "Updated label")


class PublicOBSLinkRotationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="rotation-owner")
        self.other_user = User.objects.create_user(username="rotation-other")
        self.client.force_login(self.owner)
        self.overlays = (
            (
                SpotifyOverlay.objects.create(owner=self.owner, name="Spotify"),
                "spotify_renew_obs_link",
                "spotify_overlay",
                "spotify_overlay_state",
            ),
            (
                TimerOverlay.objects.create(owner=self.owner, name="Timer"),
                "timer_renew_obs_link",
                "timer_overlay",
                "timer_overlay_state",
            ),
            (
                ScoreOverlay.objects.create(owner=self.owner, name="Score"),
                "score_renew_obs_link",
                "score_overlay",
                "score_overlay_state",
            ),
            (
                WinChallenge.objects.create(owner=self.owner, title="Challenge"),
                "winchallenge_renew_obs_link",
                "winchallenge_overlay",
                "winchallenge_overlay_state",
            ),
            (
                SceneOverlay.objects.create(owner=self.owner, name="Scenes"),
                "scene_renew_obs_link",
                "scene_overlay",
                "scene_overlay_state",
            ),
        )

    def test_owner_can_renew_and_revoke_each_public_obs_link(self):
        for overlay, renew_url_name, public_url_name, state_url_name in self.overlays:
            with self.subTest(overlay=overlay):
                previous_token = overlay.public_token

                response = self.client.post(
                    reverse(renew_url_name, args=[overlay.pk]),
                )
                overlay.refresh_from_db()

                self.assertRedirects(response, reverse("overlay_dashboard"))
                self.assertNotEqual(overlay.public_token, previous_token)
                self.assertEqual(
                    self.client.get(reverse(public_url_name, args=[previous_token])).status_code,
                    404,
                )
                self.assertEqual(
                    self.client.get(reverse(state_url_name, args=[previous_token])).status_code,
                    404,
                )
                self.assertEqual(
                    self.client.get(
                        reverse(public_url_name, args=[overlay.public_token])
                    ).status_code,
                    200,
                )
                self.assertEqual(
                    self.client.get(
                        reverse(state_url_name, args=[overlay.public_token])
                    ).status_code,
                    200,
                )

    def test_renewing_a_public_obs_link_requires_post(self):
        for overlay, renew_url_name, _public_url_name, _state_url_name in self.overlays:
            with self.subTest(overlay=overlay):
                previous_token = overlay.public_token

                response = self.client.get(reverse(renew_url_name, args=[overlay.pk]))
                overlay.refresh_from_db()

                self.assertEqual(response.status_code, 405)
                self.assertEqual(overlay.public_token, previous_token)

    def test_users_cannot_renew_foreign_public_obs_links(self):
        foreign_overlays = (
            (
                SpotifyOverlay.objects.create(owner=self.other_user, name="Foreign Spotify"),
                "spotify_renew_obs_link",
            ),
            (
                TimerOverlay.objects.create(owner=self.other_user, name="Foreign Timer"),
                "timer_renew_obs_link",
            ),
            (
                ScoreOverlay.objects.create(owner=self.other_user, name="Foreign Score"),
                "score_renew_obs_link",
            ),
            (
                WinChallenge.objects.create(owner=self.other_user, title="Foreign Challenge"),
                "winchallenge_renew_obs_link",
            ),
            (
                SceneOverlay.objects.create(owner=self.other_user, name="Foreign Scenes"),
                "scene_renew_obs_link",
            ),
        )

        for overlay, renew_url_name in foreign_overlays:
            with self.subTest(overlay=overlay):
                previous_token = overlay.public_token

                response = self.client.post(reverse(renew_url_name, args=[overlay.pk]))
                overlay.refresh_from_db()

                self.assertEqual(response.status_code, 404)
                self.assertEqual(overlay.public_token, previous_token)


class RemoteControlTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="control-owner")
        self.other_user = User.objects.create_user(username="control-other")
        self.score = ScoreOverlay.objects.create(owner=self.owner, name="Score")
        self.first = ScoreParticipant.objects.create(overlay=self.score, name="First", sort_order=0)
        self.second = ScoreParticipant.objects.create(
            overlay=self.score, name="Second", sort_order=1, score=4
        )
        self.timer = TimerOverlay.objects.create(owner=self.owner, name="Timer")
        self.challenge = WinChallenge.objects.create(owner=self.owner, title="Challenge")
        self.game = WinChallengeGame.objects.create(
            challenge=self.challenge, name="Game", sort_order=0
        )
        self.scene = SceneOverlay.objects.create(owner=self.owner, name="Scenes")

    def score_url(self, position, action):
        return reverse("score_remote_control", args=[self.score.control_token, position, action])

    def test_score_buttons_work_unauthenticated_by_list_position(self):
        self.assertEqual(self.client.get(self.score_url(1, "plus")).status_code, 200)
        self.assertEqual(self.client.get(self.score_url(2, "minus")).status_code, 200)
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertEqual((self.first.score, self.second.score), (1, 3))

        self.client.get(self.score_url(2, "reset"))
        self.second.refresh_from_db()
        self.assertEqual(self.second.score, 0)

        self.client.get(self.score_url(1, "plus"))
        self.client.get(reverse("score_remote_reset_all", args=[self.score.control_token]))
        self.assertEqual(
            list(self.score.participants.values_list("score", flat=True)),
            [0, 0],
        )

    def test_control_urls_accept_post_without_csrf_token(self):
        client = self.client_class(enforce_csrf_checks=True)

        response = client.post(self.score_url(1, "plus"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"].split(",")[0], "no-store")
        self.first.refresh_from_db()
        self.assertEqual(self.first.score, 1)

    def test_timer_toggle_alternates_between_start_and_pause(self):
        toggle_url = reverse("timer_remote_control", args=[self.timer.control_token, "toggle"])

        self.client.get(toggle_url)
        self.timer.refresh_from_db()
        self.assertTrue(self.timer.is_running)

        self.client.get(toggle_url)
        self.timer.refresh_from_db()
        self.assertFalse(self.timer.is_running)

        self.client.get(reverse("timer_remote_control", args=[self.timer.control_token, "start"]))
        self.client.get(reverse("timer_remote_control", args=[self.timer.control_token, "reset"]))
        self.timer.refresh_from_db()
        self.assertFalse(self.timer.is_running)
        self.assertEqual(self.timer.accumulated_seconds, 0)

    def test_winchallenge_buttons_change_wins_by_list_position(self):
        url_args = [self.challenge.control_token, 1]

        self.client.get(reverse("winchallenge_remote_control", args=[*url_args, "plus"]))
        self.client.get(reverse("winchallenge_remote_control", args=[*url_args, "plus"]))
        self.client.get(reverse("winchallenge_remote_control", args=[*url_args, "minus"]))

        self.game.refresh_from_db()
        self.assertEqual(self.game.wins, 1)

    def test_unknown_tokens_positions_and_actions_return_404_without_changes(self):
        urls = (
            self.score_url(0, "plus"),
            self.score_url(3, "plus"),
            self.score_url(1, "explode"),
            reverse("score_remote_control", args=[self.score.public_token, 1, "plus"]),
            reverse("timer_remote_control", args=[self.timer.control_token, "explode"]),
            reverse("timer_remote_control", args=[self.timer.public_token, "start"]),
            reverse("winchallenge_remote_control", args=[self.challenge.control_token, 2, "plus"]),
            reverse("winchallenge_remote_control", args=[self.challenge.public_token, 1, "plus"]),
        )

        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)

        self.first.refresh_from_db()
        self.timer.refresh_from_db()
        self.game.refresh_from_db()
        self.assertEqual((self.first.score, self.game.wins), (0, 0))
        self.assertFalse(self.timer.is_running)

    def test_public_overlay_pages_never_expose_the_control_token(self):
        for overlay, page_name, state_name in (
            (self.score, "score_overlay", "score_overlay_state"),
            (self.timer, "timer_overlay", "timer_overlay_state"),
            (self.challenge, "winchallenge_overlay", "winchallenge_overlay_state"),
        ):
            with self.subTest(overlay=overlay):
                for url_name in (page_name, state_name):
                    response = self.client.get(reverse(url_name, args=[overlay.public_token]))
                    self.assertNotContains(response, str(overlay.control_token))

    def test_editor_lists_control_urls_for_the_owner(self):
        self.client.force_login(self.owner)

        for overlay, manage_name, control_url in (
            (self.score, "score_manage", self.score_url(2, "plus")),
            (
                self.timer,
                "timer_manage",
                reverse("timer_remote_control", args=[self.timer.control_token, "toggle"]),
            ),
            (
                self.challenge,
                "winchallenge_manage",
                reverse(
                    "winchallenge_remote_control", args=[self.challenge.control_token, 1, "minus"]
                ),
            ),
        ):
            with self.subTest(overlay=overlay):
                response = self.client.get(reverse(manage_name, args=[overlay.pk]))
                self.assertContains(response, f"http://testserver{control_url}")

    def test_owner_can_renew_control_links_and_old_links_stop_working(self):
        self.client.force_login(self.owner)
        previous_score_token = self.score.control_token

        for overlay, overlay_type, manage_name in (
            (self.score, "score", "score_manage"),
            (self.timer, "timer", "timer_manage"),
            (self.challenge, "winchallenge", "winchallenge_manage"),
            (self.scene, "scene", "scene_manage"),
        ):
            with self.subTest(overlay_type=overlay_type):
                previous_token = overlay.control_token
                renew_url = reverse("overlay_renew_control_link", args=[overlay_type, overlay.pk])

                self.assertEqual(self.client.get(renew_url).status_code, 405)
                response = self.client.post(renew_url)
                overlay.refresh_from_db()

                self.assertRedirects(
                    response,
                    f"{reverse(manage_name, args=[overlay.pk])}#control-links",
                    fetch_redirect_response=False,
                )
                self.assertNotEqual(overlay.control_token, previous_token)

        self.assertEqual(self.client.get(self.score_url(1, "plus")).status_code, 200)
        self.assertEqual(
            self.client.get(
                reverse("score_remote_control", args=[previous_score_token, 1, "plus"])
            ).status_code,
            404,
        )

    def test_users_cannot_renew_foreign_control_links(self):
        self.client.force_login(self.other_user)
        previous_token = self.score.control_token

        response = self.client.post(
            reverse("overlay_renew_control_link", args=["score", self.score.pk])
        )
        self.score.refresh_from_db()

        self.assertEqual(response.status_code, 404)
        self.assertEqual(self.score.control_token, previous_token)

    def test_renewing_requires_login(self):
        renew_url = reverse("overlay_renew_control_link", args=["timer", self.timer.pk])

        response = self.client.post(renew_url)

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("login"), response["Location"])

    def test_duplicates_get_their_own_control_token(self):
        for overlay in (self.score, self.timer, self.challenge, self.scene):
            with self.subTest(overlay=overlay):
                duplicate = overlay_transfer.duplicate_overlay(overlay, self.owner, "Copy")
                self.assertNotEqual(duplicate.control_token, overlay.control_token)


class AccessControlTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner")
        self.other_user = User.objects.create_user(username="other")
        self.owner_challenge = WinChallenge.objects.create(
            owner=self.owner, title="Owner Challenge"
        )
        self.foreign_challenge = WinChallenge.objects.create(
            owner=self.other_user, title="Foreign Challenge"
        )
        self.foreign_game = WinChallengeGame.objects.create(
            challenge=self.foreign_challenge,
            name="Private Game",
        )
        self.owner_spotify = SpotifyOverlay.objects.create(owner=self.owner, name="Owner Spotify")
        self.foreign_spotify = SpotifyOverlay.objects.create(
            owner=self.other_user, name="Foreign Spotify"
        )
        self.owner_score = ScoreOverlay.objects.create(owner=self.owner, name="Owner Score")
        self.foreign_score = ScoreOverlay.objects.create(
            owner=self.other_user, name="Foreign Score"
        )
        self.owner_timer = TimerOverlay.objects.create(owner=self.owner, name="Owner Timer")
        self.foreign_timer = TimerOverlay.objects.create(
            owner=self.other_user, name="Foreign Timer"
        )

    def test_management_pages_redirect_anonymous_users_to_login(self):
        protected_urls = (
            reverse("overlay_dashboard"),
            reverse("overlay_import"),
            reverse("account_settings"),
            reverse("spotify_list"),
            reverse("spotify_create"),
            reverse("spotify_autosave", args=[self.owner_spotify.pk]),
            reverse("spotify_duplicate", args=[self.owner_spotify.pk]),
            reverse("spotify_export", args=[self.owner_spotify.pk]),
            reverse("spotify_renew_obs_link", args=[self.owner_spotify.pk]),
            reverse("score_list"),
            reverse("score_create"),
            reverse("score_autosave", args=[self.owner_score.pk]),
            reverse("score_duplicate", args=[self.owner_score.pk]),
            reverse("score_export", args=[self.owner_score.pk]),
            reverse("score_renew_obs_link", args=[self.owner_score.pk]),
            reverse("timer_list"),
            reverse("timer_create"),
            reverse("timer_autosave", args=[self.owner_timer.pk]),
            reverse("timer_control", args=[self.owner_timer.pk]),
            reverse("timer_duplicate", args=[self.owner_timer.pk]),
            reverse("timer_export", args=[self.owner_timer.pk]),
            reverse("timer_renew_obs_link", args=[self.owner_timer.pk]),
            reverse("winchallenge_list"),
            reverse("winchallenge_create"),
            reverse("winchallenge_autosave", args=[self.owner_challenge.pk]),
            reverse("winchallenge_duplicate", args=[self.owner_challenge.pk]),
            reverse("winchallenge_export", args=[self.owner_challenge.pk]),
            reverse("winchallenge_renew_obs_link", args=[self.owner_challenge.pk]),
        )

        for url in protected_urls:
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertRedirects(response, f"{reverse('login')}?next={url}")

    def test_users_only_see_and_manage_their_own_overlays(self):
        self.client.force_login(self.owner)

        dashboard = self.client.get(reverse("overlay_dashboard"))

        self.assertContains(dashboard, self.owner_spotify.name)
        self.assertNotContains(dashboard, self.foreign_spotify.name)
        self.assertContains(dashboard, self.owner_score.name)
        self.assertNotContains(dashboard, self.foreign_score.name)
        self.assertContains(dashboard, self.owner_challenge.title)
        self.assertNotContains(dashboard, self.foreign_challenge.title)
        self.assertContains(dashboard, self.owner_timer.name)
        self.assertNotContains(dashboard, self.foreign_timer.name)
        self.assertEqual(
            self.client.get(reverse("spotify_manage", args=[self.foreign_spotify.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("score_manage", args=[self.foreign_score.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(
                reverse("winchallenge_manage", args=[self.foreign_challenge.pk])
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.get(reverse("timer_manage", args=[self.foreign_timer.pk])).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                reverse("spotify_autosave", args=[self.foreign_spotify.pk]),
                {},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                reverse("score_autosave", args=[self.foreign_score.pk]),
                {},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                reverse("winchallenge_autosave", args=[self.foreign_challenge.pk]),
                {"form_type": "challenge", "title": "No access"},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                reverse("timer_control", args=[self.foreign_timer.pk]),
                {"action": "start"},
            ).status_code,
            404,
        )

    def test_foreign_game_updates_are_rejected(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse(
                "winchallenge_game_wins",
                args=[self.foreign_challenge.pk, self.foreign_game.pk],
            ),
            {"delta": 1},
        )

        self.assertEqual(response.status_code, 404)
        self.foreign_game.refresh_from_db()
        self.assertEqual(self.foreign_game.wins, 0)

    def test_every_foreign_score_and_challenge_route_returns_404_without_changes(self):
        foreign_participant = ScoreParticipant.objects.create(
            overlay=self.foreign_score, name="Private Player", score=3
        )
        score_token = self.foreign_score.public_token
        challenge_token = self.foreign_challenge.public_token
        score_pk = self.foreign_score.pk
        challenge_pk = self.foreign_challenge.pk
        participant_args = [score_pk, foreign_participant.public_id]
        game_args = [challenge_pk, self.foreign_game.pk]
        requests = (
            ("get", "score_export", [score_pk], {}),
            ("post", "score_manage", [score_pk], {"name": "Hijacked"}),
            ("post", "score_delete", [score_pk], {}),
            ("post", "score_duplicate", [score_pk], {}),
            ("post", "score_renew_obs_link", [score_pk], {}),
            ("post", "score_reset_all", [score_pk], {}),
            ("post", "score_participant_add", [score_pk], {"name": "Intruder"}),
            ("post", "score_participant_update", participant_args, {"name": "Hijacked"}),
            ("post", "score_participant_score", participant_args, {"delta": 1}),
            ("post", "score_participant_reset", participant_args, {}),
            ("post", "score_participant_delete", participant_args, {}),
            ("get", "winchallenge_export", [challenge_pk], {}),
            (
                "post",
                "winchallenge_manage",
                [challenge_pk],
                {"form_type": "challenge", "title": "Hijacked"},
            ),
            ("post", "winchallenge_delete", [challenge_pk], {}),
            ("post", "winchallenge_duplicate", [challenge_pk], {}),
            ("post", "winchallenge_renew_obs_link", [challenge_pk], {}),
            ("post", "winchallenge_game_add", [challenge_pk], {"name": "Intruder"}),
            ("post", "winchallenge_game_rename", game_args, {"name": "Hijacked"}),
            ("post", "winchallenge_game_delete", game_args, {}),
        )
        self.client.force_login(self.owner)

        for method, name, args, data in requests:
            with self.subTest(route=name):
                response = getattr(self.client, method)(reverse(name, args=args), data)
                self.assertEqual(response.status_code, 404)

        self.foreign_score.refresh_from_db()
        self.foreign_challenge.refresh_from_db()
        foreign_participant.refresh_from_db()
        self.foreign_game.refresh_from_db()
        self.assertEqual(self.foreign_score.name, "Foreign Score")
        self.assertEqual(self.foreign_score.public_token, score_token)
        self.assertEqual(self.foreign_score.participants.count(), 1)
        self.assertEqual(
            (foreign_participant.name, foreign_participant.score), ("Private Player", 3)
        )
        self.assertEqual(self.foreign_challenge.title, "Foreign Challenge")
        self.assertEqual(self.foreign_challenge.public_token, challenge_token)
        self.assertEqual(self.foreign_challenge.games.count(), 1)
        self.assertEqual(self.foreign_game.name, "Private Game")
        self.assertEqual(ScoreOverlay.objects.filter(owner=self.owner).count(), 1)
        self.assertEqual(WinChallenge.objects.filter(owner=self.owner).count(), 1)

    def test_score_and_challenge_mutations_redirect_anonymous_users(self):
        participant = ScoreParticipant.objects.create(overlay=self.owner_score, name="Player")
        urls = (
            reverse("score_delete", args=[self.owner_score.pk]),
            reverse("score_reset_all", args=[self.owner_score.pk]),
            reverse("score_participant_add", args=[self.owner_score.pk]),
            reverse(
                "score_participant_score",
                args=[self.owner_score.pk, participant.public_id],
            ),
            reverse("winchallenge_delete", args=[self.owner_challenge.pk]),
            reverse("winchallenge_game_add", args=[self.owner_challenge.pk]),
        )

        for url in urls:
            with self.subTest(url=url):
                response = self.client.post(url, {"delta": 1, "name": "Anonymous"})
                self.assertRedirects(response, f"{reverse('login')}?next={url}")

        participant.refresh_from_db()
        self.assertEqual(participant.score, 0)
        self.assertTrue(ScoreOverlay.objects.filter(pk=self.owner_score.pk).exists())
        self.assertFalse(self.owner_challenge.games.exists())

    def test_logout_ends_access_to_management_pages(self):
        self.client.force_login(self.owner)

        response = self.client.post(reverse("logout"))

        self.assertRedirects(response, reverse("home"))
        protected_response = self.client.get(reverse("overlay_dashboard"))
        self.assertRedirects(
            protected_response,
            f"{reverse('login')}?next={reverse('overlay_dashboard')}",
        )

    def test_public_obs_views_remain_available_without_login(self):
        spotify_response = self.client.get(
            reverse("spotify_overlay", args=[self.owner_spotify.public_token])
        )
        score_response = self.client.get(
            reverse("score_overlay", args=[self.owner_score.public_token])
        )
        challenge_response = self.client.get(
            reverse("winchallenge_overlay", args=[self.owner_challenge.public_token])
        )
        timer_response = self.client.get(
            reverse("timer_overlay", args=[self.owner_timer.public_token])
        )

        self.assertEqual(spotify_response.status_code, 200)
        self.assertEqual(score_response.status_code, 200)
        self.assertEqual(challenge_response.status_code, 200)
        self.assertEqual(timer_response.status_code, 200)
        self.assertContains(spotify_response, "js/polling.js")
        self.assertContains(score_response, "js/polling.js")
        self.assertContains(challenge_response, "js/polling.js")
        self.assertContains(timer_response, "js/polling.js")


class SignUpTests(TestCase):
    def test_password_error_is_connected_to_its_input(self):
        response = self.client.post(
            reverse("signup"),
            {
                "username": "accessible-user",
                "password1": "Strong-Password-2026!",
                "password2": "Different-Password-2026!",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'id="id_password2_error"')
        self.assertContains(response, 'aria-invalid="true"')
        self.assertContains(
            response,
            'aria-describedby="id_password2_helptext id_password2_error"',
        )

    def test_first_account_claims_existing_unowned_overlays(self):
        challenge = WinChallenge.objects.create(title="Existing Challenge")
        spotify = SpotifyOverlay.objects.create(name="Existing Spotify")
        score = ScoreOverlay.objects.create(name="Existing Score")
        timer = TimerOverlay.objects.create(name="Existing Timer")

        response = self.client.post(
            reverse("signup"),
            {
                "username": "first-owner",
                "password1": "Strong-Password-2026!",
                "password2": "Strong-Password-2026!",
            },
        )

        user = User.objects.get(username="first-owner")
        challenge.refresh_from_db()
        spotify.refresh_from_db()
        score.refresh_from_db()
        timer.refresh_from_db()
        self.assertRedirects(response, reverse("home"))
        self.assertEqual(challenge.owner, user)
        self.assertEqual(spotify.owner, user)
        self.assertEqual(score.owner, user)
        self.assertEqual(timer.owner, user)
        self.assertEqual(int(self.client.session["_auth_user_id"]), user.pk)

    def test_signup_rejects_an_external_next_url(self):
        response = self.client.post(
            reverse("signup"),
            {
                "username": "safe-owner",
                "password1": "Strong-Password-2026!",
                "password2": "Strong-Password-2026!",
                "next": "https://example.com/phishing",
            },
        )

        self.assertRedirects(response, reverse("home"))

    @override_settings(SIGNUP_ENABLED=False)
    def test_disabled_signup_redirects_to_login_and_creates_no_account(self):
        next_url = reverse("spotify_create")

        get_response = self.client.get(reverse("signup"), {"next": next_url})
        post_response = self.client.post(
            reverse("signup"),
            {
                "username": "blocked-signup",
                "password1": "Strong-Password-2026!",
                "password2": "Strong-Password-2026!",
            },
        )

        self.assertRedirects(get_response, f"{reverse('login')}?next={next_url}")
        self.assertRedirects(post_response, reverse("login"))
        self.assertFalse(User.objects.filter(username="blocked-signup").exists())

    @override_settings(SIGNUP_ENABLED=False)
    def test_disabled_signup_hides_create_account_links(self):
        # Overlay call-to-action links may still point at signup; the view sends them to login.
        signup_url = reverse("signup")
        header_link = f'class="yf-btn is-inline account-button" href="{signup_url}'

        for name in ("login", "home", "demo"):
            response = self.client.get(reverse(name))

            self.assertEqual(response.status_code, 200)
            self.assertNotContains(response, header_link)
            self.assertNotContains(response, f'href="{signup_url}"')

    def test_enabled_signup_shows_create_account_links(self):
        signup_url = reverse("signup")

        self.assertContains(
            self.client.get(reverse("home")),
            f'class="yf-btn is-inline account-button" href="{signup_url}',
        )
        self.assertContains(self.client.get(reverse("login")), f'href="{signup_url}"')


class PasswordResetTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="reset-user",
            password="Old-Password-2026!",
            email="reset-user@example.com",
        )

    def test_request_with_known_email_sends_reset_link(self):
        response = self.client.post(reverse("password_reset"), {"email": "reset-user@example.com"})

        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("reset-user@example.com", mail.outbox[0].to)
        self.assertIn("/accounts/reset/", mail.outbox[0].body)

    def test_request_with_unknown_email_does_not_leak_account_existence(self):
        response = self.client.post(reverse("password_reset"), {"email": "nobody@example.com"})

        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    def test_confirm_link_sets_a_new_password(self):
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))
        token = default_token_generator.make_token(self.user)

        initial_response = self.client.get(
            reverse("password_reset_confirm", kwargs={"uidb64": uid, "token": token}),
            follow=True,
        )
        self.assertEqual(initial_response.status_code, 200)
        self.assertContains(initial_response, 'name="new_password1"')

        confirm_url = initial_response.redirect_chain[-1][0]
        response = self.client.post(
            confirm_url,
            {
                "new_password1": "Brand-New-Password-2026!",
                "new_password2": "Brand-New-Password-2026!",
            },
        )

        self.assertRedirects(response, reverse("password_reset_complete"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Brand-New-Password-2026!"))
        self.assertFalse(self.user.check_password("Old-Password-2026!"))

    def test_confirm_with_invalid_token_does_not_show_the_password_form(self):
        uid = urlsafe_base64_encode(force_bytes(self.user.pk))

        response = self.client.get(
            reverse("password_reset_confirm", kwargs={"uidb64": uid, "token": "invalid-token"}),
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'name="new_password1"')
        self.assertContains(response, reverse("password_reset"))


class RateLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        self.addCleanup(cache.clear)
        self.user = User.objects.create_user(
            username="throttle-user",
            password="Correct-Password-2026!",
            email="throttle-user@example.com",
        )

    @override_settings(LOGIN_RATE_LIMIT_ATTEMPTS=2, LOGIN_RATE_LIMIT_WINDOW_SECONDS=300)
    def test_login_is_blocked_after_too_many_attempts(self):
        for _ in range(2):
            self.client.post(reverse("login"), {"username": "throttle-user", "password": "wrong"})

        response = self.client.post(
            reverse("login"),
            {"username": "throttle-user", "password": "Correct-Password-2026!"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="auth-error-summary"')
        self.assertNotIn("_auth_user_id", self.client.session)

    @override_settings(
        LOGIN_RATE_LIMIT_ATTEMPTS=2,
        LOGIN_RATE_LIMIT_WINDOW_SECONDS=300,
        CLIENT_IP_HEADER="CF-Connecting-IP",
    )
    def test_login_limit_uses_client_ip_header_behind_proxy(self):
        # Every request arrives from the proxy's address; only the header tells visitors apart.
        for _ in range(2):
            self.client.post(
                reverse("login"),
                {"username": "throttle-user", "password": "wrong"},
                REMOTE_ADDR="127.0.0.1",
                HTTP_CF_CONNECTING_IP="203.0.113.7",
            )

        blocked = self.client.post(
            reverse("login"),
            {"username": "throttle-user", "password": "Correct-Password-2026!"},
            REMOTE_ADDR="127.0.0.1",
            HTTP_CF_CONNECTING_IP="203.0.113.7",
        )
        other_visitor = self.client.post(
            reverse("login"),
            {"username": "throttle-user", "password": "Correct-Password-2026!"},
            REMOTE_ADDR="127.0.0.1",
            HTTP_CF_CONNECTING_IP="198.51.100.4",
        )

        self.assertContains(blocked, 'class="auth-error-summary"')
        self.assertRedirects(other_visitor, reverse("home"))

    @override_settings(
        LOGIN_RATE_LIMIT_ATTEMPTS=2,
        LOGIN_RATE_LIMIT_WINDOW_SECONDS=300,
        CLIENT_IP_HEADER="",
    )
    def test_login_limit_ignores_forwarded_ip_header_unless_configured(self):
        for ip in ("203.0.113.7", "198.51.100.4"):
            self.client.post(
                reverse("login"),
                {"username": "throttle-user", "password": "wrong"},
                HTTP_CF_CONNECTING_IP=ip,
            )

        response = self.client.post(
            reverse("login"),
            {"username": "throttle-user", "password": "Correct-Password-2026!"},
            HTTP_CF_CONNECTING_IP="192.0.2.1",
        )

        self.assertContains(response, 'class="auth-error-summary"')

    @override_settings(
        LOGIN_RATE_LIMIT_ATTEMPTS=2,
        LOGIN_RATE_LIMIT_WINDOW_SECONDS=300,
        CLIENT_IP_HEADER="CF-Connecting-IP",
    )
    def test_login_limit_counts_an_ipv6_network_as_one_visitor(self):
        def sign_in(ip, password):
            return self.client.post(
                reverse("login"),
                {"username": "throttle-user", "password": password},
                HTTP_CF_CONNECTING_IP=ip,
            )

        sign_in("2001:db8:0:1::1", "wrong")
        sign_in("2001:db8:0:1::2", "wrong")
        blocked = sign_in("2001:db8:0:1::3", "Correct-Password-2026!")
        other_network = sign_in("2001:db8:0:2::1", "Correct-Password-2026!")

        self.assertContains(blocked, 'class="auth-error-summary"')
        self.assertRedirects(other_network, reverse("home"))

    @override_settings(LOGIN_RATE_LIMIT_ATTEMPTS=0)
    def test_login_rate_limit_can_be_disabled(self):
        for _ in range(5):
            self.client.post(reverse("login"), {"username": "throttle-user", "password": "wrong"})

        response = self.client.post(
            reverse("login"),
            {"username": "throttle-user", "password": "Correct-Password-2026!"},
        )

        self.assertRedirects(response, reverse("home"))

    @override_settings(
        PASSWORD_RESET_RATE_LIMIT_ATTEMPTS=2,
        PASSWORD_RESET_RATE_LIMIT_WINDOW_SECONDS=300,
    )
    def test_password_reset_requests_are_throttled_without_leaking_state(self):
        for _ in range(2):
            self.client.post(reverse("password_reset"), {"email": "throttle-user@example.com"})

        response = self.client.post(
            reverse("password_reset"), {"email": "throttle-user@example.com"}
        )

        self.assertRedirects(response, reverse("password_reset_done"))
        self.assertEqual(len(mail.outbox), 2)

    @override_settings(SIGNUP_RATE_LIMIT_ATTEMPTS=2, SIGNUP_RATE_LIMIT_WINDOW_SECONDS=300)
    def test_signup_is_blocked_after_too_many_attempts(self):
        invalid_payload = {
            "username": "throttled-signup",
            "password1": "Strong-Password-2026!",
            "password2": "Different-Password-2026!",
        }
        for _ in range(2):
            self.client.post(reverse("signup"), invalid_payload)

        response = self.client.post(
            reverse("signup"),
            {
                "username": "throttled-signup",
                "password1": "Strong-Password-2026!",
                "password2": "Strong-Password-2026!",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="auth-error-summary"')
        self.assertFalse(User.objects.filter(username="throttled-signup").exists())

    @override_settings(SIGNUP_RATE_LIMIT_ATTEMPTS=0)
    def test_signup_rate_limit_can_be_disabled(self):
        invalid_payload = {
            "username": "unthrottled-signup",
            "password1": "Strong-Password-2026!",
            "password2": "Different-Password-2026!",
        }
        for _ in range(5):
            self.client.post(reverse("signup"), invalid_payload)

        response = self.client.post(
            reverse("signup"),
            {
                "username": "unthrottled-signup",
                "password1": "Strong-Password-2026!",
                "password2": "Strong-Password-2026!",
            },
        )

        self.assertRedirects(response, reverse("home"))


class AccountSettingsTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="account-owner", password="Old-Password-2026!"
        )
        self.client.force_login(self.user)

    def test_get_renders_all_three_forms(self):
        response = self.client.get(reverse("account_settings"))

        self.assertContains(response, reverse("account_email_update"))
        self.assertContains(response, reverse("account_password_change"))
        self.assertContains(response, reverse("account_delete"))

    def test_email_can_be_updated(self):
        response = self.client.post(reverse("account_email_update"), {"email": "owner@example.com"})

        self.user.refresh_from_db()
        self.assertRedirects(response, reverse("account_settings"))
        self.assertEqual(self.user.email, "owner@example.com")

    def test_email_update_rejects_case_insensitive_duplicate(self):
        User.objects.create_user(username="other", email="Taken@Example.com")

        response = self.client.post(reverse("account_email_update"), {"email": "taken@example.com"})

        self.user.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertIn("email", response.context["email_form"].errors)
        self.assertEqual(self.user.email, "")

    def test_password_change_keeps_the_session_authenticated(self):
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "Old-Password-2026!",
                "new_password1": "New-Password-2026!",
                "new_password2": "New-Password-2026!",
            },
        )

        self.assertRedirects(response, reverse("account_settings"))
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("New-Password-2026!"))
        # A logged-out session would be redirected to login instead of getting the page directly.
        self.assertEqual(self.client.get(reverse("account_settings")).status_code, 200)

    def test_password_change_rejects_wrong_current_password(self):
        response = self.client.post(
            reverse("account_password_change"),
            {
                "old_password": "wrong-password",
                "new_password1": "New-Password-2026!",
                "new_password2": "New-Password-2026!",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("Old-Password-2026!"))

    def test_delete_rejects_wrong_password(self):
        response = self.client.post(reverse("account_delete"), {"password": "wrong-password"})

        self.assertEqual(response.status_code, 200)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_account_without_password_is_deleted_by_username(self):
        self.user.set_unusable_password()
        self.user.save()
        self.client.force_login(self.user)

        page = self.client.get(reverse("account_settings"))
        self.assertNotContains(page, reverse("account_password_change"))
        self.assertNotContains(page, 'name="password"')

        self.client.post(reverse("account_delete"), {"username": "someone-else"})
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

        response = self.client.post(reverse("account_delete"), {"username": "account-owner"})
        self.assertRedirects(response, reverse("home"))
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())

    @override_settings(
        OIDC_ONLY=True, OIDC_ISSUER="https://sso.test", OIDC_CLIENT_ID="id", OIDC_CLIENT_SECRET="s"
    )
    def test_keycloak_only_ignores_old_passwords_except_for_staff(self):
        self.assertNotContains(
            self.client.get(reverse("account_settings")), reverse("account_password_change")
        )

        User.objects.filter(pk=self.user.pk).update(is_staff=True)
        self.assertContains(
            self.client.get(reverse("account_settings")), reverse("account_password_change")
        )

    def test_delete_removes_owned_data_and_logs_out(self):
        SpotifyOverlay.objects.create(owner=self.user, name="Owner Spotify")
        ScoreOverlay.objects.create(owner=self.user, name="Owner Score")
        TimerOverlay.objects.create(owner=self.user, name="Owner Timer")
        WinChallenge.objects.create(owner=self.user, title="Owner Challenge")
        OverlayPreset.objects.create(owner=self.user, name="Preset", style={})
        TwitchConnection.objects.create(
            owner=self.user, access_token="secret", refresh_token="secret"
        )
        SpotifyConnection.objects.create(owner=self.user)
        asset = OverlayAsset.objects.create(
            owner=self.user, kind="image", name="Logo", file=uploaded_png()
        )

        with patch("app.views.account.twitch_api.disconnect") as mock_disconnect:
            response = self.client.post(
                reverse("account_delete"), {"password": "Old-Password-2026!"}
            )

        mock_disconnect.assert_called_once()
        # user.delete() clears the in-memory pk afterwards, so compare by username instead.
        self.assertEqual(mock_disconnect.call_args.args[0].username, self.user.username)
        self.assertRedirects(response, reverse("home"))
        self.assertFalse(User.objects.filter(pk=self.user.pk).exists())
        self.assertFalse(SpotifyOverlay.objects.filter(owner_id=self.user.pk).exists())
        self.assertFalse(ScoreOverlay.objects.filter(owner_id=self.user.pk).exists())
        self.assertFalse(TimerOverlay.objects.filter(owner_id=self.user.pk).exists())
        self.assertFalse(WinChallenge.objects.filter(owner_id=self.user.pk).exists())
        self.assertFalse(OverlayPreset.objects.filter(owner_id=self.user.pk).exists())
        self.assertFalse(TwitchConnection.objects.filter(owner_id=self.user.pk).exists())
        self.assertFalse(SpotifyConnection.objects.filter(owner_id=self.user.pk).exists())
        self.assertFalse(OverlayAsset.objects.filter(pk=asset.pk).exists())
        self.assertEqual(self.client.get(reverse("account_settings")).status_code, 302)


def free_canvas_elements(block_ids, **overrides):
    elements = [
        {
            "id": block_id,
            "x": 10 * index,
            "y": 20 * index,
            "width": 200,
            "height": 40,
            "visible": True,
        }
        for index, block_id in enumerate(block_ids)
    ]
    for element in elements:
        element.update(overrides.get(element["id"], {}))
    return elements


class OverlayFreeCanvasTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="canvas-owner")
        self.client.force_login(self.user)
        self.timer = TimerOverlay.objects.create(owner=self.user, name="Canvas Timer")
        self.challenge = WinChallenge.objects.create(owner=self.user, title="Canvas Challenge")
        self.timer_blocks = [block_id for block_id, label in TimerOverlay.LAYOUT_BLOCKS]
        self.challenge_blocks = [block_id for block_id, label in WinChallenge.LAYOUT_BLOCKS]

    def timer_data(self, **updates):
        hours, remainder = divmod(self.timer.duration_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        data = {
            field_name: getattr(self.timer, field_name)
            for field_name in overlay_transfer.TIMER_FIELDS
            if field_name not in ("duration_seconds", "elements")
        }
        data.update(duration_hours=hours, duration_minutes=minutes, duration_seconds_part=seconds)
        data.update(updates)
        return data

    def test_existing_overlays_stay_on_the_classic_layout(self):
        for overlay in (self.timer, self.challenge):
            with self.subTest(overlay=type(overlay).__name__):
                self.assertEqual(overlay.layout_mode, "classic")
                self.assertEqual(overlay.elements, [])
                self.assertEqual(overlay.layout_styles, {})
                overlay.full_clean()

    def test_timer_autosave_stores_free_canvas_and_public_page_positions_blocks(self):
        elements = free_canvas_elements(self.timer_blocks, label={"visible": False})

        response = self.client.post(
            reverse("timer_autosave", args=[self.timer.pk]),
            self.timer_data(layout_mode="custom", elements=json.dumps(elements)),
        )

        self.timer.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.timer.layout_mode, "custom")
        self.assertEqual(self.timer.elements, elements)

        self.client.logout()
        page = self.client.get(reverse("timer_overlay", args=[self.timer.public_token]))
        state = self.client.get(reverse("timer_overlay_state", args=[self.timer.public_token]))
        self.assertContains(page, 'data-layout-mode="custom"')
        self.assertContains(page, "left: 20px; top: 40px; width: 200px; height: 40px;")
        self.assertContains(page, "height: 40px; display: none;")
        self.assertEqual(state.json()["design"]["elements"], elements)

    def test_posts_without_layout_fields_keep_the_stored_layout(self):
        elements = free_canvas_elements(self.timer_blocks)
        self.timer.layout_mode = "custom"
        self.timer.elements = elements
        self.timer.save()

        response = self.client.post(
            reverse("timer_autosave", args=[self.timer.pk]),
            self.timer_data(layout_mode="", accent_color="#ff8800"),
        )

        self.timer.refresh_from_db()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.timer.layout_mode, "custom")
        self.assertEqual(self.timer.elements, elements)
        self.assertEqual(self.timer.accent_color, "#ff8800")

    def test_invalid_layout_elements_are_rejected(self):
        complete = free_canvas_elements(self.timer_blocks)
        invalid_layouts = {
            "unknown block": [*complete, {**complete[0], "id": "logo"}],
            "duplicate block": [*complete, complete[0]],
            "negative position": free_canvas_elements(self.timer_blocks, time={"x": -5}),
            "float size": free_canvas_elements(self.timer_blocks, time={"width": 10.5}),
            "string visibility": free_canvas_elements(self.timer_blocks, time={"visible": "no"}),
            "extra key": free_canvas_elements(self.timer_blocks, time={"color": "#fff"}),
            "missing block": complete[:-1],
            "not a list": {"time": {}},
        }

        for reason, elements in invalid_layouts.items():
            with self.subTest(reason=reason):
                response = self.client.post(
                    reverse("timer_autosave", args=[self.timer.pk]),
                    self.timer_data(layout_mode="custom", elements=json.dumps(elements)),
                )
                self.assertEqual(response.status_code, 400)
                self.assertIn("elements", response.json()["errors"])

        self.timer.refresh_from_db()
        self.assertEqual(self.timer.layout_mode, "classic")

    def test_win_challenge_free_canvas_requires_a_fixed_height(self):
        WinChallengeGame.objects.create(challenge=self.challenge, name="Valorant", wins=3)
        elements = free_canvas_elements(self.challenge_blocks)
        design = {
            field_name: (
                getattr(self.challenge, field_name)
                if getattr(self.challenge, field_name) is not None
                else ""
            )
            for field_name in WinChallengeDesignForm.Meta.fields
        }
        design.update(form_type="design", layout_mode="custom", elements=json.dumps(elements))
        url = reverse("winchallenge_autosave", args=[self.challenge.pk])

        without_height = self.client.post(url, {**design, "overlay_height": 0})
        with_height = self.client.post(url, {**design, "overlay_height": 320})

        self.challenge.refresh_from_db()
        self.assertEqual(without_height.status_code, 400)
        self.assertIn("overlay_height", without_height.json()["errors"])
        self.assertEqual(with_height.status_code, 200)
        self.assertEqual(self.challenge.elements, elements)

        page = self.client.get(reverse("winchallenge_overlay", args=[self.challenge.public_token]))
        self.assertContains(page, 'data-layout-mode="custom"')
        self.assertContains(page, 'data-element-id="games" style="left: 30px; top: 60px;')

    def test_export_import_keeps_layout_and_old_timer_exports_still_import(self):
        self.timer.layout_mode = "custom"
        self.timer.elements = free_canvas_elements(self.timer_blocks)
        self.timer.save()
        payload = overlay_transfer.export_payload(self.timer)

        imported = overlay_transfer.import_payload(copy.deepcopy(payload), self.user)
        self.assertEqual(imported.layout_mode, "custom")
        self.assertEqual(imported.elements, self.timer.elements)

        legacy = copy.deepcopy(payload)
        del legacy["overlay"]["layout_mode"]
        del legacy["overlay"]["elements"]
        legacy_import = overlay_transfer.import_payload(legacy, self.user)
        self.assertEqual(legacy_import.layout_mode, "classic")
        self.assertEqual(legacy_import.elements, [])

    def test_version_restore_brings_back_the_layout(self):
        self.challenge.layout_mode = "custom"
        self.challenge.overlay_height = 300
        self.challenge.elements = free_canvas_elements(self.challenge_blocks)
        self.challenge.save()
        overlay_versions.record_version(self.challenge)
        version = overlay_versions.versions_for(self.challenge).get()
        self.challenge.layout_mode = "classic"
        self.challenge.elements = []
        self.challenge.save()

        overlay_versions.restore_version(self.challenge, version)

        self.challenge.refresh_from_db()
        self.assertEqual(self.challenge.layout_mode, "custom")
        self.assertEqual(len(self.challenge.elements), len(self.challenge_blocks))


class TitleSuffixTests(TestCase):
    def test_title_ends_with_nexora_by_default(self):
        response = self.client.get(reverse("login"))

        self.assertContains(response, " Nexora</title>")

    @override_settings(TITLE_SUFFIX="-dev")
    def test_title_suffix_marks_the_dev_instance(self):
        response = self.client.get(reverse("login"))

        self.assertContains(response, " Nexora-dev</title>")

    def test_dev_instance_uses_the_icons_with_the_dev_badge(self):
        response = self.client.get(reverse("login"))
        self.assertNotContains(response, "data-yf-env")
        self.assertNotContains(response, "icons/dev/")

        with self.settings(TITLE_SUFFIX="-dev", ICON_DIR="imgs/icons/dev"):
            response = self.client.get(reverse("login"))
            favicon = self.client.get("/favicon.ico")

        self.assertContains(response, 'data-yf-env="dev"')
        self.assertContains(response, "imgs/icons/dev/nexora_icon")
        self.assertContains(response, "imgs/icons/dev/nexora_mark")
        dev_ico = Path(settings.BASE_DIR, "app", "static", "imgs", "icons", "dev", "favicon.ico")
        self.assertEqual(favicon.content, dev_ico.read_bytes())

    def test_title_blocks_have_no_surrounding_whitespace(self):
        # The suffix is appended right after the block, so a trailing newline would show up
        # as "Nexora -dev" in the tab.
        templates = Path(settings.BASE_DIR, "app", "templates").rglob("*.html")
        pattern = re.compile(r"\{% block title %\}(.*?)\{% endblock", re.S)
        for template in templates:
            for title in pattern.findall(template.read_text(encoding="utf-8")):
                with self.subTest(template=template.name):
                    self.assertEqual(title, title.strip())

    def test_content_security_policy_only_runs_our_own_scripts(self):
        policy = self.client.get(reverse("login")).headers["Content-Security-Policy"]
        script_src = next(part for part in policy.split("; ") if part.startswith("script-src"))
        self.assertEqual(script_src, "script-src 'self' https://www.googletagmanager.com")

        # The browser blocks inline scripts and handlers, so none may come back.
        inline = re.compile(r"<script(?![^>]*\b(?:src=|type=\"application/json\"))|\son\w+=\"")
        for template in Path(settings.BASE_DIR, "app", "templates").rglob("*.html"):
            with self.subTest(template=template.name):
                self.assertIsNone(inline.search(template.read_text(encoding="utf-8")))
