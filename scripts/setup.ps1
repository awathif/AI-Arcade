$ErrorActionPreference = 'Stop'
Set-Location (Join-Path $PSScriptRoot '..')
foreach ($svc in @('gateway', 'mystery', 'kitchen', 'quiz')) {
    py -3 -m venv "$svc/.venv"
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & "$svc/.venv/Scripts/python.exe" -m pip install --upgrade pip
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    & "$svc/.venv/Scripts/python.exe" -m pip install -e ./shared
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
    if ($svc -eq 'mystery') {
        & "$svc/.venv/Scripts/python.exe" -m pip install -e './mystery[test]'
    } else {
        & "$svc/.venv/Scripts/python.exe" -m pip install -r "$svc/requirements.txt"
    }
    if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
}
Push-Location nuxt
npm ci
Pop-Location
Write-Host 'Setup complete. Copy .env.example to .env and set long random JWT_SECRET and INTERNAL_SECRET values before starting.'
