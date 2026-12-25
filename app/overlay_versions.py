import copy
import hashlib
import json

from django.core.exceptions import ValidationError
from django.db import transaction

from app import overlay_transfer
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
    OverlayAsset,
    OverlayVersion,
    RecentEventsOverlay,
    SceneOverlay,
    ScoreOverlay,
    ScoreParticipant,
    SpotifyOverlay,
    TimerOverlay,
    TwitchAlertOverlay,
    TwitchGoalOverlay,
    WinChallenge,
    WinChallengeGame,
)

MAX_VERSIONS_PER_OVERLAY = 30
BRANDING_FIELDS = ("font_asset", "logo_asset", "background_asset")


class OverlayVersionError(ValueError):
    pass


def overlay_type_for(overlay):
    if isinstance(overlay, SpotifyOverlay):
        return overlay_transfer.SPOTIFY_TYPE
    if isinstance(overlay, TimerOverlay):
        return overlay_transfer.TIMER_TYPE
    if isinstance(overlay, ScoreOverlay):
        return overlay_transfer.SCORE_TYPE
    if isinstance(overlay, WinChallenge):
        return overlay_transfer.WINCHALLENGE_TYPE
    if isinstance(overlay, TwitchGoalOverlay):
        return overlay_transfer.TWITCH_GOAL_TYPE
    if isinstance(overlay, SceneOverlay):
        return overlay_transfer.SCENE_TYPE
    if isinstance(overlay, ChatOverlay):
        return overlay_transfer.CHAT_TYPE
    if isinstance(overlay, TwitchAlertOverlay):
        return overlay_transfer.TWITCH_ALERT_TYPE
    if isinstance(overlay, RecentEventsOverlay):
        return overlay_transfer.RECENT_EVENTS_TYPE
    if isinstance(overlay, ChatGameOverlay):
        return overlay_transfer.CHAT_GAME_TYPE
    raise TypeError("Unsupported overlay model")


def _asset_fields(overlay):
    if isinstance(overlay, TwitchAlertOverlay):
        return BRANDING_FIELDS + TwitchAlertOverlay.MEDIA_ASSET_FIELDS
    return BRANDING_FIELDS


def _snapshot(overlay):
    snapshot = {
        "payload": overlay_transfer.export_payload(overlay),
        "assets": {field: getattr(overlay, f"{field}_id") for field in _asset_fields(overlay)},
    }
    if isinstance(overlay, WinChallenge):
        # Exports carry no ids; a restore needs them to find each game's current wins.
        snapshot["game_ids"] = [game.pk for game in overlay.ordered_games]
    return snapshot


