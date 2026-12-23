from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils.translation import gettext as _
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from app import overlay_transfer, overlay_versions, twitch_api
from app.forms import OverlayAssetUploadForm, RecentEventsOverlayForm
from app.models import OverlayVersion, RecentEventsOverlay
from app.views.common import (
    conditional_state_response,
    json_export_response,
    no_store,
    renew_public_obs_link,
)
from app.views.dashboard import manageable_recent_events_overlays
from app.views.pages import safe_next_url
from app.views.presets import manageable_presets


def get_manageable_recent_events(request, pk):
    return get_object_or_404(manageable_recent_events_overlays(request), pk=pk)


def dashboard_section():
    return redirect(f"{reverse('overlay_dashboard')}#recent-events-overlays")


@login_required
def recent_events_list(request):
    return dashboard_section()


def render_editor(request, form, overlay, is_create):
    context = {
        "form": form,
        "overlay": overlay,
        "is_create": is_create,
        "asset_upload_form": OverlayAssetUploadForm(prefix="asset"),
        **twitch_api.events_context(request),
    }
    if not is_create:
        context.update(overlay_versions.editor_version_context(overlay))
        context["style_presets"] = manageable_presets(request)
        context["obs_url"] = request.build_absolute_uri(
            reverse("recent_events_overlay", args=[overlay.public_token])
        )
    return render(request, "app/recent_events/create.html", context)


@login_required
def recent_events_create(request):
    overlay = RecentEventsOverlay()
    form = RecentEventsOverlayForm(request.POST or None, instance=overlay, asset_owner=request.user)
    if request.method == "POST" and form.is_valid():
        overlay = form.save(commit=False)
        overlay.owner = request.user
        overlay.save()
        overlay_versions.record_version(overlay, OverlayVersion.REASON_CREATED)
        messages.success(request, _("Latest events overlay created."))
        return redirect("recent_events_manage", pk=overlay.pk)
    return render_editor(request, form, overlay, True)


@login_required
def recent_events_manage(request, pk):
    overlay = get_manageable_recent_events(request, pk)
    form = RecentEventsOverlayForm(request.POST or None, instance=overlay, asset_owner=request.user)
    if request.method == "POST" and form.is_valid():
        overlay = form.save()
        overlay_versions.record_version(overlay, OverlayVersion.REASON_MANUAL)
        messages.success(request, _("Latest events overlay saved."))
        return redirect("recent_events_manage", pk=overlay.pk)
    return render_editor(request, form, overlay, False)


@login_required
@require_POST
def recent_events_autosave(request, pk):
    overlay = get_manageable_recent_events(request, pk)
    form = RecentEventsOverlayForm(request.POST, instance=overlay, asset_owner=request.user)
    if not form.is_valid():
        return JsonResponse({"ok": False, "errors": form.errors.get_json_data()}, status=400)
    overlay = form.save()
    overlay_versions.record_version(overlay, OverlayVersion.REASON_AUTOSAVE)
    return JsonResponse({"ok": True, "updated_at": overlay.updated_at.isoformat()})


@login_required
@require_POST
def recent_events_delete(request, pk):
    overlay = get_manageable_recent_events(request, pk)
    name = overlay.display_name
    overlay_versions.delete_versions(overlay)
    overlay.delete()
    messages.success(request, _("Overlay deleted: %(name)s") % {"name": name})
    return dashboard_section()


@login_required
@require_POST
def recent_events_duplicate(request, pk):
    overlay = get_manageable_recent_events(request, pk)
    duplicate = overlay_transfer.duplicate_overlay(overlay, request.user, _("Copy"))
    overlay_versions.record_version(duplicate, OverlayVersion.REASON_CREATED)
    messages.success(request, _("Overlay duplicated: %(name)s") % {"name": duplicate.display_name})
    return dashboard_section()


@login_required
@require_GET
def recent_events_export(request, pk):
    overlay = get_manageable_recent_events(request, pk)
    return json_export_response(
        overlay_transfer.recent_events_export_payload(overlay),
        overlay_transfer.RECENT_EVENTS_TYPE,
        overlay.display_name,
    )


@login_required
@require_POST
def recent_events_renew_obs_link(request, pk):
    overlay = get_manageable_recent_events(request, pk)
    return renew_public_obs_link(
        request, overlay, safe_next_url(request, fallback="overlay_dashboard")
    )


def public_recent_events(public_token):
    return get_object_or_404(
        RecentEventsOverlay.objects.select_related("font_asset", "logo_asset", "background_asset"),
        public_token=public_token,
    )


@never_cache
def recent_events_overlay(request, public_token):
    overlay = public_recent_events(public_token)
    return no_store(render(request, "app/recent_events/public_overlay.html", {"overlay": overlay}))


@never_cache
def recent_events_overlay_state(request, public_token):
    overlay = public_recent_events(public_token)
    payload = overlay.state_payload()
    event_ids = [entry["id"] for entry in payload["entries"]]
    return conditional_state_response(
        request, overlay, payload, f"{payload['updated_at']}:{event_ids}"
    )
