#requires -Version 5.1
[CmdletBinding()]
param(
    [string]$Root = (Get-Location).Path,
    [ValidateSet('preservation','backend','frontend','startup','connection_historical','browser','cleanup','all')][string]$Stage = 'all',
    [switch]$InstallDependencies,
    [switch]$RequirePrivateDataAbsent,
    [string]$BasePython = ''
)
$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2
. (Join-Path $PSScriptRoot 'ci-common.ps1')
$controller = Split-Path -Parent $PSScriptRoot
$rootPath = [IO.Path]::GetFullPath($Root)
$resultPath = Join-Path $rootPath 'frontend/.cache/ci-results/verification-summary.json'
$cleanupPath = Join-Path $rootPath 'frontend/.cache/ci-results/cleanup-summary.json'
$summary = [ordered]@{ schema_version=1; status='failed'; stage=$Stage; tested_commit='unverified'; checks=@();
    cleanup=$null; failure_code=$null; error_category=$null; warnings=@(); browser_report=$null }
$python = Join-Path $rootPath 'backend/.venv/Scripts/python.exe'
$node = $null; $npmCli = $null
$runtimeBefore = $null
$previousFailed = $false

function Update-CiBrowserReport {
    try {
        $report = Read-CiBrowserReport $rootPath $controller $python $summary.tested_commit $env:LMWS_BROWSER_RUN_ID
        if ($null -eq $report) { $summary.warnings += 'browser_progress_unavailable' }
        else { $summary.browser_report = $report }
    } catch { $summary.warnings += 'browser_progress_rejected' }
}

