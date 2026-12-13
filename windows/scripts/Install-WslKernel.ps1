#Requires -Version 7.0
[CmdletBinding()]
param(
    [string]$DestinationDirectory = (Join-Path $env:USERPROFILE ".wsl"),
    [string]$Architecture = "x64v3",
    [switch]$Force
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $true

New-Item -ItemType Directory -Path $DestinationDirectory -Force | Out-Null
$DestinationDirectory = (Resolve-Path -LiteralPath $DestinationDirectory).ProviderPath

$headers = @{
    "Accept"     = "application/vnd.github+json"
    "User-Agent" = "PowerShell"
}
if ($env:GITHUB_TOKEN) {
    $headers["Authorization"] = "Bearer $env:GITHUB_TOKEN"
}

$releasesUrl = "https://api.github.com/repos/Locietta/xanmod-kernel-WSL2/releases?per_page=10"
Write-Host "Fetching XanMod WSL2 kernel release metadata..."
$releases = Invoke-RestMethod -Uri $releasesUrl -Headers $headers
$release = $releases |
    Where-Object { -not $_.draft -and -not $_.prerelease -and $_.tag_name -notmatch '-lts|-rt|-PR' } |
    Select-Object -First 1

if (-not $release) {
    throw "No matching XanMod MAIN release found."
}

$kernelName = "bzImage-$Architecture"
$addonsArchiveName = "bzImage-$Architecture-addons.vhdx.7z"
$addonsFileName = "bzImage-$Architecture-addons.vhdx"

$kernelAsset = $release.assets | Where-Object { $_.name -eq $kernelName } | Select-Object -First 1
$addonsAsset = $release.assets | Where-Object { $_.name -eq $addonsArchiveName } | Select-Object -First 1

if (-not $kernelAsset) {
    throw "Kernel asset '$kernelName' not found in release $($release.tag_name)."
}
if (-not $addonsAsset) {
    throw "Addons archive '$addonsArchiveName' not found in release $($release.tag_name)."
}
if (-not $kernelAsset.digest -or -not $addonsAsset.digest) {
    throw "SHA-256 digest metadata was missing in release $($release.tag_name)."
}

$expectedKernelHash = ($kernelAsset.digest -replace '^sha256:', '').ToUpperInvariant()
$expectedArchiveHash = ($addonsAsset.digest -replace '^sha256:', '').ToUpperInvariant()

$kernelPath = Join-Path -Path $DestinationDirectory -ChildPath $kernelName
$addonsPath = Join-Path -Path $DestinationDirectory -ChildPath $addonsFileName

if (-not $Force -and (Test-Path -LiteralPath $kernelPath) -and (Test-Path -LiteralPath $addonsPath)) {
    if ((Get-FileHash -LiteralPath $kernelPath -Algorithm SHA256).Hash -eq $expectedKernelHash) {
        Write-Host "Custom WSL2 kernel ($kernelName, $($release.tag_name)) is already up to date."
        return
    }
}

Write-Host "Installing XanMod WSL2 kernel $($release.tag_name) ($Architecture)..."
$stagingDir = Join-Path -Path $env:TEMP -ChildPath "wsl-kernel-$([guid]::NewGuid().ToString('N'))"
New-Item -ItemType Directory -Path $stagingDir -Force | Out-Null

try {
    $stagedKernelPath = Join-Path -Path $stagingDir -ChildPath $kernelName
    $stagedArchivePath = Join-Path -Path $stagingDir -ChildPath $addonsArchiveName
    $stagedAddonsPath = Join-Path -Path $stagingDir -ChildPath $addonsFileName

    Write-Host "Downloading $kernelName ($([Math]::Round($kernelAsset.size / 1MB, 2)) MB)..."
    Invoke-WebRequest -Uri $kernelAsset.browser_download_url -OutFile $stagedKernelPath
    if ((Get-FileHash -LiteralPath $stagedKernelPath -Algorithm SHA256).Hash -ne $expectedKernelHash) {
        throw "SHA-256 mismatch for downloaded $kernelName."
    }

    Write-Host "Downloading $addonsArchiveName ($([Math]::Round($addonsAsset.size / 1MB, 2)) MB)..."
    Invoke-WebRequest -Uri $addonsAsset.browser_download_url -OutFile $stagedArchivePath
    if ((Get-FileHash -LiteralPath $stagedArchivePath -Algorithm SHA256).Hash -ne $expectedArchiveHash) {
        throw "SHA-256 mismatch for downloaded $addonsArchiveName."
    }

    Write-Host "Extracting $addonsFileName..."
    & tar.exe -xf $stagedArchivePath -C $stagingDir
    if (-not (Test-Path -LiteralPath $stagedAddonsPath)) {
        throw "Extraction completed but $stagedAddonsPath was not found."
    }

    if (Get-Command -Name "wsl.exe" -ErrorAction SilentlyContinue) {
        $previousWslUtf8 = $env:WSL_UTF8
        try {
            $env:WSL_UTF8 = "1"
            $running = @(& wsl.exe --list --running --quiet 2>$null | Where-Object { $_.Trim() })
        }
        catch {
            $running = @()
        }
        finally {
            $env:WSL_UTF8 = $previousWslUtf8
        }

        if ($running.Count -gt 0) {
            Write-Host "Shutting down running WSL instances to release file locks..."
            & wsl.exe --shutdown
        }
    }

    Move-Item -LiteralPath $stagedKernelPath -Destination $kernelPath -Force
    Move-Item -LiteralPath $stagedAddonsPath -Destination $addonsPath -Force

    Write-Host "Successfully installed $kernelName and $addonsFileName to $DestinationDirectory."
}
finally {
    Remove-Item -LiteralPath $stagingDir -Recurse -Force -ErrorAction SilentlyContinue
}
