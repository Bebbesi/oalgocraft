$ErrorActionPreference = 'Stop'

$projectPath = Join-Path $PSScriptRoot 'NeoForgeServerManager.csproj'
$sourcePath = Join-Path $PSScriptRoot 'bin\Release\net8.0-windows'
$releasePath = Join-Path $PSScriptRoot 'release-OalgoCraftServer'

dotnet build $projectPath --configuration Release
if ($LASTEXITCODE -ne 0) { throw 'Build failed.' }

if (Test-Path -LiteralPath $releasePath) { Remove-Item -LiteralPath $releasePath -Recurse -Force }
New-Item -ItemType Directory -Force -Path $releasePath | Out-Null
$requiredFiles = @(
  'OalgoCraft.Server.exe',
  'OalgoCraft.Server.dll',
  'OalgoCraft.Server.deps.json',
  'OalgoCraft.Server.runtimeconfig.json'
)
foreach ($fileName in $requiredFiles) {
  $sourceFile = Join-Path $sourcePath $fileName
  if (-not (Test-Path -LiteralPath $sourceFile)) { throw "Build output is missing $fileName" }
}
Copy-Item -Path (Join-Path $sourcePath '*') -Destination $releasePath -Recurse -Force
Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'README.md') -Destination (Join-Path $releasePath 'README.md') -Force
$archivePath = Join-Path $PSScriptRoot 'OalgoCraftServer-win-x64.zip'
Compress-Archive -Path (Join-Path $releasePath '*') -DestinationPath $archivePath -Force

Write-Host "Packaged app: $(Join-Path $releasePath 'OalgoCraft.Server.exe')"
Write-Host "Distribution archive: $archivePath"
