import uuid

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_POST

from app import overlay_transfer, overlay_versions
from app.forms import ChatGameOverlayForm, OverlayAssetUploadForm
from app.models import ChatGameOverlay, OverlayVersion, TwitchConnection
from app.views.common import (
    conditional_state_response,
    json_export_response,
    no_store,
    renew_public_obs_link,
)
from app.views.dashboard import manageable_chat_game_overlays
from app.views.moderators import command_choices, run_control, shared_overlay
from app.views.pages import safe_next_url
from app.views.presets import manageable_presets


def get_manageable_chat_game(request, pk):
    return get_object_or_404(manageable_chat_game_overlays(request), pk=pk)


def form_options(request):
    return {
        "asset_owner": request.user,
        "command_choices": command_choices(request.user),
    }


def dashboard_section():
    return redirect(f"{reverse('overlay_dashboard')}#chat-game-overlays")


@login_required
def chat_game_list(request):
    return dashboard_section()


def render_editor(request, form, overlay, is_create):
    context = {
        "form": form,
        "overlay": overlay,
        "is_create": is_create,
        "asset_upload_form": OverlayAssetUploadForm(prefix="asset"),
    }
    if not is_create:
        context.update(overlay_versions.editor_version_context(overlay))
        context["style_presets"] = manageable_presets(request)
        context["obs_url"] = request.build_absolute_uri(
            reverse("chat_game_overlay", args=[overlay.public_token])
        )
    return render(request, "app/chat_game/create.html", context)


@login_required
def chat_game_create(request):
    overlay = ChatGameOverlay()
    form = ChatGameOverlayForm(request.POST or None, instance=overlay, **form_options(request))
    if not form.is_bound:
        # Start with the streamer's own channel when Twitch is already connected.
        connection = TwitchConnection.objects.filter(owner=request.user).first()
        if connection and connection.twitch_login:
            form.initial["channel"] = connection.twitch_login.lower()
    if request.method == "POST" and form.is_valid():
        overlay = form.save(commit=False)
        overlay.owner = request.user
        overlay.save()
        overlay_versions.record_version(overlay, OverlayVersion.REASON_CREATED)
        messages.success(request, _("Chat game created."))
        return redirect("chat_game_manage", pk=overlay.pk)
    return render_editor(request, form, overlay, True)


@login_required
def chat_game_manage(request, pk):
    overlay = get_manageable_chat_game(request, pk)
    form = ChatGameOverlayForm(request.POST or None, instance=overlay, **form_options(request))
    if request.method == "POST" and form.is_valid():
        overlay = form.save()
        overlay_versions.record_version(overlay, OverlayVersion.REASON_MANUAL)
        messages.success(request, _("Chat game saved."))
        return redirect("chat_game_manage", pk=overlay.pk)
    return render_editor(request, form, overlay, False)


@login_required
@require_POST
def chat_game_autosave(request, pk):
    overlay = get_manageable_chat_game(request, pk)
    form = ChatGameOverlayForm(request.POST, instance=overlay, **form_options(request))
    if not form.is_valid():
        return JsonResponse({"ok": False, "errors": form.errors.get_json_data()}, status=400)
    overlay = form.save()
    overlay_versions.record_version(overlay, OverlayVersion.REASON_AUTOSAVE)
    return JsonResponse({"ok": True, "updated_at": overlay.updated_at.isoformat()})


@login_required
@require_POST
def chat_game_delete(request, pk):
    overlay = get_manageable_chat_game(request, pk)
    name = overlay.display_name
    overlay_versions.delete_versions(overlay)
    overlay.delete()
    messages.success(request, _("Overlay deleted: %(name)s") % {"name": name})
    return dashboard_section()


@login_required
@require_POST
def chat_game_duplicate(request, pk):
    overlay = get_manageable_chat_game(request, pk)
    duplicate = overlay_transfer.duplicate_overlay(overlay, request.user, _("Copy"))
    overlay_versions.record_version(duplicate, OverlayVersion.REASON_CREATED)
    messages.success(request, _("Overlay duplicated: %(name)s") % {"name": duplicate.display_name})
    return dashboard_section()


@login_required
@require_GET
def chat_game_export(request, pk):
    overlay = get_manageable_chat_game(request, pk)
    return json_export_response(
        overlay_transfer.chat_game_export_payload(overlay),
        overlay_transfer.CHAT_GAME_TYPE,
        overlay.display_name,
    )


@login_required
@require_POST
def chat_game_renew_obs_link(request, pk):
    overlay = get_manageable_chat_game(request, pk)
    return renew_public_obs_link(
        request, overlay, safe_next_url(request, fallback="overlay_dashboard")
    )


def public_chat_game(public_token):
    return get_object_or_404(
        ChatGameOverlay.objects.select_related("font_asset", "logo_asset", "background_asset"),
        public_token=public_token,
    )


@never_cache
def chat_game_overlay(request, public_token):
    overlay = public_chat_game(public_token)
    return no_store(render(request, "app/chat_game/public_overlay.html", {"overlay": overlay}))


@never_cache
def chat_game_overlay_state(request, public_token):
    overlay = public_chat_game(public_token)
    payload = overlay.state_payload()
    return conditional_state_response(request, overlay, payload, payload["updated_at"])


@csrf_exempt
@never_cache
@require_POST
def chat_game_command(request, public_token):
    """Run a configured command that a moderator wrote in chat.

    The OBS page checks the moderator badge that Twitch sends, so the OBS link itself is the
    secret here, like a Stream Deck link. It reaches only the actions chosen in the editor.
    """
    try:
        message_id = str(uuid.UUID(request.POST.get("message_id", "")))
    except ValueError:
        return JsonResponse({"ok": False}, status=400)
    text = request.POST.get("command", "").lower()

    with transaction.atomic():
        # A write first takes SQLite's write lock, so parallel requests run one after another.
        games = ChatGameOverlay.objects.filter(public_token=public_token)
        games.update(public_token=public_token)
        overlay = get_object_or_404(games)
        command = next((item for item in overlay.commands if item["text"] == text), None)
        if command is None:
            raise Http404
        # The same source can be open in several OBS scenes: run each chat message once.
        if message_id in overlay.recent_command_ids:
            return no_store(JsonResponse({"ok": True}))
        recent = [*overlay.recent_command_ids, message_id][-ChatGameOverlay.KEPT_COMMAND_IDS :]
        ChatGameOverlay.objects.filter(pk=overlay.pk).update(recent_command_ids=recent)

        key, action, target = command["action"].split("|")
        controlled = shared_overlay(overlay, key)
        if controlled is None:
            raise Http404
        run_control(key.partition(":")[0], controlled, action, int(target) if target else None)
    return no_store(JsonResponse({"ok": True}))
