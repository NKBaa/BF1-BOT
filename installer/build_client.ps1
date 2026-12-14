[CmdletBinding()]
param([string]$InnoCompiler, [switch]$ClientOnly)

$ErrorActionPreference = 'Stop'
$root = (Resolve-Path (Join-Path $PSScriptRoot '..')).Path
Push-Location -LiteralPath $root
try {
    & python -m PyInstaller --noconfirm --clean --onedir --windowed --name BF1-BOT `
        --icon webui/app.ico --add-data 'webui;webui' --add-data 'data/plugin_manifest.json;data' `
        --add-data 'data/v04_notes.txt;data' --add-data 'data/servers.json;data' --add-data 'data/presets.json;data' `
        --add-data 'version.json;.' --add-data 'CHANGELOG.md;.' --collect-submodules webview main.py
    if ($LASTEXITCODE -ne 0) { throw "PyInstaller failed ($LASTEXITCODE)" }
    if ($ClientOnly) { return }
    if (!$InnoCompiler) {
        $InnoCompiler = @(
            (Join-Path ${env:ProgramFiles(x86)} 'Inno Setup 6/ISCC.exe')
            (Join-Path $env:LOCALAPPDATA 'Programs/Inno Setup 6/ISCC.exe')
            (Get-Command ISCC.exe -ErrorAction SilentlyContinue).Source
        ) | Where-Object { $_ -and (Test-Path -LiteralPath $_ -PathType Leaf) } | Select-Object -First 1
    }
    if (!$InnoCompiler) { throw 'Cannot find the Inno Setup compiler. Pass -InnoCompiler or use -ClientOnly.' }
    $version = (Get-Content -LiteralPath version.json -Raw | ConvertFrom-Json).version
    & $InnoCompiler "/DClientVersion=$version" installer/bf1_bot_setup.iss
    if ($LASTEXITCODE -ne 0) { throw "Inno Setup failed ($LASTEXITCODE)" }
} finally {
    Pop-Location
}
