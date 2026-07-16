$ErrorActionPreference = "Stop"

$python = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    $python = "python"
}

& $python -m pip install -r requirements.txt
& $python -m PyInstaller `
    --name "ARW RAW Editor" `
    --windowed `
    --onedir `
    --noconfirm `
    --clean `
    --collect-all customtkinter `
    --collect-binaries rawpy `
    main.py

Write-Host "Build complete. Open dist\ARW RAW Editor\ARW RAW Editor.exe"
