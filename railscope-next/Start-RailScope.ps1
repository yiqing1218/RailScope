$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
$configPath = Join-Path $PSScriptRoot 'apps/desktop/src-tauri/tauri.conf.json'
$guidePath = Join-Path $PSScriptRoot 'README.md'

try {
    $config = Get-Content -LiteralPath $configPath -Raw -Encoding UTF8 | ConvertFrom-Json

    # RAILSCOPE_MAINLINE_SIGNED_COMBINED_V1_20261220: strict signed edge and real transfer checks, independent of cartographic class.
    $scopeDirection = Join-Path $repo 'data/processed/railscope-next/research/congjiang-directed-edge-overrides-v1-20261220.sqlite'
    $scopeDirectionHash = if (Test-Path -LiteralPath $scopeDirection -PathType Leaf) { (Get-FileHash -LiteralPath $scopeDirection -Algorithm SHA256).Hash } else { '' }
    $junctionEvidenceFile = Join-Path $repo 'data/processed/railscope-next/research/junction-endpoint-evidence-v1-20261220.sqlite'
    $junctionEvidenceHash = if (Test-Path -LiteralPath $junctionEvidenceFile -PathType Leaf) { (Get-FileHash -LiteralPath $junctionEvidenceFile -Algorithm SHA256).Hash } else { '' }
    $mr = 'D:\RailScope\workspaces\strict-passenger-berth-repair\local-pilot\national-channel-first-audit-v1\mainline-signed-combined-v1\RailScopeNext-mainline-signed-combined-fresh.exe'
    $signed = 'D:\RailScope\workspaces\strict-passenger-berth-repair\local-pilot\national-channel-first-audit-v1\mainline-signed-combined-v1\shenda-straight-signed-five.json'
    $signedHash = if(Test-Path -LiteralPath $signed){(Get-FileHash -LiteralPath $signed).Hash}else{''}
    $ms = Join-Path $repo 'data/processed/railscope-next/research/same-line-presentation-verified-20261220.sqlite'
    if ((Test-Path -LiteralPath $mr -PathType Leaf) -and (Test-Path -LiteralPath $ms -PathType Leaf)) {
        $mv = [Diagnostics.FileVersionInfo]::GetVersionInfo($mr).ProductVersion
        $mh = (Get-FileHash -LiteralPath $mr -Algorithm SHA256).Hash
        $sh = (Get-FileHash -LiteralPath $ms -Algorithm SHA256).Hash
        if (($env:RAILSCOPE_VERIFY_LAUNCH_ONLY -ne '1' -or $env:RAILSCOPE_COMBINED_TEST_FALLBACK -ne '1') -and $signedHash -ceq '961FE955BBEE3BA8EE386AEF04A360D5D4B12C23F47C5EC71FFE73AD24934119' -and $scopeDirectionHash -eq 'B9667FA6E63D4A04335F49D484DA76E3E9E73ABB833354BF1B245812F85BCCF5' -and $junctionEvidenceHash -eq '607B2A9BB177B2F554447D0796BD4C5CD38B1DE91E973057A201599A6FE08F76' -and $mv -eq $config.version -and $mh -eq 'E5F52409C772E6B4BAF8C50E183CDD0BE66E6B3137A5AC37EDDD516BC9485AF5' -and $sh -eq '5DE36A8E985B8D9694A2D90C63CD3B7B3D5E9BE00D2FB39E71E556AA615CE625') {
            # RAILSCOPE_ENDPOINT_OWNERSHIP_V4: scope-qualified national ownership with existing name-reader compatibility.
            $ownerFile = Join-Path $repo 'data/processed/railscope-next/research/junction-names-ownership-v4-20261220.sqlite'
            $ownerHash = if (Test-Path -LiteralPath $ownerFile -PathType Leaf) { (Get-FileHash -LiteralPath $ownerFile -Algorithm SHA256).Hash } else { '' }
            $ownerReady = $ownerHash -eq 'F219D551891C09356193683C2CEAAE822554DB89638EC93217EF83E516B5841E'
            $lifecycleRegistry = Join-Path $repo 'data/processed/railscope-next/lifecycle-evidence/registry.json'
            $configItem = Get-Item -LiteralPath $lifecycleRegistry
            if ($configItem.Length -gt 16384 -or ($configItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                throw 'Invalid lifecycle evidence registry'
            }
            $registrySettings = Get-Content -LiteralPath $lifecycleRegistry -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($registrySettings.schema -ne 1 -or @($registrySettings.packages).Count -notin (1..16)) {
                throw 'Invalid lifecycle evidence registry package count'
            }
            $testedPackages = foreach ($package in $registrySettings.packages) {
                if ($package.file -cnotmatch '^[a-zA-Z0-9._-]{1,120}\.sqlite$' -or $package.sha256 -cnotmatch '^[0-9a-f]{64}$') {
                    throw 'Unsafe lifecycle evidence package declaration'
                }
                $entry = Join-Path $configItem.Directory.FullName $package.file
                $f = Get-Item -LiteralPath $entry
                if ($f.Length -gt 2097152 -or ($f.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                    throw 'Invalid lifecycle evidence package'
                }
                $h = (Get-FileHash -LiteralPath $entry -Algorithm SHA256).Hash.ToLowerInvariant()
                if ($h -cne $package.sha256) { throw 'Lifecycle evidence package SHA-256 mismatch' }
                [pscustomobject]@{file=$entry;sha=$h}
            }
            if ($env:RAILSCOPE_VERIFY_LAUNCH_ONLY -eq '1') {
                [pscustomobject]@{ version=$mv; executable=$mr; directionOverride=$scopeDirection; directionOverrideSha=$scopeDirectionHash; exeHash=$mh; signedStraightEvidenceSha=$signedHash; lifecycleRegistry=$lifecycleRegistry; lifecycleRegistrySha=(Get-FileHash -LiteralPath $lifecycleRegistry -Algorithm SHA256).Hash; verifiedLifecycleEvidence=@($testedPackages); sidecar=$ms; sidecarHash=$sh; ownershipReady=$ownerReady; endpointEvidenceReady=$true; endpointEvidence=$junctionEvidenceFile; endpointEvidenceSha=$junctionEvidenceHash; ownershipSidecar=$ownerFile; ownershipSha=$ownerHash; inheritedOwnershipOverride=[bool]$env:RAILSCOPE_NEXT_JUNCTION_NAMES } | ConvertTo-Json -Compress
                exit 0
            }
            if (-not $env:RAILSCOPE_NEXT_PACKS) {
                $env:RAILSCOPE_NEXT_PACKS = Join-Path $repo 'data/processed/railscope-next/packs'
            }
            $env:RAILSCOPE_SAME_LINE_PRESENTATION_SIDECAR = $ms
            if ($ownerReady -and -not $env:RAILSCOPE_NEXT_JUNCTION_NAMES) { $env:RAILSCOPE_NEXT_JUNCTION_NAMES = $ownerFile }
            $env:RAILSCOPE_NEXT_JUNCTION_EVIDENCE = $junctionEvidenceFile
            $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS = $scopeDirection
            $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS_SHA256 = $scopeDirectionHash.ToLowerInvariant()
            $env:RAILSCOPE_NEXT_LIFECYCLE_CORRECTIONS = $null
            $env:RAILSCOPE_NEXT_LIFECYCLE_CORRECTIONS_SHA256 = $null
            $env:RAILSCOPE_NEXT_LIFECYCLE_REGISTRY = $lifecycleRegistry
            $env:RAILSCOPE_NEXT_SIGNED_STRAIGHT_EVIDENCE = $signed
            $env:RAILSCOPE_NEXT_SIGNED_STRAIGHT_EVIDENCE_SHA256 = $signedHash.ToLowerInvariant()
            Start-Process -FilePath $mr -WorkingDirectory $repo
            exit 0
        }
    }

    # RAILSCOPE_VERIFIED_TRACK_ROLE_STRICT_V3_20261220: strict signed edge and real transfer checks, independent of cartographic class.
    $scopeDirection = Join-Path $repo 'data/processed/railscope-next/research/congjiang-directed-edge-overrides-v1-20261220.sqlite'
    $scopeDirectionHash = if (Test-Path -LiteralPath $scopeDirection -PathType Leaf) { (Get-FileHash -LiteralPath $scopeDirection -Algorithm SHA256).Hash } else { '' }
    $junctionEvidenceFile = Join-Path $repo 'data/processed/railscope-next/research/junction-endpoint-evidence-v1-20261220.sqlite'
    $junctionEvidenceHash = if (Test-Path -LiteralPath $junctionEvidenceFile -PathType Leaf) { (Get-FileHash -LiteralPath $junctionEvidenceFile -Algorithm SHA256).Hash } else { '' }
    $mr = Join-Path $PSScriptRoot 'target/release-verified-track-role-strict-v3-20261220/railscope-next.exe'
    $ms = Join-Path $repo 'data/processed/railscope-next/research/same-line-presentation-verified-20261220.sqlite'
    if ((Test-Path -LiteralPath $mr -PathType Leaf) -and (Test-Path -LiteralPath $ms -PathType Leaf)) {
        $mv = [Diagnostics.FileVersionInfo]::GetVersionInfo($mr).ProductVersion
        $mh = (Get-FileHash -LiteralPath $mr -Algorithm SHA256).Hash
        $sh = (Get-FileHash -LiteralPath $ms -Algorithm SHA256).Hash
        if ($scopeDirectionHash -eq 'B9667FA6E63D4A04335F49D484DA76E3E9E73ABB833354BF1B245812F85BCCF5' -and $junctionEvidenceHash -eq '607B2A9BB177B2F554447D0796BD4C5CD38B1DE91E973057A201599A6FE08F76' -and $mv -eq $config.version -and $mh -eq '397C3DFA6A4691FDA983B6790665105F23E46EC38D8591BFF4AF04B1E9C90CE5' -and $sh -eq '5DE36A8E985B8D9694A2D90C63CD3B7B3D5E9BE00D2FB39E71E556AA615CE625') {
            # RAILSCOPE_ENDPOINT_OWNERSHIP_V4: scope-qualified national ownership with existing name-reader compatibility.
            $ownerFile = Join-Path $repo 'data/processed/railscope-next/research/junction-names-ownership-v4-20261220.sqlite'
            $ownerHash = if (Test-Path -LiteralPath $ownerFile -PathType Leaf) { (Get-FileHash -LiteralPath $ownerFile -Algorithm SHA256).Hash } else { '' }
            $ownerReady = $ownerHash -eq 'F219D551891C09356193683C2CEAAE822554DB89638EC93217EF83E516B5841E'
            $lifecycleRegistry = Join-Path $repo 'data/processed/railscope-next/lifecycle-evidence/registry.json'
            $configItem = Get-Item -LiteralPath $lifecycleRegistry
            if ($configItem.Length -gt 16384 -or ($configItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                throw 'Invalid lifecycle evidence registry'
            }
            $registrySettings = Get-Content -LiteralPath $lifecycleRegistry -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($registrySettings.schema -ne 1 -or @($registrySettings.packages).Count -notin (1..16)) {
                throw 'Invalid lifecycle evidence registry package count'
            }
            $testedPackages = foreach ($package in $registrySettings.packages) {
                if ($package.file -cnotmatch '^[a-zA-Z0-9._-]{1,120}\.sqlite$' -or $package.sha256 -cnotmatch '^[0-9a-f]{64}$') {
                    throw 'Unsafe lifecycle evidence package declaration'
                }
                $entry = Join-Path $configItem.Directory.FullName $package.file
                $f = Get-Item -LiteralPath $entry
                if ($f.Length -gt 2097152 -or ($f.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                    throw 'Invalid lifecycle evidence package'
                }
                $h = (Get-FileHash -LiteralPath $entry -Algorithm SHA256).Hash.ToLowerInvariant()
                if ($h -cne $package.sha256) { throw 'Lifecycle evidence package SHA-256 mismatch' }
                [pscustomobject]@{file=$entry;sha=$h}
            }
            if ($env:RAILSCOPE_VERIFY_LAUNCH_ONLY -eq '1') {
                [pscustomobject]@{ version=$mv; executable=$mr; directionOverride=$scopeDirection; directionOverrideSha=$scopeDirectionHash; exeHash=$mh; lifecycleRegistry=$lifecycleRegistry; lifecycleRegistrySha=(Get-FileHash -LiteralPath $lifecycleRegistry -Algorithm SHA256).Hash; verifiedLifecycleEvidence=@($testedPackages); sidecar=$ms; sidecarHash=$sh; ownershipReady=$ownerReady; endpointEvidenceReady=$true; endpointEvidence=$junctionEvidenceFile; endpointEvidenceSha=$junctionEvidenceHash; ownershipSidecar=$ownerFile; ownershipSha=$ownerHash; inheritedOwnershipOverride=[bool]$env:RAILSCOPE_NEXT_JUNCTION_NAMES } | ConvertTo-Json -Compress
                exit 0
            }
            if (-not $env:RAILSCOPE_NEXT_PACKS) {
                $env:RAILSCOPE_NEXT_PACKS = Join-Path $repo 'data/processed/railscope-next/packs'
            }
            $env:RAILSCOPE_SAME_LINE_PRESENTATION_SIDECAR = $ms
            if ($ownerReady -and -not $env:RAILSCOPE_NEXT_JUNCTION_NAMES) { $env:RAILSCOPE_NEXT_JUNCTION_NAMES = $ownerFile }
            $env:RAILSCOPE_NEXT_JUNCTION_EVIDENCE = $junctionEvidenceFile
            $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS = $scopeDirection
            $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS_SHA256 = $scopeDirectionHash.ToLowerInvariant()
            $env:RAILSCOPE_NEXT_LIFECYCLE_CORRECTIONS = $null
            $env:RAILSCOPE_NEXT_LIFECYCLE_CORRECTIONS_SHA256 = $null
            $env:RAILSCOPE_NEXT_LIFECYCLE_REGISTRY = $lifecycleRegistry
            Start-Process -FilePath $mr -WorkingDirectory $repo
            exit 0
        }
    }

    # RAILSCOPE_VERIFIED_TRACK_ROLE_POLICY_V2_20261220: exact role exclusions, source-backed route candidates and separate publication checks.
    $scopeDirection = Join-Path $repo 'data/processed/railscope-next/research/congjiang-directed-edge-overrides-v1-20261220.sqlite'
    $scopeDirectionHash = if (Test-Path -LiteralPath $scopeDirection -PathType Leaf) { (Get-FileHash -LiteralPath $scopeDirection -Algorithm SHA256).Hash } else { '' }
    $junctionEvidenceFile = Join-Path $repo 'data/processed/railscope-next/research/junction-endpoint-evidence-v1-20261220.sqlite'
    $junctionEvidenceHash = if (Test-Path -LiteralPath $junctionEvidenceFile -PathType Leaf) { (Get-FileHash -LiteralPath $junctionEvidenceFile -Algorithm SHA256).Hash } else { '' }
    $mr = Join-Path $PSScriptRoot 'target/release-verified-track-role-policy-v2-20261220/railscope-next.exe'
    $ms = Join-Path $repo 'data/processed/railscope-next/research/same-line-presentation-verified-20261220.sqlite'
    if ((Test-Path -LiteralPath $mr -PathType Leaf) -and (Test-Path -LiteralPath $ms -PathType Leaf)) {
        $mv = [Diagnostics.FileVersionInfo]::GetVersionInfo($mr).ProductVersion
        $mh = (Get-FileHash -LiteralPath $mr -Algorithm SHA256).Hash
        $sh = (Get-FileHash -LiteralPath $ms -Algorithm SHA256).Hash
        if ($scopeDirectionHash -eq 'B9667FA6E63D4A04335F49D484DA76E3E9E73ABB833354BF1B245812F85BCCF5' -and $junctionEvidenceHash -eq '607B2A9BB177B2F554447D0796BD4C5CD38B1DE91E973057A201599A6FE08F76' -and $mv -eq $config.version -and $mh -eq '3C9EC18C24944FC9B357550041B80A53E32B7A57D249C4076BC59C27694D8402' -and $sh -eq '5DE36A8E985B8D9694A2D90C63CD3B7B3D5E9BE00D2FB39E71E556AA615CE625') {
            # RAILSCOPE_ENDPOINT_OWNERSHIP_V4: scope-qualified national ownership with existing name-reader compatibility.
            $ownerFile = Join-Path $repo 'data/processed/railscope-next/research/junction-names-ownership-v4-20261220.sqlite'
            $ownerHash = if (Test-Path -LiteralPath $ownerFile -PathType Leaf) { (Get-FileHash -LiteralPath $ownerFile -Algorithm SHA256).Hash } else { '' }
            $ownerReady = $ownerHash -eq 'F219D551891C09356193683C2CEAAE822554DB89638EC93217EF83E516B5841E'
            $lifecycleRegistry = Join-Path $repo 'data/processed/railscope-next/lifecycle-evidence/registry.json'
            $configItem = Get-Item -LiteralPath $lifecycleRegistry
            if ($configItem.Length -gt 16384 -or ($configItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                throw 'Invalid lifecycle evidence registry'
            }
            $registrySettings = Get-Content -LiteralPath $lifecycleRegistry -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($registrySettings.schema -ne 1 -or @($registrySettings.packages).Count -notin (1..16)) {
                throw 'Invalid lifecycle evidence registry package count'
            }
            $testedPackages = foreach ($package in $registrySettings.packages) {
                if ($package.file -cnotmatch '^[a-zA-Z0-9._-]{1,120}\.sqlite$' -or $package.sha256 -cnotmatch '^[0-9a-f]{64}$') {
                    throw 'Unsafe lifecycle evidence package declaration'
                }
                $entry = Join-Path $configItem.Directory.FullName $package.file
                $f = Get-Item -LiteralPath $entry
                if ($f.Length -gt 2097152 -or ($f.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                    throw 'Invalid lifecycle evidence package'
                }
                $h = (Get-FileHash -LiteralPath $entry -Algorithm SHA256).Hash.ToLowerInvariant()
                if ($h -cne $package.sha256) { throw 'Lifecycle evidence package SHA-256 mismatch' }
                [pscustomobject]@{file=$entry;sha=$h}
            }
            if ($env:RAILSCOPE_VERIFY_LAUNCH_ONLY -eq '1') {
                [pscustomobject]@{ version=$mv; executable=$mr; directionOverride=$scopeDirection; directionOverrideSha=$scopeDirectionHash; exeHash=$mh; lifecycleRegistry=$lifecycleRegistry; lifecycleRegistrySha=(Get-FileHash -LiteralPath $lifecycleRegistry -Algorithm SHA256).Hash; verifiedLifecycleEvidence=@($testedPackages); sidecar=$ms; sidecarHash=$sh; ownershipReady=$ownerReady; endpointEvidenceReady=$true; endpointEvidence=$junctionEvidenceFile; endpointEvidenceSha=$junctionEvidenceHash; ownershipSidecar=$ownerFile; ownershipSha=$ownerHash; inheritedOwnershipOverride=[bool]$env:RAILSCOPE_NEXT_JUNCTION_NAMES } | ConvertTo-Json -Compress
                exit 0
            }
            if (-not $env:RAILSCOPE_NEXT_PACKS) {
                $env:RAILSCOPE_NEXT_PACKS = Join-Path $repo 'data/processed/railscope-next/packs'
            }
            $env:RAILSCOPE_SAME_LINE_PRESENTATION_SIDECAR = $ms
            if ($ownerReady -and -not $env:RAILSCOPE_NEXT_JUNCTION_NAMES) { $env:RAILSCOPE_NEXT_JUNCTION_NAMES = $ownerFile }
            $env:RAILSCOPE_NEXT_JUNCTION_EVIDENCE = $junctionEvidenceFile
            $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS = $scopeDirection
            $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS_SHA256 = $scopeDirectionHash.ToLowerInvariant()
            $env:RAILSCOPE_NEXT_LIFECYCLE_CORRECTIONS = $null
            $env:RAILSCOPE_NEXT_LIFECYCLE_CORRECTIONS_SHA256 = $null
            $env:RAILSCOPE_NEXT_LIFECYCLE_REGISTRY = $lifecycleRegistry
            Start-Process -FilePath $mr -WorkingDirectory $repo
            exit 0
        }
    }

    # RAILSCOPE_VERIFIED_OPENING_EVIDENCE_20261220: dated, sidecar-pinned operating status evidence.
    $scopeDirection = Join-Path $repo 'data/processed/railscope-next/research/congjiang-directed-edge-overrides-v1-20261220.sqlite'
    $scopeDirectionHash = if (Test-Path -LiteralPath $scopeDirection -PathType Leaf) { (Get-FileHash -LiteralPath $scopeDirection -Algorithm SHA256).Hash } else { '' }
    $junctionEvidenceFile = Join-Path $repo 'data/processed/railscope-next/research/junction-endpoint-evidence-v1-20261220.sqlite'
    $junctionEvidenceHash = if (Test-Path -LiteralPath $junctionEvidenceFile -PathType Leaf) { (Get-FileHash -LiteralPath $junctionEvidenceFile -Algorithm SHA256).Hash } else { '' }
    $mr = Join-Path $PSScriptRoot 'target/release-verified-opening-evidence-20261220/railscope-next.exe'
    $ms = Join-Path $repo 'data/processed/railscope-next/research/same-line-presentation-verified-20261220.sqlite'
    if ((Test-Path -LiteralPath $mr -PathType Leaf) -and (Test-Path -LiteralPath $ms -PathType Leaf)) {
        $mv = [Diagnostics.FileVersionInfo]::GetVersionInfo($mr).ProductVersion
        $mh = (Get-FileHash -LiteralPath $mr -Algorithm SHA256).Hash
        $sh = (Get-FileHash -LiteralPath $ms -Algorithm SHA256).Hash
        if ($scopeDirectionHash -eq 'B9667FA6E63D4A04335F49D484DA76E3E9E73ABB833354BF1B245812F85BCCF5' -and $junctionEvidenceHash -eq '607B2A9BB177B2F554447D0796BD4C5CD38B1DE91E973057A201599A6FE08F76' -and $mv -eq $config.version -and $mh -eq '90154B862D30E471E8755091B6061191DB971659AC906833D29197684CE43B88' -and $sh -eq '5DE36A8E985B8D9694A2D90C63CD3B7B3D5E9BE00D2FB39E71E556AA615CE625') {
            # RAILSCOPE_ENDPOINT_OWNERSHIP_V4: scope-qualified national ownership with existing name-reader compatibility.
            $ownerFile = Join-Path $repo 'data/processed/railscope-next/research/junction-names-ownership-v4-20261220.sqlite'
            $ownerHash = if (Test-Path -LiteralPath $ownerFile -PathType Leaf) { (Get-FileHash -LiteralPath $ownerFile -Algorithm SHA256).Hash } else { '' }
            $ownerReady = $ownerHash -eq 'F219D551891C09356193683C2CEAAE822554DB89638EC93217EF83E516B5841E'
            $lifecycleRegistry = Join-Path $repo 'data/processed/railscope-next/lifecycle-evidence/registry.json'
            $configItem = Get-Item -LiteralPath $lifecycleRegistry
            if ($configItem.Length -gt 16384 -or ($configItem.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                throw 'Invalid lifecycle evidence registry'
            }
            $registrySettings = Get-Content -LiteralPath $lifecycleRegistry -Raw -Encoding UTF8 | ConvertFrom-Json
            if ($registrySettings.schema -ne 1 -or @($registrySettings.packages).Count -notin (1..16)) {
                throw 'Invalid lifecycle evidence registry package count'
            }
            $testedPackages = foreach ($package in $registrySettings.packages) {
                if ($package.file -cnotmatch '^[a-zA-Z0-9._-]{1,120}\.sqlite$' -or $package.sha256 -cnotmatch '^[0-9a-f]{64}$') {
                    throw 'Unsafe lifecycle evidence package declaration'
                }
                $entry = Join-Path $configItem.Directory.FullName $package.file
                $f = Get-Item -LiteralPath $entry
                if ($f.Length -gt 2097152 -or ($f.Attributes -band [IO.FileAttributes]::ReparsePoint)) {
                    throw 'Invalid lifecycle evidence package'
                }
                $h = (Get-FileHash -LiteralPath $entry -Algorithm SHA256).Hash.ToLowerInvariant()
                if ($h -cne $package.sha256) { throw 'Lifecycle evidence package SHA-256 mismatch' }
                [pscustomobject]@{file=$entry;sha=$h}
            }
            if ($env:RAILSCOPE_VERIFY_LAUNCH_ONLY -eq '1') {
                [pscustomobject]@{ version=$mv; executable=$mr; directionOverride=$scopeDirection; directionOverrideSha=$scopeDirectionHash; exeHash=$mh; lifecycleRegistry=$lifecycleRegistry; lifecycleRegistrySha=(Get-FileHash -LiteralPath $lifecycleRegistry -Algorithm SHA256).Hash; verifiedLifecycleEvidence=@($testedPackages); sidecar=$ms; sidecarHash=$sh; ownershipReady=$ownerReady; endpointEvidenceReady=$true; endpointEvidence=$junctionEvidenceFile; endpointEvidenceSha=$junctionEvidenceHash; ownershipSidecar=$ownerFile; ownershipSha=$ownerHash; inheritedOwnershipOverride=[bool]$env:RAILSCOPE_NEXT_JUNCTION_NAMES } | ConvertTo-Json -Compress
                exit 0
            }
            if (-not $env:RAILSCOPE_NEXT_PACKS) {
                $env:RAILSCOPE_NEXT_PACKS = Join-Path $repo 'data/processed/railscope-next/packs'
            }
            $env:RAILSCOPE_SAME_LINE_PRESENTATION_SIDECAR = $ms
            if ($ownerReady -and -not $env:RAILSCOPE_NEXT_JUNCTION_NAMES) { $env:RAILSCOPE_NEXT_JUNCTION_NAMES = $ownerFile }
            $env:RAILSCOPE_NEXT_JUNCTION_EVIDENCE = $junctionEvidenceFile
            $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS = $scopeDirection
            $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS_SHA256 = $scopeDirectionHash.ToLowerInvariant()
            $env:RAILSCOPE_NEXT_LIFECYCLE_CORRECTIONS = $null
            $env:RAILSCOPE_NEXT_LIFECYCLE_CORRECTIONS_SHA256 = $null
            $env:RAILSCOPE_NEXT_LIFECYCLE_REGISTRY = $lifecycleRegistry
            Start-Process -FilePath $mr -WorkingDirectory $repo
            exit 0
        }
    }

    # RAILSCOPE_VERIFIED_FLEXIBLE_STATION_ROUTING_20261220: strict signed two-sided station refind with evidence-scoped direction diagnostics.
    $scopeDirection = Join-Path $repo 'data/processed/railscope-next/research/congjiang-directed-edge-overrides-v1-20261220.sqlite'
    $scopeDirectionHash = if (Test-Path -LiteralPath $scopeDirection -PathType Leaf) { (Get-FileHash -LiteralPath $scopeDirection -Algorithm SHA256).Hash } else { '' }
    $junctionEvidenceFile = Join-Path $repo 'data/processed/railscope-next/research/junction-endpoint-evidence-v1-20261220.sqlite'
    $junctionEvidenceHash = if (Test-Path -LiteralPath $junctionEvidenceFile -PathType Leaf) { (Get-FileHash -LiteralPath $junctionEvidenceFile -Algorithm SHA256).Hash } else { '' }
    $mr = Join-Path $PSScriptRoot 'target/release-verified-flexible-routing-20261220/railscope-next.exe'
    $ms = Join-Path $repo 'data/processed/railscope-next/research/same-line-presentation-verified-20261220.sqlite'
    if ((Test-Path -LiteralPath $mr -PathType Leaf) -and (Test-Path -LiteralPath $ms -PathType Leaf)) {
        $mv = [Diagnostics.FileVersionInfo]::GetVersionInfo($mr).ProductVersion
        $mh = (Get-FileHash -LiteralPath $mr -Algorithm SHA256).Hash
        $sh = (Get-FileHash -LiteralPath $ms -Algorithm SHA256).Hash
        if ($scopeDirectionHash -eq 'B9667FA6E63D4A04335F49D484DA76E3E9E73ABB833354BF1B245812F85BCCF5' -and $junctionEvidenceHash -eq '607B2A9BB177B2F554447D0796BD4C5CD38B1DE91E973057A201599A6FE08F76' -and $mv -eq $config.version -and $mh -eq '9D8868696A61B6D415EBDF9C632B4EDA3EB75EDA786809F5B0D30D35ECBAF676' -and $sh -eq '5DE36A8E985B8D9694A2D90C63CD3B7B3D5E9BE00D2FB39E71E556AA615CE625') {
            # RAILSCOPE_ENDPOINT_OWNERSHIP_V4: scope-qualified national ownership with existing name-reader compatibility.
            $ownerFile = Join-Path $repo 'data/processed/railscope-next/research/junction-names-ownership-v4-20261220.sqlite'
            $ownerHash = if (Test-Path -LiteralPath $ownerFile -PathType Leaf) { (Get-FileHash -LiteralPath $ownerFile -Algorithm SHA256).Hash } else { '' }
            $ownerReady = $ownerHash -eq 'F219D551891C09356193683C2CEAAE822554DB89638EC93217EF83E516B5841E'
            if ($env:RAILSCOPE_VERIFY_LAUNCH_ONLY -eq '1') {
                [pscustomobject]@{ version=$mv; executable=$mr; directionOverride=$scopeDirection; directionOverrideSha=$scopeDirectionHash; exeHash=$mh; sidecar=$ms; sidecarHash=$sh; ownershipReady=$ownerReady; endpointEvidenceReady=$true; endpointEvidence=$junctionEvidenceFile; endpointEvidenceSha=$junctionEvidenceHash; ownershipSidecar=$ownerFile; ownershipSha=$ownerHash; inheritedOwnershipOverride=[bool]$env:RAILSCOPE_NEXT_JUNCTION_NAMES } | ConvertTo-Json -Compress
                exit 0
            }
            if (-not $env:RAILSCOPE_NEXT_PACKS) {
                $env:RAILSCOPE_NEXT_PACKS = Join-Path $repo 'data/processed/railscope-next/packs'
            }
            $env:RAILSCOPE_SAME_LINE_PRESENTATION_SIDECAR = $ms
            if ($ownerReady -and -not $env:RAILSCOPE_NEXT_JUNCTION_NAMES) { $env:RAILSCOPE_NEXT_JUNCTION_NAMES = $ownerFile }
            $env:RAILSCOPE_NEXT_JUNCTION_EVIDENCE = $junctionEvidenceFile
            $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS = $scopeDirection
            $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS_SHA256 = $scopeDirectionHash.ToLowerInvariant()
            Start-Process -FilePath $mr -WorkingDirectory $repo
            exit 0
        }
    }

    # RAILSCOPE_VERIFIED_EFFECTIVE_BOUNDARY_RELEASE_20261220: runtime and audit check only effective first/last clocks.
    $scopeDirection = Join-Path $repo 'data/processed/railscope-next/research/congjiang-directed-edge-overrides-v1-20261220.sqlite'
    $scopeDirectionHash = if (Test-Path -LiteralPath $scopeDirection -PathType Leaf) { (Get-FileHash -LiteralPath $scopeDirection -Algorithm SHA256).Hash } else { '' }
    $junctionEvidenceFile = Join-Path $repo 'data/processed/railscope-next/research/junction-endpoint-evidence-v1-20261220.sqlite'
    $junctionEvidenceHash = if (Test-Path -LiteralPath $junctionEvidenceFile -PathType Leaf) { (Get-FileHash -LiteralPath $junctionEvidenceFile -Algorithm SHA256).Hash } else { '' }
    $mr = Join-Path $PSScriptRoot 'target/release-verified-effective-clock-20261220/railscope-next.exe'
    $ms = Join-Path $repo 'data/processed/railscope-next/research/same-line-presentation-verified-20261220.sqlite'
    if ((Test-Path -LiteralPath $mr -PathType Leaf) -and (Test-Path -LiteralPath $ms -PathType Leaf)) {
        $mv = [Diagnostics.FileVersionInfo]::GetVersionInfo($mr).ProductVersion
        $mh = (Get-FileHash -LiteralPath $mr -Algorithm SHA256).Hash
        $sh = (Get-FileHash -LiteralPath $ms -Algorithm SHA256).Hash
        if ($scopeDirectionHash -eq 'B9667FA6E63D4A04335F49D484DA76E3E9E73ABB833354BF1B245812F85BCCF5' -and $junctionEvidenceHash -eq '607B2A9BB177B2F554447D0796BD4C5CD38B1DE91E973057A201599A6FE08F76' -and $mv -eq $config.version -and $mh -eq 'DBEBDF8D6A21BFD3285B6EB680DB431DC1B2BDD33C7CBCF44608388155C39E6E' -and $sh -eq '5DE36A8E985B8D9694A2D90C63CD3B7B3D5E9BE00D2FB39E71E556AA615CE625') {
            # RAILSCOPE_ENDPOINT_OWNERSHIP_V4: scope-qualified national ownership with existing name-reader compatibility.
            $ownerFile = Join-Path $repo 'data/processed/railscope-next/research/junction-names-ownership-v4-20261220.sqlite'
            $ownerHash = if (Test-Path -LiteralPath $ownerFile -PathType Leaf) { (Get-FileHash -LiteralPath $ownerFile -Algorithm SHA256).Hash } else { '' }
            $ownerReady = $ownerHash -eq 'F219D551891C09356193683C2CEAAE822554DB89638EC93217EF83E516B5841E'
            if ($env:RAILSCOPE_VERIFY_LAUNCH_ONLY -eq '1') {
                [pscustomobject]@{ version=$mv; executable=$mr; directionOverride=$scopeDirection; directionOverrideSha=$scopeDirectionHash; exeHash=$mh; sidecar=$ms; sidecarHash=$sh; ownershipReady=$ownerReady; endpointEvidenceReady=$true; endpointEvidence=$junctionEvidenceFile; endpointEvidenceSha=$junctionEvidenceHash; ownershipSidecar=$ownerFile; ownershipSha=$ownerHash; inheritedOwnershipOverride=[bool]$env:RAILSCOPE_NEXT_JUNCTION_NAMES } | ConvertTo-Json -Compress
                exit 0
            }
            if (-not $env:RAILSCOPE_NEXT_PACKS) {
                $env:RAILSCOPE_NEXT_PACKS = Join-Path $repo 'data/processed/railscope-next/packs'
            }
            $env:RAILSCOPE_SAME_LINE_PRESENTATION_SIDECAR = $ms
            if ($ownerReady -and -not $env:RAILSCOPE_NEXT_JUNCTION_NAMES) { $env:RAILSCOPE_NEXT_JUNCTION_NAMES = $ownerFile }
            $env:RAILSCOPE_NEXT_JUNCTION_EVIDENCE = $junctionEvidenceFile
            $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS = $scopeDirection
            $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS_SHA256 = $scopeDirectionHash.ToLowerInvariant()
            Start-Process -FilePath $mr -WorkingDirectory $repo
            exit 0
        }
    }

    # RAILSCOPE_VERIFIED_CONGJIANG_DIRECTION_RELEASE_20261220: exact 18-track data overlay and native station-throat search.
    $scopeDirection = Join-Path $repo 'data/processed/railscope-next/research/congjiang-directed-edge-overrides-v1-20261220.sqlite'
    $scopeDirectionHash = if (Test-Path -LiteralPath $scopeDirection -PathType Leaf) { (Get-FileHash -LiteralPath $scopeDirection -Algorithm SHA256).Hash } else { '' }
    $junctionEvidenceFile = Join-Path $repo 'data/processed/railscope-next/research/junction-endpoint-evidence-v1-20261220.sqlite'
    $junctionEvidenceHash = if (Test-Path -LiteralPath $junctionEvidenceFile -PathType Leaf) { (Get-FileHash -LiteralPath $junctionEvidenceFile -Algorithm SHA256).Hash } else { '' }
    $mr = Join-Path $PSScriptRoot 'target/release-verified-congjiang-throat-20261220/railscope-next.exe'
    $ms = Join-Path $repo 'data/processed/railscope-next/research/same-line-presentation-verified-20261220.sqlite'
    if ((Test-Path -LiteralPath $mr -PathType Leaf) -and (Test-Path -LiteralPath $ms -PathType Leaf)) {
        $mv = [Diagnostics.FileVersionInfo]::GetVersionInfo($mr).ProductVersion
        $mh = (Get-FileHash -LiteralPath $mr -Algorithm SHA256).Hash
        $sh = (Get-FileHash -LiteralPath $ms -Algorithm SHA256).Hash
        if ($scopeDirectionHash -eq 'B9667FA6E63D4A04335F49D484DA76E3E9E73ABB833354BF1B245812F85BCCF5' -and $junctionEvidenceHash -eq '607B2A9BB177B2F554447D0796BD4C5CD38B1DE91E973057A201599A6FE08F76' -and $mv -eq $config.version -and $mh -eq 'D554BB7156A1920407B4DB0B92FE1731434D2175C74CD2049BDFDCF940EDA7E1' -and $sh -eq '5DE36A8E985B8D9694A2D90C63CD3B7B3D5E9BE00D2FB39E71E556AA615CE625') {
            # RAILSCOPE_ENDPOINT_OWNERSHIP_V4: scope-qualified national ownership with existing name-reader compatibility.
            $ownerFile = Join-Path $repo 'data/processed/railscope-next/research/junction-names-ownership-v4-20261220.sqlite'
            $ownerHash = if (Test-Path -LiteralPath $ownerFile -PathType Leaf) { (Get-FileHash -LiteralPath $ownerFile -Algorithm SHA256).Hash } else { '' }
            $ownerReady = $ownerHash -eq 'F219D551891C09356193683C2CEAAE822554DB89638EC93217EF83E516B5841E'
            if ($env:RAILSCOPE_VERIFY_LAUNCH_ONLY -eq '1') {
                [pscustomobject]@{ version=$mv; executable=$mr; directionOverride=$scopeDirection; directionOverrideSha=$scopeDirectionHash; exeHash=$mh; sidecar=$ms; sidecarHash=$sh; ownershipReady=$ownerReady; endpointEvidenceReady=$true; endpointEvidence=$junctionEvidenceFile; endpointEvidenceSha=$junctionEvidenceHash; ownershipSidecar=$ownerFile; ownershipSha=$ownerHash; inheritedOwnershipOverride=[bool]$env:RAILSCOPE_NEXT_JUNCTION_NAMES } | ConvertTo-Json -Compress
                exit 0
            }
            if (-not $env:RAILSCOPE_NEXT_PACKS) {
                $env:RAILSCOPE_NEXT_PACKS = Join-Path $repo 'data/processed/railscope-next/packs'
            }
            $env:RAILSCOPE_SAME_LINE_PRESENTATION_SIDECAR = $ms
            if ($ownerReady -and -not $env:RAILSCOPE_NEXT_JUNCTION_NAMES) { $env:RAILSCOPE_NEXT_JUNCTION_NAMES = $ownerFile }
            $env:RAILSCOPE_NEXT_JUNCTION_EVIDENCE = $junctionEvidenceFile
            $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS = $scopeDirection
            $env:RAILSCOPE_NEXT_DIRECTION_CORRECTIONS_SHA256 = $scopeDirectionHash.ToLowerInvariant()
            Start-Process -FilePath $mr -WorkingDirectory $repo
            exit 0
        }
    }

    # RAILSCOPE_VERIFIED_JUNCTION_EVIDENCE_RELEASE_20261220: validated display-only release; stock fallbacks remain unchanged.
    $junctionEvidenceFile = Join-Path $repo 'data/processed/railscope-next/research/junction-endpoint-evidence-v1-20261220.sqlite'
    $junctionEvidenceHash = if (Test-Path -LiteralPath $junctionEvidenceFile -PathType Leaf) { (Get-FileHash -LiteralPath $junctionEvidenceFile -Algorithm SHA256).Hash } else { '' }
    $mr = Join-Path $PSScriptRoot 'target/release-verified-directed-endpoint-evidence-20261220/railscope-next.exe'
    $ms = Join-Path $repo 'data/processed/railscope-next/research/same-line-presentation-verified-20261220.sqlite'
    if ((Test-Path -LiteralPath $mr -PathType Leaf) -and (Test-Path -LiteralPath $ms -PathType Leaf)) {
        $mv = [Diagnostics.FileVersionInfo]::GetVersionInfo($mr).ProductVersion
        $mh = (Get-FileHash -LiteralPath $mr -Algorithm SHA256).Hash
        $sh = (Get-FileHash -LiteralPath $ms -Algorithm SHA256).Hash
        if ($junctionEvidenceHash -eq '607B2A9BB177B2F554447D0796BD4C5CD38B1DE91E973057A201599A6FE08F76' -and $mv -eq $config.version -and $mh -eq 'B40BFBD236F6FDFA520D5F648FBD25929CBE8F3C81AD7C0F72830C600B891811' -and $sh -eq '5DE36A8E985B8D9694A2D90C63CD3B7B3D5E9BE00D2FB39E71E556AA615CE625') {
            # RAILSCOPE_ENDPOINT_OWNERSHIP_V4: scope-qualified national ownership with existing name-reader compatibility.
            $ownerFile = Join-Path $repo 'data/processed/railscope-next/research/junction-names-ownership-v4-20261220.sqlite'
            $ownerHash = if (Test-Path -LiteralPath $ownerFile -PathType Leaf) { (Get-FileHash -LiteralPath $ownerFile -Algorithm SHA256).Hash } else { '' }
            $ownerReady = $ownerHash -eq 'F219D551891C09356193683C2CEAAE822554DB89638EC93217EF83E516B5841E'
            if ($env:RAILSCOPE_VERIFY_LAUNCH_ONLY -eq '1') {
                [pscustomobject]@{ version=$mv; executable=$mr; exeHash=$mh; sidecar=$ms; sidecarHash=$sh; ownershipReady=$ownerReady; endpointEvidenceReady=$true; endpointEvidence=$junctionEvidenceFile; endpointEvidenceSha=$junctionEvidenceHash; ownershipSidecar=$ownerFile; ownershipSha=$ownerHash; inheritedOwnershipOverride=[bool]$env:RAILSCOPE_NEXT_JUNCTION_NAMES } | ConvertTo-Json -Compress
                exit 0
            }
            if (-not $env:RAILSCOPE_NEXT_PACKS) {
                $env:RAILSCOPE_NEXT_PACKS = Join-Path $repo 'data/processed/railscope-next/packs'
            }
            $env:RAILSCOPE_SAME_LINE_PRESENTATION_SIDECAR = $ms
            if ($ownerReady -and -not $env:RAILSCOPE_NEXT_JUNCTION_NAMES) { $env:RAILSCOPE_NEXT_JUNCTION_NAMES = $ownerFile }
            $env:RAILSCOPE_NEXT_JUNCTION_EVIDENCE = $junctionEvidenceFile
            Start-Process -FilePath $mr -WorkingDirectory $repo
            exit 0
        }
    }

    # RAILSCOPE_VERIFIED_MAIN_TABLE_RELEASE_20261220: validated display-only release; stock fallbacks remain unchanged.
    $mr = Join-Path $PSScriptRoot 'target/release-verified-compact-national-ops-20261220/railscope-next.exe'
    $ms = Join-Path $repo 'data/processed/railscope-next/research/same-line-presentation-verified-20261220.sqlite'
    if ((Test-Path -LiteralPath $mr -PathType Leaf) -and (Test-Path -LiteralPath $ms -PathType Leaf)) {
        $mv = [Diagnostics.FileVersionInfo]::GetVersionInfo($mr).ProductVersion
        $mh = (Get-FileHash -LiteralPath $mr -Algorithm SHA256).Hash
        $sh = (Get-FileHash -LiteralPath $ms -Algorithm SHA256).Hash
        if ($mv -eq $config.version -and $mh -eq 'EB317E7D0A084E197386AD4F232F74ABBD0A9453B6F3A4BFE43B1F467338291D' -and $sh -eq '5DE36A8E985B8D9694A2D90C63CD3B7B3D5E9BE00D2FB39E71E556AA615CE625') {
            # RAILSCOPE_ENDPOINT_OWNERSHIP_V4: scope-qualified national ownership with existing name-reader compatibility.
            $ownerFile = Join-Path $repo 'data/processed/railscope-next/research/junction-names-ownership-v4-20261220.sqlite'
            $ownerHash = if (Test-Path -LiteralPath $ownerFile -PathType Leaf) { (Get-FileHash -LiteralPath $ownerFile -Algorithm SHA256).Hash } else { '' }
            $ownerReady = $ownerHash -eq 'F219D551891C09356193683C2CEAAE822554DB89638EC93217EF83E516B5841E'
            if ($env:RAILSCOPE_VERIFY_LAUNCH_ONLY -eq '1') {
                [pscustomobject]@{ version=$mv; executable=$mr; exeHash=$mh; sidecar=$ms; sidecarHash=$sh; ownershipReady=$ownerReady; ownershipSidecar=$ownerFile; ownershipSha=$ownerHash; inheritedOwnershipOverride=[bool]$env:RAILSCOPE_NEXT_JUNCTION_NAMES } | ConvertTo-Json -Compress
                exit 0
            }
            if (-not $env:RAILSCOPE_NEXT_PACKS) {
                $env:RAILSCOPE_NEXT_PACKS = Join-Path $repo 'data/processed/railscope-next/packs'
            }
            $env:RAILSCOPE_SAME_LINE_PRESENTATION_SIDECAR = $ms
            if ($ownerReady -and -not $env:RAILSCOPE_NEXT_JUNCTION_NAMES) { $env:RAILSCOPE_NEXT_JUNCTION_NAMES = $ownerFile }
            Start-Process -FilePath $mr -WorkingDirectory $repo
            exit 0
        }
    }

    if ($env:RAILSCOPE_VERIFY_LAUNCH_ONLY -eq '1') {
        throw 'Verified main-table launch target is unavailable; diagnostic mode never launches a fallback.'
    }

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
