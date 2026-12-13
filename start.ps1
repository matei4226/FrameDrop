# FrameDrop: start the API (:8000) and the website (:3000) on localhost.
#   .\start.ps1            localhost only
#   .\start.ps1 -Public    also run the Cloudflare tunnel for framedrop.online
#   .\start.ps1 -Stop      stop the API, the website and the framedrop tunnel
param([switch]$Public, [switch]$Stop)

$root = $PSScriptRoot
$web = "$root\apps\web"
$node = 'C:\Program Files\nodejs'
$cloudflared = "$env:USERPROFILE\tools\cloudflared.exe"
$tunnelConfig = "$env:USERPROFILE\.cloudflared\framedrop.yml"

function Get-Listener($port) {
    Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
}
# Only the framedrop tunnel: other cloudflared processes on this machine are left alone.
function Get-FramedropTunnel {
    Get-CimInstance Win32_Process -Filter "Name='cloudflared.exe'" | Where-Object { $_.CommandLine -like '*framedrop.yml*' }
}

if ($Stop) {
    foreach ($port in 3000, 8000) {
        $c = Get-Listener $port
        if ($c) { Stop-Process -Id $c.OwningProcess -Force; "stopped port $port" }
    }
    Get-FramedropTunnel | ForEach-Object { Stop-Process -Id $_.ProcessId -Force; 'stopped framedrop tunnel' }
    return
}

$env:Path = "$env:Path;$node"
New-Item -ItemType Directory -Force "$web\.logs" | Out-Null

if (Get-Listener 8000) { 'API already running on :8000' }
else { & "$root\services\api\run_dev.ps1" | Out-Null; 'API starting on :8000' }

if (Get-Listener 3000) { 'Website already running on :3000' }
else {
    if (-not (Test-Path "$web\.next\BUILD_ID")) {
        'No build found, building (about a minute)...'
        Push-Location $web; npm run build; $ok = $LASTEXITCODE -eq 0; Pop-Location
        if (-not $ok) { throw 'Website build failed' }
    }
    Start-Process -FilePath "$node\node.exe" -ArgumentList 'node_modules\next\dist\bin\next', 'start', '-p', '3000' `
        -WorkingDirectory $web -RedirectStandardOutput "$web\.logs\next.log" -RedirectStandardError "$web\.logs\next.err.log" -WindowStyle Hidden
    'Website starting on :3000'
}

if ($Public) {
    if (Get-FramedropTunnel) { 'framedrop tunnel already running' }
    else {
        Start-Process -FilePath $cloudflared -ArgumentList '--config', $tunnelConfig, 'tunnel', 'run', 'framedrop' `
            -RedirectStandardOutput "$web\.logs\framedrop-tunnel.log" -RedirectStandardError "$web\.logs\framedrop-tunnel.err.log" -WindowStyle Hidden
        'framedrop tunnel starting: https://framedrop.online'
    }
}

foreach ($url in 'http://localhost:8000/health', 'http://localhost:3000') {
    $up = $false
    foreach ($i in 1..30) {
        try { Invoke-WebRequest $url -UseBasicParsing -TimeoutSec 3 | Out-Null; $up = $true; break } catch { Start-Sleep -Seconds 1 }
    }
    if ($up) { "OK    $url" } else { "FAIL  $url (see storage\qa\tmp\api.err.log or apps\web\.logs\next.err.log)" }
}
