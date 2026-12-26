import json
import re

from django import forms
from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import (
    AuthenticationForm,
    PasswordChangeForm,
    PasswordResetForm,
    SetPasswordForm,
    UserCreationForm,
)
from django.utils.html import format_html
from django.utils.translation import gettext_lazy as _

from app import oidc
from app.models import (
    GOAL_LAYOUT_DIMENSIONS,
    ChatGameOverlay,
    ChatOverlay,
    OverlayAsset,
    RecentEventsOverlay,
    SceneOverlay,
    ScoreOverlay,
    ScoreParticipant,
    SpotifyOverlay,
    TimerOverlay,
    TwitchAlertEvent,
    TwitchAlertOverlay,
    TwitchGoalOverlay,
    WinChallenge,
    WinChallengeGame,
    chat_command_validator,
)
from app.rate_limit import register_attempt

# YFComponents classes (static/yfserver/yf-components.css)
BASE_INPUT_CLASS = "yf-input"
SELECT_CLASS = "yf-select"
FILE_CLASS = "yf-file"
MAX_OVERLAY_IMPORT_SIZE = 256 * 1024


class OverlayAssetSelect(forms.Select):
    def create_option(self, name, value, *args, **kwargs):
        option = super().create_option(name, value, *args, **kwargs)
        asset = getattr(value, "instance", None)
        if asset is not None:
            option["attrs"]["data-asset-url"] = asset.public_url
        return option


def _owner_assets(owner):
    if owner and owner.is_authenticated:
        return OverlayAsset.objects.filter(owner=owner)
    return OverlayAsset.objects.none()


def _configure_asset_field(field, queryset, label, attrs):
    field.queryset = queryset
    field.label = label
    field.required = False
    field.empty_label = _("None")
    widget_attrs = {"class": SELECT_CLASS, **attrs}
    if not queryset.exists():
        widget_attrs.update({"disabled": True, "aria-disabled": "true"})
    field.widget = OverlayAssetSelect(attrs=widget_attrs, choices=field.choices)


def _configure_branding_fields(form, asset_owner):
    font_family = form.fields.get("font_family")
    if font_family is not None:
        font_family.label = _("Preset font")
        font_family.required = False
        font_family.widget.attrs.update(
            {
                "class": SELECT_CLASS,
                "data-branding-font-family": "",
            }
        )

    owner_assets = _owner_assets(asset_owner)
    field_config = {
        "font_asset": (OverlayAsset.KIND_FONT, _("Custom font")),
        "logo_asset": (OverlayAsset.KIND_IMAGE, _("Logo")),
        "background_asset": (OverlayAsset.KIND_IMAGE, _("Background image")),
    }

    for field_name, (kind, label) in field_config.items():
        field = form.fields.get(field_name)
        if field is None:
            continue
        _configure_asset_field(
            field, owner_assets.filter(kind=kind), label, {"data-branding-field": field_name}
        )


class OverlayLayoutFormMixin:
    """Free-canvas fields. Posts without them keep the stored layout."""

    def _configure_layout_fields(self):
        layout_mode = self.fields["layout_mode"]
        layout_mode.label = _("Layout")
        layout_mode.required = False
        layout_mode.widget.attrs.update({"class": SELECT_CLASS, "data-layout-mode-field": ""})
        self.fields["elements"].widget = forms.HiddenInput(attrs={"data-layout-elements": ""})

    def _layout_value(self, field_name):
        value = self.cleaned_data.get(field_name)
        return getattr(self.instance, field_name) if value in (None, "") else value

    def clean_layout_mode(self):
        return self._layout_value("layout_mode")

    def clean_elements(self):
        return self._layout_value("elements")


def _selected_font_family(form):
    return (
        form.cleaned_data.get("font_family")
        or form.instance.font_family
        or form.instance.FONT_SYSTEM
    )


def _prepare_accessible_auth_fields(form):
    """Connect auth inputs to help and error text for assistive technology."""

    for field_name, field in form.fields.items():
        bound_field = form[field_name]
        described_by = []

        if field.help_text:
            described_by.append(f"{bound_field.auto_id}_helptext")

        if bound_field.errors:
            described_by.append(f"{bound_field.auto_id}_error")
            field.widget.attrs["aria-invalid"] = "true"

        if described_by:
            field.widget.attrs["aria-describedby"] = " ".join(described_by)

    if form.errors:
        for field in form.fields.values():
            field.widget.attrs.pop("autofocus", None)


class LoginForm(AuthenticationForm):
    """Styled login form used by the public authentication page."""

    username = forms.CharField(
        label=_("Username"),
        widget=forms.TextInput(
            attrs={
                "autocomplete": "username",
                "autofocus": True,
            }
        ),
    )
    password = forms.CharField(
        label=_("Password"),
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "current-password",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _prepare_accessible_auth_fields(self)

    def clean(self):
        if self.request is not None and register_attempt(
            self.request,
            "login",
            settings.LOGIN_RATE_LIMIT_ATTEMPTS,
            settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS,
        ):
            raise forms.ValidationError(
                _("Too many sign-in attempts. Please wait a few minutes and try again."),
                code="rate_limited",
            )
        return super().clean()

    def confirm_login_allowed(self, user):
        from app import oidc

        super().confirm_login_allowed(user)
        if not oidc.local_login_allowed(user):
            raise forms.ValidationError(
                _("Please sign in with your yfserver account."), code="oidc_only"
            )


class SignUpForm(UserCreationForm):
    """Create a standard Django user for a private overlay library."""

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ("username",)

    def __init__(self, *args, request=None, **kwargs):
        self.request = request
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {
                "autocomplete": "username",
                "autofocus": True,
            }
        )
        self.fields["password1"].widget.attrs.update(
            {
                "autocomplete": "new-password",
            }
        )
        self.fields["password2"].widget.attrs.update(
            {
                "autocomplete": "new-password",
            }
        )
        _prepare_accessible_auth_fields(self)

    def clean(self):
        if self.request is not None and register_attempt(
            self.request,
            "signup",
            settings.SIGNUP_RATE_LIMIT_ATTEMPTS,
            settings.SIGNUP_RATE_LIMIT_WINDOW_SECONDS,
        ):
            raise forms.ValidationError(
                _("Too many account creation attempts. Please wait a few minutes and try again."),
                code="rate_limited",
            )
        return super().clean()


