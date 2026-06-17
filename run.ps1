# Run backend (FastAPI :8000) + frontend (Vite :5173) together. Closing the window stops both.
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path backend\.venv)) { python -m venv backend\.venv }
& backend\.venv\Scripts\python.exe -m pip install -q -r backend\requirements.txt
if (-not (Test-Path frontend\node_modules)) { Push-Location frontend; npm install; Pop-Location }

$env:PYTHONUTF8 = "1"; $env:PYTHONPATH = "src"
$back = Start-Process -PassThru -FilePath backend\.venv\Scripts\uvicorn.exe -ArgumentList "api:app","--reload","--port","8000" -WorkingDirectory backend
$front = Start-Process -PassThru -FilePath "npm.cmd" -ArgumentList "run","dev" -WorkingDirectory frontend
try { Wait-Process -Id $back.Id, $front.Id }
finally { Stop-Process -Id $back.Id, $front.Id -ErrorAction SilentlyContinue }
