from django.conf import settings
from django.templatetags.static import static

from app import oidc

PUBLIC_INDEXABLE_URLS = {"home", "demo", "about"}

# Header navigation: which entry the current page belongs to. Every overlay editor sits under
# "My overlays", so its URL names are matched by prefix instead of being listed one by one.
OVERLAY_URL_PREFIXES = (
    "chat_",
    "recent_events_",
    "scene_",
    "score_",
    "spotify_",
    "timer_",
    "twitch_alert_",
    "twitch_goal_",
    "winchallenge_",
)
NAV_SECTIONS = {
    "overlay_dashboard": "overlays",
    "moderator_list": "overlays",
    "preset_list": "presets",
    "demo": "demo",
    "about": "about",
}


def nav_section(url_name):
    if url_name and url_name.startswith(OVERLAY_URL_PREFIXES):
        return "overlays"
    return NAV_SECTIONS.get(url_name)


def app_metadata(request):
    current_url = getattr(request.resolver_match, "url_name", None)

    # Google learns only the URL name. Not on the account page, where passwords are entered.
    analytics = current_url and current_url != "account_settings"

    return {
        "ANALYTICS_ID": settings.GOOGLE_ANALYTICS_ID if analytics else "",
        "ANALYTICS_PAGE": f"/{current_url}",
        "APP_VERSION": settings.APP_VERSION,
        "CANONICAL_URL": request.build_absolute_uri(request.path),
        "ICON_DIR": settings.ICON_DIR,
        "IS_PUBLIC_INDEXABLE": current_url in PUBLIC_INDEXABLE_URLS,
        "NAV_SECTION": nav_section(current_url),
        "OIDC_ENABLED": oidc.is_configured(),
        "SHARE_IMAGE_URL": request.build_absolute_uri(static("imgs/og-image.png")),
        "OIDC_ONLY": oidc.oidc_only(),
        "SIGNUP_ENABLED": settings.SIGNUP_ENABLED and not oidc.oidc_only(),
        "TITLE_SUFFIX": settings.TITLE_SUFFIX,
    }
