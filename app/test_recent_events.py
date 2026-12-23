from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from app import overlay_transfer, overlay_versions, twitch_api
from app.models import OverlayVersion, RecentEventsOverlay, TwitchAlertEvent, TwitchConnection

User = get_user_model()


class RecentEventsOverlayTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="events-owner")
        self.client.force_login(self.user)
        self.overlay = RecentEventsOverlay.objects.create(owner=self.user, name="Last ones")
        twitch_api.cache.delete(twitch_api.ALERT_PRUNE_CACHE_KEY)

    def event(self, event_type, user_name, amount=0, hours_ago=0, owner=None, **values):
        return TwitchAlertEvent.objects.create(
            owner=owner or self.user,
            message_id=f"event-{TwitchAlertEvent.objects.count()}-{user_name}",
            event_type=event_type,
            user_name=user_name,
            amount=amount,
            created_at=timezone.now() - timedelta(hours=hours_ago),
            **values,
        )

    def form_data(self, **updates):
        data = {name: getattr(self.overlay, name) for name in overlay_transfer.RECENT_EVENTS_FIELDS}
        data = {name: value for name, value in data.items() if value is not False}
        return data | {"font_asset": "", "logo_asset": "", "background_asset": ""} | updates

    def state(self, **headers):
        self.client.logout()
        return self.client.get(
            reverse("recent_events_overlay_state", args=[self.overlay.public_token]), **headers
        )

    def test_state_shows_the_newest_real_event_of_each_enabled_type(self):
        other = User.objects.create_user(username="events-other")
        self.event("follow", "Older")
        self.event("follow", "Newest")
        self.event("follow", "Test", is_test=True)
        self.event("follow", "Foreign", owner=other)
        self.event("gift", "Hidden", 5)
        self.event("cheer", "", 100)

        response = self.state()

        entries = {entry["type"]: entry for entry in response.json()["entries"]}
        self.assertEqual(list(entries), ["follow", "subscription", "cheer", "raid"])
        self.assertEqual(entries["follow"]["name"], "Newest")
        self.assertEqual(entries["follow"]["label"], "Neuester Follower")
        self.assertEqual((entries["cheer"]["name"], entries["cheer"]["amount"]), ("Anonym", 100))
        self.assertEqual(entries["raid"]["name"], "")
        self.assertIn("no-store", response["Cache-Control"])

        etag = response["ETag"]
        self.assertEqual(self.state(HTTP_IF_NONE_MATCH=etag).status_code, 304)
        self.event("raid", "Raider", 42)
        self.assertEqual(self.state(HTTP_IF_NONE_MATCH=etag).status_code, 200)

    def test_pruning_keeps_only_the_newest_event_per_type_without_its_message(self):
        self.event("cheer", "First", 1, hours_ago=50, message="old")
        self.event("cheer", "Last", 2, hours_ago=30, message="secret")
        self.event("follow", "Test", hours_ago=30, is_test=True)
        self.event("raid", "Recent", 3, hours_ago=1, message="kept")

        twitch_api.prune_alert_events()

        self.assertEqual(
            set(TwitchAlertEvent.objects.values_list("user_name", "message")),
            {("Last", ""), ("Recent", "kept")},
        )

    def test_disconnecting_twitch_deletes_the_stored_events(self):
        TwitchConnection.objects.create(owner=self.user, twitch_user_id="1")
        self.event("follow", "Viewer")

        with patch("app.twitch_api.delete_alert_subscriptions"):
            twitch_api.disconnect(self.user)

        self.assertFalse(TwitchAlertEvent.objects.exists())

    def test_editor_lifecycle(self):
        created = self.client.post(reverse("recent_events_create"), self.form_data(name="New"))
        overlay = RecentEventsOverlay.objects.get(name="New")
        self.assertRedirects(created, reverse("recent_events_manage", args=[overlay.pk]))
        self.assertEqual(overlay.owner, self.user)

        manage = reverse("recent_events_manage", args=[self.overlay.pk])
        self.assertRedirects(self.client.post(manage, self.form_data(layout="list")), manage)
        autosave = reverse("recent_events_autosave", args=[self.overlay.pk])
        ok = self.client.post(autosave, self.form_data(layout="rotate", raid_label="Danke"))
        bad = self.client.post(autosave, self.form_data(font_size=500))
        self.assertEqual((ok.status_code, bad.status_code), (200, 400))
        self.overlay.refresh_from_db()
        self.assertEqual((self.overlay.layout, self.overlay.raid_label), ("rotate", "Danke"))

        overlay_versions.restore_version(
            self.overlay, overlay_versions.versions_for(self.overlay).last()
        )
        self.overlay.refresh_from_db()
        self.assertEqual(self.overlay.layout, "list")

        self.client.post(reverse("recent_events_duplicate", args=[self.overlay.pk]))
        self.assertTrue(RecentEventsOverlay.objects.filter(name="Last ones (Kopie)").exists())
        exported = self.client.get(reverse("recent_events_export", args=[self.overlay.pk])).json()
        imported = overlay_transfer.import_payload(exported, self.user)
        self.assertEqual(imported.raid_label, self.overlay.raid_label)

        old_token = self.overlay.public_token
        self.client.post(reverse("recent_events_renew_obs_link", args=[self.overlay.pk]))
        self.overlay.refresh_from_db()
        self.assertNotEqual(self.overlay.public_token, old_token)
        self.assertContains(self.client.get(reverse("overlay_dashboard")), "Last ones (Kopie)")

        self.client.post(reverse("recent_events_delete", args=[self.overlay.pk]))
        self.assertFalse(RecentEventsOverlay.objects.filter(pk=self.overlay.pk).exists())
        self.assertFalse(OverlayVersion.objects.filter(overlay_id=self.overlay.pk).exists())

    def test_public_page_needs_no_login_and_foreign_routes_return_404(self):
        self.client.force_login(User.objects.create_user(username="events-stranger"))
        for method, name in (
            ("get", "manage"),
            ("post", "manage"),
            ("post", "autosave"),
            ("post", "duplicate"),
            ("get", "export"),
            ("post", "renew_obs_link"),
            ("post", "delete"),
        ):
            with self.subTest(name=name, method=method):
                url = reverse(f"recent_events_{name}", args=[self.overlay.pk])
                self.assertEqual(getattr(self.client, method)(url).status_code, 404)

        self.client.logout()
        page = self.client.get(reverse("recent_events_overlay", args=[self.overlay.public_token]))
        self.assertContains(page, "data-events-source")
        self.assertNotContains(page, "events-owner")
        list_url = reverse("recent_events_list")
        self.assertRedirects(self.client.get(list_url), f"{reverse('login')}?next={list_url}")
