# ARW to JPG Converter System Design

## Purpose

The application converts Sony `.ARW` RAW files into high-quality JPG files through a minimal Windows desktop GUI. It is optimized for a simple local workflow: select files or a folder, choose an export folder, convert, and review results.

## User Flow

1. The user opens the desktop app.
2. The user chooses an ARW source from the first step card.
3. The source modal lets the user select individual `.ARW` files or select a folder.
4. Folder selection scans only the selected folder and ignores subfolders.
5. Non-ARW files, including existing JPGs, are ignored.
6. The user chooses an export folder from the second step card.
7. The user starts conversion from the third step card.
8. The app shows progress, compact stats, current state, a Stop button, and a per-file log.
9. If a matching JPG already exists in the export folder, the ARW is skipped as already converted.
10. The user can press Stop during conversion; active conversions finish cleanly and queued files are cancelled.

## Interface Direction

The desktop UI uses a minimal black-and-white glassmorphism direction: dark shell, soft bordered panels, large title, compact workflow cards with the shared section radius, compact progress-header stats, log panel, and a small local-processing footer. Step cards should stay short, rounded, and easy to scan; numbered step badges are true circles. The next required step receives the white highlight, completed steps become subdued, and selected source/export details appear inside their step cards. After a completed or cancelled conversion, no step remains brightly highlighted; source/export stay subdued as completed and the convert card shows `Complete` or `Cancelled`.

Design tokens, sizing, radii, fonts, and step visual states live in `ui_design.py`. `app.py` should own layout, interaction flow, and event handling while importing shared presentation constants from that design module.

## Conversion Pipeline

The conversion core lives in `converter.py`.

- `discover_arw_files(path)` returns a direct file match or top-level ARW files in a folder.
- `make_output_path(input_path, export_dir)` returns the normal JPG destination: `{input stem}.jpg`.
- `convert_arw_to_jpg(input_path, output_path, quality=100)` decodes ARW data with `rawpy` and writes JPG with Pillow.
- `convert_batch(inputs, export_dir, progress_callback, cancel_event, skip_existing=True)` pre-plans work, skips ARWs whose normal JPG already exists, converts with a bounded thread pool, and reports each file result as `converted`, `skipped`, `failed`, or `cancelled`.

## Quality Policy

RAW image data cannot be fully retained in JPG because JPG is a lossy format. The app uses maximum practical JPG output:

- Full-size demosaic with `half_size=False`.
- Camera white balance with `use_camera_wb=True`.
- sRGB output color.
- 8-bit JPEG output.
- JPEG quality `100`.
- Chroma subsampling `0` for 4:4:4 color resolution.
- Optimized progressive JPG.
- If Pillow fails while writing optimized/progressive quality-100 JPG, retry the same quality and 4:4:4 chroma settings as a baseline JPG. This handles files that decode correctly but trigger a Pillow encoder error such as `broken data stream when writing image file`.

Metadata preservation is intentionally out of scope for v1.

## Concurrency and Efficiency

The GUI remains responsive because conversion runs in a background thread. Batch conversion uses a bounded worker pool:

```python
min(4, max(1, os.cpu_count() - 1))
```

Each worker opens, processes, saves, and closes one RAW file. This keeps memory bounded while still allowing multiple files to convert efficiently on modern CPUs.

The batch continues after per-file failures. Failures are reported in the UI log and summary counters.

Cancellation is cooperative. The GUI sets a cancellation event when the user presses Stop. The conversion pipeline stops scheduling new work, cancels queued futures where possible, and waits for already active workers to finish so partially written image files are avoided.

## Dependency Rationale

- `rawpy`: Python wrapper around LibRaw; appropriate for decoding Sony ARW files.
- `Pillow`: mature image encoding library used for writing JPG output.
- `customtkinter`: lightweight Python desktop GUI toolkit that supports a polished minimal dark interface and packages well on Windows.
- `PyInstaller`: packages the Python desktop app into a Windows executable folder.

## Packaging

The supported build path is:

```powershell
.\build.ps1
```

The script installs pinned dependencies from `requirements.txt` and builds a windowed PyInstaller app in `dist\ARW to JPG Converter`.
