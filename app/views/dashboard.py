import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.http import require_POST

from app import overlay_transfer, overlay_versions
from app.forms import OverlayAssetUploadForm, OverlayImportForm
from app.models import (
    ChatGameOverlay,
    ChatOverlay,
    OverlayVersion,
    RecentEventsOverlay,
    SceneOverlay,
    ScoreOverlay,
    SpotifyOverlay,
    TimerOverlay,
    TwitchAlertOverlay,
    TwitchGoalOverlay,
    WinChallenge,
)
from app.views.pages import safe_next_url


def manageable_spotify_overlays(request):
    return SpotifyOverlay.objects.select_related(
        "connection",
        "font_asset",
        "logo_asset",
        "background_asset",
    ).filter(owner=request.user)


def manageable_winchallenges(request):
    return (
        WinChallenge.objects.select_related(
            "font_asset",
            "logo_asset",
            "background_asset",
        )
        .prefetch_related("games")
        .filter(owner=request.user)
    )


def manageable_score_overlays(request):
    return (
        ScoreOverlay.objects.select_related(
            "font_asset",
            "logo_asset",
            "background_asset",
        )
        .prefetch_related("participants__image_asset")
        .filter(owner=request.user)
    )


def manageable_timer_overlays(request):
    return TimerOverlay.objects.select_related(
        "font_asset",
        "logo_asset",
        "background_asset",
    ).filter(owner=request.user)


def manageable_scene_overlays(request):
    return SceneOverlay.objects.select_related(
        "font_asset",
        "logo_asset",
        "background_asset",
    ).filter(owner=request.user)


def manageable_chat_overlays(request):
    return ChatOverlay.objects.select_related(
        "font_asset",
        "logo_asset",
        "background_asset",
    ).filter(owner=request.user)


def manageable_twitch_alert_overlays(request):
    return TwitchAlertOverlay.objects.select_related(
        "font_asset",
        "logo_asset",
        "background_asset",
    ).filter(owner=request.user)


def manageable_recent_events_overlays(request):
    return RecentEventsOverlay.objects.select_related(
        "font_asset",
        "logo_asset",
        "background_asset",
    ).filter(owner=request.user)


def manageable_chat_game_overlays(request):
    return ChatGameOverlay.objects.select_related(
        "font_asset",
        "logo_asset",
        "background_asset",
    ).filter(owner=request.user)


def manageable_twitch_goal_overlays(request):
    return TwitchGoalOverlay.objects.select_related(
        "connection",
        "font_asset",
        "logo_asset",
        "background_asset",
    ).filter(owner=request.user)


def overlay_dashboard_context(request, import_form=None):
    spotify_overlays = list(manageable_spotify_overlays(request))
    win_challenges = list(manageable_winchallenges(request))
    score_overlays = list(manageable_score_overlays(request))
    timer_overlays = list(manageable_timer_overlays(request))
    twitch_goal_overlays = list(manageable_twitch_goal_overlays(request))
    scene_overlays = list(manageable_scene_overlays(request))
    chat_overlays = list(manageable_chat_overlays(request))
    twitch_alert_overlays = list(manageable_twitch_alert_overlays(request))
    recent_events_overlays = list(manageable_recent_events_overlays(request))
    chat_game_overlays = list(manageable_chat_game_overlays(request))
    return {
        "spotify_overlays": spotify_overlays,
        "win_challenges": win_challenges,
        "score_overlays": score_overlays,
        "timer_overlays": timer_overlays,
        "twitch_goal_overlays": twitch_goal_overlays,
        "scene_overlays": scene_overlays,
        "chat_overlays": chat_overlays,
        "twitch_alert_overlays": twitch_alert_overlays,
        "recent_events_overlays": recent_events_overlays,
        "chat_game_overlays": chat_game_overlays,
        "spotify_count": len(spotify_overlays),
        "winchallenge_count": len(win_challenges),
        "score_count": len(score_overlays),
        "timer_count": len(timer_overlays),
        "twitch_goal_count": len(twitch_goal_overlays),
        "scene_count": len(scene_overlays),
        "chat_count": len(chat_overlays),
        "twitch_alert_count": len(twitch_alert_overlays),
        "recent_events_count": len(recent_events_overlays),
        "chat_game_count": len(chat_game_overlays),
        "overlay_count": (
            len(spotify_overlays)
            + len(win_challenges)
            + len(score_overlays)
            + len(timer_overlays)
            + len(twitch_goal_overlays)
            + len(scene_overlays)
            + len(chat_overlays)
            + len(twitch_alert_overlays)
            + len(recent_events_overlays)
            + len(chat_game_overlays)
        ),
        "import_form": import_form or OverlayImportForm(),
    }


@login_required
def overlay_dashboard(request):
    return render(
        request,
        "app/overlay_dashboard.html",
        overlay_dashboard_context(request),
    )