function Write-CiBackendDiagnostics([string]$Output) {
    # unittest writes its verbose result to stderr. Retain only strict test
    # identities and final numeric counts; never forward traceback narrative.
    try {
        if ($null -eq $Output -or $Output.Length -gt 1048576) { throw 'backend_diagnostics_rejected' }
        $lines = @($Output -split '\r?\n')
        if ($lines.Count -gt 20000) { throw 'backend_diagnostics_rejected' }
        $failureRule = ('=' * 70) -join ''
        $summaryRule = ('-' * 70) -join ''
        $normalPattern = '^(FAIL|ERROR): ([A-Za-z_][A-Za-z0-9_]{0,127}) \(([A-Za-z_][A-Za-z0-9_]{0,127}(?:\.[A-Za-z_][A-Za-z0-9_]{0,127}){2,7})\)$'
        $importPattern = '^ERROR: ([A-Za-z_][A-Za-z0-9_]{0,127}(?:\.[A-Za-z_][A-Za-z0-9_]{0,127}){0,6}) \(unittest\.loader\._FailedTest\.([A-Za-z_][A-Za-z0-9_]{0,127}(?:\.[A-Za-z_][A-Za-z0-9_]{0,127}){0,6})\)$'
        $seen = @{}; $failureHeaders = 0; $errorHeaders = 0; $records = @()
        for ($index = 1; $index -lt $lines.Count; $index++) {
            if ($lines[$index - 1] -cne $failureRule) { continue }
            $category = $null; $identity = $null
            $importMatch = [regex]::Match($lines[$index], $importPattern)
            if ($importMatch.Success) {
                if ($importMatch.Groups[1].Value -cne $importMatch.Groups[2].Value) { throw 'backend_diagnostics_rejected' }
                $category = 'error'; $identity = $importMatch.Groups[1].Value
            } else {
                $normalMatch = [regex]::Match($lines[$index], $normalPattern)
                if (-not $normalMatch.Success) { continue }
                $category = $(if ($normalMatch.Groups[1].Value -ceq 'FAIL') { 'failure' } else { 'error' })
                $method = $normalMatch.Groups[2].Value; $identity = $normalMatch.Groups[3].Value
                if (($identity -split '\.')[-1] -cne $method) { throw 'backend_diagnostics_rejected' }
            }
            if ($identity.Length -gt 512) { throw 'backend_diagnostics_rejected' }
            if ($category -ceq 'failure') { $failureHeaders++ } else { $errorHeaders++ }
            $recordKey = $category + '|' + $identity
            if ($seen.ContainsKey($recordKey)) { throw 'backend_diagnostics_rejected' }
            $seen[$recordKey] = $true
            if ($records.Count -lt 8) {
                $records += [ordered]@{ schema_version=1; kind='failure'; test=$identity; category=$category }
            }
        }

        $ranPattern = '^Ran ([1-9][0-9]{0,4}) tests? in ([0-9]+(?:\.[0-9]{1,6})?)s$'
        $failedPattern = '^FAILED \(([^()]*)\)$'
        $ran = @(); $failed = @()
        for ($index = 0; $index -lt $lines.Count; $index++) {
            $ranMatch = [regex]::Match($lines[$index], $ranPattern)
            if ($ranMatch.Success -and $index -gt 0 -and $lines[$index - 1] -ceq $summaryRule) {
                $ran += [pscustomobject]@{ Index=$index; Tests=$ranMatch.Groups[1].Value; Duration=$ranMatch.Groups[2].Value }
            }
            $failedMatch = [regex]::Match($lines[$index], $failedPattern)
            if ($failedMatch.Success) { $failed += [pscustomobject]@{ Index=$index; Counts=$failedMatch.Groups[1].Value } }
        }
        if ($ran.Count -ne 1 -or $failed.Count -ne 1 -or $failed[0].Index -le $ran[0].Index) { throw 'backend_diagnostics_rejected' }
        $tests = [int]$ran[0].Tests
        if ($tests -lt 1 -or $tests -gt 10000) { throw 'backend_diagnostics_rejected' }
        $duration = [double]0
        if (-not [double]::TryParse($ran[0].Duration, [Globalization.NumberStyles]::AllowDecimalPoint,
                [Globalization.CultureInfo]::InvariantCulture, [ref]$duration) -or
            [double]::IsNaN($duration) -or [double]::IsInfinity($duration) -or $duration -lt 0 -or $duration -gt 600) {
            throw 'backend_diagnostics_rejected'
        }
        $counts = [ordered]@{ failures=0; errors=0; skipped=0; expected_failures=0; unexpected_successes=0 }
        $countNames = @{}
        foreach ($part in @($failed[0].Counts -split ', ')) {
            $countMatch = [regex]::Match($part, '^(failures|errors|skipped|expected failures|unexpected successes)=([0-9]{1,5})$')
            if (-not $countMatch.Success) { throw 'backend_diagnostics_rejected' }
            $sourceName = $countMatch.Groups[1].Value
            if ($countNames.ContainsKey($sourceName)) { throw 'backend_diagnostics_rejected' }
            $countNames[$sourceName] = $true
            $targetName = $sourceName.Replace(' ', '_')
            $value = [int]$countMatch.Groups[2].Value
            if ($value -gt 10000) { throw 'backend_diagnostics_rejected' }
            $counts[$targetName] = $value
        }
        $failedTotal = $counts.failures + $counts.errors + $counts.unexpected_successes
        $classifiedTotal = $failedTotal + $counts.skipped + $counts.expected_failures
        if ($failedTotal -lt 1 -or $classifiedTotal -gt $tests -or
            $failureHeaders -ne $counts.failures -or $errorHeaders -ne $counts.errors) {
            throw 'backend_diagnostics_rejected'
        }
        $records += [ordered]@{ schema_version=1; kind='summary'; tests=$tests; failures=$counts.failures;
            errors=$counts.errors; skipped=$counts.skipped; expected_failures=$counts.expected_failures;
            unexpected_successes=$counts.unexpected_successes; duration_seconds=$duration }

        $validated = @()
        foreach ($row in $records) {
            $keys = @('schema_version','kind','test','category')
            if ($row.kind -ceq 'failure') {
                if ($row.test -isnot [string] -or $row.test.Length -gt 512 -or
                    $row.test -cnotmatch '^[A-Za-z_][A-Za-z0-9_.]*$' -or
                    $row.category -cnotmatch '^(failure|error)$') { throw 'backend_diagnostics_rejected' }
            } elseif ($row.kind -ceq 'summary') {
                $keys = @('schema_version','kind','tests','failures','errors','skipped','expected_failures','unexpected_successes','duration_seconds')
                foreach ($field in @('tests','failures','errors','skipped','expected_failures','unexpected_successes')) {
                    $value = $row[$field]
                    if ($value -isnot [ValueType] -or $value -is [bool] -or $value -lt 0 -or $value -gt 10000 -or $value -ne [Math]::Floor($value)) {
                        throw 'backend_diagnostics_rejected'
                    }
                }
                if ($row.tests -lt 1 -or $row.duration_seconds -isnot [ValueType] -or $row.duration_seconds -is [bool] -or
                    [double]::IsNaN($row.duration_seconds) -or [double]::IsInfinity($row.duration_seconds) -or
                    $row.duration_seconds -lt 0 -or $row.duration_seconds -gt 600) { throw 'backend_diagnostics_rejected' }
            } else { throw 'backend_diagnostics_rejected' }
            if ($row.schema_version -cne 1 -or
                (@($row.Keys | Sort-Object) -join ',') -cne (@($keys | Sort-Object) -join ',')) {
                throw 'backend_diagnostics_rejected'
            }
            $line = 'LMWS_BACKEND_TEST ' + ($row | ConvertTo-Json -Depth 3 -Compress)
            if ($line.Length -gt 1024) { throw 'backend_diagnostics_rejected' }
            $validated += $line
        }
        if (($validated -join "`n").Length -gt 16384) { throw 'backend_diagnostics_rejected' }
        foreach ($line in $validated) { Write-Host $line }
    } catch { throw 'backend_diagnostics_rejected' }
}

