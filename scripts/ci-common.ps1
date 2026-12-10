# Shared verification helpers. No application/provider connection is created here.
Set-StrictMode -Version 2
$ErrorActionPreference = 'Stop'
$script:CiOwnedCleanupConfirmed = $true
$script:CiRuntimeCleanupConfirmed = $false

function ConvertTo-NativeArgument([string]$Value) {
    $escaped = [regex]::Replace($Value, '(\\*)"', '$1$1\"')
    return '"' + [regex]::Replace($escaped, '(\\+)$', '$1$1') + '"'
}

function Initialize-CiOwnedTypes {
    if (-not ('LmwCiOwnedProcess' -as [type])) {
        Add-Type -Path (Join-Path $PSScriptRoot 'owned-process.cs') -ErrorAction Stop
    }
}

function New-CiOwnedProcess {
    Initialize-CiOwnedTypes
    return (New-Object LmwCiOwnedProcess)
}

function Get-CiFileLinkCount([string]$Path) {
    Initialize-CiOwnedTypes
    return [LmwCiOwnedProcess]::FileLinkCount($Path)
}

function Invoke-CiNative {
    param([string]$Executable, [string[]]$Arguments, [string]$Directory,
        [int]$Seconds = 60, [string]$InputText = '')
    if ($Seconds -lt 1 -or $Seconds -gt 900) { throw 'invalid_command_bound' }
    $info = New-Object Diagnostics.ProcessStartInfo
    $info.FileName = $Executable
    $info.Arguments = (($Arguments | ForEach-Object { ConvertTo-NativeArgument $_ }) -join ' ')
    $info.WorkingDirectory = $Directory
    $info.UseShellExecute = $false; $info.CreateNoWindow = $true
    $info.RedirectStandardInput = $true; $info.RedirectStandardOutput = $true; $info.RedirectStandardError = $true
    $owned = New-CiOwnedProcess
    $owned.StartInfo = $info
    $out = $null; $err = $null; $started = $false
    $watch = [Diagnostics.Stopwatch]::StartNew()
    try {
        if (-not $owned.Start()) { throw 'owned_command_start_failed' }
        $started = $true
        $out = $owned.StandardOutput.ReadToEndAsync(); $err = $owned.StandardError.ReadToEndAsync()
        $bytes = [Text.Encoding]::UTF8.GetBytes($InputText)
        $inputTask = $owned.StandardInput.BaseStream.WriteAsync($bytes, 0, $bytes.Length)
        $inputClosed = $false
        while (-not $owned.HasExited) {
            if (-not $inputClosed -and $inputTask.IsCompleted) {
                $null = $inputTask.GetAwaiter().GetResult(); $owned.StandardInput.Close(); $inputClosed = $true
            }
            $remaining = $Seconds * 1000 - $watch.ElapsedMilliseconds
            if ($remaining -le 0) { throw 'owned_command_timed_out' }
            $null = $owned.WaitForExit([int][Math]::Min(50, $remaining))
        }
        $exitCode = $owned.ExitCode
        # A root can exit while a descendant still holds a pipe or listener.
        # Only members assigned to this private job are stopped.
        $owned.TerminateOwnedJob()
        if (-not $owned.WaitForOwnedJobEmpty(5000)) { throw 'owned_descendants_did_not_close' }
        if (-not $out.Wait(5000) -or -not $err.Wait(5000)) { throw 'owned_streams_did_not_close' }
        $stdout = $out.GetAwaiter().GetResult(); $stderr = $err.GetAwaiter().GetResult()
        if ($stdout.Length -gt 8388608 -or $stderr.Length -gt 8388608) { throw 'owned_output_bound_exceeded' }
        return [pscustomobject]@{ ExitCode = $exitCode; Output = $stdout; Error = $stderr;
            Elapsed = [Math]::Round($watch.Elapsed.TotalSeconds, 3); OwnedClosed = $true }
    } finally {
        try {
            if ($started -or $owned.HasOwnedProcess) {
                $owned.TerminateOwnedJob()
                if (-not $owned.WaitForExit(5000) -or -not $owned.WaitForOwnedJobEmpty(5000)) { throw 'owned_cleanup_unconfirmed' }
                if ($null -ne $out -and -not $out.Wait(5000)) { throw 'owned_stdout_unconfirmed' }
                if ($null -ne $err -and -not $err.Wait(5000)) { throw 'owned_stderr_unconfirmed' }
            }
            $owned.Dispose()
        } catch { $script:CiOwnedCleanupConfirmed = $false; throw }
        finally { $watch.Stop() }
    }
}