class NexoraPasswordResetForm(PasswordResetForm):
    """Styled request form for the 'forgot password' email."""

    email = forms.EmailField(
        label=_("Email address"),
        max_length=254,
        widget=forms.EmailInput(
            attrs={
                "autocomplete": "email",
                "autofocus": True,
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _prepare_accessible_auth_fields(self)


class NexoraSetPasswordForm(SetPasswordForm):
    """Styled new-password form shown from the password reset email link."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["new_password1"].widget.attrs.update(
            {
                "autocomplete": "new-password",
                "autofocus": True,
            }
        )
        self.fields["new_password2"].widget.attrs.update(
            {
                "autocomplete": "new-password",
            }
        )
        _prepare_accessible_auth_fields(self)


class AccountEmailForm(forms.ModelForm):
    """Update the email address on the signed-in user's account."""

    class Meta:
        model = get_user_model()
        fields = ("email",)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["email"].required = False
        self.fields["email"].widget.attrs.update(
            {
                "autocomplete": "email",
            }
        )
        _prepare_accessible_auth_fields(self)

    def clean_email(self):
        email = self.cleaned_data["email"]
        if not email:
            return email
        exists = (
            get_user_model()
            .objects.exclude(pk=self.instance.pk)
            .filter(email__iexact=email)
            .exists()
        )
        if exists:
            raise forms.ValidationError(_("This email address is already in use."))
        return email


class AccountPasswordChangeForm(PasswordChangeForm):
    """Styled password-change form for the account settings page."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["old_password"].widget.attrs.update(
            {
                "autocomplete": "current-password",
            }
        )
        self.fields["new_password1"].widget.attrs.update(
            {
                "autocomplete": "new-password",
            }
        )
        self.fields["new_password2"].widget.attrs.update(
            {
                "autocomplete": "new-password",
            }
        )
        _prepare_accessible_auth_fields(self)


class AccountDeleteForm(forms.Form):
    """Confirm with the password, or the username when the account signs in without one."""

    username = forms.CharField(
        label=_("Type your username to confirm"),
        widget=forms.TextInput(attrs={"autocomplete": "off"}),
    )

    password = forms.CharField(
        label=_("Password"),
        strip=False,
        widget=forms.PasswordInput(
            attrs={
                "autocomplete": "current-password",
            }
        ),
    )

    def __init__(self, user, *args, **kwargs):
        self.user = user
        super().__init__(*args, **kwargs)
        del self.fields["username" if oidc.uses_password(user) else "password"]
        _prepare_accessible_auth_fields(self)

    def clean_username(self):
        username = self.cleaned_data["username"]
        if username != self.user.get_username():
            raise forms.ValidationError(_("This is not your username."))
        return username

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise forms.ValidationError(_("This password is incorrect."))
        return password


class OverlayImportForm(forms.Form):
    overlay_file = forms.FileField(
        label=_("Overlay export file"),
        help_text=_("Select a JSON file previously exported from Nexora."),
        widget=forms.FileInput(
            attrs={
                "class": FILE_CLASS,
                "accept": ".json,application/json",
            }
        ),
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        described_by = ["id_overlay_file_help"]

        if self["overlay_file"].errors:
            described_by.append("id_overlay_file_error")
            self.fields["overlay_file"].widget.attrs["aria-invalid"] = "true"

        self.fields["overlay_file"].widget.attrs["aria-describedby"] = " ".join(described_by)

    def clean_overlay_file(self):
        overlay_file = self.cleaned_data["overlay_file"]

        if overlay_file.size > MAX_OVERLAY_IMPORT_SIZE:
            raise forms.ValidationError(_("The import file is too large."))

        if not overlay_file.name.lower().endswith(".json"):
            raise forms.ValidationError(_("Select a JSON file."))

        return overlay_file


class OverlayAssetUploadForm(forms.ModelForm):
    class Meta:
        model = OverlayAsset
        fields = ("name", "kind", "file")
        labels = {
            "name": _("Asset name"),
            "kind": _("Asset type"),
            "file": _("File"),
        }
        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": BASE_INPUT_CLASS,
                    "placeholder": _("My logo, font or sound"),
                    "form": "overlay-asset-upload-form",
                }
            ),
            "kind": forms.Select(
                attrs={
                    "class": SELECT_CLASS,
                    "form": "overlay-asset-upload-form",
                }
            ),
            "file": forms.FileInput(
                attrs={
                    "class": FILE_CLASS,
                    "accept": ".png,.jpg,.jpeg,.gif,.webp,.woff,.woff2,.ttf,.otf,.mp3,.ogg,.wav",
                    "form": "overlay-asset-upload-form",
                }
            ),
        }

    def __init__(self, *args, owner=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner

    def clean_name(self):
        return self.cleaned_data["name"].strip()

    def save(self, commit=True):
        asset = super().save(commit=False)
        asset.owner = self.owner
        if commit:
            asset.save()
        return asset


class ColorInput(forms.TextInput):
    """Color field in its YFComponents shell; yf-components.js fills in the hex value."""

    input_type = "color"

    def render(self, name, value, attrs=None, renderer=None):
        return format_html(
            '<label class="yf-color">{}<span class="yf-color-value"></span></label>',
            super().render(name, value, attrs, renderer),
        )


class WinChallengeBaseForm(OverlayLayoutFormMixin, forms.ModelForm):
    """Shared field setup for create and edit flows."""

    class Meta:
        model = WinChallenge
        fields = (
            "title",
            "design_template",
            "background_color",
            "background_opacity",
            "text_color",
            "accent_color",
            "border_color",
            "border_width",
            "corner_radius",
            "padding",
            "overlay_width",
            "overlay_height",
            "label_text_size",
            "title_text_size",
            "total_text_size",
            "game_text_size",
            "game_score_text_size",
            "pager_text_size",
            "page_interval_seconds",
            "item_spacing",
            "shadow_enabled",
            "show_games_list",
            "secondary_color",
            "use_gradient",
            "track_color",
            "track_opacity",
            "label_text",
            "show_label",
            "wins_text",
            "show_wins_text",
            "games_per_page",
            "win_animation",
            "layout_mode",
            "elements",
            "font_family",
            "font_asset",
            "logo_asset",
            "background_asset",
        )
        labels = {
            "title": _("Overlay title"),
            "design_template": _("Design template"),
            "background_color": _("Background color"),
            "background_opacity": _("Background opacity"),
            "text_color": _("Text color"),
            "accent_color": _("Accent color"),
            "border_color": _("Border color"),
            "border_width": _("Border width"),
            "corner_radius": _("Corner radius"),
            "padding": _("Padding"),
            "overlay_width": _("Width"),
            "overlay_height": _("Height"),
            "label_text_size": _("Label text size"),
            "title_text_size": _("Title text size"),
            "total_text_size": _("Total wins text size"),
            "game_text_size": _("Game name text size"),
            "game_score_text_size": _("Game score text size"),
            "pager_text_size": _("Page indicator text size"),
            "page_interval_seconds": _("Page interval"),
            "item_spacing": _("Element spacing"),
            "shadow_enabled": _("Show shadow"),
            "show_games_list": _("Show games list"),
            "secondary_color": _("Gradient color"),
            "use_gradient": _("Progress bar gradient"),
            "track_color": _("Track color"),
            "track_opacity": _("Track opacity"),
            "label_text": _("Label text"),
            "show_label": _("Show label"),
            "wins_text": _("Wins text"),
            "show_wins_text": _("Show wins text"),
            "games_per_page": _("Games per page"),
            "win_animation": _("Win animation"),
        }
        help_texts = {
            "background_opacity": _("0 is transparent, 100 is fully opaque."),
            "overlay_height": _("0 keeps automatic height."),
            "page_interval_seconds": _("Seconds before switching to the next page."),
            "label_text": _("Leave empty to use the default text."),
            "wins_text": _("Leave empty to use the default text."),
            "win_animation": _("Plays when a game gets a new win."),
        }
        widgets = {
            "title": forms.TextInput(
                attrs={"class": BASE_INPUT_CLASS, "placeholder": _("Road to Diamond")}
            ),
            "design_template": forms.Select(attrs={"class": SELECT_CLASS}),
            "background_color": ColorInput(),
            "background_opacity": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 100, "step": 1}
            ),
            "text_color": ColorInput(),
            "accent_color": ColorInput(),
            "border_color": ColorInput(),
            "border_width": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 12, "step": 1}
            ),
            "corner_radius": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 64, "step": 1}
            ),
            "padding": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 8, "max": 64, "step": 1}
            ),
            "overlay_width": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 260, "max": 1200, "step": 1}
            ),
            "overlay_height": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 1000, "step": 1}
            ),
            "label_text_size": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 6, "max": 32, "step": 1}
            ),
            "title_text_size": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 10, "max": 64, "step": 1}
            ),
            "total_text_size": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 8, "max": 40, "step": 1}
            ),
            "game_text_size": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 8, "max": 48, "step": 1}
            ),
            "game_score_text_size": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 8, "max": 36, "step": 1}
            ),
            "pager_text_size": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 8, "max": 32, "step": 1}
            ),
            "page_interval_seconds": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 1, "max": 60, "step": 1}
            ),
            "item_spacing": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 4, "max": 28, "step": 1}
            ),
            "secondary_color": ColorInput(),
            "track_color": ColorInput(),
            "track_opacity": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 100, "step": 1}
            ),
            "label_text": forms.TextInput(
                attrs={"class": BASE_INPUT_CLASS, "placeholder": WinChallenge.DEFAULT_LABEL_TEXT}
            ),
            "wins_text": forms.TextInput(
                attrs={"class": BASE_INPUT_CLASS, "placeholder": WinChallenge.DEFAULT_WINS_TEXT}
            ),
            "games_per_page": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 1, "max": 6, "step": 1}
            ),
            "win_animation": forms.Select(attrs={"class": SELECT_CLASS}),
        }

    def __init__(self, *args, **kwargs):
        asset_owner = kwargs.pop("asset_owner", None)
        super().__init__(*args, **kwargs)
        _configure_branding_fields(self, asset_owner)
        self._configure_layout_fields()
        self._sync_numeric_widget_limits()

    def _sync_numeric_widget_limits(self):
        limits = {
            "background_opacity": (0, 100),
            "border_width": (0, 12),
            "corner_radius": (0, 64),
            "padding": (8, 64),
            "overlay_width": (260, 1200),
            "overlay_height": (0, 1000),
            "label_text_size": (6, 32),
            "title_text_size": (10, 64),
            "total_text_size": (8, 40),
            "game_text_size": (8, 48),
            "game_score_text_size": (8, 36),
            "pager_text_size": (8, 32),
            "page_interval_seconds": (1, 60),
            "item_spacing": (4, 28),
            "track_opacity": (0, 100),
            "games_per_page": (1, 6),
        }

        for field_name, (minimum, maximum) in limits.items():
            field = self.fields.get(field_name)

            if field is None:
                continue

            field.min_value = minimum
            field.max_value = maximum
            field.widget.attrs["min"] = minimum
            field.widget.attrs["max"] = maximum

    def clean_title(self):
        return self.cleaned_data["title"].strip()

    def clean_label_text(self):
        return self.cleaned_data["label_text"].strip()

    def clean_wins_text(self):
        return self.cleaned_data["wins_text"].strip()

    def clean_font_family(self):
        return _selected_font_family(self)


class WinChallengeCreateForm(WinChallengeBaseForm):
    """Form used when creating a new overlay."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].required = False
        self.fields["title"].widget.attrs["placeholder"] = _("Winchallenge")


class WinChallengeSettingsForm(forms.ModelForm):
    class Meta:
        model = WinChallenge
        fields = ("title",)
        labels = {
            "title": _("Overlay title"),
        }
        widgets = {
            "title": forms.TextInput(attrs={"class": BASE_INPUT_CLASS}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["title"].required = True

    def clean_title(self):
        return self.cleaned_data["title"].strip()


class WinChallengeDesignForm(WinChallengeBaseForm):
    class Meta(WinChallengeBaseForm.Meta):
        fields = (
            "design_template",
            "background_color",
            "background_opacity",
            "text_color",
            "accent_color",
            "border_color",
            "border_width",
            "corner_radius",
            "padding",
            "overlay_width",
            "overlay_height",
            "label_text_size",
            "title_text_size",
            "total_text_size",
            "game_text_size",
            "game_score_text_size",
            "pager_text_size",
            "page_interval_seconds",
            "item_spacing",
            "shadow_enabled",
            "show_games_list",
            "secondary_color",
            "use_gradient",
            "track_color",
            "track_opacity",
            "label_text",
            "show_label",
            "wins_text",
            "show_wins_text",
            "games_per_page",
            "win_animation",
            "layout_mode",
            "elements",
            "font_family",
            "font_asset",
            "logo_asset",
            "background_asset",
        )


class WinChallengeGameForm(forms.ModelForm):
    class Meta:
        model = WinChallengeGame
        fields = ("name", "wins", "target_wins")
        labels = {
            "name": _("Game name"),
            "wins": _("Wins"),
            "target_wins": _("Target wins"),
        }
        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": BASE_INPUT_CLASS,
                    "placeholder": _("Rocket League"),
                    "autocomplete": "off",
                }
            ),
            "wins": forms.NumberInput(
                attrs={
                    "class": BASE_INPUT_CLASS,
                    "min": 0,
                    "max": WinChallengeGame.MAX_WINS,
                    "placeholder": 0,
                }
            ),
            "target_wins": forms.NumberInput(
                attrs={
                    "class": BASE_INPUT_CLASS,
                    "min": 1,
                    "max": WinChallengeGame.MAX_WINS,
                    "placeholder": 10,
                }
            ),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["wins"].min_value = 0
        self.fields["wins"].max_value = WinChallengeGame.MAX_WINS
        self.fields["wins"].widget.attrs["min"] = 0
        self.fields["wins"].widget.attrs["max"] = WinChallengeGame.MAX_WINS
        self.fields["target_wins"].min_value = 1
        self.fields["target_wins"].max_value = WinChallengeGame.MAX_WINS
        self.fields["target_wins"].widget.attrs["min"] = 1
        self.fields["target_wins"].widget.attrs["max"] = WinChallengeGame.MAX_WINS

    def clean_name(self):
        return self.cleaned_data["name"].strip()


class SpotifyOverlayForm(forms.ModelForm):
    """Overlay settings plus the JSON layout maintained by the visual editor."""

    ALLOWED_ELEMENT_TYPES = {
        "title",
        "artist",
        "album",
        "artwork",
        "progress",
        "elapsed",
        "duration",
        "status",
        "queue",
    }
    ELEMENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
    elements = forms.CharField(widget=forms.HiddenInput(attrs={"data-elements-input": ""}))

    class Meta:
        model = SpotifyOverlay
        fields = (
            "name",
            "canvas_width",
            "canvas_height",
            "background_color",
            "background_opacity",
            "border_color",
            "border_width",
            "corner_radius",
            "elements",
            "font_family",
            "font_asset",
            "logo_asset",
            "background_asset",
            "accent_from_cover",
            "scroll_long_text",
            "show_only_on_change",
            "visible_seconds",
            "hide_when_paused",
        )
        labels = {
            "name": _("Overlay name"),
            "canvas_width": _("Overlay width"),
            "canvas_height": _("Overlay height"),
            "background_color": _("Background color"),
            "background_opacity": _("Background opacity"),
            "border_color": _("Border color"),
            "border_width": _("Border width"),
            "corner_radius": _("Corner radius"),
            "accent_from_cover": _("Take the accent color from the cover"),
            "scroll_long_text": _("Scroll long titles"),
            "show_only_on_change": _("Show only when the song changes"),
            "visible_seconds": _("Visible for (seconds)"),
            "hide_when_paused": _("Hide while paused"),
        }
        help_texts = {
            "accent_from_cover": _("Colors the progress bar, status and border."),
        }
        widgets = {
            "name": forms.TextInput(
                attrs={"class": BASE_INPUT_CLASS, "placeholder": _("Spotify-Overlay")}
            ),
            "canvas_width": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 240, "max": 1920, "step": 1}
            ),
            "canvas_height": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 120, "max": 1080, "step": 1}
            ),
            "background_color": ColorInput(),
            "background_opacity": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 100, "step": 1}
            ),
            "border_color": ColorInput(),
            "border_width": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 24, "step": 1}
            ),
            "corner_radius": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 80, "step": 1}
            ),
            "visible_seconds": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 3, "max": 60, "step": 1}
            ),
        }

    def __init__(self, *args, **kwargs):
        asset_owner = kwargs.pop("asset_owner", None)
        super().__init__(*args, **kwargs)
        _configure_branding_fields(self, asset_owner)
        self.fields["name"].required = False
        self.fields["visible_seconds"].required = False

        limits = {
            "canvas_width": (240, 1920),
            "canvas_height": (120, 1080),
            "background_opacity": (0, 100),
            "border_width": (0, 24),
            "corner_radius": (0, 80),
        }
        for field_name, (minimum, maximum) in limits.items():
            self.fields[field_name].min_value = minimum
            self.fields[field_name].max_value = maximum
            self.fields[field_name].widget.attrs["min"] = minimum
            self.fields[field_name].widget.attrs["max"] = maximum

        if not self.is_bound:
            self.initial["elements"] = json.dumps(
                self.instance.elements,
                ensure_ascii=False,
                separators=(",", ":"),
            )

    def clean_name(self):
        return self.cleaned_data["name"].strip() or "Spotify-Overlay"

    def clean_visible_seconds(self):
        # Drafts saved before this field existed do not send it.
        return self.cleaned_data["visible_seconds"] or self.instance.visible_seconds

    def clean_font_family(self):
        return _selected_font_family(self)

    def clean_elements(self):
        try:
            raw_elements = json.loads(self.cleaned_data["elements"])
        except (TypeError, ValueError, json.JSONDecodeError) as error:
            raise forms.ValidationError(_("The element layout is invalid.")) from error

        if not isinstance(raw_elements, list):
            raise forms.ValidationError(_("The element layout must be a list."))

        if len(raw_elements) > 30:
            raise forms.ValidationError(_("A maximum of 30 elements is allowed."))

        normalized = []
        used_ids = set()

        for raw_element in raw_elements:
            if not isinstance(raw_element, dict):
                raise forms.ValidationError(_("Every overlay element must be an object."))

            element_id = str(raw_element.get("id", ""))
            element_type = str(raw_element.get("type", ""))

            if not self.ELEMENT_ID_PATTERN.fullmatch(element_id) or element_id in used_ids:
                raise forms.ValidationError(_("Every overlay element needs a unique valid ID."))

            if element_type not in self.ALLOWED_ELEMENT_TYPES:
                raise forms.ValidationError(_("An unknown Spotify element was submitted."))

            used_ids.add(element_id)
            element = {
                "id": element_id,
                "type": element_type,
                "x": self._integer_value(raw_element, "x", 0, 1920),
                "y": self._integer_value(raw_element, "y", 0, 1080),
                "width": self._integer_value(raw_element, "width", 24, 1920),
                "height": self._integer_value(raw_element, "height", 8, 1080),
                "font_size": self._integer_value(raw_element, "font_size", 8, 120),
                "border_radius": self._integer_value(raw_element, "border_radius", 0, 200),
                "color": self._color_value(raw_element, "color"),
                "background_color": self._color_value(raw_element, "background_color"),
            }
            normalized.append(element)

        return normalized

    @staticmethod
    def _integer_value(element, key, minimum, maximum):
        try:
            value = int(element.get(key))
        except (TypeError, ValueError) as error:
            raise forms.ValidationError(_("Element values must be whole numbers.")) from error

        if not minimum <= value <= maximum:
            raise forms.ValidationError(
                _("An element value is outside the allowed range."),
            )

        return value

    @staticmethod
    def _color_value(element, key):
        value = str(element.get(key, ""))

        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            raise forms.ValidationError(_("Every element color must be a valid hex color."))

        return value.lower()


