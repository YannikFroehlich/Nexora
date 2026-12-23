from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST

from app import overlay_presets, overlay_transfer
from app.models import ModeratorAccess, SceneOverlay, TimerOverlay
from app.views.common import no_store
from app.views.scene import SCENE_ACTIONS, run_scene_action
from app.views.score import change_participant_score, reset_scores
from app.views.timer import TIMER_ACTIONS, run_timer_action
from app.views.winchallenge import change_game_wins

CONTROL_TYPES = (
    overlay_transfer.SCORE_TYPE,
    overlay_transfer.TIMER_TYPE,
    overlay_transfer.SCENE_TYPE,
    overlay_transfer.WINCHALLENGE_TYPE,
)


def controllable_overlays(owner):
    """The owner's controllable overlays as (type label, [(key, overlay), ...])."""
    return [
        (label, [(f"{overlay_type}:{overlay.pk}", overlay) for overlay in overlays])
        for overlay_type, label, overlays in overlay_presets.overlays_by_type(owner)
        if overlay_type in CONTROL_TYPES
    ]


@login_required
def moderator_list(request):
    accesses = list(ModeratorAccess.objects.filter(owner=request.user))
    for access in accesses:
        access.url = request.build_absolute_uri(reverse("moderator_control", args=[access.token]))
    return render(
        request,
        "app/moderators/list.html",
        {"accesses": accesses, "overlay_groups": controllable_overlays(request.user)},
    )


@login_required
@require_POST
def moderator_save(request, pk=None):
    access = (
        get_object_or_404(ModeratorAccess, owner=request.user, pk=pk)
        if pk
        else ModeratorAccess(owner=request.user)
    )
    posted = set(request.POST.getlist("targets"))
    access.name = request.POST.get("name", "").strip()[:80]
    access.targets = [
        key
        for _label, overlays in controllable_overlays(request.user)
        for key, _overlay in overlays
        if key in posted
    ]
    if access.name and access.targets:
        access.save()
        messages.success(request, _("Moderator access saved: %(name)s") % {"name": access.name})
    else:
        messages.error(request, _("Enter a name and choose at least one overlay."))
    return redirect("moderator_list")


@login_required
@require_POST
def moderator_delete(request, pk):
    access = get_object_or_404(ModeratorAccess, owner=request.user, pk=pk)
    access.delete()
    messages.success(request, _("Moderator access revoked: %(name)s") % {"name": access.name})
    return redirect("moderator_list")


def shared_overlay(holder, key):
    """The holder's owner's overlay behind a "<type>:<pk>" key, or None once it is deleted."""
    overlay_type, _separator, pk = key.partition(":")
    return (
        overlay_presets.MODEL_BY_TYPE[overlay_type]
        .objects.filter(owner_id=holder.owner_id, pk=pk)
        .first()
    )


def control_panel(key, overlay):
    """What moderators see of one overlay. Never contains the owner's Stream Deck token."""
    overlay_type = key.partition(":")[0]
    plus_minus = [("minus", "−1", False), ("plus", "+1", False)]
    panel = {"key": key, "type": overlay_presets.TYPE_LABELS[overlay_type], "name": str(overlay)}

    if overlay_type == overlay_transfer.SCORE_TYPE:
        panel["rows"] = [
            {
                "target": participant.pk,
                "label": participant.name,
                "value": participant.score,
                "actions": [*plus_minus, ("reset", _("Reset"), False)],
            }
            for participant in overlay.ordered_participants
        ]
        panel["rows"].append(
            {"label": _("All participants"), "actions": [("reset", _("Reset all scores"), False)]}
        )
    elif overlay_type == overlay_transfer.WINCHALLENGE_TYPE:
        panel["rows"] = [
            {
                "target": game.pk,
                "label": game.name,
                "value": f"{game.wins} / {game.target_wins}" if game.target_wins else game.wins,
                "actions": plus_minus,
            }
            for game in overlay.ordered_games
        ]
    elif overlay_type == overlay_transfer.TIMER_TYPE:
        running = overlay.effective_is_running()
        actions = [
            ("toggle", _("Pause") if running else _("Start"), False),
            ("reset", _("Reset"), False),
        ]
        if overlay.mode == TimerOverlay.MODE_COUNTDOWN:
            actions += [
                ("sub1", _("-1 minute"), False),
                ("add1", _("+1 minute"), False),
                ("add5", _("+5 minutes"), False),
            ]
        panel["rows"] = [
            {
                "label": _("Running") if running else _("Paused"),
                "value": overlay.formatted_time(),
                "actions": actions,
            }
        ]
    else:
        panel["rows"] = [
            {
                "label": overlay.get_active_scene_display(),
                "value": overlay.formatted_countdown(),
                "actions": [
                    *(
                        (scene, label, scene == overlay.active_scene)
                        for scene, label in SceneOverlay.SCENE_CHOICES
                    ),
                    ("restart", _("Restart countdown"), False),
                ],
            }
        ]
    return panel


