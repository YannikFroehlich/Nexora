from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from django.views.decorators.http import require_POST

from app import overlay_presets, overlay_versions
from app.models import OverlayPreset


def manageable_presets(request):
    return OverlayPreset.objects.filter(owner=request.user)


def posted_pk(request, key):
    # Unlike <int:pk> URL params, POSTed ids are unchecked; a non-integer would make
    # the lookup raise ValueError (500) instead of a 404.
    try:
        return int(request.POST.get(key, ""))
    except ValueError:
        raise Http404 from None


@login_required
def preset_list(request):
    return render(
        request,
        "app/presets/list.html",
        {
            "looks": overlay_presets.LOOKS,
            "presets": manageable_presets(request),
            "overlay_groups": overlay_presets.overlays_by_type(request.user),
        },
    )


def apply_with_history(overlay, preset):
    """Apply a template and keep the previous design in the version history."""
    overlay_versions.record_version(overlay, overlay_versions.OverlayVersion.REASON_AUTOSAVE)
    try:
        with transaction.atomic():
            overlay_presets.apply_style(overlay, preset)
    except ValidationError:
        return False
    overlay_versions.record_version(overlay, overlay_versions.OverlayVersion.REASON_MANUAL)
    return True


@login_required
@require_POST
def preset_use(request):
    """Apply a built-in look or a saved template to one overlay ("<type>:<pk>") or to all."""
    look = request.POST.get("look")
    if look:
        preset = overlay_presets.LOOKS_BY_SLUG.get(look)
        if preset is None:
            raise Http404
    else:
        preset = get_object_or_404(manageable_presets(request), pk=posted_pk(request, "preset_id"))

    target = request.POST.get("target", "")
    overlays = [
        overlay
        for overlay_type, _label, group in overlay_presets.overlays_by_type(request.user)
        for overlay in group
        if target in ("all", f"{overlay_type}:{overlay.pk}")
    ]
    if not overlays:
        raise Http404

    applied = sum(apply_with_history(overlay, preset) for overlay in overlays)
    if applied:
        messages.success(
            request,
            ngettext(
                "%(name)s applied to %(count)s overlay. Undo it in the overlay's version history.",
                "%(name)s applied to %(count)s overlays. Undo it in each overlay's version history.",
                applied,
            )
            % {"name": preset.name, "count": applied},
        )
    if applied < len(overlays):
        messages.error(request, _("This template could not be applied."))
    return redirect("preset_list")


@login_required
@require_POST
def preset_save(request):
    overlay_type = request.POST.get("overlay_type", "")
    name = request.POST.get("name", "").strip()

    try:
        model = overlay_presets.model_for(overlay_type)
    except overlay_presets.OverlayPresetError:
        return redirect("preset_list")

    overlay = get_object_or_404(model, owner=request.user, pk=posted_pk(request, "pk"))

    if not name:
        messages.error(request, _("Enter a name for the template."))
        return redirect(f"{overlay_type}_manage", pk=overlay.pk)

    OverlayPreset.objects.create(
        owner=request.user,
        name=name,
        style=overlay_presets.capture_style(overlay),
    )
    messages.success(request, _("Template saved: %(name)s") % {"name": name})
    return redirect(f"{overlay_type}_manage", pk=overlay.pk)


@login_required
@require_POST
def preset_apply(request, overlay_type, pk):
    try:
        model = overlay_presets.model_for(overlay_type)
    except overlay_presets.OverlayPresetError:
        return redirect("overlay_dashboard")

    overlay = get_object_or_404(model, owner=request.user, pk=pk)
    preset = get_object_or_404(
        OverlayPreset, owner=request.user, pk=posted_pk(request, "preset_id")
    )

    if apply_with_history(overlay, preset):
        messages.success(request, _("Template applied: %(name)s") % {"name": preset.name})
    else:
        messages.error(request, _("This template could not be applied."))

    return redirect(f"{overlay_type}_manage", pk=overlay.pk)


@login_required
@require_POST
def preset_delete(request, pk):
    preset = get_object_or_404(OverlayPreset, owner=request.user, pk=pk)
    name = preset.name
    preset.delete()
    messages.success(request, _("Template deleted: %(name)s") % {"name": name})
    return redirect("preset_list")