class ScoreOverlayForm(forms.ModelForm):
    """Score HUD settings plus the JSON layout maintained by the visual editor."""

    ALLOWED_ELEMENT_TYPES = {
        "participant_image",
        "participant_name",
        "participant_score",
    }
    ELEMENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
    PARTICIPANT_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
    TEXT_ALIGN_CHOICES = {"left", "center", "right"}
    elements = forms.CharField(widget=forms.HiddenInput(attrs={"data-elements-input": ""}))

    class Meta:
        model = ScoreOverlay
        fields = (
            "name",
            "layout_mode",
            "canvas_width",
            "canvas_height",
            "background_color",
            "background_opacity",
            "border_color",
            "border_width",
            "corner_radius",
            "allow_negative_scores",
            "elements",
            "font_family",
            "font_asset",
            "logo_asset",
            "background_asset",
        )
        labels = {
            "name": _("Overlay name"),
            "canvas_width": _("Overlay width"),
            "canvas_height": _("Overlay height"),
            "background_color": _("Background color"),
            "background_opacity": _("Background opacity"),
            "border_color": _("Border color"),
            "border_width": _("Border width"),
            "corner_radius": _("Corner radius"),
            "allow_negative_scores": _("Allow negative scores"),
        }
        help_texts = {
            "background_opacity": _("0 is transparent, 100 is fully opaque."),
            "allow_negative_scores": _("When disabled, minus buttons stop at 0."),
        }
        widgets = {
            "name": forms.TextInput(
                attrs={"class": BASE_INPUT_CLASS, "placeholder": _("Score HUD")}
            ),
            "layout_mode": forms.HiddenInput(attrs={"data-layout-mode-input": ""}),
            "canvas_width": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 320, "max": 1920, "step": 1}
            ),
            "canvas_height": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 140, "max": 1080, "step": 1}
            ),
            "background_color": ColorInput(),
            "background_opacity": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 100, "step": 1}
            ),
            "border_color": ColorInput(),
            "border_width": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 24, "step": 1}
            ),
            "corner_radius": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 80, "step": 1}
            ),
        }

    def __init__(self, *args, **kwargs):
        asset_owner = kwargs.pop("asset_owner", None)
        super().__init__(*args, **kwargs)
        _configure_branding_fields(self, asset_owner)
        self.fields["name"].required = False

        limits = {
            "canvas_width": (320, 1920),
            "canvas_height": (140, 1080),
            "background_opacity": (0, 100),
            "border_width": (0, 24),
            "corner_radius": (0, 80),
        }
        for field_name, (minimum, maximum) in limits.items():
            self.fields[field_name].min_value = minimum
            self.fields[field_name].max_value = maximum
            self.fields[field_name].widget.attrs["min"] = minimum
            self.fields[field_name].widget.attrs["max"] = maximum

        if not self.is_bound:
            self.initial["elements"] = json.dumps(
                self.instance.elements,
                ensure_ascii=False,
                separators=(",", ":"),
            )

    def clean_name(self):
        return self.cleaned_data["name"].strip() or "Score HUD"

    def clean_font_family(self):
        return _selected_font_family(self)

    def clean_elements(self):
        try:
            raw_elements = json.loads(self.cleaned_data["elements"])
        except (TypeError, ValueError, json.JSONDecodeError) as error:
            raise forms.ValidationError(_("The element layout is invalid.")) from error

        if not isinstance(raw_elements, list):
            raise forms.ValidationError(_("The element layout must be a list."))

        if len(raw_elements) > ScoreOverlay.MAX_PARTICIPANTS * 3:
            raise forms.ValidationError(_("A maximum of 24 elements is allowed."))

        normalized = []
        used_ids = set()

        for raw_element in raw_elements:
            if not isinstance(raw_element, dict):
                raise forms.ValidationError(_("Every overlay element must be an object."))

            element_id = str(raw_element.get("id", ""))
            element_type = str(raw_element.get("type", ""))
            participant_id = str(raw_element.get("participant_id", ""))

            if not self.ELEMENT_ID_PATTERN.fullmatch(element_id) or element_id in used_ids:
                raise forms.ValidationError(_("Every overlay element needs a unique valid ID."))

            if element_type not in self.ALLOWED_ELEMENT_TYPES:
                raise forms.ValidationError(_("An unknown score element was submitted."))

            if not self.PARTICIPANT_ID_PATTERN.fullmatch(participant_id):
                raise forms.ValidationError(_("Every score element needs a participant."))

            used_ids.add(element_id)
            normalized.append(
                {
                    "id": element_id,
                    "type": element_type,
                    "participant_id": participant_id,
                    "x": self._integer_value(raw_element, "x", 0, 1920),
                    "y": self._integer_value(raw_element, "y", 0, 1080),
                    "width": self._integer_value(raw_element, "width", 24, 1920),
                    "height": self._integer_value(raw_element, "height", 8, 1080),
                    "font_size": self._integer_value(raw_element, "font_size", 8, 160),
                    "border_radius": self._integer_value(raw_element, "border_radius", 0, 200),
                    "color": self._color_value(raw_element, "color"),
                    "background_color": self._color_value(raw_element, "background_color"),
                    "text_align": self._text_align_value(raw_element),
                }
            )

        return normalized

    @staticmethod
    def _integer_value(element, key, minimum, maximum):
        try:
            value = int(element.get(key))
        except (TypeError, ValueError) as error:
            raise forms.ValidationError(_("Element values must be whole numbers.")) from error

        if not minimum <= value <= maximum:
            raise forms.ValidationError(_("An element value is outside the allowed range."))

        return value

    @staticmethod
    def _color_value(element, key):
        value = str(element.get(key, ""))

        if not re.fullmatch(r"#[0-9A-Fa-f]{6}", value):
            raise forms.ValidationError(_("Every element color must be a valid hex color."))

        return value.lower()

    def _text_align_value(self, element):
        value = str(element.get("text_align", "center"))
        return value if value in self.TEXT_ALIGN_CHOICES else "center"


