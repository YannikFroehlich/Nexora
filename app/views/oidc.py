"""Sign-in and sign-out through the central Keycloak realm (see app/oidc.py)."""

import secrets

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import SESSION_KEY, login
from django.contrib.auth import views as auth_views
from django.contrib.sessions.models import Session
from django.http import Http404, HttpResponse
from django.shortcuts import redirect
from django.utils import timezone
from django.utils.translation import gettext as _
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from app import oidc, oidc_backchannel
from app.models import OIDCIdentity
from app.views.pages import safe_next_url

LOGIN_SESSION_KEY = "oidc_login"
ID_TOKEN_SESSION_KEY = "oidc_id_token"
SID_SESSION_KEY = "oidc_sid"


def oidc_login(request):
    if not oidc.is_configured():
        raise Http404
    login_session = oidc.new_login_session()
    login_session["next"] = safe_next_url(request)
    request.session[LOGIN_SESSION_KEY] = login_session
    return redirect(oidc.authorization_url(request, login_session))


def oidc_callback(request):
    if not oidc.is_configured():
        raise Http404
    login_session = request.session.pop(LOGIN_SESSION_KEY, None) or {}
    received_state = request.GET.get("state", "")
    if not received_state or not secrets.compare_digest(
        received_state, login_session.get("state", "")
    ):
        messages.error(request, _("The sign-in could not be verified. Please try again."))
        return redirect("login")
    code = request.GET.get("code", "")
    if request.GET.get("error") or not code:
        messages.error(request, _("The sign-in was cancelled."))
        return redirect("login")
    try:
        id_token, claims = oidc.exchange_code(request, code, login_session)
        user = oidc.user_for_claims(claims)
    except oidc.OIDCError as error:
        messages.error(request, str(error))
        return redirect("login")
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    request.session[ID_TOKEN_SESSION_KEY] = id_token
    if claims.get("sid"):
        # Keycloak's session id, matched by the back-channel logout below.
        request.session[SID_SESSION_KEY] = claims["sid"]
    # `next` was checked by safe_next_url before it went into the session.
    return redirect(login_session["next"])


@csrf_exempt
@require_POST
def oidc_backchannel_logout(request):
    """Keycloak POSTs a signed logout token here when the user signs out anywhere."""
    if not oidc.is_configured():
        raise Http404
    try:
        claims = oidc_backchannel.verify_logout_token(
            request.POST.get("logout_token", ""),
            issuer=settings.OIDC_ISSUER,
            client_id=settings.OIDC_CLIENT_ID,
            user_agent=f"Nexora/{settings.APP_VERSION}",
        )
    except oidc_backchannel.LogoutTokenError:
        response = HttpResponse(status=400)
    else:
        if claims.get("sid"):
            key, value = SID_SESSION_KEY, claims["sid"]
        else:
            identity = OIDCIdentity.objects.filter(subject=claims["sub"]).first()
            key, value = SESSION_KEY, str(identity.user_id) if identity else None
        if value is not None:
            # ponytail: O(n) decode over all live sessions; add a sid -> session table if it grows.
            sessions = Session.objects.filter(expire_date__gt=timezone.now()).iterator()
            ended = [s.pk for s in sessions if str(s.get_decoded().get(key)) == value]
            Session.objects.filter(pk__in=ended).delete()
        response = HttpResponse()
    response["Cache-Control"] = "no-store"
    return response


class LogoutView(auth_views.LogoutView):
    """Also ends the Keycloak session when the user signed in through it."""

    def post(self, request, *args, **kwargs):
        id_token = request.session.get(ID_TOKEN_SESSION_KEY)
        response = super().post(request, *args, **kwargs)
        if id_token and oidc.is_configured():
            return redirect(oidc.logout_url(request, id_token))
        return response
