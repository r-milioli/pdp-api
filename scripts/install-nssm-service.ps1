# Instala a Bridge como serviço Windows via NSSM.
# Pré-requisitos: NSSM no PATH, venv criado, .env configurado.
# Execute em PowerShell elevado (Administrador).

param(
    [string]$ServiceName = "IxBrowserBridge",
    [string]$RepoRoot = (Split-Path -Parent $PSScriptRoot),
    [string]$PythonExe = "",
    [string]$HostAddress = "127.0.0.1",
    [int]$Port = 8787
)

$ErrorActionPreference = "Stop"

if (-not $PythonExe) {
    $venvPython = Join-Path $RepoRoot ".venv\Scripts\python.exe"
    if (Test-Path $venvPython) {
        $PythonExe = $venvPython
    } else {
        $PythonExe = (Get-Command python).Source
    }
}

$nssm = Get-Command nssm -ErrorAction SilentlyContinue
if (-not $nssm) {
    Write-Error "NSSM não encontrado no PATH. Instale de https://nssm.cc/ e tente de novo."
}

Write-Host "Repo: $RepoRoot"
Write-Host "Python: $PythonExe"
Write-Host "Bind: ${HostAddress}:${Port}"

nssm install $ServiceName $PythonExe "-m" "uvicorn" "app.main:app" "--host" $HostAddress "--port" "$Port"
nssm set $ServiceName AppDirectory $RepoRoot
nssm set $ServiceName AppEnvironmentExtra "BRIDGE_CONFIG=$RepoRoot\config.yaml"
nssm set $ServiceName AppStdout (Join-Path $RepoRoot "logs\service-stdout.log")
nssm set $ServiceName AppStderr (Join-Path $RepoRoot "logs\service-stderr.log")
nssm set $ServiceName AppRotateFiles 1
nssm set $ServiceName AppRotateBytes 10485760
nssm set $ServiceName Start SERVICE_AUTO_START
nssm set $ServiceName AppExit Default Restart

New-Item -ItemType Directory -Force -Path (Join-Path $RepoRoot "logs") | Out-Null

Write-Host "Serviço '$ServiceName' instalado."
Write-Host "Configure BRIDGE_API_KEY no ambiente do serviço (nssm edit $ServiceName) antes de iniciar."
Write-Host "Depois: nssm start $ServiceName"