class ScoreOverlayCreateForm(ScoreOverlayForm):
    player_one_name = forms.CharField(
        label=_("Player 1"),
        max_length=120,
        widget=forms.TextInput(
            attrs={
                "class": BASE_INPUT_CLASS,
                "placeholder": _("Player 1"),
                "autocomplete": "off",
            }
        ),
    )
    player_two_name = forms.CharField(
        label=_("Player 2"),
        max_length=120,
        widget=forms.TextInput(
            attrs={
                "class": BASE_INPUT_CLASS,
                "placeholder": _("Player 2"),
                "autocomplete": "off",
            }
        ),
    )

    class Meta(ScoreOverlayForm.Meta):
        fields = (
            "name",
            "player_one_name",
            "player_two_name",
            "layout_mode",
            "canvas_width",
            "canvas_height",
            "background_color",
            "background_opacity",
            "border_color",
            "border_width",
            "corner_radius",
            "allow_negative_scores",
            "elements",
            "font_family",
            "font_asset",
            "logo_asset",
            "background_asset",
        )

    def clean_player_one_name(self):
        return self.cleaned_data["player_one_name"].strip()

    def clean_player_two_name(self):
        return self.cleaned_data["player_two_name"].strip()


class ScoreParticipantForm(forms.ModelForm):
    class Meta:
        model = ScoreParticipant
        fields = ("name", "accent_color", "image_asset")
        labels = {
            "name": _("Name"),
            "accent_color": _("Color"),
            "image_asset": _("Image"),
        }
        widgets = {
            "name": forms.TextInput(
                attrs={
                    "class": BASE_INPUT_CLASS,
                    "placeholder": _("Player or team"),
                    "autocomplete": "off",
                }
            ),
            "accent_color": ColorInput(),
        }

    def __init__(self, *args, owner=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.owner = owner
        assets = (
            OverlayAsset.objects.filter(owner=owner, kind=OverlayAsset.KIND_IMAGE)
            if owner and owner.is_authenticated
            else OverlayAsset.objects.none()
        )
        self.fields["image_asset"].queryset = assets
        self.fields["image_asset"].required = False
        self.fields["image_asset"].empty_label = _("No image")
        self.fields["image_asset"].widget = OverlayAssetSelect(
            attrs={"class": SELECT_CLASS},
            choices=self.fields["image_asset"].choices,
        )
        # The fields sit inside the HUD form, which has a "name" too. An empty form attribute
        # detaches them, so saving the HUD does not send them. score.js posts them itself.
        for field in self.fields.values():
            field.widget.attrs["form"] = ""

    def clean_name(self):
        return self.cleaned_data["name"].strip()


class TwitchGoalOverlayForm(forms.ModelForm):
    """Twitch goal settings and the JSON layout maintained by the canvas editor."""

    ALLOWED_ELEMENT_TYPES = {
        "title",
        "channel_name",
        "channel_avatar",
        "current",
        "target",
        "progress_text",
        "percentage",
        "remaining",
        "progress_bar",
        "progress_ring",
        "logo",
        "icon",
    }
    ELEMENT_ID_PATTERN = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
    elements = forms.CharField(widget=forms.HiddenInput(attrs={"data-elements-input": ""}))

    class Meta:
        model = TwitchGoalOverlay
        fields = (
            "name",
            "title",
            "goal_type",
            "subscription_metric",
            "progress_mode",
            "target_value",
            "layout_mode",
            "canvas_width",
            "canvas_height",
            "background_color",
            "background_opacity",
            "text_color",
            "accent_color",
            "secondary_color",
            "track_color",
            "border_color",
            "border_width",
            "corner_radius",
            "use_gradient",
            "shadow_enabled",
            "number_prefix",
            "number_suffix",
            "elements",
            "animation_type",
            "animation_duration",
            "animation_intensity",
            "animation_primary_color",
            "animation_secondary_color",
            "sound_type",
            "sound_volume",
            "font_family",
            "font_asset",
            "logo_asset",
            "background_asset",
        )
        labels = {
            "name": _("Overlay name"),
            "title": _("Goal title"),
            "goal_type": _("Goal type"),
            "subscription_metric": _("Subscription value"),
            "progress_mode": _("Counting mode"),
            "target_value": _("Target value"),
            "layout_mode": _("Layout"),
            "canvas_width": _("Canvas width"),
            "canvas_height": _("Canvas height"),
            "background_color": _("Background color"),
            "background_opacity": _("Background opacity"),
            "text_color": _("Text color"),
            "accent_color": _("Accent color"),
            "secondary_color": _("Secondary color"),
            "track_color": _("Progress track color"),
            "border_color": _("Border color"),
            "border_width": _("Border width"),
            "corner_radius": _("Corner radius"),
            "use_gradient": _("Use progress gradient"),
            "shadow_enabled": _("Show shadow"),
            "number_prefix": _("Number prefix"),
            "number_suffix": _("Number suffix"),
            "animation_type": _("Goal animation"),
            "animation_duration": _("Animation duration"),
            "animation_intensity": _("Animation intensity"),
            "animation_primary_color": _("Animation primary color"),
            "animation_secondary_color": _("Animation secondary color"),
            "sound_type": _("Celebration sound"),
            "sound_volume": _("Sound volume"),
        }
        widgets = {
            "name": forms.TextInput(attrs={"class": BASE_INPUT_CLASS}),
            "title": forms.TextInput(attrs={"class": BASE_INPUT_CLASS}),
            "goal_type": forms.Select(attrs={"class": SELECT_CLASS, "data-goal-type": ""}),
            "subscription_metric": forms.Select(
                attrs={"class": SELECT_CLASS, "data-subscription-metric": ""}
            ),
            "progress_mode": forms.Select(attrs={"class": SELECT_CLASS, "data-progress-mode": ""}),
            "target_value": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 1, "max": 999999999999}
            ),
            "layout_mode": forms.Select(attrs={"class": SELECT_CLASS, "data-layout-mode": ""}),
            "canvas_width": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 240, "max": 1920}
            ),
            "canvas_height": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 100, "max": 1080}
            ),
            "background_color": ColorInput(),
            "background_opacity": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 100}
            ),
            "text_color": ColorInput(),
            "accent_color": ColorInput(),
            "secondary_color": ColorInput(),
            "track_color": ColorInput(),
            "border_color": ColorInput(),
            "border_width": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 24}
            ),
            "corner_radius": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 100}
            ),
            "number_prefix": forms.TextInput(attrs={"class": BASE_INPUT_CLASS}),
            "number_suffix": forms.TextInput(attrs={"class": BASE_INPUT_CLASS}),
            "animation_type": forms.Select(
                attrs={"class": SELECT_CLASS, "data-animation-type": ""}
            ),
            "animation_duration": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 1, "max": 10}
            ),
            "animation_intensity": forms.Select(attrs={"class": SELECT_CLASS}),
            "animation_primary_color": ColorInput(),
            "animation_secondary_color": ColorInput(),
            "sound_type": forms.Select(attrs={"class": SELECT_CLASS, "data-sound-type": ""}),
            "sound_volume": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 100}
            ),
        }

    def __init__(self, *args, **kwargs):
        asset_owner = kwargs.pop("asset_owner", None)
        super().__init__(*args, **kwargs)
        _configure_branding_fields(self, asset_owner)
        self.fields["name"].required = False
        self.fields["title"].required = False
        self.fields["number_prefix"].required = False
        self.fields["number_suffix"].required = False
        self._original_definition = (
            (
                self.instance.goal_type,
                self.instance.subscription_metric,
                self.instance.progress_mode,
                self.instance.target_value,
            )
            if self.instance.pk
            else None
        )
        if not self.is_bound:
            self.initial["elements"] = json.dumps(
                self.instance.elements,
                ensure_ascii=False,
                separators=(",", ":"),
            )

    def clean_name(self):
        return self.cleaned_data["name"].strip() or "Twitch Goal"

    def clean_title(self):
        return self.cleaned_data["title"].strip()

    def clean_number_prefix(self):
        return self.cleaned_data["number_prefix"].strip()

    def clean_number_suffix(self):
        return self.cleaned_data["number_suffix"].strip()

    def clean_font_family(self):
        return _selected_font_family(self)

    @staticmethod
    def _integer(element, field, minimum, maximum, default):
        try:
            value = int(element.get(field, default))
        except (TypeError, ValueError):
            value = default
        return max(minimum, min(value, maximum))

    def clean_elements(self):
        try:
            raw_elements = json.loads(self.cleaned_data["elements"])
        except (TypeError, ValueError, json.JSONDecodeError) as error:
            raise forms.ValidationError(_("The element layout is invalid.")) from error
        if not isinstance(raw_elements, list) or len(raw_elements) > 30:
            raise forms.ValidationError(_("The element layout must contain at most 30 items."))
        normalized = []
        used_ids = set()
        for raw in raw_elements:
            if not isinstance(raw, dict):
                raise forms.ValidationError(_("Every overlay element must be an object."))
            element_id = str(raw.get("id", ""))
            element_type = str(raw.get("type", ""))
            if not self.ELEMENT_ID_PATTERN.fullmatch(element_id) or element_id in used_ids:
                raise forms.ValidationError(_("Every overlay element needs a unique valid ID."))
            if element_type not in self.ALLOWED_ELEMENT_TYPES:
                raise forms.ValidationError(_("An unknown goal element was submitted."))
            used_ids.add(element_id)
            normalized.append(
                {
                    "id": element_id,
                    "type": element_type,
                    "x": self._integer(raw, "x", 0, 1920, 0),
                    "y": self._integer(raw, "y", 0, 1080, 0),
                    "width": self._integer(raw, "width", 20, 1920, 120),
                    "height": self._integer(raw, "height", 16, 1080, 40),
                    "font_size": self._integer(raw, "font_size", 8, 160, 20),
                    "font_weight": self._integer(raw, "font_weight", 100, 900, 700),
                    "color": self._normalize_color(raw.get("color"), "#ffffff"),
                    "background_color": self._normalize_color(
                        raw.get("background_color"), "#27213f"
                    ),
                    "border_radius": self._integer(raw, "border_radius", 0, 999, 12),
                    "text_align": raw.get("text_align")
                    if raw.get("text_align") in {"left", "center", "right"}
                    else "left",
                    "z_index": self._integer(raw, "z_index", 0, 100, 1),
                    "visible": raw.get("visible", True) is not False,
                    "stroke_width": self._integer(raw, "stroke_width", 2, 30, 9),
                }
            )
        return normalized

    @staticmethod
    def _normalize_color(value, default):
        value = str(value or "")
        return value.lower() if re.fullmatch(r"#[0-9A-Fa-f]{6}", value) else default

    def clean(self):
        cleaned = super().clean()
        layout = cleaned.get("layout_mode")
        if layout in GOAL_LAYOUT_DIMENSIONS and layout != TwitchGoalOverlay.LAYOUT_CUSTOM:
            width, height = GOAL_LAYOUT_DIMENSIONS[layout]
            cleaned["canvas_width"] = width
            cleaned["canvas_height"] = height
        if cleaned.get("goal_type") == TwitchGoalOverlay.GOAL_FOLLOWERS:
            cleaned["subscription_metric"] = TwitchGoalOverlay.METRIC_SUBSCRIPTIONS
        return cleaned

    def save(self, commit=True):
        instance = super().save(commit=False)
        new_definition = (
            instance.goal_type,
            instance.subscription_metric,
            instance.progress_mode,
            instance.target_value,
        )
        if self._original_definition is not None and new_definition != self._original_definition:
            instance.goal_revision += 1
            instance.campaign_baseline = None
            instance.last_observed_progress = None
            instance.completed_at = None
        if commit:
            instance.save()
            self._save_m2m()
        return instance