@login_required
@require_POST
def overlay_import(request):
    import_form = OverlayImportForm(request.POST, request.FILES)

    if import_form.is_valid():
        try:
            payload = overlay_transfer.load_payload(import_form.cleaned_data["overlay_file"])
            overlay = overlay_transfer.import_payload(payload, request.user)
        except overlay_transfer.OverlayTransferError as error:
            import_form.add_error("overlay_file", str(error))
        else:
            overlay_versions.record_version(overlay, OverlayVersion.REASON_CREATED)
            display_name = (
                overlay.display_title if isinstance(overlay, WinChallenge) else overlay.display_name
            )
            messages.success(
                request,
                _("Overlay imported: %(name)s") % {"name": display_name},
            )
            if isinstance(overlay, SpotifyOverlay):
                section = "spotify-overlays"
            elif isinstance(overlay, WinChallenge):
                section = "winchallenge-overlays"
            elif isinstance(overlay, ScoreOverlay):
                section = "score-overlays"
            elif isinstance(overlay, TwitchGoalOverlay):
                section = "twitch-goal-overlays"
            elif isinstance(overlay, SceneOverlay):
                section = "scene-overlays"
            elif isinstance(overlay, ChatOverlay):
                section = "chat-overlays"
            elif isinstance(overlay, TwitchAlertOverlay):
                section = "twitch-alert-overlays"
            elif isinstance(overlay, RecentEventsOverlay):
                section = "recent-events-overlays"
            elif isinstance(overlay, ChatGameOverlay):
                section = "chat-game-overlays"
            else:
                section = "timer-overlays"
            return redirect(f"{reverse('overlay_dashboard')}#{section}")

    return render(
        request,
        "app/overlay_dashboard.html",
        overlay_dashboard_context(request, import_form),
        status=400,
    )


@login_required
@require_POST
def overlay_asset_upload(request):
    form = OverlayAssetUploadForm(
        request.POST,
        request.FILES,
        owner=request.user,
        prefix="asset",
    )
    redirect_url = safe_next_url(request, fallback="overlay_dashboard")

    if form.is_valid():
        asset = form.save()
        messages.success(
            request,
            _("Asset uploaded: %(name)s") % {"name": asset.name},
        )
    else:
        errors = " ".join(
            str(error) for field_errors in form.errors.values() for error in field_errors
        )
        messages.error(request, errors or _("The asset could not be uploaded."))

    return redirect(redirect_url)


@login_required
@require_POST
def overlay_version_restore(request, overlay_type, pk, version_pk):
    model_and_redirect = {
        overlay_transfer.SPOTIFY_TYPE: (SpotifyOverlay, "spotify_manage"),
        overlay_transfer.TIMER_TYPE: (TimerOverlay, "timer_manage"),
        overlay_transfer.WINCHALLENGE_TYPE: (WinChallenge, "winchallenge_manage"),
        overlay_transfer.SCORE_TYPE: (ScoreOverlay, "score_manage"),
        overlay_transfer.TWITCH_GOAL_TYPE: (TwitchGoalOverlay, "twitch_goal_manage"),
        overlay_transfer.SCENE_TYPE: (SceneOverlay, "scene_manage"),
        overlay_transfer.CHAT_TYPE: (ChatOverlay, "chat_manage"),
        overlay_transfer.TWITCH_ALERT_TYPE: (TwitchAlertOverlay, "twitch_alert_manage"),
        overlay_transfer.RECENT_EVENTS_TYPE: (RecentEventsOverlay, "recent_events_manage"),
        overlay_transfer.CHAT_GAME_TYPE: (ChatGameOverlay, "chat_game_manage"),
    }
    model_config = model_and_redirect.get(overlay_type)
    if model_config is None:
        return redirect("overlay_dashboard")

    model, redirect_name = model_config
    overlay = get_object_or_404(model, owner=request.user, pk=pk)
    version = get_object_or_404(
        OverlayVersion,
        owner=request.user,
        overlay_type=overlay_type,
        overlay_id=overlay.pk,
        pk=version_pk,
    )

    try:
        overlay_versions.restore_version(overlay, version)
    except overlay_versions.OverlayVersionError:
        messages.error(request, _("This overlay version could not be restored."))
    else:
        messages.success(request, _("Overlay version restored."))

    return redirect(redirect_name, pk=overlay.pk)


@login_required
@require_POST
def overlay_renew_control_link(request, overlay_type, pk):
    model_and_redirect = {
        overlay_transfer.TIMER_TYPE: (TimerOverlay, "timer_manage"),
        overlay_transfer.WINCHALLENGE_TYPE: (WinChallenge, "winchallenge_manage"),
        overlay_transfer.SCORE_TYPE: (ScoreOverlay, "score_manage"),
        overlay_transfer.SCENE_TYPE: (SceneOverlay, "scene_manage"),
    }
    model_config = model_and_redirect.get(overlay_type)
    if model_config is None:
        return redirect("overlay_dashboard")

    model, redirect_name = model_config
    overlay = get_object_or_404(model, owner=request.user, pk=pk)
    overlay.control_token = uuid.uuid4()
    overlay.save(update_fields=("control_token",))
    messages.success(
        request,
        _("Stream Deck links renewed. Update your buttons with the new URLs."),
    )
    return redirect(f"{reverse(redirect_name, args=[overlay.pk])}#control-links")
