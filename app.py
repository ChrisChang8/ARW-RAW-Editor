from __future__ import annotations

from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
import tkinter as tk
from tkinter import filedialog, messagebox
from typing import Callable

import customtkinter as ctk

from converter import BatchResult, ConversionResult, convert_batch, discover_arw_files
from ui_design import COLORS, LAYOUT, RADIUS, STEP_VISUALS, WINDOW_ALPHA, WINDOW_GEOMETRY, WINDOW_MIN_SIZE, font


class RawConverterApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()

        self.title("ARW to JPG Converter")
        self.geometry(WINDOW_GEOMETRY)
        self.minsize(*WINDOW_MIN_SIZE)
        self.attributes("-alpha", WINDOW_ALPHA)

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.selected_files: list[Path] = []
        self.export_dir: Path | None = None
        self.result_queue: Queue[ConversionResult | tuple[str, object]] = Queue()
        self.worker_thread: Thread | None = None
        self.cancel_event = Event()
        self.conversion_state = "ready"
        self.completed_count = 0
        self.success_count = 0
        self.skipped_count = 0
        self.failure_count = 0
        self.cancelled_count = 0
        self.controls_enabled = True
        self.source_modal: ctk.CTkToplevel | None = None

        self.step_cards: dict[str, ctk.CTkFrame] = {}
        self.step_badges: dict[str, tk.Canvas] = {}
        self.step_badge_ovals: dict[str, int] = {}
        self.step_badge_texts: dict[str, int] = {}
        self.step_titles: dict[str, ctk.CTkLabel] = {}
        self.step_statuses: dict[str, ctk.CTkLabel] = {}

        self._build_ui()
        self._refresh_step_states()
        self.after(100, self._process_result_queue)

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self.configure(fg_color=COLORS["bg"])

        shell = ctk.CTkFrame(
            self,
            corner_radius=RADIUS["shell"],
            fg_color=COLORS["panel"],
            border_width=1,
            border_color=COLORS["border"],
        )
        shell.grid(row=0, column=0, padx=LAYOUT["shell_pad"], pady=LAYOUT["shell_pad"], sticky="nsew")
        shell.grid_columnconfigure(0, weight=1)
        shell.grid_rowconfigure(2, weight=1)

        self._build_header(shell)
        self._build_steps(shell)
        self._build_progress_panel(shell)
        self._build_footer(shell)

    def _build_header(self, parent: ctk.CTkFrame) -> None:
        header = ctk.CTkFrame(parent, fg_color="transparent")
        header.grid(row=0, column=0, padx=LAYOUT["section_pad_x"], pady=LAYOUT["header_pad_y"], sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        title = ctk.CTkLabel(
            header,
            text="ARW to JPG Converter",
            font=font(34, "bold"),
            text_color=COLORS["text"],
        )
        title.grid(row=0, column=0, sticky="w")

        subtitle = ctk.CTkLabel(
            header,
            text="Choose a source, choose where JPGs go, then convert.",
            font=font(15),
            text_color=COLORS["muted"],
        )
        subtitle.grid(row=1, column=0, pady=(6, 0), sticky="w")

        settings_button = ctk.CTkButton(
            header,
            text="Settings",
            command=self._show_settings,
            width=116,
            height=38,
            corner_radius=RADIUS["button"],
            fg_color=COLORS["panel_soft"],
            hover_color=COLORS["panel_hover"],
            border_width=1,
            border_color=COLORS["border_done"],
            text_color=COLORS["text"],
            font=font(13),
        )
        settings_button.grid(row=0, column=1, rowspan=2, sticky="e")

    def _build_steps(self, parent: ctk.CTkFrame) -> None:
        steps = ctk.CTkFrame(
            parent,
            corner_radius=RADIUS["bubble_section"],
            fg_color=COLORS["step_section"],
        )
        steps.grid(row=1, column=0, padx=LAYOUT["section_pad_x"], pady=LAYOUT["steps_pad_y"], sticky="ew")
        for column in range(3):
            steps.grid_columnconfigure(column, weight=1, uniform="steps")

        self._create_step_card(
            steps,
            key="source",
            column=0,
            number="1",
            title="Choose ARW Source",
            status="Select files or a folder",
            command=self._open_source_modal,
        )
        self._create_step_card(
            steps,
            key="export",
            column=1,
            number="2",
            title="Choose Export Folder",
            status="Select destination",
            command=self._select_export_folder,
        )
        self._create_step_card(
            steps,
            key="convert",
            column=2,
            number="3",
            title="Convert",
            status="Ready after source and export",
            command=self._start_conversion,
        )

    def _create_step_card(
        self,
        parent: ctk.CTkFrame,
        key: str,
        column: int,
        number: str,
        title: str,
        status: str,
        command: Callable[[], None],
    ) -> None:
        card = ctk.CTkFrame(
            parent,
            corner_radius=RADIUS["step_card"],
            fg_color=COLORS["card"],
            border_width=1,
            border_color=COLORS["border"],
        )
        horizontal_pad = {
            0: (0, LAYOUT["step_card_pad"]),
            1: LAYOUT["step_card_pad"],
            2: (LAYOUT["step_card_pad"], 0),
        }[column]
        card.grid(
            row=0,
            column=column,
            padx=horizontal_pad,
            pady=LAYOUT["step_card_pad"],
            sticky="nsew",
        )
        card.grid_columnconfigure(1, weight=1)

        badge_size = LAYOUT["step_badge_size"]
        badge = tk.Canvas(
            card,
            width=badge_size,
            height=badge_size,
            bg=COLORS["card"],
            highlightthickness=0,
            bd=0,
        )
        badge.grid(row=0, column=0, rowspan=2, padx=(16, 12), pady=LAYOUT["step_card_inner_y"])
        oval_id = badge.create_oval(
            1,
            1,
            badge_size - 1,
            badge_size - 1,
            fill=COLORS["badge_idle"],
            outline=COLORS["badge_idle_border"],
            width=1,
        )
        text_id = badge.create_text(
            badge_size / 2,
            badge_size / 2,
            text=number,
            fill=COLORS["text"],
            font=("Segoe UI", 9, "bold"),
        )

        title_label = ctk.CTkLabel(
            card,
            text=title,
            anchor="w",
            height=20,
            text_color=COLORS["text"],
            font=font(15, "bold"),
        )
        title_label.grid(
            row=0,
            column=1,
            padx=(0, 18),
            pady=(LAYOUT["step_card_inner_y"], LAYOUT["step_title_gap"]),
            sticky="ew",
        )

        status_label = ctk.CTkLabel(
            card,
            text=status,
            anchor="w",
            height=18,
            text_color=COLORS["muted"],
            font=font(12),
        )
        status_label.grid(row=1, column=1, padx=(0, 18), pady=(0, LAYOUT["step_card_inner_y"]), sticky="ew")

        def on_click(_event: tk.Event[tk.Misc] | None = None) -> None:
            if self.controls_enabled:
                command()

        for widget in (card, badge, title_label, status_label):
            widget.bind("<Button-1>", on_click)
            widget.configure(cursor="hand2")

        self.step_cards[key] = card
        self.step_badges[key] = badge
        self.step_badge_ovals[key] = oval_id
        self.step_badge_texts[key] = text_id
        self.step_titles[key] = title_label
        self.step_statuses[key] = status_label

    def _build_progress_panel(self, parent: ctk.CTkFrame) -> None:
        progress_panel = ctk.CTkFrame(
            parent,
            corner_radius=RADIUS["section"],
            fg_color=COLORS["panel_soft"],
            border_width=1,
            border_color=COLORS["border"],
        )
        progress_panel.grid(row=2, column=0, padx=LAYOUT["section_pad_x"], pady=LAYOUT["progress_pad_y"], sticky="nsew")
        progress_panel.grid_columnconfigure(0, weight=1)
        progress_panel.grid_rowconfigure(2, weight=1)

        progress_header = ctk.CTkFrame(progress_panel, fg_color="transparent")
        progress_header.grid(row=0, column=0, padx=24, pady=(22, 10), sticky="ew")
        progress_header.grid_columnconfigure(0, weight=1)

        self.current_label = ctk.CTkLabel(
            progress_header,
            text="Ready",
            anchor="w",
            text_color=COLORS["text"],
            font=font(17, "bold"),
        )
        self.current_label.grid(row=0, column=0, sticky="ew")

        self.stop_button = ctk.CTkButton(
            progress_header,
            text="Stop",
            command=self._request_stop,
            width=84,
            height=34,
            corner_radius=RADIUS["button"],
            fg_color=COLORS["card"],
            hover_color=COLORS["panel_hover"],
            border_width=1,
            border_color=COLORS["border_done"],
            text_color=COLORS["text"],
            font=font(13, "bold"),
        )
        self.stop_button.grid(row=0, column=1, padx=(12, 16), sticky="e")
        self.stop_button.grid_remove()

        self.stats_label = ctk.CTkLabel(
            progress_header,
            text="0 total   0 done   0 skipped   0 failed   0%",
            text_color=COLORS["muted"],
            font=font(13),
        )
        self.stats_label.grid(row=0, column=2, sticky="e")

        self.progress_bar = ctk.CTkProgressBar(
            progress_panel,
            height=8,
            progress_color=COLORS["progress_fill"],
            fg_color=COLORS["progress_track"],
            corner_radius=999,
        )
        self.progress_bar.grid(row=1, column=0, padx=24, pady=(0, 18), sticky="ew")
        self.progress_bar.set(0)

        self.log_box = ctk.CTkTextbox(
            progress_panel,
            corner_radius=RADIUS["log"],
            fg_color=COLORS["log_bg"],
            border_width=1,
            border_color=COLORS["border"],
            text_color=COLORS["log_text"],
            font=font(13),
        )
        self.log_box.grid(row=2, column=0, padx=24, pady=(0, 24), sticky="nsew")
        self.log_box.insert("end", "Choose an ARW source to begin.\n")
        self.log_box.configure(state="disabled")

    def _build_footer(self, parent: ctk.CTkFrame) -> None:
        footer = ctk.CTkFrame(
            parent,
            corner_radius=RADIUS["log"],
            fg_color=COLORS["log_bg"],
            border_width=1,
            border_color=COLORS["footer_border"],
        )
        footer.grid(row=3, column=0, padx=LAYOUT["section_pad_x"], pady=LAYOUT["footer_outer_pad_y"], sticky="ew")
        footer.grid_columnconfigure(0, weight=1)

        left_footer = ctk.CTkLabel(
            footer,
            text="Secure processing   -    localized convertor ensures all ARW files are processed on your device",
            text_color=COLORS["muted"],
            font=font(13),
        )
        left_footer.grid(row=0, column=0, padx=24, pady=LAYOUT["footer_pad_y"], sticky="w")

        right_footer = ctk.CTkLabel(
            footer,
            text="Dark mode        v1.0.0",
            text_color=COLORS["muted"],
            font=font(13),
        )
        right_footer.grid(row=0, column=1, padx=24, pady=LAYOUT["footer_pad_y"], sticky="e")

    def _open_source_modal(self) -> None:
        if not self.controls_enabled:
            return

        if self.source_modal is not None and self.source_modal.winfo_exists():
            self.source_modal.focus()
            return

        modal = ctk.CTkToplevel(self)
        modal.title("Choose ARW Source")
        modal.geometry("420x220")
        modal.resizable(False, False)
        modal.configure(fg_color=COLORS["bg"])
        modal.transient(self)
        modal.grab_set()
        for column in range(2):
            modal.grid_columnconfigure(column, weight=1, uniform="source")
        self.source_modal = modal

        title = ctk.CTkLabel(
            modal,
            text="Choose ARW Source",
            text_color=COLORS["text"],
            font=font(22, "bold"),
        )
        title.grid(row=0, column=0, columnspan=2, padx=24, pady=(24, 6), sticky="w")

        subtitle = ctk.CTkLabel(
            modal,
            text="Select individual ARW files or scan one folder.",
            text_color=COLORS["muted"],
            font=font(13),
        )
        subtitle.grid(row=1, column=0, columnspan=2, padx=24, pady=(0, 22), sticky="w")

        files_button = self._modal_button(modal, "Select Files", self._select_files_from_modal)
        files_button.grid(row=2, column=0, padx=(24, 8), pady=(0, 24), sticky="ew")

        folder_button = self._modal_button(modal, "Select Folder", self._select_folder_from_modal)
        folder_button.grid(row=2, column=1, padx=(8, 24), pady=(0, 24), sticky="ew")

    def _modal_button(self, parent: ctk.CTkToplevel, text: str, command: Callable[[], None]) -> ctk.CTkButton:
        return ctk.CTkButton(
            parent,
            text=text,
            command=command,
            height=54,
            corner_radius=RADIUS["log"],
            fg_color=COLORS["card"],
            hover_color=COLORS["modal_button_hover"],
            border_width=1,
            border_color=COLORS["border_done"],
            text_color=COLORS["text"],
            font=font(15, "bold"),
        )

    def _close_source_modal(self) -> None:
        if self.source_modal is not None and self.source_modal.winfo_exists():
            self.source_modal.grab_release()
            self.source_modal.destroy()
        self.source_modal = None

    def _select_files_from_modal(self) -> None:
        self._close_source_modal()
        filenames = filedialog.askopenfilenames(
            title="Select ARW files",
            filetypes=[("Sony RAW files", "*.arw *.ARW"), ("All files", "*.*")],
        )
        files = [Path(filename) for filename in filenames if Path(filename).suffix.lower() == ".arw"]
        if files:
            self._set_selected_files(files)

    def _select_folder_from_modal(self) -> None:
        self._close_source_modal()
        folder = filedialog.askdirectory(title="Select folder containing ARW files")
        if not folder:
            return

        try:
            files = discover_arw_files(Path(folder))
        except OSError as exc:
            messagebox.showerror("Folder error", str(exc))
            return

        if not files:
            messagebox.showinfo("No ARW files found", "The selected folder does not contain ARW files.")
            return

        self._set_selected_files(files)

    def _select_export_folder(self) -> None:
        if not self.controls_enabled:
            return

        folder = filedialog.askdirectory(title="Select export folder")
        if not folder:
            return

        self.export_dir = Path(folder)
        self._reset_progress()
        self._refresh_step_states()
        self._write_log(f"Export folder: {self.export_dir}", replace=not self.selected_files)

    def _set_selected_files(self, files: list[Path]) -> None:
        self.selected_files = files
        self._reset_progress()
        self._refresh_step_states()
        self._write_log(f"Source ready: {len(files)} ARW file{'s' if len(files) != 1 else ''}.", replace=True)

    def _start_conversion(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            return

        if not self.selected_files:
            messagebox.showwarning("No files selected", "Choose ARW files or a source folder before converting.")
            return

        if self.export_dir is None:
            messagebox.showwarning("No export folder", "Choose an export folder before converting.")
            return

        self._reset_progress()
        self.cancel_event.clear()
        self.conversion_state = "converting"
        self._set_controls_enabled(False)
        self._set_stop_button_active(True)
        self._refresh_step_states()
        self.current_label.configure(text="Starting conversion...")
        self._write_log("Starting conversion...\n", replace=True)

        self.worker_thread = Thread(target=self._run_conversion, daemon=True)
        self.worker_thread.start()

    def _run_conversion(self) -> None:
        assert self.export_dir is not None

        result = convert_batch(
            self.selected_files,
            self.export_dir,
            progress_callback=lambda item: self.result_queue.put(item),
            cancel_event=self.cancel_event,
        )
        self.result_queue.put(("complete", result))

    def _process_result_queue(self) -> None:
        try:
            while True:
                item = self.result_queue.get_nowait()
                if isinstance(item, tuple) and item[0] == "complete":
                    assert isinstance(item[1], BatchResult)
                    self._finish_conversion(item[1])
                    continue

                assert isinstance(item, ConversionResult)
                self._record_result(item)
        except Empty:
            pass

        self.after(100, self._process_result_queue)

    def _record_result(self, result: ConversionResult) -> None:
        self.completed_count += 1
        if result.status == "converted":
            self.success_count += 1
            message = f"Created {result.output_path}"
        elif result.status == "skipped":
            self.skipped_count += 1
            message = f"Skipped {result.input_path.name}: JPG already exists"
        elif result.status == "cancelled":
            self.cancelled_count += 1
            message = f"Cancelled {result.input_path.name}"
        else:
            self.failure_count += 1
            message = f"Failed {result.input_path.name}: {result.error}"

        if self.conversion_state == "cancelled":
            self.current_label.configure(text=f"Stopping after active files... {self.completed_count} of {len(self.selected_files)}")
        else:
            self.current_label.configure(text=f"Converting {self.completed_count} of {len(self.selected_files)}")
        self._update_progress()
        self._write_log(message)

    def _finish_conversion(self, batch_result: BatchResult) -> None:
        self._set_controls_enabled(True)
        self._set_stop_button_active(False)
        if batch_result.cancelled or self.cancel_event.is_set():
            self.conversion_state = "cancelled"
            self.current_label.configure(
                text=(
                    f"Cancelled: {self.success_count} converted, "
                    f"{self.skipped_count} skipped, {self.failure_count} failed."
                )
            )
        else:
            self.conversion_state = "completed"
            self.current_label.configure(
                text=(
                    f"Finished: {self.success_count} converted, "
                    f"{self.skipped_count} skipped, {self.failure_count} failed."
                )
            )
        self._refresh_step_states()
        self._update_progress()

    def _reset_progress(self) -> None:
        self.conversion_state = "ready"
        self.cancel_event.clear()
        self.completed_count = 0
        self.success_count = 0
        self.skipped_count = 0
        self.failure_count = 0
        self.cancelled_count = 0
        self.progress_bar.set(0)
        self.current_label.configure(text="Ready")
        if hasattr(self, "stop_button"):
            self._set_stop_button_active(False)
        self._update_progress()

    def _update_progress(self) -> None:
        total = len(self.selected_files)
        progress = self.completed_count / total if total else 0
        self.progress_bar.set(progress)
        self.stats_label.configure(
            text=(
                f"{total} total   "
                f"{self.success_count} done   "
                f"{self.skipped_count} skipped   "
                f"{self.failure_count} failed   "
                f"{self.cancelled_count} cancelled   "
                f"{round(progress * 100)}%"
            )
        )

    def _refresh_step_states(self) -> None:
        source_done = bool(self.selected_files)
        export_done = self.export_dir is not None

        source_status = (
            f"{len(self.selected_files)} ARW file{'s' if len(self.selected_files) != 1 else ''} ready"
            if source_done
            else "Select files or a folder"
        )
        export_status = f"Exports to: {self.export_dir.name}" if export_done and self.export_dir else "Select destination"

        if self.conversion_state == "converting":
            active_key = "convert"
            convert_status = "Converting..."
        elif self.conversion_state == "cancelled":
            active_key = None
            convert_status = "Cancelled"
        elif self.conversion_state == "completed":
            active_key = None
            convert_status = "Complete"
        elif not source_done:
            active_key = "source"
            convert_status = "Ready after source and export"
        elif not export_done:
            active_key = "export"
            convert_status = "Ready after export folder"
        else:
            active_key = "convert"
            convert_status = "Ready to start"

        self.step_statuses["source"].configure(text=source_status)
        self.step_statuses["export"].configure(text=export_status)
        self.step_statuses["convert"].configure(text=convert_status)

        for key, card in self.step_cards.items():
            badge = self.step_badges[key]
            is_active = key == active_key
            is_done = (
                (key == "source" and source_done)
                or (key == "export" and export_done)
                or (key == "convert" and self.conversion_state in {"completed", "cancelled"})
            )
            visual = STEP_VISUALS["active"] if is_active else STEP_VISUALS["done"] if is_done else STEP_VISUALS["idle"]
            card.configure(border_color=visual["border"], fg_color=visual["card_fg"])
            badge.configure(bg=visual["card_fg"])
            badge.itemconfigure(self.step_badge_ovals[key], fill=visual["badge_fg"], outline=visual["badge_border"])
            badge.itemconfigure(self.step_badge_texts[key], fill=visual["badge_text"])
            self.step_titles[key].configure(text_color=visual["title_text"])
            self.step_statuses[key].configure(text_color=visual["status_text"])

    def _set_controls_enabled(self, enabled: bool) -> None:
        self.controls_enabled = enabled
        cursor = "hand2" if enabled else "arrow"
        for card in self.step_cards.values():
            card.configure(cursor=cursor)
            for child in card.winfo_children():
                child.configure(cursor=cursor)

    def _set_stop_button_active(self, active: bool) -> None:
        if active:
            self.stop_button.configure(state="normal", text="Stop")
            self.stop_button.grid()
            return

        self.stop_button.configure(state="disabled", text="Stop")
        self.stop_button.grid_remove()

    def _request_stop(self) -> None:
        if self.conversion_state != "converting" or self.cancel_event.is_set():
            return

        self.cancel_event.set()
        self.conversion_state = "cancelled"
        self.stop_button.configure(state="disabled", text="Stopping")
        self.current_label.configure(text="Stopping after active files...")
        self._refresh_step_states()
        self._write_log("Stop requested. Active conversions will finish; queued files will be cancelled.")

    def _show_settings(self) -> None:
        messagebox.showinfo(
            "Settings",
            "Quality is fixed at maximum JPG output: quality 100, 4:4:4 chroma, with a baseline fallback when optimized progressive encoding is not supported for a file.",
        )

    def _write_log(self, message: str, replace: bool = False) -> None:
        self.log_box.configure(state="normal")
        if replace:
            self.log_box.delete("1.0", tk.END)
        self.log_box.insert("end", f"{message.rstrip()}\n")
        self.log_box.see("end")
        self.log_box.configure(state="disabled")


def main() -> None:
    app = RawConverterApp()
    app.mainloop()