class TimerOverlayForm(OverlayLayoutFormMixin, forms.ModelForm):
    """Settings and design form for countdown and stopwatch overlays."""

    duration_hours = forms.IntegerField(
        label=_("Hours"),
        min_value=0,
        max_value=99,
        widget=forms.NumberInput(attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 99, "step": 1}),
    )
    duration_minutes = forms.IntegerField(
        label=_("Minutes"),
        min_value=0,
        max_value=59,
        widget=forms.NumberInput(attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 59, "step": 1}),
    )
    duration_seconds_part = forms.IntegerField(
        label=_("Seconds"),
        min_value=0,
        max_value=59,
        widget=forms.NumberInput(attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 59, "step": 1}),
    )

    class Meta:
        model = TimerOverlay
        fields = (
            "name",
            "label",
            "mode",
            "duration_hours",
            "duration_minutes",
            "duration_seconds_part",
            "subathon_enabled",
            "subscription_seconds",
            "gift_seconds",
            "bits_seconds",
            "end_text",
            "end_effect",
            "design_template",
            "background_color",
            "background_opacity",
            "text_color",
            "accent_color",
            "border_color",
            "border_width",
            "corner_radius",
            "overlay_width",
            "overlay_height",
            "label_text_size",
            "timer_text_size",
            "show_progress",
            "shadow_enabled",
            "layout_mode",
            "elements",
            "font_family",
            "font_asset",
            "logo_asset",
            "background_asset",
        )
        labels = {
            "name": _("Overlay name"),
            "label": _("Label"),
            "mode": _("Timer type"),
            "subathon_enabled": _("Twitch events extend the countdown"),
            "subscription_seconds": _("Seconds per subscription"),
            "gift_seconds": _("Seconds per gifted sub"),
            "bits_seconds": _("Seconds per 100 bits"),
            "end_text": _("Text at the end"),
            "end_effect": _("Effect at the end"),
            "design_template": _("Design template"),
            "background_color": _("Background color"),
            "background_opacity": _("Background opacity"),
            "text_color": _("Text color"),
            "accent_color": _("Accent color"),
            "border_color": _("Border color"),
            "border_width": _("Border width"),
            "corner_radius": _("Corner radius"),
            "overlay_width": _("Width"),
            "overlay_height": _("Height"),
            "label_text_size": _("Label text size"),
            "timer_text_size": _("Timer text size"),
            "show_progress": _("Show progress bar"),
            "shadow_enabled": _("Show shadow"),
        }
        help_texts = {
            "background_opacity": _("0 is transparent, 100 is fully opaque."),
            "label": _("Optional text displayed above the time."),
            "end_text": _("Replaces the label when the countdown reaches zero."),
        }
        widgets = {
            "name": forms.TextInput(
                attrs={"class": BASE_INPUT_CLASS, "placeholder": _("Stream Timer")}
            ),
            "label": forms.TextInput(
                attrs={"class": BASE_INPUT_CLASS, "placeholder": _("Starting soon")}
            ),
            "mode": forms.Select(attrs={"class": SELECT_CLASS}),
            **{
                name: forms.NumberInput(
                    attrs={
                        "class": BASE_INPUT_CLASS,
                        "min": 0,
                        "max": TimerOverlay.MAX_EVENT_SECONDS,
                        "step": 1,
                    }
                )
                for name in ("subscription_seconds", "gift_seconds", "bits_seconds")
            },
            "end_text": forms.TextInput(attrs={"class": BASE_INPUT_CLASS}),
            "end_effect": forms.Select(attrs={"class": SELECT_CLASS}),
            "design_template": forms.Select(attrs={"class": SELECT_CLASS}),
            "background_color": ColorInput(),
            "background_opacity": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 100, "step": 1}
            ),
            "text_color": ColorInput(),
            "accent_color": ColorInput(),
            "border_color": ColorInput(),
            "border_width": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 12, "step": 1}
            ),
            "corner_radius": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 64, "step": 1}
            ),
            "overlay_width": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 260, "max": 1200, "step": 1}
            ),
            "overlay_height": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 140, "max": 600, "step": 1}
            ),
            "label_text_size": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 10, "max": 40, "step": 1}
            ),
            "timer_text_size": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 36, "max": 160, "step": 1}
            ),
        }

    def __init__(self, *args, **kwargs):
        asset_owner = kwargs.pop("asset_owner", None)
        super().__init__(*args, **kwargs)
        _configure_branding_fields(self, asset_owner)
        self._configure_layout_fields()
        self.fields["name"].required = False
        self.fields["label"].required = False
        for name in ("subscription_seconds", "gift_seconds", "bits_seconds", "end_effect"):
            # Drafts saved before these fields existed do not send them.
            self.fields[name].required = False

        if not self.is_bound:
            hours, remainder = divmod(self.instance.duration_seconds, 3600)
            minutes, seconds = divmod(remainder, 60)
            self.initial.update(
                {
                    "duration_hours": hours,
                    "duration_minutes": minutes,
                    "duration_seconds_part": seconds,
                }
            )
            if self.instance.pk is None:
                self.initial["name"] = _("Stream Timer")
                self.initial["label"] = _("Starting soon")

    def clean_name(self):
        return self.cleaned_data["name"].strip() or "Stream Timer"

    def clean_font_family(self):
        return _selected_font_family(self)

    def clean_label(self):
        return self.cleaned_data["label"].strip()

    def clean(self):
        cleaned_data = super().clean()
        for name, empty in (
            ("subscription_seconds", 0),
            ("gift_seconds", 0),
            ("bits_seconds", 0),
            ("end_effect", TimerOverlay.END_NONE),
        ):
            if name in cleaned_data and cleaned_data[name] in (None, ""):
                sent = self.add_prefix(name) in self.data
                cleaned_data[name] = empty if sent else getattr(self.instance, name)
        duration_parts = (
            cleaned_data.get("duration_hours"),
            cleaned_data.get("duration_minutes"),
            cleaned_data.get("duration_seconds_part"),
        )

        if any(value is None for value in duration_parts):
            return cleaned_data

        hours, minutes, seconds = duration_parts
        duration_seconds = (hours * 3600) + (minutes * 60) + seconds

        if duration_seconds < 1:
            self.add_error(
                "duration_seconds_part",
                _("The timer duration must be at least one second."),
            )
        elif duration_seconds > TimerOverlay.MAX_SECONDS:
            self.add_error(
                "duration_hours",
                _("The timer duration must be shorter than 100 hours."),
            )
        else:
            cleaned_data["duration_total_seconds"] = duration_seconds

        return cleaned_data

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.duration_seconds = self.cleaned_data["duration_total_seconds"]
        limit = instance.limit_seconds
        elapsed = instance.elapsed_seconds()

        if elapsed >= limit:
            instance.accumulated_seconds = limit
            instance.is_running = False
            instance.started_at = None
        elif instance.accumulated_seconds > limit:
            instance.accumulated_seconds = limit

        if commit:
            update_fields = None
            if instance.pk:
                # Leave out the added time: a Twitch event may have extended it since the load.
                update_fields = [
                    field.name
                    for field in instance._meta.concrete_fields
                    if field.name not in {"id", "bonus_seconds"}
                ]
            instance.save(update_fields=update_fields)
            self._save_m2m()

        return instance


