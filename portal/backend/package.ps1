$ErrorActionPreference = 'Stop'
$root = $PSScriptRoot
$project = Join-Path $root 'NumberGuard.Plugins\NumberGuard.Plugins.csproj'
dotnet build $project --configuration Release
if ($LASTEXITCODE -ne 0) { throw 'Plugin build failed.' }
$output = Join-Path $root 'dist'
New-Item -ItemType Directory -Force -Path $output | Out-Null
$assembly = Join-Path $root 'NumberGuard.Plugins\bin\Release\net462\NumberGuard.Plugins.dll'
$zip = Join-Path $output 'NumberGuard.Plugin.Package.zip'
Compress-Archive -Path $assembly,(Join-Path $root 'README.md') -DestinationPath $zip -Force
Write-Host "Assembly: $assembly"
Write-Host "Package:  $zip"
