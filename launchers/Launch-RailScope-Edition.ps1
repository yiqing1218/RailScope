param(
    [Parameter(Mandatory)][ValidateSet('Formal','Test')][string]$Mode,
    [switch]$Verify,
    [switch]$September
)
$ErrorActionPreference='Stop'
Import-Module -Name (Join-Path $PSHOME 'Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1') -ErrorAction Stop
function HashFile([string]$path) {
    $hash=[Security.Cryptography.SHA256]::Create()
    $stream=[IO.File]::OpenRead($path)
    try { return [BitConverter]::ToString($hash.ComputeHash($stream)).Replace('-','') }
    finally { $stream.Dispose(); $hash.Dispose() }
}
$repo=Split-Path -Parent $PSScriptRoot
$data=Join-Path $repo 'data\processed\railscope-next'

$debug='B65EC45591457BD64ECBF3A42170CAB0080C5BA6DE40F419C3D0B030D0F6598F'
foreach($name in @('RAILSCOPE_VERIFY_LAUNCH_ONLY','RAILSCOPE_USE_PREVIOUS_EDITOR','RAILSCOPE_DISABLE_FACILITY_LABELS',
  'RAILSCOPE_REPAIR_START_SNAPSHOT','RAILSCOPE_ISOLATED_BATCH','RAILSCOPE_NO_FORMAL_WRITE',
  'RAILSCOPE_NEXT_PACKS','RAILSCOPE_NEXT_RESEARCH','RAILSCOPE_NEXT_PROFILE','RAILSCOPE_NEXT_PARTIAL',
  'RAILSCOPE_NEXT_JUNCTION_NAMES','RAILSCOPE_NEXT_ENDPOINT_OWNERSHIP','RAILSCOPE_NEXT_DIRECTION_CORRECTIONS',
  'RAILSCOPE_NEXT_DIRECTION_CORRECTIONS_SHA256','RAILSCOPE_NEXT_LIFECYCLE_CORRECTIONS','RAILSCOPE_NEXT_LIFECYCLE_CORRECTIONS_SHA256',
  'WEBVIEW2_USER_DATA_FOLDER','WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS')) {
    [Environment]::SetEnvironmentVariable($name,$null,'Process')
}
function AssertHash($path,$hash){
    if(!(Test-Path -LiteralPath $path -PathType Leaf) -or (HashFile $path) -cne $hash){
        throw "入口所需的已核准文件不存在或不匹配：$path"
    }
}
function ShowExisting([string]$path,[string]$title){
    $p=Get-Process -Name ([IO.Path]::GetFileNameWithoutExtension($path)) -ErrorAction SilentlyContinue |
       Where-Object {$_.Path -ieq $path -and $_.MainWindowHandle -ne 0 -and (!$title -or $_.MainWindowTitle -ceq $title)}|Select-Object -First 1
    if(!$p){return $false}
    try { [void](New-Object -ComObject WScript.Shell).AppActivate([int]$p.Id) } catch {}
    return $true
}
if($Mode -eq 'Formal'){
    $pin=Get-Content -LiteralPath (Join-Path $repo 'RailScope-Formal-Release.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    if($pin.schema -ne 1 -or $pin.releaseId -cnotmatch '^RS-[0-9]{8}-[A-Z0-9-]+$' -or
       $pin.executableSha256 -cnotmatch '^[A-F0-9]{64}$' -or $pin.selectorSha256 -cnotmatch '^[A-F0-9]{64}$' -or
       $pin.snapshot -cnotmatch '^china-osm-[a-z0-9-]+$' -or $pin.nationalSidebar -cne 'compact-24h'){
        throw 'Invalid formal release record. No fallback will be launched.'
    }
    function ResolveReleasePath([string]$relative) {
        if(!$relative -or [IO.Path]::IsPathRooted($relative)){throw 'Expected a project-relative release path.'}
        $resolved=[IO.Path]::GetFullPath((Join-Path $repo $relative))
        if(!$resolved.StartsWith($repo.TrimEnd('\')+'\',[StringComparison]::OrdinalIgnoreCase)){
            throw 'Release file must stay under the RailScope folder.'
        }
        return $resolved
    }
    $selector=ResolveReleasePath $pin.selector
    $approved=ResolveReleasePath $pin.executable
    $expected=$pin.executableSha256
    AssertHash $selector $pin.selectorSha256
    AssertHash $approved $expected
    foreach($entry in @(Get-ChildItem Env: | Where-Object { $_.Name -like 'RAILSCOPE_*' })){
        [Environment]::SetEnvironmentVariable($entry.Name,$null,'Process')
    }
    $env:RAILSCOPE_NEXT_PACKS=Join-Path $data 'packs'
    $env:RAILSCOPE_NEXT_RESEARCH=Join-Path $data 'research\research.sqlite'
    $env:RAILSCOPE_NEXT_PARTIAL=Join-Path $data 'research\partial-corridor-v1.sqlite'
    $snapshot=$pin.snapshot
    $variant=$null
    if(!$September -and $pin.mapCompatibilityReceipt){
        $receipt=ResolveReleasePath $pin.mapCompatibilityReceipt
        AssertHash $receipt $pin.mapCompatibilityReceiptSha256
        $variant=Get-Content -Raw -Encoding UTF8 -LiteralPath $receipt|ConvertFrom-Json
        if(!$variant.formal_research_unchanged -or $variant.logical_snapshot -ne $snapshot -or $variant.name -ne $pin.mapEditionName){throw 'Invalid incremental map receipt.'}
        $base=ResolveReleasePath $pin.mapPackRoot
        if($base -ine $variant.pack_root){throw 'Incremental map root mismatch.'}
        $pack=Join-Path $base $snapshot
        AssertHash (Join-Path $pack 'manifest.json') $variant.manifest_sha.ToUpperInvariant()
        AssertHash (Join-Path $pack 'canonical.sqlite') $variant.canonical_sha.ToUpperInvariant()
        AssertHash (Join-Path $pack 'transport.pmtiles') $variant.tiles_sha.ToUpperInvariant()
        foreach($p in $variant.sidecars.PSObject.Properties){AssertHash $p.Value.file $p.Value.sha256.ToUpperInvariant()}
        AssertHash $variant.signed_straight.file $variant.signed_straight.sha256.ToUpperInvariant()
        if($variant.signed_straight.scope -ne $variant.scope){throw "Signed evidence receipt scope mismatch."}
        AssertHash $variant.lifecycle_registry.file $variant.lifecycle_registry.sha256.ToUpperInvariant()
        foreach($p in $variant.lifecycle_registry.packages){AssertHash (Join-Path (Split-Path -Parent $variant.lifecycle_registry.file) $p.file) $p.sha256.ToUpperInvariant()}
        $env:RAILSCOPE_NEXT_PACKS=$base
        $env:RAILSCOPE_NEXT_PARTIAL=$variant.sidecars.'partial-corridor-v1.sqlite'.file
    }
    foreach($item in @($env:RAILSCOPE_NEXT_RESEARCH,(Join-Path $env:RAILSCOPE_NEXT_PACKS "$snapshot\manifest.json"))){
        if(!(Test-Path -LiteralPath $item -PathType Leaf)){throw "Missing formal data: $item"}
    }
    $ps=Join-Path $PSHOME 'powershell.exe'
    $env:RS_FORMAL_SELECTOR_PATH=$selector
    $selectorCommand='Import-Module -Name (Join-Path $PSHOME "Modules\Microsoft.PowerShell.Utility\Microsoft.PowerShell.Utility.psd1") -ErrorAction Stop; & $env:RS_FORMAL_SELECTOR_PATH'
    $env:RAILSCOPE_VERIFY_LAUNCH_ONLY='1'
    try {
        $verified= & $ps -NoLogo -NoProfile -ExecutionPolicy Bypass -Command $selectorCommand
        if($LASTEXITCODE -ne 0){throw 'Formal release verification failed.'}
        $v=$verified | ConvertFrom-Json
    } finally {
        [Environment]::SetEnvironmentVariable('RAILSCOPE_VERIFY_LAUNCH_ONLY',$null,'Process')
    }
    if($v.executable -ine $approved -or $v.exeHash -cne $expected -or !$v.ownershipReady -or !$v.endpointEvidenceReady){
        throw 'Formal selector did not return the approved compact national release and evidence. No fallback will be launched.'
    }
    $edition=if($variant){$variant.name}else{'2026年9月原版'}
    $mapVersion=if($variant){$variant.map_data_version}else{$snapshot}
    if($Verify){[pscustomobject]@{mode='Formal';releaseId=$pin.releaseId;executable=$approved;sha256=$expected;research=$env:RAILSCOPE_NEXT_RESEARCH;ownership=if($variant){$variant.sidecars.'junction-names-ownership-v4-20261220.sqlite'.file}else{$v.ownershipSidecar};snapshot=$snapshot;mapEdition=$edition;mapDataVersion=$mapVersion;packRoot=$env:RAILSCOPE_NEXT_PACKS;startupMode='normal';nationalSidebar=$pin.nationalSidebar}|ConvertTo-Json -Compress;return}
    $marker=Join-Path $data 'research\active-map-launch.json'
    $existing=Get-Process -Name ([IO.Path]::GetFileNameWithoutExtension($approved)) -ErrorAction SilentlyContinue | Where-Object {$_.Path -ieq $approved -and $_.MainWindowHandle -ne 0} | Select-Object -First 1
    if($existing){
        $m=if(Test-Path -LiteralPath $marker){Get-Content -LiteralPath $marker -Raw -Encoding UTF8|ConvertFrom-Json}else{$null}
        if(!$m -or $m.pid -ne $existing.Id -or $m.mapDataVersion -ne $mapVersion){throw '请先关闭当前 RailScope 窗口，然后再切换地图版本；不会自动关闭现有程序。'}
        if(ShowExisting $approved 'RailScope Next'){return}
    }
    if($variant){
        $env:RAILSCOPE_NEXT_JUNCTION_NAMES=$variant.sidecars.'junction-names-ownership-v4-20261220.sqlite'.file
        $env:RAILSCOPE_NEXT_JUNCTION_EVIDENCE=$variant.sidecars.'junction-endpoint-evidence-v1-20261220.sqlite'.file
        $env:RAILSCOPE_SAME_LINE_PRESENTATION_SIDECAR=$variant.sidecars.'same-line-presentation-verified-20261220.sqlite'.file
        $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS=$variant.sidecars.'congjiang-directed-edge-overrides-v1-20261220.sqlite'.file
        $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS_SHA256=$variant.sidecars.'congjiang-directed-edge-overrides-v1-20261220.sqlite'.sha256
        $env:RAILSCOPE_NEXT_LIFECYCLE_REGISTRY=$variant.lifecycle_registry.file
        $env:RAILSCOPE_NEXT_SIGNED_STRAIGHT_EVIDENCE=$variant.signed_straight.file
        $env:RAILSCOPE_NEXT_SIGNED_STRAIGHT_EVIDENCE_SHA256=$variant.signed_straight.sha256
        $p=Start-Process -FilePath $approved -WorkingDirectory $repo -WindowStyle Normal -PassThru
        [pscustomobject]@{pid=$p.Id;mapDataVersion=$mapVersion;mapEdition=$edition}|ConvertTo-Json -Compress|Set-Content -Encoding UTF8 -LiteralPath $marker
        return
    }
    & $ps -NoLogo -NoProfile -ExecutionPolicy Bypass -Command $selectorCommand
    if($LASTEXITCODE -ne 0){throw 'Formal release failed to open.'}
    $p=Get-Process -Name ([IO.Path]::GetFileNameWithoutExtension($approved)) -ErrorAction SilentlyContinue | Where-Object {$_.Path -ieq $approved} | Sort-Object StartTime -Descending | Select-Object -First 1
    if($p){[pscustomobject]@{pid=$p.Id;mapDataVersion=$mapVersion;mapEdition=$edition}|ConvertTo-Json -Compress|Set-Content -Encoding UTF8 -LiteralPath $marker}
    return
}
$source=Join-Path $repo 'workspaces\strict-passenger-berth-repair\local-pilot\national-channel-first-audit-v1\formal-generator-2044-adapter-v1\native-local-c1002-g8179-b65ec4559145'
$exe=Join-Path $source 'railscope-next.exe'
AssertHash $exe $debug
$fixture=Join-Path $source 'research.sqlite'
if(!(Test-Path -LiteralPath $fixture -PathType Leaf) -or (Get-Item -LiteralPath $fixture).Length -gt 20MB){
    throw '未找到隔离测试样本库；不会回退到正式库。'
}
$labHome=Join-Path $repo 'workspaces\manual-test-b65ec455-v1'
$sample=Join-Path $labHome 'research-test.sqlite'
$env:RAILSCOPE_NEXT_PACKS=Join-Path $data 'packs'
$env:RAILSCOPE_NEXT_RESEARCH=$sample
$env:RAILSCOPE_NEXT_PROFILE=Join-Path $labHome 'profile'
$env:WEBVIEW2_USER_DATA_FOLDER=Join-Path $labHome 'webview'
$env:RAILSCOPE_NEXT_PARTIAL=Join-Path $labHome 'partial-test.sqlite'
$env:RAILSCOPE_NEXT_JUNCTION_NAMES=Join-Path $labHome 'junction-names-test.sqlite'
$env:RAILSCOPE_NEXT_ENDPOINT_OWNERSHIP=Join-Path $labHome 'endpoint-ownership-test.sqlite'
$env:RAILSCOPE_REPAIR_START_SNAPSHOT='china-osm-202609-v3'
$env:RAILSCOPE_ISOLATED_BATCH='1'
$env:RAILSCOPE_NO_FORMAL_WRITE='1'
if($Verify){
    [pscustomobject]@{mode='Test';executable=$exe;sha256=$debug;fixture=$fixture;
      research=$sample;profile=$env:RAILSCOPE_NEXT_PROFILE;productionWrite=$false}|ConvertTo-Json -Compress
    return
}
if(ShowExisting $exe){return}
[void][IO.Directory]::CreateDirectory($labHome)
if(!(Test-Path -LiteralPath $sample -PathType Leaf)){Copy-Item -LiteralPath $fixture -Destination $sample}
if((Get-Item -LiteralPath $sample).Length -gt 20MB){throw '测试样本库超出限制。'}
Start-Process -FilePath $exe -WorkingDirectory $labHome
