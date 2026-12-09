#requires -Version 5.1
[CmdletBinding()]
param(
    [Parameter(Mandatory=$true)][string]$SourceRepository,
    [Parameter(Mandatory=$true)][string]$Commit,
    [string]$BasePython = '',
    [ValidateSet('all','startup','connection_historical','browser')][string]$CheckStage = 'all',
    [switch]$UseReviewedBackendHelper,
    [string]$ReviewedBackendHelperSha256 = ''
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2
. (Join-Path $PSScriptRoot 'ci-common.ps1')

function Write-CiChildBackendDiagnostics([string]$Output) {
    # The child runner has already reduced unittest stderr to a fixed schema.
    # Validate that schema again before crossing the clean-checkout boundary.
    try {
        if ($null -eq $Output -or $Output.Length -gt 1048576) { throw 'backend_diagnostics_transport_rejected' }
        $prefix = 'LMWS_BACKEND_TEST '
        $lines = @($Output -split '\r?\n' | Where-Object { $_.StartsWith($prefix) })
        if ($lines.Count -lt 1 -or $lines.Count -gt 9) { throw 'backend_diagnostics_transport_rejected' }
        $rows = @(); $validated = @(); $seen = @{}; $finished = $false
        foreach ($line in $lines) {
            if ($finished -or $line.Length -gt 1024) { throw 'backend_diagnostics_transport_rejected' }
            $row = $line.Substring($prefix.Length) | ConvertFrom-Json
            if ($row.schema_version -isnot [ValueType] -or $row.schema_version -is [bool] -or
                $row.schema_version -cne 1 -or $row.kind -isnot [string]) { throw 'backend_diagnostics_transport_rejected' }
            $keys = @('schema_version','kind','test','category')
            if ($row.kind -ceq 'failure') {
                if ($row.test -isnot [string] -or $row.test.Length -gt 512 -or
                    $row.test -cnotmatch '^[A-Za-z_][A-Za-z0-9_.]*$' -or
                    $row.category -isnot [string] -or $row.category -cnotmatch '^(failure|error)$') {
                    throw 'backend_diagnostics_transport_rejected'
                }
                $identity = $row.category + '|' + $row.test
                if ($seen.ContainsKey($identity)) { throw 'backend_diagnostics_transport_rejected' }
                $seen[$identity] = $true
            } elseif ($row.kind -ceq 'summary') {
                $keys = @('schema_version','kind','tests','failures','errors','skipped','expected_failures','unexpected_successes','duration_seconds')
                foreach ($field in @('tests','failures','errors','skipped','expected_failures','unexpected_successes')) {
                    $value = $row.$field
                    if ($value -isnot [ValueType] -or $value -is [bool] -or $value -lt 0 -or $value -gt 10000 -or
                        $value -ne [Math]::Floor($value)) { throw 'backend_diagnostics_transport_rejected' }
                }
                if ($row.tests -lt 1 -or $row.duration_seconds -isnot [ValueType] -or $row.duration_seconds -is [bool] -or
                    [double]::IsNaN($row.duration_seconds) -or [double]::IsInfinity($row.duration_seconds) -or
                    $row.duration_seconds -lt 0 -or $row.duration_seconds -gt 600) { throw 'backend_diagnostics_transport_rejected' }
                $finished = $true
            } else { throw 'backend_diagnostics_transport_rejected' }
            if ((@($row.PSObject.Properties.Name | Sort-Object) -join ',') -cne (@($keys | Sort-Object) -join ',')) {
                throw 'backend_diagnostics_transport_rejected'
            }
            $canonical = $prefix + ($row | ConvertTo-Json -Depth 3 -Compress)
            if ($canonical.Length -gt 1024) { throw 'backend_diagnostics_transport_rejected' }
            $rows += $row; $validated += $canonical
        }
        if (-not $finished -or $rows[-1].kind -cne 'summary') { throw 'backend_diagnostics_transport_rejected' }
        $summaryRow = $rows[-1]
        $retained = @($rows | Where-Object { $_.kind -ceq 'failure' })
        $retainedFailures = @($retained | Where-Object { $_.category -ceq 'failure' }).Count
        $retainedErrors = @($retained | Where-Object { $_.category -ceq 'error' }).Count
        $caseTotal = $summaryRow.failures + $summaryRow.errors
        $failedTotal = $caseTotal + $summaryRow.unexpected_successes
        $classifiedTotal = $failedTotal + $summaryRow.skipped + $summaryRow.expected_failures
        $expectedRetained = [Math]::Min($caseTotal, 8)
        if ($retained.Count -gt 8 -or $failedTotal -lt 1 -or $classifiedTotal -gt $summaryRow.tests -or
            $retainedFailures -gt $summaryRow.failures -or $retainedErrors -gt $summaryRow.errors -or
            $retained.Count -ne $expectedRetained) { throw 'backend_diagnostics_transport_rejected' }
        if (($validated -join "`n").Length -gt 16384) { throw 'backend_diagnostics_transport_rejected' }
        foreach ($safeLine in $validated) { Write-Host $safeLine }
    } catch { throw 'backend_diagnostics_transport_rejected' }
}

function Assert-CiFullHistory([string]$Source) {
    $shallow = Invoke-CiGit $Source @('rev-parse','--is-shallow-repository')
    if ($shallow -ceq 'true') { throw 'shallow_source_refused' }
    if ($shallow -cne 'false') { throw 'source_history_state_unavailable' }
}

function Initialize-CiCleanSourceHistory([string]$Source, [string]$Commit) {
    if ($env:GITHUB_ACTIONS -cne 'true' -or -not $env:GITHUB_WORKSPACE) { throw 'history_preparation_requires_ci_workspace' }
    if ([IO.Path]::GetFullPath($Source).TrimEnd([char[]]'\/') -ine [IO.Path]::GetFullPath($env:GITHUB_WORKSPACE).TrimEnd([char[]]'\/')) { throw 'ci_workspace_mismatch' }
    Assert-CleanSource $Source $Commit
    $origin = Invoke-CiGit $Source @('remote','get-url','origin')
    if ($origin -cnotin @('https://github.com/srinidhid2004-design/live-market-workstation.git','https://github.com/srinidhid2004-design/live-market-workstation')) { throw 'unapproved_history_origin' }
    $shallow = Invoke-CiGit $Source @('rev-parse','--is-shallow-repository')
    $fetched = $false
    if ($shallow -ceq 'true') {
        $git = (Get-Command git.exe -ErrorAction Stop).Source
        $fetch = Invoke-CiNative $git @('--no-optional-locks','-c','core.hooksPath=NUL','-c','core.fsmonitor=false','-c','protocol.allow=never','-c','protocol.https.allow=always','fetch','--no-tags','--no-recurse-submodules','--unshallow','--refmap=','origin',$Commit) $Source 120
        if ($fetch.ExitCode -ne 0) { throw 'ci_history_fetch_failed' }
        $fetched = $true
    } elseif ($shallow -cne 'false') { throw 'source_history_state_unavailable' }
    Assert-CleanSource $Source $Commit
    Assert-CiFullHistory $Source
    return [ordered]@{ source_commit=$Commit; complete_history=$true; history_fetch_performed=$fetched }
}

function Assert-CiIndependentClone([string]$Checkout) {
    $gitDirectory = [IO.Path]::GetFullPath((Join-Path $Checkout '.git'))
    foreach ($shared in @('.git/objects/info/alternates','.git/commondir')) {
        if (Test-Path -LiteralPath (Join-Path $Checkout $shared)) { throw 'shared_git_object_storage_refused' }
    }
    $common = Invoke-CiGit $Checkout @('rev-parse','--git-common-dir')
    if (-not [IO.Path]::IsPathRooted($common)) { $common = Join-Path $Checkout $common }
    if ([IO.Path]::GetFullPath($common).TrimEnd([char[]]'\/') -ine $gitDirectory) { throw 'shared_git_common_directory_refused' }
    $pending = New-Object 'System.Collections.Generic.Stack[string]'
    $pending.Push($gitDirectory)
    $objects = 0
    while ($pending.Count) {
        $item = Get-Item -LiteralPath $pending.Pop() -Force
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'git_storage_reparse_refused' }
        if ($item.PSIsContainer) {
            foreach ($child in @(Get-ChildItem -LiteralPath $item.FullName -Force)) { $pending.Push($child.FullName) }
        } elseif ($item.FullName.StartsWith((Join-Path $gitDirectory 'objects') + [IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)) {
            if ((Get-CiFileLinkCount $item.FullName) -ne 1) { throw 'hardlinked_git_object_refused' }
            $objects++
        }
    }
    if (-not $objects) { throw 'git_object_storage_empty' }
}

function Get-CiBackendHelperIdentity([string]$Root) {
    # The reviewed exception has one fixed tracked test path, never application
    # code or an arbitrary caller-supplied destination.
    $full = [IO.Path]::GetFullPath($Root).TrimEnd([char[]]'\/')
    $cursor = $full
    foreach ($segment in @('','frontend','tests','backend-service.js')) {
        if ($segment) { $cursor = Join-Path $cursor $segment }
        $item = Get-Item -LiteralPath $cursor -Force -ErrorAction Stop
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'reviewed_backend_helper_reparse_refused' }
    }
    if ($item.PSIsContainer) { throw 'reviewed_backend_helper_file_refused' }
    if ($item.Length -gt 65536) { throw 'reviewed_backend_helper_size_refused' }
    $bytes = [IO.File]::ReadAllBytes($cursor)
    if ($bytes.Length -gt 65536) { throw 'reviewed_backend_helper_size_refused' }
    $encoding = New-Object Text.UTF8Encoding($false,$true)
    $canonical = $encoding.GetBytes($encoding.GetString($bytes).Replace("`r`n","`n"))
    $sha = [Security.Cryptography.SHA256]::Create()
    try {
        $canonicalHash = [BitConverter]::ToString($sha.ComputeHash($canonical)).Replace('-','').ToLowerInvariant()
        $rawHash = [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-','').ToLowerInvariant()
    } finally { $sha.Dispose() }
    return [ordered]@{ Path=$cursor; Canonical=$canonicalHash; Raw=$rawHash }
}

function Set-CiReviewedBackendHelper([string]$Checkout, [string]$ControllerRoot, [string]$Commit, [string]$ExpectedSha256) {
    if ($Commit -cne '437e1c846ffce505bf63eeb7e21849edc1552fdc') { throw 'reviewed_backend_helper_commit_refused' }
    if ($ExpectedSha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'reviewed_backend_helper_hash_required' }
    $selected = [IO.Path]::GetFullPath($Checkout).TrimEnd([char[]]'\/')
    $controller = [IO.Path]::GetFullPath($ControllerRoot).TrimEnd([char[]]'\/')
    if ($controller -ieq $selected -or $controller.StartsWith($selected + [IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)) { throw 'reviewed_backend_helper_controller_refused' }
    $relative = 'frontend/tests/backend-service.js'
    $baseBlob = Invoke-CiGit $Checkout @('rev-parse',($Commit + ':' + $relative))
    if ($baseBlob -cnotmatch '^[0-9a-f]{40}$' -or (Invoke-CiGit $Checkout @('hash-object',('--path=' + $relative),'--',$relative)) -cne $baseBlob) { throw 'reviewed_backend_helper_base_changed' }
    $source = Get-CiBackendHelperIdentity $ControllerRoot
    $destination = Get-CiBackendHelperIdentity $Checkout
    if ($source.Canonical -cne $ExpectedSha256) { throw 'reviewed_backend_helper_hash_mismatch' }
    if ($source.Canonical -ceq $destination.Canonical) { return $null }
    $original = [IO.File]::ReadAllBytes($destination.Path)
    [IO.File]::Copy($source.Path,$destination.Path,$true)
    $copied = Get-CiBackendHelperIdentity $Checkout
    $sourceAfter = Get-CiBackendHelperIdentity $ControllerRoot
    if ($copied.Canonical -cne $ExpectedSha256 -or $copied.Raw -cne $source.Raw -or $sourceAfter.Raw -cne $source.Raw) { throw 'reviewed_backend_helper_copy_mismatch' }
    return [ordered]@{ Metadata=[ordered]@{ file=$relative; base_blob=$baseBlob; reviewed_sha256=$source.Canonical; reviewed_raw_sha256=$source.Raw }; OriginalBytes=$original }
}

function Assert-CiReviewedCheckout([string]$Checkout, $Overlay) {
    $status = Invoke-CiGit $Checkout @('status','--porcelain=v1','--untracked-files=all')
    if ($null -eq $Overlay) {
        if ($status.Length) { throw 'clean_checkout_left_tracked_changes' }
        return
    }
    $identity = Get-CiBackendHelperIdentity $Checkout
    if ($identity.Canonical -cne $Overlay.reviewed_sha256 -or $identity.Raw -cne $Overlay.reviewed_raw_sha256) { throw 'reviewed_backend_helper_changed_during_checks' }
    if ($status -cne ' M frontend/tests/backend-service.js' -or (Invoke-CiGit $Checkout @('diff','--cached','--name-only')).Length) { throw 'reviewed_backend_helper_unexpected_changes' }
}

function Restore-CiReviewedBackendHelper([string]$Checkout, $Overlay, [byte[]]$OriginalBytes) {
    Assert-CiReviewedCheckout $Checkout $Overlay
    if ($null -eq $Overlay) { return }
    $identity = Get-CiBackendHelperIdentity $Checkout
    [IO.File]::WriteAllBytes($identity.Path,$OriginalBytes)
    $relative = 'frontend/tests/backend-service.js'
    if ((Invoke-CiGit $Checkout @('hash-object',('--path=' + $relative),'--',$relative)) -cne $Overlay.base_blob) { throw 'reviewed_backend_helper_restore_failed' }
    Assert-CiReviewedCheckout $Checkout $null
}

function Assert-CiCheckoutScratchTopology($Owned, [string]$Checkout, $Scratch) {
    $separator = [IO.Path]::DirectorySeparatorChar
    $ownedPath = [IO.Path]::GetFullPath($Owned.Path).TrimEnd([char[]]'\/')
    $checkoutPath = [IO.Path]::GetFullPath($Checkout).TrimEnd([char[]]'\/')
    $scratchPath = [IO.Path]::GetFullPath($Scratch.Path).TrimEnd([char[]]'\/')
    if ($checkoutPath -ieq $scratchPath) { throw 'checkout_scratch_equal_refused' }
    if ($checkoutPath.StartsWith($scratchPath + $separator,[StringComparison]::OrdinalIgnoreCase)) { throw 'scratch_contains_checkout_refused' }
    if ($scratchPath.StartsWith($checkoutPath + $separator,[StringComparison]::OrdinalIgnoreCase)) { throw 'scratch_inside_checkout_refused' }
    if ([IO.Path]::GetFullPath((Split-Path -Parent $checkoutPath)).TrimEnd([char[]]'\/') -ine $ownedPath -or
        [IO.Path]::GetFullPath((Split-Path -Parent $scratchPath)).TrimEnd([char[]]'\/') -ine $ownedPath) {
        throw 'checkout_scratch_sibling_required'
    }
    foreach ($entry in @(@{Path=$ownedPath;Token=$Owned.Token;Code='run_root_ownership_unconfirmed'},
            @{Path=$scratchPath;Token=$Scratch.Token;Code='scratch_ownership_unconfirmed'})) {
        $item = Get-Item -LiteralPath $entry.Path -Force -ErrorAction Stop
        if (-not $item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw $entry.Code }
        $marker = Join-Path $entry.Path '.lmw-owned-disposable'
        if (-not (Test-Path -LiteralPath $marker -PathType Leaf) -or [IO.File]::ReadAllText($marker) -cne $entry.Token) { throw $entry.Code }
    }
}

function New-CiCheckoutScratch($Owned, [string]$Checkout) {
    $previous = [Environment]::GetEnvironmentVariable('LMWS_CI_TEMP_ROOT','Process')
    $scratch = $null
    try {
        Set-CiEnvironmentValue 'LMWS_CI_TEMP_ROOT' $Owned.Path
        $scratch = New-CiDisposable 'lmw-ci-scratch-' $Checkout
    } finally { Set-CiEnvironmentValue 'LMWS_CI_TEMP_ROOT' $previous }
    Assert-CiCheckoutScratchTopology $Owned $Checkout $scratch
    return $scratch
}

function Invoke-CleanCheckoutVerification {
    param([string]$SourceRepository, [string]$Commit, [string]$BasePython = '',
        [string]$ControllerRoot = (Split-Path -Parent $PSScriptRoot),
        [ValidateSet('all','startup','connection_historical','browser')][string]$CheckStage = 'all',
        [switch]$UseReviewedBackendHelper,
        [string]$ReviewedBackendHelperSha256 = '')
    $controller = $ControllerRoot
    $source = [IO.Path]::GetFullPath($SourceRepository)
    $resultPath = Join-Path $controller 'frontend/.cache/ci-results/verification-summary.json'
    $cleanupPath = Join-Path $controller 'frontend/.cache/ci-results/cleanup-summary.json'
    $summary = [ordered]@{ schema_version=1; status='failed'; stage='clean_checkout'; tested_commit=$Commit;
        checks=@(); cleanup=$null; failure_code=$null; error_category=$null; warnings=@(); browser_report=$null; backend_helper_overlay=$null }
    $owned = $null
    $checkout = $null
    $scratch = $null
    $overlayOriginalBytes = $null
    $overlayRestored = $false
    $script:CiRuntimeCleanupConfirmed = $false
    $previousTempRoot = [Environment]::GetEnvironmentVariable('LMWS_CI_TEMP_ROOT','Process')
    try {
        if (-not $UseReviewedBackendHelper -and $ReviewedBackendHelperSha256) { throw 'reviewed_backend_helper_opt_in_required' }
        if ($UseReviewedBackendHelper -and $ReviewedBackendHelperSha256 -cnotmatch '^[0-9a-f]{64}$') { throw 'reviewed_backend_helper_hash_required' }
        if ($UseReviewedBackendHelper -and $Commit -cne '437e1c846ffce505bf63eeb7e21849edc1552fdc') { throw 'reviewed_backend_helper_commit_refused' }
        Assert-CleanSource $source $Commit
        Assert-CiFullHistory $source
        $summary.cleanup = Get-CiPorts
        $priorBrowserPath = Get-CiBrowserReportPath $controller
        if (Test-Path -LiteralPath $priorBrowserPath) {
            if ((Get-Item -LiteralPath $priorBrowserPath -Force).PSIsContainer) { throw 'browser_report_path_refused' }
            $archive = Join-Path (Join-Path $controller 'frontend/.cache') ('previous-playwright-' + [guid]::NewGuid().ToString('N') + '.json')
            Move-Item -LiteralPath $priorBrowserPath -Destination $archive
        }
        $summary.checks += [ordered]@{ name='clean_source_ref_and_locks'; status='passed'; exit_code=0; elapsed_seconds=0 }
        $owned = New-CiDisposable 'lmw-ci-checkout-' $source
        $checkout = Join-Path $owned.Path 'checkout'
        $git = (Get-Command git.exe -ErrorAction Stop).Source
        # A bundle contains only committed Git objects and avoids a shell/upload-pack transport.
        $gitFlags = @('--no-optional-locks','-c','core.hooksPath=NUL','-c','core.fsmonitor=false')
        $bundle = Join-Path $owned.Path 'source.bundle'
        $created = Invoke-CiNative $git ($gitFlags + @('bundle','create',$bundle,'HEAD')) $source 120
        if ($created.ExitCode -ne 0) { throw 'isolated_bundle_create_failed' }
        $verified = Invoke-CiNative $git ($gitFlags + @('bundle','verify',$bundle)) $source 60
        if ($verified.ExitCode -ne 0) { throw 'isolated_bundle_verify_failed' }
        $heads = Invoke-CiNative $git ($gitFlags + @('bundle','list-heads',$bundle)) $source 30
        if ($heads.ExitCode -ne 0 -or $heads.Output.Trim() -cne ($Commit + ' HEAD')) { throw 'isolated_bundle_ref_mismatch' }
        $clone = Invoke-CiNative $git ($gitFlags + @('clone','--no-hardlinks','--no-checkout','--quiet','--',$bundle,$checkout)) $owned.Path 120
        if ($clone.ExitCode -ne 0) { throw 'isolated_clone_failed' }
        Assert-CiIndependentClone $checkout
        $null = Invoke-CiGit $checkout @('checkout','--detach','--quiet',$Commit)
        $integrity = Invoke-CiNative $git ($gitFlags + @('fsck','--full','--no-reflogs')) $checkout 60
        if ($integrity.ExitCode -ne 0) { throw 'isolated_git_integrity_failed' }
        Assert-CleanSource $checkout $Commit
        foreach ($relative in @('backend/.venv','frontend/node_modules','frontend/dist','backend/data/observations.sqlite3','frontend/.cache/09ka-historical-evidence')) {
            if (Test-Path -LiteralPath (Join-Path $checkout $relative)) { throw 'ignored_input_in_clean_checkout' }
        }
        $summary.checks += [ordered]@{ name='isolated_exact_checkout_without_hardlinks'; status='passed'; exit_code=0; elapsed_seconds=($created.Elapsed+$verified.Elapsed+$heads.Elapsed+$clone.Elapsed+$integrity.Elapsed) }
        if ($UseReviewedBackendHelper) {
            $installed = Set-CiReviewedBackendHelper $checkout $controller $Commit $ReviewedBackendHelperSha256
            if ($null -ne $installed) {
                $summary.backend_helper_overlay = $installed.Metadata
                $overlayOriginalBytes = $installed.OriginalBytes
            }
            Assert-CiReviewedCheckout $checkout $summary.backend_helper_overlay
            if ($null -ne $summary.backend_helper_overlay) { $summary.warnings += 'reviewed_backend_helper_overlay' }
        }
        if (-not (Test-Path -LiteralPath (Join-Path $checkout 'scripts/run-checks.ps1'))) { $summary.warnings += 'external_controller_for_base_commit' }
        $scratch = New-CiCheckoutScratch $owned $checkout
        $shell = Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
        $arguments = @('-NoLogo','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',(Join-Path $controller 'scripts/run-checks.ps1'),'-Root',$checkout,'-Stage',$CheckStage,'-InstallDependencies','-RequirePrivateDataAbsent')
        if ($BasePython) { $arguments += @('-BasePython',$BasePython) }
        Set-CiEnvironmentValue 'LMWS_CI_TEMP_ROOT' $scratch.Path
        $checks = Invoke-CiNative $shell $arguments $checkout 900
        Assert-CiReviewedCheckout $checkout $summary.backend_helper_overlay
        $inside = Join-Path $checkout 'frontend/.cache/ci-results/verification-summary.json'
        if (-not (Test-Path -LiteralPath $inside)) { throw 'clean_checkout_summary_missing' }
        $result = Get-Content -LiteralPath $inside -Raw | ConvertFrom-Json
        if ($result.tested_commit -cne $Commit) { throw 'clean_checkout_result_ref_mismatch' }
        $summary.checks += @($result.checks)
        $summary.cleanup = $result.cleanup
        $summary.warnings += @($result.warnings)
        if ($checks.ExitCode -ne 0 -or $result.status -cne 'passed') {
            $failure = 'clean_checkout_checks_failed'
            $childFailure = $result.PSObject.Properties['failure_code']
            if ($null -ne $childFailure -and $childFailure.Value -is [string] -and $childFailure.Value -cmatch '^[a-z][a-z0-9_]{0,127}$') {
                $failure = $childFailure.Value
            }
            if ($failure -ceq 'check_failed_backend_tests') {
                try { Write-CiChildBackendDiagnostics $checks.Output }
                catch { $summary.warnings += 'backend_diagnostics_transport_rejected' }
            }
            throw $failure
        }
        Restore-CiReviewedBackendHelper $checkout $summary.backend_helper_overlay $overlayOriginalBytes
        $overlayRestored = $true
        $summary.status = 'passed'
    } catch {
        $code=[string]$_.Exception.Message
        $summary.failure_code=$(if($code -cmatch '^[a-z0-9_]+$'){$code}else{'clean_checkout_failed'})
        $summary.error_category=$_.Exception.GetBaseException().GetType().Name
    } finally {
        Set-CiEnvironmentValue 'LMWS_CI_TEMP_ROOT' $previousTempRoot
        # Capture only independently validated progress before the owned checkout
        # is removed, including when the outer native deadline interrupted it.
        if ($checkout -and (Test-Path -LiteralPath $checkout)) {
            if ($null -ne $summary.backend_helper_overlay -and -not $overlayRestored) {
                try {
                    Restore-CiReviewedBackendHelper $checkout $summary.backend_helper_overlay $overlayOriginalBytes
                    $overlayRestored = $true
                }
                catch {
                    $summary.status = 'failed'
                    if ($summary.failure_code) { $summary.warnings += 'reviewed_backend_helper_postcheck_failed' }
                    else { $summary.failure_code = 'reviewed_backend_helper_changed_during_checks' }
                }
            }
            try {
                if (Test-Path -LiteralPath (Get-CiBrowserReportPath $checkout)) {
                    $interpreter = $BasePython
                    if (-not $interpreter) { $interpreter = (Get-Command python.exe -ErrorAction Stop).Source }
                    $browser = Read-CiBrowserReport $checkout $controller $interpreter $Commit
                    if ($null -ne $browser) {
                        $summary.browser_report = $browser
                        Write-CiJson (Get-CiBrowserReportPath $controller) $browser
                    }
                }
            } catch { $summary.warnings += 'browser_progress_rejected' }
        }
        $removed = $false
        try {
            if ($null -ne $owned) { Remove-CiDisposable $owned }
            $removed = $true
            $script:CiRuntimeCleanupConfirmed = $true
        } catch {
            $summary.status='failed'
            if ($summary.failure_code) { $summary.warnings+='clean_checkout_cleanup_unconfirmed' }
            else { $summary.failure_code='clean_checkout_cleanup_unconfirmed' }
            $summary.cleanup=$null
            $script:CiRuntimeCleanupConfirmed=$false
        }
        try {
            $ports=Get-CiPorts
            if ($removed) { $summary.cleanup=$ports }
            if ($removed -and $ports.owned_closed -and $ports.runtime_files_removed -and @($ports.tcp_refused).Count -eq 2 -and $ports.tcp_refused -contains 8000 -and $ports.tcp_refused -contains 5173 -and $ports.listener_inventory -in @('verified_no_listeners','unavailable') -and $summary.warnings -contains 'cleanup_unconfirmed') {
                $summary.warnings = @($summary.warnings | Where-Object { $_ -cne 'cleanup_unconfirmed' }) + @('inner_cleanup_unconfirmed_resolved')
            }
            if($ports.listener_inventory -eq 'unavailable'){$summary.warnings+='listener_inventory_unavailable'}
        } catch {
            $summary.status='failed'
            if ($summary.failure_code) { $summary.warnings+='clean_checkout_ports_unconfirmed' }
            else { $summary.failure_code='clean_checkout_ports_unconfirmed' }
            $summary.cleanup=$null
        }
        Write-CiJson $resultPath $summary
        Write-CiJson $cleanupPath ([ordered]@{ schema_version=1; status=$summary.status; stage='cleanup'; tested_commit=$Commit;
            cleanup=$summary.cleanup; failure_code=$summary.failure_code; warnings=$summary.warnings })
    }
    return $summary
}

if ($MyInvocation.InvocationName -ne '.') {
    $result = Invoke-CleanCheckoutVerification -SourceRepository $SourceRepository -Commit $Commit -BasePython $BasePython -CheckStage $CheckStage -UseReviewedBackendHelper:$UseReviewedBackendHelper -ReviewedBackendHelperSha256 $ReviewedBackendHelperSha256
    $result | ConvertTo-Json -Depth 12
    if ($result.status -ne 'passed') { exit 1 }
}
