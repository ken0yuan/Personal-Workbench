[CmdletBinding()]
param(
    [string]$Python = "python.exe",
    [string]$Cache = (Join-Path $PSScriptRoot ".build\downloads"),
    [string]$Output = (Join-Path $PSScriptRoot "dist"),
    [switch]$Offline,
    [switch]$DownloadOnly
)
$ErrorActionPreference = "Stop"
$exe = (Get-Command -Name $Python -CommandType Application -ErrorAction Stop | Select-Object -First 1).Source
$options = @("-I", "-B", "-X", "utf8", "$PSScriptRoot\packaging\windows\build.py", "--cache", $Cache, "--output", $Output)
if ($Offline) { $options += "--offline" }
if ($DownloadOnly) { $options += "--download-only" }
& $exe @options
if ($LASTEXITCODE -ne 0) { throw "Personal Workbench build failed (exit $LASTEXITCODE)." }
