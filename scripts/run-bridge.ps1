# Sobe a Bridge em foreground (bind loopback).
param(
    [string]$RepoRoot = (Split-Path -Parent $PSScriptRoot),
    [string]$HostAddress = "127.0.0.1",
    [int]$Port = 8787
)

$ErrorActionPreference = "Stop"
Set-Location $RepoRoot

$python = Join-Path $RepoRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) {
    Write-Error "Venv não encontrado. Crie com: python -m venv .venv && .\.venv\Scripts\pip install -r requirements.txt"
}

if (-not (Test-Path (Join-Path $RepoRoot ".env"))) {
    Write-Warning ".env não encontrado; usando defaults / variáveis de ambiente."
}

& $python -m uvicorn app.main:app --host $HostAddress --port $Port