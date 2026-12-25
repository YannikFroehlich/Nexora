import copy
import json
import uuid

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils.translation import gettext as _

from app.forms import (
    ChatGameOverlayForm,
    ChatOverlayForm,
    RecentEventsOverlayForm,
    SceneOverlayForm,
    ScoreOverlayForm,
    SpotifyOverlayForm,
    TimerOverlayForm,
    TwitchAlertOverlayForm,
    TwitchGoalOverlayForm,
)
from app.models import (
    ChatGameOverlay,
    ChatOverlay,
    OverlayBrandingMixin,
    RecentEventsOverlay,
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

FORMAT_NAME = "nexora-overlay"
FORMAT_VERSION = 1
MAX_IMPORT_BYTES = 256 * 1024

SPOTIFY_TYPE = "spotify"
TIMER_TYPE = "timer"
WINCHALLENGE_TYPE = "winchallenge"
SCORE_TYPE = "score"
TWITCH_GOAL_TYPE = "twitch_goal"
SCENE_TYPE = "scene"
CHAT_TYPE = "chat"
TWITCH_ALERT_TYPE = "twitch_alert"
RECENT_EVENTS_TYPE = "recent_events"
CHAT_GAME_TYPE = "chat_game"

SPOTIFY_FIELDS = (
    "name",
    "canvas_width",
    "canvas_height",
    "background_color",
    "background_opacity",
    "border_color",
    "border_width",
    "corner_radius",
    "elements",
    "font_family",
    "accent_from_cover",
    "scroll_long_text",
    "show_only_on_change",
    "visible_seconds",
    "hide_when_paused",
)

# Added after the first Spotify exports were written; older files get the defaults.
SPOTIFY_ADDED_FIELDS = (
    "accent_from_cover",
    "scroll_long_text",
    "show_only_on_change",
    "visible_seconds",
    "hide_when_paused",
)

WINCHALLENGE_ADDED_FIELDS = (
    "secondary_color",
    "use_gradient",
    "track_color",
    "track_opacity",
    "label_text",
    "show_label",
    "wins_text",
    "show_wins_text",
    "games_per_page",
    "win_animation",
    "layout_mode",
    "elements",
)

WINCHALLENGE_FIELDS = (
    "title",
    "design_template",
    "background_color",
    "background_opacity",
    "text_color",
    "accent_color",
    "border_color",
    "corner_radius",
    "border_width",
    "padding",
    "overlay_width",
    "overlay_height",
    "text_size",
    "label_text_size",
    "title_text_size",
    "total_text_size",
    "game_text_size",
    "game_score_text_size",
    "pager_text_size",
    "page_interval_seconds",
    "item_spacing",
    "shadow_enabled",
    "show_games_list",
    "font_family",
    *WINCHALLENGE_ADDED_FIELDS,
)

GAME_FIELDS = ("name", "wins", "target_wins")


def winchallenge_data_with_defaults(data):
    """Fill fields added after older exports and version snapshots were written."""
    normalized = copy.deepcopy(data)
    for field_name in WINCHALLENGE_ADDED_FIELDS:
        normalized.setdefault(field_name, WinChallenge._meta.get_field(field_name).get_default())
    return normalized


TIMER_FIELDS = (
    "name",
    "label",
    "mode",
    "duration_seconds",
    "design_template",
    "background_color",
    "background_opacity",
    "text_color",
    "accent_color",
    "border_color",
    "border_width",
    "corner_radius",
    "overlay_width",
    "overlay_height",
    "label_text_size",
    "timer_text_size",
    "show_progress",
    "shadow_enabled",
    "font_family",
    "layout_mode",
    "elements",
    "subathon_enabled",
    "subscription_seconds",
    "gift_seconds",
    "bits_seconds",
    "end_text",
    "end_effect",
)

# Added after the first timer exports were written; older files get the defaults.
TIMER_ADDED_FIELDS = (
    "layout_mode",
    "elements",
    "subathon_enabled",
    "subscription_seconds",
    "gift_seconds",
    "bits_seconds",
    "end_text",
    "end_effect",
)


def data_with_added_fields(data, model, field_names):
    """Fill settings that did not exist yet when an export or version was written."""
    normalized = copy.deepcopy(data)
    for field_name in field_names:
        normalized.setdefault(field_name, model._meta.get_field(field_name).get_default())
    return normalized


def timer_data_with_defaults(data):
    return data_with_added_fields(data, TimerOverlay, TIMER_ADDED_FIELDS)


def spotify_data_with_defaults(data):
    return data_with_added_fields(data, SpotifyOverlay, SPOTIFY_ADDED_FIELDS)


SCORE_FIELDS = (
    "name",
    "layout_mode",
    "canvas_width",
    "canvas_height",
    "background_color",
    "background_opacity",
    "border_color",
    "border_width",
    "corner_radius",
    "allow_negative_scores",
    "elements",
    "font_family",
)

SCORE_PARTICIPANT_FIELDS = (
    "public_id",
    "name",
    "score",
    "accent_color",
)

TWITCH_GOAL_FIELDS = (
    "name",
    "title",
    "goal_type",
    "subscription_metric",
    "progress_mode",
    "target_value",
    "layout_mode",
    "canvas_width",
    "canvas_height",
    "background_color",
    "background_opacity",
    "text_color",
    "accent_color",
    "secondary_color",
    "track_color",
    "border_color",
    "border_width",
    "corner_radius",
    "use_gradient",
    "shadow_enabled",
    "number_prefix",
    "number_suffix",
    "elements",
    "animation_type",
    "animation_duration",
    "animation_intensity",
    "animation_primary_color",
    "animation_secondary_color",
    "sound_type",
    "sound_volume",
    "font_family",
)


SCENE_FIELDS = (
    "name",
    "starting_headline",
    "starting_message",
    "starting_countdown_minutes",
    "brb_headline",
    "brb_message",
    "brb_countdown_minutes",
    "ending_headline",
    "ending_message",
    "design_template",
    "background_color",
    "background_opacity",
    "text_color",
    "accent_color",
    "border_color",
    "border_width",
    "corner_radius",
    "headline_text_size",
    "message_text_size",
    "shadow_enabled",
    "font_family",
)


CHAT_FIELDS = (
    "name",
    "channel",
    "max_messages",
    "message_lifetime_seconds",
    "show_badges",
    "show_events",
    "hide_commands",
    "hidden_users",
    "enable_7tv",
    "enable_bttv",
    "enable_ffz",
    "design_template",
    "message_layout",
    "message_direction",
    "animation",
    "background_color",
    "background_opacity",
    "text_color",
    "accent_color",
    "use_twitch_name_colors",
    "name_color",
    "border_color",
    "border_width",
    "corner_radius",
    "font_size",
    "emote_size",
    "message_gap",
    "shadow_enabled",
    "font_family",
)


RECENT_EVENTS_FIELDS = (
    "name",
    "show_follow",
    "show_subscription",
    "show_gift",
    "show_cheer",
    "show_raid",
    "follow_label",
    "subscription_label",
    "gift_label",
    "cheer_label",
    "raid_label",
    "show_icons",
    "layout",
    "design_template",
    "background_color",
    "background_opacity",
    "text_color",
    "accent_color",
    "border_color",
    "border_width",
    "corner_radius",
    "font_size",
    "shadow_enabled",
    "font_family",
)

# Without the chat commands: they point at overlays of this account.
CHAT_GAME_FIELDS = (
    "name",
    "channel",
    "mode",
    "title",
    "join_command",
    "draw_command",
    "reset_command",
    "max_entries",
    "spin_seconds",
    "remove_winner",
    "design_template",
    "background_color",
    "background_opacity",
    "text_color",
    "accent_color",
    "border_color",
    "border_width",
    "corner_radius",
    "font_size",
    "shadow_enabled",
    "font_family",
)

TWITCH_ALERT_FIELDS = (
    "name",
    "show_follows",
    "show_subscriptions",
    "show_gifts",
    "show_cheers",
    "show_raids",
    "minimum_bits",
    "minimum_raid_viewers",
    "show_user_message",
    "alert_duration_seconds",
    "follow_text",
    "subscription_text",
    "gift_text",
    "cheer_text",
    "raid_text",
    "design_template",
    "animation",
    "sound_type",
    "sound_volume",
    "background_color",
    "background_opacity",
    "text_color",
    "accent_color",
    "border_color",
    "border_width",
    "corner_radius",
    "font_size",
    "shadow_enabled",
    "font_family",
)


class OverlayTransferError(ValueError):
    """Safe, user-facing error for invalid import files."""


def _model_fields(instance, field_names):
    return {field_name: copy.deepcopy(getattr(instance, field_name)) for field_name in field_names}


def spotify_export_payload(overlay):
    return {
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "type": SPOTIFY_TYPE,
        "overlay": _model_fields(overlay, SPOTIFY_FIELDS),
    }


def winchallenge_export_payload(challenge):
    return {
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "type": WINCHALLENGE_TYPE,
        "overlay": _model_fields(challenge, WINCHALLENGE_FIELDS),
        "games": [_model_fields(game, GAME_FIELDS) for game in challenge.ordered_games],
    }


def timer_export_payload(timer):
    return {
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "type": TIMER_TYPE,
        "overlay": _model_fields(timer, TIMER_FIELDS),
    }


def score_export_payload(overlay):
    return {
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "type": SCORE_TYPE,
        "overlay": _model_fields(overlay, SCORE_FIELDS),
        "participants": [
            {
                **_model_fields(participant, SCORE_PARTICIPANT_FIELDS),
                "public_id": str(participant.public_id),
            }
            for participant in overlay.ordered_participants
        ],
    }


def twitch_goal_export_payload(overlay):
    return {
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "type": TWITCH_GOAL_TYPE,
        "overlay": _model_fields(overlay, TWITCH_GOAL_FIELDS),
    }


def scene_export_payload(scene):
    return {
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "type": SCENE_TYPE,
        "overlay": _model_fields(scene, SCENE_FIELDS),
    }


def chat_export_payload(chat):
    return {
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "type": CHAT_TYPE,
        "overlay": _model_fields(chat, CHAT_FIELDS),
    }


def twitch_alert_export_payload(overlay):
    return {
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "type": TWITCH_ALERT_TYPE,
        "overlay": _model_fields(overlay, TWITCH_ALERT_FIELDS),
    }


def recent_events_export_payload(overlay):
    return {
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "type": RECENT_EVENTS_TYPE,
        "overlay": _model_fields(overlay, RECENT_EVENTS_FIELDS),
    }


def chat_game_export_payload(overlay):
    return {
        "format": FORMAT_NAME,
        "version": FORMAT_VERSION,
        "type": CHAT_GAME_TYPE,
        "overlay": _model_fields(overlay, CHAT_GAME_FIELDS),
    }


def export_payload(overlay):
    if isinstance(overlay, SpotifyOverlay):
        return spotify_export_payload(overlay)

    if isinstance(overlay, WinChallenge):
        return winchallenge_export_payload(overlay)

    if isinstance(overlay, TimerOverlay):
        return timer_export_payload(overlay)

    if isinstance(overlay, ScoreOverlay):
        return score_export_payload(overlay)

    if isinstance(overlay, TwitchGoalOverlay):
        return twitch_goal_export_payload(overlay)

    if isinstance(overlay, SceneOverlay):
        return scene_export_payload(overlay)

    if isinstance(overlay, ChatOverlay):
        return chat_export_payload(overlay)

    if isinstance(overlay, TwitchAlertOverlay):
        return twitch_alert_export_payload(overlay)

    if isinstance(overlay, RecentEventsOverlay):
        return recent_events_export_payload(overlay)

    if isinstance(overlay, ChatGameOverlay):
        return chat_game_export_payload(overlay)

    raise TypeError("Unsupported overlay model")


def load_payload(uploaded_file):
    raw_content = uploaded_file.read(MAX_IMPORT_BYTES + 1)

    if len(raw_content) > MAX_IMPORT_BYTES:
        raise OverlayTransferError(_("The import file is too large."))

    try:
        payload = json.loads(raw_content.decode("utf-8-sig"))
    # RecursionError: deeply nested JSON fits easily within MAX_IMPORT_BYTES.
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise OverlayTransferError(_("The selected file is not valid JSON.")) from error

    if not isinstance(payload, dict):
        raise OverlayTransferError(_("The import file has an invalid structure."))

    return payload


def _require_exact_keys(data, expected_keys):
    if not isinstance(data, dict) or set(data) != set(expected_keys):
        raise OverlayTransferError(_("The import file has an invalid structure."))


def _overlay_data_with_defaults(data):
    if not isinstance(data, dict):
        raise OverlayTransferError(_("The import file has an invalid structure."))
    normalized = copy.deepcopy(data)
    normalized.setdefault("font_family", OverlayBrandingMixin.FONT_SYSTEM)
    return normalized


def _legacy_duel_score_elements(participants_data):
    participant_keys = [
        str(participant_data["public_id"]) for participant_data in participants_data[:2]
    ]
    elements = []
    positions = (
        {
            "image_x": 34,
            "name_x": 142,
            "score_x": 302,
            "align": "left",
            "accent": "#38bdf8",
        },
        {
            "image_x": 806,
            "name_x": 560,
            "score_x": 458,
            "align": "right",
            "accent": "#fb7185",
        },
    )
    for index, participant_key in enumerate(participant_keys):
        position = positions[index]
        prefix = f"participant-{index + 1}"
        elements.extend(
            [
                {
                    "id": f"{prefix}-image",
                    "type": "participant_image",
                    "participant_id": participant_key,
                    "x": position["image_x"],
                    "y": 50,
                    "width": 120,
                    "height": 120,
                    "font_size": 38,
                    "color": "#ffffff",
                    "background_color": position["accent"],
                    "border_radius": 24,
                    "text_align": "center",
                },
                {
                    "id": f"{prefix}-name",
                    "type": "participant_name",
                    "participant_id": participant_key,
                    "x": position["name_x"],
                    "y": 62,
                    "width": 240,
                    "height": 40,
                    "font_size": 28,
                    "color": "#ffffff",
                    "background_color": "#111827",
                    "border_radius": 10,
                    "text_align": position["align"],
                },
                {
                    "id": f"{prefix}-score",
                    "type": "participant_score",
                    "participant_id": participant_key,
                    "x": position["score_x"],
                    "y": 103,
                    "width": 140,
                    "height": 78,
                    "font_size": 62,
                    "color": "#ffffff",
                    "background_color": position["accent"],
                    "border_radius": 18,
                    "text_align": "center",
                },
            ]
        )
    return elements


def _score_layout_mode_with_defaults(data, participants_data):
    normalized = _overlay_data_with_defaults(data)
    if "layout_mode" in normalized:
        return normalized

    elements = normalized.get("elements")
    try:
        if len(participants_data) == 2 and elements in (
            score_elements_for_layout(participants_data, ScoreOverlay.LAYOUT_BROADCAST_DUEL),
            _legacy_duel_score_elements(participants_data),
        ):
            normalized["layout_mode"] = ScoreOverlay.LAYOUT_BROADCAST_DUEL
        elif elements == score_elements_for_layout(
            participants_data, ScoreOverlay.LAYOUT_BROADCAST_LIST
        ):
            normalized["layout_mode"] = ScoreOverlay.LAYOUT_BROADCAST_LIST
        else:
            normalized["layout_mode"] = ScoreOverlay.LAYOUT_CUSTOM
    except (KeyError, TypeError):
        normalized["layout_mode"] = ScoreOverlay.LAYOUT_CUSTOM
    return normalized


def _validate_envelope(payload):
    overlay_type = payload.get("type")
    expected_root_keys = {"format", "version", "type", "overlay"}

    if overlay_type == WINCHALLENGE_TYPE:
        expected_root_keys.add("games")
    elif overlay_type == SCORE_TYPE:
        expected_root_keys.add("participants")

    _require_exact_keys(payload, expected_root_keys)

    if payload["format"] != FORMAT_NAME:
        raise OverlayTransferError(_("This is not a Nexora overlay export."))

    if payload["version"] != FORMAT_VERSION:
        raise OverlayTransferError(_("This overlay export version is not supported."))

    # A tuple, not a set: the type comes from the file and may be an unhashable list.
    if overlay_type not in (
        SPOTIFY_TYPE,
        TIMER_TYPE,
        WINCHALLENGE_TYPE,
        SCORE_TYPE,
        TWITCH_GOAL_TYPE,
        SCENE_TYPE,
        CHAT_TYPE,
        TWITCH_ALERT_TYPE,
        RECENT_EVENTS_TYPE,
        CHAT_GAME_TYPE,
    ):
        raise OverlayTransferError(_("The overlay type is not supported."))

    return overlay_type


def _import_spotify(payload, owner):
    overlay_data = spotify_data_with_defaults(_overlay_data_with_defaults(payload["overlay"]))
    _require_exact_keys(overlay_data, SPOTIFY_FIELDS)
    form_data = copy.deepcopy(overlay_data)
    form_data["elements"] = json.dumps(
        form_data["elements"],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    form = SpotifyOverlayForm(data=form_data, asset_owner=owner)

    if not form.is_valid():
        raise OverlayTransferError(_("The Spotify overlay data is invalid."))

    overlay = form.save(commit=False)
    overlay.owner = owner
    overlay.connection, _created = SpotifyConnection.objects.get_or_create(owner=owner)
    overlay.save()
    return overlay


def _validated_game(game_data, challenge, sort_order):
    _require_exact_keys(game_data, GAME_FIELDS)
    game = WinChallengeGame(
        challenge=challenge,
        sort_order=sort_order,
        **game_data,
    )

    try:
        game.full_clean(exclude=("challenge",))
    except ValidationError as error:
        raise OverlayTransferError(_("The Win Challenge game data is invalid.")) from error

    return game


def _import_timer(payload, owner):
    overlay_data = timer_data_with_defaults(_overlay_data_with_defaults(payload["overlay"]))
    _require_exact_keys(overlay_data, TIMER_FIELDS)
    form_data = copy.deepcopy(overlay_data)
    duration_seconds = form_data.pop("duration_seconds")

    if not isinstance(duration_seconds, int):
        raise OverlayTransferError(_("The timer overlay data is invalid."))

    hours, remainder = divmod(duration_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    form_data.update(
        {
            "duration_hours": hours,
            "duration_minutes": minutes,
            "duration_seconds_part": seconds,
        }
    )
    form = TimerOverlayForm(data=form_data, asset_owner=owner)

    if not form.is_valid():
        raise OverlayTransferError(_("The timer overlay data is invalid."))

    timer = form.save(commit=False)
    timer.owner = owner
    timer.save()
    return timer


def _validated_score_participant(participant_data, overlay, sort_order):
    _require_exact_keys(participant_data, SCORE_PARTICIPANT_FIELDS)
    participant = ScoreParticipant(
        overlay=overlay,
        sort_order=sort_order,
        **participant_data,
    )

    try:
        participant.full_clean(exclude=("overlay",))
    except ValidationError as error:
        raise OverlayTransferError(_("The score participant data is invalid.")) from error

    return participant


def _import_score(payload, owner):
    participants_data = copy.deepcopy(payload["participants"])
    if (
        not isinstance(participants_data, list)
        or not ScoreOverlay.MIN_PARTICIPANTS
        <= len(participants_data)
        <= ScoreOverlay.MAX_PARTICIPANTS
    ):
        raise OverlayTransferError(_("The score participant list is invalid."))
    for participant_data in participants_data:
        _require_exact_keys(participant_data, SCORE_PARTICIPANT_FIELDS)
    if len({str(data["public_id"]) for data in participants_data}) != len(participants_data):
        raise OverlayTransferError(_("The score participant list is invalid."))

    overlay_data = _score_layout_mode_with_defaults(payload["overlay"], participants_data)
    _require_exact_keys(overlay_data, SCORE_FIELDS)
    elements = overlay_data["elements"]
    if not isinstance(elements, list) or not all(isinstance(item, dict) for item in elements):
        raise OverlayTransferError(_("The score overlay data is invalid."))

    participant_id_map = {
        str(participant_data["public_id"]): str(uuid.uuid4())
        for participant_data in participants_data
    }
    for participant_data in participants_data:
        participant_data["public_id"] = participant_id_map[str(participant_data["public_id"])]

    form_data = copy.deepcopy(overlay_data)
    for element in form_data["elements"]:
        participant_id = str(element.get("participant_id", ""))
        if participant_id in participant_id_map:
            element["participant_id"] = participant_id_map[participant_id]
    form_data["elements"] = json.dumps(
        form_data["elements"],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    form = ScoreOverlayForm(data=form_data, asset_owner=owner)

    if not form.is_valid():
        raise OverlayTransferError(_("The score overlay data is invalid."))

    overlay = form.save(commit=False)
    overlay.owner = owner
    overlay.save()
    participants = [
        _validated_score_participant(participant_data, overlay, sort_order)
        for sort_order, participant_data in enumerate(participants_data)
    ]
    ScoreParticipant.objects.bulk_create(participants)
    return overlay


def _import_twitch_goal(payload, owner):
    overlay_data = _overlay_data_with_defaults(payload["overlay"])
    _require_exact_keys(overlay_data, TWITCH_GOAL_FIELDS)
    form_data = copy.deepcopy(overlay_data)
    form_data["elements"] = json.dumps(
        form_data["elements"],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    form = TwitchGoalOverlayForm(data=form_data, asset_owner=owner)
    if not form.is_valid():
        raise OverlayTransferError(_("The Twitch goal overlay data is invalid."))
    overlay = form.save(commit=False)
    overlay.owner = owner
    overlay.connection, _created = TwitchConnection.objects.get_or_create(owner=owner)
    overlay.campaign_baseline = None
    overlay.last_observed_progress = None
    overlay.celebration_sequence = 0
    overlay.celebrated_revision = 0
    overlay.save()
    return overlay


def _import_scene(payload, owner):
    overlay_data = _overlay_data_with_defaults(payload["overlay"])
    _require_exact_keys(overlay_data, SCENE_FIELDS)
    form = SceneOverlayForm(data=overlay_data, asset_owner=owner)
    if not form.is_valid():
        raise OverlayTransferError(_("The scene overlay data is invalid."))
    scene = form.save(commit=False)
    scene.owner = owner
    scene.save()
    return scene


def _import_chat(payload, owner):
    overlay_data = _overlay_data_with_defaults(payload["overlay"])
    _require_exact_keys(overlay_data, CHAT_FIELDS)
    form = ChatOverlayForm(data=overlay_data, asset_owner=owner)
    if not form.is_valid():
        raise OverlayTransferError(_("The chat overlay data is invalid."))
    chat = form.save(commit=False)
    chat.owner = owner
    chat.save()
    return chat


def _import_twitch_alert(payload, owner):
    overlay_data = _overlay_data_with_defaults(payload["overlay"])
    _require_exact_keys(overlay_data, TWITCH_ALERT_FIELDS)
    form = TwitchAlertOverlayForm(data=overlay_data, asset_owner=owner)
    if not form.is_valid():
        raise OverlayTransferError(_("The Twitch alert overlay data is invalid."))
    overlay = form.save(commit=False)
    overlay.owner = owner
    overlay.save()
    return overlay


def _import_recent_events(payload, owner):
    overlay_data = _overlay_data_with_defaults(payload["overlay"])
    _require_exact_keys(overlay_data, RECENT_EVENTS_FIELDS)
    form = RecentEventsOverlayForm(data=overlay_data, asset_owner=owner)
    if not form.is_valid():
        raise OverlayTransferError(_("The latest events overlay data is invalid."))
    overlay = form.save(commit=False)
    overlay.owner = owner
    overlay.save()
    return overlay


def _import_chat_game(payload, owner):
    overlay_data = _overlay_data_with_defaults(payload["overlay"])
    _require_exact_keys(overlay_data, CHAT_GAME_FIELDS)
    form = ChatGameOverlayForm(data=overlay_data, asset_owner=owner)
    if not form.is_valid():
        raise OverlayTransferError(_("The chat game overlay data is invalid."))
    overlay = form.save(commit=False)
    overlay.owner = owner
    overlay.save()
    return overlay


def _import_winchallenge(payload, owner):
    overlay_data = winchallenge_data_with_defaults(_overlay_data_with_defaults(payload["overlay"]))
    games_data = payload["games"]
    _require_exact_keys(overlay_data, WINCHALLENGE_FIELDS)

    if not isinstance(games_data, list) or len(games_data) > WinChallenge.MAX_GAMES:
        raise OverlayTransferError(_("The Win Challenge game list is invalid."))

    challenge = WinChallenge(owner=owner, **overlay_data)

    try:
        challenge.full_clean()
    except ValidationError as error:
        raise OverlayTransferError(_("The Win Challenge overlay data is invalid.")) from error

    challenge.save()
    games = [
        _validated_game(game_data, challenge, sort_order)
        for sort_order, game_data in enumerate(games_data)
    ]
    WinChallengeGame.objects.bulk_create(games)
    return challenge


@transaction.atomic
def import_payload(payload, owner):
    overlay_type = _validate_envelope(payload)

    if overlay_type == SPOTIFY_TYPE:
        return _import_spotify(payload, owner)

    if overlay_type == TIMER_TYPE:
        return _import_timer(payload, owner)

    if overlay_type == SCORE_TYPE:
        return _import_score(payload, owner)

    if overlay_type == TWITCH_GOAL_TYPE:
        return _import_twitch_goal(payload, owner)

    if overlay_type == SCENE_TYPE:
        return _import_scene(payload, owner)

    if overlay_type == CHAT_TYPE:
        return _import_chat(payload, owner)

    if overlay_type == TWITCH_ALERT_TYPE:
        return _import_twitch_alert(payload, owner)

    if overlay_type == RECENT_EVENTS_TYPE:
        return _import_recent_events(payload, owner)

    if overlay_type == CHAT_GAME_TYPE:
        return _import_chat_game(payload, owner)

    return _import_winchallenge(payload, owner)


def _copy_label(value, suffix, maximum_length=120):
    value = str(value).strip()
    suffix = f" ({suffix})"
    return f"{value[: maximum_length - len(suffix)]}{suffix}"


def duplicate_overlay(overlay, owner, copy_suffix):
    payload = export_payload(overlay)

    if isinstance(overlay, SpotifyOverlay):
        payload["overlay"]["name"] = _copy_label(
            overlay.display_name,
            copy_suffix,
        )
    elif isinstance(overlay, WinChallenge):
        payload["overlay"]["title"] = _copy_label(
            overlay.display_title,
            copy_suffix,
        )
    else:
        payload["overlay"]["name"] = _copy_label(
            overlay.display_name,
            copy_suffix,
        )

    duplicate = import_payload(payload, owner)
    branding_fields = ("font_asset", "logo_asset", "background_asset")
    if isinstance(overlay, TwitchAlertOverlay):
        branding_fields += TwitchAlertOverlay.MEDIA_ASSET_FIELDS
    for field_name in branding_fields:
        asset = getattr(overlay, field_name, None)
        if asset and asset.owner_id == owner.pk:
            setattr(duplicate, field_name, asset)
    duplicate.save(update_fields=[*branding_fields, "updated_at"])
    return duplicate
