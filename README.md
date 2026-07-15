# ARW RAW Editor

A small Windows desktop app for previewing, non-destructively editing, comparing, and exporting Sony `.ARW` RAW files to maximum-quality JPGs.

## Workflow Notes

- Use the `Files` panel to load ARWs, choose an export folder, and export checked files or all loaded files.
- Use the checkbox beside each filename to choose files for **Export Selected**.
- Use the center preview to inspect one image at a time and the right edit panel to adjust non-destructive settings.
- Use the preview `+`, `-`, and `1:1` controls to zoom. While zoomed, scroll or drag the preview to inspect different parts of the image.
- Use the compact edit controls for undo, redo, side-by-side compare, and resetting the current file.
- White balance supports camera and auto modes. Temperature and tint remain separate color controls.
- If the expected JPG already exists in the export folder, the app treats that ARW as already converted and skips it instead of creating duplicate `-1` or `-2` files.
- During export, use **Stop** to request a clean cancellation. Active conversions finish, queued files are cancelled, and completed/skipped/failed/cancelled counts stay visible in the summary.

## Run Locally

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m raw_editor
```

## Build the EXE

```powershell
.\build.ps1
```

The packaged app will be created at:

```text
dist\ARW RAW Editor\ARW RAW Editor.exe
```

## Quality Note

JPEG is lossy, so it cannot preserve all RAW sensor data. This app uses maximum practical JPEG settings: full-size demosaic, camera white balance, sRGB output, quality `100`, 4:4:4 chroma subsampling, optimized progressive JPG. If Pillow cannot write the optimized/progressive variant for a specific image, the app retries as a baseline quality-100 JPG.
