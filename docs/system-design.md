# ARW RAW Editor System Design

## Current Source Of Truth
Last Updated: 7/15/2026
The application is now a minimal Lightroom-like RAW editor and exporter. It remains a local Windows desktop app built with Python, `customtkinter`, `rawpy`, Pillow, and PyInstaller, but the primary workflow is no longer a three-step converter screen. The supported workflow is:

1. Load ARW files from a folder or file picker.
2. Select one ARW at a time from the left file browser.
3. Preview the RAW render in the center workspace.
4. Adjust non-destructive edit settings from the right panel.
5. Use per-file undo/redo while editing.
6. Toggle Compare to view original and edited renders side by side.
7. Zoom, scroll, or drag the preview to inspect image detail.
8. Export checked files or all loaded files to maximum-quality JPG from the Files panel.

The code is package-first so app orchestration, domain state, rendering, export, and reusable UI controls do not live in one file:

- `raw_editor/domain/models.py` owns neutral edit settings and preview result data.
- `raw_editor/domain/history.py` owns per-file undo/redo stacks.
- `raw_editor/imaging/pipeline.py` maps edit settings into `rawpy`, renders previews/full-size images, and applies Pillow post-process edits.
- `raw_editor/export/converter.py` owns JPG export planning, skip-existing behavior, cancellation, and per-file result reporting.
- `raw_editor/ui/design.py` owns design tokens.
- `raw_editor/ui/controls.py` owns editor slider definitions and shared button helpers.
- `raw_editor/ui/app_window.py` owns the desktop window, preview queue, export queue, and user interaction flow.
- `raw_editor/__main__.py` supports `python -m raw_editor`.

Root-level Python modules are intentionally minimized. `main.py` is only a compatibility launcher.

## Editor Behavior

Edits are non-destructive and in-memory for v1. Each loaded ARW path gets an `EditHistory` instance whose current `EditSettings` is the active source of truth. Slider changes update the current preview quickly, then commit to history after a debounce so dragging a slider creates a useful undo step instead of dozens of tiny steps. Numeric entry changes commit immediately on Enter or focus loss.

The compact edit header contains undo, redo, compare, and reset-current actions. The Compare button toggles side-by-side preview mode. The left pane renders the original neutral `EditSettings`; the right pane renders the current edited settings. Export always uses the current settings for each file and never modifies the original ARW.

## Editable Settings

The right edit panel exposes settings that are feasible with the current stack:

- RAW settings mapped into `rawpy.postprocess`: exposure in stops, brightness, camera/auto white balance mode, gamma, noise reduction, and chromatic aberration red/blue scaling.
- Pillow/numpy post-process settings: temperature, tint, highlight recovery, noise smoothing, contrast, saturation, and sharpness.
- Utility actions: undo, redo, compare, reset current, reset all, per-file copy settings, per-file paste settings, and remove checked files from the loaded list.

White balance intentionally exposes only camera and auto modes. Temperature and tint are independent color adjustment sliders so they remain visible in both preview and export without relying on a hidden custom white-balance mode.

## Preview And Export Pipeline

Preview rendering runs on a background thread and posts results back to the Tk event loop through a queue. Preview uses `rawpy.postprocess(half_size=True)` and then fits the image to the preview region. Full-size export uses the same settings with `half_size=False`.

Neutral preview and export renders intentionally match the original converter's `rawpy.postprocess()` tone path: camera white balance, sRGB output, 8-bit output, LibRaw auto-bright enabled, and no forced exposure, brightness, gamma, highlight, or chromatic-aberration override. This keeps a freshly loaded ARW as close as possible to the original converter output and avoids the dark, high-contrast look caused by treating `gamma=1.0` as a rawpy gamma override.

Edit settings are layered on only when they differ from neutral. Exposure, brightness, highlight preservation, gamma, chromatic aberration, and noise reduction are passed to `rawpy` conditionally. The gamma slider is relative to LibRaw's default gamma curve, so the default slider value still means "use the original converter tone" rather than "force linear gamma." Pillow/numpy post-processing then applies temperature, tint, highlight compression, contrast, saturation, noise smoothing, and sharpness when those controls are non-default.

The preview surface is stateful. Single-preview mode owns one reusable canvas, and compare mode owns two reusable canvases. When edits, zoom, or updated renders arrive, the app swaps the image data inside the existing canvas instead of destroying and recreating scrollbars and widgets. This avoids visual flicker and preserves scroll position where practical.

Preview zoom is UI-only and does not trigger a RAW re-render. The existing rendered preview is resized between 25% and 400% in 25% steps. The preview supports scrollbars, mouse-wheel scrolling, and drag-to-pan behavior.

