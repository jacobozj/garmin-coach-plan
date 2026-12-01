param(
    [switch]$Verify,
    [switch]$ForceReauth
)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$authCli = Join-Path $projectRoot '.venv\Scripts\garmin-mcp-auth.exe'
if (-not (Test-Path -LiteralPath $authCli)) {
    throw "Falta Garmin MCP. Ejecuta: .\.venv\Scripts\python -m pip install -e '.[test,garmin]'"
}

$tokenDir = if ($env:GARMIN_TOKEN_DIR) {
    [IO.Path]::GetFullPath($env:GARMIN_TOKEN_DIR)
} else {
    Join-Path $env:LOCALAPPDATA 'GarminCoach\tokens'
}
$tokenParent = Split-Path -Parent $tokenDir
New-Item -ItemType Directory -Path $tokenParent -Force | Out-Null
$env:GARMINTOKENS = $tokenDir
$env:GARMINTOKENS_BASE64 = Join-Path $tokenParent 'tokens_base64'

$cliArgs = @('--token-path', $tokenDir)
if ($Verify) { $cliArgs += '--verify' }
if ($ForceReauth) { $cliArgs += '--force-reauth' }
$previousEncoding = $env:PYTHONIOENCODING
try {
    $env:PYTHONIOENCODING = 'utf-8'
    & $authCli @cliArgs
    $cliExitCode = $LASTEXITCODE
} finally {
    $env:PYTHONIOENCODING = $previousEncoding
}
exit $cliExitCode
