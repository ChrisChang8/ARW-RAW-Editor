from __future__ import annotations

import customtkinter as ctk


WINDOW_GEOMETRY = "980x680"
WINDOW_MIN_SIZE = (860, 600)
WINDOW_ALPHA = 0.97

COLORS = {
    "bg": "#070707",
    "panel": "#0d0d0e",
    "panel_soft": "#111112",
    "step_section": "#0f0f10",
    "panel_hover": "#18181a",
    "border": "#303033",
    "border_active": "#f0f0f2",
    "border_done": "#55555a",
    "text": "#f3f3f3",
    "muted": "#b9b9bc",
    "dim": "#77777b",
    "card": "#141415",
    "card_idle": "#101011",
    "card_active": "#202022",
    "file_selected": "#b8f3df",
    "file_selected_hover": "#a5e8d0",
    "file_selected_text": "#052018",
    "card_done": "#151516",
    "badge_idle": "#0a0a0b",
    "badge_active": "#f1f1f2",
    "badge_done": "#d7d7d9",
    "badge_idle_border": "#3b3b3f",
    "log_bg": "#09090a",
    "log_text": "#d7d7d9",
    "progress_track": "#242426",
    "progress_fill": "#f2f2f2",
    "footer_border": "#202022",
    "modal_button_hover": "#222224",
}

LAYOUT = {
    "shell_pad": 16,
    "section_pad_x": 32,
    "header_pad_y": (30, 22),
    "steps_pad_y": (0, 16),
    "steps_height": 84,
    "step_card_height": 68,
    "step_card_pad": 8,
    "step_card_inner_y": 10,
    "step_title_gap": 0,
    "step_badge_size": 28,
    "progress_pad_y": (0, 18),
    "footer_outer_pad_y": (0, 16),
    "footer_pad_y": 14,
}

RADIUS = {
    "shell": 18,
    "section": 16,
    "bubble_section": 26,
    "step_card": 16,
    "badge": 14,
    "button": 10,
    "log": 12,
}

STEP_VISUALS = {
    "active": {
        "card_fg": COLORS["card_active"],
        "border": COLORS["border_active"],
        "badge_fg": COLORS["badge_active"],
        "badge_border": COLORS["badge_active"],
        "badge_text": "#050505",
        "title_text": COLORS["text"],
        "status_text": COLORS["text"],
    },
    "done": {
        "card_fg": COLORS["card_done"],
        "border": COLORS["border_done"],
        "badge_fg": COLORS["badge_done"],
        "badge_border": COLORS["badge_done"],
        "badge_text": "#070707",
        "title_text": COLORS["text"],
        "status_text": COLORS["muted"],
    },
    "idle": {
        "card_fg": COLORS["card_idle"],
        "border": COLORS["border"],
        "badge_fg": COLORS["badge_idle"],
        "badge_border": COLORS["badge_idle_border"],
        "badge_text": COLORS["dim"],
        "title_text": COLORS["muted"],
        "status_text": COLORS["dim"],
    },
}


def font(size: int, weight: str | None = None) -> ctk.CTkFont:
    if weight is None:
        return ctk.CTkFont(size=size)
    return ctk.CTkFont(size=size, weight=weight)
