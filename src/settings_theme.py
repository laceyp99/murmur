"""Signal look for the settings window: colors, widget theme, and slider."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import customtkinter as ctk
from PIL import Image, ImageDraw, ImageFilter, ImageTk

if TYPE_CHECKING:
    import tkinter as tk

# (light, dark) pairs, the form CustomTkinter resolves by appearance mode.
WINDOW = ("#E9EEF5", "#0A0E14")
PANEL = ("#F8FAFD", "#111823")
FIELD = ("#FFFFFF", "#0C121B")
RAISED = ("#E3EAF3", "#1A2433")
RAISED_HOVER = ("#D3DDEA", "#24324A")
LINE = ("#BCC8D8", "#2C3C52")
TRACK = ("#CBD5E3", "#243244")
TEXT = ("#16202E", "#E6EEF8")
DISABLED_TEXT = ("#8592A3", "#66758A")
ACCENT = ("#0B74B0", "#22B8F0")
ACCENT_HOVER = ("#095D8E", "#5CCDF7")
ON_ACCENT = ("#FFFFFF", "#04121B")
# The slider's fill runs from this blue into ACCENT, like the app logo.
_FILL_START = ("#2D5CF6", "#2D5CF6")

# The one action a screen leads with. Every other button stays neutral.
PRIMARY_BUTTON: dict[str, Any] = {
    "fg_color": ACCENT,
    "hover_color": ACCENT_HOVER,
    "text_color": ON_ACCENT,
    "border_width": 0,
}

_WIDGET_THEME: dict[str, dict[str, object]] = {
    "CTk": {"fg_color": WINDOW},
    "CTkToplevel": {"fg_color": WINDOW},
    "CTkFrame": {"corner_radius": 10, "fg_color": PANEL, "top_fg_color": PANEL},
    "CTkButton": {
        "corner_radius": 10,
        "border_width": 1,
        "border_color": LINE,
        "fg_color": RAISED,
        "hover_color": RAISED_HOVER,
        "text_color": TEXT,
        "text_color_disabled": DISABLED_TEXT,
    },
    "CTkLabel": {"text_color": TEXT},
    "CTkEntry": {
        "corner_radius": 10,
        "border_width": 1,
        "border_color": LINE,
        "fg_color": FIELD,
        "text_color": TEXT,
    },
    "CTkSwitch": {
        "fg_color": TRACK,
        "progress_color": ACCENT,
        "button_color": ("#4A5A6E", "#FFFFFF"),
        "button_hover_color": ("#364353", "#FFFFFF"),
        "text_color": TEXT,
        "text_color_disabled": DISABLED_TEXT,
    },
    "CTkOptionMenu": {
        "corner_radius": 10,
        "fg_color": RAISED,
        "button_color": RAISED,
        "button_hover_color": RAISED_HOVER,
        "text_color": TEXT,
        "text_color_disabled": DISABLED_TEXT,
    },
    "CTkSegmentedButton": {
        "corner_radius": 10,
        "fg_color": FIELD,
        "selected_color": ACCENT,
        "selected_hover_color": ACCENT_HOVER,
        "unselected_color": FIELD,
        "unselected_hover_color": RAISED,
        "text_color": TEXT,
    },
    "CTkScrollbar": {"button_color": LINE, "button_hover_color": DISABLED_TEXT},
    "DropdownMenu": {
        "fg_color": RAISED,
        "hover_color": RAISED_HOVER,
        "text_color": TEXT,
    },
    "CTkFont": {"family": "Segoe UI"},
}


def apply_theme() -> None:
    """Load CustomTkinter's base theme and lay the Signal colors over it."""
    ctk.set_default_color_theme("blue")
    for widget, values in _WIDGET_THEME.items():
        ctk.ThemeManager.theme[widget].update(values)


def style_selected_tab(tabs: ctk.CTkTabview) -> None:
    """Keep the selected tab readable on the accent color.

    CTkTabview has one text color for every tab, so set each button directly.
    """
    style_selected_segment(tabs._segmented_button)


def style_selected_segment(segments: ctk.CTkSegmentedButton) -> None:
    """Keep the selected segment readable on the accent color."""
    selected = segments.get()
    for name, button in segments._buttons_dict.items():
        button.configure(text_color=ON_ACCENT if name == selected else TEXT)


