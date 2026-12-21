$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$root = Join-Path $repo 'data/processed/railscope-next'
$exe = Join-Path $PSScriptRoot 'target/codex-five-tasks-20261220/railscope-next.exe'
$research = Join-Path $root 'research/research.sqlite'
$junctions = Join-Path $root 'research/junction-names-ownership-v4-20261220.sqlite'
$ownership = Join-Path $root 'research/endpoint-ownership-china-osm-202609-v3.sqlite'

$release = Join-Path $PSScriptRoot 'target/channel-office-20261221-v1'
$releaseExe = Join-Path $release 'railscope-next.exe'
$releaseOwnership = Join-Path $release 'endpoint-ownership-china-osm-202609-v3.sqlite'
$ownershipSetting = Join-Path $root 'research'
if ($env:RAILSCOPE_USE_PREVIOUS_EDITOR -ne '1' -and
    (Test-Path -LiteralPath $releaseExe -PathType Leaf) -and
    (Test-Path -LiteralPath $releaseOwnership -PathType Leaf)) {
    if ((Get-FileHash -LiteralPath $releaseExe -Algorithm SHA256).Hash -ceq '60338CF526F9C3C56E7731C07D9B611F5D4683A6A8C0939ED9A4BAE1BF3DF19D' -and
        (Get-FileHash -LiteralPath $releaseOwnership -Algorithm SHA256).Hash -ceq 'AFAF6D150FB5F682931FF6E45F0EBCF34B8E4BCE340F5DC0C500155D3512DD0F') {
        $exe = $releaseExe
        $ownership = $releaseOwnership
        $ownershipSetting = $releaseOwnership
    }
}

$facilityRelease = Join-Path $PSScriptRoot 'target/facility-names-national-v1'
$facilityExe = Join-Path $facilityRelease 'railscope-next.exe'
$facilityOwnership = Join-Path $facilityRelease 'endpoint-ownership-china-osm-202609-v3.sqlite'
if ($env:RAILSCOPE_USE_PREVIOUS_EDITOR -ne '1' -and
    $env:RAILSCOPE_DISABLE_FACILITY_LABELS -ne '1' -and
    (Test-Path -LiteralPath $facilityExe -PathType Leaf) -and
    (Test-Path -LiteralPath $facilityOwnership -PathType Leaf)) {
    if ((Get-FileHash -LiteralPath $facilityExe -Algorithm SHA256).Hash -ceq '35C402E86F807DF89AF64C651D194D842CEB31B631965D5A2CFEF8EEAA3777F8' -and
        (Get-FileHash -LiteralPath $facilityOwnership -Algorithm SHA256).Hash -ceq 'C14198F868D31608E7DCA0F64FFCDFE26A7E2788DC66CC4D53934D9F4969A5DA') {
        $exe = $facilityExe
        $ownership = $facilityOwnership
        $ownershipSetting = $facilityOwnership
    }
}

foreach ($path in @($exe, $research, $junctions, $ownership)) {
    if (-not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw "启动所需文件不存在：$path"
    }
}

if (-not $env:RAILSCOPE_NEXT_PACKS) { $env:RAILSCOPE_NEXT_PACKS = Join-Path $root 'packs' }
if (-not $env:RAILSCOPE_NEXT_RESEARCH) { $env:RAILSCOPE_NEXT_RESEARCH = $research }
if (-not $env:RAILSCOPE_NEXT_JUNCTION_NAMES) { $env:RAILSCOPE_NEXT_JUNCTION_NAMES = $junctions }
if (-not $env:RAILSCOPE_NEXT_ENDPOINT_OWNERSHIP) { $env:RAILSCOPE_NEXT_ENDPOINT_OWNERSHIP = $ownershipSetting }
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
