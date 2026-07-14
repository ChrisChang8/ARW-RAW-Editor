# ARW to JPG Converter System Design

## Purpose

The application converts Sony `.ARW` RAW files into high-quality JPG files through a minimal Windows desktop GUI. It is optimized for a simple local workflow: select files or a folder, choose an export folder, convert, and review results.

## User Flow

1. The user opens the desktop app.
2. The user selects individual `.ARW` files or selects a folder.
3. Folder selection scans only the selected folder and ignores subfolders.
4. Non-ARW files, including existing JPGs, are ignored.
5. The user selects an export folder.
6. The user starts conversion.
7. The app shows progress, success count, failure count, current file, and a per-file log.

## Conversion Pipeline

The conversion core lives in `converter.py`.

- `discover_arw_files(path)` returns a direct file match or top-level ARW files in a folder.
- `make_output_path(input_path, export_dir)` creates a non-overwriting JPG destination.
- `convert_arw_to_jpg(input_path, output_path, quality=100)` decodes ARW data with `rawpy` and writes JPG with Pillow.
- `convert_batch(inputs, export_dir, progress_callback)` pre-plans unique output paths, converts with a bounded thread pool, and reports each file result.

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
