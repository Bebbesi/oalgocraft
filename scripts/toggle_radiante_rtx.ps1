<#
.SYNOPSIS
Safely toggles a client mods/ folder between Iris (base pack) and the optional
Radiante RTX path-tracing addon, backing up the inactive JAR into mods\_disabled_shaders\.

.PARAMETER Mode
Target mode: 'radiante', 'iris', or 'status'.

.PARAMETER ModsDir
Path to the Minecraft client's mods/ directory.

.PARAMETER RadianteJar
Optional path to the staged Radiante-NeoForge-26.4.jar (required on first switch
to 'radiante' if not already cached in mods\_disabled_shaders\).
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [ValidateSet('radiante', 'iris', 'status')]
    [string]$Mode,

    [Parameter(Mandatory = $true)]
    [string]$ModsDir,

    [Parameter(Mandatory = $false)]
    [string]$RadianteJar = ''
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

if (-not (Test-Path -LiteralPath $ModsDir -PathType Container)) {
    throw "Mods directory not found: $ModsDir"
}

$backupDir = Join-Path $ModsDir '_disabled_shaders'

function Get-MatchingJars([string]$dir, [string]$pattern) {
    if (-not (Test-Path -LiteralPath $dir -PathType Container)) { return @() }
    return @(Get-ChildItem -LiteralPath $dir -File -Filter $pattern -ErrorAction SilentlyContinue)
}

$activeIris = @(Get-MatchingJars $ModsDir 'iris-*.jar')
$activeRad  = @(Get-MatchingJars $ModsDir '*radiante*.jar')
$backupIris = @(Get-MatchingJars $backupDir 'iris-*.jar')
$backupRad  = @(Get-MatchingJars $backupDir '*radiante*.jar')

if ($Mode -eq 'status') {
    Write-Output "ModsDir: $ModsDir"
    Write-Output ("Active Iris:     " + ($(if ($activeIris.Count) { ($activeIris.Name -join ', ') } else { 'none' })))
    Write-Output ("Active Radiante: " + ($(if ($activeRad.Count)  { ($activeRad.Name  -join ', ') } else { 'none' })))
    Write-Output ("Backup Iris:     " + ($(if ($backupIris.Count) { ($backupIris.Name -join ', ') } else { 'none' })))
    Write-Output ("Backup Radiante: " + ($(if ($backupRad.Count)  { ($backupRad.Name  -join ', ') } else { 'none' })))
    exit 0
}

New-Item -ItemType Directory -Force -Path $backupDir | Out-Null

if ($Mode -eq 'radiante') {
    $haveProvidedRad = $false
    if ($RadianteJar) {
        if (-not (Test-Path -LiteralPath $RadianteJar -PathType Leaf)) {
            throw "Provided -RadianteJar does not exist: $RadianteJar"
        }
        $haveProvidedRad = $true
    }
    if ($activeRad.Count -eq 0 -and -not $haveProvidedRad -and $backupRad.Count -eq 0) {
        throw "Radiante JAR not found in _disabled_shaders and -RadianteJar was not provided or does not exist."
    }

    foreach ($f in $activeIris) {
        $dst = Join-Path $backupDir $f.Name
        Move-Item -LiteralPath $f.FullName -Destination $dst -Force
        Write-Output "Backed up Iris: $($f.Name) -> _disabled_shaders\$($f.Name)"
    }

    if ($activeRad.Count -gt 0) {
        Write-Output "Radiante already active: $($activeRad.Name -join ', ')"
        exit 0
    }

    if ($haveProvidedRad) {
        $dst = Join-Path $ModsDir (Split-Path -Leaf $RadianteJar)
        Copy-Item -LiteralPath $RadianteJar -Destination $dst -Force
        Write-Output "Installed Radiante: $dst"
    } else {
        foreach ($f in $backupRad) {
            $dst = Join-Path $ModsDir $f.Name
            Move-Item -LiteralPath $f.FullName -Destination $dst -Force
            Write-Output "Restored Radiante from backup: $($f.Name)"
        }
    }
    Write-Output "Mode switched to RADIANTE (RTX hardware required; Iris backed up)."
} elseif ($Mode -eq 'iris') {
    if ($activeIris.Count -eq 0 -and $backupIris.Count -eq 0) {
        throw "No Iris JAR found in $ModsDir or $backupDir."
    }

    foreach ($f in $activeRad) {
        $dst = Join-Path $backupDir $f.Name
        Move-Item -LiteralPath $f.FullName -Destination $dst -Force
        Write-Output "Backed up Radiante: $($f.Name) -> _disabled_shaders\$($f.Name)"
    }

    if ($activeIris.Count -gt 0) {
        Write-Output "Iris already active: $($activeIris.Name -join ', ')"
        exit 0
    }

    foreach ($f in $backupIris) {
        $dst = Join-Path $ModsDir $f.Name
        Move-Item -LiteralPath $f.FullName -Destination $dst -Force
        Write-Output "Restored Iris from backup: $($f.Name)"
    }
    Write-Output "Mode switched to IRIS (base shader pack restored; Radiante backed up)."
}