function Write-CiFrontendDiagnostics([string]$Output) {
    # The custom reporter ignores test stdout/stderr. Validate its bounded
    # public schema again before copying any diagnostic into the job console.
    try {
        $lines = @($Output.Trim() -split '\r?\n')
        if ($Output.Length -gt 32768 -or $lines.Count -gt 9) { throw 'frontend_diagnostics_rejected' }
        $validated = @(); $finished = $false
        foreach ($line in $lines) {
            if ($finished -or -not $line.StartsWith('LMWS_NODE_TEST ')) { throw 'frontend_diagnostics_rejected' }
            $row = $line.Substring(15) | ConvertFrom-Json
            $keys = @('schema_version','kind','tests','passed','failed','cancelled','skipped','todo','duration_ms')
            if ($row.kind -ceq 'failure') {
                $keys = @('schema_version','kind','test','file','line','duration_ms','category','message','details')
                if ($row.category -cnotmatch '^(assertion|offline|timeout|other)$') { throw 'frontend_diagnostics_rejected' }
                foreach ($field in @('test','message','details')) {
                    $value = $row.$field
                    $limit = 300; if ($field -ceq 'details') { $limit = 2000 }
                    if ($value -isnot [string] -or $value.Length -gt $limit -or $value -match '[\x00-\x1f\x7f{}]' -or
                        $value -match '(?i)\b[a-z]:[\\/]|\\\\|/(?:Users|home)/|\b(?:https?|wss?|file)://|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|sk-(?:proj-)?[A-Za-z0-9_-]{20,}|(?:authorization|cookie|token|password|secret|api[_ -]?key)\s*[:=]|\bBearer\s|\b[A-Z][A-Z0-9_]{2,}\s*=') {
                        throw 'frontend_diagnostics_rejected'
                    }
                }
                if ($null -ne $row.file -and ($row.file -isnot [string] -or $row.file -cnotmatch '^frontend/checks/[A-Za-z0-9_.-]+\.test\.js$')) { throw 'frontend_diagnostics_rejected' }
                if ($null -ne $row.line -and ($row.line -isnot [ValueType] -or $row.line -is [bool] -or $row.line -lt 1 -or $row.line -gt 1000000 -or $row.line -ne [Math]::Floor($row.line))) { throw 'frontend_diagnostics_rejected' }
            } elseif ($row.kind -ceq 'summary') {
                foreach ($field in @('tests','passed','failed','cancelled','skipped','todo')) {
                    $value = $row.$field
                    if ($value -isnot [ValueType] -or $value -is [bool] -or $value -lt 0 -or $value -gt 10000 -or $value -ne [Math]::Floor($value)) { throw 'frontend_diagnostics_rejected' }
                }
                if ($row.tests -lt 1 -or $row.tests -ne ($row.passed + $row.failed + $row.cancelled + $row.skipped + $row.todo)) { throw 'frontend_diagnostics_rejected' }
                $finished = $true
            } else { throw 'frontend_diagnostics_rejected' }
            if ((@($row.PSObject.Properties.Name | Sort-Object) -join ',') -cne (@($keys | Sort-Object) -join ',') -or $row.schema_version -cne 1) { throw 'frontend_diagnostics_rejected' }
            if ($null -ne $row.duration_ms -or $row.kind -ceq 'summary') {
                if ($row.duration_ms -isnot [ValueType] -or $row.duration_ms -is [bool] -or [double]::IsNaN($row.duration_ms) -or $row.duration_ms -lt 0 -or $row.duration_ms -gt 180000) { throw 'frontend_diagnostics_rejected' }
            }
            $validated += $line
        }
        if (-not $finished) { throw 'frontend_diagnostics_rejected' }
        foreach ($line in $validated) { Write-Host $line }
    } catch { throw 'frontend_diagnostics_rejected' }
}

