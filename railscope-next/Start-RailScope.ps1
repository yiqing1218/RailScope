$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$configPath = Join-Path $PSScriptRoot 'apps/desktop/src-tauri/tauri.conf.json'
$guidePath = Join-Path $PSScriptRoot 'README.md'

try {
    $config = Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json
    $builds = @('release-next', 'release', 'debug')
    $base = Join-Path $PSScriptRoot 'target/release-next/railscope-next.exe'
    $baseTime = if (Test-Path -LiteralPath $base -PathType Leaf) { (Get-Item -LiteralPath $base).LastWriteTimeUtc } else { [DateTime]::MinValue }
    $staged = foreach ($slot in 'release-ready-corridor-proof', 'release-ready-corridor', 'release-ready-next', 'release-ready') {
        $file = Join-Path $PSScriptRoot "target/$slot/railscope-next.exe"
        if ((Test-Path -LiteralPath $file -PathType Leaf) -and (Get-Item -LiteralPath $file).LastWriteTimeUtc -gt $baseTime) {
            [pscustomobject]@{ Name = $slot; Time = (Get-Item -LiteralPath $file).LastWriteTimeUtc }
        }
    }
    if ($staged) { $builds = @($staged | Sort-Object Time -Descending | ForEach-Object Name) + $builds }
    $detected = foreach ($build in $builds) {
        $path = Join-Path $PSScriptRoot "target/$build/railscope-next.exe"
        if (-not (Test-Path -LiteralPath $path -PathType Leaf)) { continue }

        $version = [Diagnostics.FileVersionInfo]::GetVersionInfo($path).ProductVersion
        if ($version -eq $config.version) {
            if (-not $env:RAILSCOPE_NEXT_PACKS) {
                $env:RAILSCOPE_NEXT_PACKS = Join-Path $repo 'data/processed/railscope-next/packs'
            }
            Start-Process -FilePath $path -WorkingDirectory $repo
            exit 0
        }
        "$build ($version)"
    }

    [Console]::Error.WriteLine("RailScope Next $($config.version) is required. No matching executable was found.")
    if ($detected) { [Console]::Error.WriteLine("Local executables: $($detected -join ', ').") }
    [Console]::Error.WriteLine("Build instructions: $guidePath")
} catch {
    [Console]::Error.WriteLine($_.Exception.Message)
}
exit 1
