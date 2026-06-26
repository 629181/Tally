param(
    [string]$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path,
    [string]$DownloadBaseUrl = "https://downloads.nextgeneng.co.in/tally/downloads",
    [string]$ManifestPath = "https://downloads.nextgeneng.co.in/tally/update-manifest.json",
    [string]$ReleaseNotes = "",
    [string]$RemoteHost = "168.231.120.180",
    [int]$Port = 2222,
    [string]$RemoteUser = "root",
    [string]$RemoteDir = "/var/www/downloads.nextgeneng.co.in/tally/downloads"
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Read-VersionFromRuntimeConfig {
    param([string]$RuntimeConfigFile)
    if (-not (Test-Path $RuntimeConfigFile)) {
        throw "runtime_config.json not found at $RuntimeConfigFile"
    }
    $raw = Get-Content -Path $RuntimeConfigFile -Raw -Encoding UTF8
    $json = $raw | ConvertFrom-Json
    $version = [string]$json.app_version
    if ([string]::IsNullOrWhiteSpace($version)) {
        throw "app_version is missing in $RuntimeConfigFile"
    }
    return $version.Trim()
}

function Update-IssVersion {
    param(
        [string]$IssFile,
        [string]$Version
    )
    if (-not (Test-Path $IssFile)) {
        throw "Inno script not found at $IssFile"
    }

    $content = Get-Content -Path $IssFile -Raw -Encoding UTF8
    $updated = [regex]::Replace(
        $content,
        '#define\s+MyAppVersion\s+"[^"]+"',
        ('#define MyAppVersion "{0}"' -f $Version),
        [System.Text.RegularExpressions.RegexOptions]::IgnoreCase
    )

    if ($updated -eq $content) {
        Write-Warning "MyAppVersion define was not changed; verify $IssFile format."
    }

    Set-Content -Path $IssFile -Value $updated -Encoding UTF8
}

$runtimeConfigFile = Join-Path $ProjectRoot "config\runtime_config.json"
$issFile = Join-Path $ProjectRoot "deploy\OSFollowupSuite.iss"
$buildInstallerDir = Join-Path $ProjectRoot "build\installer"
$deployInstallerDir = Join-Path $ProjectRoot "deploy"
$manifestFile = Join-Path $ProjectRoot "deploy\update-manifest.json"

$version = Read-VersionFromRuntimeConfig -RuntimeConfigFile $runtimeConfigFile
$installerName = "Tally-Setup-$version.exe"
$buildInstaller = Join-Path $buildInstallerDir $installerName
$deployInstaller = Join-Path $deployInstallerDir $installerName

Update-IssVersion -IssFile $issFile -Version $version

if (-not (Test-Path $buildInstaller)) {
    throw "Expected installer not found: $buildInstaller. Build installer first and rerun."
}

$buildHash = (Get-FileHash -Path $buildInstaller -Algorithm SHA256).Hash
$copied = $false

if (Test-Path $deployInstaller) {
    $deployHash = (Get-FileHash -Path $deployInstaller -Algorithm SHA256).Hash
    if ($deployHash -ne $buildHash) {
        Write-Warning "deploy/$installerName differs from build/installer/$installerName."
        Copy-Item -Path $buildInstaller -Destination $deployInstaller -Force
        $copied = $true
    }
} else {
    Copy-Item -Path $buildInstaller -Destination $deployInstaller -Force
    $copied = $true
}

$downloadUrl = "{0}/{1}" -f $DownloadBaseUrl.TrimEnd('/'), $installerName

$manifest = [ordered]@{
    latest_version = $version
    download_url = $downloadUrl
    notes = $ReleaseNotes
}

$manifestJson = $manifest | ConvertTo-Json
$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($manifestFile, $manifestJson, $utf8NoBom)

Write-Host "Version:             $version"
Write-Host "Installer:           $buildInstaller"
Write-Host "SHA256:              $buildHash"
Write-Host "Deploy copy updated: $copied"
Write-Host "Manifest file:       $manifestFile"
Write-Host "Manifest URL:        $ManifestPath"
Write-Host ""
Write-Host "Upload commands (run manually):"
Write-Host ('scp -P {0} "{1}" {2}@{3}:{4}/' -f $Port, $buildInstaller, $RemoteUser, $RemoteHost, $RemoteDir)
Write-Host ('scp -P {0} "{1}" {2}@{3}:{4}/../update-manifest.json' -f $Port, $manifestFile, $RemoteUser, $RemoteHost, $RemoteDir)
Write-Host ""
Write-Host "After upload, verify remote hash:"
Write-Host ('ssh -p {0} {1}@{2} "sha256sum {3}/{4}"' -f $Port, $RemoteUser, $RemoteHost, $RemoteDir, $installerName)