function Invoke-VerificationStep([string]$Name, [string]$Executable, [string[]]$Arguments, [string]$Directory, [int]$Seconds=60) {
    $watch = [Diagnostics.Stopwatch]::StartNew()
    try {
        $step = Invoke-CiNative $Executable $Arguments $Directory $Seconds
    } catch {
        if ($Name -ceq 'playwright_chrome') { Update-CiBrowserReport }
        $summary.checks += [ordered]@{ name=$Name; status='failed'; exit_code=-1;
            elapsed_seconds=[Math]::Round($watch.Elapsed.TotalSeconds, 3) }
        try { Write-CiJson $resultPath $summary }
        catch { $summary.warnings += 'step_summary_write_failed' }
        throw
    } finally { $watch.Stop() }
    if ($Name -ceq 'playwright_chrome') { Update-CiBrowserReport }
    $logRoot = Join-Path $rootPath 'frontend/.cache/ci-raw'
    $null = New-Item -ItemType Directory -Path $logRoot -Force
    [IO.File]::WriteAllText((Join-Path $logRoot ($Name + '.log')), ($step.Output + "`n" + $step.Error), (New-Object Text.UTF8Encoding($false)))
    $status = 'passed'; if ($step.ExitCode -ne 0) { $status='failed' }
    $summary.checks += [ordered]@{ name=$Name; status=$status; exit_code=$step.ExitCode; elapsed_seconds=$step.Elapsed }
    if ($Name -ceq 'backend_tests' -and $step.ExitCode -ne 0) {
        try { Write-CiBackendDiagnostics $step.Error }
        catch { $summary.warnings += 'backend_diagnostics_rejected' }
    }
    if ($Name -ceq 'frontend_checks') {
        try { Write-CiFrontendDiagnostics $step.Output }
        catch {
            $summary.warnings += 'frontend_diagnostics_rejected'
            if ($step.ExitCode -eq 0) { throw 'frontend_diagnostics_rejected' }
        }
    }
    Write-CiJson $resultPath $summary
    if ($step.ExitCode -ne 0) {
        if ($Name -in @('install_python_lock','install_npm_lock','production_npm_audit') -and ($step.Output + $step.Error) -match 'ENOTFOUND|EAI_AGAIN|11001|Temporary failure in name resolution') { throw 'registry_dns_unavailable' }
        # With zero retries, pip can hide a registry DNS failure behind an empty
        # candidate list. Diagnose only that failed install; never retry pip.
        if ($Name -ceq 'install_python_lock' -and ($step.Output + $step.Error) -match 'No matching distribution found|Could not find a version that satisfies') {
            $dnsUnavailable = $false
            $dnsCode = @'
import socket, sys
try:
    socket.getaddrinfo("pypi.org", 443, type=socket.SOCK_STREAM)
except socket.gaierror:
    print("registry_dns_unavailable")
    sys.exit(1)
except Exception:
    print("registry_dns_diagnostic_unavailable")
    sys.exit(2)
else:
    print("registry_dns_available")
'@
            try {
                $diagnostic = Invoke-CiNative $Executable @('-X','utf8','-B','-c',$dnsCode) $Directory 15
                if ($diagnostic.ExitCode -eq 1 -and $diagnostic.Output.Trim() -ceq 'registry_dns_unavailable') {
                    $dnsUnavailable = $true
                } elseif ($diagnostic.ExitCode -ne 0 -or $diagnostic.Output.Trim() -cne 'registry_dns_available') {
                    $summary.warnings += 'registry_dns_diagnostic_unavailable'
                }
            } catch { $summary.warnings += 'registry_dns_diagnostic_unavailable' }
            if ($dnsUnavailable) { throw 'registry_dns_unavailable' }
        }
        throw ('check_failed_' + $Name)
    }
    if ($Name -ceq 'playwright_chrome') {
        $expectedTests = 17
        if ($Stage -ceq 'connection_historical') { $expectedTests = 5 }
        Assert-CiBrowserPassed $summary.browser_report $expectedTests
    }
    return $step
}

