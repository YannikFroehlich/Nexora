"""Twitch OAuth callback shared by every overlay type that connects the owner's Twitch account."""

import secrets

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.translation import gettext as _

from app import twitch_api
from app.views.twitch_alert import activate_alerts
from app.views.twitch_goal import get_manageable_twitch_goal


@login_required
def twitch_callback(request):
    """Return to the goal ("overlay_id") or the page ("events_next") that started the connect."""
    oauth_session = request.session.pop("twitch_oauth", None) or {}
    goal_id = oauth_session.get("overlay_id")
    # Written by twitch_events_connect after safe_next_url(), never taken from this request.
    events_next = oauth_session.get("events_next")
    received_state = request.GET.get("state", "")
    if (
        not (goal_id or events_next)
        or not received_state
        or not secrets.compare_digest(received_state, oauth_session.get("state", ""))
    ):
        messages.error(request, _("The Twitch connection could not be verified."))
        return redirect(events_next or f"{reverse('overlay_dashboard')}#twitch-goal-overlays")
    goal = get_manageable_twitch_goal(request, goal_id) if goal_id else None
    target = reverse("twitch_goal_manage", args=[goal.pk]) if goal else events_next
    if request.GET.get("error"):
        messages.error(request, _("Twitch access was not granted."))
        return redirect(target)
    code = request.GET.get("code", "")
    if not code:
        messages.error(request, _("Twitch returned no authorization code."))
        return redirect(target)
    try:
        connection = twitch_api.exchange_authorization_code(
            request,
            request.user,
            code,
            oauth_session.get("scopes") or [],
        )
    except twitch_api.TwitchAPIError:
        messages.error(request, _("Twitch could not be connected. Check the app settings."))
        return redirect(target)
    messages.success(request, _("Twitch connected successfully."))
    if goal:
        goal.connection = connection
        goal.save(update_fields=("connection", "updated_at"))
    elif twitch_api.eventsub_callback_url(request).startswith("https://"):
        # Without a public HTTPS callback Twitch cannot deliver; the editor already says so and
        # test alerts still work, so connecting must not end in an activation error.
        activate_alerts(request, connection)
    return redirect(target)
