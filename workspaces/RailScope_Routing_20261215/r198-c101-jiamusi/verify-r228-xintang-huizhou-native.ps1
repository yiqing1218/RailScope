$ErrorActionPreference='Stop'
$w=$PSScriptRoot
$env:RAILSCOPE_NEXT_RESEARCH=(Join-Path $w 'r228-xintang-huizhou-native\research.sqlite')
$pdir=Join-Path $w 'r228-xintang-huizhou-native\profile'
$env:RAILSCOPE_NEXT_PROFILE=$pdir
New-Item -ItemType Directory -Path $pdir -Force | Out-Null
$env:RAILSCOPE_NEXT_PACKS='D:\RailScope\data\processed\railscope-next\packs'
$env:WEBVIEW2_USER_DATA_FOLDER=Join-Path $pdir 'webview'
$env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS='--remote-debugging-port=9299 --remote-debugging-address=127.0.0.1'
$env:TEMP='D:\RailScope\railscope-next\target\tmp'
$env:TMP=$env:TEMP
$started=$null
Push-Location $w
try {
 $started=Start-Process -FilePath 'D:\RailScope\railscope-next\target\release-ready-corridor\railscope-next.exe' -WorkingDirectory $w -WindowStyle Hidden -PassThru -RedirectStandardOutput "$pdir\stdout.log" -RedirectStandardError "$pdir\stderr.log"
 node.exe .\r228-xintang-huizhou-native.mjs 9299
 if($LASTEXITCODE){exit $LASTEXITCODE}
} finally {
 if($started -and -not $started.HasExited){Stop-Process -Id $started.Id}
 Pop-Location
}
