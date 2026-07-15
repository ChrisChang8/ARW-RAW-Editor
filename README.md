# ARW to JPG Converter

A small Windows desktop app for converting Sony `.ARW` RAW files to maximum-quality JPG exports.

## Workflow Notes

- If the expected JPG already exists in the export folder, the app treats that ARW as already converted and skips it instead of creating duplicate `-1` or `-2` files.
- During conversion, use **Stop** to request a clean cancellation. Active conversions finish, queued files are cancelled, and completed/skipped/failed/cancelled counts stay visible in the summary.
- After a completed or cancelled run, the step highlight resets to a subdued completed/cancelled state until the source or export folder changes.

## Run Locally

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py
```

## Build the EXE

```powershell
.\build.ps1
```

The packaged app will be created at:

```text
dist\ARW to JPG Converter\ARW to JPG Converter.exe
```

## Quality Note

JPEG is lossy, so it cannot preserve all RAW sensor data. This app uses maximum practical JPEG settings: full-size demosaic, camera white balance, sRGB output, quality `100`, 4:4:4 chroma subsampling, optimized progressive JPG. If Pillow cannot write the optimized/progressive variant for a specific image, the app retries as a baseline quality-100 JPG.
