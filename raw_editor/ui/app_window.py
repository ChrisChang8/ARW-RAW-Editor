from __future__ import annotations

from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Any

import customtkinter as ctk
from PIL import Image, ImageTk

from raw_editor.domain import EditHistory, EditSettings
from raw_editor.export import BatchResult, ConversionResult, convert_batch, discover_arw_files
from raw_editor.imaging import render_preview
from raw_editor.imaging.preview_cache import (
    PreviewCacheKey,
    PreviewKind,
    PreviewRenderResult,
    PreviewRenderService,
    preview_warm_window,
)
from raw_editor.ui.controls import SLIDERS, SliderSpec, format_value, icon_button, panel_button
from raw_editor.ui.design import COLORS, RADIUS, font


PREVIEW_SIZE = (1100, 760)
PREVIEW_DEBOUNCE_MS = 250
PREVIEW_CACHE_ITEMS = 48
PREVIEW_WORKERS = 2
FILE_ROW_INITIAL_BATCH = 50
FILE_ROW_BATCH = 50
HISTORY_DEBOUNCE_MS = 550
ZOOM_MIN = 0.25
ZOOM_MAX = 4.0
ZOOM_STEP = 0.25
WHITE_BALANCE_OPTIONS = ("camera", "auto")
DEFAULT_FLOAT_TOLERANCE = 0.000001


class RawEditorApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()

        self.title("ARW RAW Editor")
        self.geometry("1280x820")
        self.minsize(1120, 700)
        self.configure(fg_color=COLORS["bg"])
        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.selected_files: list[Path] = []
        self.active_file: Path | None = None
        self.export_dir: Path | None = None
        self.histories: dict[Path, EditHistory] = {}
        self.clipboard_settings: EditSettings | None = None
        self.clipboard_source_file: Path | None = None
        self.compare_enabled = False
        self.preview_zoom = 1.0
        self.current_preview_image: Image.Image | None = None
        self.current_compare_original: Image.Image | None = None
        self.current_preview_path: Path | None = None
        self.preview_mode: str | None = None
        self.preview_views: list[dict[str, Any]] = []

        self.preview_queue: Queue[PreviewRenderResult] = Queue()
        self.preview_service = PreviewRenderService(
            self.preview_queue,
            render_preview,
            max_workers=PREVIEW_WORKERS,
            cache_items=PREVIEW_CACHE_ITEMS,
        )
        self.export_queue: Queue[ConversionResult | tuple[str, object]] = Queue()
        self.cancel_event = Event()
        self.preview_generation = 0
        self.preview_after_id: str | None = None
        self.file_list_after_id: str | None = None
        self.file_list_build_generation = 0
        self.history_after_id: str | None = None
        self.pending_history_base: EditSettings | None = None
        self.preview_photo: ImageTk.PhotoImage | None = None
        self.compare_left_photo: ImageTk.PhotoImage | None = None
        self.compare_right_photo: ImageTk.PhotoImage | None = None
        self.preview_image_refs: list[ImageTk.PhotoImage] = []
        self.export_total = 0
        self.export_done = 0
        self.controls_enabled = True
        self.syncing_controls = False

        self.file_rows: dict[Path, ctk.CTkFrame] = {}
        self.file_buttons: dict[Path, ctk.CTkButton] = {}
        self.file_copy_buttons: dict[Path, ctk.CTkButton] = {}
        self.file_paste_buttons: dict[Path, ctk.CTkButton] = {}
        self.file_export_vars: dict[Path, tk.BooleanVar] = {}
        self.slider_widgets: dict[str, ctk.CTkSlider] = {}
        self.entry_widgets: dict[str, ctk.CTkEntry] = {}
        self.entry_vars: dict[str, tk.StringVar] = {}
        self.widget_states: dict[str, str] = {}
        self.zoom_label_text = ""

        self._build_ui()
        self._bind_hotkeys()
        self._set_empty_state()
        self.after(100, self._process_queues)
        self.protocol("WM_DELETE_WINDOW", self._on_close)

    def _build_ui(self) -> None:
        self.grid_rowconfigure(1, weight=1)
        self.grid_columnconfigure(0, weight=1)

        title = ctk.CTkLabel(self, text="ARW RAW Editor", font=font(24, "bold"), text_color=COLORS["text"])
        title.grid(row=0, column=0, padx=18, pady=(14, 8), sticky="w")
        self._build_workspace(self)

    def _bind_hotkeys(self) -> None:
        self.bind_all("<Up>", lambda event: self._move_active_file(-1, event))
        self.bind_all("<Down>", lambda event: self._move_active_file(1, event))
        self.bind_all("s", self._select_active_file_for_export)
        self.bind_all("S", self._select_active_file_for_export)

    def _build_workspace(self, parent: ctk.CTkFrame) -> None:
        workspace = ctk.CTkFrame(parent, fg_color=COLORS["bg"], corner_radius=0)
        workspace.grid(row=1, column=0, padx=14, pady=(0, 14), sticky="nsew")
        workspace.grid_rowconfigure(0, weight=1)
        workspace.grid_columnconfigure(1, weight=1)

        self.file_panel = ctk.CTkFrame(workspace, width=280, fg_color=COLORS["panel"], corner_radius=RADIUS["section"])
        self.file_panel.grid(row=0, column=0, padx=(0, 12), sticky="nsew")
        self.file_panel.grid_propagate(False)
        self.file_panel.grid_columnconfigure(0, weight=1)
        self.file_panel.grid_rowconfigure(1, weight=1)
        file_header = ctk.CTkFrame(self.file_panel, fg_color="transparent")
        file_header.grid(row=0, column=0, padx=14, pady=(14, 8), sticky="ew")
        file_header.grid_columnconfigure(0, weight=1)
        self.files_title = ctk.CTkLabel(file_header, text="Files (0)", font=font(16, "bold"), text_color=COLORS["text"])
        self.files_title.grid(
            row=0, column=0, sticky="w"
        )
        self.reset_all_button = ctk.CTkButton(
            file_header,
            text="Reset",
            command=self._reset_all,
            width=58,
            height=30,
            corner_radius=RADIUS["button"],
            fg_color=COLORS["card"],
            hover_color=COLORS["panel_hover"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            font=font(12, "bold"),
        )
        self.reset_all_button.grid(row=0, column=1, padx=(4, 0), sticky="e")
        self.delete_button = ctk.CTkButton(
            file_header,
            text="Del",
            command=self._remove_checked_files,
            width=42,
            height=30,
            corner_radius=RADIUS["button"],
            fg_color=COLORS["card"],
            hover_color=COLORS["panel_hover"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            font=font(12, "bold"),
        )
        self.delete_button.grid(row=0, column=2, padx=(4, 0), sticky="e")
        self.source_button = icon_button(file_header, "+", self._select_source)
        self.source_button.grid(row=0, column=3, padx=(4, 0), sticky="e")
        self.file_list = ctk.CTkScrollableFrame(self.file_panel, fg_color="transparent", width=260, height=360)
        self.file_list.grid(row=1, column=0, padx=8, pady=(0, 8), sticky="nsew")
        self._build_file_export_controls()

        self.preview_panel = ctk.CTkFrame(workspace, fg_color=COLORS["panel_soft"], corner_radius=RADIUS["section"])
        self.preview_panel.grid(row=0, column=1, sticky="nsew")
        self.preview_panel.grid_rowconfigure(1, weight=1)
        self.preview_panel.grid_columnconfigure(0, weight=1)
        preview_header = ctk.CTkFrame(self.preview_panel, fg_color="transparent")
        preview_header.grid(row=0, column=0, padx=18, pady=(14, 8), sticky="ew")
        preview_header.grid_columnconfigure(0, weight=1)
        self.preview_title = ctk.CTkLabel(
            preview_header,
            text="No ARW selected",
            font=font(15, "bold"),
            text_color=COLORS["text"],
        )
        self.preview_title.grid(row=0, column=0, sticky="w")
        self.zoom_label = ctk.CTkLabel(
            preview_header,
            text="100%",
            width=48,
            font=font(12, "bold"),
            text_color=COLORS["muted"],
        )
        self.zoom_label.grid(row=0, column=1, padx=(8, 4), sticky="e")
        self.zoom_out_button = icon_button(preview_header, "-", self._zoom_out)
        self.zoom_out_button.grid(row=0, column=2, padx=(4, 0), sticky="e")
        self.zoom_in_button = icon_button(preview_header, "+", self._zoom_in)
        self.zoom_in_button.grid(row=0, column=3, padx=(4, 0), sticky="e")
        self.zoom_reset_button = icon_button(preview_header, "1:1", self._reset_zoom)
        self.zoom_reset_button.grid(row=0, column=4, padx=(4, 0), sticky="e")
        self.preview_area = ctk.CTkFrame(self.preview_panel, fg_color=COLORS["log_bg"], corner_radius=RADIUS["log"])
        self.preview_area.grid(row=1, column=0, padx=14, pady=(0, 14), sticky="nsew")
        self.preview_area.grid_rowconfigure(0, weight=1)
        self.preview_area.grid_columnconfigure(0, weight=1)

        self.edit_panel = ctk.CTkFrame(
            workspace,
            width=310,
            fg_color=COLORS["panel"],
            corner_radius=RADIUS["section"],
        )
        self.edit_panel.grid(row=0, column=2, padx=(12, 0), sticky="nsew")
        self.edit_panel.grid_rowconfigure(1, weight=1)
        self.edit_panel.grid_columnconfigure(0, weight=1)
        self._build_edit_controls()

    def _build_file_export_controls(self) -> None:
        export_box = ctk.CTkFrame(self.file_panel, fg_color=COLORS["panel_soft"], corner_radius=RADIUS["log"])
        export_box.grid(row=2, column=0, padx=8, pady=(0, 8), sticky="ew")
        export_box.grid_columnconfigure(0, weight=1)

        ctk.CTkLabel(export_box, text="Export", font=font(14, "bold"), text_color=COLORS["text"]).grid(
            row=0, column=0, padx=10, pady=(10, 4), sticky="w"
        )
        self.export_folder_button = panel_button(export_box, "Export Folder", self._select_export_folder)
        self.export_folder_button.grid(row=1, column=0, padx=10, pady=4, sticky="ew")
        self.export_folder_label = ctk.CTkLabel(
            export_box,
            text="No export folder",
            font=font(12),
            text_color=COLORS["muted"],
            anchor="w",
            wraplength=220,
        )
        self.export_folder_label.grid(row=2, column=0, padx=10, pady=(0, 8), sticky="ew")

        self.export_selected_button = panel_button(export_box, "Export Selected", self._export_selected)
        self.export_selected_button.grid(row=3, column=0, padx=10, pady=4, sticky="ew")
        self.export_all_button = panel_button(export_box, "Export All", self._export_all)
        self.export_all_button.grid(row=4, column=0, padx=10, pady=4, sticky="ew")
        self.stop_button = panel_button(export_box, "Stop", self._request_stop)
        self.stop_button.grid(row=5, column=0, padx=10, pady=4, sticky="ew")

        self.status_label = ctk.CTkLabel(
            export_box,
            text="",
            font=font(12),
            text_color=COLORS["muted"],
            anchor="w",
            wraplength=220,
        )
        self.status_label.grid(row=6, column=0, padx=10, pady=(8, 4), sticky="ew")
        self.progress_bar = ctk.CTkProgressBar(export_box, height=7, progress_color=COLORS["progress_fill"])
        self.progress_bar.grid(row=7, column=0, padx=10, pady=(0, 10), sticky="ew")
        self.progress_bar.set(0)

    def _build_edit_controls(self) -> None:
        edit_header = ctk.CTkFrame(self.edit_panel, fg_color="transparent")
        edit_header.grid(row=0, column=0, padx=14, pady=(14, 8), sticky="ew")
        edit_header.grid_columnconfigure(0, weight=1)
        edit_actions = ctk.CTkFrame(edit_header, fg_color="transparent")
        edit_actions.grid(row=0, column=0)
        self.undo_button = icon_button(edit_actions, "↶", self._undo)
        self.undo_button.grid(row=0, column=0, padx=(0, 4))
        self.redo_button = icon_button(edit_actions, "↷", self._redo)
        self.redo_button.grid(row=0, column=1, padx=4)
        self.compare_button = icon_button(edit_actions, "A/B", self._toggle_compare)
        self.compare_button.grid(row=0, column=2, padx=4)
        self.reset_button = ctk.CTkButton(
            edit_actions,
            text="Reset",
            command=self._reset_current,
            width=62,
            height=30,
            corner_radius=RADIUS["button"],
            fg_color=COLORS["card"],
            hover_color=COLORS["panel_hover"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            font=font(12, "bold"),
        )
        self.reset_button.grid(row=0, column=3, padx=(4, 0))

        self.edit_body = ctk.CTkScrollableFrame(
            self.edit_panel,
            fg_color="transparent",
            corner_radius=0,
        )
        self.edit_body.grid(row=1, column=0, sticky="nsew")
        self.edit_body.grid_columnconfigure(0, weight=1)

        self.wb_menu = self._option_row(0, "White Balance", list(WHITE_BALANCE_OPTIONS), self._set_white_balance)
        self.nr_menu = self._option_row(1, "Noise Reduction", ["off", "light", "medium"], self._set_noise_reduction)

        for index, spec in enumerate(SLIDERS, start=2):
            self._slider_row(index, spec)

    def _option_row(self, row: int, label: str, values: list[str], command: object) -> ctk.CTkOptionMenu:
        container = ctk.CTkFrame(self.edit_body, fg_color="transparent")
        container.grid(row=row, column=0, padx=14, pady=6, sticky="ew")
        container.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(container, text=label, font=font(13, "bold"), text_color=COLORS["muted"]).grid(
            row=0, column=0, sticky="w"
        )
        menu = ctk.CTkOptionMenu(
            container,
            values=values,
            command=command,
            width=130,
            height=30,
            fg_color=COLORS["card"],
            button_color=COLORS["panel_soft"],
            button_hover_color=COLORS["panel_hover"],
            dropdown_fg_color=COLORS["card"],
            dropdown_hover_color=COLORS["panel_hover"],
            text_color=COLORS["text"],
        )
        menu.grid(row=0, column=1, sticky="e")
        return menu

    def _slider_row(self, row: int, spec: SliderSpec) -> None:
        container = ctk.CTkFrame(self.edit_body, fg_color="transparent")
        container.grid(row=row, column=0, padx=14, pady=7, sticky="ew")
        container.grid_columnconfigure(0, weight=1)

        header = ctk.CTkFrame(container, fg_color="transparent")
        header.grid(row=0, column=0, sticky="ew")
        header.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(header, text=spec.label, font=font(13, "bold"), text_color=COLORS["muted"]).grid(
            row=0, column=0, sticky="w"
        )
        value_var = tk.StringVar(value="")
        entry = ctk.CTkEntry(
            header,
            textvariable=value_var,
            width=64,
            height=26,
            justify="right",
            fg_color=COLORS["log_bg"],
            border_color=COLORS["border"],
            text_color=COLORS["text"],
        )
        entry.grid(row=0, column=1, sticky="e")
        entry.bind("<Return>", lambda _event, key=spec.key: self._commit_entry_value(key))
        entry.bind("<FocusOut>", lambda _event, key=spec.key: self._commit_entry_value(key))

        slider = ctk.CTkSlider(
            container,
            from_=spec.minimum,
            to=spec.maximum,
            command=lambda value, key=spec.key: self._slider_changed(key, float(value)),
            progress_color=COLORS["progress_fill"],
            button_color=COLORS["text"],
            button_hover_color=COLORS["muted"],
            fg_color=COLORS["progress_track"],
        )
        slider.grid(row=1, column=0, pady=(6, 0), sticky="ew")
        self.slider_widgets[spec.key] = slider
        self.entry_widgets[spec.key] = entry
        self.entry_vars[spec.key] = value_var

    def _select_source(self) -> None:
        choice = messagebox.askyesno("Choose ARW source", "Select a folder?\n\nChoose No to select individual files.")
        if choice:
            folder = filedialog.askdirectory(title="Select folder containing ARW files")
            if not folder:
                return
            try:
                files = discover_arw_files(Path(folder))
            except OSError as exc:
                messagebox.showerror("Folder error", str(exc))
                return
        else:
            filenames = filedialog.askopenfilenames(
                title="Select ARW files",
                filetypes=[("Sony RAW files", "*.arw *.ARW"), ("All files", "*.*")],
            )
            files = [Path(filename) for filename in filenames if Path(filename).suffix.lower() == ".arw"]

        if not files:
            messagebox.showinfo("No ARW files found", "No ARW files were selected.")
            return

        self.selected_files = files
        self.histories = {path: self.histories.get(path, EditHistory()) for path in files}
        self.file_export_vars = {path: self.file_export_vars.get(path, tk.BooleanVar(value=False)) for path in files}
        self.active_file = files[0]
        self.preview_service.cache.clear()
        self._write_status(f"{len(files)} ARW file{'s' if len(files) != 1 else ''} loaded. Building list...")
        self._populate_file_list()
        self._select_file(files[0])

    def _select_export_folder(self) -> None:
        folder = filedialog.askdirectory(title="Select export folder")
        if folder:
            self.export_dir = Path(folder)
            self.export_folder_label.configure(text=f"Folder: {self.export_dir.name}")
            self._write_status(f"Ready: {self.export_dir.name}")
            self._refresh_actions()

    def _populate_file_list(self) -> None:
        if self.file_list_after_id is not None:
            self.after_cancel(self.file_list_after_id)
            self.file_list_after_id = None
        self.file_list_build_generation += 1
        generation = self.file_list_build_generation
        for child in self.file_list.winfo_children():
            child.destroy()
        self.file_rows.clear()
        self.file_buttons.clear()
        self.file_copy_buttons.clear()
        self.file_paste_buttons.clear()
        self.files_title.configure(text=f"Files ({len(self.selected_files)})")
        self.file_list.grid_columnconfigure(0, weight=1)
        self._populate_file_list_batch(0, FILE_ROW_INITIAL_BATCH, generation)
        self._refresh_actions()

    def _populate_file_list_batch(self, start: int, batch_size: int, generation: int) -> None:
        if generation != self.file_list_build_generation:
            return

        stop = min(len(self.selected_files), start + batch_size)
        for index in range(start, stop):
            self._create_file_row(index, self.selected_files[index])

        self._refresh_file_selection()
        self._refresh_actions()
        if stop >= len(self.selected_files):
            self.file_list_after_id = None
            if self.selected_files:
                self._write_status(f"{len(self.selected_files)} ARW file{'s' if len(self.selected_files) != 1 else ''} loaded.")
            return

        self._write_status(f"Loaded {len(self.selected_files)} files. Building list... {stop}/{len(self.selected_files)}")
        self.file_list_after_id = self.after(
            1,
            lambda next_start=stop: self._populate_file_list_batch(next_start, FILE_ROW_BATCH, generation),
        )

    def _create_file_row(self, index: int, path: Path) -> None:
        row = ctk.CTkFrame(self.file_list, fg_color=COLORS["card"], corner_radius=8)
        row.grid(row=index, column=0, pady=3, sticky="ew")
        row.grid_columnconfigure(1, weight=1)
        var = self.file_export_vars.setdefault(path, tk.BooleanVar(value=False))
        checkbox = ctk.CTkCheckBox(
            row,
            text="",
            variable=var,
            command=self._refresh_actions,
            width=22,
            checkbox_width=16,
            checkbox_height=16,
            border_color=COLORS["muted"],
            fg_color=COLORS["file_selected"],
            hover_color=COLORS["file_selected_hover"],
            checkmark_color=COLORS["file_selected_text"],
            text_color=COLORS["text"],
        )
        checkbox.grid(row=0, column=0, padx=(8, 2), pady=4, sticky="w")
        button = ctk.CTkButton(
            row,
            text=path.name,
            command=lambda item=path: self._select_file(item),
            height=34,
            anchor="w",
            corner_radius=6,
            fg_color="transparent",
            hover_color=COLORS["panel_hover"],
            text_color=COLORS["text"],
            font=font(12),
        )
        button.grid(row=0, column=1, padx=(0, 2), pady=2, sticky="ew")
        copy_button = ctk.CTkButton(
            row,
            text="Copy",
            command=lambda item=path: self._copy_file_settings(item),
            width=48,
            height=30,
            corner_radius=RADIUS["button"],
            fg_color=COLORS["card"],
            hover_color=COLORS["panel_hover"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            font=font(11, "bold"),
        )
        copy_button.grid(row=0, column=2, padx=(0, 2), pady=2)
        paste_button = ctk.CTkButton(
            row,
            text="Import",
            command=lambda item=path: self._paste_file_settings(item),
            width=56,
            height=30,
            corner_radius=RADIUS["button"],
            fg_color=COLORS["card"],
            hover_color=COLORS["panel_hover"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["text"],
            font=font(11, "bold"),
        )
        paste_button.grid(row=0, column=3, padx=(0, 6), pady=2)
        self.file_rows[path] = row
        self.file_buttons[path] = button
        self.file_copy_buttons[path] = copy_button
        self.file_paste_buttons[path] = paste_button

    def _select_file(self, path: Path) -> None:
        self._commit_pending_history()
        self.active_file = path
        self.preview_title.configure(text=path.name)
        self._sync_controls_from_settings()
        self._refresh_file_selection()
        self._schedule_preview(immediate=True)

    def _move_active_file(self, direction: int, event: tk.Event | None = None) -> str | None:
        if self._event_targets_text_entry(event) or not self.selected_files or self.active_file is None:
            return None

        try:
            current_index = self.selected_files.index(self.active_file)
        except ValueError:
            current_index = 0

        next_index = min(len(self.selected_files) - 1, max(0, current_index + direction))
        if next_index != current_index:
            self._select_file(self.selected_files[next_index])
        return "break"

    def _select_active_file_for_export(self, event: tk.Event | None = None) -> str | None:
        if self._event_targets_text_entry(event) or self.active_file is None:
            return None

        export_var = self.file_export_vars.get(self.active_file)
        if export_var is None:
            export_var = tk.BooleanVar(value=False)
            self.file_export_vars[self.active_file] = export_var

        if not export_var.get():
            export_var.set(True)
            self._write_status(f"Selected {self.active_file.name} for export.")
        else:
            self._write_status(f"{self.active_file.name} is already selected for export.")
        self._refresh_actions()
        return "break"

    @staticmethod
    def _event_targets_text_entry(event: tk.Event | None) -> bool:
        if event is None:
            return False
        widget = getattr(event, "widget", None)
        if widget is None:
            return False
        try:
            return widget.winfo_class() in {"Entry", "TEntry"}
        except tk.TclError:
            return False

    def _refresh_file_selection(self) -> None:
        for path, row in self.file_rows.items():
            active = path == self.active_file
            row.configure(
                fg_color=COLORS["card_active"] if active else COLORS["card"],
                border_width=1 if active else 0,
                border_color=COLORS["border_active"] if active else COLORS["border"],
            )

    def _get_history(self, path: Path | None = None) -> EditHistory | None:
        target = path or self.active_file
        if target is None:
            return None
        return self.histories.setdefault(target, EditHistory())

    def _get_settings(self) -> EditSettings:
        history = self._get_history()
        return history.current if history else EditSettings()

    def _get_file_settings(self, path: Path) -> EditSettings:
        history = self.histories.get(path)
        return history.current if history else EditSettings()

    @staticmethod
    def _settings_are_default(settings: EditSettings | None) -> bool:
        if settings is None:
            return True

        default = EditSettings()
        for spec in SLIDERS:
            if abs(float(getattr(settings, spec.key)) - float(getattr(default, spec.key))) > DEFAULT_FLOAT_TOLERANCE:
                return False

        return (
            settings.white_balance == default.white_balance
            and settings.noise_reduction == default.noise_reduction
        )

    def _can_copy_file_settings(self, path: Path) -> bool:
        return self.controls_enabled and not self._settings_are_default(self._get_file_settings(path))

    def _can_paste_file_settings(self, path: Path) -> bool:
        return (
            self.controls_enabled
            and self.clipboard_settings is not None
            and not self._settings_are_default(self.clipboard_settings)
            and path != self.clipboard_source_file
        )

    def _slider_changed(self, key: str, value: float) -> None:
        if self.syncing_controls:
            return

        spec = next(item for item in SLIDERS if item.key == key)
        rounded = round(value / spec.step) * spec.step
        rounded = round(rounded, 3)
        self.entry_vars[key].set(format_value(rounded))
        self._update_current_setting(key, rounded, commit=False)

    def _commit_entry_value(self, key: str) -> None:
        if self.syncing_controls:
            return
        try:
            raw_value = float(self.entry_vars[key].get())
        except ValueError:
            self._sync_controls_from_settings()
            return

        spec = next(item for item in SLIDERS if item.key == key)
        value = min(spec.maximum, max(spec.minimum, raw_value))
        value = round(round(value / spec.step) * spec.step, 3)
        self._update_current_setting(key, value, commit=True)

    def _set_white_balance(self, value: str) -> None:
        if value not in WHITE_BALANCE_OPTIONS:
            value = "camera"
        self._update_current_setting("white_balance", value, commit=True)

    def _set_noise_reduction(self, value: str) -> None:
        self._update_current_setting("noise_reduction", value, commit=True)

    def _update_current_setting(self, key: str, value: object, commit: bool) -> None:
        history = self._get_history()
        if history is None:
            return

        if self.pending_history_base is None:
            self.pending_history_base = history.current

        new_settings = history.current.with_change(**{key: value})
        history.replace_current(new_settings)
        if self.active_file is not None:
            self._invalidate_preview_path(self.active_file, kind="edited")
        if key in self.slider_widgets and isinstance(value, float):
            self.slider_widgets[key].set(value)
            self.entry_vars[key].set(format_value(value))

        self._schedule_preview()
        if commit:
            self._commit_pending_history()
        else:
            self._schedule_history_commit()
        self._refresh_actions()

    def _schedule_history_commit(self) -> None:
        if self.history_after_id is not None:
            self.after_cancel(self.history_after_id)
        self.history_after_id = self.after(HISTORY_DEBOUNCE_MS, self._commit_pending_history)

    def _commit_pending_history(self) -> None:
        if self.history_after_id is not None:
            self.after_cancel(self.history_after_id)
            self.history_after_id = None
        if self.pending_history_base is None:
            return
        history = self._get_history()
        if history is None:
            self.pending_history_base = None
            return
        current = history.current
        history.replace_current(self.pending_history_base)
        history.commit(current)
        self.pending_history_base = None
        self._refresh_actions()

    def _undo(self) -> None:
        history = self._get_history()
        if history is None:
            return
        self._commit_pending_history()
        history.undo()
        self._sync_controls_from_settings()
        self._schedule_preview(immediate=True)
        self._refresh_actions()

    def _redo(self) -> None:
        history = self._get_history()
        if history is None:
            return
        self._commit_pending_history()
        history.redo()
        self._sync_controls_from_settings()
        self._schedule_preview(immediate=True)
        self._refresh_actions()

    def _toggle_compare(self) -> None:
        self.compare_enabled = not self.compare_enabled
        self.compare_button.configure(
            fg_color=COLORS["border_done"] if self.compare_enabled else COLORS["card"],
        )
        self._schedule_preview(immediate=True)

    def _reset_current(self) -> None:
        history = self._get_history()
        if history is None:
            return
        self._commit_pending_history()
        history.commit(EditSettings())
        if self.active_file is not None:
            self._invalidate_preview_path(self.active_file, kind="edited")
        self._sync_controls_from_settings()
        self._schedule_preview(immediate=True)
        self._refresh_actions()

    def _reset_all(self) -> None:
        self._commit_pending_history()
        for path in self.selected_files:
            self.histories.setdefault(path, EditHistory()).commit(EditSettings())
            self._invalidate_preview_path(path, kind="edited")
        self.clipboard_settings = None
        self.clipboard_source_file = None
        self._sync_controls_from_settings()
        self._schedule_preview(immediate=True)
        self._refresh_actions()

    def _copy_file_settings(self, path: Path) -> None:
        self._commit_pending_history()
        settings = self._get_file_settings(path)
        if self._settings_are_default(settings):
            return
        self.clipboard_settings = settings
        self.clipboard_source_file = path
        self._write_status(f"Copied edits from {path.name}.")
        self._refresh_actions()

    def _paste_file_settings(self, path: Path) -> None:
        if not self._can_paste_file_settings(path):
            return
        self._commit_pending_history()
        history = self._get_history(path)
        if history is not None:
            history.commit(self.clipboard_settings)
        self._invalidate_preview_path(path, kind="edited")
        if path == self.active_file:
            self._sync_controls_from_settings()
            self._schedule_preview(immediate=True)
        self._write_status(f"Pasted edits to {path.name}.")
        self._refresh_actions()

    def _remove_checked_files(self) -> None:
        files_to_remove = self._get_checked_files()
        if not files_to_remove:
            return

        self._commit_pending_history()
        remove_set = set(files_to_remove)
        previous_active = self.active_file
        self.selected_files = [path for path in self.selected_files if path not in remove_set]
        for path in files_to_remove:
            self.histories.pop(path, None)
            self.file_export_vars.pop(path, None)
            self._invalidate_preview_path(path)
        if self.clipboard_source_file in remove_set:
            self.clipboard_source_file = None
        if self._settings_are_default(self.clipboard_settings):
            self.clipboard_settings = None
            self.clipboard_source_file = None

        if not self.selected_files:
            self.active_file = None
            self._populate_file_list()
            self.preview_title.configure(text="No ARW selected")
            self._write_status(f"Removed {len(files_to_remove)} file{'s' if len(files_to_remove) != 1 else ''} from list.")
            self._set_empty_state()
            return

        next_file = previous_active if previous_active in self.selected_files else self.selected_files[0]
        self.active_file = next_file
        self._populate_file_list()
        self._select_file(next_file)
        self._write_status(f"Removed {len(files_to_remove)} file{'s' if len(files_to_remove) != 1 else ''} from list.")

    def _sync_controls_from_settings(self) -> None:
        settings = self._get_settings()
        white_balance = settings.white_balance if settings.white_balance in WHITE_BALANCE_OPTIONS else "camera"
        self.syncing_controls = True
        try:
            self.wb_menu.set(white_balance)
            self.nr_menu.set(settings.noise_reduction)
            for spec in SLIDERS:
                value = float(getattr(settings, spec.key))
                self.slider_widgets[spec.key].set(value)
                self.entry_vars[spec.key].set(format_value(value))
        finally:
            self.syncing_controls = False
        self._refresh_actions()

    def _schedule_preview(self, immediate: bool = False) -> None:
        if self.preview_after_id is not None:
            self.after_cancel(self.preview_after_id)
            self.preview_after_id = None

        if immediate:
            self._start_preview_render()
            return
        self.preview_after_id = self.after(PREVIEW_DEBOUNCE_MS, self._start_preview_render)

    def _start_preview_render(self) -> None:
        self.preview_after_id = None
        if self.active_file is None:
            self._set_empty_state()
            return

        path = self.active_file
        settings = self._get_settings()
        compare_enabled = self.compare_enabled
        preview_size = self._preview_size(compare_enabled)
        self.preview_generation += 1
        generation = self.preview_generation
        self.preview_service.cancel_generations_before(generation)

        edited_key = self._preview_cache_key(path, settings, preview_size, "edited")
        original_key = self._preview_cache_key(path, EditSettings(), preview_size, "original")
        edited = self.preview_service.get(edited_key)
        original = self.preview_service.get(original_key) if compare_enabled else None

        if edited is not None and (not compare_enabled or original is not None):
            if compare_enabled and original is not None:
                self._show_compare(original, edited, path)
            else:
                self._show_single_preview(edited, path)
            self._write_status(f"Preview ready: {path.name}")
            self._warm_nearby_previews(generation)
            return

        if edited is not None and compare_enabled:
            self._show_single_preview(edited, path)
        elif self.current_preview_image is None:
            self._show_preview_message(f"Rendering {path.name}...")
        else:
            self._write_status(f"Rendering {path.name}...")

        if edited is None:
            self.preview_service.submit(edited_key, generation, priority=0)
        if compare_enabled and original is None:
            self.preview_service.submit(original_key, generation, priority=1)
        elif not compare_enabled:
            self.preview_service.submit(original_key, generation, priority=40)
        self._warm_nearby_previews(generation)

    def _process_queues(self) -> None:
        try:
            while True:
                result = self.preview_queue.get_nowait()
                if result.generation == self.preview_generation and result.path == self.active_file:
                    self._handle_preview_result(result)
        except Empty:
            pass

        try:
            while True:
                item = self.export_queue.get_nowait()
                if isinstance(item, tuple) and item[0] == "complete":
                    assert isinstance(item[1], BatchResult)
                    self._finish_export(item[1])
                else:
                    assert isinstance(item, ConversionResult)
                    self._record_export_result(item)
        except Empty:
            pass

        self.after(100, self._process_queues)

    def _handle_preview_result(self, result: PreviewRenderResult) -> None:
        if result.error:
            self._show_preview_message(f"Preview failed: {result.error}")
            return

        path = result.path
        settings = self._get_settings()
        preview_size = self._preview_size(self.compare_enabled)
        edited_key = self._preview_cache_key(path, settings, preview_size, "edited")
        original_key = self._preview_cache_key(path, EditSettings(), preview_size, "original")
        edited = self.preview_service.get(edited_key)
        original = self.preview_service.get(original_key) if self.compare_enabled else None

        if edited is None:
            return
        if self.compare_enabled:
            if original is None:
                return
            self._show_compare(original, edited, path)
        else:
            self._show_single_preview(edited, path)
        self._write_status(f"Preview ready: {path.name}")

    def _preview_size(self, compare_enabled: bool) -> tuple[int, int]:
        return (PREVIEW_SIZE[0] // 2 - 40, PREVIEW_SIZE[1]) if compare_enabled else PREVIEW_SIZE

    def _preview_cache_key(
        self,
        path: Path,
        settings: EditSettings,
        preview_size: tuple[int, int],
        kind: PreviewKind,
    ) -> PreviewCacheKey:
        return PreviewCacheKey(Path(path), settings, preview_size, kind)

    def _invalidate_preview_path(self, path: Path, kind: PreviewKind | None = None) -> None:
        preview_service = self.__dict__.get("preview_service")
        if preview_service is not None:
            preview_service.invalidate_path(path, kind=kind)

    def _warm_nearby_previews(self, generation: int) -> None:
        if self.active_file is None:
            return

        preview_size = self._preview_size(self.compare_enabled)
        for distance, path in enumerate(preview_warm_window(self.selected_files, self.active_file), start=1):
            settings = self._get_file_settings(path)
            key = self._preview_cache_key(path, settings, preview_size, "edited")
            self.preview_service.submit(key, generation, priority=20 + distance)

    def _clear_preview_area(self) -> None:
        for child in self.preview_area.winfo_children():
            child.destroy()
        self.preview_image_refs.clear()
        self.preview_views.clear()
        self.preview_mode = None

    def _show_preview_message(self, message: str) -> None:
        self._clear_preview_area()
        self.current_preview_image = None
        self.current_compare_original = None
        self.current_preview_path = None
        self.preview_area.grid_columnconfigure(0, weight=1, uniform="")
        self.preview_area.grid_columnconfigure(1, weight=0, uniform="")
        ctk.CTkLabel(self.preview_area, text=message, font=font(15), text_color=COLORS["muted"]).grid(
            row=0, column=0, padx=18, pady=18
        )
        self._refresh_actions()

    def _show_single_preview(self, image: Image.Image, path: Path | None = None) -> None:
        self.current_preview_image = image
        self.current_compare_original = None
        self.current_preview_path = path or self.active_file
        if self.preview_mode == "single" and len(self.preview_views) == 1:
            self._update_zoomable_image_view(self.preview_views[0], image)
        else:
            self._clear_preview_area()
            self.preview_mode = "single"
            self.preview_area.grid_columnconfigure(0, weight=1, uniform="")
            self.preview_area.grid_columnconfigure(1, weight=0, uniform="")
            self.preview_views.append(self._build_zoomable_image_view(self.preview_area, image, row=0, column=0))
        self._refresh_actions()

    def _show_compare(self, original: Image.Image, edited: Image.Image, path: Path | None = None) -> None:
        self.current_preview_image = edited
        self.current_compare_original = original
        self.current_preview_path = path or self.active_file
        if self.preview_mode == "compare" and len(self.preview_views) == 2:
            self._update_zoomable_image_view(self.preview_views[0], original)
            self._update_zoomable_image_view(self.preview_views[1], edited)
            self._refresh_actions()
            return

        self._clear_preview_area()
        self.preview_mode = "compare"
        self.preview_area.grid_columnconfigure(0, weight=1, uniform="compare")
        self.preview_area.grid_columnconfigure(1, weight=1, uniform="compare")
        left = ctk.CTkFrame(self.preview_area, fg_color="transparent")
        right = ctk.CTkFrame(self.preview_area, fg_color="transparent")
        left.grid_rowconfigure(1, weight=1)
        left.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)
        left.grid(row=0, column=0, padx=(14, 7), pady=14, sticky="nsew")
        right.grid(row=0, column=1, padx=(7, 14), pady=14, sticky="nsew")
        ctk.CTkLabel(left, text="Original", font=font(13, "bold"), text_color=COLORS["muted"]).grid(
            row=0, column=0, sticky="w"
        )
        ctk.CTkLabel(right, text="Edited", font=font(13, "bold"), text_color=COLORS["muted"]).grid(
            row=0, column=0, sticky="w"
        )
        self.preview_views.append(self._build_zoomable_image_view(left, original, row=1, column=0))
        self.preview_views.append(self._build_zoomable_image_view(right, edited, row=1, column=0))
        self._refresh_actions()

    def _build_zoomable_image_view(
        self,
        parent: ctk.CTkFrame,
        image: Image.Image,
        row: int,
        column: int,
    ) -> dict[str, Any]:
        viewer = ctk.CTkFrame(parent, fg_color=COLORS["log_bg"], corner_radius=0)
        viewer.grid(row=row, column=column, sticky="nsew")
        viewer.grid_rowconfigure(0, weight=1)
        viewer.grid_columnconfigure(0, weight=1)

        scaled = self._scale_preview_image(image)
        photo = ImageTk.PhotoImage(scaled)
        self.preview_image_refs.append(photo)

        canvas = tk.Canvas(
            viewer,
            highlightthickness=0,
            borderwidth=0,
            background=COLORS["log_bg"],
            cursor="fleur",
        )
        vertical_scroll = ctk.CTkScrollbar(viewer, orientation="vertical", command=canvas.yview)
        horizontal_scroll = ctk.CTkScrollbar(viewer, orientation="horizontal", command=canvas.xview)
        canvas.configure(xscrollcommand=horizontal_scroll.set, yscrollcommand=vertical_scroll.set)

        canvas.grid(row=0, column=0, sticky="nsew")
        vertical_scroll.grid(row=0, column=1, sticky="ns")
        horizontal_scroll.grid(row=1, column=0, sticky="ew")

        image_item = canvas.create_image(0, 0, anchor="nw", image=photo)
        view = {
            "canvas": canvas,
            "image_item": image_item,
            "photo": photo,
            "size": scaled.size,
        }
        self._configure_canvas_image(canvas, image_item, scaled.size)
        canvas.bind(
            "<Configure>",
            lambda _event, target=canvas, item=image_item, data=view: self._configure_canvas_image(
                target,
                item,
                data["size"],
            ),
        )
        canvas.bind("<ButtonPress-1>", lambda event, target=canvas: target.scan_mark(event.x, event.y))
        canvas.bind("<B1-Motion>", lambda event, target=canvas: target.scan_dragto(event.x, event.y, gain=1))
        canvas.bind("<MouseWheel>", lambda event, target=canvas: self._scroll_preview_canvas(event, target))
        return view

    def _update_zoomable_image_view(self, view: dict[str, Any], image: Image.Image) -> None:
        canvas = view["canvas"]
        image_item = view["image_item"]
        old_xview = canvas.xview()
        old_yview = canvas.yview()
        scaled = self._scale_preview_image(image)
        photo = ImageTk.PhotoImage(scaled)
        view["photo"] = photo
        view["size"] = scaled.size
        canvas.itemconfigure(image_item, image=photo)
        self._configure_canvas_image(canvas, image_item, scaled.size)
        canvas.xview_moveto(old_xview[0])
        canvas.yview_moveto(old_yview[0])

    def _scale_preview_image(self, image: Image.Image) -> Image.Image:
        width = max(1, int(image.width * self.preview_zoom))
        height = max(1, int(image.height * self.preview_zoom))
        if (width, height) == image.size:
            return image
        return image.resize((width, height), Image.Resampling.LANCZOS)

    def _configure_canvas_image(self, canvas: tk.Canvas, image_item: int, image_size: tuple[int, int]) -> None:
        image_width, image_height = image_size
        viewport_width = max(1, canvas.winfo_width())
        viewport_height = max(1, canvas.winfo_height())
        image_x = max(0, (viewport_width - image_width) // 2)
        image_y = max(0, (viewport_height - image_height) // 2)
        canvas.coords(image_item, image_x, image_y)
        canvas.configure(
            scrollregion=(
                0,
                0,
                max(viewport_width, image_x + image_width),
                max(viewport_height, image_y + image_height),
            )
        )

    def _scroll_preview_canvas(self, event: tk.Event, canvas: tk.Canvas) -> str:
        amount = -1 if event.delta > 0 else 1
        if event.state & 0x0001:
            canvas.xview_scroll(amount * 3, "units")
        else:
            canvas.yview_scroll(amount * 3, "units")
        return "break"

    def _zoom_in(self) -> None:
        self._set_preview_zoom(self.preview_zoom + ZOOM_STEP)

    def _zoom_out(self) -> None:
        self._set_preview_zoom(self.preview_zoom - ZOOM_STEP)

    def _reset_zoom(self) -> None:
        self._set_preview_zoom(1.0)

    def _set_preview_zoom(self, value: float) -> None:
        next_zoom = self._clamp_preview_zoom(value)
        if next_zoom == self.preview_zoom and self.current_preview_image is not None:
            return
        self.preview_zoom = next_zoom
        self._update_zoom_label()
        if self.current_preview_image is None:
            self._refresh_actions()
            return
        if self.compare_enabled and self.current_compare_original is not None:
            self._show_compare(self.current_compare_original, self.current_preview_image)
        else:
            self._show_single_preview(self.current_preview_image)

    @staticmethod
    def _clamp_preview_zoom(value: float) -> float:
        return min(ZOOM_MAX, max(ZOOM_MIN, round(value / ZOOM_STEP) * ZOOM_STEP))

    def _update_zoom_label(self) -> None:
        text = f"{int(self.preview_zoom * 100)}%"
        if text != self.zoom_label_text:
            self.zoom_label_text = text
            self.zoom_label.configure(text=text)

    def _set_empty_state(self) -> None:
        self._show_preview_message("Choose ARW files to begin.")
        self._sync_controls_from_settings()
        self._refresh_actions()

    def _export_selected(self) -> None:
        files = self._get_checked_files()
        if not files:
            return
        self._start_export(files)

    def _export_all(self) -> None:
        self._start_export(list(self.selected_files))

    def _start_export(self, files: list[Path]) -> None:
        if not files:
            messagebox.showwarning("No files selected", "Choose ARW files before exporting.")
            return
        if self.export_dir is None:
            messagebox.showwarning("No export folder", "Choose an export folder before exporting.")
            return
        missing = [path for path in files if not path.is_file()]
        if missing:
            messagebox.showerror("ARW source unavailable", f"File is unavailable:\n{missing[0]}")
            return

        self._commit_pending_history()
        self.cancel_event.clear()
        self.export_total = len(files)
        self.export_done = 0
        self._set_exporting(True)
        self.progress_bar.set(0)
        self._write_status(f"Exporting {len(files)} file{'s' if len(files) != 1 else ''}...")
        settings_by_path = {path: self.histories.get(path, EditHistory()).current for path in files}

        def worker() -> None:
            assert self.export_dir is not None
            result = convert_batch(
                files,
                self.export_dir,
                progress_callback=lambda item: self.export_queue.put(item),
                cancel_event=self.cancel_event,
                settings_by_path=settings_by_path,
            )
            self.export_queue.put(("complete", result))

        Thread(target=worker, daemon=True).start()

    def _record_export_result(self, result: ConversionResult) -> None:
        self.export_done += 1
        progress = self.export_done / self.export_total if self.export_total else 0
        self.progress_bar.set(progress)
        if result.status == "converted":
            message = f"Exported {result.output_path.name if result.output_path else result.input_path.name}"
        elif result.status == "skipped":
            message = f"Skipped {result.input_path.name}: JPG already exists"
        elif result.status == "cancelled":
            message = f"Cancelled {result.input_path.name}"
        else:
            message = f"Failed {result.input_path.name}: {result.error}"
        self._write_status(message)

    def _finish_export(self, result: BatchResult) -> None:
        self._set_exporting(False)
        self.progress_bar.set(1 if result.total else 0)
        self._write_status(
            f"Done: {result.succeeded} exported, {result.skipped} skipped, "
            f"{result.failed} failed, {result.cancelled} cancelled."
        )

    def _request_stop(self) -> None:
        self.cancel_event.set()
        self._write_status("Stop requested. Active exports will finish cleanly.")

    def _set_exporting(self, exporting: bool) -> None:
        self.controls_enabled = not exporting
        state = "disabled" if exporting else "normal"
        for button in (
            self.source_button,
            self.export_folder_button,
            self.export_selected_button,
            self.export_all_button,
            self.reset_button,
            self.reset_all_button,
            self.delete_button,
        ):
            button.configure(state=state)
        for button in (*self.file_copy_buttons.values(), *self.file_paste_buttons.values()):
            button.configure(state=state)
        self.wb_menu.configure(state=state)
        self.nr_menu.configure(state=state)
        for slider in self.slider_widgets.values():
            slider.configure(state=state)
        for entry in self.entry_widgets.values():
            entry.configure(state=state)
        self.stop_button.configure(state="normal" if exporting else "disabled")
        self._refresh_actions()

    def _refresh_actions(self) -> None:
        history = self._get_history()
        has_file = self.active_file is not None
        has_preview = self.current_preview_image is not None
        has_export = self.export_dir is not None
        has_checked_files = bool(self._get_checked_files())
        self._set_widget_state(
            "undo",
            self.undo_button,
            "normal" if history and history.can_undo and self.controls_enabled else "disabled",
        )
        self._set_widget_state(
            "redo",
            self.redo_button,
            "normal" if history and history.can_redo and self.controls_enabled else "disabled",
        )
        self._set_widget_state(
            "compare",
            self.compare_button,
            "normal" if has_file and self.controls_enabled else "disabled",
        )
        self._set_widget_state(
            "zoom_out",
            self.zoom_out_button,
            "normal" if has_preview and self.preview_zoom > ZOOM_MIN else "disabled",
        )
        self._set_widget_state(
            "zoom_in",
            self.zoom_in_button,
            "normal" if has_preview and self.preview_zoom < ZOOM_MAX else "disabled",
        )
        self._set_widget_state(
            "zoom_reset",
            self.zoom_reset_button,
            "normal" if has_preview and self.preview_zoom != 1.0 else "disabled",
        )
        self._update_zoom_label()
        self._set_widget_state(
            "export_selected",
            self.export_selected_button,
            "normal" if has_checked_files and has_export and self.controls_enabled else "disabled",
        )
        self._set_widget_state(
            "export_all",
            self.export_all_button,
            "normal" if self.selected_files and has_export and self.controls_enabled else "disabled",
        )
        self._set_widget_state(
            "reset_all",
            self.reset_all_button,
            "normal" if self.selected_files and self.controls_enabled else "disabled",
        )
        self._set_widget_state(
            "delete",
            self.delete_button,
            "normal" if has_checked_files and self.controls_enabled else "disabled",
        )
        self._set_widget_state("stop", self.stop_button, "disabled" if self.controls_enabled else "normal")
        for path, button in self.file_copy_buttons.items():
            state = "normal" if self._can_copy_file_settings(path) else "disabled"
            self._set_widget_state(f"copy:{path}", button, state)
        for path, button in self.file_paste_buttons.items():
            state = "normal" if self._can_paste_file_settings(path) else "disabled"
            self._set_widget_state(f"paste:{path}", button, state)

    def _set_widget_state(self, key: str, widget: object, state: str) -> None:
        if self.widget_states.get(key) == state:
            return
        self.widget_states[key] = state
        widget.configure(state=state)

    def _write_status(self, message: str) -> None:
        self.status_label.configure(text=message)

    def _get_checked_files(self) -> list[Path]:
        return [path for path in self.selected_files if self.file_export_vars.get(path) and self.file_export_vars[path].get()]

    def _on_close(self) -> None:
        self.preview_service.shutdown()
        self.destroy()


def main() -> None:
    app = RawEditorApp()
    app.mainloop()