class SceneOverlayForm(forms.ModelForm):
    """Texts, countdowns and design for the Starting Soon / BRB / Ending scenes."""

    class Meta:
        model = SceneOverlay
        fields = (
            "name",
            "starting_headline",
            "starting_message",
            "starting_countdown_minutes",
            "brb_headline",
            "brb_message",
            "brb_countdown_minutes",
            "ending_headline",
            "ending_message",
            "design_template",
            "background_color",
            "background_opacity",
            "text_color",
            "accent_color",
            "border_color",
            "border_width",
            "corner_radius",
            "headline_text_size",
            "message_text_size",
            "shadow_enabled",
            "font_family",
            "font_asset",
            "logo_asset",
            "background_asset",
        )
        labels = {
            "name": _("Overlay name"),
            "starting_headline": _("Headline"),
            "starting_message": _("Message"),
            "starting_countdown_minutes": _("Countdown in minutes"),
            "brb_headline": _("Headline"),
            "brb_message": _("Message"),
            "brb_countdown_minutes": _("Countdown in minutes"),
            "ending_headline": _("Headline"),
            "ending_message": _("Message"),
            "design_template": _("Design template"),
            "background_color": _("Background color"),
            "background_opacity": _("Background opacity"),
            "text_color": _("Text color"),
            "accent_color": _("Accent color"),
            "border_color": _("Border color"),
            "border_width": _("Border width"),
            "corner_radius": _("Corner radius"),
            "headline_text_size": _("Headline text size"),
            "message_text_size": _("Message text size"),
            "shadow_enabled": _("Show shadow"),
        }
        help_texts = {
            "background_opacity": _("0 is transparent, 100 is fully opaque."),
            "starting_countdown_minutes": _("0 hides the countdown."),
            "brb_countdown_minutes": _("0 hides the countdown."),
        }
        widgets = {
            "name": forms.TextInput(
                attrs={"class": BASE_INPUT_CLASS, "placeholder": _("Stream Scenes")}
            ),
            "starting_headline": forms.TextInput(attrs={"class": BASE_INPUT_CLASS}),
            "starting_message": forms.TextInput(attrs={"class": BASE_INPUT_CLASS}),
            "starting_countdown_minutes": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 240, "step": 1}
            ),
            "brb_headline": forms.TextInput(attrs={"class": BASE_INPUT_CLASS}),
            "brb_message": forms.TextInput(attrs={"class": BASE_INPUT_CLASS}),
            "brb_countdown_minutes": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 240, "step": 1}
            ),
            "ending_headline": forms.TextInput(attrs={"class": BASE_INPUT_CLASS}),
            "ending_message": forms.TextInput(attrs={"class": BASE_INPUT_CLASS}),
            "design_template": forms.Select(attrs={"class": SELECT_CLASS}),
            "background_color": ColorInput(),
            "background_opacity": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 100, "step": 1}
            ),
            "text_color": ColorInput(),
            "accent_color": ColorInput(),
            "border_color": ColorInput(),
            "border_width": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 12, "step": 1}
            ),
            "corner_radius": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 64, "step": 1}
            ),
            "headline_text_size": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 32, "max": 180, "step": 1}
            ),
            "message_text_size": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 14, "max": 72, "step": 1}
            ),
        }

    TEXT_FIELDS = (
        "starting_headline",
        "starting_message",
        "brb_headline",
        "brb_message",
        "ending_headline",
        "ending_message",
    )

    def __init__(self, *args, **kwargs):
        asset_owner = kwargs.pop("asset_owner", None)
        super().__init__(*args, **kwargs)
        _configure_branding_fields(self, asset_owner)
        self.fields["name"].required = False
        for field_name in self.TEXT_FIELDS:
            self.fields[field_name].required = False

        if not self.is_bound and self.instance.pk is None:
            self.initial.update(
                {
                    "name": _("Stream Scenes"),
                    "starting_headline": _("Starting soon"),
                    "brb_headline": _("Be right back"),
                    "ending_headline": _("Thanks for watching"),
                }
            )

    def clean_name(self):
        return self.cleaned_data["name"].strip() or "Stream Scenes"

    def clean_font_family(self):
        return _selected_font_family(self)

    def clean(self):
        cleaned_data = super().clean()
        for field_name in self.TEXT_FIELDS:
            if field_name in cleaned_data:
                cleaned_data[field_name] = cleaned_data[field_name].strip()
        return cleaned_data


TWITCH_LOGIN_PATTERN = re.compile(r"^[a-z0-9_]{1,25}$")