class SignalSlider(ctk.CTkSlider):
    """Horizontal slider with a gradient fill and a glowing ring as its thumb.

    CTkSlider keeps the value, variable, and mouse wheel behavior. The track is
    painted as one antialiased image because Tk canvases have no blur or alpha.
    """

    _HEIGHT = 34
    # Leaves room for the thumb's glow at both ends of the track.
    _INSET = 12
    _SUPERSAMPLE = 3

    def __init__(self, master: tk.Misc, **kwargs: Any) -> None:
        # Any: these are forwarded unchanged to CTkSlider's own options.
        super().__init__(master, height=self._HEIGHT, **kwargs)

    def _draw(self, no_color_updates: bool = False) -> None:
        width = round(self._apply_widget_scaling(self._current_width))
        height = round(self._apply_widget_scaling(self._current_height))
        inset = self._apply_widget_scaling(self._INSET)
        if width <= 2 * inset or height < 1:
            return
        image = self._render(width, height, inset)
        # Tk does not hold a reference, so the widget has to.
        self._photo = ImageTk.PhotoImage(image, master=self._canvas)
        self._canvas.configure(bg=self._apply_appearance_mode(self._bg_color))
        self._canvas.delete("all")
        self._canvas.create_image(0, 0, image=self._photo, anchor="nw")

    def _render(self, width: int, height: int, inset: float) -> Image.Image:
        scale = self._SUPERSAMPLE
        unit = self._apply_widget_scaling(1) * scale
        size = (width * scale, height * scale)
        left, right = inset * scale, size[0] - inset * scale
        middle = size[1] / 2
        thumb = left + self._value * (right - left)
        accent = self._apply_appearance_mode(
            ACCENT_HOVER if self._hover_state else ACCENT
        )
        background = self._apply_appearance_mode(self._bg_color)

        def bar(end: float) -> tuple[float, float, float, float]:
            return (left, middle - 2 * unit, end, middle + 2 * unit)

        def ring(radius: float) -> tuple[float, float, float, float]:
            reach = radius * unit
            return (thumb - reach, middle - reach, thumb + reach, middle + reach)

        glow = Image.new("L", size)
        draw = ImageDraw.Draw(glow)
        draw.rounded_rectangle(bar(thumb), 2 * unit, fill=90)
        draw.ellipse(ring(9), fill=150)
        # Blurring at the final size looks the same and costs far less.
        glow = glow.resize((width, height)).filter(
            ImageFilter.GaussianBlur(3 * unit / scale)
        )

        image = Image.new("RGB", size, background)
        image.paste(accent, (0, 0, *size), glow.resize(size))
        ImageDraw.Draw(image).rounded_rectangle(
            bar(right), 2 * unit, fill=self._apply_appearance_mode(TRACK)
        )

        filled = Image.new("L", size)
        ImageDraw.Draw(filled).rounded_rectangle(bar(thumb), 2 * unit, fill=255)
        # linear_gradient runs black to white downward; rotate it to run right.
        ramp = Image.linear_gradient("L").rotate(90)
        span = max(1, round(thumb - left))
        ramp = ramp.resize((span, size[1]))
        gradient = Image.new("RGB", size, self._apply_appearance_mode(_FILL_START))
        gradient.paste(accent, (round(left), 0), ramp)
        image.paste(gradient, (0, 0), filled)

        draw = ImageDraw.Draw(image)
        draw.ellipse(ring(8), fill=accent)
        draw.ellipse(ring(5), fill=self._apply_appearance_mode(FIELD))
        return image.resize((width, height), Image.Resampling.LANCZOS)

    def _clicked(self, event: tk.Event | None = None) -> None:
        """Put the thumb's center under the pointer, allowing for the inset."""
        if event is None or self._state != "normal":
            return
        x = self._reverse_widget_scaling(event.x)
        width = self._current_width - 2 * self._INSET
        if width > 0:
            self._update_value((x - self._INSET) / width)

    def _on_enter(self, event: tk.Event | int = 0) -> None:
        super()._on_enter(event)
        self._draw()

    def _on_leave(self, event: tk.Event | int = 0) -> None:
        super()._on_leave(event)
        self._draw()