function Invoke-ProjectCheck([string]$Mode, [string]$Interpreter) {
    $arguments = @('-X','utf8','-B',(Join-Path $controller 'scripts/check-project.py'),'--mode',$Mode)
    if ($RequirePrivateDataAbsent) { $arguments += '--require-private-data-absent' }
    $null = Invoke-VerificationStep ('project_' + $Mode) $Interpreter $arguments $rootPath 120
}

function Invoke-DependencySetup {
    if ($InstallDependencies) {
        if ((Test-Path -LiteralPath (Join-Path $rootPath 'backend/.venv')) -or (Test-Path -LiteralPath (Join-Path $rootPath 'frontend/node_modules'))) { throw 'install_requires_fresh_checkout' }
        $base = $BasePython
        if (-not $base) { $base = (Get-Command python.exe -ErrorAction Stop).Source }
        Require-CiRuntime $base $node $rootPath
        Invoke-ProjectCheck 'preservation' $base
        $null = Invoke-VerificationStep 'create_venv' $base @('-X','utf8','-B','-m','venv','--without-scm-ignore-files',(Join-Path $rootPath 'backend/.venv')) $rootPath 90
        $null = Invoke-VerificationStep 'install_python_lock' $python @('-X','utf8','-B','-m','pip','--isolated','install','--disable-pip-version-check','--no-input','--only-binary=:all:','--no-cache-dir','--index-url','https://pypi.org/simple','--timeout','5','--retries','0','-r',(Join-Path $rootPath 'backend/requirements.lock.txt')) $rootPath 600
        $null = Invoke-VerificationStep 'install_npm_lock' $node @($npmCli,'ci','--ignore-scripts','--cache',(Join-Path $rootPath 'frontend/.cache/npm'),'--no-audit','--no-fund','--registry=https://registry.npmjs.org','--fetch-timeout=10000','--fetch-retries=0') (Join-Path $rootPath 'frontend') 600
    }
    Require-CiRuntime $python $node $rootPath
    Invoke-ProjectCheck 'preservation' $python
    Invoke-ProjectCheck 'dependencies' $python
    $null = Invoke-VerificationStep 'pip_check' $python @('-X','utf8','-B','-m','pip','check') $rootPath 60
    # Registry access is limited to this package-audit phase, before application guards.
    $null = Invoke-VerificationStep 'production_npm_audit' $node @($npmCli,'audit','--omit=dev','--json','--registry=https://registry.npmjs.org','--fetch-timeout=10000','--fetch-retries=0') (Join-Path $rootPath 'frontend') 60
}

