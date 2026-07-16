from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

import customtkinter as ctk

from raw_editor.ui.design import COLORS, RADIUS, font


@dataclass(frozen=True)
class SliderSpec:
    key: str
    label: str
    minimum: float
    maximum: float
    step: float


SLIDERS = (
    SliderSpec("exposure", "Exposure", -2.0, 3.0, 0.1),
    SliderSpec("highlight_recovery", "Highlights", 0.0, 1.0, 0.05),
    SliderSpec("brightness", "Brightness", 0.25, 4.0, 0.05),
    SliderSpec("temperature", "Temperature", 0.5, 2.0, 0.05),
    SliderSpec("tint", "Tint", 0.5, 2.0, 0.05),
    SliderSpec("gamma", "Gamma", 0.4, 2.4, 0.05),
    SliderSpec("chromatic_aberration_red", "CA Red", 0.95, 1.05, 0.005),
    SliderSpec("chromatic_aberration_blue", "CA Blue", 0.95, 1.05, 0.005),
    SliderSpec("contrast", "Contrast", 0.5, 2.0, 0.05),
    SliderSpec("saturation", "Saturation", 0.0, 2.0, 0.05),
    SliderSpec("sharpness", "Sharpness", 0.0, 3.0, 0.05),
)


def toolbar_button(parent: ctk.CTkFrame, text: str, command: Callable[[], None]) -> ctk.CTkButton:
    return ctk.CTkButton(
        parent,
        text=text,
        command=command,
        width=112,
        height=34,
        corner_radius=RADIUS["button"],
        fg_color=COLORS["card"],
        hover_color=COLORS["panel_hover"],
        border_width=1,
        border_color=COLORS["border"],
        text_color=COLORS["text"],
        font=font(13, "bold"),
    )


def icon_button(parent: ctk.CTkFrame, text: str, command: Callable[[], None]) -> ctk.CTkButton:
    return ctk.CTkButton(
        parent,
        text=text,
        command=command,
        width=34,
        height=30,
        corner_radius=RADIUS["button"],
        fg_color=COLORS["card"],
        hover_color=COLORS["panel_hover"],
        border_width=1,
        border_color=COLORS["border"],
        text_color=COLORS["text"],
        font=font(13, "bold"),
    )


def panel_button(parent: ctk.CTkFrame, text: str, command: Callable[[], None]) -> ctk.CTkButton:
    return ctk.CTkButton(
        parent,
        text=text,
        command=command,
        height=34,
        corner_radius=RADIUS["button"],
        fg_color=COLORS["card"],
        hover_color=COLORS["panel_hover"],
        border_width=1,
        border_color=COLORS["border"],
        text_color=COLORS["text"],
        font=font(13, "bold"),
    )


def format_value(value: float) -> str:
    return f"{value:.3f}".rstrip("0").rstrip(".")