def _fingerprint(snapshot):
    """Hash the state without live scores, so counting points never fills the history."""
    payload = dict(snapshot["payload"])
    for list_name, live_field in (("games", "wins"), ("participants", "score")):
        if list_name in payload:
            payload[list_name] = [
                {key: value for key, value in item.items() if key != live_field}
                for item in payload[list_name]
            ]
    canonical = json.dumps(
        {"payload": payload, "assets": snapshot["assets"]},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def versions_for(overlay):
    if not overlay.pk or not overlay.owner_id:
        return OverlayVersion.objects.none()
    return OverlayVersion.objects.filter(
        owner_id=overlay.owner_id,
        overlay_type=overlay_type_for(overlay),
        overlay_id=overlay.pk,
    )


def editor_version_context(overlay):
    versions = versions_for(overlay)
    if overlay.pk and overlay.owner_id and not versions.exists():
        record_version(overlay, OverlayVersion.REASON_CREATED)
        versions = versions_for(overlay)
    return {
        "overlay_versions": list(versions[:MAX_VERSIONS_PER_OVERLAY]),
        "version_overlay_type": overlay_type_for(overlay),
    }


@transaction.atomic
def record_version(overlay, reason=OverlayVersion.REASON_AUTOSAVE):
    if not overlay.pk or not overlay.owner_id:
        return None, False

    overlay_type = overlay_type_for(overlay)
    snapshot = _snapshot(overlay)
    fingerprint = _fingerprint(snapshot)
    versions = OverlayVersion.objects.filter(
        owner_id=overlay.owner_id,
        overlay_type=overlay_type,
        overlay_id=overlay.pk,
    )
    latest = versions.first()

    if latest and latest.fingerprint == fingerprint:
        return latest, False

    version = OverlayVersion.objects.create(
        owner_id=overlay.owner_id,
        overlay_type=overlay_type,
        overlay_id=overlay.pk,
        snapshot=snapshot,
        fingerprint=fingerprint,
        reason=reason,
    )
    stale_ids = list(
        versions.order_by("-created_at", "-pk").values_list("pk", flat=True)[
            MAX_VERSIONS_PER_OVERLAY:
        ]
    )
    if stale_ids:
        OverlayVersion.objects.filter(pk__in=stale_ids).delete()
    return version, True


def delete_versions(overlay):
    versions_for(overlay).delete()


def _asset_id(owner, assets, field_name, kind):
    asset_id = assets.get(field_name)
    if not asset_id:
        return ""
    return (
        OverlayAsset.objects.filter(owner=owner, kind=kind, pk=asset_id)
        .values_list("pk", flat=True)
        .first()
        or ""
    )


def _branding_data(owner, assets):
    return {
        "font_asset": _asset_id(owner, assets, "font_asset", OverlayAsset.KIND_FONT),
        "logo_asset": _asset_id(owner, assets, "logo_asset", OverlayAsset.KIND_IMAGE),
        "background_asset": _asset_id(
            owner,
            assets,
            "background_asset",
            OverlayAsset.KIND_IMAGE,
        ),
    }


def _restore_spotify(overlay, payload, assets):
    form_data = overlay_transfer.spotify_data_with_defaults(payload["overlay"])
    form_data.setdefault("font_family", overlay.FONT_SYSTEM)
    form_data["elements"] = json.dumps(
        form_data["elements"],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    form_data.update(_branding_data(overlay.owner, assets))
    form = SpotifyOverlayForm(
        data=form_data,
        instance=overlay,
        asset_owner=overlay.owner,
    )
    if not form.is_valid():
        raise OverlayVersionError("Invalid Spotify version")
    return form.save()


def _restore_timer(overlay, payload, assets):
    form_data = overlay_transfer.timer_data_with_defaults(payload["overlay"])
    form_data.setdefault("font_family", overlay.FONT_SYSTEM)
    duration_seconds = form_data.pop("duration_seconds")
    hours, remainder = divmod(duration_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    form_data.update(
        {
            "duration_hours": hours,
            "duration_minutes": minutes,
            "duration_seconds_part": seconds,
            **_branding_data(overlay.owner, assets),
        }
    )
    form = TimerOverlayForm(
        data=form_data,
        instance=overlay,
        asset_owner=overlay.owner,
    )
    if not form.is_valid():
        raise OverlayVersionError("Invalid timer version")
    return form.save()


def _restore_winchallenge(overlay, payload, assets, game_ids):
    overlay_data = overlay_transfer.winchallenge_data_with_defaults(payload["overlay"])
    overlay_data.setdefault("font_family", overlay.FONT_SYSTEM)
    games_data = payload["games"]
    if not isinstance(games_data, list) or len(games_data) > WinChallenge.MAX_GAMES:
        raise OverlayVersionError("Invalid Win Challenge version")

    asset_data = _branding_data(overlay.owner, assets)
    candidate = WinChallenge(
        owner=overlay.owner,
        **overlay_data,
        **{f"{field_name}_id": asset_id or None for field_name, asset_id in asset_data.items()},
    )
    try:
        candidate.full_clean()
    except ValidationError as error:
        raise OverlayVersionError("Invalid Win Challenge version") from error

    for field_name in overlay_transfer.WINCHALLENGE_FIELDS:
        setattr(overlay, field_name, copy.deepcopy(overlay_data[field_name]))
    for field_name, asset_id in asset_data.items():
        setattr(overlay, f"{field_name}_id", asset_id or None)
    overlay.save(
        update_fields=[
            *overlay_transfer.WINCHALLENGE_FIELDS,
            *BRANDING_FIELDS,
            "updated_at",
        ]
    )

    # Games that still exist keep their id and current wins. Older snapshots have no ids and
    # are matched by name; deleted games come back with the wins from the snapshot.
    current_games = {game.pk: game for game in WinChallengeGame.objects.filter(challenge=overlay)}
    restored_games = []
    for sort_order, game_data in enumerate(games_data):
        game = WinChallengeGame(
            challenge=overlay,
            sort_order=sort_order,
            **game_data,
        )
        if game_ids is None:
            game_id = next((pk for pk, g in current_games.items() if g.name == game.name), None)
        else:
            game_id = game_ids[sort_order]
        # Revived games get their old id back, so restoring again still finds their wins.
        game.pk = game_id
        current_game = current_games.pop(game_id, None)
        if current_game:
            game.wins = current_game.wins
        try:
            game.full_clean(exclude=("id", "challenge"), validate_unique=False)
        except ValidationError as error:
            raise OverlayVersionError("Invalid Win Challenge version") from error
        restored_games.append(game)

    overlay.games.all().delete()
    WinChallengeGame.objects.bulk_create(restored_games)
    return overlay


def _restore_score(overlay, payload, assets):
    participants_data = payload["participants"]
    if (
        not isinstance(participants_data, list)
        or not ScoreOverlay.MIN_PARTICIPANTS
        <= len(participants_data)
        <= ScoreOverlay.MAX_PARTICIPANTS
    ):
        raise OverlayVersionError("Invalid Score HUD version")

    overlay_data = overlay_transfer._score_layout_mode_with_defaults(
        payload["overlay"],
        participants_data,
    )
    form_data = copy.deepcopy(overlay_data)
    form_data["elements"] = json.dumps(
        form_data["elements"],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    form_data.update(_branding_data(overlay.owner, assets))
    form = ScoreOverlayForm(
        data=form_data,
        instance=overlay,
        asset_owner=overlay.owner,
    )
    if not form.is_valid():
        raise OverlayVersionError("Invalid Score HUD version")
    restored = form.save()
    current_scores = {
        str(public_id): score
        for public_id, score in restored.participants.values_list("public_id", "score")
    }
    # Delete first: the snapshot reuses the participants' unique public_id values, so
    # full_clean() would reject them while the old rows exist. restore_version() is
    # atomic, so a validation error below still rolls the deletion back.
    restored.participants.all().delete()

    participants = []
    for sort_order, participant_data in enumerate(participants_data):
        participant = ScoreParticipant(
            overlay=restored,
            sort_order=sort_order,
            **participant_data,
        )
        participant.score = current_scores.get(str(participant.public_id), participant.score)
        try:
            participant.full_clean(exclude=("overlay",))
        except ValidationError as error:
            raise OverlayVersionError("Invalid Score HUD version") from error
        participants.append(participant)

    ScoreParticipant.objects.bulk_create(participants)
    return restored


def _restore_twitch_goal(overlay, payload, assets):
    form_data = copy.deepcopy(payload["overlay"])
    form_data.setdefault("font_family", overlay.FONT_SYSTEM)
    form_data["elements"] = json.dumps(
        form_data["elements"],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    form_data.update(_branding_data(overlay.owner, assets))
    form = TwitchGoalOverlayForm(
        data=form_data,
        instance=overlay,
        asset_owner=overlay.owner,
    )
    if not form.is_valid():
        raise OverlayVersionError("Invalid Twitch goal version")
    return form.save()


def _restore_scene(overlay, payload, assets):
    form_data = copy.deepcopy(payload["overlay"])
    form_data.setdefault("font_family", overlay.FONT_SYSTEM)
    form_data.update(_branding_data(overlay.owner, assets))
    form = SceneOverlayForm(
        data=form_data,
        instance=overlay,
        asset_owner=overlay.owner,
    )
    if not form.is_valid():
        raise OverlayVersionError("Invalid scene version")
    return form.save()


def _restore_chat(overlay, payload, assets):
    form_data = copy.deepcopy(payload["overlay"])
    form_data.setdefault("font_family", overlay.FONT_SYSTEM)
    form_data.update(_branding_data(overlay.owner, assets))
    form = ChatOverlayForm(
        data=form_data,
        instance=overlay,
        asset_owner=overlay.owner,
    )
    if not form.is_valid():
        raise OverlayVersionError("Invalid chat version")
    return form.save()


def _restore_twitch_alert(overlay, payload, assets):
    form_data = copy.deepcopy(payload["overlay"])
    form_data.setdefault("font_family", overlay.FONT_SYSTEM)
    form_data.update(_branding_data(overlay.owner, assets))
    for field in TwitchAlertOverlay.MEDIA_ASSET_FIELDS:
        kind = OverlayAsset.KIND_AUDIO if "_sound_" in field else OverlayAsset.KIND_IMAGE
        form_data[field] = _asset_id(overlay.owner, assets, field, kind)
    form = TwitchAlertOverlayForm(
        data=form_data,
        instance=overlay,
        asset_owner=overlay.owner,
    )
    if not form.is_valid():
        raise OverlayVersionError("Invalid Twitch alert version")
    return form.save()


def _restore_recent_events(overlay, payload, assets):
    form_data = copy.deepcopy(payload["overlay"])
    form_data.setdefault("font_family", overlay.FONT_SYSTEM)
    form_data.update(_branding_data(overlay.owner, assets))
    form = RecentEventsOverlayForm(
        data=form_data,
        instance=overlay,
        asset_owner=overlay.owner,
    )
    if not form.is_valid():
        raise OverlayVersionError("Invalid latest events version")
    return form.save()


def _restore_chat_game(overlay, payload, assets):
    form_data = copy.deepcopy(payload["overlay"])
    form_data.setdefault("font_family", overlay.FONT_SYSTEM)
    form_data.update(_branding_data(overlay.owner, assets))
    form = ChatGameOverlayForm(
        data=form_data,
        instance=overlay,
        asset_owner=overlay.owner,
    )
    if not form.is_valid():
        raise OverlayVersionError("Invalid chat game version")
    return form.save()


@transaction.atomic
def restore_version(overlay, version):
    overlay_type = overlay_type_for(overlay)
    if (
        version.owner_id != overlay.owner_id
        or version.overlay_type != overlay_type
        or version.overlay_id != overlay.pk
    ):
        raise OverlayVersionError("Version does not belong to this overlay")

    record_version(overlay, OverlayVersion.REASON_AUTOSAVE)
    snapshot = version.snapshot
    payload = snapshot.get("payload", {})
    assets = snapshot.get("assets", {})

    if payload.get("type") != overlay_type:
        raise OverlayVersionError("Version type does not match overlay")

    if isinstance(overlay, SpotifyOverlay):
        restored = _restore_spotify(overlay, payload, assets)
    elif isinstance(overlay, TimerOverlay):
        restored = _restore_timer(overlay, payload, assets)
    elif isinstance(overlay, WinChallenge):
        restored = _restore_winchallenge(overlay, payload, assets, snapshot.get("game_ids"))
    elif isinstance(overlay, TwitchGoalOverlay):
        restored = _restore_twitch_goal(overlay, payload, assets)
    elif isinstance(overlay, SceneOverlay):
        restored = _restore_scene(overlay, payload, assets)
    elif isinstance(overlay, ChatOverlay):
        restored = _restore_chat(overlay, payload, assets)
    elif isinstance(overlay, TwitchAlertOverlay):
        restored = _restore_twitch_alert(overlay, payload, assets)
    elif isinstance(overlay, RecentEventsOverlay):
        restored = _restore_recent_events(overlay, payload, assets)
    elif isinstance(overlay, ChatGameOverlay):
        restored = _restore_chat_game(overlay, payload, assets)
    else:
        restored = _restore_score(overlay, payload, assets)

    record_version(restored, OverlayVersion.REASON_RESTORE)
    return restored