function Invoke-GeneratedSmoke {
    $fixture = Join-Path $controller 'backend/tests/ci_fixture.py'
    if (-not (Test-Path -LiteralPath $fixture)) { throw 'clean_smoke_fixture_unavailable' }
    $owned = New-CiDisposable 'lmw-ci-smoke-' $rootPath
    $fixtureRoot = Join-Path $owned.Path ('lmw-ci-smoke-' + [guid]::NewGuid().ToString('N'))
    $null = New-Item -ItemType Directory -Path $fixtureRoot
    # The controller can be outside a clean base checkout before 09L is published.
    # Resolve application/tests imports from the selected checkout, not the controller.
    $bootstrap = "import runpy,sys; target=sys.argv.pop(1); sys.path.insert(0,'.'); runpy.run_path(target,run_name='__main__')"
    try {
        $null = Invoke-VerificationStep 'default_synthetic_missing_replay' $python @('-X','utf8','-B','-c',$bootstrap,$fixture,'default') (Join-Path $rootPath 'backend') 60
        $null = Invoke-VerificationStep 'seed_generated_persistence' $python @('-X','utf8','-B','-c',$bootstrap,$fixture,'seed',$fixtureRoot) (Join-Path $rootPath 'backend') 60
        $null = Invoke-VerificationStep 'restart_generated_persistence' $python @('-X','utf8','-B','-c',$bootstrap,$fixture,'inspect',$fixtureRoot) (Join-Path $rootPath 'backend') 60
    } finally { Remove-CiDisposable $owned }
}