function Invoke-CiGit([string]$Directory, [string[]]$Arguments) {
    $git = (Get-Command git.exe -ErrorAction Stop).Source
    $gitArguments = @('--no-optional-locks', '-c', 'core.hooksPath=NUL', '-c', 'core.fsmonitor=false') + $Arguments
    $result = Invoke-CiNative $git $gitArguments $Directory 60
    if ($result.ExitCode -ne 0) { throw 'git_verification_failed' }
    return $result.Output.TrimEnd([char[]]"`r`n")
}

function Get-CiPorts {
    $closed = @()
    foreach ($port in @(8000, 5173)) {
        $client = New-Object Net.Sockets.TcpClient
        try {
            $task = $null; $failure = $null; $explicit = $false
            try { $task = $client.ConnectAsync('127.0.0.1', $port) } catch { $failure = $_.Exception.GetBaseException() }
            if ($null -ne $task) {
                try { $null = $task.Wait(3000) } catch { $failure = $_.Exception.GetBaseException() }
                if (-not $task.IsCompleted) { if ($client.Connected) { throw 'project_port_in_use' }; throw 'port_check_timed_out' }
                if ($task.IsFaulted -and $null -ne $task.Exception) {
                    $fault = $task.Exception
                    if ($fault -is [AggregateException] -and $fault.Flatten().InnerExceptions.Count -ne 1) { throw 'port_check_unavailable' }
                    $failure = $fault.GetBaseException(); $explicit = $true
                }
                try { $null = $task.GetAwaiter().GetResult() } catch { if (-not $explicit) { $failure = $_.Exception.GetBaseException() } }
            }
            if ($client.Connected) { throw 'project_port_in_use' }
            if ($failure -is [Net.Sockets.SocketException] -and $failure.SocketErrorCode -eq [Net.Sockets.SocketError]::ConnectionRefused) { $closed += $port; continue }
            if ($failure -is [Net.Sockets.SocketException] -and $failure.SocketErrorCode -eq [Net.Sockets.SocketError]::TimedOut) { throw 'port_check_timed_out' }
            throw 'port_check_unavailable'
        } finally { $client.Dispose() }
    }
    $inventory = 'verified_no_listeners'
    try {
        $listeners = @([Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() | Where-Object { $_.Port -in @(8000, 5173) })
        if ($listeners.Count) { throw 'project_listener_remains' }
    } catch {
        $base = $_.Exception.GetBaseException()
        if (($base -is [Net.NetworkInformation.NetworkInformationException] -and $base.NativeErrorCode -eq 5) -or $base -is [UnauthorizedAccessException]) { $inventory = 'unavailable' }
        else { throw }
    }
    if (-not $script:CiOwnedCleanupConfirmed) { throw 'owned_cleanup_unconfirmed' }
    return [ordered]@{ owned_closed = $script:CiOwnedCleanupConfirmed; tcp_refused = $closed;
        listener_inventory = $inventory; runtime_files_removed = $script:CiRuntimeCleanupConfirmed }
}

function Require-CiRuntime([string]$Python, [string]$Node, [string]$Directory) {
    if (-not (Test-Path -LiteralPath $Python -PathType Leaf)) { throw 'locked_python_unavailable' }
    $py = Invoke-CiNative $Python @('-X', 'utf8', '-B', '-c', 'import sys; print(".".join(map(str,sys.version_info[:3])))') $Directory 30
    if ($py.ExitCode -ne 0 -or $py.Output.Trim() -cne '3.14.7') { throw 'locked_python_version_mismatch' }
    $js = Invoke-CiNative $Node @('--version') $Directory 30
    if ($js.ExitCode -ne 0 -or $js.Output.Trim() -cne 'v24.20.0') { throw 'locked_node_version_mismatch' }
    $chrome = @()
    foreach ($base in @([Environment]::GetEnvironmentVariable('ProgramFiles'), [Environment]::GetEnvironmentVariable('ProgramFiles(x86)'), [Environment]::GetEnvironmentVariable('LOCALAPPDATA'))) {
        if ($base) { $chrome += (Join-Path $base 'Google/Chrome/Application/chrome.exe') }
    }
    if (-not @($chrome | Where-Object { Test-Path -LiteralPath $_ -PathType Leaf }).Count) { throw 'installed_chrome_unavailable' }
}

function Set-CiEnvironmentValue([string]$Name, $Value) {
    # PowerShell otherwise coerces null to an empty string. Newer .NET keeps
    # empty environment values, so absence must be restored explicitly.
    if ($null -eq $Value) { [Environment]::SetEnvironmentVariable($Name, [NullString]::Value, 'Process') }
    else { [Environment]::SetEnvironmentVariable($Name, [string]$Value, 'Process') }
}

function Set-CiOffline([string]$ControllerRoot) {
    $script:SavedCiEnvironment = @{}
    foreach ($name in @('LMWS_TEST_OFFLINE', 'PYTHONPATH', 'NODE_OPTIONS', 'PYTHONDONTWRITEBYTECODE', 'PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD', 'NO_PROXY', 'GIT_OPTIONAL_LOCKS')) {
        $script:SavedCiEnvironment[$name] = [Environment]::GetEnvironmentVariable($name, 'Process')
    }
    $guard = Join-Path $ControllerRoot 'scripts/offline'
    if (-not (Test-Path -LiteralPath (Join-Path $guard 'sitecustomize.py')) -or -not (Test-Path -LiteralPath (Join-Path $guard 'node.cjs'))) { throw 'offline_guard_unavailable' }
    $pythonPath = $guard
    if ($script:SavedCiEnvironment['PYTHONPATH']) { $pythonPath += [IO.Path]::PathSeparator + $script:SavedCiEnvironment['PYTHONPATH'] }
    $nodePath = (Join-Path $guard 'node.cjs').Replace('\', '/')
    $options = '--require="' + $nodePath + '"'
    if ($script:SavedCiEnvironment['NODE_OPTIONS']) { $options += ' ' + $script:SavedCiEnvironment['NODE_OPTIONS'] }
    [Environment]::SetEnvironmentVariable('LMWS_TEST_OFFLINE', '1', 'Process')
    [Environment]::SetEnvironmentVariable('PYTHONPATH', $pythonPath, 'Process')
    [Environment]::SetEnvironmentVariable('NODE_OPTIONS', $options, 'Process')
    [Environment]::SetEnvironmentVariable('PYTHONDONTWRITEBYTECODE', '1', 'Process')
    [Environment]::SetEnvironmentVariable('PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD', '1', 'Process')
    [Environment]::SetEnvironmentVariable('NO_PROXY', '127.0.0.1,localhost,::1', 'Process')
    [Environment]::SetEnvironmentVariable('GIT_OPTIONAL_LOCKS', '0', 'Process')
}

function Restore-CiOffline {
    if ($null -ne (Get-Variable SavedCiEnvironment -Scope Script -ErrorAction SilentlyContinue)) {
        foreach ($name in $script:SavedCiEnvironment.Keys) { Set-CiEnvironmentValue $name $script:SavedCiEnvironment[$name] }
    }
}

function Write-CiJson([string]$Path, $Value) {
    $parent = Split-Path -Parent $Path
    $null = New-Item -ItemType Directory -Path $parent -Force
    [IO.File]::WriteAllText($Path, ($Value | ConvertTo-Json -Depth 12), (New-Object Text.UTF8Encoding($false)))
}

function Get-CiBrowserReportPath([string]$Root) {
    $current = [IO.Path]::GetFullPath($Root).TrimEnd([char[]]'\/')
    foreach ($part in @('','frontend','.cache','ci-results','playwright-summary.json')) {
        if ($part) { $current = Join-Path $current $part }
        if (Test-Path -LiteralPath $current) {
            if (((Get-Item -LiteralPath $current -Force).Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'browser_report_reparse_refused' }
        }
    }
    return $current
}

function Read-CiBrowserReport {
    param([string]$Root, [string]$ControllerRoot, [string]$Interpreter,
        [string]$ExpectedCommit, [string]$ExpectedRunId = '')
    $path = Get-CiBrowserReportPath $Root
    if (-not (Test-Path -LiteralPath $path)) { return $null }
    $file = Get-Item -LiteralPath $path -Force
    if ($file.PSIsContainer -or $file.Length -gt 65536) { throw 'browser_report_size_refused' }
    $code = @'
import importlib.util, json, sys
from pathlib import Path
try:
    spec = importlib.util.spec_from_file_location('ci_artifact_validation', sys.argv[1])
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    raw = Path(sys.argv[2]).read_bytes()
    if len(raw) > 65536:
        raise ValueError()
    payload = json.loads(raw.decode('utf-8'))
    module.validate_browser_report(payload)
    print(json.dumps(payload, ensure_ascii=True, allow_nan=False))
except Exception:
    print('browser_report_rejected')
    sys.exit(1)
'@
    $checked = Invoke-CiNative $Interpreter @('-X','utf8','-B','-c',$code,(Join-Path $ControllerRoot 'scripts/sanitize-artifacts.py'),$path) $Root 30
    if ($checked.ExitCode -ne 0) { throw 'browser_report_rejected' }
    try { $report = $checked.Output | ConvertFrom-Json } catch { throw 'browser_report_rejected' }
    if ($report.tested_commit -cne $ExpectedCommit -or ($ExpectedRunId -and $report.run_id -cne $ExpectedRunId)) { throw 'browser_report_context_mismatch' }
    return $report
}

function Assert-CiBrowserPassed($Report, [ValidateSet(5,16)][int]$ExpectedTests = 16) {
    if ($null -eq $Report -or $Report.status -cne 'passed' -or $Report.total_tests -ne $ExpectedTests -or @($Report.tests).Count -ne $ExpectedTests -or @($Report.errors).Count -ne 0 -or $null -ne $Report.active_test -or $null -ne $Report.active_step) { throw 'browser_report_incomplete' }
    if (@($Report.tests | Where-Object { $_.status -cne 'passed' }).Count -ne 0 -or -not $Report.provenance.test_root_matches -or -not $Report.provenance.cwd_matches -or -not $Report.provenance.backend_python_inside_checkout) { throw 'browser_report_incomplete' }
}

function Set-CiBrowserEnvironment([string]$Root, [string]$Commit) {
    $saved = @{}
    foreach ($name in @('LMWS_CHECKOUT_ROOT','LMWS_BROWSER_PROGRESS_FILE','LMWS_BROWSER_RUN_ID','LMWS_EXPECTED_COMMIT','LMWS_BACKEND_DIAGNOSTICS')) { $saved[$name] = [Environment]::GetEnvironmentVariable($name,'Process') }
    $path = Get-CiBrowserReportPath $Root
    if (Test-Path -LiteralPath $path) {
        if ((Get-Item -LiteralPath $path -Force).PSIsContainer) { throw 'browser_report_path_refused' }
        Remove-Item -LiteralPath $path -Force
    }
    [Environment]::SetEnvironmentVariable('LMWS_CHECKOUT_ROOT',[IO.Path]::GetFullPath($Root),'Process')
    [Environment]::SetEnvironmentVariable('LMWS_BROWSER_PROGRESS_FILE',$path,'Process')
    [Environment]::SetEnvironmentVariable('LMWS_BROWSER_RUN_ID',[guid]::NewGuid().ToString('N'),'Process')
    [Environment]::SetEnvironmentVariable('LMWS_EXPECTED_COMMIT',$Commit,'Process')
    [Environment]::SetEnvironmentVariable('LMWS_BACKEND_DIAGNOSTICS','1','Process')
    return $saved
}

function Restore-CiBrowserEnvironment($Saved) {
    foreach ($name in $Saved.Keys) { Set-CiEnvironmentValue $name $Saved[$name] }
}

function Assert-CleanSource([string]$Source, [string]$Commit) {
    if ($Commit -cnotmatch '^[0-9a-f]{40}$') { throw 'invalid_commit' }
    if (-not (Test-Path -LiteralPath (Join-Path $Source 'AGENTS.md') -PathType Leaf)) { throw 'source_root_unavailable' }
    $top = Invoke-CiGit $Source @('rev-parse', '--show-toplevel')
    if ([IO.Path]::GetFullPath($top) -ine [IO.Path]::GetFullPath($Source)) { throw 'source_root_mismatch' }
    if ((Invoke-CiGit $Source @('rev-parse', 'HEAD')) -cne $Commit) { throw 'source_ref_mismatch' }
    if ((Invoke-CiGit $Source @('rev-parse', '--verify', ($Commit + '^{commit}'))) -cne $Commit) { throw 'source_ref_mismatch' }
    if ((Invoke-CiGit $Source @('status', '--porcelain=v1', '--untracked-files=all')).Length) { throw 'dirty_source_refused' }
    if ((Invoke-CiGit $Source @('diff', '--cached', '--name-only')).Length) { throw 'dirty_index_refused' }
    foreach ($name in @('backend/requirements.lock.txt', 'frontend/package-lock.json', 'frontend/package.json')) {
        $blob = Invoke-CiGit $Source @('rev-parse', ($Commit + ':' + $name))
        $working = Invoke-CiGit $Source @('hash-object', ('--path=' + $name), '--', $name)
        if ($blob -cne $working) { throw 'lock_mismatch_refused' }
    }
}

function New-CiDisposable([string]$Prefix, [string]$Source = '') {
    $base = [IO.Path]::GetFullPath([IO.Path]::GetTempPath()).TrimEnd([char[]]'\/')
    $ownedParent = [Environment]::GetEnvironmentVariable('LMWS_CI_TEMP_ROOT','Process')
    if ($ownedParent) {
        $candidate = [IO.Path]::GetFullPath($ownedParent).TrimEnd([char[]]'\/')
        if (-not $candidate.StartsWith($base + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase) -or -not (Test-Path -LiteralPath (Join-Path $candidate '.lmw-owned-disposable'))) { throw 'disposable_parent_refused' }
        $base = $candidate
    }
    $path = Join-Path $base ($Prefix + [guid]::NewGuid().ToString('N'))
    $full = [IO.Path]::GetFullPath($path)
    if (-not $full.StartsWith($base + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) { throw 'disposable_root_invalid' }
    if ($Source) {
        $sourceFull = [IO.Path]::GetFullPath($Source).TrimEnd([char[]]'\/')
        if ($full -ieq $sourceFull -or $full.StartsWith($sourceFull + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase)) { throw 'disposable_inside_source_refused' }
    }
    $null = New-Item -ItemType Directory -Path $full
    $token = [guid]::NewGuid().ToString('N')
    [IO.File]::WriteAllText((Join-Path $full '.lmw-owned-disposable'), $token)
    return [pscustomobject]@{ Path = $full; Token = $token; Base = $base }
}

function Remove-CiDisposable($Owned) {
    $path = [IO.Path]::GetFullPath($Owned.Path).TrimEnd([char[]]'\/')
    $base = [IO.Path]::GetFullPath($Owned.Base).TrimEnd([char[]]'\/')
    if (-not $path.StartsWith($base + [IO.Path]::DirectorySeparatorChar, [StringComparison]::OrdinalIgnoreCase) -or $path -ieq $base) { throw 'disposable_cleanup_boundary_refused' }
    $marker = Join-Path $path '.lmw-owned-disposable'
    if (-not (Test-Path -LiteralPath $marker) -or [IO.File]::ReadAllText($marker) -cne $Owned.Token) { throw 'disposable_ownership_unconfirmed' }
    $pending = New-Object 'System.Collections.Generic.Stack[string]'
    $pending.Push($path)
    while ($pending.Count) {
        $next = $pending.Pop()
        $item = Get-Item -LiteralPath $next -Force
        if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'disposable_reparse_cleanup_refused' }
        if ($item.PSIsContainer) { foreach ($child in [IO.Directory]::EnumerateFileSystemEntries($next)) { $pending.Push($child) } }
    }
    Remove-Item -LiteralPath $path -Recurse -Force -ErrorAction Stop
    if (Test-Path -LiteralPath $path) { throw 'disposable_cleanup_unconfirmed' }
}

function Get-CiRuntimeFiles([string]$Root) {
    $files = @{}
    $pending = New-Object 'System.Collections.Generic.Stack[string]'
    $pending.Push((Join-Path $Root 'backend'))
    while ($pending.Count) {
        $next = $pending.Pop()
        foreach ($item in @(Get-ChildItem -LiteralPath $next -Force)) {
            if ($item.Name -in @('.venv','__pycache__','.cache')) { continue }
            if (($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0) { throw 'runtime_scan_reparse_refused' }
            if ($item.PSIsContainer) { $pending.Push($item.FullName) }
            elseif ($item.Name -match '\.(sqlite3?|db)(-(wal|shm|journal))?$') {
                $files[$item.FullName] = (Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash
            }
        }
    }
    return $files
}

function Assert-CiRuntimePreserved([string]$Root, $Before) {
    $after = Get-CiRuntimeFiles $Root
    foreach ($name in $Before.Keys) {
        if (-not $after.ContainsKey($name) -or $after[$name] -cne $Before[$name]) { throw 'preexisting_runtime_changed' }
    }
    foreach ($name in $after.Keys) { if (-not $Before.ContainsKey($name)) { throw 'disposable_runtime_files_remain' } }
    $script:CiRuntimeCleanupConfirmed = $true
}
