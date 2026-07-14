$ErrorActionPreference = "Stop"

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $python = "python"
}

& $python -m pip install -r requirements.txt
& $python -m PyInstaller `
    --name "ARW to JPG Converter" `
    --windowed `
    --onedir `
    --noconfirm `
    --clean `
    --collect-all customtkinter `
    --collect-binaries rawpy `
    main.py

Write-Host "Build complete. Open dist\ARW to JPG Converter\ARW to JPG Converter.exe"