if ($MyInvocation.InvocationName -ne '.') {
    $priorOffline = [Environment]::GetEnvironmentVariable('LMWS_TEST_OFFLINE','Process')
    try {
        if (-not (Test-Path -LiteralPath (Join-Path $rootPath 'AGENTS.md') -PathType Leaf)) { throw 'repository_root_unavailable' }
        $summary.tested_commit = Invoke-CiGit $rootPath @('rev-parse','HEAD')
        if ($summary.tested_commit -cnotmatch '^[0-9a-f]{40}$') { throw 'source_commit_unavailable' }
        if (Test-Path -LiteralPath $resultPath) {
            try {
                $previous = Get-Content -LiteralPath $resultPath -Raw | ConvertFrom-Json
                if ($previous.tested_commit -ceq $summary.tested_commit -and $Stage -ne 'all' -and $Stage -ne 'preservation') {
                    $summary.checks = @($previous.checks)
                    $previousFailed = $previous.status -cne 'passed'
                }
            } catch { throw 'existing_summary_invalid' }
        }
        $summary.cleanup = Get-CiPorts
        $runtimeBefore = Get-CiRuntimeFiles $rootPath
        $node = (Get-Command node.exe -ErrorAction Stop).Source
        $npmCli = Join-Path (Split-Path -Parent $node) 'node_modules/npm/bin/npm-cli.js'
        if (-not (Test-Path -LiteralPath $npmCli -PathType Leaf)) { throw 'locked_node_npm_unavailable' }
        if ($Stage -eq 'preservation' -or $Stage -eq 'all' -or ($Stage -in @('startup','connection_historical','browser') -and $InstallDependencies)) {
            Set-CiEnvironmentValue 'LMWS_TEST_OFFLINE' $null
            Invoke-DependencySetup
        } elseif ($Stage -ne 'cleanup') { Require-CiRuntime $python $node $rootPath }
        if ($Stage -ne 'cleanup') { Set-CiOffline $controller }
        if ($Stage -eq 'backend' -or $Stage -eq 'all') {
            Invoke-ProjectCheck 'syntax' $python
            $null = Invoke-VerificationStep 'backend_tests' $python @('-X','utf8','-B','-m','unittest','discover','-s','tests','-v') (Join-Path $rootPath 'backend') 600
            $shell = Join-Path $env:SystemRoot 'System32/WindowsPowerShell/v1.0/powershell.exe'
            foreach ($test in @(Get-ChildItem -LiteralPath (Join-Path $controller 'scripts/tests') -Filter 'verifier*.ps1' -File | Sort-Object Name)) {
                $null = Invoke-VerificationStep ('powershell_' + $test.BaseName.Replace('-','_')) $shell @('-NoLogo','-NoProfile','-NonInteractive','-ExecutionPolicy','Bypass','-File',$test.FullName) $rootPath 120
            }
            Invoke-GeneratedSmoke
        }
        if ($Stage -eq 'frontend' -or $Stage -eq 'all') {
            $checks = @(Get-ChildItem -LiteralPath (Join-Path $rootPath 'frontend/checks') -Filter '*.test.js' -File | Sort-Object Name | Select-Object -ExpandProperty FullName)
            if (-not $checks.Count) { throw 'frontend_checks_missing' }
            $null = Invoke-VerificationStep 'frontend_checks' $node (@('--experimental-vm-modules','--test','--test-reporter',([System.Uri](Join-Path $controller 'scripts/node-test-reporter.cjs')).AbsoluteUri) + $checks) (Join-Path $rootPath 'frontend') 180
            Invoke-ProjectCheck 'syntax' $python
            $null = Invoke-VerificationStep 'eslint' $node @($npmCli,'run','lint') (Join-Path $rootPath 'frontend') 120
            $null = Invoke-VerificationStep 'production_build' $node @($npmCli,'run','build') (Join-Path $rootPath 'frontend') 120
        }
        if ($Stage -eq 'startup') {
            $diagnosticEnvironment = Set-CiBrowserEnvironment $rootPath $summary.tested_commit
            try {
                $null = Invoke-VerificationStep 'backend_startup_probe' $node @((Join-Path $controller 'scripts/probe-backend-startup.cjs'),$rootPath) (Join-Path $rootPath 'frontend') 180
            } finally { Restore-CiBrowserEnvironment $diagnosticEnvironment }
        }
        if ($Stage -in @('connection_historical','browser','all')) {
            $browserEnvironment = Set-CiBrowserEnvironment $rootPath $summary.tested_commit
            try {
                if ($Stage -cne 'connection_historical') {
                    $null = Invoke-VerificationStep 'playwright_chrome' $node @($npmCli,'run','test:connection','--','--global-timeout=300000','--reporter',(Join-Path $controller 'scripts/playwright-reporter.cjs')) (Join-Path $rootPath 'frontend') 330
                } else {
                    $null = Invoke-VerificationStep 'playwright_chrome' $node @($npmCli,'run','test:connection','--','connection.spec.js','historical-backtest.spec.js','--global-timeout=300000','--reporter',(Join-Path $controller 'scripts/playwright-reporter.cjs')) (Join-Path $rootPath 'frontend') 330
                }
            } finally { Restore-CiBrowserEnvironment $browserEnvironment }
        }
        if ($previousFailed) { throw 'previous_check_failed' }
        $summary.status = 'passed'
    } catch {
        $summary.status='failed'
        $code = [string]$_.Exception.Message
        $summary.failure_code = $(if ($code -cmatch '^[a-z0-9_]+$') { $code } else { 'verification_failed' })
        $summary.error_category = $_.Exception.GetBaseException().GetType().Name
    } finally {
        Restore-CiOffline
        Set-CiEnvironmentValue 'LMWS_TEST_OFFLINE' $priorOffline
        try {
            if ($null -ne $runtimeBefore) { Assert-CiRuntimePreserved $rootPath $runtimeBefore }
            $summary.cleanup = Get-CiPorts
            if ($summary.cleanup.listener_inventory -eq 'unavailable') { $summary.warnings += 'listener_inventory_unavailable' }
        } catch {
            $summary.status='failed'
            if ($summary.failure_code) { $summary.warnings += 'cleanup_unconfirmed' }
            else { $summary.failure_code='cleanup_unconfirmed' }
            # A failed final check must never reuse the earlier preflight result.
            $summary.cleanup=$null
        }
        try {
            if ($Stage -ne 'cleanup') { Write-CiJson $resultPath $summary }
            $cleanup = [ordered]@{ schema_version=1; status=$summary.status; stage='cleanup'; tested_commit=$summary.tested_commit;
                cleanup=$summary.cleanup; failure_code=$summary.failure_code; warnings=$summary.warnings }
            Write-CiJson $cleanupPath $cleanup
        } catch { $summary.status='failed'; $summary.failure_code='summary_write_failed' }
    }
    $summary | ConvertTo-Json -Depth 12
    if ($summary.status -ne 'passed') { exit 1 }
}