class ChatOverlayForm(forms.ModelForm):
    """Channel, chat filters and message design for the Twitch chat overlay."""

    # Longer than the model field: pasted channel URLs are cleaned down to the bare login.
    channel = forms.CharField(
        label=_("Twitch channel"),
        help_text=_("The channel name from twitch.tv/name. No login needed."),
        max_length=200,
        required=False,
        widget=forms.TextInput(
            attrs={
                "class": BASE_INPUT_CLASS,
                "placeholder": "channelname",
                "autocomplete": "off",
                "spellcheck": "false",
            }
        ),
    )

    class Meta:
        model = ChatOverlay
        fields = (
            "name",
            "channel",
            "max_messages",
            "message_lifetime_seconds",
            "show_badges",
            "show_events",
            "hide_commands",
            "hidden_users",
            "enable_7tv",
            "enable_bttv",
            "enable_ffz",
            "design_template",
            "message_layout",
            "message_direction",
            "animation",
            "background_color",
            "background_opacity",
            "text_color",
            "accent_color",
            "use_twitch_name_colors",
            "name_color",
            "border_color",
            "border_width",
            "corner_radius",
            "font_size",
            "emote_size",
            "message_gap",
            "shadow_enabled",
            "font_family",
            "font_asset",
            "logo_asset",
            "background_asset",
        )
        labels = {
            "name": _("Overlay name"),
            "max_messages": _("Maximum visible messages"),
            "message_lifetime_seconds": _("Hide messages after seconds"),
            "show_badges": _("Show badges"),
            "show_events": _("Show subs, gifts and raids"),
            "hide_commands": _("Hide !commands"),
            "hidden_users": _("Hidden users"),
            "enable_7tv": _("7TV emotes"),
            "enable_bttv": _("BetterTTV emotes"),
            "enable_ffz": _("FrankerFaceZ emotes"),
            "design_template": _("Design template"),
            "message_layout": _("Message layout"),
            "message_direction": _("Message order"),
            "animation": _("Animation"),
            "background_color": _("Message background"),
            "background_opacity": _("Background opacity"),
            "text_color": _("Text color"),
            "accent_color": _("Accent color"),
            "use_twitch_name_colors": _("Use Twitch name colors"),
            "name_color": _("Name color"),
            "border_color": _("Border color"),
            "border_width": _("Border width"),
            "corner_radius": _("Corner radius"),
            "font_size": _("Text size"),
            "emote_size": _("Emote size"),
            "message_gap": _("Message spacing"),
            "shadow_enabled": _("Text shadow"),
        }
        help_texts = {
            "message_lifetime_seconds": _("0 keeps messages until newer ones push them out."),
            "hidden_users": _("Separate names with commas, for example bots."),
            "background_opacity": _("0 is transparent, 100 is fully opaque."),
            "name_color": _("Used when Twitch name colors are off or a user has none."),
        }
        widgets = {
            "name": forms.TextInput(
                attrs={"class": BASE_INPUT_CLASS, "placeholder": _("Twitch Chat")}
            ),
            "max_messages": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 1, "max": 100, "step": 1}
            ),
            "message_lifetime_seconds": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 600, "step": 1}
            ),
            "hidden_users": forms.TextInput(
                attrs={"class": BASE_INPUT_CLASS, "spellcheck": "false"}
            ),
            "design_template": forms.Select(attrs={"class": SELECT_CLASS}),
            "message_layout": forms.Select(attrs={"class": SELECT_CLASS}),
            "message_direction": forms.Select(attrs={"class": SELECT_CLASS}),
            "animation": forms.Select(attrs={"class": SELECT_CLASS}),
            "background_color": ColorInput(),
            "background_opacity": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 100, "step": 1}
            ),
            "text_color": ColorInput(),
            "accent_color": ColorInput(),
            "name_color": ColorInput(),
            "border_color": ColorInput(),
            "border_width": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 8, "step": 1}
            ),
            "corner_radius": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 32, "step": 1}
            ),
            "font_size": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 12, "max": 48, "step": 1}
            ),
            "emote_size": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 16, "max": 112, "step": 1}
            ),
            "message_gap": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 32, "step": 1}
            ),
        }

    def __init__(self, *args, **kwargs):
        asset_owner = kwargs.pop("asset_owner", None)
        super().__init__(*args, **kwargs)
        _configure_branding_fields(self, asset_owner)
        self.fields["name"].required = False

        if not self.is_bound and self.instance.pk is None:
            self.initial["name"] = _("Twitch Chat")

    def clean_name(self):
        return self.cleaned_data["name"].strip() or "Twitch Chat"

    def clean_channel(self):
        # Accept pasted channel URLs and "#name" / "@name" as well as the bare login.
        channel = self.cleaned_data["channel"].strip().lower()
        channel = re.sub(r"^(https?://)?(www\.|m\.)?twitch\.tv/", "", channel)
        channel = channel.strip("/").lstrip("#@")
        if channel and not TWITCH_LOGIN_PATTERN.match(channel):
            raise forms.ValidationError(
                _("Enter a Twitch channel name: letters, digits and underscores only.")
            )
        return channel

    def clean_hidden_users(self):
        logins = []
        for login in re.split(r"[\s,]+", self.cleaned_data["hidden_users"].lower()):
            login = login.lstrip("@")
            if not login:
                continue
            if not TWITCH_LOGIN_PATTERN.match(login):
                raise forms.ValidationError(
                    _("%(name)s is not a valid Twitch user name.") % {"name": login}
                )
            if login not in logins:
                logins.append(login)
        return ", ".join(logins)

    def clean_font_family(self):
        return _selected_font_family(self)


class RecentEventsOverlayForm(forms.ModelForm):
    """Shown event types, labels, layout and design of the "Latest events" overlay."""

    class Meta:
        model = RecentEventsOverlay
        fields = (
            "name",
            "show_follow",
            "show_subscription",
            "show_gift",
            "show_cheer",
            "show_raid",
            "follow_label",
            "subscription_label",
            "gift_label",
            "cheer_label",
            "raid_label",
            "show_icons",
            "layout",
            "design_template",
            "background_color",
            "background_opacity",
            "text_color",
            "accent_color",
            "border_color",
            "border_width",
            "corner_radius",
            "font_size",
            "shadow_enabled",
            "font_family",
            "font_asset",
            "logo_asset",
            "background_asset",
        )
        labels = {
            "name": _("Overlay name"),
            "show_follow": _("Follows"),
            "show_subscription": _("Subscriptions and resubs"),
            "show_gift": _("Gifted subs"),
            "show_cheer": _("Cheers"),
            "show_raid": _("Raids"),
            "follow_label": _("Label for follows"),
            "subscription_label": _("Label for subscriptions"),
            "gift_label": _("Label for gifted subs"),
            "cheer_label": _("Label for cheers"),
            "raid_label": _("Label for raids"),
            "show_icons": _("Show icons"),
            "layout": _("Layout"),
            "design_template": _("Design template"),
            "background_color": _("Background color"),
            "background_opacity": _("Background opacity"),
            "text_color": _("Text color"),
            "accent_color": _("Accent color"),
            "border_color": _("Border color"),
            "border_width": _("Border width"),
            "corner_radius": _("Corner radius"),
            "font_size": _("Text size"),
            "shadow_enabled": _("Text shadow"),
        }
        widgets = {
            "name": forms.TextInput(
                attrs={"class": BASE_INPUT_CLASS, "placeholder": _("Latest events")}
            ),
            "layout": forms.Select(attrs={"class": SELECT_CLASS}),
            "design_template": forms.Select(attrs={"class": SELECT_CLASS}),
            "background_color": ColorInput(),
            "text_color": ColorInput(),
            "accent_color": ColorInput(),
            "border_color": ColorInput(),
            **{
                name: forms.NumberInput(
                    attrs={"class": BASE_INPUT_CLASS, "min": minimum, "max": maximum, "step": 1}
                )
                for name, minimum, maximum in (
                    ("background_opacity", 0, 100),
                    ("border_width", 0, 8),
                    ("corner_radius", 0, 48),
                    ("font_size", 12, 60),
                )
            },
        }

    def __init__(self, *args, **kwargs):
        asset_owner = kwargs.pop("asset_owner", None)
        super().__init__(*args, **kwargs)
        _configure_branding_fields(self, asset_owner)
        self.fields["name"].required = False
        for kind, label in RecentEventsOverlay.DEFAULT_LABELS.items():
            self.fields[f"{kind}_label"].widget = forms.TextInput(
                attrs={"class": BASE_INPUT_CLASS, "maxlength": 40, "placeholder": label}
            )
        if not self.is_bound and self.instance.pk is None:
            self.initial["name"] = _("Latest events")

    def clean_name(self):
        return self.cleaned_data["name"].strip() or "Latest events"

    def clean_font_family(self):
        return _selected_font_family(self)


