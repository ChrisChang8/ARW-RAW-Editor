from __future__ import annotations

from pathlib import Path
from queue import Empty, Queue
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox

import customtkinter as ctk

from converter import ConversionResult, convert_batch, discover_arw_files


class RawConverterApp(ctk.CTk):
    def __init__(self) -> None:
        super().__init__()

        self.title("ARW to JPG Converter")
        self.geometry("980x680")
        self.minsize(860, 600)
        self.configure(fg_color="#10131a")
        self.attributes("-alpha", 0.97)

        ctk.set_appearance_mode("dark")
        ctk.set_default_color_theme("blue")

        self.selected_files: list[Path] = []
        self.export_dir: Path | None = None
        self.result_queue: Queue[ConversionResult | tuple[str, object]] = Queue()
        self.worker_thread: Thread | None = None
        self.completed_count = 0
        self.success_count = 0
        self.failure_count = 0

        self._build_ui()
        self.after(100, self._process_result_queue)

    def _build_ui(self) -> None:
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(1, weight=1)

        header = ctk.CTkFrame(self, fg_color="transparent")
        header.grid(row=0, column=0, padx=28, pady=(24, 12), sticky="ew")
        header.grid_columnconfigure(0, weight=1)

        title = ctk.CTkLabel(
            header,
            text="ARW to JPG Converter",
            font=ctk.CTkFont(size=30, weight="bold"),
            text_color="#f7fbff",
        )
        title.grid(row=0, column=0, sticky="w")

        subtitle = ctk.CTkLabel(
            header,
            text="Select Sony RAW files, choose an export folder, and convert to maximum-quality JPG.",
            font=ctk.CTkFont(size=14),
            text_color="#aeb8c8",
        )
        subtitle.grid(row=1, column=0, pady=(6, 0), sticky="w")

        shell = ctk.CTkFrame(self, corner_radius=22, fg_color="#1a2030", border_width=1, border_color="#334056")
        shell.grid(row=1, column=0, padx=28, pady=(0, 28), sticky="nsew")
        shell.grid_columnconfigure(0, weight=1)
        shell.grid_columnconfigure(1, weight=1)
        shell.grid_rowconfigure(2, weight=1)

        controls = ctk.CTkFrame(shell, corner_radius=18, fg_color="#242b3a", border_width=1, border_color="#3d4960")
        controls.grid(row=0, column=0, columnspan=2, padx=18, pady=18, sticky="ew")
        controls.grid_columnconfigure((0, 1, 2, 3), weight=1)

        self.files_button = ctk.CTkButton(controls, text="Select ARW Files", command=self._select_files, height=44)
        self.files_button.grid(row=0, column=0, padx=10, pady=12, sticky="ew")

        self.folder_button = ctk.CTkButton(controls, text="Select Folder", command=self._select_folder, height=44)
        self.folder_button.grid(row=0, column=1, padx=10, pady=12, sticky="ew")

        self.export_button = ctk.CTkButton(controls, text="Export Folder", command=self._select_export_folder, height=44)
        self.export_button.grid(row=0, column=2, padx=10, pady=12, sticky="ew")

        self.convert_button = ctk.CTkButton(
            controls,
            text="Convert",
            command=self._start_conversion,
            fg_color="#70d6ff",
            hover_color="#93e1ff",
            text_color="#071018",
            height=44,
        )
        self.convert_button.grid(row=0, column=3, padx=10, pady=12, sticky="ew")

        summary_panel = ctk.CTkFrame(shell, corner_radius=18, fg_color="#202738", border_width=1, border_color="#3a455d")
        summary_panel.grid(row=1, column=0, padx=(18, 9), pady=(0, 18), sticky="nsew")
        summary_panel.grid_columnconfigure(0, weight=1)

        self.selection_label = ctk.CTkLabel(
            summary_panel,
            text="No ARW files selected",
            anchor="w",
            font=ctk.CTkFont(size=16, weight="bold"),
            text_color="#f5f8ff",
        )
        self.selection_label.grid(row=0, column=0, padx=18, pady=(18, 8), sticky="ew")

        self.export_label = ctk.CTkLabel(
            summary_panel,
            text="Export folder: not selected",
            anchor="w",
            wraplength=420,
            text_color="#b9c4d6",
        )
        self.export_label.grid(row=1, column=0, padx=18, pady=(0, 18), sticky="ew")

        stats_panel = ctk.CTkFrame(shell, corner_radius=18, fg_color="#202738", border_width=1, border_color="#3a455d")
        stats_panel.grid(row=1, column=1, padx=(9, 18), pady=(0, 18), sticky="nsew")
        stats_panel.grid_columnconfigure((0, 1, 2), weight=1)

        self.total_value = self._stat(stats_panel, "Total", "0", 0)
        self.success_value = self._stat(stats_panel, "Done", "0", 1)
        self.failure_value = self._stat(stats_panel, "Failed", "0", 2)

        progress_panel = ctk.CTkFrame(shell, corner_radius=18, fg_color="#202738", border_width=1, border_color="#3a455d")
        progress_panel.grid(row=2, column=0, columnspan=2, padx=18, pady=(0, 18), sticky="nsew")
        progress_panel.grid_columnconfigure(0, weight=1)
        progress_panel.grid_rowconfigure(2, weight=1)

        self.current_label = ctk.CTkLabel(
            progress_panel,
            text="Ready",
            anchor="w",
            text_color="#dce6f5",
            font=ctk.CTkFont(size=14),
        )
        self.current_label.grid(row=0, column=0, padx=18, pady=(18, 8), sticky="ew")

        self.progress_bar = ctk.CTkProgressBar(progress_panel)
        self.progress_bar.grid(row=1, column=0, padx=18, pady=(0, 14), sticky="ew")
        self.progress_bar.set(0)

        self.log_box = ctk.CTkTextbox(
            progress_panel,
            corner_radius=14,
            fg_color="#111722",
            border_width=1,
            border_color="#2e384c",
            text_color="#d8e2f0",
        )
        self.log_box.grid(row=2, column=0, padx=18, pady=(0, 18), sticky="nsew")
        self.log_box.insert("end", "Conversion log will appear here.\n")
        self.log_box.configure(state="disabled")

    def _stat(self, parent: ctk.CTkFrame, label: str, value: str, column: int) -> ctk.CTkLabel:
        frame = ctk.CTkFrame(parent, fg_color="transparent")
        frame.grid(row=0, column=column, padx=12, pady=18, sticky="nsew")

        value_label = ctk.CTkLabel(
            frame,
            text=value,
            font=ctk.CTkFont(size=28, weight="bold"),
            text_color="#f7fbff",
        )
        value_label.pack()

        text_label = ctk.CTkLabel(frame, text=label, text_color="#9eacc0")
        text_label.pack(pady=(2, 0))
        return value_label

    def _select_files(self) -> None:
        filenames = filedialog.askopenfilenames(
            title="Select ARW files",
            filetypes=[("Sony RAW files", "*.arw *.ARW"), ("All files", "*.*")],
        )
        files = [Path(filename) for filename in filenames if Path(filename).suffix.lower() == ".arw"]
        self._set_selected_files(files)

    def _select_folder(self) -> None:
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
        self._set_selected_files(files)

    def _select_export_folder(self) -> None:
        folder = filedialog.askdirectory(title="Select export folder")
        if not folder:
            return

        self.export_dir = Path(folder)
        self.export_label.configure(text=f"Export folder: {self.export_dir}")

    def _set_selected_files(self, files: list[Path]) -> None:
        self.selected_files = files
        count = len(files)
        self.total_value.configure(text=str(count))
        self.selection_label.configure(text=f"{count} ARW file{'s' if count != 1 else ''} selected")
        self._reset_progress()
        self._write_log(f"Selected {count} ARW file{'s' if count != 1 else ''}.", replace=True)

    def _start_conversion(self) -> None:
        if self.worker_thread and self.worker_thread.is_alive():
            return

        if not self.selected_files:
            messagebox.showwarning("No files selected", "Select ARW files or a folder before converting.")
            return

        if self.export_dir is None:
            messagebox.showwarning("No export folder", "Choose an export folder before converting.")
            return

        self._reset_progress()
        self._set_controls_enabled(False)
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
        )
        self.result_queue.put(("complete", result))

    def _process_result_queue(self) -> None:
        try:
            while True:
                item = self.result_queue.get_nowait()
                if isinstance(item, tuple) and item[0] == "complete":
                    self._finish_conversion()
                    continue

                assert isinstance(item, ConversionResult)
                self._record_result(item)
        except Empty:
            pass

        self.after(100, self._process_result_queue)

    def _record_result(self, result: ConversionResult) -> None:
        self.completed_count += 1
        if result.success:
            self.success_count += 1
            message = f"Created {result.output_path}"
        else:
            self.failure_count += 1
            message = f"Failed {result.input_path.name}: {result.error}"

        total = max(1, len(self.selected_files))
        self.progress_bar.set(self.completed_count / total)
        self.success_value.configure(text=str(self.success_count))
        self.failure_value.configure(text=str(self.failure_count))
        self.current_label.configure(text=f"{self.completed_count}/{len(self.selected_files)}: {result.input_path.name}")
        self._write_log(message)

    def _finish_conversion(self) -> None:
        self._set_controls_enabled(True)
        self.current_label.configure(
            text=f"Finished: {self.success_count} converted, {self.failure_count} failed."
        )

    def _reset_progress(self) -> None:
        self.completed_count = 0
        self.success_count = 0
        self.failure_count = 0
        self.progress_bar.set(0)
        self.success_value.configure(text="0")
        self.failure_value.configure(text="0")
        self.current_label.configure(text="Ready")

    def _set_controls_enabled(self, enabled: bool) -> None:
        state = "normal" if enabled else "disabled"
        for button in (self.files_button, self.folder_button, self.export_button, self.convert_button):
            button.configure(state=state)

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
