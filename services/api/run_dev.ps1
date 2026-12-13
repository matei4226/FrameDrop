# Starts the API (sqlite + local storage + eager celery) on :8000, logging to storage/qa/tmp/api.log
$root = Resolve-Path "$PSScriptRoot\..\.."
$env:CELERY_EAGER = "true"; $env:STORAGE_BACKEND = "local"; Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force "$root\storage\qa\tmp" | Out-Null
Start-Process -FilePath "$root\..\SyntAxis\.venv\Scripts\python.exe" -ArgumentList "-m","uvicorn","app.main:app","--port","8000" `
  -WorkingDirectory "$root\services\api" -RedirectStandardOutput "$root\storage\qa\tmp\api.log" -RedirectStandardError "$root\storage\qa\tmp\api.err.log" -WindowStyle Hidden
