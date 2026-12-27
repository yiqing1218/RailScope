$ErrorActionPreference='Stop'
if($env:RAILSCOPE_NEXT_RESEARCH -ne 'D:\RailScope\data\processed\railscope-next\research\research.sqlite'){ throw "Wrong research database" }
$here=$PSScriptRoot
if ($env:RS_REUSE_BATCH -eq '1218-crossing-straight') { $env:RS_REUSE_REPORT='formal-dated-1218-crossing' } elseif ($env:RS_REUSE_BATCH -eq '1218-yard-inherit') { $env:RS_REUSE_REPORT='formal-dated-1218-yard' } elseif ($env:RS_REUSE_BATCH -eq '1218-effective') { $env:RS_REUSE_REPORT='formal-dated-1218-effective' } else { $env:RS_REUSE_REPORT='formal-dated-exact-reuse' }
$profileDir=Join-Path $here (Join-Path $env:RS_REUSE_REPORT 'profile')
New-Item -ItemType Directory -Path $profileDir | Out-Null
$env:RAILSCOPE_NEXT_PROFILE=$profileDir
$env:RAILSCOPE_NEXT_PACKS='D:\RailScope\data\processed\railscope-next\packs'
$env:WEBVIEW2_USER_DATA_FOLDER=(Join-Path $profileDir 'webview')
$env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS='--remote-debugging-port=9269 --remote-debugging-address=127.0.0.1'
$env:TEMP='D:\RailScope\railscope-next\target\tmp'
$env:TMP=$env:TEMP
$p=Start-Process -FilePath 'D:\RailScope\railscope-next\target\release-next\railscope-next.exe' -WorkingDirectory $here -WindowStyle Hidden -PassThru -RedirectStandardOutput "$profileDir\stdout.log" -RedirectStandardError "$profileDir\stderr.log"
try {
 node.exe 'dated-reuse-native.mjs' 9269
 if($LASTEXITCODE){exit $LASTEXITCODE}
}finally{if(-not $p.HasExited){Stop-Process -Id $p.Id}}
