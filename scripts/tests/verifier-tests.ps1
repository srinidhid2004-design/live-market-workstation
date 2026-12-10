#requires -Version 5.1
# Deterministic verifier failure paths use local doubles, never a provider.
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2
$root = Split-Path -Parent (Split-Path -Parent $PSScriptRoot)
$commit = '437e1c846ffce505bf63eeb7e21849edc1552fdc'
. (Join-Path $root 'scripts/verify-clean-checkout.ps1') -SourceRepository $root -Commit $commit
function Get-CiSelectedProjectRuntime([string]$WorkingDirectory, [string]$ControllerRoot) {
    $separator = [IO.Path]::DirectorySeparatorChar
    $working = [IO.Path]::GetFullPath($WorkingDirectory).TrimEnd([char[]]'\/')
    $selected = [IO.Path]::GetFullPath((Invoke-CiGit $working @('rev-parse', '--show-toplevel'))).TrimEnd([char[]]'\/')
    $controller = [IO.Path]::GetFullPath($ControllerRoot).TrimEnd([char[]]'\/')
    if ($working -ine $selected) { throw 'selected_project_root_mismatch' }
    try { $rootItem = Get-Item -LiteralPath $selected -Force -ErrorAction Stop } catch { throw 'selected_project_root_unavailable' }
    if (-not $rootItem.PSIsContainer -or ($rootItem.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) {
        throw 'selected_project_root_reparse_refused'
    }
    $selectedCommit = Invoke-CiGit $selected @('rev-parse', 'HEAD')
    $workflowCommit = [Environment]::GetEnvironmentVariable('LMWS_EXPECTED_COMMIT', 'Process')
    if ($selectedCommit -cnotmatch '^[0-9a-f]{40}$' -or ($workflowCommit -and ($workflowCommit -cnotmatch '^[0-9a-f]{40}$' -or $selectedCommit -cne $workflowCommit))) {
        throw 'selected_project_commit_mismatch'
    }
    if ($selected -ine $controller) { Assert-CleanSource $selected $selectedCommit }

    $current = $selected
    $parts = @('backend', '.venv', 'Scripts', 'python.exe')
    for ($index = 0; $index -lt $parts.Count; $index++) {
        $current = Join-Path $current $parts[$index]
        $leaf = $index -eq ($parts.Count - 1)
        $pathType = if ($leaf) { 'Leaf' } else { 'Container' }
        if (-not (Test-Path -LiteralPath $current -PathType $pathType)) { throw 'selected_python_unavailable' }
        try { $item = Get-Item -LiteralPath $current -Force -ErrorAction Stop } catch { throw 'selected_python_unavailable' }
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'selected_python_reparse_refused' }
    }
    $expected = [IO.Path]::GetFullPath((Join-Path $selected 'backend/.venv/Scripts/python.exe'))
    try { $resolved = [IO.Path]::GetFullPath((Resolve-Path -LiteralPath $expected -ErrorAction Stop).Path) } catch { throw 'selected_python_unavailable' }
    if ($resolved -ine $expected -or -not $resolved.StartsWith($selected + $separator, [StringComparison]::OrdinalIgnoreCase)) {
        throw 'selected_python_path_refused'
    }
    return [pscustomobject]@{Root=$selected;Python=$resolved;Commit=$selectedCommit}
}
$selectedRuntime = Get-CiSelectedProjectRuntime (Get-Location).Path $root
$saved = @{}
foreach ($name in @('Invoke-CiGit','Assert-CleanSource','Get-CiPorts','Invoke-CiNative','Write-CiJson','Get-CiFileLinkCount','Remove-CiDisposable','Read-CiBrowserReport')) {
    $saved[$name] = (Get-Command $name -CommandType Function).ScriptBlock
}
$script:passed = 0
function Assert-Case([string]$Name, [scriptblock]$Test) {
    & $Test
    $script:passed++
    Write-Output ('PASS ' + $Name)
}
function Expect-Code([scriptblock]$Operation, [string]$Code) {
    $seen = $null
    try { & $Operation | Out-Null } catch { $seen = $_.Exception.Message }
    if ($seen -cne $Code) { throw ('unexpected_failure_' + $Code) }
}
function Restore-Functions {
    foreach ($name in $saved.Keys) { Set-Item -LiteralPath ('Function:script:' + $name) -Value $saved[$name] }
}
function New-UnitBrowserReport {
    $tests=@(1..16 | ForEach-Object { [ordered]@{id=$_;file='frontend/tests/connection.spec.js';line=1;title=('constructed check '+$_);status='passed';start_ms=($_-1);duration_ms=1;end_ms=$_} })
    $hashes=@(@('frontend/tests/backend-service.js','frontend/tests/backtest.spec.js','frontend/tests/historical-backtest.spec.js','frontend/tests/ai-assistant.spec.js','backend/tests/historical_fixture.py','backend/tests/ai_fixture.py') | ForEach-Object { [ordered]@{file=$_;sha256=('a'*64)} })
    return [pscustomobject]@{schema_version=1;kind='playwright_progress';run_id=('1'*32);tested_commit=$commit;status='passed';channel='chrome';global_timeout_ms=300000;elapsed_ms=16;total_tests=16;tests=$tests;active_test=$null;active_step=$null;errors=@();io=@{stdout_bytes=0;stderr_bytes=0;markers=@()};provenance=@{test_root_matches=$true;cwd_matches=$true;backend_python_inside_checkout=$true;harness=$hashes}}
}
try {
    $script:scenario = ''
    function Invoke-CiGit([string]$Directory, [string[]]$Arguments) {
        if ($Arguments[0] -eq 'status') {
            if ($script:scenario -eq 'dirty') { return ' M README.md' }
            return ''
        }
        if ($Arguments[0] -eq 'diff') { return '' }
        if ($Arguments[0] -eq 'hash-object') {
            if ($script:scenario -eq 'lock') { return ('2' * 40) }
            return ('1' * 40)
        }
        if ($Arguments[1] -eq '--show-toplevel') { return $root }
        if ($Arguments[-1] -match ':') { return ('1' * 40) }
        if ($script:scenario -eq 'ref') { return ('0' * 40) }
        return $commit
    }
    Assert-Case 'ref mismatch refused' {
        $script:scenario = 'ref'
        Expect-Code { Assert-CleanSource $root $commit } 'source_ref_mismatch'
    }
    Assert-Case 'dirty source refused' {
        $script:scenario = 'dirty'
        Expect-Code { Assert-CleanSource $root $commit } 'dirty_source_refused'
    }
    Assert-Case 'lock mismatch refused' {
        $script:scenario = 'lock'
        Expect-Code { Assert-CleanSource $root $commit } 'lock_mismatch_refused'
    }
    Restore-Functions
    Assert-Case 'shallow source is refused before bundle creation' {
        function Invoke-CiGit { return 'true' }
        Expect-Code { Assert-CiFullHistory $root } 'shallow_source_refused'
    }
    Restore-Functions
    $originalCi = [Environment]::GetEnvironmentVariable('GITHUB_ACTIONS','Process')
    $originalWorkspace = [Environment]::GetEnvironmentVariable('GITHUB_WORKSPACE','Process')
    try {
        $script:historyScenario=''; $script:historyShallow=$true; $script:historyCall=$null
        function Assert-CleanSource([string]$Source,[string]$Commit) { }
        function Invoke-CiGit([string]$Directory,[string[]]$Arguments) {
            if ($Arguments[0] -eq 'remote') {
                if ($script:historyScenario -eq 'origin') { return 'https://example.invalid/repository' }
                return 'https://github.com/srinidhid2004-design/live-market-workstation.git'
            }
            if ($script:historyShallow) { return 'true' }; return 'false'
        }
        function Invoke-CiNative([string]$Executable,[string[]]$Arguments,[string]$Directory,[int]$Seconds=60) {
            $script:historyCall=@{Arguments=$Arguments;Directory=$Directory;Seconds=$Seconds}
            if ($script:historyScenario -eq 'fetch_failure') { return [pscustomobject]@{ExitCode=1} }
            $script:historyShallow=$false
            return [pscustomobject]@{ExitCode=0}
        }
        Assert-Case 'history preparation requires an explicit CI workspace' {
            $env:GITHUB_ACTIONS='false'; $env:GITHUB_WORKSPACE=$root
            Expect-Code { Initialize-CiCleanSourceHistory $root $commit } 'history_preparation_requires_ci_workspace'
            if ($script:historyCall) { throw 'history_fetch_outside_ci' }
        }
        $env:GITHUB_ACTIONS='true'; $env:GITHUB_WORKSPACE=$root
        Assert-Case 'history preparation rejects an unapproved origin without fetching' {
            $script:historyScenario='origin'; $script:historyCall=$null
            Expect-Code { Initialize-CiCleanSourceHistory $root $commit } 'unapproved_history_origin'
            if ($script:historyCall) { throw 'unapproved_origin_was_fetched' }
        }
        Assert-Case 'history preparation fetches only exact history without tags or ref updates' {
            $script:historyScenario='';$script:historyShallow=$true;$script:historyCall=$null
            $result=Initialize-CiCleanSourceHistory $root $commit
            $call=$script:historyCall
            if (-not $result.complete_history -or -not $result.history_fetch_performed -or $call.Seconds -ne 120 -or $call.Directory -cne $root -or $call.Arguments[-1] -cne $commit) { throw 'history_fetch_not_bounded_and_pinned' }
            foreach ($required in @('fetch','--no-tags','--no-recurse-submodules','--unshallow','--refmap=')) {
                if ($call.Arguments -cnotcontains $required) { throw 'history_fetch_protection_missing' }
            }
        }
        Assert-Case 'complete history makes no network request' {
            $script:historyShallow=$false;$script:historyCall=$null
            $result=Initialize-CiCleanSourceHistory $root $commit
            if ($result.history_fetch_performed -or $script:historyCall) { throw 'complete_history_was_refetched' }
        }
        Assert-Case 'history fetch failure remains a failure' {
            $script:historyScenario='fetch_failure';$script:historyShallow=$true
            Expect-Code { Initialize-CiCleanSourceHistory $root $commit } 'ci_history_fetch_failed'
        }
    } finally {
        Set-CiEnvironmentValue 'GITHUB_ACTIONS' $originalCi
        Set-CiEnvironmentValue 'GITHUB_WORKSPACE' $originalWorkspace
        Restore-Functions
    }
    Assert-Case 'missing runtime fails clearly' {
        $missing = Join-Path $root 'frontend/.cache/never-created-runtime/python.exe'
        Expect-Code { Require-CiRuntime $missing 'node.exe' $root } 'locked_python_unavailable'
    }
    Assert-Case 'an absent process environment value is removed rather than restored as an empty string' {
        $name='LMWS_CI_ENV_RESTORE_TEST';$previous=[Environment]::GetEnvironmentVariable($name,'Process')
        try {
            Set-CiEnvironmentValue $name 'constructed'
            Set-CiEnvironmentValue $name $null
            if ($null -ne [Environment]::GetEnvironmentVariable($name,'Process')) { throw 'absent_environment_value_not_removed' }
        } finally { Set-CiEnvironmentValue $name $previous }
    }
    Assert-Case 'populated and runtime-supported empty environment values retain their exact state' {
        $name='LMWS_CI_ENV_RESTORE_TEST';$previous=[Environment]::GetEnvironmentVariable($name,'Process')
        try {
            foreach ($value in @('constructed','')) {
                [Environment]::SetEnvironmentVariable($name,$value,'Process')
                $expected=[Environment]::GetEnvironmentVariable($name,'Process')
                Set-CiEnvironmentValue $name 'temporary'
                Set-CiEnvironmentValue $name $expected
                if ([Environment]::GetEnvironmentVariable($name,'Process') -cne $expected) { throw 'environment_value_changed_during_restore' }
            }
        } finally { Set-CiEnvironmentValue $name $previous }
    }
    Assert-Case 'offline settings propagate and restore' {
        $before = [Environment]::GetEnvironmentVariable('LMWS_TEST_OFFLINE','Process')
        try {
            Set-CiOffline $root
            if ($env:LMWS_TEST_OFFLINE -cne '1' -or $env:NODE_OPTIONS -notmatch '--require=' -or $env:PYTHONPATH -notmatch 'scripts[/\\]offline') { throw 'offline_environment_not_set' }
        } finally { Restore-CiOffline }
        if ([Environment]::GetEnvironmentVariable('LMWS_TEST_OFFLINE','Process') -cne $before) { throw 'offline_environment_not_restored' }
    }
    $topologyOwner=$null;$topologySentinel=$null
    try {
        $topologySentinel=New-CiDisposable 'lmw topology adjacent sentinel with spaces-' $root
        $topologyOwner=New-CiDisposable 'lmw topology run root with spaces-' $root
        $topologyCheckout=Join-Path $topologyOwner.Path 'checkout with spaces'
        $null=New-Item -ItemType Directory -Path $topologyCheckout
        $topologyScratch=New-CiCheckoutScratch $topologyOwner $topologyCheckout
        Assert-Case 'marked scratch and checkout are sibling paths with spaces' {
            Assert-CiCheckoutScratchTopology $topologyOwner $topologyCheckout $topologyScratch
            $ownerPath=[IO.Path]::GetFullPath($topologyOwner.Path).TrimEnd([char[]]'\/')
            $checkoutPath=[IO.Path]::GetFullPath($topologyCheckout).TrimEnd([char[]]'\/')
            $scratchPath=[IO.Path]::GetFullPath($topologyScratch.Path).TrimEnd([char[]]'\/')
            if(-not$ownerPath.Contains(' ')-or-not$checkoutPath.Contains(' ')-or-not$scratchPath.Contains(' ')){throw 'topology_space_path_missing'}
            if([IO.Path]::GetFullPath((Split-Path -Parent $checkoutPath)).TrimEnd([char[]]'\/')-ine$ownerPath-or[IO.Path]::GetFullPath((Split-Path -Parent $scratchPath)).TrimEnd([char[]]'\/')-ine$ownerPath){throw 'topology_not_siblings'}
        }
        Assert-Case 'scratch containing checkout is refused' {
            Expect-Code {Assert-CiCheckoutScratchTopology $topologyOwner $topologyCheckout $topologyOwner}'scratch_contains_checkout_refused'
        }
        Assert-Case 'scratch inside checkout and equality are refused' {
            Expect-Code {Assert-CiCheckoutScratchTopology $topologyOwner $topologyOwner.Path $topologyScratch}'scratch_inside_checkout_refused'
            $equal=[pscustomobject]@{Path=$topologyCheckout;Token='unused'}
            Expect-Code {Assert-CiCheckoutScratchTopology $topologyOwner $topologyCheckout $equal}'checkout_scratch_equal_refused'
        }
        Assert-Case 'scratch ownership marker is exact and required' {
            $marker=Join-Path $topologyScratch.Path '.lmw-owned-disposable'
            [IO.File]::Delete($marker)
            try {Expect-Code {Assert-CiCheckoutScratchTopology $topologyOwner $topologyCheckout $topologyScratch}'scratch_ownership_unconfirmed'}
            finally {[IO.File]::WriteAllText($marker,$topologyScratch.Token)}
            [IO.File]::WriteAllText($marker,'wrong-token')
            try {Expect-Code {Assert-CiCheckoutScratchTopology $topologyOwner $topologyCheckout $topologyScratch}'scratch_ownership_unconfirmed'}
            finally {[IO.File]::WriteAllText($marker,$topologyScratch.Token)}
        }
        Assert-Case 'separator-bounded common-prefix siblings are valid' {
            $commonCheckout=Join-Path $topologyOwner.Path 'checkout'
            $null=New-Item -ItemType Directory -Path $commonCheckout
            $previous=[Environment]::GetEnvironmentVariable('LMWS_CI_TEMP_ROOT','Process')
            try {
                Set-CiEnvironmentValue 'LMWS_CI_TEMP_ROOT' $topologyOwner.Path
                $commonScratch=New-CiDisposable 'checkout-copy with spaces-' $commonCheckout
            } finally {Set-CiEnvironmentValue 'LMWS_CI_TEMP_ROOT' $previous}
            Assert-CiCheckoutScratchTopology $topologyOwner $commonCheckout $commonScratch
        }
        Assert-Case 'nested child disposable stays below scratch and outside checkout' {
            $previous=[Environment]::GetEnvironmentVariable('LMWS_CI_TEMP_ROOT','Process')
            $child=$null
            try {
                Set-CiEnvironmentValue 'LMWS_CI_TEMP_ROOT' $topologyScratch.Path
                $child=New-CiDisposable 'nested child with spaces-' $topologyCheckout
                $childPath=[IO.Path]::GetFullPath($child.Path)
                $scratchPath=[IO.Path]::GetFullPath($topologyScratch.Path).TrimEnd([char[]]'\/')
                $checkoutPath=[IO.Path]::GetFullPath($topologyCheckout).TrimEnd([char[]]'\/')
                if(-not$childPath.StartsWith($scratchPath+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)-or$childPath.StartsWith($checkoutPath+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)){throw 'nested_child_topology_invalid'}
            } finally {
                if($null-ne$child-and(Test-Path -LiteralPath $child.Path)){Remove-CiDisposable $child}
                Set-CiEnvironmentValue 'LMWS_CI_TEMP_ROOT' $previous
            }
        }
        Assert-Case 'cleanup refuses its root boundary and preserves an adjacent sentinel' {
            $invalid=[pscustomobject]@{Path=$topologyOwner.Path;Token=$topologyOwner.Token;Base=$topologyOwner.Path}
            Expect-Code {Remove-CiDisposable $invalid}'disposable_cleanup_boundary_refused'
            Remove-CiDisposable $topologyOwner
            if((Test-Path -LiteralPath $topologyOwner.Path)-or-not(Test-Path -LiteralPath $topologySentinel.Path)){throw 'topology_cleanup_crossed_boundary'}
            $topologyOwner=$null
        }
    } finally {
        if($null-ne$topologyOwner-and(Test-Path -LiteralPath $topologyOwner.Path)){Remove-CiDisposable $topologyOwner}
        if($null-ne$topologySentinel-and(Test-Path -LiteralPath $topologySentinel.Path)){Remove-CiDisposable $topologySentinel}
    }
    $node = (Get-Command node.exe -ErrorAction Stop).Source
    Assert-Case 'native link metadata confirms an independent file' {
        $owned=New-CiDisposable 'lmw-ci-link-test-' $root
        try {
            $file=Join-Path $owned.Path 'single-object'
            [IO.File]::WriteAllText($file,'constructed object')
            if ((Get-CiFileLinkCount $file) -ne 1) { throw 'native_link_metadata_failed' }
        } finally { Remove-CiDisposable $owned }
    }
    Assert-Case 'external request rejected before DNS' {
        try {
            Set-CiOffline $root
            $code = "try{require('node:net').connect({host:'example.invalid',port:443});process.exitCode=1}catch(e){if(e.code!=='LMWS_EXTERNAL_NETWORK_BLOCKED')throw e;console.log('blocked-before-network')}"
            $result = Invoke-CiNative $node @('-e',$code) $root 10
            if ($result.ExitCode -ne 0 -or $result.Output.Trim() -cne 'blocked-before-network' -or -not $result.OwnedClosed) { throw 'external_boundary_not_enforced' }
        } finally { Restore-CiOffline }
    }
    Assert-Case 'owned root and descendants close' {
        $code = 'require("node:child_process").spawn(process.execPath,["-e","setInterval(()=>{},1000)"],{stdio:"inherit"}).unref(); console.log("owned"); process.exit(0);'
        $result = Invoke-CiNative $node @('-e',$code) $root 10
        if ($result.ExitCode -ne 0 -or -not $result.OwnedClosed -or $result.Output.Trim() -cne 'owned') { throw 'owned_tree_not_confirmed' }
    }
    Assert-Case 'timed out owned root closes' {
        Expect-Code { Invoke-CiNative $node @('-e','setInterval(()=>{},1000)') $root 1 } 'owned_command_timed_out'
        if (-not $script:CiOwnedCleanupConfirmed) { throw 'owned_timeout_cleanup_not_confirmed' }
    }
    $reportOwner=New-CiDisposable 'lmw-ci-browser-report-test-' $root
    try {
        $reportPath=Get-CiBrowserReportPath $reportOwner.Path
        Assert-Case 'missing browser report is not a browser pass' {
            if ($null -ne (Read-CiBrowserReport $reportOwner.Path $root 'unused.exe' $commit)) { throw 'missing_report_was_accepted' }
            Expect-Code { Assert-CiBrowserPassed $null } 'browser_report_incomplete'
        }
        Assert-Case 'browser validation uses the selected project runtime' {
            $expectedPython = [IO.Path]::GetFullPath((Join-Path $selectedRuntime.Root 'backend/.venv/Scripts/python.exe'))
            if ($selectedRuntime.Python -ine $expectedPython -or -not (Test-Path -LiteralPath $selectedRuntime.Python -PathType Leaf)) {
                throw 'selected_python_validation_failed'
            }
            Require-CiRuntime $selectedRuntime.Python $node $selectedRuntime.Root
        }
        $realPython = $selectedRuntime.Python
        $unitReport=New-UnitBrowserReport
        Write-CiJson $reportPath $unitReport
        Assert-Case 'browser progress validates its schema and current run context' {
            $approved=Read-CiBrowserReport $reportOwner.Path $root $realPython $commit ('1'*32)
            Assert-CiBrowserPassed $approved
            if ($approved.tests.Count -ne 16) { throw 'browser_report_inventory_changed' }
        }
        Assert-Case 'retired browser progress cannot replace the current run' {
            Expect-Code { Read-CiBrowserReport $reportOwner.Path $root $realPython $commit ('2'*32) } 'browser_report_context_mismatch'
            Expect-Code { Read-CiBrowserReport $reportOwner.Path $root $realPython ('0'*40) ('1'*32) } 'browser_report_context_mismatch'
        }
        Assert-Case 'unsafe browser error details are rejected before preservation' {
            $unsafe=New-UnitBrowserReport
            $unsafe.status='failed'
            $unsafe.errors=@(@{test_id=1;category='other';headline=('C:'+ [char]92+'Users'+[char]92+'private');details='';file=$null;line=$null})
            Write-CiJson $reportPath $unsafe
            Expect-Code { Read-CiBrowserReport $reportOwner.Path $root $realPython $commit ('1'*32) } 'browser_report_rejected'
        }
        Assert-Case 'an incomplete or failed browser inventory cannot pass' {
            $partial=New-UnitBrowserReport; $partial.tests=$partial.tests[0..13]
            Expect-Code { Assert-CiBrowserPassed $partial } 'browser_report_incomplete'
            $failed=New-UnitBrowserReport; $failed.tests[0].status='skipped'
            Expect-Code { Assert-CiBrowserPassed $failed } 'browser_report_incomplete'
            $mismatched=New-UnitBrowserReport; $mismatched.provenance.cwd_matches=$false
            Expect-Code { Assert-CiBrowserPassed $mismatched } 'browser_report_incomplete'
        }
        Assert-Case 'focused browser evidence cannot substitute for the complete suite' {
            $focused=New-UnitBrowserReport
            $focused.tests=$focused.tests[0..4];$focused.total_tests=5
            Assert-CiBrowserPassed $focused 5
            Expect-Code { Assert-CiBrowserPassed $focused } 'browser_report_incomplete'
            $focused.tests[0].status='failed'
            Expect-Code { Assert-CiBrowserPassed $focused 5 } 'browser_report_incomplete'
        }
        Assert-Case 'browser diagnostic environment is bounded and restored' {
            $names=@('LMWS_CHECKOUT_ROOT','LMWS_BROWSER_PROGRESS_FILE','LMWS_BROWSER_RUN_ID','LMWS_EXPECTED_COMMIT','LMWS_BACKEND_DIAGNOSTICS')
            $before=@{};foreach($name in $names){$before[$name]=[Environment]::GetEnvironmentVariable($name,'Process')}
            $savedBrowser=Set-CiBrowserEnvironment $reportOwner.Path $commit
            try {
                if ($env:LMWS_CHECKOUT_ROOT -cne $reportOwner.Path -or $env:LMWS_BROWSER_PROGRESS_FILE -cne $reportPath -or $env:LMWS_BROWSER_RUN_ID -cnotmatch '^[0-9a-f]{32}$' -or $env:LMWS_EXPECTED_COMMIT -cne $commit -or $env:LMWS_BACKEND_DIAGNOSTICS -cne '1' -or (Test-Path -LiteralPath $reportPath)) { throw 'browser_diagnostic_environment_invalid' }
            } finally { Restore-CiBrowserEnvironment $savedBrowser }
            foreach($name in $names){if([Environment]::GetEnvironmentVariable($name,'Process') -cne $before[$name]){throw 'browser_environment_not_restored'}}
        }
    } finally { Remove-CiDisposable $reportOwner }
    $overlayOwner=New-CiDisposable 'lmw-ci-reviewed-helper-test-' $root
    try {
        $overlayController=Join-Path $overlayOwner.Path 'controller'
        $overlayCheckout=Join-Path $overlayOwner.Path 'checkout'
        foreach($folder in @($overlayController,$overlayCheckout)) {
            $null=New-Item -ItemType Directory -Path (Join-Path $folder 'frontend/tests') -Force
        }
        $overlayRelative='frontend/tests/backend-service.js'
        $overlaySource=Join-Path $overlayController $overlayRelative
        $overlayTarget=Join-Path $overlayCheckout $overlayRelative
        $baseHelper="const startupTimeout = 10000`n"
        $reviewedHelper="const startupTimeout = 15000`n"
        [IO.File]::WriteAllText($overlaySource,$reviewedHelper,(New-Object Text.UTF8Encoding($false)))
        [IO.File]::WriteAllText($overlayTarget,$baseHelper,(New-Object Text.UTF8Encoding($false)))
        $overlayPin=(Get-CiBackendHelperIdentity $overlayController).Canonical
        $script:overlayGitMode='base'
        function Invoke-CiGit([string]$Directory,[string[]]$Arguments) {
            if($Arguments[0] -eq 'rev-parse'){return ('a'*40)}
            if($Arguments[0] -eq 'hash-object'){
                if($script:overlayGitMode -eq 'dirty_base'){return ('b'*40)}
                return ('a'*40)
            }
            if($Arguments[0] -eq 'diff'){return ''}
            if($Arguments[0] -eq 'status'){
                if($script:overlayGitMode -eq 'other_dirty'){return " M frontend/tests/backend-service.js`n M README.md"}
                if([IO.File]::ReadAllText($overlayTarget) -ceq $baseHelper){return ''}
                return ' M frontend/tests/backend-service.js'
            }
            throw 'unexpected_overlay_git_read'
        }
        Assert-Case 'reviewed helper requires an explicit pin and supported base commit' {
            Expect-Code { Set-CiReviewedBackendHelper $overlayCheckout $overlayController $commit '' } 'reviewed_backend_helper_hash_required'
            Expect-Code { Set-CiReviewedBackendHelper $overlayCheckout $overlayController ('0'*40) $overlayPin } 'reviewed_backend_helper_commit_refused'
            if([IO.File]::ReadAllText($overlayTarget) -cne $baseHelper){throw 'refused_overlay_wrote_target'}
        }
        Assert-Case 'reviewed helper refuses a controller inside the checkout and a changed base file' {
            Expect-Code { Set-CiReviewedBackendHelper $overlayCheckout $overlayCheckout $commit $overlayPin } 'reviewed_backend_helper_controller_refused'
            $script:overlayGitMode='dirty_base'
            try { Expect-Code { Set-CiReviewedBackendHelper $overlayCheckout $overlayController $commit $overlayPin } 'reviewed_backend_helper_base_changed' }
            finally {$script:overlayGitMode='base'}
        }
        Assert-Case 'wrong reviewed helper hash never copies test source' {
            Expect-Code { Set-CiReviewedBackendHelper $overlayCheckout $overlayController $commit ('0'*64) } 'reviewed_backend_helper_hash_mismatch'
            if([IO.File]::ReadAllText($overlayTarget) -cne $baseHelper){throw 'wrong_pin_wrote_target'}
        }
        Assert-Case 'reviewed helper copies only pinned bytes and restores the clean tracked base' {
            $installation=Set-CiReviewedBackendHelper $overlayCheckout $overlayController $commit $overlayPin
            $metadata=$installation.Metadata
            if($metadata.file -cne $overlayRelative -or $metadata.base_blob -cne ('a'*40) -or $metadata.reviewed_sha256 -cne $overlayPin -or [IO.File]::ReadAllText($overlayTarget) -cne $reviewedHelper){throw 'overlay_pin_or_scope_not_recorded'}
            Assert-CiReviewedCheckout $overlayCheckout $metadata
            Restore-CiReviewedBackendHelper $overlayCheckout $metadata $installation.OriginalBytes
            if([IO.File]::ReadAllText($overlayTarget) -cne $baseHelper){throw 'base_bytes_not_restored'}
        }
        Assert-Case 'reviewed helper identity accepts line endings without masking a content change' {
            [IO.File]::WriteAllText($overlaySource,$reviewedHelper.Replace("`n","`r`n"),(New-Object Text.UTF8Encoding($false)))
            try {
                $installation=Set-CiReviewedBackendHelper $overlayCheckout $overlayController $commit $overlayPin
                if($installation.Metadata.reviewed_raw_sha256 -cne (Get-CiBackendHelperIdentity $overlayCheckout).Raw){throw 'overlay_raw_bytes_not_preserved'}
                Restore-CiReviewedBackendHelper $overlayCheckout $installation.Metadata $installation.OriginalBytes
            } finally {[IO.File]::WriteAllText($overlaySource,$reviewedHelper,(New-Object Text.UTF8Encoding($false)))}
        }
        Assert-Case 'reviewed helper mutation fails instead of being overwritten during restore' {
            $installation=Set-CiReviewedBackendHelper $overlayCheckout $overlayController $commit $overlayPin
            [IO.File]::AppendAllText($overlayTarget,'changed')
            Expect-Code { Restore-CiReviewedBackendHelper $overlayCheckout $installation.Metadata $installation.OriginalBytes } 'reviewed_backend_helper_changed_during_checks'
            if(-not [IO.File]::ReadAllText($overlayTarget).EndsWith('changed')){throw 'unexpected_helper_mutation_overwritten'}
            [IO.File]::WriteAllText($overlayTarget,$baseHelper,(New-Object Text.UTF8Encoding($false)))
        }
        Assert-Case 'reviewed helper cannot authorize changes to any other tracked file' {
            $installation=Set-CiReviewedBackendHelper $overlayCheckout $overlayController $commit $overlayPin
            $script:overlayGitMode='other_dirty'
            try { Expect-Code { Assert-CiReviewedCheckout $overlayCheckout $installation.Metadata } 'reviewed_backend_helper_unexpected_changes' }
            finally {$script:overlayGitMode='base'}
            Restore-CiReviewedBackendHelper $overlayCheckout $installation.Metadata $installation.OriginalBytes
        }
        Assert-Case 'a matching helper needs no overlay and ordinary clean policy remains unchanged' {
            [IO.File]::WriteAllText($overlayTarget,$reviewedHelper,(New-Object Text.UTF8Encoding($false)))
            $installation=Set-CiReviewedBackendHelper $overlayCheckout $overlayController $commit $overlayPin
            if($null -ne $installation){throw 'matching_helper_was_overlaid'}
            [IO.File]::WriteAllText($overlayTarget,$baseHelper,(New-Object Text.UTF8Encoding($false)))
            Assert-CiReviewedCheckout $overlayCheckout $null
            $script:overlayGitMode='other_dirty'
            try { Expect-Code { Assert-CiReviewedCheckout $overlayCheckout $null } 'clean_checkout_left_tracked_changes' }
            finally {$script:overlayGitMode='base'}
        }
    } finally {
        Restore-Functions
        Remove-CiDisposable $overlayOwner
    }
    # Orchestration doubles emit only a generated result inside their owned temp
    # directory. They exercise finally cleanup without installing or networking.
    $script:scenario = ''
    $script:cloneCalled = $false
    $script:lastOwned = $null
    $script:topologyObserved = $false
    $transportFailure='LMWS_BACKEND_TEST '+([ordered]@{schema_version=1;kind='failure';test='test_ci_project.ConstructedCase.test_hosted_failure';category='failure'}|ConvertTo-Json -Compress)
    $transportSummary='LMWS_BACKEND_TEST '+([ordered]@{schema_version=1;kind='summary';tests=3;failures=1;errors=0;skipped=2;expected_failures=0;unexpected_successes=0;duration_seconds=73.7}|ConvertTo-Json -Compress)
    $script:cleanBackendDiagnostics=$transportFailure+"`nprivate traceback narrative`n"+$transportSummary
    function Assert-CleanSource([string]$Source, [string]$Commit) { }
    function Get-CiPorts {
        if ($script:scenario -eq 'listener') { throw 'project_port_in_use' }
        return [ordered]@{ owned_closed=$true; tcp_refused=@(8000,5173); listener_inventory='verified_no_listeners'; runtime_files_removed=$true }
    }
    function Invoke-CiGit([string]$Directory, [string[]]$Arguments) {
        if ($Arguments -contains '--is-shallow-repository') { return 'false' }
        if ($Arguments -contains '--git-common-dir') { return '.git' }
        if ($script:scenario -in @('overlay_success','overlay_checks_failure')) {
            if ($Arguments[0] -in @('rev-parse','hash-object')) { return ('a'*40) }
            if ($Arguments[0] -eq 'status') {
                if ([IO.File]::ReadAllText((Join-Path $Directory 'frontend/tests/backend-service.js')) -cne "const startupTimeout = 10000`n") { return ' M frontend/tests/backend-service.js' }
            }
        }
        return ''
    }
    function Get-CiFileLinkCount([string]$Path) {
        if ($script:scenario -eq 'hardlinks') { return 2 }
        return (& $saved['Get-CiFileLinkCount'] $Path)
    }
    function Write-CiJson([string]$Path, $Value) { }
    function Invoke-CiNative([string]$Executable, [string[]]$Arguments, [string]$Directory, [int]$Seconds=60, [string]$InputText='') {
        if ($Arguments -contains 'bundle') {
            if ($Arguments -contains 'create') {
                $script:lastOwned=Split-Path -Parent $Arguments[-2]
                [IO.File]::WriteAllText($Arguments[-2],'constructed bundle double')
                return [pscustomobject]@{ExitCode=$(if($script:scenario -eq 'bundle_create_failure'){1}else{0});Elapsed=0;Output=''}
            }
            if ($Arguments -contains 'verify') { return [pscustomobject]@{ExitCode=$(if($script:scenario -eq 'bundle_verify_failure'){1}else{0});Elapsed=0;Output=''} }
            return [pscustomobject]@{ExitCode=0;Elapsed=0;Output=($(if($script:scenario -eq 'bundle_ref_failure'){'0'*40}else{$commit})+' HEAD')}
        }
        if ($Arguments -contains 'clone') {
            $script:cloneCalled = $true
            $checkout = $Arguments[-1]
            $script:lastOwned = Split-Path -Parent $checkout
            $null = New-Item -ItemType Directory -Path $checkout
            $objects=Join-Path $checkout '.git/objects/pack'
            $null=New-Item -ItemType Directory -Path $objects -Force
            [IO.File]::WriteAllText((Join-Path $objects 'constructed-object'),'independent Git object double')
            if ($script:scenario -in @('overlay_success','overlay_checks_failure')) {
                $null=New-Item -ItemType Directory -Path (Join-Path $checkout 'frontend/tests') -Force
                [IO.File]::WriteAllText((Join-Path $checkout 'frontend/tests/backend-service.js'),"const startupTimeout = 10000`n",(New-Object Text.UTF8Encoding($false)))
            }
            if ($script:scenario -eq 'clone_failure') { return [pscustomobject]@{ ExitCode=1; Elapsed=0 } }
            return [pscustomobject]@{ ExitCode=0; Elapsed=0 }
        }
        if ($Arguments -contains 'fsck') { return [pscustomobject]@{ExitCode=$(if($script:scenario -eq 'fsck_failure'){1}else{0});Elapsed=0;Output=''} }
        $scratch=[Environment]::GetEnvironmentVariable('LMWS_CI_TEMP_ROOT','Process')
        $ownedRoot=[IO.Path]::GetFullPath((Split-Path -Parent $Directory)).TrimEnd([char[]]'\/')
        $checkoutPath=[IO.Path]::GetFullPath($Directory).TrimEnd([char[]]'\/')
        if(-not$scratch){throw 'child_scratch_missing'}
        $scratchPath=[IO.Path]::GetFullPath($scratch).TrimEnd([char[]]'\/')
        if([IO.Path]::GetFullPath((Split-Path -Parent $scratchPath)).TrimEnd([char[]]'\/')-ine$ownedRoot-or
            $scratchPath-ieq$checkoutPath-or$scratchPath.StartsWith($checkoutPath+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)-or
            $checkoutPath.StartsWith($scratchPath+[IO.Path]::DirectorySeparatorChar,[StringComparison]::OrdinalIgnoreCase)-or
            -not(Test-Path -LiteralPath (Join-Path $scratchPath '.lmw-owned-disposable') -PathType Leaf)){throw 'child_scratch_topology_invalid'}
        $script:topologyObserved=$true
        $target = Join-Path $Directory 'frontend/.cache/ci-results'
        $null = New-Item -ItemType Directory -Path $target -Force
        $payload = [ordered]@{ tested_commit=$commit; status='passed'; checks=@(); cleanup=$null; warnings=@() }
        if ($script:scenario -eq 'browser_stage') {
            if ($Arguments[-4] -cne '-Stage' -or $Arguments[-3] -cne 'browser' -or $Arguments -notcontains '-InstallDependencies' -or $Seconds -ne 900) { throw 'browser_only_stage_changed' }
        }
        if ($script:scenario -eq 'diagnostic_stage') {
            if ($Arguments[-4] -cne '-Stage' -or $Arguments[-3] -cne $script:expectedDiagnosticStage -or $Arguments -notcontains '-InstallDependencies' -or $Seconds -ne 900) { throw 'diagnostic_stage_changed' }
        }
        if ($script:scenario -in @('browser_failure','browser_outer_timeout','browser_cleanup_warning')) {
            [IO.File]::WriteAllText((Join-Path $target 'playwright-summary.json'),'constructed progress double')
            if ($script:scenario -eq 'browser_outer_timeout') { throw 'owned_command_timed_out' }
            $payload.status='failed';$payload['failure_code']='check_failed_playwright_chrome'
            if ($script:scenario -eq 'browser_cleanup_warning') { $payload.warnings=@('cleanup_unconfirmed') }
        }
        if ($script:scenario -in @('checks_failure','overlay_checks_failure')) { $payload.status='failed' }
        if ($script:scenario -in @('dns_install_failure','native_install_failure','unsafe_child_failure')) {
            $payload.status='failed'
            $payload['failure_code'] = switch ($script:scenario) {
                'dns_install_failure' { 'registry_dns_unavailable' }
                'native_install_failure' { 'owned_command_timed_out' }
                'unsafe_child_failure' { 'C:' + [char]92 + 'Users' + [char]92 + 'private' }
            }
        }
        if ($script:scenario -in @('backend_diagnostics_failure','backend_diagnostics_transport_failure')) {
            $payload.status='failed';$payload['failure_code']='check_failed_backend_tests'
        }
        [IO.File]::WriteAllText((Join-Path $target 'verification-summary.json'),($payload | ConvertTo-Json -Depth 8))
        $output=''
        if($script:scenario -eq 'backend_diagnostics_failure'){$output=$script:cleanBackendDiagnostics}
        if($script:scenario -eq 'backend_diagnostics_transport_failure'){$output=$transportFailure+"`nLMWS_BACKEND_TEST raw private output"}
        return [pscustomobject]@{ ExitCode=$(if($script:scenario -in @('checks_failure','overlay_checks_failure','dns_install_failure','native_install_failure','unsafe_child_failure','browser_failure','browser_cleanup_warning','backend_diagnostics_failure','backend_diagnostics_transport_failure')){1}else{0}); Elapsed=0; Output=$output; Error='' }
    }
    Assert-Case 'unrelated listener refused without launching or stopping processes' {
        $script:scenario = 'listener'; $script:cloneCalled = $false
        $result = Invoke-CleanCheckoutVerification $root $commit
        if ($result.status -cne 'failed' -or $script:cloneCalled) { throw 'unrelated_listener_not_refused' }
    }
    Assert-Case 'successful checkout removed' {
        $script:scenario = 'success'; $script:lastOwned = $null; $script:topologyObserved=$false
        $beforeTempRoot=[Environment]::GetEnvironmentVariable('LMWS_CI_TEMP_ROOT','Process')
        $result = Invoke-CleanCheckoutVerification $root $commit
        if ($result.status -cne 'passed' -or -not$script:topologyObserved -or [Environment]::GetEnvironmentVariable('LMWS_CI_TEMP_ROOT','Process') -cne $beforeTempRoot -or -not $script:lastOwned -or (Test-Path -LiteralPath $script:lastOwned)) { throw 'success_cleanup_failed' }
    }
    Assert-Case 'a helper pin without explicit overlay opt-in refuses before cloning' {
        $script:scenario='success';$script:cloneCalled=$false
        $result=Invoke-CleanCheckoutVerification $root $commit -ReviewedBackendHelperSha256 ('a'*64)
        if($result.status -cne 'failed' -or $result.failure_code -cne 'reviewed_backend_helper_opt_in_required' -or $script:cloneCalled){throw 'helper_overlay_was_not_explicit'}
    }
    $reviewedControllerOwner=New-CiDisposable 'lmw-ci-overlay-controller-test-' $root
    try {
        $null=New-Item -ItemType Directory -Path (Join-Path $reviewedControllerOwner.Path 'frontend/tests') -Force
        [IO.File]::WriteAllText((Join-Path $reviewedControllerOwner.Path 'frontend/tests/backend-service.js'),"const startupTimeout = 15000`n",(New-Object Text.UTF8Encoding($false)))
        $reviewedControllerPin=(Get-CiBackendHelperIdentity $reviewedControllerOwner.Path).Canonical
        function Remove-CiDisposable($Owned) {
            if ($Owned.Path -ceq $script:lastOwned) {
                $helper=Join-Path $Owned.Path 'checkout/frontend/tests/backend-service.js'
                if (-not(Test-Path -LiteralPath $helper) -or [IO.File]::ReadAllText($helper) -cne "const startupTimeout = 10000`n") { throw 'reviewed_overlay_not_restored_before_removal' }
                $script:overlayRestorationObserved=$true
            }
            & $saved['Remove-CiDisposable'] $Owned
        }
        foreach ($overlayCase in @(@{Scenario='overlay_success';Status='passed';Failure=$null},@{Scenario='overlay_checks_failure';Status='failed';Failure='clean_checkout_checks_failed'})) {
            Assert-Case ($overlayCase.Scenario + ' restores the exact helper and removes its owned checkout') {
                $script:scenario=$overlayCase.Scenario;$script:overlayRestorationObserved=$false
                $result=Invoke-CleanCheckoutVerification $root $commit -ControllerRoot $reviewedControllerOwner.Path -UseReviewedBackendHelper -ReviewedBackendHelperSha256 $reviewedControllerPin
                if ($result.status -cne $overlayCase.Status -or $result.failure_code -cne $overlayCase.Failure -or $result.backend_helper_overlay.reviewed_sha256 -cne $reviewedControllerPin -or $result.warnings -notcontains 'reviewed_backend_helper_overlay' -or -not $script:overlayRestorationObserved -or (Test-Path -LiteralPath $script:lastOwned)) { throw 'reviewed_overlay_result_or_cleanup_not_preserved' }
            }
        }
    } finally {
        Set-Item -LiteralPath 'Function:script:Remove-CiDisposable' -Value $saved['Remove-CiDisposable']
        Remove-CiDisposable $reviewedControllerOwner
    }
    Assert-Case 'browser-only checkout retains strict installations and the original command bound' {
        $script:scenario='browser_stage';$script:lastOwned=$null
        $result=Invoke-CleanCheckoutVerification $root $commit -CheckStage browser
        if ($result.status -cne 'passed' -or (Test-Path -LiteralPath $script:lastOwned)) { throw 'browser_only_checkout_not_cleaned' }
    }
    foreach ($diagnosticStage in @('startup','connection_historical')) {
        Assert-Case ($diagnosticStage + ' checkout retains fresh installations and owned cleanup') {
            $script:scenario='diagnostic_stage';$script:expectedDiagnosticStage=$diagnosticStage;$script:lastOwned=$null
            $result=Invoke-CleanCheckoutVerification $root $commit -CheckStage $diagnosticStage
            if ($result.status -cne 'passed' -or (Test-Path -LiteralPath $script:lastOwned)) { throw 'diagnostic_checkout_not_cleaned' }
        }
    }
    $browserController=New-CiDisposable 'lmw-ci-browser-controller-test-' $root
    $realReportReader=(Get-Command Read-CiBrowserReport).ScriptBlock
    try {
        function Read-CiBrowserReport([string]$Root,[string]$ControllerRoot,[string]$Interpreter,[string]$ExpectedCommit,[string]$ExpectedRunId='') {
            if (-not(Test-Path -LiteralPath $Root) -or $ExpectedCommit -cne $commit) { throw 'browser_capture_after_deletion_or_wrong_ref' }
            $script:capturedBeforeRemoval=$true
            $report=New-UnitBrowserReport;$report.status='interrupted';$report.active_test=1
            return $report
        }
        foreach($browserCase in @(@{Scenario='browser_failure';Code='check_failed_playwright_chrome'},@{Scenario='browser_outer_timeout';Code='owned_command_timed_out'})) {
            Assert-Case ($browserCase.Scenario+' retains progress before owned deletion') {
                $script:scenario=$browserCase.Scenario;$script:capturedBeforeRemoval=$false
                $result=Invoke-CleanCheckoutVerification $root $commit -BasePython 'unused.exe' -ControllerRoot $browserController.Path
                if ($result.status -cne 'failed' -or $result.failure_code -cne $browserCase.Code -or -not$script:capturedBeforeRemoval -or $result.browser_report.active_test -ne 1 -or (Test-Path -LiteralPath $script:lastOwned)) { throw 'browser_progress_or_primary_failure_lost' }
            }
        }
        Assert-Case 'inner cleanup warning is resolved only after independent outer cleanup proof' {
            $script:scenario='browser_cleanup_warning'
            $result=Invoke-CleanCheckoutVerification $root $commit -BasePython 'unused.exe' -ControllerRoot $browserController.Path
            if ($result.status -cne 'failed' -or $result.failure_code -cne 'check_failed_playwright_chrome' -or $result.warnings -contains 'cleanup_unconfirmed' -or $result.warnings -notcontains 'inner_cleanup_unconfirmed_resolved' -or -not$result.cleanup.owned_closed -or (Test-Path -LiteralPath $script:lastOwned)) { throw 'cleanup_resolution_not_proved' }
        }
        Assert-Case 'unconfirmed outer cleanup never resolves the inner warning' {
            $script:scenario='browser_cleanup_warning';$script:cleanupOwner=$null
            function Remove-CiDisposable($Owned) { $script:cleanupOwner=$Owned;throw 'controlled_cleanup_failure' }
            try {
                $result=Invoke-CleanCheckoutVerification $root $commit -BasePython 'unused.exe' -ControllerRoot $browserController.Path
                if ($result.failure_code -cne 'check_failed_playwright_chrome' -or $result.warnings -notcontains 'cleanup_unconfirmed' -or $result.warnings -contains 'inner_cleanup_unconfirmed_resolved' -or $null -ne$result.cleanup) { throw 'unconfirmed_cleanup_was_resolved' }
            } finally {
                Set-Item -LiteralPath 'Function:script:Remove-CiDisposable' -Value $saved['Remove-CiDisposable']
                if ($script:cleanupOwner -and(Test-Path -LiteralPath $script:cleanupOwner.Path)){& $saved['Remove-CiDisposable'] $script:cleanupOwner}
            }
        }
    } finally {
        Set-Item -LiteralPath 'Function:script:Read-CiBrowserReport' -Value $realReportReader
        Remove-CiDisposable $browserController
    }
    Assert-Case 'clone failure checkout removed' {
        $script:scenario = 'clone_failure'; $script:lastOwned = $null
        $result = Invoke-CleanCheckoutVerification $root $commit
        if ($result.status -cne 'failed' -or $result.failure_code -cne 'isolated_clone_failed' -or (Test-Path -LiteralPath $script:lastOwned)) { throw 'clone_failure_cleanup_failed' }
    }
    foreach ($failureCase in @(@{Scenario='bundle_create_failure';Code='isolated_bundle_create_failed'},@{Scenario='bundle_verify_failure';Code='isolated_bundle_verify_failed'},@{Scenario='bundle_ref_failure';Code='isolated_bundle_ref_mismatch'},@{Scenario='fsck_failure';Code='isolated_git_integrity_failed'},@{Scenario='hardlinks';Code='hardlinked_git_object_refused'})) {
        Assert-Case ($failureCase.Scenario + ' refuses and removes the owned checkout') {
            $script:scenario=$failureCase.Scenario;$script:lastOwned=$null
            $result=Invoke-CleanCheckoutVerification $root $commit
            if ($result.status -cne 'failed' -or $result.failure_code -cne $failureCase.Code -or -not $script:lastOwned -or (Test-Path -LiteralPath $script:lastOwned)) { throw 'bundle_failure_not_preserved_or_cleaned' }
        }
    }
    Assert-Case 'check failure checkout removed' {
        $script:scenario = 'checks_failure'; $script:lastOwned = $null
        $result = Invoke-CleanCheckoutVerification $root $commit
        if ($result.status -cne 'failed' -or $result.failure_code -cne 'clean_checkout_checks_failed' -or (Test-Path -LiteralPath $script:lastOwned)) { throw 'check_failure_cleanup_failed' }
    }
    try {
        function Write-Host { param($Object) $script:transportConsole+=([string]$Object) }
        Assert-Case 'clean checkout forwards only double-validated backend diagnostics and preserves failure' {
            $script:scenario='backend_diagnostics_failure';$script:transportConsole=@();$script:lastOwned=$null
            $result=Invoke-CleanCheckoutVerification $root $commit
            if($result.status-cne'failed'-or$result.failure_code-cne'check_failed_backend_tests'){throw 'backend_transport_changed_original_failure'}
            if(@($result.warnings).Count-ne 1-or$result.warnings-notcontains'external_controller_for_base_commit'){throw 'valid_backend_transport_added_warning'}
            if($script:transportConsole.Count-ne 2){throw 'backend_transport_line_count_changed'}
            if($script:transportConsole[0]-cne$transportFailure-or$script:transportConsole[1]-cne$transportSummary){throw 'backend_transport_safe_lines_changed'}
            if(($script:transportConsole-join"`n")-match'private'){throw 'backend_transport_forwarded_raw_narrative'}
            if(Test-Path -LiteralPath $script:lastOwned){throw 'backend_transport_checkout_not_removed'}
        }
        Assert-Case 'invalid clean-checkout diagnostic transport is atomic and cannot hide failure' {
            $script:scenario='backend_diagnostics_transport_failure';$script:transportConsole=@();$script:lastOwned=$null
            $result=Invoke-CleanCheckoutVerification $root $commit
            if($result.status-cne'failed'-or$result.failure_code-cne'check_failed_backend_tests'-or
                @($result.warnings).Count-ne 2-or$result.warnings-notcontains'external_controller_for_base_commit'-or
                $result.warnings-notcontains'backend_diagnostics_transport_rejected'-or$script:transportConsole.Count-or
                (Test-Path -LiteralPath $script:lastOwned)){throw 'invalid_backend_transport_changed_failure'}
        }
        Assert-Case 'clean-checkout transport requires scalar schema fields and rejects private arrays atomically' {
            $base=[ordered]@{schema_version=1;kind='failure';test='test_ci_project.ConstructedCase.test_hosted_failure';category='failure'}
            foreach($change in @(@{Field='schema_version';Value=@(1,2)},@{Field='kind';Value=@('failure','PRIVATE_SECRET')},@{Field='category';Value=@('failure','PRIVATE_SECRET')})){
                $invalid=[ordered]@{};foreach($field in $base.Keys){$invalid[$field]=$base[$field]};$invalid[$change.Field]=$change.Value
                $invalidLine='LMWS_BACKEND_TEST '+($invalid|ConvertTo-Json -Compress)
                $script:transportConsole=@();Expect-Code {Write-CiChildBackendDiagnostics ($invalidLine+"`n"+$transportSummary)}'backend_diagnostics_transport_rejected'
                if($script:transportConsole.Count){throw 'array_backend_transport_was_printed'}
            }
        }
        Assert-Case 'clean-checkout transport requires exactly eight retained identities above the cap' {
            $records=@(1..8|ForEach-Object{'LMWS_BACKEND_TEST '+([ordered]@{schema_version=1;kind='failure';test=('test_ci_project.ConstructedCase.test_case_'+$_);category='failure'}|ConvertTo-Json -Compress)})
            $summaryLine='LMWS_BACKEND_TEST '+([ordered]@{schema_version=1;kind='summary';tests=9;failures=9;errors=0;skipped=0;expected_failures=0;unexpected_successes=0;duration_seconds=73.7}|ConvertTo-Json -Compress)
            $script:transportConsole=@();Write-CiChildBackendDiagnostics (($records+$summaryLine)-join"`n")
            if($script:transportConsole.Count-ne 9-or$script:transportConsole[-1]-cne$summaryLine){throw 'capped_backend_transport_changed'}
            foreach($insufficient in @(@($records[0..6])+$summaryLine,@($summaryLine))){
                $script:transportConsole=@();Expect-Code {Write-CiChildBackendDiagnostics ($insufficient-join"`n")}'backend_diagnostics_transport_rejected'
                if($script:transportConsole.Count){throw 'insufficient_backend_transport_was_printed'}
            }
        }
    } finally { Remove-Item -LiteralPath Function:script:Write-Host }
    foreach ($childCase in @(@{Scenario='dns_install_failure';Code='registry_dns_unavailable'},@{Scenario='native_install_failure';Code='owned_command_timed_out'},@{Scenario='unsafe_child_failure';Code='clean_checkout_checks_failed'})) {
        Assert-Case ($childCase.Scenario + ' preserves a safe failure and removes the owned checkout') {
            $script:scenario=$childCase.Scenario; $script:lastOwned=$null
            $result=Invoke-CleanCheckoutVerification $root $commit
            if ($result.status -cne 'failed' -or $result.failure_code -cne $childCase.Code -or -not $script:lastOwned -or (Test-Path -LiteralPath $script:lastOwned)) { throw 'child_failure_not_safely_preserved_and_cleaned' }
        }
    }
    Assert-Case 'cleanup failure cannot replace a classified child DNS failure' {
        $script:scenario='dns_install_failure'; $script:cleanupOwner=$null
        function Remove-CiDisposable($Owned) { $script:cleanupOwner=$Owned; throw 'controlled_cleanup_failure' }
        try {
            $result=Invoke-CleanCheckoutVerification $root $commit
            if ($result.status -cne 'failed' -or $result.failure_code -cne 'registry_dns_unavailable' -or $result.warnings -notcontains 'clean_checkout_cleanup_unconfirmed' -or $null -ne $result.cleanup) { throw 'classified_failure_or_cleanup_failure_was_hidden' }
        } finally {
            Set-Item -LiteralPath 'Function:script:Remove-CiDisposable' -Value $saved['Remove-CiDisposable']
            if ($script:cleanupOwner -and (Test-Path -LiteralPath $script:cleanupOwner.Path)) { & $saved['Remove-CiDisposable'] $script:cleanupOwner }
        }
    }
    Assert-Case 'failed checkout cleanup preserves the original failure and clears evidence' {
        $script:scenario='checks_failure';$script:cleanupOwner=$null
        function Remove-CiDisposable($Owned) { $script:cleanupOwner=$Owned; throw 'controlled_cleanup_failure' }
        try {
            $result=Invoke-CleanCheckoutVerification $root $commit
            if ($result.status -cne 'failed' -or $result.failure_code -cne 'clean_checkout_checks_failed' -or $result.warnings -notcontains 'clean_checkout_cleanup_unconfirmed' -or $null -ne $result.cleanup) { throw 'checkout_cleanup_failure_was_hidden' }
        } finally {
            Set-Item -LiteralPath 'Function:script:Remove-CiDisposable' -Value $saved['Remove-CiDisposable']
            if ($script:cleanupOwner -and (Test-Path -LiteralPath $script:cleanupOwner.Path)) { & $saved['Remove-CiDisposable'] $script:cleanupOwner }
        }
    }
    Assert-Case 'cleanup failure after passing checks never becomes a pass' {
        $script:scenario='success';$script:cleanupOwner=$null
        function Remove-CiDisposable($Owned) { $script:cleanupOwner=$Owned; throw 'controlled_cleanup_failure' }
        try {
            $result=Invoke-CleanCheckoutVerification $root $commit
            if ($result.status -cne 'failed' -or $result.failure_code -cne 'clean_checkout_cleanup_unconfirmed' -or $null -ne $result.cleanup) { throw 'successful_checks_hid_cleanup_failure' }
        } finally {
            Set-Item -LiteralPath 'Function:script:Remove-CiDisposable' -Value $saved['Remove-CiDisposable']
            if ($script:cleanupOwner -and (Test-Path -LiteralPath $script:cleanupOwner.Path)) { & $saved['Remove-CiDisposable'] $script:cleanupOwner }
        }
    }
    Assert-Case 'final port failure preserves the original check failure' {
        $script:scenario='checks_failure';$script:portCalls=0
        function Get-CiPorts {
            $script:portCalls++
            if ($script:portCalls -gt 1) { throw 'controlled_final_port_failure' }
            return [ordered]@{owned_closed=$true;tcp_refused=@(8000,5173);listener_inventory='verified_no_listeners';runtime_files_removed=$true}
        }
        $result=Invoke-CleanCheckoutVerification $root $commit
        if ($result.status -cne 'failed' -or $result.failure_code -cne 'clean_checkout_checks_failed' -or $result.warnings -notcontains 'clean_checkout_ports_unconfirmed' -or $null -ne $result.cleanup -or (Test-Path -LiteralPath $script:lastOwned)) { throw 'final_port_failure_was_hidden' }
    }
    Restore-Functions
    . (Join-Path $root 'scripts/run-checks.ps1') -Root $root -Stage backend
    function Invoke-CiNative { throw 'owned_command_timed_out' }
    function Write-CiJson([string]$Path, $Value) { }
    Assert-Case 'native failure records the failed check' {
        $summary = [ordered]@{ checks=@(); warnings=@() }
        Expect-Code { Invoke-VerificationStep 'controlled_native_failure' 'unused.exe' @() $root 1 } 'owned_command_timed_out'
        if ($summary.checks.Count -ne 1 -or $summary.checks[0].status -cne 'failed' -or $summary.checks[0].exit_code -ne -1 -or $summary.checks[0].elapsed_seconds -lt 0) { throw 'failed_native_check_not_recorded' }
    }
    $realReportReader=(Get-Command Read-CiBrowserReport).ScriptBlock
    $runnerOwner=New-CiDisposable 'lmw-ci-browser-step-test-' $root
    $priorRunnerRootPath=$rootPath
    $sourceBrowserLog=Join-Path $root 'frontend/.cache/ci-raw/playwright_chrome.log'
    $sourceBrowserLogBefore=$null
    if(Test-Path -LiteralPath $sourceBrowserLog){$sourceBrowserLogBefore=(Get-FileHash -LiteralPath $sourceBrowserLog -Algorithm SHA256).Hash}
    try {
        $rootPath=$runnerOwner.Path
        function Read-CiBrowserReport {
            $report=New-UnitBrowserReport;$report.status='running';$report.active_test=1
            return $report
        }
        Assert-Case 'native browser timeout retains active progress without replacing its failure' {
            $summary=[ordered]@{tested_commit=$commit;checks=@();warnings=@();browser_report=$null}
            Expect-Code { Invoke-VerificationStep 'playwright_chrome' 'unused.exe' @() $root 330 } 'owned_command_timed_out'
            if ($summary.checks.Count -ne 1 -or $summary.checks[0].status -cne 'failed' -or $summary.browser_report.active_test -ne 1) { throw 'native_browser_timeout_progress_lost' }
        }
        function Invoke-CiNative { return [pscustomobject]@{ExitCode=1;Output='ENOTFOUND from a browser fixture';Error='';Elapsed=0;OwnedClosed=$true} }
        Assert-Case 'browser failure text cannot be misclassified as a registry failure' {
            $summary=[ordered]@{tested_commit=$commit;checks=@();warnings=@();browser_report=$null}
            Expect-Code { Invoke-VerificationStep 'playwright_chrome' 'unused.exe' @() $root 330 } 'check_failed_playwright_chrome'
            if ($summary.checks[0].status -cne 'failed' -or $summary.browser_report.active_test -ne 1) { throw 'browser_failure_was_hidden' }
        }
    } finally {
        $rootPath=$priorRunnerRootPath
        Set-Item -LiteralPath 'Function:script:Read-CiBrowserReport' -Value $realReportReader
        Remove-CiDisposable $runnerOwner
    }
    Assert-Case 'mocked browser steps preserve existing source-run diagnostics' {
        $after=$null
        if(Test-Path -LiteralPath $sourceBrowserLog){$after=(Get-FileHash -LiteralPath $sourceBrowserLog -Algorithm SHA256).Hash}
        if($after -cne $sourceBrowserLogBefore){throw 'unit_browser_log_not_isolated'}
    }
    $tokens = $null; $errors = $null
    $runnerAst = [Management.Automation.Language.Parser]::ParseFile((Join-Path $root 'scripts/run-checks.ps1'),[ref]$tokens,[ref]$errors)
    if ($errors.Count) { throw 'runner_parse_failed' }
    Assert-Case 'browser invocation preserves Chrome suite deadlines and adds only the reporter' {
        $browserAst=$runnerAst.Find({param($node)
            $node -is [Management.Automation.Language.CommandAst] -and
            $node.GetCommandName() -ceq 'Invoke-VerificationStep' -and
            $node.Extent.Text -match "^Invoke-VerificationStep 'playwright_chrome' "
        },$true)
        if ($null -eq $browserAst) { throw 'browser_command_missing' }
        $realStep=(Get-Command Invoke-VerificationStep).ScriptBlock
        $priorNode=$node;$priorNpm=$npmCli
        try {
            $node='node.exe';$npmCli='npm-cli.js';$script:browserInvocation=$null
            function Invoke-VerificationStep([string]$Name,[string]$Executable,[string[]]$Arguments,[string]$Directory,[int]$Seconds=60) {
                $script:browserInvocation=@{Name=$Name;Executable=$Executable;Arguments=$Arguments;Directory=$Directory;Seconds=$Seconds}
            }
            & ([scriptblock]::Create($browserAst.Extent.Text))
            $expected=@($npmCli,'run','test:connection','--','--global-timeout=300000','--reporter',(Join-Path $controller 'scripts/playwright-reporter.cjs'))
            $call=$script:browserInvocation
            if ($null -eq $call -or $call.Seconds -ne 330 -or $call.Executable -cne $node -or $call.Directory -cne (Join-Path $rootPath 'frontend') -or ($call.Arguments -join "`n") -cne ($expected -join "`n")) { throw 'browser_command_or_deadline_changed' }
        } finally {
            $node=$priorNode;$npmCli=$priorNpm
            Set-Item -LiteralPath 'Function:script:Invoke-VerificationStep' -Value $realStep
        }
    }
    Assert-Case 'affected connection and historical selection retains every existing deadline' {
        $focusedAst=$runnerAst.Find({param($item)
            $item -is [Management.Automation.Language.CommandAst] -and
            $item.GetCommandName() -ceq 'Invoke-VerificationStep' -and
            $item.Extent.Text -match "^Invoke-VerificationStep 'playwright_chrome' " -and
            $item.Extent.Text -match "'connection.spec.js','historical-backtest.spec.js'"
        },$true)
        if ($null -eq $focusedAst) { throw 'focused_browser_command_missing' }
        $realStep=(Get-Command Invoke-VerificationStep).ScriptBlock
        try {
            $script:focusedInvocation=$null
            function Invoke-VerificationStep([string]$Name,[string]$Executable,[string[]]$Arguments,[string]$Directory,[int]$Seconds=60) {
                $script:focusedInvocation=@{Arguments=$Arguments;Seconds=$Seconds}
            }
            & ([scriptblock]::Create($focusedAst.Extent.Text))
            $expected=@($npmCli,'run','test:connection','--','connection.spec.js','historical-backtest.spec.js','--global-timeout=300000','--reporter',(Join-Path $controller 'scripts/playwright-reporter.cjs'))
            if ($script:focusedInvocation.Seconds -ne 330 -or ($script:focusedInvocation.Arguments -join "`n") -cne ($expected -join "`n")) { throw 'focused_browser_deadline_or_selection_changed' }
        } finally { Set-Item -LiteralPath 'Function:script:Invoke-VerificationStep' -Value $realStep }
    }
    Assert-Case 'standalone startup observation is separately bounded and uses the selected checkout' {
        $probeAst=$runnerAst.Find({param($item)
            $item -is [Management.Automation.Language.CommandAst] -and
            $item.GetCommandName() -ceq 'Invoke-VerificationStep' -and
            $item.Extent.Text -match "^Invoke-VerificationStep 'backend_startup_probe' "
        },$true)
        if ($null -eq $probeAst) { throw 'startup_probe_command_missing' }
        $realStep=(Get-Command Invoke-VerificationStep).ScriptBlock
        try {
            $script:probeInvocation=$null
            function Invoke-VerificationStep([string]$Name,[string]$Executable,[string[]]$Arguments,[string]$Directory,[int]$Seconds=60) {
                $script:probeInvocation=@{Arguments=$Arguments;Directory=$Directory;Seconds=$Seconds}
            }
            & ([scriptblock]::Create($probeAst.Extent.Text))
            if ($script:probeInvocation.Seconds -ne 180 -or $script:probeInvocation.Directory -cne (Join-Path $rootPath 'frontend') -or ($script:probeInvocation.Arguments -join "`n") -cne (@((Join-Path $controller 'scripts/probe-backend-startup.cjs'),$rootPath) -join "`n")) { throw 'startup_probe_context_or_bound_changed' }
        } finally { Set-Item -LiteralPath 'Function:script:Invoke-VerificationStep' -Value $realStep }
    }
    Assert-Case 'Python lock installation retains exact official bounded quiet flags' {
        $installAst=$runnerAst.Find({param($node)
            $node -is [Management.Automation.Language.CommandAst] -and
            $node.GetCommandName() -ceq 'Invoke-VerificationStep' -and
            $node.Extent.Text -match "^Invoke-VerificationStep 'install_python_lock' "
        },$true)
        if ($null -eq $installAst) { throw 'lock_install_command_missing' }
        $realStep=(Get-Command Invoke-VerificationStep).ScriptBlock
        try {
            $script:installInvocation=$null
            function Invoke-VerificationStep([string]$Name,[string]$Executable,[string[]]$Arguments,[string]$Directory,[int]$Seconds=60) {
                $script:installInvocation=@{Name=$Name;Executable=$Executable;Arguments=$Arguments;Directory=$Directory;Seconds=$Seconds}
            }
            & ([scriptblock]::Create($installAst.Extent.Text))
            $call=$script:installInvocation
            $expected=@('-X','utf8','-B','-m','pip','--isolated','install','--disable-pip-version-check','--no-input','--only-binary=:all:','--no-cache-dir','--index-url','https://pypi.org/simple','--timeout','5','--retries','0','-r',(Join-Path $rootPath 'backend/requirements.lock.txt'))
            if ($null -eq $call -or $call.Seconds -ne 600 -or $call.Executable -cne $python -or $call.Directory -cne $rootPath -or ($call.Arguments -join "`n") -cne ($expected -join "`n")) { throw 'lock_install_flags_or_bound_changed' }
        } finally { Set-Item -LiteralPath 'Function:script:Invoke-VerificationStep' -Value $realStep }
    }
    Assert-Case 'backend tests retain their selection, offline runner, cwd and bound with diagnostics' {
        $backendAst=$runnerAst.Find({param($item)
            $item -is [Management.Automation.Language.CommandAst] -and
            $item.GetCommandName() -ceq 'Invoke-VerificationStep' -and
            $item.Extent.Text -match "^Invoke-VerificationStep 'backend_tests' "
        },$true)
        if ($null -eq $backendAst) { throw 'backend_tests_command_missing' }
        $realStep=(Get-Command Invoke-VerificationStep).ScriptBlock
        try {
            $script:backendInvocation=$null
            function Invoke-VerificationStep([string]$Name,[string]$Executable,[string[]]$Arguments,[string]$Directory,[int]$Seconds=60) {
                $script:backendInvocation=@{Name=$Name;Executable=$Executable;Arguments=$Arguments;Directory=$Directory;Seconds=$Seconds}
            }
            & ([scriptblock]::Create($backendAst.Extent.Text))
            $expected=@('-X','utf8','-B','-m','unittest','discover','-s','tests','-v')
            $call=$script:backendInvocation
            if ($null -eq $call -or $call.Seconds -ne 600 -or $call.Executable -cne $python -or
                $call.Directory -cne (Join-Path $rootPath 'backend') -or ($call.Arguments -join "`n") -cne ($expected -join "`n")) {
                throw 'backend_checks_context_or_bound_changed'
            }
        } finally { Set-Item -LiteralPath 'Function:script:Invoke-VerificationStep' -Value $realStep }
    }
    Assert-Case 'frontend checks retain their selection, offline runner, cwd and bound with the sanitized reporter' {
        $frontendAst=$runnerAst.Find({param($item)
            $item -is [Management.Automation.Language.CommandAst] -and
            $item.GetCommandName() -ceq 'Invoke-VerificationStep' -and
            $item.Extent.Text -match "^Invoke-VerificationStep 'frontend_checks' "
        },$true)
        if ($null -eq $frontendAst) { throw 'frontend_checks_command_missing' }
        $realStep=(Get-Command Invoke-VerificationStep).ScriptBlock
        try {
            $script:frontendInvocation=$null; $checks=@('constructed-one.test.js','constructed-two.test.js')
            function Invoke-VerificationStep([string]$Name,[string]$Executable,[string[]]$Arguments,[string]$Directory,[int]$Seconds=60) {
                $script:frontendInvocation=@{Arguments=$Arguments;Directory=$Directory;Seconds=$Seconds}
            }
            & ([scriptblock]::Create($frontendAst.Extent.Text))
            $expected=@('--experimental-vm-modules','--test','--test-reporter',([System.Uri](Join-Path $controller 'scripts/node-test-reporter.cjs')).AbsoluteUri)+$checks
            if ($script:frontendInvocation.Seconds -ne 180 -or $script:frontendInvocation.Directory -cne (Join-Path $rootPath 'frontend') -or
                ($script:frontendInvocation.Arguments -join "`n") -cne ($expected -join "`n")) { throw 'frontend_checks_context_or_bound_changed' }
        } finally { Set-Item -LiteralPath 'Function:script:Invoke-VerificationStep' -Value $realStep }
    }
    $nodeSummary=[ordered]@{schema_version=1;kind='summary';tests=2;passed=1;failed=1;cancelled=0;skipped=0;todo=0;duration_ms=12}
    $nodeFailure=[ordered]@{schema_version=1;kind='failure';test='Constructed failing check';file='frontend/checks/constructed.test.js';line=7;duration_ms=3;category='assertion';message='Expected constructed value';details='AssertionError: Expected constructed value'}
    function Node-Line($Value) { return 'LMWS_NODE_TEST '+($Value|ConvertTo-Json -Depth 4 -Compress) }
    $failureRule=('='*70)-join'';$summaryRule=('-'*70)-join''
    $backendDiagnostic=@(
        $failureRule,
        'FAIL: test_constructed_failure (test_ci_project.ConstructedCase.test_constructed_failure)',
        'Traceback (most recent call last):',
        ('  File "C:'+[char]92+'private'+[char]92+'test.py", line 1'),
        ('Auth'+'orization: Bearer constructed-private'),
        'https://example.invalid/private',
        'provider_payload={private}',
        'AssertionError: arbitrary private narrative',
        $failureRule,
        'ERROR: test_constructed_error (test_ci_offline.ConstructedCase.test_constructed_error)',
        'RuntimeError: NODE_OPTIONS=private',
        $summaryRule,
        'Ran 3 tests in 69.172s',
        '',
        'FAILED (failures=1, errors=1, skipped=1)'
    )-join"`n"
    try {
        function Write-Host { param($Object) $script:consoleLines+=([string]$Object) }
        Assert-Case 'sanitized backend identities and final counts reach the console without raw narrative' {
            $script:consoleLines=@()
            Write-CiBackendDiagnostics $backendDiagnostic
            if ($script:consoleLines.Count -ne 3) { throw 'backend_failure_diagnostic_count_changed' }
            $rows=@($script:consoleLines|ForEach-Object{
                if(-not $_.StartsWith('LMWS_BACKEND_TEST ')){throw 'backend_failure_prefix_changed'}
                $_.Substring(18)|ConvertFrom-Json
            })
            if ($rows[0].test -cne 'test_ci_project.ConstructedCase.test_constructed_failure' -or $rows[0].category -cne 'failure' -or
                $rows[1].test -cne 'test_ci_offline.ConstructedCase.test_constructed_error' -or $rows[1].category -cne 'error' -or
                $rows[2].tests -ne 3 -or $rows[2].failures -ne 1 -or $rows[2].errors -ne 1 -or $rows[2].skipped -ne 1 -or
                $rows[2].duration_seconds -ne 69.172) { throw 'backend_failure_diagnostic_changed' }
            $printed=$script:consoleLines-join"`n"
            if($printed -match '(?i)private|bearer|https?://|provider_payload|assertionerror|runtimeerror|file ["'']|NODE_OPTIONS'){throw 'backend_private_narrative_forwarded'}
        }
        Assert-Case 'backend diagnostics retain at most eight identities and the complete final counts' {
            $many=@()
            foreach($index in 1..9){$many+=$failureRule;$many+=('FAIL: test_case_'+$index+' (test_ci_project.ConstructedCase.test_case_'+$index+')')}
            $many+=$summaryRule;$many+='Ran 9 tests in 1.250s';$many+='';$many+='FAILED (failures=9)'
            $script:consoleLines=@();Write-CiBackendDiagnostics ($many-join"`n")
            if($script:consoleLines.Count-ne 9){throw 'backend_diagnostic_bound_changed'}
            $last=$script:consoleLines[-1].Substring(18)|ConvertFrom-Json
            if($last.kind-cne'summary'-or$last.tests-ne 9-or$last.failures-ne 9){throw 'backend_bounded_summary_changed'}
        }
        Assert-Case 'backend diagnostic validation is atomic and rejects malformed or inconsistent summaries' {
            $invalid=@(
                ($backendDiagnostic-replace 'failures=1, errors=1, skipped=1','failures=1, errors=1, retries=1'),
                ($backendDiagnostic-replace 'Ran 3 tests in 69\.172s','Ran 3 tests in 601.000s'),
                ($backendDiagnostic-replace 'test_ci_project\.ConstructedCase\.test_constructed_failure','test_ci_project.ConstructedCase.changed_method'),
                ($backendDiagnostic-replace 'FAILED \(failures=1, errors=1, skipped=1\)',''),
                ($backendDiagnostic+"`nFAILED (failures=1, errors=1, skipped=1)")
            )
            foreach($bad in $invalid){
                $script:consoleLines=@();Expect-Code {Write-CiBackendDiagnostics $bad}'backend_diagnostics_rejected'
                if($script:consoleLines.Count){throw 'unvalidated_backend_diagnostic_was_printed'}
            }
        }
        Assert-Case 'sanitized Node failure and final counts reach the console without raw output' {
            $script:consoleLines=@()
            Write-CiFrontendDiagnostics ((Node-Line $nodeFailure)+"`n"+(Node-Line $nodeSummary))
            if ($script:consoleLines.Count -ne 2 -or $script:consoleLines[0] -cne (Node-Line $nodeFailure)) { throw 'frontend_failure_diagnostic_missing' }
        }
        Assert-Case 'frontend diagnostic validation is atomic and rejects private narrative and unknown fields' {
            foreach ($bad in @('raw test stdout',(Node-Line $nodeFailure)+"`nraw stderr",(Node-Line $nodeFailure))) {
                $script:consoleLines=@()
                Expect-Code { Write-CiFrontendDiagnostics $bad } 'frontend_diagnostics_rejected'
                if ($script:consoleLines.Count) { throw 'unvalidated_diagnostic_was_printed' }
            }
            foreach ($field in @('message','details','test')) {
                foreach ($value in @(('C:'+ [char]92 +'private'),('Auth'+'orization: Bearer constructed'),'NODE_OPTIONS=private','https://example.invalid/',('ghp_'+('x'*30)))) {
                    $bad=[ordered]@{}; foreach($key in $nodeFailure.Keys){$bad[$key]=$nodeFailure[$key]}; $bad[$field]=$value
                    Expect-Code { Write-CiFrontendDiagnostics ((Node-Line $bad)+"`n"+(Node-Line $nodeSummary)) } 'frontend_diagnostics_rejected'
                }
            }
            $bad=[ordered]@{};foreach($key in $nodeFailure.Keys){$bad[$key]=$nodeFailure[$key]};$bad.environment='private'
            Expect-Code { Write-CiFrontendDiagnostics ((Node-Line $bad)+"`n"+(Node-Line $nodeSummary)) } 'frontend_diagnostics_rejected'
        }
        Assert-Case 'frontend diagnostics require bounded final counts and at most eight failures' {
            $bad=[ordered]@{};foreach($key in $nodeSummary.Keys){$bad[$key]=$nodeSummary[$key]};$bad.passed=2
            Expect-Code { Write-CiFrontendDiagnostics (Node-Line $bad) } 'frontend_diagnostics_rejected'
            Expect-Code { Write-CiFrontendDiagnostics (((1..9|ForEach-Object{Node-Line $nodeFailure})+(Node-Line $nodeSummary))-join "`n") } 'frontend_diagnostics_rejected'
        }
    } finally { Remove-Item -LiteralPath Function:script:Write-Host }
    $diagnosticOwner=New-CiDisposable 'lmw-ci-install-diagnostic-test-' $root
    $priorRootPath=$rootPath
    $priorNative=(Get-Command Invoke-CiNative).ScriptBlock
    try {
        $rootPath=$diagnosticOwner.Path
        function Invoke-CiNative([string]$Executable,[string[]]$Arguments,[string]$Directory,[int]$Seconds=60) {
            if ($Arguments -contains '-c') {
                $script:dnsCalls++
                if ($Executable -cne $python -or $Directory -cne $root -or $Seconds -ne 15 -or ($Arguments[0..3] -join ' ') -cne '-X utf8 -B -c' -or $Arguments[-1] -notmatch 'socket.getaddrinfo\("pypi.org", 443') { throw 'dns_diagnostic_invocation_changed' }
                if ($script:dnsScenario -eq 'probe_throws') { throw 'owned_command_timed_out' }
                if ($script:dnsScenario -eq 'dns_failure') { return [pscustomobject]@{ExitCode=1;Output='registry_dns_unavailable'} }
                if ($script:dnsScenario -eq 'invalid_probe') { return [pscustomobject]@{ExitCode=2;Output='registry_dns_diagnostic_unavailable'} }
                return [pscustomobject]@{ExitCode=0;Output='registry_dns_available'}
            }
            $script:installCalls++
            return [pscustomobject]@{ExitCode=$(if($script:dnsScenario -eq 'success'){0}else{1});Output='';Error='ERROR: No matching distribution found for a locked package';Elapsed=0;OwnedClosed=$true}
        }
        Assert-Case 'successful Python lock installation makes no DNS diagnostic or retry' {
            $script:dnsScenario='success'; $script:dnsCalls=0; $script:installCalls=0
            $summary=[ordered]@{checks=@();warnings=@()}
            $result=Invoke-VerificationStep 'install_python_lock' $python @('-m','pip') $root 600
            if ($result.ExitCode -ne 0 -or $summary.checks.Count -ne 1 -or $summary.checks[0].status -cne 'passed' -or $script:dnsCalls -ne 0 -or $script:installCalls -ne 1) { throw 'successful_install_was_probed_or_retried' }
        }
        foreach ($dnsCase in @(@{Scenario='dns_failure';Code='registry_dns_unavailable';Warn=$false},@{Scenario='dns_available';Code='check_failed_install_python_lock';Warn=$false},@{Scenario='probe_throws';Code='check_failed_install_python_lock';Warn=$true},@{Scenario='invalid_probe';Code='check_failed_install_python_lock';Warn=$true})) {
            Assert-Case ($dnsCase.Scenario + ' does not hide or retry the failed Python installation') {
                $script:dnsScenario=$dnsCase.Scenario; $script:dnsCalls=0; $script:installCalls=0
                $summary=[ordered]@{checks=@();warnings=@()}
                Expect-Code { Invoke-VerificationStep 'install_python_lock' $python @('-m','pip') $root 600 } $dnsCase.Code
                if ($summary.checks.Count -ne 1 -or $summary.checks[0].status -cne 'failed' -or $summary.checks[0].exit_code -ne 1 -or $script:dnsCalls -ne 1 -or $script:installCalls -ne 1 -or (($summary.warnings -contains 'registry_dns_diagnostic_unavailable') -ne $dnsCase.Warn)) { throw 'install_failure_diagnostic_or_original_failure_changed' }
            }
        }
        function Invoke-CiNative {
            return [pscustomobject]@{ExitCode=$script:frontendExit;Output=$script:frontendOutput;Error='unretained stderr';Elapsed=1;OwnedClosed=$true}
        }
        Assert-Case 'backend failure diagnostics retain the real nonzero exit and never retry' {
            $priorHost=(Get-Command Write-Host).ScriptBlock
            try {
                function Write-Host { param($Object) $script:backendConsole+=([string]$Object) }
                $script:frontendExit=1;$script:frontendOutput='unretained stdout';$script:backendConsole=@();$script:nativeCalls=0
                function Invoke-CiNative {$script:nativeCalls++;return [pscustomobject]@{ExitCode=1;Output=$script:frontendOutput;Error=$backendDiagnostic;Elapsed=1;OwnedClosed=$true}}
                $summary=[ordered]@{checks=@();warnings=@()}
                Expect-Code {Invoke-VerificationStep 'backend_tests' $python @('-m','unittest') $root 600}'check_failed_backend_tests'
                if($script:nativeCalls-ne 1-or$summary.checks.Count-ne 1-or$summary.checks[0].exit_code-ne 1-or
                    $summary.checks[0].status-cne'failed'-or$summary.warnings.Count-or$script:backendConsole.Count-ne 3){throw 'backend_failure_was_hidden_or_retried'}
            } finally {Set-Item -LiteralPath 'Function:script:Write-Host' -Value $priorHost}
        }
        Assert-Case 'missing backend diagnostics cannot hide the original failure' {
            $script:nativeCalls=0
            function Invoke-CiNative {$script:nativeCalls++;return [pscustomobject]@{ExitCode=1;Output='';Error='raw traceback only';Elapsed=1;OwnedClosed=$true}}
            $summary=[ordered]@{checks=@();warnings=@()}
            Expect-Code {Invoke-VerificationStep 'backend_tests' $python @('-m','unittest') $root 600}'check_failed_backend_tests'
            if($script:nativeCalls-ne 1-or$summary.checks[0].exit_code-ne 1-or$summary.warnings-ne'backend_diagnostics_rejected'){throw 'missing_backend_diagnostic_changed_failure'}
        }
        Assert-Case 'frontend failure diagnostics retain the real nonzero exit and never retry' {
            $script:frontendExit=1; $script:frontendOutput=(Node-Line $nodeFailure)+"`n"+(Node-Line $nodeSummary)
            $summary=[ordered]@{checks=@();warnings=@()}
            Expect-Code { Invoke-VerificationStep 'frontend_checks' $node @('--test') $root 180 } 'check_failed_frontend_checks'
            if ($summary.checks.Count -ne 1 -or $summary.checks[0].exit_code -ne 1 -or $summary.checks[0].status -cne 'failed' -or $summary.warnings.Count) { throw 'frontend_failure_was_hidden' }
        }
        Assert-Case 'missing frontend diagnostics cannot hide an original failure or produce a pass' {
            $script:frontendOutput=''
            foreach ($exit in @(1,0)) {
                $script:frontendExit=$exit; $summary=[ordered]@{checks=@();warnings=@()}
                $expected='check_failed_frontend_checks';if($exit -eq 0){$expected='frontend_diagnostics_rejected'}
                Expect-Code { Invoke-VerificationStep 'frontend_checks' $node @('--test') $root 180 } $expected
                if ($summary.warnings -notcontains 'frontend_diagnostics_rejected') { throw 'missing_diagnostics_not_reported' }
            }
        }
    } finally {
        $rootPath=$priorRootPath
        Set-Item -LiteralPath 'Function:script:Invoke-CiNative' -Value $priorNative
        Remove-CiDisposable $diagnosticOwner
    }
    $cleanupTry = $runnerAst.Find({ param($node)
        $node -is [Management.Automation.Language.TryStatementAst] -and
        $node.Body.Extent.Text -match 'Assert-CiRuntimePreserved' -and $node.CatchClauses.Count -eq 1
    }, $true)
    if ($null -eq $cleanupTry) { throw 'runner_cleanup_block_missing' }
    $cleanupCheck = [scriptblock]::Create($cleanupTry.Extent.Text)
    $runtimeBefore = @{}
    function Assert-CiRuntimePreserved { throw 'preexisting_runtime_changed' }
    Assert-Case 'cleanup failure retains the original failure and clears stale evidence' {
        $summary = [ordered]@{ status='failed'; failure_code='owned_command_timed_out'; warnings=@(); cleanup=@{tcp_refused=@(8000,5173)} }
        & $cleanupCheck
        if ($summary.failure_code -cne 'owned_command_timed_out' -or $summary.warnings -notcontains 'cleanup_unconfirmed' -or $null -ne $summary.cleanup) { throw 'original_failure_not_preserved' }
    }
    Assert-Case 'cleanup failure without an earlier failure remains a failure' {
        $summary = [ordered]@{ status='passed'; failure_code=$null; warnings=@(); cleanup=@{tcp_refused=@(8000,5173)} }
        & $cleanupCheck
        if ($summary.status -cne 'failed' -or $summary.failure_code -cne 'cleanup_unconfirmed' -or $null -ne $summary.cleanup) { throw 'cleanup_failure_not_reported' }
    }
} finally { Restore-Functions; Restore-CiOffline }
Write-Output ('Verifier checks passed: ' + $script:passed)