def command_choices(owner):
    """Every control action as grouped form choices with "<type>:<pk>|<action>|<target>" values."""
    choices = []
    for type_label, overlays in controllable_overlays(owner):
        for key, overlay in overlays:
            options = []
            for row in control_panel(key, overlay)["rows"]:
                target = row.get("target", "")
                for action, label, _active in row["actions"]:
                    if action == "toggle":
                        label = _("Start / Pause")
                    options.append(
                        (
                            f"{key}|{action}|{target}",
                            f"{row['label']}: {label}" if target else label,
                        )
                    )
            choices.append((f"{type_label}: {overlay}", options))
    return choices


def run_control(overlay_type, overlay, action, target):
    if overlay_type == overlay_transfer.TIMER_TYPE and action in TIMER_ACTIONS:
        run_timer_action(TimerOverlay.objects.filter(pk=overlay.pk), action)
    elif overlay_type == overlay_transfer.SCENE_TYPE and action in SCENE_ACTIONS:
        run_scene_action(SceneOverlay.objects.filter(pk=overlay.pk), action)
    elif overlay_type == overlay_transfer.SCORE_TYPE and action == "reset":
        participants = overlay.participants.all()
        reset_scores(overlay, participants.filter(pk=target) if target else participants)
    elif action in ("plus", "minus") and target:
        delta = 1 if action == "plus" else -1
        if overlay_type == overlay_transfer.SCORE_TYPE:
            change_participant_score(overlay, delta, pk=target)
        elif overlay_type == overlay_transfer.WINCHALLENGE_TYPE:
            change_game_wins(overlay, target, delta)
        else:
            raise Http404
    else:
        raise Http404


def access_for_token(token):
    # Looked up on every request, so a revoked link stops working at once.
    return get_object_or_404(ModeratorAccess, token=token, owner__is_active=True)


def panels_for(access):
    overlays = ((key, shared_overlay(access, key)) for key in access.targets)
    return [control_panel(key, overlay) for key, overlay in overlays if overlay]


@never_cache
def moderator_control(request, token):
    access = access_for_token(token)
    return no_store(
        render(
            request,
            "app/moderators/control.html",
            {"access": access, "panels": panels_for(access)},
        )
    )


@never_cache
@require_http_methods(["GET", "POST"])
def moderator_control_state(request, token):
    """The panels as HTML; a POST runs one action first."""
    access = access_for_token(token)
    if request.method == "POST":
        key = request.POST.get("key", "")
        target = request.POST.get("target", "")
        overlay = shared_overlay(access, key) if key in access.targets else None
        if overlay is None or (target and not target.isdecimal()):
            raise Http404
        run_control(
            key.partition(":")[0],
            overlay,
            request.POST.get("action", ""),
            int(target) if target else None,
        )
        ModeratorAccess.objects.filter(pk=access.pk).update(last_used_at=timezone.now())
    return no_store(
        render(request, "app/partials/_moderator_panels.html", {"panels": panels_for(access)})
    )
