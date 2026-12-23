from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app.models import (
    ModeratorAccess,
    SceneOverlay,
    ScoreOverlay,
    ScoreParticipant,
    SpotifyOverlay,
    TimerOverlay,
    WinChallenge,
    WinChallengeGame,
)

User = get_user_model()


class ModeratorAccessTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="mod-owner")
        self.other = User.objects.create_user(username="mod-other")
        self.score = ScoreOverlay.objects.create(owner=self.user, name="Duel")
        self.alice = ScoreParticipant.objects.create(overlay=self.score, name="Alice", sort_order=0)
        self.bob = ScoreParticipant.objects.create(overlay=self.score, name="Bob", sort_order=1)
        self.timer = TimerOverlay.objects.create(
            owner=self.user, name="Subathon", mode="countdown", duration_seconds=600
        )
        self.scene = SceneOverlay.objects.create(owner=self.user, name="Scenes")
        self.wins = WinChallenge.objects.create(owner=self.user, title="Wins")
        self.game = WinChallengeGame.objects.create(challenge=self.wins, name="Chess")
        self.access = ModeratorAccess.objects.create(
            owner=self.user,
            name="Evening mods",
            targets=[
                f"score:{self.score.pk}",
                f"timer:{self.timer.pk}",
                f"scene:{self.scene.pk}",
                f"winchallenge:{self.wins.pk}",
            ],
        )

    def control(self, overlay_key, action, target=""):
        return self.client.post(
            reverse("moderator_control_state", args=[self.access.token]),
            {"key": overlay_key, "action": action, "target": target},
        )

    def test_moderators_control_every_shared_type_without_an_account(self):
        score, timer, scene, wins = self.access.targets
        self.assertContains(self.control(score, "plus", self.alice.pk), "Alice")
        self.control(score, "plus", self.bob.pk)
        self.control(score, "reset", self.bob.pk)
        self.control(timer, "add5")
        self.control(timer, "toggle")
        self.control(scene, "brb")
        self.control(wins, "plus", self.game.pk)

        for item in (self.alice, self.bob, self.timer, self.scene, self.game, self.access):
            item.refresh_from_db()
        self.assertEqual((self.alice.score, self.bob.score), (1, 0))
        self.assertEqual((self.timer.bonus_seconds, self.timer.is_running), (300, True))
        self.assertEqual(self.scene.active_scene, "brb")
        self.assertEqual(self.game.wins, 1)
        self.assertIsNotNone(self.access.last_used_at)

        self.control(score, "reset")
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.score, 0)

    def test_page_never_reveals_permanent_tokens_or_the_owner(self):
        page = self.client.get(reverse("moderator_control", args=[self.access.token]))

        self.assertContains(page, "Evening mods")
        self.assertContains(page, "noindex")
        self.assertIn("no-store", page["Cache-Control"])
        for secret in (self.score, self.timer, self.scene, self.wins):
            self.assertNotContains(page, str(secret.control_token))
        self.assertNotContains(page, self.user.username)

    def test_only_shared_overlays_known_actions_and_own_items_are_accepted(self):
        score, timer, _scene, wins = self.access.targets
        hidden = TimerOverlay.objects.create(owner=self.user, name="Private")
        foreign = ScoreOverlay.objects.create(owner=self.other, name="Foreign")
        stranger = ScoreParticipant.objects.create(overlay=foreign, name="Eve", sort_order=0)

        for key, action, target in (
            (f"timer:{hidden.pk}", "start", ""),
            (f"score:{foreign.pk}", "reset", ""),
            (score, "plus", stranger.pk),
            (score, "plus", ""),
            (score, "plus", "abc"),
            (wins, "reset", ""),
            (timer, "plus", "1"),
            (timer, "delete", ""),
            ("", "", ""),
        ):
            with self.subTest(key=key, action=action, target=target):
                self.assertEqual(self.control(key, action, target).status_code, 404)

        # Even a manipulated entry never reaches another user's overlay.
        self.access.targets = [f"score:{foreign.pk}"]
        self.access.save()
        self.assertEqual(self.control(f"score:{foreign.pk}", "reset").status_code, 404)

    def test_revoked_links_and_links_of_disabled_accounts_stop_working(self):
        state_url = reverse("moderator_control_state", args=[self.access.token])
        page_url = reverse("moderator_control", args=[self.access.token])
        self.user.is_active = False
        self.user.save()
        self.assertEqual(self.client.get(page_url).status_code, 404)
        self.user.is_active = True
        self.user.save()
        self.assertEqual(self.client.get(state_url).status_code, 200)

        self.client.force_login(self.user)
        self.client.post(reverse("moderator_delete", args=[self.access.pk]))
        self.client.logout()

        self.assertEqual(self.client.get(page_url).status_code, 404)
        self.assertEqual(self.client.get(state_url).status_code, 404)
        self.assertEqual(self.control(self.access.targets[0], "reset").status_code, 404)

    def test_owner_creates_and_changes_links_for_own_controllable_overlays_only(self):
        foreign = TimerOverlay.objects.create(owner=self.other, name="Foreign timer")
        spotify = SpotifyOverlay.objects.create(owner=self.user, name="Music")
        self.client.force_login(self.user)
        create = reverse("moderator_create")
        own = f"timer:{self.timer.pk}"
        self.client.post(
            create,
            {"name": " Mods ", "targets": [own, f"timer:{foreign.pk}", f"spotify:{spotify.pk}"]},
        )
        created = ModeratorAccess.objects.get(name="Mods")
        self.assertEqual((created.owner, created.targets), (self.user, [own]))

        self.client.post(create, {"name": "Empty"})
        self.client.post(create, {"name": " ", "targets": [own]})
        self.assertEqual(ModeratorAccess.objects.count(), 2)

        update = reverse("moderator_update", args=[created.pk])
        self.client.post(update, {"name": "Renamed", "targets": [f"scene:{self.scene.pk}"]})
        created.refresh_from_db()
        self.assertEqual((created.name, created.targets), ("Renamed", [f"scene:{self.scene.pk}"]))

        page = self.client.get(reverse("moderator_list"))
        self.assertContains(page, str(created.token))
        self.assertNotContains(page, "Foreign timer")
        self.assertNotContains(page, "Music")

    def test_management_requires_login_and_ownership(self):
        delete = reverse("moderator_delete", args=[self.access.pk])
        update = reverse("moderator_update", args=[self.access.pk])
        list_url = reverse("moderator_list")
        self.assertRedirects(self.client.get(list_url), f"{reverse('login')}?next={list_url}")

        self.client.force_login(self.other)
        self.assertNotContains(self.client.get(list_url), "Evening mods")
        self.assertEqual(self.client.post(delete).status_code, 404)
        self.assertEqual(self.client.post(update, {"name": "x"}).status_code, 404)
        self.assertTrue(ModeratorAccess.objects.filter(pk=self.access.pk).exists())
