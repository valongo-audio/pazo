#!/usr/bin/env pwsh
# Install Pazo skills and register pazo-mcp on Windows.
$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$SrcDir = Join-Path $ScriptDir "src"

if ($env:PYTHONPATH) {
    $env:PYTHONPATH = "$SrcDir;$($env:PYTHONPATH)"
} else {
    $env:PYTHONPATH = $SrcDir
}

if (Get-Command uv -ErrorAction SilentlyContinue) {
    & uv run --no-project --python 3.12 python -m pazo.setup_env --repo-root $ScriptDir @args
} elseif (Get-Command py -ErrorAction SilentlyContinue) {
    & py -3 -m pazo.setup_env --repo-root $ScriptDir @args
} elseif (Get-Command python -ErrorAction SilentlyContinue) {
    & python -m pazo.setup_env --repo-root $ScriptDir @args
} else {
    Write-Error "Pazo setup requires uv or Python 3.12+."
    exit 1
}
exit $LASTEXITCODE
