import uuid

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from app import overlay_transfer, overlay_versions
from app.models import (
    ChatGameOverlay,
    ScoreOverlay,
    ScoreParticipant,
    TimerOverlay,
    TwitchConnection,
    WinChallenge,
    WinChallengeGame,
)

User = get_user_model()


class ChatGameOverlayTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="game-owner")
        self.client.force_login(self.user)
        self.wins = WinChallenge.objects.create(owner=self.user, title="Wins")
        self.chess = WinChallengeGame.objects.create(challenge=self.wins, name="Chess")
        self.win_action = f"winchallenge:{self.wins.pk}|plus|{self.chess.pk}"
        self.overlay = ChatGameOverlay.objects.create(
            owner=self.user,
            name="Wheel",
            channel="nexora",
            commands=[{"text": "!win", "action": self.win_action}],
        )

    def form_data(self, **updates):
        data = {name: getattr(self.overlay, name) for name in overlay_transfer.CHAT_GAME_FIELDS}
        data = {name: value for name, value in data.items() if value is not False}
        commands = {"command_text_0": "!win", "command_action_0": self.win_action}
        assets = {"font_asset": "", "logo_asset": "", "background_asset": ""}
        return data | assets | commands | updates

    def autosave(self, **updates):
        url = reverse("chat_game_autosave", args=[self.overlay.pk])
        response = self.client.post(url, self.form_data(**updates))
        self.overlay.refresh_from_db()
        return response

    def run_command(self, command="!win", message_id=None):
        return self.client.post(
            reverse("chat_game_command", args=[self.overlay.public_token]),
            {"command": command, "message_id": message_id or uuid.uuid4()},
        )

    def test_command_runs_once_per_chat_message_without_a_login(self):
        self.client.logout()
        message_id = uuid.uuid4()

        for _source in range(2):
            self.assertEqual(self.run_command("!WIN", message_id).status_code, 200)
        self.chess.refresh_from_db()
        self.assertEqual(self.chess.wins, 1)

        self.assertEqual(self.run_command().status_code, 200)
        self.chess.refresh_from_db()
        self.assertEqual(self.chess.wins, 2)

        self.assertEqual(self.run_command("!unknown").status_code, 404)
        self.assertEqual(self.run_command(message_id="no-uuid").status_code, 400)
        url = reverse("chat_game_command", args=[self.overlay.public_token])
        self.assertEqual(self.client.get(url).status_code, 405)

        self.overlay.recent_command_ids = [str(uuid.uuid4()) for _index in range(50)]
        self.overlay.save()
        self.run_command()
        self.overlay.refresh_from_db()
        self.assertEqual(len(self.overlay.recent_command_ids), 50)

    def test_commands_never_reach_other_accounts_or_deleted_items(self):
        other = User.objects.create_user(username="game-other")
        foreign = ScoreOverlay.objects.create(owner=other, name="Foreign")
        eve = ScoreParticipant.objects.create(overlay=foreign, name="Eve", score=3)
        action = f"score:{foreign.pk}|plus|{eve.pk}"

        self.assertEqual(self.autosave(command_action_0=action).status_code, 400)
        self.overlay.commands = [{"text": "!win", "action": action}]
        self.overlay.save()
        self.assertEqual(self.run_command().status_code, 404)
        eve.refresh_from_db()
        self.assertEqual(eve.score, 3)

        self.overlay.commands = [{"text": "!win", "action": self.win_action}]
        self.overlay.save()
        self.chess.delete()
        self.assertEqual(self.run_command().status_code, 404)

    def test_editor_saves_valid_commands_and_rejects_duplicates(self):
        timer = TimerOverlay.objects.create(owner=self.user, name="Clock")
        action = f"timer:{timer.pk}|toggle|"
        ok = self.autosave(command_text_3="!Pause", command_action_3=action, join_command="!Los")
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(self.overlay.join_command, "!los")
        self.assertEqual([item["text"] for item in self.overlay.commands], ["!win", "!pause"])
        self.assertEqual(self.overlay.commands[1]["action"], action)

        for updates in (
            {"command_text_1": "!win", "command_action_1": action},
            {"command_text_0": "!draw"},
            {"draw_command": "!los"},
            {"command_text_0": "two words"},
        ):
            with self.subTest(updates=updates):
                self.assertEqual(self.autosave(**updates).status_code, 400)

        # Without its overlay the action disappears from the editor instead of blocking it.
        timer.delete()
        page = self.client.get(reverse("chat_game_manage", args=[self.overlay.pk]))
        self.assertContains(page, self.win_action)
        self.assertNotContains(page, action)
        self.assertNotContains(page, 'value="!pause"')

    def test_restore_keeps_commands_while_copies_and_exports_leave_them_out(self):
        overlay_versions.record_version(self.overlay, "manual")
        self.autosave(title="Changed")
        overlay_versions.restore_version(
            self.overlay, overlay_versions.versions_for(self.overlay).last()
        )
        self.overlay.refresh_from_db()
        self.assertEqual((self.overlay.title, len(self.overlay.commands)), ("", 1))

        self.client.post(reverse("chat_game_duplicate", args=[self.overlay.pk]))
        copy = ChatGameOverlay.objects.get(name="Wheel (Kopie)")
        self.assertEqual((copy.channel, copy.commands), ("nexora", []))
        exported = self.client.get(reverse("chat_game_export", args=[self.overlay.pk])).json()
        self.assertNotIn("commands", exported["overlay"])

    def test_create_prefills_the_connected_channel_and_delete_removes_the_overlay(self):
        TwitchConnection.objects.create(owner=self.user, twitch_login="MyChannel")
        create = reverse("chat_game_create")
        self.assertContains(self.client.get(create), 'value="mychannel"')
        self.client.post(create, self.form_data(name="Second", mode="raffle"))
        created = ChatGameOverlay.objects.get(name="Second")
        self.assertEqual((created.owner, created.mode), (self.user, "raffle"))
        self.assertContains(self.client.get(reverse("overlay_dashboard")), "Verlosung")

        self.client.post(reverse("chat_game_delete", args=[created.pk]))
        self.assertFalse(ChatGameOverlay.objects.filter(pk=created.pk).exists())

    def test_public_page_needs_no_login_and_foreign_routes_return_404(self):
        self.client.force_login(User.objects.create_user(username="game-stranger"))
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
                url = reverse(f"chat_game_{name}", args=[self.overlay.pk])
                self.assertEqual(getattr(self.client, method)(url).status_code, 404)

        self.client.logout()
        token = self.overlay.public_token
        page = self.client.get(reverse("chat_game_overlay", args=[token]))
        self.assertContains(page, "data-game-source")
        self.assertNotContains(page, self.win_action)
        state = self.client.get(reverse("chat_game_overlay_state", args=[token]))
        self.assertEqual(state.json()["settings"]["commands"], ["!win"])
        self.assertNotContains(state, self.win_action)
        etag = state["ETag"]
        again = self.client.get(
            reverse("chat_game_overlay_state", args=[token]), headers={"If-None-Match": etag}
        )
        self.assertEqual(again.status_code, 304)
