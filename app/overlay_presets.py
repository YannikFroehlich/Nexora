from dataclasses import dataclass

from django.utils.translation import gettext_lazy as _

from app import overlay_transfer
from app.models import (
    ChatGameOverlay,
    ChatOverlay,
    RecentEventsOverlay,
    SceneOverlay,
    ScoreOverlay,
    SpotifyOverlay,
    TimerOverlay,
    TwitchAlertOverlay,
    TwitchGoalOverlay,
    WinChallenge,
)
from app.overlay_versions import BRANDING_FIELDS, _branding_data

STYLE_FIELDS = (
    "background_color",
    "background_opacity",
    "border_color",
    "border_width",
    "corner_radius",
)

MODEL_BY_TYPE = {
    overlay_transfer.SPOTIFY_TYPE: SpotifyOverlay,
    overlay_transfer.TIMER_TYPE: TimerOverlay,
    overlay_transfer.WINCHALLENGE_TYPE: WinChallenge,
    overlay_transfer.SCORE_TYPE: ScoreOverlay,
    overlay_transfer.TWITCH_GOAL_TYPE: TwitchGoalOverlay,
    overlay_transfer.SCENE_TYPE: SceneOverlay,
    overlay_transfer.CHAT_TYPE: ChatOverlay,
    overlay_transfer.TWITCH_ALERT_TYPE: TwitchAlertOverlay,
    overlay_transfer.RECENT_EVENTS_TYPE: RecentEventsOverlay,
    overlay_transfer.CHAT_GAME_TYPE: ChatGameOverlay,
}


TYPE_LABELS = {
    overlay_transfer.SPOTIFY_TYPE: _("Spotify"),
    overlay_transfer.TIMER_TYPE: _("Timers"),
    overlay_transfer.WINCHALLENGE_TYPE: _("Win Challenges"),
    overlay_transfer.SCORE_TYPE: _("Score HUDs"),
    overlay_transfer.TWITCH_GOAL_TYPE: _("Twitch Goals"),
    overlay_transfer.SCENE_TYPE: _("Scenes"),
    overlay_transfer.CHAT_TYPE: _("Chats"),
    overlay_transfer.TWITCH_ALERT_TYPE: _("Twitch Alerts"),
    overlay_transfer.RECENT_EVENTS_TYPE: _("Latest events"),
    overlay_transfer.CHAT_GAME_TYPE: _("Chat games"),
}


@dataclass(frozen=True)
class Look:
    """A built-in style. Unlike saved templates it also sets text and accent colors."""

    slug: str
    name: str
    style: dict


def _look(slug, name, background, text, muted, accent, second, track, **style):
    return Look(
        slug,
        name,
        {
            "background_color": background,
            "background_opacity": 94,
            "border_color": accent,
            "border_width": 1,
            "corner_radius": 20,
            "font_family": "system",
            "design_template": "glass",
            "text": text,
            "muted": muted,
            "accent": accent,
            "second": second,
            "track": track,
            **style,
        },
    )


LOOKS = (
    _look(
        "clean",
        _("Clean"),
        "#111318",
        "#f8fafc",
        "#a1a8b3",
        "#e2e8f0",
        "#94a3b8",
        "#2a2e37",
        border_color="#2f3540",
        corner_radius=16,
    ),
    _look(
        "paper",
        _("Paper"),
        "#ffffff",
        "#18181b",
        "#5b5b66",
        "#2563eb",
        "#7c3aed",
        "#dfe3ea",
        border_color="#d4d4d8",
        corner_radius=14,
        background_opacity=97,
    ),
    _look(
        "neon",
        _("Neon"),
        "#0b0418",
        "#ffffff",
        "#c9b6ff",
        "#ff2bd6",
        "#22e6ff",
        "#2b1550",
        border_width=2,
        corner_radius=24,
        design_template="neon",
        background_opacity=88,
    ),
    _look(
        "retro",
        _("Retro"),
        "#1c1206",
        "#ffd9a0",
        "#d9a866",
        "#ff9d2e",
        "#ffcf5c",
        "#4a3214",
        border_width=4,
        corner_radius=0,
        font_family="courier",
        background_opacity=100,
    ),
    _look(
        "forest",
        _("Forest"),
        "#0c1f17",
        "#ecfdf3",
        "#a3d3b8",
        "#4ade80",
        "#a3e635",
        "#1d4030",
        corner_radius=28,
        font_family="trebuchet",
    ),
    _look(
        "sunset",
        _("Sunset"),
        "#2a0f1f",
        "#fff4ec",
        "#f3bfa9",
        "#ff7a59",
        "#ffc24b",
        "#5a2438",
        corner_radius=32,
        font_family="verdana",
    ),
)
LOOKS_BY_SLUG = {look.slug: look for look in LOOKS}