class ChatGameOverlayForm(forms.ModelForm):
    """Wheel, raffle and moderator commands. `command_choices` lists the owner's control actions."""

    class Meta:
        model = ChatGameOverlay
        fields = (
            "name",
            "channel",
            "mode",
            "title",
            "join_command",
            "draw_command",
            "reset_command",
            "max_entries",
            "spin_seconds",
            "remove_winner",
            "design_template",
            "background_color",
            "background_opacity",
            "text_color",
            "accent_color",
            "border_color",
            "border_width",
            "corner_radius",
            "font_size",
            "shadow_enabled",
            "font_family",
            "font_asset",
            "logo_asset",
            "background_asset",
        )
        labels = {
            "name": _("Overlay name"),
            "channel": _("Twitch channel"),
            "mode": _("Game"),
            "title": _("Title"),
            "join_command": _("Command to join"),
            "draw_command": _("Command to draw (moderators)"),
            "reset_command": _("Command to reset (moderators)"),
            "max_entries": _("Maximum number of entrants"),
            "spin_seconds": _("Seconds until the winner appears"),
            "remove_winner": _("Winners cannot win again until the reset"),
            "design_template": _("Design template"),
            "background_color": _("Background color"),
            "background_opacity": _("Background opacity"),
            "text_color": _("Text color"),
            "accent_color": _("Accent color"),
            "border_color": _("Border color"),
            "border_width": _("Border width"),
            "corner_radius": _("Corner radius"),
            "font_size": _("Text size"),
            "shadow_enabled": _("Text shadow"),
        }
        widgets = {
            **{
                name: forms.TextInput(attrs={"class": BASE_INPUT_CLASS})
                for name in (
                    "name",
                    "channel",
                    "title",
                    "join_command",
                    "draw_command",
                    "reset_command",
                )
            },
            "mode": forms.Select(attrs={"class": SELECT_CLASS}),
            "design_template": forms.Select(attrs={"class": SELECT_CLASS}),
            "background_color": ColorInput(),
            "text_color": ColorInput(),
            "accent_color": ColorInput(),
            "border_color": ColorInput(),
            **{
                name: forms.NumberInput(
                    attrs={"class": BASE_INPUT_CLASS, "min": minimum, "max": maximum, "step": 1}
                )
                for name, minimum, maximum in (
                    ("max_entries", 2, 1000),
                    ("spin_seconds", 2, 20),
                    ("background_opacity", 0, 100),
                    ("border_width", 0, 8),
                    ("corner_radius", 0, 48),
                    ("font_size", 12, 60),
                )
            },
        }

    def __init__(self, *args, **kwargs):
        asset_owner = kwargs.pop("asset_owner", None)
        command_choices = kwargs.pop("command_choices", ())
        super().__init__(*args, **kwargs)
        _configure_branding_fields(self, asset_owner)
        self.fields["name"].required = False
        if not self.is_bound and self.instance.pk is None:
            self.initial["name"] = _("Chat games")

        known = {value for _label, options in command_choices for value, _text in options}
        for index in range(ChatGameOverlay.MAX_COMMANDS):
            saved = self.instance.commands[index : index + 1]
            action = saved[0]["action"] if saved else ""
            # An action of a deleted overlay, player or game is shown as empty.
            usable = action in known
            self.fields[f"command_text_{index}"] = forms.CharField(
                label=_("Command"),
                required=False,
                max_length=25,
                validators=[chat_command_validator],
                initial=saved[0]["text"] if usable else "",
                widget=forms.TextInput(
                    attrs={"class": BASE_INPUT_CLASS, "placeholder": "" if index else "!win"}
                ),
            )
            self.fields[f"command_action_{index}"] = forms.ChoiceField(
                label=_("Action"),
                required=False,
                choices=[("", _("No action")), *command_choices],
                initial=action if usable else "",
                widget=forms.Select(attrs={"class": SELECT_CLASS}),
            )

    @property
    def command_rows(self):
        return [
            (self[f"command_text_{index}"], self[f"command_action_{index}"])
            for index in range(ChatGameOverlay.MAX_COMMANDS)
        ]

    def clean_name(self):
        return self.cleaned_data["name"].strip() or "Chat games"

    clean_channel = ChatOverlayForm.clean_channel

    def clean_font_family(self):
        return _selected_font_family(self)

    def clean(self):
        cleaned = super().clean()
        taken = set()
        for name in ("join_command", "draw_command", "reset_command"):
            command = (cleaned.get(name) or "").lower()
            if command and command in taken:
                self.add_error(name, _("This command is already used."))
            taken.add(command)
            cleaned[name] = command

        # Restores and imports carry no commands: keep the ones the overlay already has.
        if "command_text_0" not in self.data:
            return cleaned
        commands = []
        for index in range(ChatGameOverlay.MAX_COMMANDS):
            text = (cleaned.get(f"command_text_{index}") or "").lower()
            action = cleaned.get(f"command_action_{index}")
            if not text or not action:
                continue
            if text in taken:
                self.add_error(f"command_text_{index}", _("This command is already used."))
            taken.add(text)
            commands.append({"text": text, "action": action})
        self.instance.commands = commands
        return cleaned


class TwitchAlertOverlayForm(forms.ModelForm):
    """Event filters, alert texts, sound and design for the Twitch alert overlay."""

    TEXT_FIELDS = ("follow_text", "subscription_text", "gift_text", "cheer_text", "raid_text")

    class Meta:
        model = TwitchAlertOverlay
        fields = (
            "name",
            "show_follows",
            "show_subscriptions",
            "show_gifts",
            "show_cheers",
            "show_raids",
            "minimum_bits",
            "minimum_raid_viewers",
            "show_user_message",
            "alert_duration_seconds",
            "follow_text",
            "subscription_text",
            "gift_text",
            "cheer_text",
            "raid_text",
            "design_template",
            "animation",
            "sound_type",
            "sound_volume",
            "background_color",
            "background_opacity",
            "text_color",
            "accent_color",
            "border_color",
            "border_width",
            "corner_radius",
            "font_size",
            "shadow_enabled",
            "font_family",
            "font_asset",
            "logo_asset",
            "background_asset",
            *TwitchAlertOverlay.MEDIA_ASSET_FIELDS,
        )
        labels = {
            "name": _("Overlay name"),
            "show_follows": _("Follows"),
            "show_subscriptions": _("Subscriptions and resubs"),
            "show_gifts": _("Gifted subs"),
            "show_cheers": _("Cheers"),
            "show_raids": _("Raids"),
            "minimum_bits": _("Minimum bits"),
            "minimum_raid_viewers": _("Minimum raid viewers"),
            "show_user_message": _("Show the viewer's message"),
            "alert_duration_seconds": _("Alert duration in seconds"),
            "follow_text": _("Follow text"),
            "subscription_text": _("Subscription text"),
            "gift_text": _("Gifted subs text"),
            "cheer_text": _("Cheer text"),
            "raid_text": _("Raid text"),
            "design_template": _("Design template"),
            "animation": _("Animation"),
            "sound_type": _("Alert sound"),
            "sound_volume": _("Volume"),
            "background_color": _("Background color"),
            "background_opacity": _("Background opacity"),
            "text_color": _("Text color"),
            "accent_color": _("Accent color"),
            "border_color": _("Border color"),
            "border_width": _("Border width"),
            "corner_radius": _("Corner radius"),
            "font_size": _("Text size"),
            "shadow_enabled": _("Text shadow"),
        }
        help_texts = {
            "background_opacity": _("0 is transparent, 100 is fully opaque."),
        }
        widgets = {
            "name": forms.TextInput(
                attrs={"class": BASE_INPUT_CLASS, "placeholder": _("Twitch Alerts")}
            ),
            "minimum_bits": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 1, "max": 1000000, "step": 1}
            ),
            "minimum_raid_viewers": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 1, "max": 1000000, "step": 1}
            ),
            "alert_duration_seconds": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 2, "max": 30, "step": 1}
            ),
            "design_template": forms.Select(attrs={"class": SELECT_CLASS}),
            "animation": forms.Select(attrs={"class": SELECT_CLASS}),
            "sound_type": forms.Select(attrs={"class": SELECT_CLASS}),
            "sound_volume": forms.NumberInput(
                attrs={"type": "range", "class": "yf-range", "min": 0, "max": 100, "step": 1}
            ),
            "background_color": ColorInput(),
            "background_opacity": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 100, "step": 1}
            ),
            "text_color": ColorInput(),
            "accent_color": ColorInput(),
            "border_color": ColorInput(),
            "border_width": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 8, "step": 1}
            ),
            "corner_radius": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 0, "max": 48, "step": 1}
            ),
            "font_size": forms.NumberInput(
                attrs={"class": BASE_INPUT_CLASS, "min": 16, "max": 72, "step": 1}
            ),
        }

    def __init__(self, *args, **kwargs):
        asset_owner = kwargs.pop("asset_owner", None)
        super().__init__(*args, **kwargs)
        _configure_branding_fields(self, asset_owner)
        self.fields["name"].required = False
        owner_assets = _owner_assets(asset_owner)
        for event_type in TwitchAlertOverlay.DEFAULT_TEXTS:
            for media, kind, label in (
                ("sound", OverlayAsset.KIND_AUDIO, _("Own sound")),
                ("image", OverlayAsset.KIND_IMAGE, _("Own image or GIF")),
            ):
                _configure_asset_field(
                    self.fields[f"{event_type}_{media}_asset"],
                    owner_assets.filter(kind=kind),
                    label,
                    {f"data-alert-{media}-field": event_type},
                )
        defaults = TwitchAlertOverlay.DEFAULT_TEXTS
        for field_name in self.TEXT_FIELDS:
            event_type = field_name.removesuffix("_text")
            self.fields[field_name].widget = forms.TextInput(
                attrs={
                    "class": BASE_INPUT_CLASS,
                    "placeholder": defaults[event_type],
                    "data-alert-text": event_type,
                    "data-default-text": defaults[event_type],
                }
            )
        self.fields["follow_text"].help_text = _(
            "Leave empty for the default text. {name} is the viewer, {amount} the months, "
            "subs, bits or raid viewers."
        )

        if not self.is_bound and self.instance.pk is None:
            self.initial["name"] = _("Twitch Alerts")

    def media_rows(self):
        return [
            {
                "type": event_type,
                "label": label,
                "fields": (
                    self[f"{event_type}_sound_asset"],
                    self[f"{event_type}_image_asset"],
                ),
            }
            for event_type, label in TwitchAlertEvent.TYPE_CHOICES
        ]

    def clean_name(self):
        return self.cleaned_data["name"].strip() or "Twitch Alerts"

    def clean_font_family(self):
        return _selected_font_family(self)
