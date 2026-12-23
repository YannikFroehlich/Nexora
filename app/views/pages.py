from pathlib import Path
from urllib.parse import urlencode

from django.conf import settings
from django.contrib.auth import get_user_model, login
from django.contrib.auth import views as auth_views
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme
from django.views import defaults

from app import oidc, spotify_api
from app.forms import SignUpForm
from app.models import ScoreOverlay, SpotifyOverlay, TimerOverlay, WinChallenge
from app.rate_limit import register_attempt


def home(request):
    return render(request, "app/home.html")


def demo(request):
    return render(request, "app/demo.html")


def about(request):
    return render(request, "app/about.html")


def page_not_found(request, exception):
    # An OBS source with a dead link stays empty instead of showing a page on stream.
    if request.path.startswith("/overlays/"):
        return HttpResponse(status=404)
    return defaults.page_not_found(request, exception)


def server_error(request):
    if request.path.startswith("/overlays/"):
        return HttpResponse(status=500)
    return defaults.server_error(request)


def imprint(request):
    return render(request, "app/imprint.html")


def privacy_policy(request):
    return render(request, "app/privacy.html")


_SITE_ICONS = {
    "/favicon.ico": ("favicon.ico", "image/x-icon"),
    "/apple-touch-icon.png": ("nexora_icon.png", "image/png"),
    "/favicon.svg": ("nexora_mark.svg", "image/svg+xml"),
}


def site_icon(request):
    # Browsers and start pages probe root icon paths directly; serve bytes with 200 OK instead of a 302 redirect.
    filename, content_type = _SITE_ICONS.get(request.path, ("nexora_icon.png", "image/png"))
    icon_path = Path(settings.BASE_DIR) / "app" / "static" / settings.ICON_DIR / filename
    response = HttpResponse(icon_path.read_bytes(), content_type=content_type)
    response["Cache-Control"] = "public, max-age=86400"
    response["Access-Control-Allow-Origin"] = "*"
    return response


def robots_txt(request):
    sitemap_url = request.build_absolute_uri(reverse("sitemap"))
    content = "\n".join(
        (
            "User-agent: *",
            "Allow: /",
            "Disallow: /accounts/",
            "Disallow: /admin/",
            "Disallow: /control/",
            "Disallow: /overlays/",
            "Disallow: /goals/",
            "Disallow: /scores/",
            "Disallow: /spotify/",
            "Disallow: /timers/",
            "Disallow: /winchallenges/",
            f"Sitemap: {sitemap_url}",
        )
    )
    return HttpResponse(content, content_type="text/plain; charset=utf-8")


def sitemap(request):
    public_urls = (
        request.build_absolute_uri(reverse("home")),
        request.build_absolute_uri(reverse("demo")),
        request.build_absolute_uri(reverse("about")),
    )
    entries = "".join(f"<url><loc>{url}</loc></url>" for url in public_urls)
    content = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"{entries}</urlset>"
    )
    return HttpResponse(content, content_type="application/xml; charset=utf-8")


def safe_next_url(request, fallback="home"):
    next_url = request.POST.get("next") or request.GET.get("next") or ""

    if url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        return next_url

    return reverse(fallback)


class RateLimitedPasswordResetView(auth_views.PasswordResetView):
    """Skip sending a reset email once too many requests arrive from one IP.

    Still redirects to the normal success page so a throttled request looks
    identical to a real one, keeping the existing no-enumeration behavior.
    """

    def dispatch(self, request, *args, **kwargs):
        if oidc.oidc_only():
            return redirect("login")
        return super().dispatch(request, *args, **kwargs)

    def post(self, request, *args, **kwargs):
        if register_attempt(
            request,
            "password_reset",
            settings.PASSWORD_RESET_RATE_LIMIT_ATTEMPTS,
            settings.PASSWORD_RESET_RATE_LIMIT_WINDOW_SECONDS,
        ):
            return redirect(self.get_success_url())
        return super().post(request, *args, **kwargs)


def signup(request):
    if request.user.is_authenticated:
        return redirect(safe_next_url(request))

    if not settings.SIGNUP_ENABLED or oidc.oidc_only():
        # Sign-up links across the site keep working and lead to the login page instead.
        # The login view validates `next` itself.
        next_url = request.POST.get("next") or request.GET.get("next") or ""
        query = f"?{urlencode({'next': next_url})}" if next_url else ""
        return redirect(reverse("login") + query)

    if request.method == "POST":
        form = SignUpForm(request.POST, request=request)

        if form.is_valid():
            with transaction.atomic():
                user = form.save()
                is_first_user = not (get_user_model().objects.exclude(pk=user.pk).exists())

                if is_first_user:
                    SpotifyOverlay.objects.filter(owner__isnull=True).update(owner=user)
                    ScoreOverlay.objects.filter(owner__isnull=True).update(owner=user)
                    TimerOverlay.objects.filter(owner__isnull=True).update(owner=user)
                    WinChallenge.objects.filter(owner__isnull=True).update(owner=user)
                    spotify_api.adopt_connections(user)

            login(request, user)
            return redirect(safe_next_url(request))
    else:
        form = SignUpForm()

    return render(
        request,
        "app/registration/signup.html",
        {
            "form": form,
            "next": request.POST.get("next") or request.GET.get("next") or "",
        },
    )