# Overlay fields and canvas elements a look colors -> color of the look. Participant images and
# scores are missing on purpose: they keep the colors of their participant.
LOOK_FIELDS = {
    "text_color": "text",
    "accent_color": "accent",
    "secondary_color": "second",
    "track_color": "track",
    "name_color": "accent",
    "animation_primary_color": "accent",
    "animation_secondary_color": "second",
}
_BAR = ("accent", "track")
_BADGE = ("background_color", "accent")
_TEXT = ("text", "track")
_MUTED = ("muted", "track")
LOOK_ELEMENTS = {
    "progress": _BAR,
    "status": _BAR,
    "artwork": _BAR,
    "progress_bar": _BAR,
    "progress_ring": _BAR,
    "icon": _BADGE,
    "channel_avatar": _BADGE,
    "title": _TEXT,
    "current": _TEXT,
    "target": _TEXT,
    "progress_text": _TEXT,
    "percentage": _TEXT,
    "participant_name": _TEXT,
    "artist": _MUTED,
    "album": _MUTED,
    "elapsed": _MUTED,
    "duration": _MUTED,
    "queue": _MUTED,
    "remaining": _MUTED,
    "channel_name": _MUTED,
}


class OverlayPresetError(ValueError):
    pass


def model_for(overlay_type):
    model = MODEL_BY_TYPE.get(overlay_type)
    if model is None:
        raise OverlayPresetError("Unknown overlay type")
    return model


def overlays_by_type(owner):
    """All overlays of the owner as (type, label, overlays), without empty types."""
    groups = (
        (overlay_type, TYPE_LABELS[overlay_type], list(model.objects.filter(owner=owner)))
        for overlay_type, model in MODEL_BY_TYPE.items()
    )
    return [group for group in groups if group[2]]


def capture_style(overlay):
    style = {field: getattr(overlay, field) for field in STYLE_FIELDS}
    style["font_family"] = overlay.font_family
    style["assets"] = {field: getattr(overlay, f"{field}_id") for field in BRANDING_FIELDS}
    return style


def _clamped(overlay, field_name, value):
    field = overlay._meta.get_field(field_name)
    for validator in field.validators:
        limit = getattr(validator, "limit_value", None)
        if limit is None:
            continue
        if validator.code == "min_value":
            value = max(limit, value)
        elif validator.code == "max_value":
            value = min(limit, value)
    return value


def apply_style(overlay, preset):
    style = preset.style
    overlay.background_color = style["background_color"]
    overlay.border_color = style["border_color"]
    overlay.background_opacity = _clamped(
        overlay, "background_opacity", style["background_opacity"]
    )
    overlay.border_width = _clamped(overlay, "border_width", style["border_width"])
    overlay.corner_radius = _clamped(overlay, "corner_radius", style["corner_radius"])
    overlay.font_family = style.get("font_family", overlay.FONT_SYSTEM)

    changed = [*STYLE_FIELDS, "font_family", *BRANDING_FIELDS, "updated_at"]
    if "accent" in style:
        changed += _apply_look_colors(overlay, style)
        # A look brings its own font but leaves the user's logo and background image alone.
        overlay.font_asset = None
    else:
        asset_data = _branding_data(overlay.owner, style.get("assets", {}))
        for field_name, asset_id in asset_data.items():
            setattr(overlay, f"{field_name}_id", asset_id or None)

    overlay.full_clean()
    overlay.save(update_fields=changed)
    return overlay


def _apply_look_colors(overlay, style):
    fields = {field.name for field in overlay._meta.concrete_fields}
    values = {name: style[key] for name, key in LOOK_FIELDS.items() if name in fields}
    if "design_template" in fields:
        values["design_template"] = style["design_template"]
    if "elements" in fields:
        values["elements"] = [_colored_element(element, style) for element in overlay.elements]
    for name, value in values.items():
        setattr(overlay, name, value)
    return list(values)


def _colored_element(element, style):
    colors = LOOK_ELEMENTS.get(element.get("type"))
    if colors is None or "color" not in element:
        return element
    return {**element, "color": style[colors[0]], "background_color": style[colors[1]]}
