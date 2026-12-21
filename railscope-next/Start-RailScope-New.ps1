$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$root = Join-Path $repo 'data/processed/railscope-next'
$exe = Join-Path $PSScriptRoot 'target/codex-five-tasks-20261220/railscope-next.exe'
$research = Join-Path $root 'research/research.sqlite'
$junctions = Join-Path $root 'research/junction-names-ownership-v4-20261220.sqlite'
$ownership = Join-Path $root 'research/endpoint-ownership-china-osm-202609-v3.sqlite'

foreach ($path in @($exe, $research, $junctions, $ownership)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "启动所需文件不存在：$path"
    }
}

if (-not $env:RAILSCOPE_NEXT_PACKS) { $env:RAILSCOPE_NEXT_PACKS = Join-Path $root 'packs' }
if (-not $env:RAILSCOPE_NEXT_RESEARCH) { $env:RAILSCOPE_NEXT_RESEARCH = $research }
if (-not $env:RAILSCOPE_NEXT_JUNCTION_NAMES) { $env:RAILSCOPE_NEXT_JUNCTION_NAMES = $junctions }
if (-not $env:RAILSCOPE_NEXT_ENDPOINT_OWNERSHIP) { $env:RAILSCOPE_NEXT_ENDPOINT_OWNERSHIP = Join-Path $root 'research' }
if (-not $env:RAILSCOPE_NEXT_PARTIAL) { $env:RAILSCOPE_NEXT_PARTIAL = Join-Path $root 'research/partial-corridor-v1.sqlite' }
if (-not $env:RAILSCOPE_REPAIR_START_SNAPSHOT) { $env:RAILSCOPE_REPAIR_START_SNAPSHOT = 'china-osm-202609-v3' }

if ($env:RAILSCOPE_VERIFY_LAUNCH_ONLY -eq '1') {
    [pscustomobject]@{
        executable = $exe
        sha256 = (Get-FileHash -LiteralPath $exe -Algorithm SHA256).Hash
        research = $env:RAILSCOPE_NEXT_RESEARCH
        packs = $env:RAILSCOPE_NEXT_PACKS
        junctions = $env:RAILSCOPE_NEXT_JUNCTION_NAMES
        ownership = $env:RAILSCOPE_NEXT_ENDPOINT_OWNERSHIP
        snapshot = $env:RAILSCOPE_REPAIR_START_SNAPSHOT
    } | ConvertTo-Json -Compress
    exit 0
}

Start-Process -FilePath $exe -WorkingDirectory $repo
