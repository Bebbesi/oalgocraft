param(
    [int]$MaxMemGB = 4,
    [int]$Port = 25569,
    [string]$World = "",
    [string]$JdkDir = "",
    [string]$ServerDir = "",
    [string]$AotCache = "",
    [switch]$AotTrain,
    [switch]$UseZGC,
    [switch]$EnableNativeAccess,
    [switch]$Background
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$Cfg = Get-Content (Join-Path $ScriptDir "platform.json") -Raw | ConvertFrom-Json

$ResolvedJdkDir = if ($JdkDir) { $JdkDir } else { $Cfg.jdk.install_dir }
$JavaExe = Join-Path $ResolvedJdkDir "bin\java.exe"
$ResolvedServerDir = if ($ServerDir) { $ServerDir } else { Join-Path $Cfg.runtime_dir "server" }
$WinArgsFile = Join-Path $ResolvedServerDir "libraries\net\neoforged\neoforge\$($Cfg.neoforge_version)\win_args.txt"

if (-not (Test-Path $JavaExe)) {
    throw "JDK not found at $JavaExe. Run bootstrap.ps1 or pass -JdkDir."
}
if (-not (Test-Path $WinArgsFile)) {
    throw "NeoForge win_args.txt not found at $WinArgsFile. Run bootstrap.ps1 first."
}

$argsList = @(
    "-Xms1G"
    "-Xmx${MaxMemGB}G"
)
if ($UseZGC) {
    # Generational ZGC is default in JDK 24+; -XX:+ZGenerational was removed in JDK 26
    $argsList += "-XX:+UseZGC"
} else {
    $argsList += @(
        "-XX:+UseG1GC"
        "-XX:MaxGCPauseMillis=100"
    )
}
$argsList += @(
    "-XX:+UseStringDeduplication"
    "-XX:+DisableExplicitGC"
    "-Dfile.encoding=UTF-8"
    "-Dneoforge.readTimeout=300"
)
if ($EnableNativeAccess) {
    $argsList += "--enable-native-access=ALL-UNNAMED"
}
if ($AotCache) {
    if ($AotTrain) {
        $aotParent = Split-Path -Parent $AotCache
        if ($aotParent -and -not (Test-Path $aotParent)) {
            New-Item -ItemType Directory -Force -Path $aotParent | Out-Null
        }
        $argsList += "-XX:AOTCacheOutput=$AotCache"
    } elseif (Test-Path $AotCache) {
        $argsList += "-XX:AOTCache=$AotCache"
    }
}
$argsList += @(
    "@libraries/net/neoforged/neoforge/$($Cfg.neoforge_version)/win_args.txt"
    "nogui"
    "--port"
    "$Port"
)
if ($World) {
    $argsList += @("--world", $World)
}

if ($Background) {
    $stdoutLog = Join-Path $ResolvedServerDir "stdout.log"
    $stderrLog = Join-Path $ResolvedServerDir "stderr.log"
    $proc = Start-Process -FilePath $JavaExe -ArgumentList $argsList -WorkingDirectory $ResolvedServerDir -RedirectStandardOutput $stdoutLog -RedirectStandardError $stderrLog -PassThru -WindowStyle Hidden
    Write-Host "[platform] Started MC 26.4 / NeoForge $($Cfg.neoforge_version) server PID=$($proc.Id) (JDK=$ResolvedJdkDir)"
    Write-Host "[platform] Logs: $stdoutLog / $stderrLog"
    return $proc
} else {
    Push-Location $ResolvedServerDir
    try {
        & $JavaExe @argsList
    } finally {
        Pop-Location
    }
}
