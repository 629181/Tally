param(
    [string]$ServiceName = 'TallyCloudApi',
    [string]$BackendDir = $PSScriptRoot,
    [string]$NodeExe = 'C:\Program Files\nodejs\node.exe',
    [string]$NssmExe = 'nssm'
)

$ErrorActionPreference = 'Stop'

if (-not (Test-Path (Join-Path $BackendDir '.env'))) {
    throw '.env file not found. Copy .env.example to .env and fill it before installing the service.'
}

if (-not (Test-Path $NodeExe)) {
    throw "Node executable not found at: $NodeExe"
}

$indexJs = Join-Path $BackendDir 'index.js'
if (-not (Test-Path $indexJs)) {
    throw "index.js not found at: $indexJs"
}

$nssmCmd = Get-Command $NssmExe -ErrorAction Stop

& $nssmCmd.Source stop $ServiceName | Out-Null
& $nssmCmd.Source remove $ServiceName confirm | Out-Null

& $nssmCmd.Source install $ServiceName $NodeExe $indexJs
& $nssmCmd.Source set $ServiceName AppDirectory $BackendDir
& $nssmCmd.Source set $ServiceName Start SERVICE_AUTO_START
& $nssmCmd.Source set $ServiceName AppStdout (Join-Path $BackendDir 'logs\api-service.out.log')
& $nssmCmd.Source set $ServiceName AppStderr (Join-Path $BackendDir 'logs\api-service.err.log')
& $nssmCmd.Source set $ServiceName AppRotateFiles 1
& $nssmCmd.Source set $ServiceName AppRotateOnline 1

New-Item -ItemType Directory -Force -Path (Join-Path $BackendDir 'logs') | Out-Null

Write-Host "Service installed: $ServiceName"
Write-Host "Start it with: nssm start $ServiceName"