`raw_editor.export.converter.convert_batch()` owns export planning, skip-existing behavior, progress callbacks, cancellation, and per-file failure isolation. The GUI passes `settings_by_path` into the converter so batch export can apply each file's current non-destructive settings.

## Purpose

The application edits Sony `.ARW` RAW files non-destructively and exports high-quality JPG files through a minimal Windows desktop GUI. It is optimized for a simple local workflow: select files or a folder, preview one file at a time, adjust development settings, compare original versus edited output, and export selected or all files.

## User Flow

1. The user opens the desktop app.
2. The app opens on the single editor workspace.
3. The user loads ARWs from the `Files` panel's compact `+` button.
4. Folder selection scans only the selected folder and ignores subfolders.
5. Non-ARW files, including existing JPGs, are ignored.
6. The user selects one ARW from the left file list.
7. The center preview renders the selected ARW.
8. The user adjusts settings in the right edit panel.
9. The user can undo, redo, compare original versus edited output, or reset the current file from compact centered controls in the edit panel header.
10. The user can reset all loaded file edits from the `Files` panel header.
11. The user can copy non-default edits from one file row and paste them to other file rows.
12. The user can check file rows and remove them from the loaded list without deleting source files from disk.
13. The user chooses an export folder from the `Files` panel.
14. The user checks file-row boxes to choose export targets, then exports selected files or exports all loaded files.
15. If a matching JPG already exists in the export folder, the ARW is skipped as already converted.
16. The user can press Stop during export; active conversions finish cleanly and queued files are cancelled.

## Interface Direction

The desktop UI uses one minimal dark workspace:

- Left `Files` panel: ARW loading, file count, reset-all, remove checked files, scrollable file list with per-file export checkboxes and copy/paste edit actions, export folder, Export Selected, Export All, Stop, progress, and status.
- Center preview: current image or side-by-side comparison, with zoom controls, scrollbars, wheel scrolling, and drag-to-pan.
- Right edit panel: centered undo, redo, compare, and reset-current buttons in a fixed header, with edit controls in a scrollable body below.

The screen avoids a crowded top toolbar. File loading is a compact `+` button in the `Files` panel header, alongside Reset and Delete actions for the loaded file set. Undo, redo, and compare are compact symbol buttons in the `Edit` panel header. Export lives in the Files panel because it acts on the loaded file set.

Design tokens, sizing, radii, and fonts live in `raw_editor/ui/design.py`. Reusable button and slider definitions live in `raw_editor/ui/controls.py`.

## Conversion Pipeline

The conversion core lives in `raw_editor/export/converter.py`.

- `discover_arw_files(path)` returns a direct file match or top-level ARW files in a folder.
- `make_output_path(input_path, export_dir)` returns the normal JPG destination: `{input stem}.jpg`.
- `select_recent_unconverted_arws(inputs, export_dir, limit)` returns up to `limit` ARWs sorted by filesystem modified time, newest first, excluding files whose normal JPG already exists. Path text is used as the deterministic tie-breaker.
- `convert_arw_to_jpg(input_path, output_path, quality=100, settings=None)` decodes ARW data with `rawpy`, applies optional edit settings, and writes JPG with Pillow.
- `convert_batch(inputs, export_dir, progress_callback, cancel_event, skip_existing=True, settings_by_path=None)` pre-plans work, skips ARWs whose normal JPG already exists, converts with a bounded thread pool, and reports each file result as `converted`, `skipped`, `failed`, or `cancelled`.

The GUI exports either the active file or all loaded files. It passes the selected ARW list to `convert_batch`, preserving normal skip reporting and applying each file's current edit settings.

When `settings` is `None` or equal to neutral `EditSettings()`, conversion uses the restored original-converter render path. Non-default settings still export non-destructively through the same shared renderer used by preview, so what the user sees in the editor is the same development path used for JPG output.

The GUI validates selected paths immediately before starting conversion. Missing or invalid ARW files and an unavailable export folder are blocking UI errors. The lower-level `convert_batch()` still creates the export directory for direct library use.

## Quality Policy

RAW image data cannot be fully retained in JPG because JPG is a lossy format. The app uses maximum practical JPG output:

- Full-size demosaic with `half_size=False`.
- Camera or auto white balance according to the file's current edit setting.
- sRGB output color.
- 8-bit JPEG output.
- Neutral output preserves LibRaw's default brightness and gamma handling instead of forcing edit parameters into the RAW decode.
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

The script installs pinned dependencies from `requirements.txt` and builds a windowed PyInstaller app in `dist\ARW RAW Editor`.
