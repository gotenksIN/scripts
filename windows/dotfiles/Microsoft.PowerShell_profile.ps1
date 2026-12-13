# Init oh-my-posh
oh-my-posh init pwsh --config star | Invoke-Expression

Import-Module -Name Microsoft.WinGet.CommandNotFound
Import-Module -Name Terminal-Icons

# Set git aliases from commmon/aliases
function gita { git add @args }
function gitc { git commit -S --signoff @args }
function gitcp { git cherry-pick @args }
function gitcpc { git cherry-pick --continue }
function gitf { git fetch @args }
function gitp { git push @args }
function gitfp { git push -f @args }
function gitr { git reset @args }
function gitrh { git reset --hard @args }

# Add some easy download aliases
function quick_download { aria2c -x16 @args }

function Update-WslKernel {
    [CmdletBinding()]
    param(
        [string]$Architecture = "x64v3",
        [switch]$Force
    )

    $profileTarget = (Get-Item -LiteralPath $PROFILE -ErrorAction SilentlyContinue)?.ResolveLinkTarget($true)
    $repoRoot = $profileTarget ? (Split-Path -Parent (Split-Path -Parent $profileTarget.FullName)) : (Join-Path $env:USERPROFILE "scripts\windows")
    $kernelScript = Join-Path $repoRoot "scripts\Install-WslKernel.ps1"

    if (-not (Test-Path -LiteralPath $kernelScript)) {
        throw "Install-WslKernel script not found: $kernelScript"
    }

    & $kernelScript @PSBoundParameters
}
Set-Alias -Name update-kernel -Value Update-WslKernel

# Clear terminal once profile is finished loading
clear
