$ErrorActionPreference='Stop'
if($env:RAILSCOPE_NEXT_RESEARCH -ne 'D:\RailScope\data\processed\railscope-next\research\research.sqlite'){ throw "Wrong research database" }
$here=$PSScriptRoot
$profileDir=Join-Path $here 'formal-dated-1218-retimed\profile'
New-Item -ItemType Directory -Path $profileDir | Out-Null
$env:RAILSCOPE_NEXT_PROFILE=$profileDir
$env:RAILSCOPE_NEXT_PACKS='D:\RailScope\data\processed\railscope-next\packs'
$env:WEBVIEW2_USER_DATA_FOLDER=(Join-Path $profileDir 'webview')
$env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS='--remote-debugging-port=9270 --remote-debugging-address=127.0.0.1'
$env:TEMP='D:\RailScope\railscope-next\target\tmp'
$env:TMP=$env:TEMP
$env:RS_TURNBACK_FORMAL='1'
$p=Start-Process -FilePath 'D:\RailScope\railscope-next\target\release-next\railscope-next.exe' -WorkingDirectory $here -WindowStyle Hidden -PassThru -RedirectStandardOutput "$profileDir\stdout.log" -RedirectStandardError "$profileDir\stderr.log"
try {
 node.exe 'retimed-1218-native.mjs' 9270
 if($LASTEXITCODE){exit $LASTEXITCODE}
}finally{if(-not $p.HasExited){Stop-Process -Id $p.Id}}
