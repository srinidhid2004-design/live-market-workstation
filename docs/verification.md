# Verification log

## Prompt 01 — Project structure and documentation

Checkpoint date: 2026-11-12 (Eastern time). The scope was the existing project root, the supplied instructor materials, and local read-only tool and dependency checks.

### Workspace and starter materials

| Command or check | Expected | Observed |
| --- | --- | --- |
| `Get-Location` and `Get-ChildItem -LiteralPath . -Force` | Selected root and its initial contents | Location matched the agreed root. The directory was empty before extraction. |
| `git --version` | Report the available Git version | Git 2.45.1.windows.1. |
| `git --no-optional-locks status --short --branch --untracked-files=all` and `git rev-parse --show-toplevel` | Identify repository status or confirm absence | Both reported that the root and its parent directories are outside a Git repository. |
| `Get-Item` and .NET `ZipFile.OpenRead` on the supplied archive | Identify the numbered prompt files and sample CSV | The archive contained 20 numbered Markdown prompts and `prompts/data/sample-candles.csv` beneath an archive wrapper, along with macOS metadata. The startup, connection, live-feed, and smoke-test prompts were inspected before documenting their roles. |
| `ZipFileExtensions.ExtractToFile` with overwrite disabled | Copy the numbered prompts and CSV directly into the root's `prompts/` hierarchy | Copied all 21 selected files. The archive wrapper and metadata were excluded. |
| `Get-FileHash -Algorithm SHA256` compared with SHA-256 of each ZIP entry stream | All 21 files match their original bytes | All 21 hashes matched. An inventory and metadata scan found exactly 21 files under `prompts/` and no macOS metadata in the project. |
| `Import-Csv -LiteralPath prompts/data/sample-candles.csv` | Parse the sample as candle data | Three synthetic rows with `timestamp,open,high,low,close,volume` headers and UTC timestamps from 14:30 through 14:32 on 2026-11-09. |
| Recursive PowerShell inventory of manifests, lockfiles, and interpreter markers | Identify project dependency declarations or environment configuration | Zero matches for Python and Node manifests, lockfiles, or markers such as `pyvenv.cfg`, `.python-version`, and `.nvmrc`. |

### Runtime and dependency checks

| Command or check | Expected | Observed |
| --- | --- | --- |
| `[Environment]::OSVersion.VersionString`, `RuntimeInformation.OSDescription`, `RuntimeInformation.OSArchitecture`, and `$PSVersionTable.PSVersion` | Identify the host OS, architecture, and shell | Windows NT 10.0.26300.0, x64, PowerShell 7.6.9. |
| `Get-Command` for `python`, `py`, `node`, `npm`, `npm.cmd`, `npx.cmd`, `pip`, `corepack`, `pnpm`, `yarn`, `bun`, `uv`, `conda`, and `rg` | Identify commands on PATH | Windows app aliases resolved for Python and its launcher. Node.js, npm, npx, pip, and Corepack resolved. pnpm, Yarn, Bun, uv, Conda, and ripgrep were unavailable on PATH. |
| `python --version`, `py -0p`, and `python -m pip --version` | Report the interpreter and pip through the default aliases | All three failed because Windows could not execute the aliases. |
| Probe standard local Python and Conda locations, activation variables, Python registry keys, and the runtime Python variable | Find another interpreter or a configured environment | `VIRTUAL_ENV`, `CONDA_PREFIX`, and `CODEX_PRIMARY_RUNTIME_PYTHON` were unset. Registry enumeration was denied. No project environment was identified. |
| `pip.exe --version` | Report the Python distribution behind the working pip launcher | pip 26.2.1 identified a local Python 3.14 base installation. The first path-discovery script failed when PowerShell did not populate its capture variable. A rerun using an explicit regex match found the executable. |
| `& $projectPython --version` and `& $projectPython -B -m pip --version` after discovery below | Start Python and verify pip against that exact interpreter | Python 3.14.7 and pip 26.2.1. `sys.prefix == sys.base_prefix` confirmed this is a base interpreter. |
| Python `-B` probe below | Import SQLite and check the packages needed by later prompts | SQLite 3.50.4 returned `1` from an in-memory write/read round trip. FastAPI, Uvicorn, yfinance, and `websockets` each raised `ModuleNotFoundError`. |
| `node --version`, `npm.cmd --version`, `npx.cmd --version`, and `corepack.cmd --version` | Report runnable frontend tools | Node.js v24.20.0, npm and npx 11.19.0, Corepack 0.35.0. |
| `node -e "for (const name of ['vue','vite','lightweight-charts']) { try { console.log(name, require.resolve(name)) } catch (error) { if (error.code !== 'MODULE_NOT_FOUND') throw error; console.log(name, 'not locally resolvable') } }"` | Find project-resolvable frontend packages if present | Vue, Vite, and Lightweight Charts were not locally resolvable. |

Run the interpreter probe from the project root in PowerShell. It discovers the local executable without storing a private path.

```powershell
$pipInfo = (pip.exe --version | Out-String).Trim()
$pipLocation = [regex]::Match($pipInfo, ' from (.+)\\Lib\\site-packages\\pip \(python')
if (-not $pipLocation.Success) { throw 'Could not identify the interpreter from pip' }
$projectPython = Join-Path $pipLocation.Groups[1].Value 'python.exe'
& $projectPython --version
& $projectPython -B -m pip --version
@'
import importlib
import importlib.metadata
import sqlite3
import sys

print("Active virtual environment:", sys.prefix != sys.base_prefix)
with sqlite3.connect(":memory:") as db:
    db.execute("CREATE TABLE probe (id INTEGER)")
    db.execute("INSERT INTO probe VALUES (1)")
    print("SQLite", sqlite3.sqlite_version, "round trip:", db.execute("SELECT id FROM probe").fetchone()[0])

for name in ("fastapi", "uvicorn", "yfinance", "websockets"):
    try:
        module = importlib.import_module(name)
    except ImportError as error:
        print(name, error)
    else:
        print(name, importlib.metadata.version(name))
        if name == "yfinance":
            print("yfinance.WebSocket callable:", callable(getattr(module, "WebSocket", None)))
'@ | & $projectPython -B -
```

### Final structure checks

| Command or check | Expected | Observed |
| --- | --- | --- |
| `tree.com /F /A` and PowerShell inventory | Six new Markdown files, 21 copied files, and empty backend and frontend directories | All 27 files and both empty directories were present. |
| `Get-Item`, `Get-Content -Raw`, and `Test-Path` against the six new documents and their relative Markdown file links | Nonempty documents, working links, and no embedded private Windows paths | All six documents passed. |
| Rerun the documented PowerShell interpreter probe and the archive SHA-256 comparison | Reproduce the runtime checks and confirm the copied files still match | Reproduced the Python, pip, SQLite, and missing-package results. All 21 files still matched the archive. |
| Repeat the Git status and manifest, lockfile, and environment-marker inventory | No Git repository or dependency declarations after setup | Git reported the expected absence of a repository with exit code 128. The first combined check surfaced that exit as a PowerShell error. The dedicated rerun validated the exit code and found zero manifest, lockfile, or environment-marker matches. |

### Remaining checks

- Prompt 2, after student authorization, should establish the local Vue–FastAPI connection. Check direct and proxied `/api/health` responses, verify the proxy fails when the backend stops, then verify recovery. Add tested startup and shutdown commands to the README.
- When the needed packages and features are available, check actual Yahoo Finance message receipt, SQLite persistence and replay, candle boundaries and volume semantics, feed unavailability and recovery, and browser-visible results. The documentation checkpoint required no application dependencies. A browser SmokeTest command is pending runnable UI and service entry points.

## Prompt 01a - Project governance, AI disclosure, and local Git baseline

Checkpoint date: 2026-11-12 (Eastern time). This student-added checkpoint documents the cumulative Assignment 4 sequence and prepares the Part 4.1 foundation for review. See [AI-USE.md](../AI-USE.md) for the disclosure and [Prompt 01a](../prompts/01a-project-governance-and-version-control.md) for the instructions. Its only workstation-specific path was replaced with a project-root reference for the staged record.

| Command or check | Expected | Observed |
| --- | --- | --- |
| `Get-Location`, `git --no-optional-locks rev-parse --show-toplevel`, and recursive inventory compared against the baseline | Exact project root, no enclosing repository, and only the existing foundation files | The root matched. Git returned exit 128 before initialization. The inventory matched the 27 expected files, with empty application directories and no runtime or generated artifacts. |
| SHA-256 comparison of local files against the supplied ZIP streams | 20 instructor prompts and one synthetic CSV match byte for byte | All 21 matched at preflight. |
| Repeat the documented Python probe and Node local module resolution | No project environment or application packages | The base interpreter and SQLite probe worked. FastAPI, Uvicorn, yfinance, and websockets did not import. Vue, Vite, and Lightweight Charts did not resolve locally. No project dependency was installed. |
| `git config --get user.name` and `git config --get user.email`, with values suppressed | Report configuration presence without printing identity | Both keys were unset in the effective Git configuration. Identity settings were untouched. |
| `git init -b main`, `git symbolic-ref --short HEAD`, `git remote`, `git rev-parse --verify --quiet HEAD`, and `git for-each-ref` | Local `main` with no commits, remotes, or other refs | Git initialized at the exact root. `main` is the initial branch awaiting its first commit. No remote or refs exist. |
| `git check-ignore --no-index` against sample path names | Ignore local output while allowing public-safe project files | 26 ignore cases and 19 allow cases passed, including SQLite sidecars, metadata, source, manifests and lockfiles, documentation, prompts, the CSV, blank `.env.example` paths, SQL initialization, and curated evidence. No probe files were created. |
| `git hash-object --no-filters` compared with the normal Git hash | Detect whether the current Git configuration would alter starter-file bytes | All 21 starter files produced the same raw and filtered hash. |
| `git add` with the 30 explicitly selected foundation paths | Populate the index for student review | Git could not create `.git/index.lock` under the workspace's read-only Git metadata permissions. The index remained empty. |
| Repeat the ZIP SHA-256 comparison, compare the full working-tree inventory, and scan candidate file contents | Exactly 30 intended files, with all starter bytes preserved and no credential-like values, private paths, or unexpected artifacts | The inventory matched. All 21 archive hashes matched again. The candidate content scan returned zero credential-like or private-path hits and found no trailing whitespace. Both application directories remained empty. |
| `git --no-optional-locks status --short --branch --untracked-files=all`, `git ls-files --stage`, and `git diff --cached --check` | Verify the complete staged candidate and check its whitespace | The status showed 30 untracked files and zero staged files. The cached diff check exited successfully on the empty index. The staged content, hash, and whitespace checks require a populated index. |

The checkpoint used local inspection, documentation edits, and Git commands. It created no application source, environment, dependency, runtime database, or network service and made no live Yahoo Finance request. Staging and verification of the populated index remain pending. Instructor Prompt 2 is the next implementation task after student authorization.

## Prompt 2 - Local Vue–FastAPI connection

Checkpoint date: 2026-11-12 (Eastern time). The student approved the exact package pins and project-local Python environment.

| Check | Expected | Observed |
| --- | --- | --- |
| Git branch, revision, status, and remotes | Clean `feature/assignment-4-part-1` at `474573e`, matching `main`, with zero remotes | Passed before setup. Both refs still point to `474573e` and the index is empty of staged changes. |
| Approved CPython executable with `-m venv --without-scm-ignore-files .\backend\.venv` | Project-local CPython 3.14.7 environment | Created successfully. The environment contains only bundled pip 26.2.1, and Git ignores it. |
| Binary-only dry run below | Resolve the approved packages and write a report inside the ignored environment | Exit 1. PyPI DNS resolution failed with `[Errno 11001] getaddrinfo failed`. pip then reported `No matching distribution found for fastapi==0.162.5` after receiving no package candidates. The report and lockfile were not created. Compatibility and dependency resolution remain unverified. |
| Check ports with `netstat -ano -p TCP` | No listeners on ports 8000 and 5173 following the setup stop | No listeners found on either port. |

```powershell
$venvPython = '.\backend\.venv\Scripts\python.exe'
& $venvPython -m pip install --dry-run --ignore-installed --only-binary=:all: --no-cache-dir --disable-pip-version-check --report .\backend\.venv\resolve.json -r .\backend\requirements.txt
```

Resume at the dry run once PyPI is reachable from the project shell. Then inspect the report and generate the Python lock before installing. Backend imports, `pip check`, the focused health test, npm resolution, lint, build, Playwright, production audit, and all HTTP and browser evidence remain pending. This attempt made no live market-data request.

### Prompt 2A - Bounded PyPI connectivity retry

Verified the expected worktree changes, empty index, feature branch and `main` at `474573e`, and unchanged instructor prompts. The existing environment reported CPython 3.14.7 and only `pip==26.2.1`. The four approved direct pins matched and ports 8000 and 5173 had no listeners.

The single probe attempted to resolve `pypi.org` with Python's `socket.getaddrinfo`, expecting DNS resolution followed by HTTP 200 from the official FastAPI metadata endpoint. DNS returned `gaierror` (Windows error 11001), so the probe skipped HTTPS. The dry run, lock generation, package installation, and application verification remain pending.

### Prompt 2B - Python verification and connection implementation

The explicitly authorized normal PowerShell installation used official PyPI after the project shell's DNS failures. The student reported that DNS succeeded and the official FastAPI 0.162.5 metadata endpoint returned HTTP 200. The project shell verified the resulting files and environment locally.

| Check | Expected | Observed |
| --- | --- | --- |
| Compare `backend/requirements.txt`, `backend/requirements.lock.txt`, the ignored resolution report, and installed metadata | Four approved direct pins, 17 resolved wheels, and no unexpected installed packages | All 17 installed application and test dependencies match the lock. The report lists wheels from the official PyPI file host, including Pydantic Core's CPython 3.14 Windows x64 wheel. Bundled pip remains 26.2.1. |
| Python version, imports, and `pip check` in `backend/.venv` | CPython 3.14.7, approved FastAPI/Uvicorn/Pydantic/HTTPX versions, consistent requirements | Passed. `pip check` reported `No broken requirements found.` |
| `python -B -m unittest discover -s tests -v` from `backend/`, using the local environment | Health test asserts HTTP 200, JSON content type, and exact body | The test started but produced no result before it was interrupted. It must be rerun. |
| `node --check` on the five frontend JavaScript files | Parse the entry point, configs, and browser test | All five passed. Vue compilation and lint are pending. |
| Approved npm install command in README | Resolve exact frontend pins and create `package-lock.json` | One attempt exited 1. DNS returned `getaddrinfo ENOTFOUND registry.npmjs.org` while requesting `@playwright/test`. The manifest and source are present. No lockfile or dependency directory was created. npm wrote its diagnostic log inside the ignored project cache. |
| Git and port checks | Same feature branch and baseline, empty index, no remote, ports 8000 and 5173 unused | Passed. No development server or browser was launched. |

Resume by running the README's npm installation command in normal PowerShell. Then run the backend test, frontend lint, build, production-only audit, and installed-Chrome SmokeTest. Direct and proxied response bodies, outage and recovery, and console results remain pending.

### Prompt 2 AutoLoop - Verification after manual npm installation

The student reported that the official npm registry returned HTTP 200, normal PowerShell installed 131 packages, and the production-only audit reported zero vulnerabilities. This checkpoint checked the resulting lock and local packages without making registry requests.

The seven direct pins matched the manifest, lockfile, and installed package metadata: `vue@3.5.44`, `vite@7.3.8`, `@vitejs/plugin-vue@6.0.4`, `eslint@9.39.5`, `eslint-plugin-vue@10.8.0`, `vue-eslint-parser@10.4.0`, and `@playwright/test@1.64.1`.

| Check | Expected | Observed |
| --- | --- | --- |
| Compare Python lock and installed metadata, import FastAPI/Uvicorn/Pydantic/HTTPX, and run `pip check` | 17 locked packages plus pip 26.2.1 on CPython 3.14.7, with consistent dependencies | All pins matched, all four imports passed, and pip reported `No broken requirements found.` |
| `node_modules\.bin\esbuild.cmd --version` | Installed esbuild executable runs | Exit 0, version 0.28.2, matching the JavaScript API version. The reported `node install.js` post-install script remains unapproved. |
| `npm.cmd run lint` | ESLint exits 0 with zero warnings | Passed. The npm support-window warning for ESLint 9.39.5 is an installation warning and did not affect lint. |
| `npm.cmd run build` | Vite exits 0 and produces `dist/` | Passed with Vite 7.3.8, 10 modules transformed, and HTML, CSS, and JavaScript produced. The build succeeded with the esbuild post-install script unapproved. |
| Focused backend unittest with a 12-second `faulthandler` deadline | Assert status 200, JSON content type, and exact response bytes | Timed out before reaching the test body. The stack stopped in Windows asyncio's self-pipe setup at `socket._fallback_socketpair` → `accept`. A separate bounded Python loopback probe returned `PermissionError` with Windows error 10013. |
| `npm.cmd run test:connection` | Vite becomes reachable, then installed Chrome verifies direct and proxied health, outage, recovery, and console | Playwright did not reach the browser assertions. The Vite web-server startup check did not become ready and the run was interrupted. A separate bounded Node loopback probe returned `EACCES` during connect. No HTTP response or browser console was observed. |
| `netstat -ano -p TCP`, `git status --short --ignored=matching`, and staged/tracked path checks | Both ports released and generated paths ignored, with nothing staged | No listeners on 8000 or 5173 after the interrupted run. The Python environment, npm cache, dependency directory, and build output were ignored. The index contained no staged changes and no generated files were tracked. |

AutoLoop ran one diagnostic pass and zero correction cycles. The backend hang occurred before application code ran, and independent Python and Node probes confirmed loopback access failures in the project shell. Application and test source were left as written. Run the focused backend test and the Chrome SmokeTest from normal PowerShell with loopback access to complete this checkpoint. The expected HTTP 200 body for both endpoints is `{"status":"healthy"}`.

### Prompt 2C - Windows backend-stop assertion

- Normal PowerShell backend unittest, as reported by the student. One test passed in 0.115 seconds with zero failures, including the exact response-body assertion.
- First Chrome SmokeTest in normal PowerShell, as reported by the student. Uvicorn started. Both `http://127.0.0.1:8000/api/health` and `http://127.0.0.1:5173/api/health` returned HTTP 200 with the exact body `{"status":"healthy"}`. Chrome showed the pending and healthy states.
- Immediately after the intentional backend stop, the direct request failed with `read ECONNRESET`. The assertion expected only `ECONNREFUSED`, so the run ended before the proxy outage, visible unavailable state, restart, recovery, and final console checks.
- AutoLoop cycle 1 changed only the post-shutdown assertion to `/ECONN(?:REFUSED|RESET)/`. On Windows, a fresh connection to the stopped server can be refused, while a connection the client reuses can be reset. The pre-start refusal check and all later outage, recovery, console, and cleanup assertions remain intact.
- `node --check frontend/tests/connection.spec.js` and `npm.cmd run lint` passed, with zero lint warnings. Playwright output paths are ignored. The restricted shell did not rerun the browser test. Full SmokeTest verification remains pending.

From the project root in normal PowerShell, run `npm.cmd --prefix .\frontend run test:connection`.

### Prompt 2D - Completed normal-PowerShell verification

The backend and browser results below are the student's normal-PowerShell evidence. Final local checks used the installed dependencies without registry or loopback requests.

| Check | Observed result |
| --- | --- |
| From `backend/`, run `.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v` | `test_health_returns_exact_json` passed. One test ran in 0.115 seconds, result `OK`. The status, JSON content type, and exact response bytes matched. |
| From the root, run `npm.cmd --prefix .\frontend run test:connection` | One test passed using installed Chrome, in 11.1 seconds total and 4.8 seconds for the test itself. |
| Healthy path | Uvicorn started on `127.0.0.1:8000`. Both the direct `http://127.0.0.1:8000/api/health` and proxied `http://127.0.0.1:5173/api/health` requests returned HTTP 200 with the exact body `{"status":"healthy"}`. Chrome displayed the pending and healthy states. |
| Intentional outage | The test stopped FastAPI. Vite returned HTTP 500 and logged the expected upstream `ECONNREFUSED` messages. Chrome displayed `Backend unavailable.` and omitted the healthy JSON. |
| Recovery and console | The test restarted FastAPI. Both routes returned HTTP 200 and the exact healthy JSON again, and Chrome showed the healthy state. There were zero unexpected page or application-console errors and one expected failed-resource console error during the outage. |
| Cleanup | The immediate Windows listing showed closed, FIN_WAIT, and briefly retained socket states. The later bounded listening-socket query found no listeners on ports 8000 and 5173. Its process-owner query therefore returned no processes. |
| Local dependency checks | All 17 Python packages matched the lock, FastAPI/Uvicorn/Pydantic/HTTPX imports passed, and `pip check` reported no broken requirements. All seven approved frontend direct pins matched the manifest, lockfile, and installed tree. |
| Local syntax, lint, and build | Three Python files compiled in memory, five JavaScript files passed `node --check`, and the Vue single-file component parsed. `npm.cmd run lint` passed with zero warnings, and `npm.cmd run build` passed with 10 modules transformed. |
| esbuild and npm audit | The direct esbuild CLI returned 0.28.2. The production build passed with the reported `node install.js` post-install script still unapproved. The student's production-only npm audit reported zero vulnerabilities. npm's support-window warning for pinned ESLint 9.39.5 remains non-failing. |
| Final workspace checks | `git diff --check` and the untracked-file whitespace scan passed. All 20 instructor prompts and the sample CSV matched the starter archive by SHA-256. The credential and private-path scans found no matches in 44 tracked or review-candidate files. No SQLite database or sidecar was found, and the local verification made no Yahoo Finance request. The environment, npm cache, dependency tree, build output, Playwright output, and logs were covered by ignore rules. No generated files were staged or tracked. A local port inventory confirmed zero listeners on 8000 and 5173. |
| Final Git state | `feature/assignment-4-part-1` and `main` both point to `474573e`. There are no staged changes or remotes. The working tree has four modified documentation files and 14 untracked Prompt 2 files for review. |

#### Failed approaches and revisions for the curated evidence log

| Failed approach | Revision | Verified result |
| --- | --- | --- |
| Resolve PyPI and the npm registry from the restricted project shell. PyPI returned Windows DNS error 11001 and npm returned `ENOTFOUND`. | Use explicitly approved normal PowerShell sessions with official PyPI and npm. Retain the exact pins, binary-only Python lock, and npm lockfile. | Both installs succeeded. Local package metadata matched the locks and the approved direct pins. |
| Run the loopback-dependent tests in the restricted shell. The Python event loop stalled at socket setup and the Vite readiness check could not connect. | Run the backend unittest and installed-Chrome SmokeTest in normal PowerShell with loopback access. | The backend test passed, and Chrome reached the direct and proxied HTTP endpoints. |
| Expect only `ECONNREFUSED` immediately after deliberately stopping FastAPI. Windows returned `read ECONNRESET`. | Allow exactly the refusal and reset error codes on the post-shutdown direct-request assertion. A new socket can be refused and a reused socket can be reset. Keep the proxy, browser, recovery, console, and cleanup assertions. | The corrected Chrome run passed the complete outage and recovery flow and released both listening ports. |

Prompt 2 verifies local Vue–Vite–FastAPI HTTP connectivity. Yahoo Finance availability, live data, SQLite persistence, candlestick correctness, and WebSocket market streaming remain outside this checkpoint.

## Prompt 3 - Synthetic one-minute CSV history

The starting feature branch was clean at `0954655`. The project had no remote or SQLite file, and Prompt 2's passing health test and Chrome SmokeTest were documented. The instructor archive was verified before editing. This checkpoint made no Yahoo Finance request.

| Check | Observed result |
| --- | --- |
| SHA-256 of `prompts/data/sample-candles.csv` and `backend/data/sample-candles.csv` | Both files have SHA-256 `331afdd6729190444595cb8df1a02d3c213e16fc7521400797a110503df2dfa8`. The runtime fixture is a byte-for-byte copy. |
| From `backend/`, run `.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p test_history.py -v -k HistoryLoaderTest` | Nine loader tests passed. They covered the sample, ordering, UTC normalization, duplicates, invalid timestamps, nonnumeric and nonfinite prices, invalid volume, impossible OHLC values, headers, and row width. |
| Compile Python sources in memory and import FastAPI, Uvicorn, Pydantic, HTTPX, and the app | Five Python files compiled, the imports passed, and FastAPI generated the history response schema. Direct handler checks confirmed the sample and the generic HTTP 500 detail for an unreadable file. |
| `.\.venv\Scripts\python.exe -B -m pip --disable-pip-version-check check` from `backend/` | No broken requirements found. |
| `npm.cmd run lint` and `npm.cmd run build` from `frontend/` | ESLint passed with zero warnings. Vite built successfully with 10 modules transformed. |
| Full backend unittest discovery with a 12-second diagnostic deadline | The restricted shell timed out in Windows asyncio's internal socket setup before the unchanged health test reached its assertions. The later normal-PowerShell run is recorded below. |
| Local TCP loopback probe | The restricted shell returned `PermissionError` with Windows error 10013. The later running HTTP check was performed in normal PowerShell. |
| Git, ignore, credential, private-path, and fixture checks | `git diff --check` and the untracked-file whitespace scan passed. Credential and private-path scans found no matches in 47 tracked or review-candidate files. All 20 instructor prompts and the source CSV still matched the starter archive by SHA-256. The backend fixture is eligible for tracking, and runtime output remains ignored. No SQLite files or port 8000 listener were found. The feature branch remains at `0954655` and `main` at `474573e`, with no staged changes or remote. |

The second row matched all six fixture values in the loader and the direct handler. Its inclusive UTC interval is `[14:31:00Z, 14:32:00Z)`.

| timestamp | open | high | low | close | volume |
| --- | ---: | ---: | ---: | ---: | ---: |
| `2026-11-09T14:31:00Z` | 102 | 104 | 100 | 101 | 850 |

### Prompt 3A - Completed normal-PowerShell verification

The student ran the complete suite and verified both endpoints in normal Windows PowerShell 5.1. The results below are from that session.

| Check | Observed result |
| --- | --- |
| Complete backend unittest discovery | 12 tests passed in 0.667 seconds. This includes the unchanged health test, nine loader tests, the exact history field and type test, and the safe error test for missing and malformed files. An asyncio diagnostic reported that one task took 0.208 seconds. The task passed. |
| `GET /api/history` | HTTP 200 with exactly three candles in ascending timestamp order. Every field in every row matched the instructor CSV. |
| Second HTTP candle | `{"timestamp":"2026-11-09T14:31:00Z","open":102.0,"high":104.0,"low":100.0,"close":101.0,"volume":850}` |
| `GET /api/health` | HTTP 200 with exact body `{"status":"healthy"}`. |
| Cleanup | The test server stopped and a final query found no listener on port 8000. |
| Final local regression checks | Python syntax and imports passed for the five backend source and test files. `pip check` found no broken requirements. Nine focused loader tests passed in 0.145 seconds. Frontend ESLint passed with zero warnings and Vite built 10 modules successfully. |
| Repeatable command check | Windows PowerShell 5.1 parsed the full block below. Its comparison code accepted three matching fixture rows and rejected an incorrect second-row volume in an offline check. The successful running HTTP evidence is from the student session. |
| Final workspace checks | `git diff --check` passed. Credential and private-path scans found no matches in 47 files. All 20 instructor prompts and the source CSV still matched the starter archive, and both fixture copies still shared one SHA-256. No SQLite file or listener on port 8000 was found. The local checks made no Yahoo Finance request. Generated output remained ignored and untracked. |

#### Verification-command revisions

| First approach | Revised approach and result |
| --- | --- |
| An inline `python -c` wrapper contained nested quotes around the unittest arguments. Windows PowerShell 5.1 stripped the inner quotes when building the native command line. Python treated `unittest`, `discover`, and the other argument values as names and raised `NameError`. | Run `.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v` directly from `backend/`. All 12 tests passed. |
| The HTTP comparison wrapped `$historyResponse.Content \| ConvertFrom-Json` in `@()`. Windows PowerShell 5.1 produced one nested array object, so the script counted one item. The HTTP response contained three candles. | Assign the decoded JSON directly to `$history` and compare the rows individually. The three rows and all six values of the second candle matched, and the listening port was released. |

Both issues were in the verification commands. The application and tests stayed as implemented in Prompt 3. The endpoint serves synthetic practice data. Live Yahoo Finance connectivity, SQLite persistence, candlestick charting, market-data WebSockets, and replay remain pending.

### Bounded normal-PowerShell check

Run this block from the project root in normal Windows PowerShell with loopback access. It runs the full backend suite and verifies both HTTP endpoints. It requires port 8000 to be free and stops only the Uvicorn process tree it starts.

```powershell
& {
    $ErrorActionPreference = 'Stop'

    function Get-HistoryListener {
        $connections = netstat.exe -ano -p TCP
        if ($LASTEXITCODE -ne 0) { throw 'Could not inspect local TCP listeners.' }
        $connections | Select-String -Pattern '^\s*TCP\s+\S+:8000\s+\S+\s+LISTENING\s+\d+\s*$'
    }

    if (Get-HistoryListener) { throw 'Port 8000 already has a listener.' }
    $fixture = @(Import-Csv -LiteralPath .\prompts\data\sample-candles.csv)
    if ($fixture.Count -ne 3) { throw 'Expected three instructor fixture rows.' }

    Push-Location .\backend
    $server = $null
    try {
        .\.venv\Scripts\python.exe -B -m unittest discover -s tests -v
        if ($LASTEXITCODE -ne 0) { throw 'Backend unittest discovery failed.' }
        if (Get-HistoryListener) { throw 'Port 8000 already has a listener.' }

        $server = Start-Process -FilePath (Resolve-Path .\.venv\Scripts\python.exe).Path `
            -ArgumentList '-B', '-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', '8000' `
            -WorkingDirectory (Get-Location).Path -WindowStyle Hidden -PassThru

        $healthUrl = 'http://127.0.0.1:8000/api/health'
        $clock = [Diagnostics.Stopwatch]::StartNew()
        $healthResponse = $null
        do {
            if ($server.HasExited) { throw 'Uvicorn exited before becoming ready.' }
            try {
                $healthResponse = Invoke-WebRequest -UseBasicParsing -Uri $healthUrl -TimeoutSec 2
            } catch {
                Start-Sleep -Milliseconds 200
            }
        } until ($healthResponse -or $clock.Elapsed.TotalSeconds -ge 10)

        if (-not $healthResponse) { throw 'Uvicorn did not become ready.' }
        if ($healthResponse.StatusCode -ne 200 -or $healthResponse.Content -cne '{"status":"healthy"}') {
            throw 'Health response did not match HTTP 200 and the exact JSON body.'
        }

        $historyResponse = Invoke-WebRequest -UseBasicParsing `
            -Uri 'http://127.0.0.1:8000/api/history' -TimeoutSec 2
        if ($historyResponse.StatusCode -ne 200) {
            throw 'Expected HTTP 200 with the history envelope.'
        }
        $envelope = $historyResponse.Content | ConvertFrom-Json
        if ($envelope.symbol -cne 'AAPL' -or $envelope.interval -cne '1m') {
            throw 'Expected the default AAPL one-minute history.'
        }
        $history = $envelope.candles
        if ($history.Count -ne 3) { throw 'Expected three history candles.' }

        $culture = [Globalization.CultureInfo]::InvariantCulture
        $fields = 'close,high,low,open,timestamp,volume'
        for ($i = 0; $i -lt $fixture.Count; $i++) {
            $row = $history[$i]
            $expected = $fixture[$i]
            if ((($row.PSObject.Properties.Name | Sort-Object) -join ',') -cne $fields) {
                throw "Unexpected fields in row $($i + 1)."
            }
            if ($row.timestamp -cne $expected.timestamp -or
                ($i -gt 0 -and [string]::CompareOrdinal($history[$i - 1].timestamp, $row.timestamp) -ge 0)) {
                throw "Timestamp or order mismatch in row $($i + 1)."
            }
            foreach ($field in 'open', 'high', 'low', 'close') {
                if (($row.$field -isnot [ValueType]) -or $row.$field -is [bool] -or
                    $row.$field -ne [double]::Parse($expected.$field, $culture)) {
                    throw "Price mismatch for $field in row $($i + 1)."
                }
            }
            if (($row.volume -isnot [int] -and $row.volume -isnot [long]) -or
                $row.volume -ne [long]::Parse($expected.volume, $culture)) {
                throw "Volume mismatch in row $($i + 1)."
            }
        }
        if ($history[1].timestamp -cne '2026-11-09T14:31:00Z') {
            throw 'The second candle did not match the expected minute.'
        }

        "GET /api/history HTTP 200, three ordered rows match the fixture."
        $history[1] | ConvertTo-Json -Compress
        'GET /api/health HTTP 200 {"status":"healthy"}'
    } finally {
        try {
            if ($server -and -not $server.HasExited) {
                taskkill.exe /PID $server.Id /T /F | Out-Null
                if (-not $server.WaitForExit(5000)) { throw 'Uvicorn shutdown timed out.' }
            }
        } finally {
            Pop-Location
            if (Get-HistoryListener) { throw 'Port 8000 still has a listener.' }
            'Port 8000 released.'
        }
    }
}
```

## Prompt 4 - Synthetic candlestick and volume chart

Preflight confirmed a clean `feature/assignment-4-part-1` at `c683818`, with the verified health checkpoint `0954655` in its history and `main` at `474573e`. The existing fixture and history route supplied three synthetic one-minute UTC candles. The student ran the proposed install in normal PowerShell with `--ignore-scripts`. The manifest and lockfile added `lightweight-charts@5.3.0` and locked its transitive dependency `fancy-canvas@2.1.0`. No other dependency versions changed.

| Check | Observed result |
| --- | --- |
| Import the chart exports from the frontend | `version()` returned 5.3.0. `createChart`, `CandlestickSeries`, and `HistogramSeries` resolved. |
| Focused backend regression | Nine history loader tests passed. Direct handler checks confirmed the existing health response and the three history rows, including the exact second candle. `pip check` passed. Backend code and fixtures were unchanged. |
| `npm.cmd run lint` and `npm.cmd run build` from `frontend/` | ESLint passed with zero warnings. Vite production build passed with 19 modules transformed. |
| Installed Chrome with the production bundle and fixture rows supplied in memory | Three distinct candle bodies, including 14:30 and 14:31, rendered above aligned volume bars. Selecting or hovering November 9, 2026 at 14:31 UTC displayed open 102, high 104, low 100, close 101, and 850 shares. The TradingView link was present and no page errors were observed. |
| `npm.cmd run test:connection -- --global-timeout=15000` from `frontend/` | The running-app SmokeTest timed out during Playwright web-server setup. A separate local TCP probe returned Windows error 10013. The offline Chrome check used fixture rows in memory. End-to-end rendering over the running Vite proxy remains pending. |
| Scope and cleanup | Ports 8000 and 5173 had no listeners afterward. All 21 starter archive hashes still matched. `git diff --check` passed. Generated output remained ignored, and the index was empty. |

The first Chrome fixture run exposed a template reference collision: `ref="chart"` resolved to the chart API variable instead of the DOM element. Using a distinct `chartHost` template ref corrected initialization. A second run showed the canvas test was counting price-axis label pixels as candle pixels. Restricting the test to the plot-width canvases corrected the assertion. The repeated fixture check passed.

From the project root in normal PowerShell, run `npm.cmd --prefix .\frontend run test:connection` with ports 8000 and 5173 free. The test starts Vite and Uvicorn, checks the real history response through the chart, and repeats the connection, outage, and recovery checks. The chart displays synthetic practice data.

### Prompt 4 AutoLoop - Favicon console error

The student reported that the normal-PowerShell SmokeTest passed the chart, direct and proxied health, backend outage, and recovery checks. The final console assertion failed because Chrome requested `/favicon.ico` and Vite returned HTTP 404.

Added an inline 32 × 32 SVG favicon to `frontend/index.html`. The explicit icon gives Chrome a local resource without a separate HTTP request. The console assertion and its existing allowance for the intentional health outage were preserved. The first isolated Chrome check decoded the icon but reported a default intrinsic size of 150 × 150. Adding explicit SVG dimensions made the size check pass.

| Check | Observed result |
| --- | --- |
| `npm.cmd --prefix .\frontend run test:connection` | The project shell stalled at Vite readiness, before browser assertions. A separate loopback probe returned Windows error 10013. The run was interrupted. A complete post-fix run in normal PowerShell is still pending. |
| Installed Chrome with the production bundle and intercepted fixture responses | Chrome decoded the inline favicon as 32 × 32 and showed close 101 and volume 850 shares at 14:31 UTC. Chrome recorded no `/favicon.ico` request, page error, or console error during this check. |
| ESLint and production build | Lint passed with zero warnings. The build passed with 19 modules transformed. |
| Git and service cleanup | `git diff --check` passed. The final listener check found no listeners on ports 8000 and 5173. |

## Prompt 05 - Yahoo Finance dependencies

Preflight found a clean `feature/assignment-4-part-1` at `c769901`, `main` at `474573e81efca7b4921cd602f4dee7803f804f36`, an empty index, and no remote. The existing `backend/.venv` uses CPython 3.14.7 and pip 26.2.1. The original 17 application pins matched the installed distributions, and `pip check` passed.

The student reported a successful binary-only dry run from official PyPI in normal PowerShell and approved its 19 exact additions. Added `yfinance==1.8.0` and `websockets==17.4` to the declaration. The updated lock contains all 36 pins, including the original 17 at their existing versions.

Run the following from the project root in normal PowerShell to install the approved lock into the existing environment. The expected result is 36 matching application distributions, with the original 17 retained.

```powershell
.\backend\.venv\Scripts\python.exe -B -m pip --isolated --disable-pip-version-check install --only-binary=:all: --no-cache-dir --index-url https://pypi.org/simple --timeout 5 --retries 0 -r .\backend\requirements.lock.txt
```

| Check | Observed result |
| --- | --- |
| Binary-only install from the complete lock | The single project-shell attempt exited 1. pip returned `No matching distribution found for beautifulsoup4==4.15.0` with no candidates. A DNS check for `pypi.org` returned Windows error 11001. No second install was attempted. |
| Installed inventory and `pip check` | `pip list --format=freeze` matched the original 17 application pins after the failed attempt. `pip check` reported `No broken requirements found.` |
| `.\.venv\Scripts\python.exe -B -m unittest discover -s tests -p test_history.py -k HistoryLoaderTest -v` from `backend/` | All nine loader tests passed in 0.120 seconds. |
| Direct Python handler checks | The health handler produced `{"status":"healthy"}`. The history handler produced three ordered synthetic candles with the exact 14:31 UTC row, including close 101 and volume 850. |

### Prompt 05 - Bounded AAPL check

The student completed the locked binary wheel installation in normal PowerShell. The project interpreter was confirmed as `backend/.venv/Scripts/python.exe` with CPython 3.14.7 and pip 26.2.1. `importlib.metadata.distributions()` matched all 36 application pins by normalized package name and exact version. `from yfinance import WebSocket` succeeded, the imported versions were yfinance 1.8.0 and websockets 17.4, and `python -B -m pip --disable-pip-version-check check` reported `No broken requirements found.`

The complete backend discovery command, `.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v` from `backend/`, reached a 20-second deadline with the default Windows asyncio loop. An initial diagnostic runner using a named pipe also failed to start the async tests successfully. The successful process-local runner replaced the loop's TCP wake-up socket with short polling for queued callbacks and ran discovery on a worker thread. This ran all 12 existing tests, including the in-process ASGI route tests, without editing tests or application code. All 12 passed in 0.690 seconds before the network check and in 0.236 seconds afterward. Use the standard discovery command in normal PowerShell.

#### Restricted project shell attempt

| Check | Expected | Observed |
| --- | --- | --- |
| `netstat.exe -ano -p tcp` before the probe | No listeners on 8000 or 5173 | Both ports were free. |
| `.\backend\.venv\Scripts\python.exe -B -` from the project root, with the one-shot probe supplied on stdin | Call `yfinance.WebSocket(verbose=False).subscribe("AAPL")` once and listen for one qualifying AAPL update | The one connection attempt started at `2026-11-13T04:40:16.275599Z` and ended at `2026-11-13T04:40:16.280076Z`. DNS resolution for `streamer.finance.yahoo.com` failed with `gaierror` 11001. The WebSocket never opened. The subscription could not be sent. |
| Probe bounds and output | Five-second handshake timeout, 20-second receive deadline measured from probe start, two-second close timeout, and a 28-second worker watchdog. No retry or redirect follow-up. Emit only normalized evidence. | The attempt ended before any timeout. No price, provider timestamp, receipt timestamp, or volume was observed. There was no payload to retain or print. |
| Probe cleanup and `netstat.exe -ano -p tcp` afterward | Probe process exits, with no probe TCP entries or project port listeners | The worker exited. No probe TCP entries or listeners on 8000 or 5173 remained. |

#### Separately authorized normal-PowerShell attempt

The student ran the approved one-shot probe from the project root in normal PowerShell using `.\backend\.venv\Scripts\python.exe -B -`. The command used yfinance's synchronous WebSocket client, one AAPL-only subscription, a 25-second overall bound, and no retries. The exact output was:

```json
{"outcome": "timeout", "dns_resolved": true, "websocket_opened": true, "ticker": "AAPL"}
```

DNS resolution for `streamer.finance.yahoo.com` succeeded and the Yahoo Finance WebSocket opened. No qualifying AAPL update arrived within the bound. The probe ended without a price, source timestamp, backend receipt timestamp, volume, or retry. The later integrated run verified actual AAPL receipt. See [Supplemental Prompt 08a](#supplemental-prompt-08a---bounded-live-evidence).

#### Final regression and cleanup

| Check | Observed result |
| --- | --- |
| Installed lock and `pip check` | All 36 pinned distributions matched `backend/.venv`. `yfinance==1.8.0`, `websockets==17.4`, and the WebSocket import were verified. pip reported `No broken requirements found.` |
| Complete backend discovery | All 12 tests passed in 0.280 seconds with the process-local asyncio runner described above. |
| `npm.cmd --prefix frontend run lint` | ESLint passed with zero warnings. |
| `npm.cmd --prefix frontend run build` | Vite 7.3.8 built the production bundle and transformed 19 modules. |
| Process and TCP cleanup | `Get-Process` found no running Python or Node processes. `netstat.exe -ano -p tcp` found no project listeners on 8000 or 5173 and no remaining probe connection. |
| `git check-ignore` and `git ls-files` | The virtual environment, dependencies, caches, build output, and local test artifacts remain ignored and untracked. |

## Prompt 06 - SQLite observation recorder

Preflight found a clean `feature/assignment-4-part-1` at `0fe1358`, `main` at `474573e81efca7b4921cd602f4dee7803f804f36`, an empty index, and no remote. The identity and revision policy was documented before implementation. The existing Python 3.14.7 environment provided SQLite 3.50.4. The checks used constructed data and made no Yahoo connection.

| Check | Expected | Observed |
| --- | --- | --- |
| `python -B -m app.observations --db <disposable-path>` twice using `backend/.venv` | Create schema version 1 and reopen it idempotently | Both processes reported `Observation database ready (schema version 1).` The test suite also verified unchanged bytes on reopen. |
| Recorder unittest discovery from `backend/` with `-p test_observations.py -v` | Verify schema version, foreign keys, deduplication, revisions, source and receipt ordering, persistence, unsupported-version refusal, invalid-input rollback, and the Yahoo adapter | All 12 tests passed in 0.402 seconds. Foreign keys were enabled on each tested connection. The invalid write rolled back and a subsequent write succeeded. |
| Complete backend unittest discovery from `backend/` | Pass the recorder tests and existing health and synthetic-history checks | All 24 tests passed in 0.622 seconds using the process-local asyncio test runner documented in Prompt 05. The runner substitutes polling for the restricted Windows shell's TCP wakeup socket. |
| Installed yfinance descriptor comparison | Match the adapter allowlist to the pinned release | The adapter covers all 33 decoded `PricingData` field names. |
| `.\backend\.venv\Scripts\python.exe -B -m pip --disable-pip-version-check check` | No broken requirements | Passed. No dependency was added or changed. |
| `npm.cmd --prefix frontend run lint` and `npm.cmd --prefix frontend run build` | Zero ESLint warnings and a successful production bundle | Both passed. Vite 7.3.8 transformed 19 modules. |
| `git diff --check`, whitespace check for new files, and credential and private-path scans | No whitespace errors, credential-pattern matches, or private absolute paths in the changes | Passed. |
| Runtime, ignore, and listener checks | No database or sidecars remain. Runtime paths are ignored and project ports are free. | Passed. Git ignores the default database path and its sidecars, the virtual environment, dependencies, and build output. Ports 8000 and 5173 had no listeners. |

### Constructed observation and restart demonstration

A Python backend writer process submitted the following three inputs in order. All were labeled `constructed_test`. Each used ticker `AAPL`, test event ID `constructed-event-1`, and source timestamp `1794234600123` ms (`2026-11-09T14:30:00.123000Z`). The test source supplied `day_volume` as `"5000"` and `last_size` as `0` without assigning volume semantics.

| Input | Receipt time (UTC) | Price | Returned ID | Inserted | Stored rows |
| --- | --- | ---: | ---: | --- | ---: |
| First observation | 14:30:02 | 100.0 | 1 | Yes | 1 |
| Exact repeat | 14:30:03 | 100.0 | 1 | No | 1 |
| Verified revision | 14:30:04 | 101.0 | 2 | Yes | 2 |

After the writer exited, a fresh Python backend process reopened the same disposable database and read these rows in receipt order:

| Observation ID | Price | Receipt time (UTC) | Revises | Selected source evidence | Fingerprint |
| ---: | ---: | --- | ---: | --- | --- |
| 1 | 100.0 | `2026-11-09T14:30:02.000000Z` | — | `{"currency":"USD","test_revision":1}` | `90867022bb70ed97c5b5ff5af00225fb6c42d4485d9251cdf6553b9a076d652c` |
| 2 | 101.0 | `2026-11-09T14:30:04.000000Z` | 1 | `{"currency":"USD","test_revision":2}` | `5de297c499d635d61c6197a1d836c849175124496fcae41e9a084b2ab7bfce9b` |

Historical reads retained the earlier price. The repeat returned ID 1 without creating a countable row or changing its receipt time. The current-only read returned ID 2. The writer and reader used separate Python processes without starting the HTTP service. The disposable database and its directory were removed afterward.

## Prompt 07 - One-minute candles

Preflight found a clean `feature/assignment-4-part-1` at `54da86d`, `main` at `474573e81efca7b4921cd602f4dee7803f804f36`, an empty index, and no remote. The checkpoint used constructed observations in disposable SQLite databases, without a Yahoo request or access to the default runtime database.

The instructor fixture for November 9, 2026 used a 14:59:59 UTC baseline of 1000 and three in-minute cumulative totals of 1004, 1009, and 1011. The 15:00 UTC candle volume was `1011 - 1000 = 11`.

| Constructed scenario | UTC evaluation time | Expected O/H/L/C/V and completion | Observed |
| --- | --- | --- | --- |
| All observations before the boundary | `15:00:59.999999` | `100/103/100/101/11`, false | Matched |
| All observations at the boundary | `15:01:00` | `100/103/100/101/11`, true | Matched |
| 15:00:20 observation still pending | `15:01:00` | `100/101/100/101/11`, true | Matched |
| 15:00:20 observation delivered late | `15:01:01` | `100/103/100/101/11`, true | Matched |

Each scenario checked timestamp `2026-11-09T15:00:00Z`, the exact six market-data keys, and separate `is_complete`. A verified correction changed price 103 to 98, giving high 101 and low 98 while the original 103 remained available in historical reads. A separate test moved a corrected observation across a minute boundary and confirmed the old empty candle disappeared.

| Check | Expected | Observed |
| --- | --- | --- |
| Complete backend unittest discovery from `backend/` | Pass candle, recorder, health, and synthetic history tests | All 41 tests passed in 1.965 seconds using the process-local asyncio test runner documented in Prompt 05. The 17 candle tests cover the fixture, late arrival, revisions, duplicate exclusion, equal-time ordering, missing and invalid volume, resets, zero volume, empty minutes, source and ticker isolation, and UTC boundaries. |
| `.\backend\.venv\Scripts\python.exe -B -m pip --disable-pip-version-check check` | No broken requirements | Passed. No dependency was added or changed. |
| `npm.cmd --prefix frontend run lint` and `npm.cmd --prefix frontend run build` | Zero ESLint warnings and a successful production bundle | Both passed. Vite 7.3.8 transformed 19 modules. |
| Git, credential, private-path, generated-file, and runtime-database checks | No whitespace errors, credential or private-path matches, or tracked generated files | Passed, including whitespace checks on new files. The disposable databases were removed and no runtime database or sidecars remained. Ports 8000 and 5173 had no listeners. |

## Prompt 07A - Regular-session timeframes

Resumed on `feature/assignment-4-part-1` at `b9ed96c` with the two approved dependency-file edits, an empty index, no remote, and `main` at `474573e81efca7b4921cd602f4dee7803f804f36`. Normal PowerShell installed the four approved wheels after the restricted shell failed to resolve PyPI (Windows error 11001). Before source edits, all 40 installed distributions matched the lock, `exchange_calendars` imported at version 4.13.2, and `pip check` passed. The 36 original pins were preserved.

| Deterministic calendar check | Observed |
| --- | --- |
| `get_calendar("XNAS")` | Calendar name `XNYS`, the shared regular U.S. equity schedule with no separate Nasdaq-specific exception calendar |
| Regular session, November 9, 2026 | 14:30–21:00 UTC, 390 minutes |
| Thanksgiving, November 26, 2026 | No regular session |
| Early close, November 27, 2026 | 14:30–18:00 UTC, 210 minutes |
| March 6 to March 9, 2026 | 09:30 New York open shifted from 14:30 UTC to 13:30 UTC |

| Candle check | Observed |
| --- | --- |
| Three instructor minutes in `5m` | `2026-11-09T14:30:00Z`, O/H/L/C/V `100/105/99/104/3550`, partial 3/5 |
| Same minutes in `1d` | Same timestamp and values, partial 3/390 |
| Add 14:35 UTC and next session open | Second five-minute window at 14:35, same first daily candle with 4/390, and a new daily candle at the next open |
| Hour alignment and early close | `14:30`, `15:30`, and `17:30` buckets; the last early-close bucket expected 30 minutes and completed at 18:00 UTC |
| Cutoff, late receipt, revision, unknown volume, and malformed input | The snapshot excluded later minutes and used the earlier revision before its correction arrived. Unknown volume propagated as `null`; a known zero stayed `0`. Unsupported or malformed requests returned bounded 422 responses. |

| Verification | Observed |
| --- | --- |
| Complete backend unittest discovery | All 52 tests passed with the process-local asyncio runner documented in Prompt 05, including health, recorder, synthetic history, and one-minute candle regressions. The pinned calendar emitted a pandas deprecation warning during schedule construction. |
| `npm.cmd --prefix frontend run lint` and `npm.cmd --prefix frontend run build` | ESLint passed with zero warnings and the production bundle built successfully. |
| Offline Chrome chart check | Intercepted requests served the built bundle and the fixture envelope. Chrome showed the three chart choices, the original 14:31 values, and the difference between unavailable and zero volume. No page errors were observed. |
| `npm.cmd --prefix frontend run test:connection -- --global-timeout=15000` | Timed out during Vite setup before assertions. Repeat `npm.cmd --prefix frontend run test:connection` in normal PowerShell with loopback access. |
| `git diff --check` and safety scans | Passed. The changed content had no credential-pattern or private-path matches. Generated files remained ignored and untracked. No runtime database or sidecars remained, and ports 8000 and 5173 had no listeners. No Yahoo request was made. |

## Prompt 08 - Market feed WebSocket

The original precheck confirmed a clean `feature/assignment-4-part-1` at `3bbe00f`, `main` at `474573e81efca7b4921cd602f4dee7803f804f36`, an empty index, and no remote. Verification resumed with the Prompt 08 edits in the working tree. No dependency files changed and no Yahoo request was made. The mock feed used constructed AAPL observations and disposable SQLite databases.

| Check | Expected | Observed |
| --- | --- | --- |
| Installed metadata compared with `backend/requirements.lock.txt` and `.\backend\.venv\Scripts\python.exe -B -m pip check` | All 40 pins match, with no broken requirements | 40 of 40 matched. `No broken requirements found.` |
| `.\.venv\Scripts\python.exe -B -m unittest discover -s tests -v` from `backend/` | All backend regressions pass | 67 tests passed in 7.629 seconds with the process-local Windows asyncio polling runner described in Prompt 05. An initial runner variant hit Windows error 10022 when selecting on an empty descriptor set. Polling briefly when the set is empty resolved it. The runner made no project source edits. |
| In-process FastAPI WebSocket tests | History/snapshot parity, timestamp upserts, persistence before publication, deduplication, unknown volume, independent socket and feed states, one provider for two clients, bounded errors, and shutdown cleanup | Passed. Tests covered late observations, verified corrections, revisions moving between intervals, injected-clock staleness and completion, outage and recovery, and a timed-out snapshot read joined during shutdown. Out-of-calendar source observations remained auditable and valid candles stayed available. |
| Yahoo adapter tests using a fake transport | One AAPL subscription, selected fields, no retry, and close on cancellation | Passed. The tests made no network connection. |
| `npm.cmd --prefix frontend run lint` and `npm.cmd --prefix frontend run build` | Zero ESLint warnings and a production build | Passed. Vite 7.3.8 transformed 20 modules. |
| `npm.cmd --prefix frontend run test:connection -- --list` | Discover all three browser tests | All three were listed. |
| `node node_modules/playwright/cli.js test --global-timeout=15000` from `frontend/` | Run the full browser SmokeTest with Vite and Uvicorn | Exited during Vite setup before browser assertions. A local Node TCP check bound to loopback, but the connection attempt returned `EACCES`. See the completed normal-PowerShell run below. |
| `git diff --check` and checks on new files | No whitespace errors, credential-pattern matches, or private absolute paths | Passed across all 16 changed files. |
| `git check-ignore`, `git ls-files`, and process and TCP scans | Generated paths remain ignored and untracked. Test databases, sidecars, and services are gone. | Passed. `backend/data` contains only the sample CSV. Ports 8000 and 5173 have no TCP entries, and no Python, Node, Chrome, or esbuild process remains from the checks. One empty test directory from the interrupted run remains in `backend/`. |

### Constructed observation trace in Chrome

The recorded demo ran in-process through FastAPI HTTP and WebSocket handlers. The Chrome check routed the built Vue app to the captured HTTP responses and WebSocket messages. The injected source advanced from a 100 close to a 103 close within the same candle. The updated message carried observation ID 2, with source and receipt time `2026-11-09T14:30:30Z`. A SQLite read confirmed ID 2 and price 103. Chrome displayed the new close with a single candle and unavailable volume. During the injected outage, the last close stayed visible, the WebSocket remained **Connected**, and upstream became **Unavailable**. Recovery added a close of 104 in the next minute and displayed the first candle as **Complete** and the new one as **Forming**.

The routed Chrome checks also verified the synthetic chart, mocked backend outage and recovery, timeframe selection, rejection of delayed history and retired socket data, and bounded reconnect. The first recorded-browser run exposed an overly scoped Playwright locator, which was corrected. The offline Playwright CLI reached its runner teardown deadline after all assertions passed. A direct rerun using Playwright's Chrome API (`node .cache/prompt08-offline-runner.mjs` from `frontend/`, with an isolated test harness and captured fixture) exited 0 with all three checks passing and no unexpected page or console errors.

### Browser SmokeTest AutoLoop

The student reported that the full normal-PowerShell SmokeTest passed two of three tests. The synthetic chart test displayed `Unavailable` for the modified 14:30 UTC candle. The next assertion expected `0 shares` at 14:31 UTC and received `1,500 shares`, the volume of the unmodified 14:32 UTC candle. The Playwright failure artifact confirmed the mismatch.

An offline Chrome reproduction held the first chart layout frames and used the modified HTTP response with a local WebSocket route that sent no messages. Playwright's original index selection returned option `1794234660` (14:31 UTC) and the inspector showed `0 shares`. Releasing the frames emitted Lightweight Charts crosshair callbacks without a mouse or touch event. One moved the inspector to option `1794234720` (14:32 UTC), which displayed `1,500 shares`. A viewport resize reproduced the same selection change separately. The HTTP rows and socket responses stayed fixed during both reproductions.

AutoLoop cycle 1 changed the chart inspector to accept crosshair selection only from callbacks with a mouse or touch `sourceEvent`. The SmokeTest now modifies the HTTP rows by timestamp, selects both options by Unix-second value, and checks the selected value and displayed volume. The isolated reload intercepts the WebSocket locally without forwarding it or sending a snapshot. The original unmodified history, chart rendering, and real WebSocket assertions still run before that reload.

| Check | Observed |
| --- | --- |
| Focused offline Chrome check with an in-memory Vite build and the captured FastAPI fixture | Passed. Chrome showed `Unavailable` at 14:30 and `0 shares` at 14:31. The 14:31 selection and OHLCV stayed stable after releasing the initial layout frames and resizing from 1280 to 710 pixels. A real pointer move still changed the selected candle. One mocked socket was opened and no unexpected page or console errors occurred. |
| `npm.cmd --prefix .\frontend run lint` and `npm.cmd --prefix .\frontend run build` | Passed. ESLint reported zero warnings. Vite transformed 20 modules. |
| `npm.cmd --prefix .\frontend run test:connection -- --global-timeout=18000 --output=.cache/prompt08-autoloop-results` | The restricted shell timed out during Vite setup before assertions. An independent Node loopback connection probe returned `EACCES`. |
| `git diff --check` and `netstat.exe -ano -p tcp` | Passed. Ports 8000 and 5173 had no listeners after the attempt. No test process remained. |

### Final normal-PowerShell SmokeTest

The student ran `npm.cmd --prefix .\frontend run test:connection` from the project root in normal PowerShell after the AutoLoop fix. All three Playwright tests passed in 24.0 seconds.

| Test | Observed |
| --- | --- |
| Local connection, health, backend outage, and recovery | Passed. The chart displayed `Unavailable` for unknown volume and `0 shares` for the 14:31 UTC candle with known zero. |
| Recorded input and upstream recovery | Passed. The chart close moved from 100 to 103 and persisted observation ID 2 was verified. The browser WebSocket stayed connected while upstream became unavailable. Recovery added the next candle. |
| Timeframe switching | Passed. The chart rejected delayed HTTP responses and updates from retired WebSockets. |

Chrome reported no unexpected application-console errors. The failed-resource entry came from the intentional backend-outage request. Vite logged `ECONNRESET` during WebSocket teardown, and the run passed. The immediate listener check briefly showed port 5173. A later bounded check found no listeners on ports 8000 or 5173. The remaining TCP rows were closed, `TIME_WAIT`, or `FIN_WAIT`. No process required manual termination.

The SmokeTest used synthetic and constructed inputs and made no Yahoo request.

### Live check gate

Prompt 05 established Yahoo DNS and WebSocket connectivity in normal PowerShell and timed out before receipt. The later separately authorized market-hours run verified the opt-in observation-to-chart path with a persisted AAPL update. See [Supplemental Prompt 08a](#supplemental-prompt-08a---bounded-live-evidence).

## Prompt 09 - Read-only SQLite replay

Preflight found a clean `feature/assignment-4-part-1` and empty index at `fd1df32ffdc1e6b1ec786a2174e6bf3edda85ac6` (`Stream market candles to dashboard`). `main` was `474573e81efca7b4921cd602f4dee7803f804f36`. There was no remote, listener on ports 8000 or 5173, or tracked SQLite file or sidecar. The full `prompts/` tree matched the foundation commit. All 40 Python pins and 133 applicable frontend package versions matched the locks. The remaining 50 frontend entries were optional packages for other platforms.

### Constructed session and independent expectation

The fixture uses `constructed_test` observations for AAPL on November 9, 2026. `day_volume` is explicitly defined as cumulative shares for this fixture. The selected receipt range is `[14:30:00Z, 14:32:00Z)`. ID 1 supplies the pre-minute baseline and is outside the playback range.

| ID | Source UTC | Receipt UTC | Price | Cumulative shares | Role |
| --- | --- | --- | ---: | ---: | --- |
| 1 | 14:29:55 | 14:29:59 | 99 | 1,000 | Baseline |
| 2 | 14:30:05 | 14:30:06 | 100 | 1,000 | First selected observation |
| 3 | 14:31:04 | 14:31:05 | 110 | Unknown | Next minute |
| 4 | 14:30:40 | 14:31:07 | 109 | 1,000 | Late arrival with verified event identity |
| 5 | 14:30:40 | 14:31:09 | 98 | 1,000 | Independent observation at the same source time |
| 6 | 14:30:40 | 14:31:11 | 105 | 1,000 | Verified correction of ID 4 |

The fixture inspector queries SQLite directly. For the final 14:30 minute, it excludes the superseded row and orders current rows by source time and ID, yielding IDs 2, 5, and 6. The last is ID 6 at 105. Its cumulative 1,000 minus the baseline 1,000 gives 0 shares. The 14:31 row closes at 110 with unknown volume. The fixture has six saved rows and schema version 1. Its SHA-256 before replay was `824796bdb1735671dc73e27214e514829bc5500ab68627db2a250dc79778382a`.

### Replay results

The in-process FastAPI tests opened the app without an upstream provider. Chrome used the production Vue bundle with its HTTP and WebSocket requests routed to that app over a local test harness. Playback paused after ID 2 for longer than the maximum scheduled gap, resumed at 4×, and finished. A reset cleared the chart. The second run emitted the same frames and finished with the same candles. The backend tests also compared two full runs at 4× and 2×.

| Evidence | First run | Second run |
| --- | --- | --- |
| Emitted observation IDs | `2, 3, 4, 5, 6` | `2, 3, 4, 5, 6` |
| 14:30 candle closes at each step | `100, 100, 109, 98, 105` | `100, 100, 109, 98, 105` |
| Final 14:30 OHLC and displayed volume | `100/105/98/105`, `0 shares` | `100/105/98/105`, `0 shares` |
| Final 14:31 close and displayed volume | `110`, `Unavailable` | `110`, `Unavailable` |
| SQLite after replay | Six rows, schema version 1, same SHA-256 | Six rows, schema version 1, same SHA-256 |

ID 4 arrived after the 14:31 candle appeared, then changed the earlier 14:30 candle. ID 5 remained independent at the same source time. ID 6 replaced ID 4, so the high fell from 109 to 105 and the low remained 98. Both candles were complete at the selection end. An empty selection displayed `No recorded observations exist for this selection.` The backend Yahoo provider call count was zero, and Chrome made no external request during the replay check. These results are for the constructed fixture. See the separate [offline replay of the Yahoo capture](#offline-replay-of-the-yahoo-capture).

### Preliminary verification

| Check | Observed |
| --- | --- |
| Focused candle and replay tests | All 17 existing candle tests passed. The initial 10 replay tests passed, covering selection, empty and missing databases, URI and `query_only` enforcement, receipt ties and clock rollback, pause and resume, repeatability, and rejection while a provider is configured. The final suite added WAL refusal and a five-minute exchange-alignment assertion. |
| `./.venv/Scripts/python.exe -B -m unittest discover -s tests -v` from `backend/` | All 79 tests passed in 18.433 seconds. The restricted shell used the process-local polling loop through `IsolatedAsyncioTestCase.loop_factory` in place of the Windows socket-pair loop. No application or test file contains that workaround. The first focused runner used the deprecated asyncio event-loop policy API. The final run used `loop_factory` and emitted one non-failing asyncio slow-task diagnostic. A separate timeframe run reported the pinned calendar's pandas deprecation warning. |
| `backend/.venv/Scripts/python.exe -B -m pip check` | `No broken requirements found.` |
| Frontend tests, lint, and build | Playwright listed five tests across two specs. The three routed Prompt 08 Chrome regressions and the new stale-response and retired-socket test passed. ESLint passed with zero warnings. Vite 7.3.8 built 23 modules. |
| Chrome routed to the in-process replay API | The preliminary harness matched `Paused` case-sensitively while the status was `Replay paused.`. Correcting the harness assertion allowed the full check to pass with no page or console errors. The separate stale-response harness also passed after its socket listener was attached to the actual routed instance. |
| `npm.cmd --prefix .\frontend run test:connection -- --global-timeout=20000 --output=.cache/prompt09-playwright` | The restricted shell timed out during Vite setup and teardown before browser assertions. A bounded TCP probe returned `EACCES` on loopback. The environment also logged a non-failing `NO_COLOR` warning. |
| `git diff --check` and workspace scans | No whitespace failures, credential or private-path matches in the new or changed files, tracked dependencies or generated artifacts, runtime SQLite files or sidecars, or project port listeners. Dependency manifests, locks, and instructor prompts match their preflight versions. |

### Replay browser AutoLoop

The student reported three normal-PowerShell runs with four of five tests passing. The two-run replay test stopped at exactly 45.0 seconds each time because the suite's per-test deadline was 45 seconds. The 120-second global deadline applies to the run. After the timeout the old cleanup attempted an HTTP request with the disposed Playwright request fixture, producing `Target page, context or browser has been closed`. The failed run left Vite listening on port 5173. A fresh listener check before editing found both ports free, so there was no listener PID to inspect or stop.

The saved failure snapshot showed Replay still ready, the range filled, and the socket disconnected. A focused Chrome check against the Vue bundle found zero matches for `getByLabel('Playback speed', { exact: true })` and one for the exact accessible combobox name. The test now uses the combobox locator. It sets its own 75-second deadline to allow Windows startup, the 2.2-second pause check, both replay runs, and repeated SQLite inspections. The suite default stays 45 seconds and the full-run command remains bounded at 120 seconds. The replay, database, accessibility, console, and stale-update assertions are preserved.

Cycle 1 moved Uvicorn teardown into a separate fixture timeout slot. At that stage, closing the worker's stdin pipe signaled the Python interpreter to stop. Cycle 3 restored the direct launcher. The fixture waits for closure, checks port 8000, and removes the disposable database and its directory. The other browser tests share the backend helper. Vite runs inside the Playwright runner and closes on setup error or suite teardown.

| Check | Observed |
| --- | --- |
| Owned backend failure cleanup probe | A Windows venv probe confirmed the launcher and interpreter have different PIDs. A direct `taskkill` diagnostic was denied in the restricted shell. The cycle 1 helper closed the owned interpreter through stdin EOF in about 4.1 seconds during restricted startup. |
| Replay browser assertions with Chrome and the in-process FastAPI app | Both replays, the deliberate pause, SQLite hash/count/schema comparison, empty selection, and zero Yahoo calls passed. Two preliminary versions of the temporary harness failed on a missing `healthUrl` binding and its inline quoting. The corrected harness passed with no unexpected browser errors. |
| Other browser checks | The three routed Prompt 08 Chrome checks passed. The replay delayed-coverage and retired-socket test body passed in Chrome. Playwright listed all five tests. |
| Syntax checks, ESLint, production build, and `git diff --check` | Passed. ESLint reported zero warnings and Vite built 23 modules. |
| Full suite with the 120-second global limit | The restricted shell returned `EACCES` at Vite's loopback readiness request before browser assertions. No listener remained on ports 8000 or 5173. |

#### AutoLoop cycle 2 - Backend readiness

The next normal-PowerShell run passed two of five tests. Both fully routed tests passed. In the other three tests, Vite started and Uvicorn reported that it was listening on `127.0.0.1:8000`. The shared readiness poll returned `0` until its ten-second timeout, with no incoming `/api/health` request in Uvicorn's log. The previous helper converted every request exception to `0`, so the original exception category is unavailable. Cleanup released ports 8000 and 5173.

The shared helper now uses Node HTTP directly against `127.0.0.1:8000/api/health`. It requires HTTP 200 and the exact `{"status":"healthy"}` response bytes. Each attempt has at most one second within a single ten-second startup deadline. Final failures report the last probe category. The functional endpoint assertions still use Playwright's request fixture. The earlier replay locator, scoped 75-second timeout, 45-second suite default, 120-second global limit, and owned-process shutdown and port checks remain in place.

A focused Node check with mocked HTTP and child-process events covered retries after refusal and HTTP 503, rejection of extra or missing body bytes, a stalled response, acceptance of the exact split body, and a safe `EACCES` diagnostic after about ten seconds. JavaScript syntax, ESLint, the production build, and `git diff --check` passed. Playwright still lists five tests. A separate loopback probe returned `EACCES`, so the full suite was not attempted in the restricted shell. Neither project port had a listener after verification.

#### AutoLoop cycle 3 - Direct Uvicorn launcher

The next normal-PowerShell run again passed two of five tests. In all three startup failures, Uvicorn logged that it was listening on `127.0.0.1:8000`, but the Node HTTP probe received `ECONNREFUSED` throughout the ten-second deadline. No `/api/health` request reached Uvicorn. Cleanup released ports 8000 and 5173. These failures followed the switch to the inline Python launcher and stdin watcher. The logs do not establish why the listener was unreachable.

The shared test helper again starts the venv interpreter with `-B -m uvicorn`, the requested app import, `--factory` for factory apps, `--host 127.0.0.1 --port 8000`, and `--timeout-graceful-shutdown 2`. The inline program and watcher were removed. The ten-second Node probe still requires HTTP 200 and the exact health body. On Windows, the hidden venv launcher has no reliable graceful signal through Node, so teardown uses bounded `taskkill /PID <owned PID> /T /F` while the owned tree is still identifiable. Where POSIX signals are available, teardown attempts `SIGTERM` before a bounded fallback. The helper awaits closure and then checks port 8000. The Vite global setup and the 75-, 45-, and 120-second test limits remain in place.

The installed Uvicorn CLI confirmed all launch options. A focused Node check with mocked process and network events passed for the default, recorded-demo, and replay targets. It verified exact launch arguments, exact HTTP health bytes, shutdown of the spawned PID tree, and port-check ordering after closure. JavaScript syntax, ESLint, the production build, and `git diff --check` passed. Playwright listed all five tests. The restricted loopback probe returned `EACCES`. Neither project port had a listener after verification in that shell.

### Prompt 09 final normal-PowerShell SmokeTest

The student reported that the full Playwright suite passed **five tests in 41.0 seconds** after cycle 3. The command below is the repeatable SmokeTest from the project root with ports 8000 and 5173 free.

```powershell
npm.cmd --prefix .\frontend run test:connection -- --global-timeout=120000
```

| Test | Observed |
| --- | --- |
| Health, backend outage, and recovery | Passed. The intentional backend outage produced the expected HTTP failure. |
| Recorded feed update and recovery | Passed. |
| Timeframe stale-response and retired-WebSocket handling | Passed. |
| Two-run replay | Passed in 15.7 seconds. An independent SQLite check matched close 105 and volume 0. Both runs emitted IDs `2, 3, 4, 5, 6` in the same order and preserved six rows. |
| Replay stale-response and retired-WebSocket handling | Passed. |

The replay database SHA-256 remained `824796bdb1735671dc73e27214e514829bc5500ab68627db2a250dc79778382a`. Yahoo and external request counts were zero. Chrome reported no unexpected application errors. Vite's expected WebSocket `ECONNRESET` during teardown did not fail the run.

Immediately after Playwright exited, Windows briefly displayed ports 8000 and 5173 as listening. Port 8000 disappeared first. Port 5173 briefly appeared with owner PID 0, which was left alone. After a bounded delay, `Get-NetTCPConnection` returned no listeners on either project port, `netstat` showed no 5173 listener, and `Test-NetConnection 127.0.0.1 -Port 5173` returned `False` for `TcpTestSucceeded`. Cleanup is verified.

## Supplemental Prompt 08a - Bounded live evidence

### Restricted-shell preflight

Preflight on November 13, 2026 confirmed a clean `feature/assignment-4-part-1` at `0dd1591d381b7de0895167617ad436e980fd28a3` (`Add verified read-only market replay`), `main` at `474573e81efca7b4921cd602f4dee7803f804f36`, an empty index, no remote, and no listeners on ports 8000 or 5173. All 40 Python and 133 applicable frontend package versions matched their locks. The other 50 npm lock entries were optional dependencies for other platforms. The runtime database and SQLite sidecars were ignored, untracked, and absent.

At `2026-11-13T15:45:30Z` (10:45:30 a.m. ET), the installed AAPL calendar alias `XNAS` resolved to `XNYS` and showed an active regular session from 14:30 to 21:00 UTC (9:30 a.m. to 4:00 p.m. ET). The next regular session starts November 16 at 9:30 a.m. ET.

| Live trace check | Observed |
| --- | --- |
| Local transport preflight | Node bound a disposable loopback socket. The local connection returned `EACCES`. The socket was closed. The restricted shell could not verify the Uvicorn, Vite, and Chrome path. |
| Yahoo connections, requests, and subscriptions | Zero in this shell. The live factory and the 90-second observation timer did not start. |
| Runtime SQLite before and after | File absent both times, with zero stored rows and no database bytes to hash. |

All 79 backend tests passed in 36.698 seconds using the process-local asyncio polling runner. The asyncio slow-task diagnostics were non-failing. `pip check` passed. ESLint passed with zero warnings, and Vite's production build transformed 23 modules. Playwright listed all five tests. Three existing routed Chrome regressions and the delayed replay coverage and retired-WebSocket check passed. The full loopback suite was not rerun in this shell. The earlier five-test normal-PowerShell run remains the full suite evidence.

`git diff --check`, credential and private-path scans, and runtime and generated-file checks passed during preflight. The original prompt files matched `main` by SHA-256. The TCP inventory showed no listeners on ports 8000 or 5173. Source, tests, dependencies, and lockfiles were unchanged.

### Live Yahoo AAPL capture

The student used one normal-PowerShell backend process with `app.main:create_live_app` during the November 13, 2026 regular session. It started exactly one Yahoo Finance subscription session for AAPL. There was no retry, alternate symbol, alternate provider, or second live session. SQLite recorded 226 unique observations. `PRAGMA user_version` returned `1`, `PRAGMA integrity_check` returned `ok`, and the maximum observation ID was `226`.

| Observation 193 | Persisted value |
| --- | --- |
| Source and symbol | `yahoo_finance`, `AAPL` |
| Source time (UTC) | `2026-11-13T16:37:16.000000Z` |
| Backend receipt time (UTC) | `2026-11-13T16:37:20.474437Z` |
| Price | `358.1301` |
| Volume evidence | Cumulative `day_volume` of `13370409` |
| Revision | None |

The dashboard showed `AAPL`, `Yahoo Finance`, data mode `Live`, feed status `Live`, and browser WebSocket `Connected`. The chart update displayed observation ID `193`, the matching source and receipt times, and a source age of four seconds. The 16:37 UTC one-minute candle showed OHLC `358.11 / 358.18 / 358.11 / 358.1301`, status `Forming`, coverage `Full (1/1 minutes)`, and volume `Unavailable`. The recorder retained the cumulative field. The app leaves Yahoo's mapping to per-candle volume unset. See the [live dashboard screenshot](evidence/08a-live-aapl-receipt.png).

### Offline replay of the Yahoo capture

The live backend was stopped before the default backend started with `app.main:app`. Replay coverage listed `AAPL` from `yahoo_finance`. The selection used interval `1m` at `4×` and selected the original receipt time within the half-open UTC range below.

| Replay check | Observed |
| --- | --- |
| Inclusive receipt start | `2026-11-13T16:37:20.474437Z` |
| Exclusive receipt end | `2026-11-13T16:37:20.474438Z` |
| Playback and feed | `Replay completed.`, data mode `Replay`, feed `Recorded session — live feed off`, and browser WebSocket `Connected` only to local `/api/replay/stream` |
| Observation | ID `193`, source time `2026-11-13T16:37:16.000000Z`, receipt time `2026-11-13T16:37:20.474437Z` |
| One-minute candle | Close `358.1301`, volume `Unavailable`, status `Forming`, coverage `Full (1/1 minutes)` |
| Yahoo requests and subscriptions | Zero requests and zero subscriptions |
| Database SHA-256 before replay | `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8` |
| Database SHA-256 after replay | `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8` |
| Database comparison | `true`. All 226 observations remained unchanged. |

The replay matched the live screenshot and the SQLite row for ID and timestamps, with the same close and unavailable volume as the live candle. Playback completed while the candle was still forming at the selected receipt-time cutoff. The [replay screenshot](evidence/08a-offline-yahoo-replay.png) is a direct render of page 5 from the local evidence PDF. The PDF was kept outside the repository.

### Constructed feed outage and synthetic practice

The separate Chrome check used constructed recorded observations. During the deterministic outage, the browser WebSocket remained `Connected` and the upstream feed became `Unavailable`, with close 103 still displayed. Recovery restored `Recorded input`. The instructor's three synthetic CSV rows are the default practice history and were separate from both the live Yahoo capture and its offline replay.

### Cleanup and evidence review

The normal-PowerShell check briefly showed port 5173 listening immediately after replay. After a bounded five-second delay, neither port 8000 nor 5173 had a listener. `Test-NetConnection 127.0.0.1 -Port 5173` returned `False` for `TcpTestSucceeded`. No process was terminated manually. The runtime database remains ignored and untracked.

The local evidence review opened the runtime file with `mode=ro&immutable=1` and `query_only`. The exact replay range selected only ID 193, and source-time ordering through that ID matched the live OHLC. The row count, distinct fingerprint count, and maximum ID were each 226. The schema version and integrity check matched the capture record. The SHA-256 matched the reported replay hash and was unchanged by the review. A fresh TCP inventory found neither project port listening.

Both evidence PNGs were visually inspected. The replay page was rendered at 240 DPI without changing the interface content. The PNGs contained no embedded text or EXIF metadata, and visual and OCR checks found no private paths. Relative links and section anchors, `git diff --check`, and credential and private-path scans passed. The 20 instructor prompts and the instructor CSV matched the foundation commit by hash. Runtime SQLite files, sidecars, generated output, and dependency directories were absent from the Git index. Nothing was staged.

That evidence checkpoint used the supplied normal-PowerShell evidence and the two images. It made zero Yahoo requests or subscriptions and did not rerun the browser suite. The following submission checkpoint records subsequent report preparation and publication status.

## Supplemental Prompt 08b - Submission finalization

Preflight on November 17, 2026 found a clean `feature/assignment-4-part-1` at `869d8280f94a883641a80ee6a3bd33d9078c05a4` (`Document live AAPL capture and offline replay evidence`), an empty index, and `main` still at `474573e81efca7b4921cd602f4dee7803f804f36`. `origin` is the public GitHub repository. GitHub's current refs matched both local heads. The shell's `git ls-remote` failed at DNS startup, so remote comparison used GitHub's repository API. [Repository](https://github.com/srinidhid2004-design/live-market-workstation)

| Check | Expected | Observed |
| --- | --- | --- |
| Complete backend unittest discovery | All 79 tests pass | Standard discovery reached a 20-second bound in restricted Windows asyncio setup after the candle tests. The documented process-local polling runner then passed all 79 tests in 13.541 seconds with one non-failing 0.271-second slow-task diagnostic. No source or test workaround was added. |
| `backend/.venv/Scripts/python.exe -B -m pip check` and installed lock metadata | No broken requirements and 40 matching pins | Passed. No extra application distributions. |
| Frontend manifest, lock, and installed metadata | All applicable versions match | All 133 installed entries matched. The other 50 lock entries are optional packages for other platforms. Node 24.20.0 and npm 11.19.0 ran. |
| `npm.cmd --prefix .\frontend run lint` | Zero warnings | Passed. |
| `npm.cmd --prefix .\frontend run build` | Successful production bundle | Passed. Vite 7.3.8 transformed 23 modules in 1.03 seconds. |
| Local loopback probe | Connect to a temporary local socket before the full browser run | Returned `EACCES`. The socket closed, and the five-test suite was not started. Playwright listed all five tests. The established full normal-PowerShell result remains five passed in 41.0 seconds. |
| Production dependency audit with zero retries and five-second fetch timeout | Obtain a current production vulnerability assessment | npm returned `ENOTFOUND` from the official registry, with no assessment. The earlier zero-vulnerability audit remains historical. |
| Read-only runtime SQLite | Schema 1, integrity `ok`, no foreign-key violations, saved trace and unchanged hash | Passed with `mode=ro&immutable=1`, `query_only`, and foreign-key checks. Count, distinct fingerprints, and maximum ID were each 226. ID 193 and its exact receipt-range selection matched. Independent source-ordered SQL through that ID produced `358.11 / 358.18 / 358.11 / 358.1301` from 21 observations in the minute. |
| Database before and after review | Match documented replay before/after evidence | SHA-256 stayed `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. No runtime bytes or sidecars were changed. |
| Instructor prompts and CSV | Preserve original bytes | All 22 foundation prompt-tree files matched the foundation commit byte for byte, including the 20 instructor prompts and original CSV. Both CSV copies matched SHA-256 `331afdd6729190444595cb8df1a02d3c213e16fc7521400797a110503df2dfa8`. |
| Public-safe images | Match the live and replay trace | Both images remained present and were visually inspected. PNG CRCs passed, with no text or EXIF metadata. Live SHA-256 `c50fb47c975f4105866c3077ef17de50d37bb43ae00ab9c20601207f4c1eda64`; replay SHA-256 `bade83ec8ba1f2ee7145d22f56f9b35ad27b4b7658ae53bf82c1c6cf78c79109`. |
| Supplied video unauthenticated page | Page opens without authentication | The initial restricted checker could not retrieve the page. The student's later signed-out Incognito check confirmed playback without requesting access, as recorded below. The video was not downloaded or altered. |

The [historical Part 4.1 report at its final status commit](https://github.com/srinidhid2004-design/live-market-workstation/blob/4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f/report.md) explains the assessed application and links the existing implementation/evidence commit. The [student-added finalization prompt](../prompts/08b-part-4-1-submission-finalization.md) records the requested gates and authorized Git sequence. The existing design and source remain applicable. This checkpoint made zero Yahoo requests or subscriptions.

The initial shell could not complete the production audit or unauthenticated page checks. The student's subsequent normal-PowerShell audit returned zero vulnerabilities, the final browser result below passed all five tests, and the later public report/video checks succeeded. The commands below reproduce the audit and browser checks from the project root.

```powershell
npm.cmd --prefix .\frontend run test:connection -- --global-timeout=120000
npm.cmd --prefix .\frontend audit --omit=dev --registry=https://registry.npmjs.org --fetch-retries=0 --fetch-timeout=5000 --cache .\.cache\npm
```

A `git add --dry-run` index-access check returned permission denied for `.git/index.lock`. The managed shell has read-only Git metadata, so local staging and committing also require normal PowerShell. Nothing was staged, committed, pushed, or merged.

The initial submission candidate review covered exactly `report.md`, `README.md`, `docs/verification.md`, `handoffs/current.md`, and `prompts/08b-part-4-1-submission-finalization.md`. All 74 documentation links were checked for syntax and matching local files and anchors. These local checks did not establish unauthenticated HTTP accessibility. Credential and private-path scans passed across 72 tracked and candidate text files. Generated and ignored files stayed outside the index, `git diff --check` passed with LF-to-CRLF notices, and staged-content inspection found an empty index. No project service was started. Ports 8000 and 5173 had no listeners after verification, and the runtime database retained its original hash.

The final browser and audit gates were satisfied by the results below. Normal-PowerShell publication subsequently produced feature commit `431b78fe5b1ecd9a84e330083a64300651dd3164` and merge `d37796bfe726a3ccf1ca8147ba7d2a7ab141305b`, followed by the successful public checks recorded at the end of this log. Upload of `report.md` to Canvas remains manual.

### Finalization AutoLoop - Owned backend close timing

The student's next normal-Windows-PowerShell verification reported production audit `found 0 vulnerabilities`. The full Playwright run passed two tests and failed three. All three reported `Could not stop the owned backend process tree.` at `frontend/tests/backend-service.js:108`. They affected health/outage/recovery, recorded update/upstream outage/recovery, and the two-run offline replay. The functional browser assertions completed successfully. The saved replay error context had reached the empty-selection result after both runs. The full run failed during owned-process cleanup and is recorded as **2/5**, with no passing-suite claim.

The Windows path calls bounded `taskkill /PID <spawned child PID> /T /F`, then waits for the owned child process's `close` event. Its error path allowed only 2,000 milliseconds for confirmation. The artifacts do not preserve the taskkill error category or exact closure time. AutoLoop increased both post-termination close-confirmation waits to a shared five-second bound. Each wait resolves as soon as the actual event arrives. A child that never closes still fails, and cleanup still requires the independent port-closed assertion. The catch either confirms closure or throws, so its five-second wait cannot accumulate with a second full five-second wait. The existing three-second taskkill limit, port check, and 15-second replay fixture accommodate this change.

| Check after correction | Observed |
| --- | --- |
| Deterministic Node helper regression using virtual process events and timers | Reproduced the original rejection at two seconds for a simulated close at 3.5 seconds. Nine corrected-helper scenarios passed, covering delayed closure after successful and failed taskkill results, raced exit, both never-closing failure paths, live and unknown port failures, already-exited child, and unused service. Only the spawned PID was a termination target, and a repeated stop made no second termination call. No real process or network was used. The temporary runner emitted Node's non-failing experimental VM-module warning. |
| JavaScript syntax | All 10 frontend JavaScript source/config/test files passed `node --check`. |
| ESLint and production build | Lint passed with zero warnings. Vite 7.3.8 built 23 modules in 883 milliseconds. |
| Browser tests and bounds | Playwright still discovered five tests in two specs. Both spec files, the 75-second replay-test timeout, 45-second suite default, 15-second replay fixture, Vite teardown, and all functional assertions were preserved. The rerun command retains its 120-second global limit. |
| Local loopback probe | Returned `EACCES`. The full browser suite was not attempted in the restricted shell. The temporary probe closed. |
| Remaining local checks | `pip check`, `git diff --check`, and credential/private-path scans across 72 text candidates passed. All 58 local documentation links and anchors resolved. Byte comparison confirmed that the two specs, Vite teardown, dependency files, and instructor materials were preserved. The runtime live database retained its SHA-256. Ports 8000 and 5173 had no listeners, and no Python, Node, or esbuild process remained. |

The failed recorded-input test had left its disposable database because its cleanup exception interrupted directory removal. Read-only inspection confirmed exactly three `constructed_test` AAPL rows with IDs 1 through 3 and prices 100 through 104, matching that fixture. After confirming free ports and no remaining test process, only this identified disposable database and its empty directory were removed. The separate 226-row live recording was preserved.

The production audit's normal-PowerShell zero-vulnerability result is verified student evidence. At the end of this first correction, the complete five-test run and real Windows cleanup verification were still pending. The subsequent correction and final successful run follow. The repeatable command runs from the project root with both service ports free.

```powershell
npm.cmd --prefix .\frontend run test:connection -- --global-timeout=120000
```

This first correction ended before publication, with no staging, commit, merge, or push. Its longer wait alone was insufficient, as the next run demonstrated.

#### AutoLoop cycle 2 - Exact child handle fallback

The next normal-PowerShell rerun after the five-second change again passed **2/5** and failed three tests. Health/outage/recovery, recorded-input update/upstream outage/recovery, and the two-run replay completed their functional assertions. Every failure occurred only in `stopBackend()` at the taskkill catch path, now line 110, with `Could not stop the owned backend process tree.` The observed duration was consistent with the three-second taskkill bound followed by the five-second close-confirmation bound. This run failed. The normal-PowerShell production-only audit remains verified at zero vulnerabilities.

Inspection showed that the catch path only waited after the tree command failed. It never attempted termination through the retained Node child handle. Cycle 2 adds `child.kill('SIGKILL')` when taskkill throws and that exact child still has neither an exit code nor a signal code. An already-exited child is never targeted again. A false return or synchronous error from the fallback still requires the owned child's actual close event within five seconds. A missing close event fails cleanup, and port 8000 must reject connections afterward. No process is selected by its port or name. The taskkill arguments and three-second limit, five-second close confirmation, Vite teardown, and all global, test, and fixture bounds are preserved.

Focused deterministic tests now live in `frontend/checks/backend-service.test.js`, outside Playwright's browser test directory. They execute the actual helper module with virtual child-process, HTTP, socket, and timer boundaries. The initial ten-case run against the missing-fallback helper passed five and failed five, including fallback-success and fallback-port checks. After the correction and three additional race/closure cases, all 13 tests passed. They cover tree success, exact-child fallback success, fallback throws and false returns with and without a concurrent exit, a reported successful kill without closure, open ports after either termination path, unknown port status, already-exited child, exit racing with taskkill failure, and no child started. Repeated successful stop does not trigger another termination.

```powershell
node --experimental-vm-modules --test .\frontend\checks\backend-service.test.js
```

| Cycle 2 verification on December 1, 2026 | Observed |
| --- | --- |
| Focused helper tests | 13 passed, zero failed or skipped. Node emitted its non-failing experimental VM-modules warning. No real process or provider connection was used by these tests. |
| JavaScript syntax, ESLint, and production build | All 11 frontend JavaScript files passed `node --check`. ESLint passed with zero warnings. Vite 7.3.8 built 23 modules in 2.26 seconds. |
| `pip check` | `No broken requirements found.` |
| Functional browser tests and bounds | Playwright still lists exactly five tests in two files. Both browser specs and their application, API, candle, outage/recovery, replay ordering, database hash, and zero-Yahoo assertions match the assessed commit. The 45-second default, 75-second replay-test limit, 15-second replay fixture, and 120-second rerun bound are preserved. |
| Loopback | The bounded Node connection probe again returned `EACCES`. The full browser suite was not started in the restricted shell. |
| Safety and preservation | Credential/private-path scans passed across 73 candidate text files. `git diff --check` passed with Git's LF-to-CRLF notices. Instructor prompts and CSV matched the foundation byte for byte. Runtime SQLite, sidecars, dependencies, caches, and build output stayed ignored and untracked. The live database retained its documented SHA-256. Both project ports were free, with no remaining test process. |

The failed recorded-input run again left its three-row constructed disposable database. Read-only inspection confirmed its fixture source, AAPL symbol, IDs 1 through 3, and prices 100 through 104 before removing only that database and its empty temporary directory. No process was terminated during this local cleanup, and the separate live recording was preserved.

Cycle 2 ended awaiting real Windows fallback behavior across the complete suite and its final listener check. The subsequent successful normal-PowerShell result below completes those checks. The repeatable command runs from the project root with both service ports free.

```powershell
npm.cmd --prefix .\frontend run test:connection -- --global-timeout=120000
```

No staging, commit, merge, push, or Yahoo connection was performed in cycle 2.

### Final normal-PowerShell verification after fallback

The student reported the complete bounded Playwright suite passed **five tests in 39.3 seconds** after the exact-child fallback correction. Health, intentional outage, recovery, recorded-input updates, stale-response protection, and two-run offline replay all passed.

| Final verification | Observed |
| --- | --- |
| Direct and proxied health endpoints | HTTP 200 with exact body `{"status":"healthy"}`. |
| Intentional outage | Expected HTTP 500 and `ECONNREFUSED`. |
| Recovery | The healthy browser state was restored. |
| Chrome application errors | No unexpected application errors. |
| Two-run offline replay | Six rows preserved with SHA-256 `824796bdb1735671dc73e27214e514829bc5500ab68627db2a250dc79778382a`. |
| Final listener query | No rows for ports 8000 or 5173. |
| Production-only npm audit | Zero vulnerabilities, from the earlier successful normal-PowerShell audit. |
| npm version-update notice | Informational. No dependency or machine-level update was performed. |

The two preliminary 2/5 cleanup failures above remain historical evidence. The exact-child fallback then passed the complete suite, including its real Windows process shutdown and final listener check. The recorded six-row replay fixture is separate from the 226-row Yahoo capture.

Fresh non-loopback checks on December 1 passed all 79 backend tests in 32.053 seconds with the documented polling runner, `pip check`, all 13 focused cleanup tests, syntax for all 11 frontend JavaScript files, zero-warning ESLint, and the 23-module production build. The initial helper invocation omitted its required experimental VM flag and failed during import. The documented command passed all 13 tests. Node's VM-modules warning and the backend asyncio slow-task diagnostics were non-failing.

Read-only SQLite review confirmed schema 1, integrity `ok`, no foreign-key violations, 226 unique observations, matching observation 193, and the exact live replay selection and OHLC. The live database's SHA-256 remained `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`.

The reviewed publication file list contained `README.md`, `docs/verification.md`, `handoffs/current.md`, `report.md`, `prompts/08b-part-4-1-submission-finalization.md`, `frontend/tests/backend-service.js`, and `frontend/checks/backend-service.test.js`. The last two contain the verified cleanup harness and its focused tests. Dependency files, instructor materials, runtime recording, and evidence images were preserved. Publication was delegated to the checked normal-PowerShell sequence because this environment could not write Git metadata. The resulting commits are recorded below.

The publication block was parsed without execution in the managed environment. Its read-only Git argument handling and native-command error checks were verified. The staged safety checker passed against an in-memory snapshot of the seven reviewed changes and rejected simulated unexpected paths, credential content, and private paths. No temporary index was created there. The block checked the staged list, merge parents, feature/merge tree equality, helper tests, `pip check`, lint, build, safety, clean state, and listeners before the main push. The student then confirmed successful publication and matching local/remote branches.

### Published commits and public access

The student verified successful Assignment 4.1 publication and public access. Local preflight for this documentation correction also found `main` and `origin/main` at `d37796bfe726a3ccf1ca8147ba7d2a7ab141305b`, the feature and its tracking ref at `431b78fe5b1ecd9a84e330083a64300651dd3164`, and a clean worktree/index before editing.

| Published result | Verified evidence |
| --- | --- |
| Feature documentation/fix commit | `431b78fe5b1ecd9a84e330083a64300651dd3164` |
| Non-fast-forward merge on `main` | `d37796bfe726a3ccf1ca8147ba7d2a7ab141305b`, with parents `474573e81efca7b4921cd602f4dee7803f804f36` and `431b78fe5b1ecd9a84e330083a64300651dd3164` |
| Synchronization and workspace | Local and remote branches matched. Worktree and index were clean. |
| Public GitHub report | Opened successfully at the main-branch URL. |
| Google Drive demonstration | Opened and played in Incognito while signed out, without requesting access. |

[Public repository](https://github.com/srinidhid2004-design/live-market-workstation) · [Published Part 4.1 report](https://github.com/srinidhid2004-design/live-market-workstation/blob/4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f/report.md) · [Demonstration video](https://drive.google.com/file/d/13_LMt0vXQnsi-PR0Q9yxa5lHuO0lx11B/view?usp=sharing)

This correction updates only `report.md`, `README.md`, `docs/verification.md`, and `handoffs/current.md`. It records completed publication and access checks while preserving the preliminary failures as history. The managed environment performs no Git writes, provider connection, or browser-suite rerun. The final documentation commit uses subject `Record Assignment 4.1 publication` and is executed from normal PowerShell. Canvas submission remains manual using root-level `report.md` after this correction is pushed.

Documentation consistency and local links/anchors passed. Credential and private-path scans found no matches across all 73 tracked text files. No generated, dependency, runtime, sidecar, log, or secret files were tracked. The 68 protected working files retained their pre-edit raw hashes, including all source, tests, dependency files, prompts, instructor CSV, and evidence images. The runtime database hash also remained unchanged. `git diff --check` passed, and the index was empty. The short PowerShell correction block was parsed without execution, and its read-only Git argument handling and safety patterns were checked before handoff.

## Part 4.2 foundation planning checkpoint

December 1, 2026. The student-provided [Supplemental Prompt 09e](../prompts/09e-part-4-2-foundation.md) requests planning/governance only. The complete attached text and current project instructions, README, disclosure, design/verification/handoff, original instructor 09a-09d, and relevant candle, SQLite, replay, FastAPI, Vue, and browser harness files were reviewed before final planning edits. The new prompt record normalizes only its private absolute project path. Existing instructor filenames/content and the submitted Part 4.1 report remain unchanged.

### Repository and environment gate

| Check | Expected | Observed |
| --- | --- | --- |
| Published baseline | Part 4.1 final publication status | `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`, subject `Record Assignment 4.1 publication` |
| Local/remote main | Synchronized at the baseline | Local `main`, `origin/main`, and GitHub's fetched `refs/heads/main` matched the full SHA above. Origin is `https://github.com/srinidhid2004-design/live-market-workstation.git`. |
| Initial worktree/index | Clean | `git status --short` returned no rows before planning edits. |
| New feature branch | Created from synchronized main | The managed-shell branch command failed at `.git/index.lock` with permission denied and exit 128. The student then created `feature/assignment-4-part-2` in normal PowerShell. `git branch --show-current` and `git rev-parse HEAD` confirmed that branch at the baseline. |
| Tools | Reuse installed project environments | Windows build 26300, PowerShell 7.6.9, Python 3.14.7, Node 24.20.0, npm 11.19.0. No tool installation or environment creation. |
| Backend lock | Exact installed pins | All 40 `backend/requirements.lock.txt` pins matched installed distribution metadata. `backend/.venv/Scripts/python.exe -B -m pip check` returned `No broken requirements found.` |
| Frontend lock | Manifest/lock/installed versions agree | Eight direct exact pins matched. All 133 applicable Windows package entries matched lock v3. The 50 other-platform optional package entries were excluded. No dependency changes. |
| Architecture | Inspect current implementation | Three HTTP routes, two WebSocket routes, three Vue components, existing candle/calendar/receipt-prefix logic, eight backend test modules containing 79 tests, five Playwright cases, and 13 focused cleanup cases. See the [inventory](part-4-2-implementation-plan.md#existing-architecture-inventory). |

### Read-only database and reference calculations

Read-only SQLite inspection used `mode=ro` and `PRAGMA query_only=ON`. It found schema version 1, SQLite 3.50.4, a 13-column STRICT observations table, two explicit indexes, three unique autoindexes, and its composite revision FK. Integrity returned `ok`, foreign_key_check returned no rows, and count/distinct fingerprint count/maximum ID were all 226. Observation 193 matched the existing public live/replay evidence. Before and after inspection, the file SHA-256 remained `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. No migration, schema initialization, observation mutation, or provider request occurred.

Independent standard-library Fraction/decimal arithmetic checked the proposed acceptance tables. The seven instructor closes with windows 2/3 establish below at candle 3, retain it through the candle-4 tie, cross up at candle 5, retain above through candle 6, and cross down at candle 7. The range fixture ends at 5 for window 2 and 6 for window 3. The $1,000 account example ends at cash/equity 1025, zero shares, and realized/total P&L 25 after exactly three fills. The separate eleven-bar constructed backtest expectation ends at cash 944, shares 4, average cost 18, realized 16, unrealized -68, equity 948, return -5.2%, and maximum close-equity drawdown 7.421875%, with three fills and a final unfilled close. These are verified planning calculations, not application or browser feature passes.

### Planned scope and review status

The [implementation plan](part-4-2-implementation-plan.md) defines the additive 13-table v2 design, exact column/check/FK/index/idempotency contracts, stored facts and projections, versioned configurations, transactional accounting, manual/backtest separation, reset policy, and coordinated v1/v2 observation-reader compatibility. It distinguishes a future migration's changed whole-file hash from unchanged pure-replay hashes. Planned HTTP/notification contracts, accessible Vue sections, late/revision behavior, no-look-ahead sequencing, pinned historical snapshots, offline CI, and clean-checkout evidence are specified.

The evidence matrix separates hand-calculated, independent-reference, constructed, mocked, recorded, historical Yahoo, live Yahoo, automated browser, and manual browser evidence. Review choices include the $1,000 manual default, resource/numeric limits, exact fraction accounting, receipt-relative freshness and late/correction execution policy, completed partial coverage, account reset contexts, and a later bounded unadjusted historical download. No Part 4.2 feature, dependency, database, workflow, source, or test change is claimed. No browser suite, market session, or historical Yahoo retrieval was started for this planning-only checkpoint.

### Foundation documentation checks

The planning consistency check passed across 75 candidate text files and 92 local file/anchor links. Markdown fences were balanced, local destinations/headings resolved, and the candidate text had no credential patterns, private absolute paths, or invalid control characters. All 71 pre-checkpoint protected raw hashes, including the runtime database, original prompts, instructor CSV, source/tests/locks, Part 4.1 report, and evidence images, remained unchanged. All 22 instructor-foundation prompt/data Git blobs also matched foundation commit `474573e`. No environment, dependency, database/sidecar, cache, log, or generated-output candidate was tracked. The runtime database, virtual environment, dependency directory, cache, and build output remained ignored and untracked.

`git diff --check` passed, with a non-failing LF-to-CRLF notice for `AGENTS.md` before its final Windows line-ending normalization. The final scope is exactly `AGENTS.md`, `README.md`, `docs/design-pipeline.md`, `docs/part-4-2-implementation-plan.md`, `docs/verification.md`, `handoffs/current.md`, and `prompts/09e-part-4-2-foundation.md`. The README project map serves as the prompt index. The index is empty and `main` remains at the exact published baseline. Both service ports were clear, and this checkpoint started no service. No staging, commit, or push occurred. Stop for student review before implementation.

## Part 4.2 approved plan refinements

December 1, 2026. The student approved the foundation plan and supplied final scope refinements, preserved in [Prompt 09e](../prompts/09e-part-4-2-foundation.md#approval-and-planning-finalization-follow-up). This follow-up supersedes the initial review-choice wording above. The approved [implementation plan](part-4-2-implementation-plan.md#approved-final-decisions-and-remaining-checkpoint-boundaries) remains a design document. No SMA, indicator, account, trading, P&L, migration, backtest, historical retrieval, CI behavior, dependency, or application/test source changed.

The approved defaults are $1,000 USD manual cash, AAPL whole shares and long-only with no borrowing/margin/shorting/fees/slippage, and SMA 5/20, $10,000, and 10 shares for backtests. Instructor fixtures retain their 2/3 windows and $1,000 examples. Decimal/Fraction exact arithmetic, canonical forms, resource limits, and display-only half-even cent rounding are approved. Completed partial-coverage candles count with coverage visible; forming candles produce no confirmed SMA/crossover/strategy order, and provisional previews are omitted throughout Part 4.2. Late arrivals/corrections update derived history only when revealed and never rewrite fills. Replay uses its logical receipt-order clock; only live/constructed manual evidence applies the 120-second receipt-relative freshness limit.

The proposed schema/API/test contracts now permit only one pending manual order per account, backed by a partial unique index and serialized acceptance. A new buy/sell/close request is rejected with `pending_order_exists` while one is pending. Resolve accepted-request idempotency first. Close snapshots/stores its positive quantity at acceptance, rechecks that exact quantity at execution, never increases it silently, and rejects atomically with no partial fill if unavailable. Close from flat creates no order. Hold/wait create no order. Backtests likewise retain at most one pending strategy order and positive stored close quantities. These are future acceptance requirements, not newly implemented tests.

The protected original version-1 capture must never be migrated or modified during normal development. Migration implementation/checks use verified disposable byte-for-byte copies. Before any separately authorized runtime migration, verify an ignored archival copy, record original/archive hashes, and migrate only a separate explicit v2 target. Original Part 4.1 replay stays read-only. HTTP supplies required Part 4.2 configuration, actions/state/history, and bounded backtest execution/results. Existing market/replay WebSockets remain unchanged. Proposed account/backtest notification sockets are deferred unless later evidence proves HTTP insufficient, and cannot block completion.

The managed session prepares a reviewed normal-PowerShell publication block only. That block verifies the feature branch at `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`, stages exactly the seven approved planning files, validates and shows staged content, commits `Plan Assignment 4.2 implementation`, pushes only the feature branch, and checks actual remote/local feature equality, unchanged main refs, and clean worktree/index. No merge is authorized. Publication is not claimed as completed by this record.

Approval-finalization checks passed across 75 candidate text files and 96 local links/anchors. Markdown fences, local destinations/anchors, credential and private-path patterns, and generated/ignored-file scope checks passed. All 71 protected raw hashes and 22 foundation prompt/data Git blobs remained unchanged. The candidate file set is exactly the same seven approved planning files, with no staged entries. `pip check` returned `No broken requirements found.` Read-only SQLite inspection retained schema 1, integrity `ok`, no foreign-key violations, 226 rows/maximum ID 226, and SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. No migration or provider connection occurred.

The strict Get-NetTCPConnection query could not access the managed shell's CIM resource. The checked native `netstat.exe -ano -p tcp` fallback succeeded and found no LISTENING rows for local ports 8000 or 5173. This checkpoint started no service. `git diff --check` passed. HEAD, main, and origin/main remain at the full starting SHA above.

The self-contained publication block passed PowerShell syntax parsing and 16 fully stubbed Git scenarios. Two valid cases succeeded; 14 unsafe/inconsistent cases stopped at the expected guard, covering native-command failure, unexpected working/staged files, a prepopulated index, known/literal/JSON/URL credential patterns, private paths, committed-content mismatch, remote-main drift, and dirty final state. The exact seven-file add and feature-only push arguments were checked. Every simulated Git mutation was intercepted; no real index write, commit, push, or merge occurred. The staged safety pattern also found no matches in the seven actual documents. Real staged-content and remote-post-push results remain for the manually executed block and are not claimed here. Implementation stays outside this checkpoint.

## Part 4.2 professor-material compatibility refinement

December 1, 2026. The original approved foundation was committed and pushed as `a8798d10b010963d54171e76d5953304bfd1c54b` (`Plan Assignment 4.2 implementation`). This supersedes the earlier pending-publication wording for that original checkpoint. Read-only preflight found feature HEAD and origin/feature at that commit, a clean worktree/index, and main/origin/main at `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`. GitHub's actual feature and main refs matched those distinct SHAs. The existing public origin is unchanged. This follow-up preserves the foundation commit and prepares a separate `Refine Part 4.2 compatibility planning` commit; it performs no Git writes or history changes.

### Professor references reviewed

| Local professor PDF | Complete review | Guidance retained |
| --- | --- | --- |
| [In-class Activity 3] Working with the Decision API | All 14 pages, including the diagram | Image assessment, precise evidence/cutoff, missing/stale handling, assessment probabilities distinct from deterministic calculations and trading. |
| [In-class Activity 4] Building an Agent in the Trading App | All 14 pages, including embedded screenshots | Thin wrappers around existing functions, bound snapshot/context, consistent results, and stale-result rejection. |
| [In-class Activity 5] Coordinating Trading Agents | All 15 pages, including embedded screenshots | Application validation of capture identity, current position version, single action recording, and recorded-outcome lookup before retry. |

The 43 pages were extracted and reviewed using already-installed runtime pypdf and Poppler, without dependency changes. The PDFs' four embedded video panes are broken placeholders. The PDFs and screenshots were reviewed; their linked demonstration videos were not played or claimed as verified. No PDF, extracted course account/link data, or temporary rendering was added to the candidate file set. An initial shell read failed before execution when the transport disconnected; its read-only retry succeeded.

### Planned refinements and unchanged boundaries

The [compatibility section](part-4-2-implementation-plan.md#part-43-compatibility-informed-by-activities-35) separates deterministic indicators/actions/backtests from future model assessments. It adds only planned position_version/expected-version/evidence columns and HTTP outcome lookup, alongside future deterministic stale/retry/wrapper/no-op/unsupported-choice checks. Position version starts at zero and advances once per committed fill; account state_version remains the broader sequence. Idempotency lookup precedes stale-version checks, so an identical request retry after a fill returns its original outcome. Future callers reuse the same application services; a returned assessment cannot directly change an account. SHORT is unsupported, with no sell/short remapping.

The 13-table design, approved implementation order, hand-calculated examples/defaults, one pending order, fixed close quantity, exact accounting, original v1 protection/hash, copied v2 migration boundary, required HTTP interface, unchanged WebSockets, and Part 4.1 report remain protected. No SDK/client, key/.env change, Decision API, chat, scanner, agent, monitor, model probabilities, automated agent trading, dependency, provider request, migration, or application/test behavior was implemented.

Refinement checks passed across 75 candidate text files and 99 local links/anchors. Markdown fences/destinations/anchors, credential/private-path patterns, and candidate generated/ignored-file checks passed. All 71 protected raw hashes and 22 foundation prompt/data Git blobs remained unchanged. Nine approved plan sections, including all fixtures/numeric examples, implementation order, migration/reset protections, historical policy, and defaults, matched the published foundation after line-ending normalization. The first section-comparison attempt falsely reported a difference because Windows decoded Git UTF-8 output using its default legacy encoding. Explicit UTF-8 decoding corrected the checker; the document bytes and examples did not need correction.

`pip check` returned `No broken requirements found.` Read-only SQLite mode/query_only retained schema 1, integrity `ok`, zero foreign-key violations, 226 observations, maximum ID 226, and SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. `git diff --check` passed, netstat found no project listeners, and the index remained empty. Exactly the seven allowed planning files changed. Runtime data/sidecars, dependencies, caches, and generated review output remain ignored and untracked. No provider request, dependency change, or migration occurred.

The revised self-contained normal-PowerShell block uses separate feature `a8798d10b010963d54171e76d5953304bfd1c54b` and main `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f` baselines, verifies actual remote refs, stages only the seven planning paths, checks/displays staged content, verifies the new commit parent/subject/blobs, and pushes only the feature ref. Syntax parsing and all 26 fully stubbed publication cases passed (two valid and 24 adverse cases). Native Git mutations were never invoked by those checks. The block does not amend, rewrite, force-push, or merge. Real publication remains pending student review and manual execution. No staging, commit, push, merge, or feature implementation occurred in this session.

## Prompt 09F - Deterministic SMA and crossover

The newest attachment, `Pasted text(6).txt` (336 lines), was read completely and executed as the [current implementation request](../prompts/09f-part-4-2-sma-implementation.md). Preflight found a clean feature branch/index at `f7f867d5800154c39027d2166e868f270bdf7b35`, with matching actual remote feature ref. Main/origin/main and actual remote main remained `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`. The original recording matched SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. Required instructions/docs/code/tests were reviewed completely before the implementation work. Existing Python 3.14.7/40 pins and Node 24.20.0/npm 11.19.0/eight direct pins/133 applicable installed entries matched their locks. No dependency or environment change occurred.

### Implemented behavior and exact reference

The production SMA module uses exact Decimal-to-Fraction arithmetic and completed-candle prefix sums. Display conversion happens after exact comparisons. Core/API tests independently reproduce every row below with a separate naive Fraction oracle, without production importing the oracle. Batch output and every completed prefix match exactly, including warm-up, sides, signals, and row fingerprints.

| Candle UTC, November 9, 2026 | Close | Short 2 | Long 3 | Retained side | Confirmed crossover | Observed backend result |
| --- | ---: | ---: | ---: | --- | --- | --- |
| 14:30 | 13 | Unavailable | Unavailable | Unset | None | Matched |
| 14:31 | 10 | 11.5 | Unavailable | Unset | None | Matched |
| 14:32 | 7 | 8.5 | 10 | Below | None | Matched |
| 14:33 | 13 | 10 | 10 | Below | None | Matched |
| 14:34 | 19 | 16 | 13 | Above | Upward | Matched |
| 14:35 | 7 | 13 | 13 | Above | None | Matched |
| 14:36 | 1 | 4 | 9 | Below | Downward | Matched |

There are exactly two signals, at 14:34 and 14:36 UTC. Separate equality tests cover initially equal pairs, first later non-equal side, retained side through ties, and a subsequent real change. A near-equal Decimal fixture crosses even when both displayed SMA values round to 1.0. Known zero is distinct from null. Partial-coverage completed candles count; missing candles are not synthesized. An extreme forming eighth close creates null short/long values, no crossover/marker, unchanged retained side/completed count, and no changes to the seven completed rows.

The bounded read-only [API contract](design-pipeline.md#prompt-09f-confirmed-sma-and-crossover) adds `GET /api/indicators/values`, bringing public HTTP operations from three to four while preserving both WebSockets. Market history reuses the same server source/evaluation as the chart. Replay uses read-only receipt-prefix reconstruction, original IDs, exact arrival/completion evaluation, and no current-wall-clock freshness test. Tests verify a future correction is absent before its arrival and appears only at the requested revealed prefix. Storage/schema/provider behavior stays unchanged.

Vue adds defaults 5/20, Apply, safe field messages, two labeled lines, two directional markers, warm-up explanation, and an accessible evidence table. It renders server results only. Canonical candle/input/context SHA-256 checks and local generation/abort handling reject stale settings/timeframe/mode/replay/reset/prefix/evaluation results. UTC evaluation matching preserves microseconds. Forming values have no preview. Existing live/replay and volume inspector assertions remain in the browser suite.

### Verification commands and outcomes

| Check | Observed result |
| --- | --- |
| Complete backend discovery in normal form, `backend/.venv/Scripts/python.exe -B -m unittest discover -s tests -v` from backend | Managed Windows default asyncio stalled at the first async health test after the candle cases; stopped only that owned session. It is not recorded as a pass. |
| Complete suite with the established process-local polling loop, `backend/.venv/Scripts/python.exe -B frontend/.cache/run-backend-tests.py` from root | **107 passed in 15.280 seconds**: 79 existing regressions, 14 pure SMA tests, and 14 indicator API tests. The ignored runner changes no application/test source, has a 120-second guard, and applies only to this restricted host. Normal PowerShell uses the standard discovery command. |
| Pure focused `python -B -m unittest discover -s tests -p test_indicators.py -v` from backend | **14 passed**, final 0.008 seconds. Independent oracle, all prefixes, full precision, equality, forming/partial/gaps/zero, validation, and fingerprints. |
| Focused API via polling runner modules `tests.test_indicator_routes` | **14 passed in 2.623 seconds**; prior combined API/replay regression also passed. Safe errors, all five intervals, logical replay clock, revisions, read-only/hash/provider assertions, and sequential/seek equality covered. |
| `python -B -m pip check` in backend/.venv | `No broken requirements found.` |
| `node --experimental-vm-modules --test frontend/checks/backend-service.test.js frontend/checks/indicator-view.test.js` | **27 passed in 126.396 ms**: 13 existing ownership/cleanup cases and 14 new indicator validation/projection/stale-response cases. |
| `npm.cmd --prefix frontend run lint` | Passed with zero warnings. |
| `npm.cmd --prefix frontend run build` | Passed: 24 modules; final marker-layout rebuild 788 ms. |
| Playwright discovery | Seven tests across three specs, retaining all five earlier tests and adding two SMA flows. Default 45-second tests, the existing scoped 75-second replay bound, and overall 120-second command remain. |
| Initial focused full-stack attempt, `npm.cmd --prefix .\frontend run test:connection -- indicators.spec.js --global-timeout=120000` | Failed in Vite readiness before browser assertions with `connect EACCES 127.0.0.1:5173`. The initial bind-only probe succeeded, but a follow-up actual connect probe confirmed EACCES. The global setup closed its owned Vite listener. That managed attempt was not a pass; final normal-PowerShell acceptance is recorded below. |
| Production audit, `npm.cmd --prefix .\frontend audit --omit=dev --cache .\frontend\.cache\npm --fetch-timeout=10000 --fetch-retries=0` | Registry access failed with `ENOTFOUND registry.npmjs.org`; no retry/install/update occurred. Earlier published zero-vulnerability audit remains historical and is not presented as a fresh result. |

Review corrected two integration issues before final checks: row fingerprints are per-prefix rather than full-series hashes, and replay evaluation must follow the original logical clock rather than market wall-clock validation. A bounded capacity probe initially rejected 1,000 selected events with 4,000 context rows because it rendered every discarded prefix; factoring the existing cursor transition and rendering once resolved it in 0.098 seconds. This preserves ordinary replay emissions. A 10,000-row 499/500 pure calculation took 0.259 seconds with exact prefix sums. An independent 2,009-value cross-language decimal-canonicalization probe had zero mismatches, and an actual Python result passed the actual frontend hash/context validator in memory.

Non-failing warnings were Node's experimental VM-modules notice and asyncio slow-task diagnostics in the host-only polling run. These did not change dependencies, tests, or application behavior.

### Browser and final preservation checkpoint

Both supplemental checks used the unchanged new Playwright test bodies in installed Chrome, serving built assets locally through browser routing, forwarding indicator HTTP queries to the production FastAPI app through an ASGI/stdin bridge, and supplying recorded replay frames through the existing routed WebSocket contract. No TCP server or provider connection was needed. Those supplements validated the real Vue/backend calculation boundary; full Vite/Uvicorn acceptance was established separately by the later normal-PowerShell run below.

| Supplemental actual Chrome flow | Final result |
| --- | --- |
| Seven-row batch, rendered line colors and marker text, extreme forming eighth, all seven paused replay prefixes | Passed in 5.208 seconds. All table values and crossover timestamps matched the reference. |
| Field validation, delayed window/timeframe/mode/reset responses, and corrupted fingerprint | Passed in 5.140 seconds. Current settings/context remained protected. |
| Browser page/console errors and external requests | Zero unexpected errors and zero external HTTP/WebSocket/provider requests in both flows. |
| Disposable constructed SQLite | Before/after SHA-256 `d1ba43d618e4deb8424a03ef8e2147d1bd2aceabbf7d9598a94cc473b8c458de` matched in both runs; the fixture contains seven observations. The owned bridge/browser and temporary database were removed. |

The managed supplemental commands were `node .cache/09f-browser-offline.mjs` and the same command with `stale`, from frontend. They are ignored host-check helpers, not the clean-checkout test command. Preliminary supplemental-harness attempts exposed an import path error, a child-close event race after successful checks, and an overly broad request-count assertion. The harness now subscribes to child closure immediately; the request check rejects invalid submitted settings while permitting a transient return to the previously applied valid pair. No functional assertion was removed. Visual inspection then showed redundant SMA price-axis titles obscuring the last marker. Removing only those redundant titles kept the accessible legend and made both arrows/text clear; the final lint/build/unit and both Chrome reruns passed.

One [public-safe constructed screenshot](evidence/09f-constructed-sma.png) was retained after visual inspection. It shows the 2/3 lines, upward 14:34/downward 14:36 markers, explicit Constructed test data source, and all seven accessible rows. It contains no private path, credential, personal information, text/EXIF metadata, or runtime secret. Existing Part 4.1 evidence images are unchanged. No screenshot is presented as live Yahoo or full local-stack evidence.

Final audit passed across 20 changed paths (19 text files and one new PNG). All 84 eligible candidate text files passed credential/private-path scans. All 34 Markdown files had balanced fences and 113 local file/anchor links resolved. All 14 candidate JavaScript files passed syntax checks. All 37 pre-change protected raw hashes remained unchanged, including 25 existing prompt files, the original instructor/data materials, governance/plan/disclosure/report, dependency files, both old evidence PNGs, and the original recording. All 22 foundation prompt/data Git blobs also matched. No runtime database/sidecar, environment, dependency directory, log, cache, or generated build/test output was a candidate committed file. The new PNG passed CRC/chunk checks and contains only IHDR/IDAT/IEND chunks.

Read-only final SQLite inspection retained user_version 1, query_only 1, integrity `ok`, zero foreign-key violations, 226 rows/distinct fingerprints/maximum ID, zero sidecars, and unchanged before/after SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. Native listener and owned-test-process checks found no listeners on ports 8000/5173, test services, or disposable test directories. `git diff --check` passed, the index is empty, feature HEAD/origin feature remain `f7f867d5800154c39027d2166e868f270bdf7b35`, and main/origin/main remain `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`. No Git publication occurred. Provider request counts are zero for Yahoo, OpenAI, brokers, and other market providers; both browser supplements recorded zero external requests. The single npm audit attempt failed at DNS and is reported separately from application/provider traffic.

The repeatable full normal-PowerShell command is:

```powershell
npm.cmd --prefix .\frontend run test:connection -- --global-timeout=120000
```

It requires ports 8000/5173 free and retains all original health/outage/recovery, volume, recorded update, replay/hash/zero-provider, stale HTTP/socket, and owned-cleanup assertions, plus the new complete SMA/browser checks. No assertion or timeout was weakened to bypass the host restriction. The new browser fixture writes only a clearly labeled disposable constructed database and removes it through owned-process cleanup. This checkpoint does not establish new live/historical Yahoo evidence.

### Prompt 09F AutoLoop - upstream response ownership

The student's subsequent normal-PowerShell run reported **6 passed and 1 failed**. The failure was `SMA validation and request retirement preserve the active settings and replay context`, at `frontend/tests/indicators.spec.js:187`: `apiResponse.json: Response has been disposed`. This is a preliminary failure, not a seven-test pass.

Cycle 1 inspected the interception and the installed Playwright implementation. `route.fetch()` uses the browser context's request context, and `APIResponse.json()` reads its remotely owned body lazily; a missing body or closed target produces the reported disposal error. The application's retirement still aborts its controller and checks the active generation. This particular test deliberately strips the browser fetch signal so a retired response can arrive and exercise those generation checks. Consequently the supplied stack alone does not establish that Vue's abort directly disposed the response. The exact Windows disposal timing could not be reproduced in the managed shell because Vite readiness failed first with loopback `EACCES`. No SMA calculation or application defect was established.

The smallest correction is confined to that test's interception harness: use the independent test-scoped Playwright `request` fixture for the real upstream GET, copy its HTTP status and parsed JSON immediately, and dispose the upstream response before any deliberate hold. Fulfillment receives only that owned status/JSON, with no retained `APIResponse`. Finally, release held responses and await `page.unrouteAll({ behavior: 'wait' })` before fixture teardown, so an active handler cannot outlive its API context. Upstream/read failures continue to fail the test. All existing settings, timeframe, mode, replay/reset, fingerprint, database-hash, browser-error, and zero-external-request assertions remain. Application cancellation, both complete replay runs, suite default 45 seconds, scoped replay 75 seconds, and global 120 seconds are unchanged.

| Cycle 1 check | Observed result |
| --- | --- |
| Smallest pre-fix attempt, `npm.cmd --prefix .\frontend run test:connection -- indicators.spec.js --grep "SMA validation and request retirement" --global-timeout=120000` | Vite readiness failed with `connect EACCES 127.0.0.1:5173`, before test assertions. Owned Vite cleanup completed. This did not reproduce or dismiss the reported Windows failure. |
| Corrected retirement test body in actual Chrome through the production FastAPI ASGI bridge | Passed in **7.616 seconds**. Delayed settings/timeframe/mode/reset results and corrupted fingerprints could not replace the active result. Zero unexpected page/console errors and zero external HTTP/WebSocket requests. |
| Unchanged seven-row/lines/markers/forming/replay-prefix Chrome flow through that bridge | Passed in **10.527 seconds**, with zero unexpected browser errors or external requests. Both supplements preserved disposable seven-row SHA-256 `d1ba43d618e4deb8424a03ef8e2147d1bd2aceabbf7d9598a94cc473b8c458de`. These are constructed supplements, not full-stack passes. |
| Ignored host-only route ownership regression, `node --test frontend/.cache/09f-route-ownership.test.mjs` | **8 passed in 84.244 ms**. It extracts the actual interception/cleanup code and checks copied data and HTTP status, disposal before the gate, unchanged corruption targeting, visible GET/JSON/disposal errors, and release/draining of pending handlers. Deterministic fakes provide this narrow lifecycle evidence; they do not replace browser assertions. |
| Existing focused Node cleanup and indicator checks | **27 passed in 130.747 ms**. Abort/late-response, context retirement, and owned-process cleanup regressions remain intact. |
| JavaScript syntax, zero-warning ESLint, production build, and pip check | Passed; build transformed 24 modules in **1.09 seconds**. `No broken requirements found.` |
| Managed complete required command, `npm.cmd --prefix .\frontend run test:connection -- --global-timeout=120000` | Attempted after the corrected supplemental flow passed; stopped in Vite readiness with the same loopback `EACCES`, before any of the seven tests ran. Discovery lists **7 tests in 3 files**. The subsequent normal-PowerShell result below establishes final seven-test acceptance and service cleanup. |
| Production audit | The previously verified production-only audit remains **zero vulnerabilities**, with unchanged dependency manifests/locks. This shell's new bounded, no-retry audit attempt was blocked by registry `ENOTFOUND`; it is not a fresh audit pass. No install/update occurred. |

Only `frontend/tests/indicators.spec.js`, this verification record, and `handoffs/current.md` were edited for this AutoLoop correction. The existing 20-file Prompt 09F working-tree scope remains. No application/backend source, dependency, schema, provider behavior, runtime recording, protected prompt, or evidence image changed during the correction. No Yahoo/OpenAI/other market-provider request occurred. Node's experimental VM-modules notice remains informational.

Final native listener checks found no listeners on ports 8000 or 5173 and no owned test processes. The protected original recording remains schema 1 with integrity `ok`, zero foreign-key violations, 226 unique observations/maximum ID 226, and identical before/after SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. All 37 protected hashes and 22 foundation prompt/data blobs remain unchanged. Safety/private-path checks passed across 84 candidate text files; 34 Markdown files and 114 local links/anchors passed, with no runtime/sidecar/dependency/generated/credential candidates. All 14 candidate JavaScript files passed syntax checks, and `git diff --check` passed. No Git metadata write occurred; the index is empty, feature HEAD/tracking ref remain `f7f867d5800154c39027d2166e868f270bdf7b35`, and main/tracking main remain `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`.

The corrected harness's normal-PowerShell acceptance command, subsequently verified successfully, was:

```powershell
npm.cmd --prefix .\frontend run test:connection -- --global-timeout=120000
if ($LASTEXITCODE -ne 0) { throw 'Seven-test Playwright verification failed.' }
$remaining = @(Get-NetTCPConnection -State Listen -ErrorAction Stop | Where-Object LocalPort -In 8000,5173)
if ($remaining.Count) { throw 'A listener remains on port 8000 or 5173.' }
```

### Final Prompt 09F normal-PowerShell acceptance

The student supplied the completed normal-PowerShell evidence: **all 7 Playwright tests passed in 46.0 seconds**. The corrected request-retirement test passed. The constructed SMA browser flow matched the exact seven-row 2/3 reference above, both upward/downward markers, forming-candle exclusion, and every replay prefix. Existing health/outage/recovery, recorded-feed updates, stale HTTP/socket rejection, and two-run read-only replay regressions also passed, preserving their browser-error, order, database-hash, and zero-external/provider assertions.

Expected intentional-outage/teardown `ECONNREFUSED` and `ECONNRESET` messages were non-failing. The normal-PowerShell production-only npm audit reported **0 vulnerabilities**. The final listener check found **no listeners on ports 8000 or 5173**. Git status still contained exactly the 20 Prompt 09F files. This supersedes the pending browser/audit status above while retaining the initial managed-shell limitations and preliminary 6/7 disposal failure as history.

This finalization updates only verification/continuity documentation: this record, `handoffs/current.md`, and the repeated pending-result paragraphs in `README.md` and `docs/design-pipeline.md` identified by the consistency check. The successful supplied browser result is used without rerunning the suite or contacting a provider. Application source/test behavior, dependency files, instructor prompts/data, evidence images, runtime recording, and schema are unchanged during finalization. Git publication remains subject to review of the exact feature-only publication block; nothing is staged, committed, pushed, merged, or migrated here.

Finalization checks passed again: 84 candidate text files scanned for credentials/private paths and unsafe generated/runtime/dependency candidates; 34 Markdown files and 116 local links/anchors; all 37 protected raw hashes and 22 foundation prompt/data blobs; read-only SQLite integrity `ok`, no foreign-key violations, 226 unique rows, no sidecars, and the unchanged protected hash. Syntax passed for 25 Python and 14 JavaScript files. `pip check` reported no broken requirements, ESLint passed with zero warnings, the production build transformed 24 modules in 780 ms, and `git diff --check` passed. The index remains empty, the exact 20-file scope and branch refs are unchanged, and no listeners remain on ports 8000/5173. The separate manual publication block requires feature HEAD `f7f867d5800154c39027d2166e868f270bdf7b35` and unchanged local/tracking/actual remote main `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`, validates actual staged contents and the protected recording, and commits/pushes only the feature branch with subject `Add deterministic SMA and crossover indicators` after student review.

## Prompt 09G - Configurable indicators and disposable migration

The complete newest attachment, `Pasted text(7).txt` (308 lines), was read and saved as [Prompt 09G](../prompts/09g-part-4-2-configurable-indicators.md). The repository gate passed before implementation: clean worktree/index on `feature/assignment-4-part-2`, local/tracking/actual remote feature `b9959f02a04f11f4703356c51e72a8a31b4a117a` (`Add deterministic SMA and crossover indicators`), local/tracking/actual remote main `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`, and the expected public GitHub origin. Native queries found no listeners on 8000/5173. Read-only protected-recording inspection retained schema 1, integrity `ok`, no foreign-key violations, 226 rows/max ID, no sidecars, and SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. Existing instructions, approved plan, relevant prompts, architecture, code, and tests were reviewed. All 40 Python pins, 133 applicable npm entries, and eight direct frontend pins matched their locks. No new dependency was needed or changed.

### Exact indicator reference and saved results

The Python registry exposes `sma` and `rolling_range` with strict `{window}` settings, exact fractional values, price units, warm-up/completion/coverage evidence, type/settings/calculation versions, and input/context fingerprints. SMA delegates to the unchanged 09F calculator; its pair, equality, crossover, and every-prefix regressions remain passing. Rolling range uses completed highs/lows only, with partial coverage visible and no invented gaps or forming points. The independent oracle calls no production calculation.

| Constructed candle | High | Low | Range 1 expected/observed | Range 2 expected/observed | Range 3 expected/observed |
| --- | ---: | ---: | --- | --- | --- |
| 1, 14:30 UTC | 12 | 9 | 3 / 3 | Unavailable / Unavailable | Unavailable / Unavailable |
| 2, 14:31 UTC | 15 | 10 | 5 / 5 | 6 / 6 | Unavailable / Unavailable |
| 3, 14:32 UTC | 13 | 11 | 2 / 2 | 5 / 5 | 6 / 6 |

At candle 3, the independent stored-row calculation is `max(15,13)-min(10,11)=5` for Range 2 and `max(12,15,13)-min(9,10,11)=6` for Range 3. The test fixture queries raw SQLite prices for those highs/lows without calling the registry or candle code; production history separately uses the existing candle calculation. Every incremental prefix matches batch results exactly. Tests also cover known zero, unknown/warm-up values, forming exclusion, partial coverage, gaps, invalid settings/extra fields, and late correction visibility.

A separate bounded performance probe calculated 10,000 rows with range window 500 in 3.272 seconds, using exact fractions. Actual history/replay selections retain their existing smaller API bounds; no timing or logical-order rule was changed.

The saved-config service preserves immutable version payloads and a mutable current projection. Stable request/hash retries return their original version even after subsequent edits. Conflicting IDs, stale versions, duplicate current names, and context rebinding fail without mutation; edit/disable appends a version. Public operation outcomes omit mutable `is_current`. A context supports at most 100 current instances and refuses overflow without silent truncation. Tests verify restart persistence, atomic rollback, and read-only queries. The [design contract](design-pipeline.md#prompt-09g-configurable-indicators-and-disposable-schema-v2) records all eight HTTP operations, safe 404/409/422/503 errors, and the two unchanged WebSockets.

### Disposable migration evidence

All 13 approved new STRICT tables and 14 explicit indexes are created with foreign keys enabled in one additive transaction. No account, order, fill, dataset, run, or accounting behavior is implemented or seeded. Full schema signatures, protected-path/alias checks, rollback-journal mode, version-last commit, rollback, v2 no-op reopening, and v1/v2 read-only replay compatibility are tested.

| Generated six-row source/copy check | Observed result |
| --- | --- |
| v1 source and verified byte-for-byte copy before migration | Both SHA-256 `824796bdb1735671dc73e27214e514829bc5500ab68627db2a250dc79778382a`. This is the constructed replay fixture, not the protected Yahoo capture. |
| Original constructed source after copy migration | Same count, bytes, and SHA-256. |
| Migrated disposable copy | Schema 2; SHA-256 `b618704a60ecfc712aa7fe185d58dda77d4f8419917c5d5aa638ad9dd92964dc`; integrity `ok`; zero FK violations. The whole-file hash appropriately differs from v1. |
| Observation evidence | Every row/column/ID/fingerprint/revision link, observation index SQL, and `sqlite_sequence` unchanged. |
| Complete v2 signature | Validated all 60 schema objects; canonical signature SHA-256 `fe360a96f0e920d622aab043e978f054968a9dc134c3675021180bea9c10e4b0`. |
| Repeated valid-v2 migration | Returned `False` (no-op), with the v2 file hash unchanged. |
| Injected DDL/final-signature failures and malformed/unsupported versions | Rollback/no mutation verified, including the final version update. |

The generated source/copy were removed by owned temporary-directory cleanup. No original recording was migrated or copied over. Normal startup still performs no migration. Configuration storage requires an explicit validated v2 path; absent/missing/v1 storage preserves healthy startup and reports configuration unavailability. Future runtime migration still requires separate authorization and a verified archive/copy. Replay remains read-only/query_only on both supported schemas.

### Automated and browser verification

| Check and command | Observed result |
| --- | --- |
| Registry focus, `python -B -m unittest discover -s tests -p test_indicator_registry.py -v` from backend | 12 passed in 0.015 seconds; the 14 unchanged pure SMA tests also passed. |
| Migration/configuration focus | 11 migration and 14 configuration tests passed. Final migration rerun: 0.778 seconds. |
| Configuration API plus 09F route focus through the established polling runner | 22 passed in 6.581 seconds. Final modified GET byte-preservation case also passed. |
| Complete backend, `backend/.venv/Scripts/python.exe -B frontend/.cache/run-backend-tests.py` from root | **152 passed in 55.063 seconds** within the existing 120-second host-runner guard. Includes all 107 earlier tests and 45 new cases. No ignored runtime capture is required by the tests. |
| All focused frontend checks, `node --experimental-vm-modules --test frontend/checks/backend-service.test.js frontend/checks/indicator-view.test.js frontend/checks/configuration-view.test.js` | **43 passed**, final 130.8324 ms: 13 cleanup, 14 SMA, and 16 saved-configuration cases. Scope, settings/type/version, source/mode/timeframe, prefix/reset/unmount, stable retries, zero/null, and fingerprints covered. |
| `python -B -m pip check` in backend/.venv | `No broken requirements found.` |
| `npm.cmd --prefix frontend run lint` | Passed with zero warnings. |
| `npm.cmd --prefix frontend run build` | Passed: 27 modules, final 864 ms; production script `index-CgrqILRb.js`. |
| Playwright discovery | **9 tests in 4 specs**. The original seven tests and their three spec files are unchanged; two saved-range flows are added. Existing 45-second default, scoped 75-second replay, and 120-second global bound remain. |
| Actual bounded Node loopback HTTP probe | Bind succeeded, connection failed with `EACCES`; the owned ephemeral listener closed in `finally`. The full local-stack suite was not started under that restriction. |
| Production-only audit with 10-second fetch timeout and zero retries | Failed at registry DNS, `ENOTFOUND registry.npmjs.org`. The prior 09F normal audit had 0 vulnerabilities with identical dependency locks; no fresh 09G audit pass is claimed and no update occurred. |

The two new unchanged Playwright test bodies ran in installed Chrome against final production assets, with real FastAPI ASGI HTTP/storage operations and actual `MarketFeed.subscribe` snapshot messages carried through an ignored local bridge. This bypasses only the blocked TCP transport. Those supplemental checks did not establish Vite/Uvicorn readiness/proxy/process cleanup or a full nine-test pass; the subsequent normal-PowerShell result below supplies that evidence separately.

| Final constructed Chrome flow | Observed result |
| --- | --- |
| Save Range 2/3, compare all rows, refresh/reopen, invalid zero preserves both instances and outputs | **Passed in 5.469 seconds**. Two persisted configuration rows, both version 1, same IDs/names/settings after refresh; exact final values 5 and 6. |
| Release an old version-1 value after editing to version 2 | **Passed in 5.030 seconds**. The current version/window-3 value 6 remained active; prior immutable version 1 remained stored. |
| Fixture database in both separate runs | Schema 2, integrity `ok`, zero FK violations; all 9 observation rows retained canonical row SHA-256 `3964838437f8035485a98e1075aafda93b2d99e6f31e2e961b1da1762d9e9db8`. Configuration writes intentionally change the disposable v2 file; observation identity/content stays unchanged. |
| Application requests/errors | Zero unexpected console/page errors, zero external browser HTTP/WebSocket requests, zero guarded Python external-connection attempts, and no live provider. |
| Local request accounting, save flow | HTTP: history 2, values 9, types 2, configuration GET 4, POST 2 (19 total); two actual backend market-snapshot captures. |
| Local request accounting, stale-version flow | HTTP: history 2, values 7, types 2, configuration GET 4, POST 1, PUT 1 (17 total); two actual backend market-snapshot captures. |
| Owned cleanup | Chrome and the ASGI child exited successfully; disposable databases/directories removed; no listeners on 8000/5173. |

The new [constructed screenshot](evidence/09g-constructed-ranges.png) was visually inspected. It shows distinct named Range 2/3 series, final table values 5/6, the Constructed test data source, a connected local browser WebSocket, and the actual provider-off feed state `Unavailable`. It contains no private path or credential. Its SHA-256 is `f012e7d61881172e5b0cb60228772396c59afc559d8c5b615a8c7863371b3c9f`. Earlier three evidence PNGs are unchanged. This is not live Yahoo evidence or replay of an additional captured session.

### Preliminary results, limitations, and review boundary

A draft migration initially placed table constraints before later column definitions; SQLite reported a syntax error near `cash_dec`. Sorting the generated columns before table constraints corrected that draft, without changing the approved schema. A fixture probe then exposed the still-pending v2 reader compatibility, which was implemented before final checks. A new route-inventory test initially passed 21 of 22 cases because the installed FastAPI nests included routers; inspecting those nested routes restored the exact eight-HTTP/two-WebSocket assertion without weakening it. Review also corrected malformed scope values and a retired save acknowledgement that could clear a newer form draft.

This host denied physical hard-link creation (`WinError 5`). The test still attempts a real link where permitted; here it verifies the same-file guard through controlled OS identity and asserts SQLite never opens. A separate deterministic same-file test always runs, with no skipped assertions. Actual hard-link creation remains unverified in this restricted host. An early supplemental wrapper supplied a constructed feed-status envelope; it was replaced with actual backend snapshot messages before final browser evidence/screenshot, preserving the provider-off state accurately. Node's experimental VM notice, asyncio slow-task diagnostics, and Git's LF-to-CRLF notices were informational.

No Yahoo, broker, AI/model, or other market-provider request/subscription occurred. The only non-application network activity was read-only GitHub ref verification and the failed npm registry audit. No runtime migration, dependency change, account/trading/backtest behavior, instructor-material edit, Git metadata write, or main modification occurred. Full local-stack verification was pending at that managed-shell checkpoint and was subsequently completed below. The fresh managed production-audit DNS limitation remains. The repeatable bounded browser command from the project root is:

```powershell
npm.cmd --prefix .\frontend run test:connection -- --global-timeout=120000
```

The final normal-PowerShell evidence below meets the nine-test and listener acceptance. Stop for review before staging, committing, or pushing. Suggested future commit subject: `Add persisted configurable chart indicators`.

Final preservation audit passed across the exact 25 changed paths: 10 modified tracked files and 15 new files. All 98 candidate text files passed credential/private-path scans; 35 Markdown files passed 129 local file/anchor links. Syntax passed for 34 Python and 17 JavaScript files. All 40 protected raw hashes, all 26 existing prompt files, all 22 foundation prompt/data Git blobs, and all 38 remaining unchanged baseline files were preserved. The old seven browser cases, their three spec files, the service helper, Vite setup, and Playwright configuration are unchanged. No runtime database/sidecar, environment, dependency, cache, log, or generated build/test output is an eligible committed candidate. The new PNG passed CRC checks with only IHDR/IDAT/IEND chunks. The index is empty; `git diff --check` passes with only informational LF/CRLF notices. Protected SQLite still has schema 1, query_only 1, integrity `ok`, zero FK violations, 226 unique rows/max ID, no sidecars, and its exact original hash. Native checks found zero listeners on 8000/5173 and no remaining owned test processes. Feature local/tracking/actual remote remain `b9959f02a04f11f4703356c51e72a8a31b4a117a`, and main local/tracking/actual remote remain `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`. Actual remote refs were verified read-only at both the gate and final review; no Git metadata was written.

### Final Prompt 09G normal-PowerShell acceptance

The student supplied the completed normal-PowerShell result: **9 tests passed in 1.0 minute**. Saved Range 2 and Range 3 survived refresh and returned **5** and **6** at candle 3. Invalid window zero preserved both valid configurations and their output. The delayed saved-indicator version test passed and could not overwrite the edited configuration. Existing SMA, health/outage/recovery, recorded-feed, stale-request/socket, and two-run replay regressions all passed with their substantive numeric, order/hash, error, and zero-provider assertions intact.

Expected intentional-outage and teardown `ECONNREFUSED`/`ECONNRESET` messages were non-failing. The final listener check found **no listeners on ports 8000 or 5173**. No provider or external application request was made. This successful local-stack result supersedes the pending nine-test status while preserving earlier implementation failures, routed checks, and host restrictions as history.

Dependency manifests and locks remain unchanged. Retain the prior verified **0-vulnerability production-only audit**; the fresh managed audit attempt failed registry DNS with `ENOTFOUND` and is not claimed as a pass. This finalization reruns no browser suite or provider connection. It changes only the necessary verification/continuity paragraphs in README, design notes, this record, and the handoff. Application/test behavior, instructor prompts/data, evidence images, protected recording, and runtime schema remain unchanged. The separately reviewed publication script must enforce the exact 25-file scope, original schema/hash/count, unchanged main and starting feature refs, staged-content safety, and identical reviewed/staged/committed blobs before pushing only the feature branch. Nothing is staged, committed, pushed, merged, or migrated during preparation.

Finalization reran and passed safety scans for all 98 candidate text files, 35 Markdown files/130 local links, all 40 protected hashes, all 26 prior prompt hashes/22 foundation blobs, and the 38 other unchanged baseline files. Read-only SQLite checks retained query_only 1, schema 1, integrity `ok`, zero FK violations/sidecars, 226 rows/distinct fingerprints/max ID, and the exact protected hash. An in-memory-only check validated the 60-object v2 signature without migrating any file. Syntax passed for 34 Python and 17 JavaScript files, `pip check` found no broken requirements, ESLint had zero warnings, the 27-module production build passed in 866 ms, and `git diff --check` passed. No listeners or test processes remain; the index is empty and the exact 25-file scope remains. A pre-finalization snapshot confirms that only the four documentation files changed in this continuation.

The self-contained manual publication script pins the reviewed 25 file blobs and allows only the expected feature SHA/origin fetch and push URLs. It checks local/tracking/actual remote feature and main refs, protected recording/schema/evidence, staged content and safety, then verifies the commit's exact paths/blobs before a feature-only push with tag following disabled. It rechecks unchanged main, matching feature refs, and a clean worktree/index afterward. The standalone staged checker passed seven isolated simulations, including missing/extra paths, credentials/private paths, changed evidence, and broken staged anchors. Recording-only checks require no Git operation, and v2 schema evidence requires only an in-memory SQLite connection. These review checks execute no real stage/commit/push. Commit subject: `Add persisted configurable chart indicators`.

## Prompt 09H - atomic simulated order execution

The complete 386-line newest `Pasted text(8).txt` is saved as [Prompt 09H](../prompts/09h-part-4-2-simulated-execution.md). The repository gate passed before edits: clean worktree/index; branch `feature/assignment-4-part-2`; local/tracking/actual GitHub feature `11e9b62f6204c4ec6cca2c8713fee3c7f2c9d0ff` (`Add persisted configurable chart indicators`); local/tracking/actual main `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`; expected origin; no listeners on 8000/5173. Actual remote refs were read through GitHub without fetching or writing Git metadata. All 40 Python pins and 133 applicable npm entries/eight direct pins matched their locks. HEAD remains unchanged throughout this uncommitted checkpoint.

### Service, evidence, and transaction contract

One Python account/action service and pure exact accounting module implement simulated AAPL whole-share, long-only accounts. Default cash is $1,000; initial cash is positive and at most $1 billion; quantities/positions are at most 1,000,000. No fees, slippage, borrowing, shorting, broker, advice, or profitability claim is involved. Decimal inputs become exact fractions, persisted in the approved canonical forms; terminating decimal text is capped at 128 characters and rational components at 1,024 digits. Half-even cents are display-only. Independent repeating-average and rounding tests verify exactness; Vue never calculates financial results.

Creation atomically inserts account/flat position with both versions zero. Stable creation/action IDs resolve before current-context, stale-position, or pending-order checks. An identical accepted retry returns the original order/fill, even after restart or context retirement; changed payload conflicts. New stale versions, a pending order, and flat close fail before insertion. Valid insufficient-cash/oversell requests may persist a rejected order; they advance account state only. Hold/wait create no order, fill, snapshot, version, or balance mutation. Creation is capped atomically at 1,000 accounts per source/mode, with existing creation retries still resolvable at the cap.

`BEGIN IMMEDIATE` owns acceptance and each fill transition. The existing partial unique index also enforces one pending order. Buy/sell/close execute once at a later eligible immutable observation ID, using trusted server-prefix evidence. Close stores its positive acceptance-time quantity; injected growth does not increase it, and insufficient holdings reject the entire close without a partial fill. Cash, average cost, realized amount, order status, one fill, one immutable fill snapshot, cursor, and versions commit or roll back together. Numeric-limit failures roll back the cursor too. Position versions advance only on fills; state versions also cover accepted/rejected orders. The existing snapshot schema has no state-version column: its unique `fill_id` joins the corresponding committed fill's `state_version_after`, rather than adding a schema field.

Feed execution runs after recorder persistence/ID assignment and before publication. Its executable source watermark excludes unusable observations and is separate from the chart's latest source time. Receipt-order IDs remain authoritative when receipt clocks tie or move backward. Duplicates, verified revisions, late source times, nonpositive/nonfinite prices, and live/constructed observations outside `0 <= original receipt - source <= 120 seconds` cannot fill. Ineligible accepted rows advance the processed cursor without moving the executable watermark. Replay ignores wall-clock freshness and can use only actively revealed selected arrivals, never future rows or a prior context seed as a new execution event. Pause/speed do not change that order. Replay reset/disconnect retires execution authority while preserving prior account history; no account reset/archive feature is added.

Seven HTTP operations bring the exact public inventory to **15 HTTP operations and two unchanged market/replay WebSockets**. Malformed requests return bounded 422, unknown IDs 404, pre-order conflicts 409, unavailable storage 503, and persisted business rejections a 200 outcome. History pages are 1-100; body/query sizes and IDs are bounded. An explicit `paper_database_path` must select existing validated v2 storage shared with its observation context. Missing/v1/wrong storage leaves normal health/history available and paper operations unavailable. Default startup performs no migration or paper-database creation. Paper-enabled replay correlation uses an opaque HttpOnly/SameSite cookie and a server epoch; raw cookie values never enter public JSON, evidence, or logs. It adds no authentication or new socket protocol. See the [complete design](design-pipeline.md#prompt-09h-atomic-simulated-order-execution).

The native Vue panel labels all actions simulated, displays exact/current state plus order/fill identities and UTC times, disables conflicting pending actions, and keeps hold/wait available. Lost/network/HTTP-5xx outcomes retain the original UUID/body for lookup before an explicit identical retry. A missing lookup never invents a new ID. Stale-position rejection refreshes state and requires explicit review. Current projections come from fresh GETs; delayed historical results and retired account/context/timeframe/mode/replay generations cannot replace them. Meaningful user operations update a polite status region without per-tick announcements.

### Independent constructed accounting reference

The fixture starts with a stored constructed price 99 at observation 1. It creates a disposable v2 database using the existing migration before server startup; it never uses or migrates the protected capture. New queued prices traverse the normal recorder/feed/service hooks. The expected calculation uses raw SQLite fill rows, `Decimal`/`Fraction`, and a separate cost-pool calculation; production accounting does not call this oracle.

| Event | Exact independent calculation | Observed cash / shares / average cost / cumulative realized | Position version / state version |
| --- | --- | --- | --- |
| Create | Initial 1000, flat | 1000 / 0 / Unavailable / 0 | 0 / 0 |
| Accept buy 4 after observation 1 | No already-revealed fill | 1000 / 0 / Unavailable / 0 | 0 / 1 |
| Fill buy at observation 2, price 100 | `1000 - 4*100 = 600`; cost `400/4 = 100` | 600 / 4 / 100 / 0 | 1 / 2 |
| Accept sell 1, then fill at observation 3, price 110 | `600+110=710`; realized `1*(110-100)=10` | 710 / 3 / 100 / 10 | 2 / 4 |
| Accept close, stored quantity 3; fill at observation 4, price 105 | `710+3*105=1025`; realized `10+3*(105-100)=25` | 1025 / 0 / Unavailable / 25 | 3 / 6 |
| Sell 1 while flat | Persist `position_quantity_unavailable`, no fill/balance change | 1025 / 0 / Unavailable / 25 | 3 / 7 |
| Hold, wait, restart, original-request lookup/retry | Same logical ledger, no new mutation | 1025 / 0 / Unavailable / 25 | 3 / 7 |

The three filled order IDs are 1/2/3 (buy 4, sell 1, close 3); order 4 is the retained rejected sell. Fill IDs 1/2/3 and snapshot IDs 1/2/3 reference observations 2/3/4, position versions 1/2/3, and fill state versions 2/4/6. Fill source times are `2026-11-09T14:30:10.000000Z`, `14:30:20.000000Z`, and `14:30:30.000000Z`; original receipt and execution times are respectively one second later. Fees are exactly zero. The oracle additionally checks each fill snapshot's mark, market value, equity, unrealized/total identity, exact stored average pairs, and final cash conservation. This validates required immutable fill snapshots; it adds no full P&L panel or completed-candle valuation history.

In the focused screenshot run, account ID 1's order/request identities were: buy `a4d81611-321c-4a46-8eba-acdedf54bef8`, sell `49e04f4c-8204-4c85-b16b-27d11a09c8ea`, close `676345da-0a2b-4381-afa6-316632920247`, and rejected sell `9b894991-1326-49cb-a44c-c05bde329771`. These are disposable simulated request IDs, not credentials or real-account identifiers. Repeated independent test runs generate new UUIDs while preserving the asserted logical sequence and results.

### Browser, restart, and database evidence

The focused actual Vite/Uvicorn/installed-Chrome flow passed **1 test in 26.7 seconds**, with the test body **17.0 seconds**. It verified all expected states, pending controls, stored close quantity, safe rejection/input preservation, hold/wait no-ops, and a genuine backend-process restart on the same disposable database. Two identical buy retries, one before and one after restart, and the historical request lookup all returned the original order/fill. Full read-only SQL evidence before/after restart matched exactly: one account, one position, four orders, three fills, three snapshots, final state 7/position 3, and four observations. The original seed observation was preserved. This is actual local-stack constructed evidence, separate from the earlier captured Yahoo session.

The seed's canonical observation-row SHA-256 was `0b1a889b44f730c951393ea8d670039d14b89bc572d902113ab16cadf2432677` before/after; the final four-row digest was `ee90729b1499d6cc457a46eb049de3555f90bcfe47bd4630e642fef5adbb25bb`. Schema 2, integrity `ok`, zero FK violations, and zero sidecars were verified at each read. The disposable whole-file hash is expected to change when observations and accounting rows are recorded; no claim equates it to the original capture or a read-only replay hash.

The [public-safe constructed screenshot](evidence/09h-constructed-account.png), SHA-256 `361e1af8bb5d739fcddc792f5924366ddda2912ddb01a23f82125c301f8c288d`, shows cash 1025.00, zero shares, unavailable average, realized 25, versions 3/7, four orders and three fills, and Constructed/Simulated labels. It is an unmodified actual browser capture, visually inspected for readability and private paths. The chart retains its real Recorded wire mode and queued constructed feed's Connecting state; no live-provider status is manufactured.

Both constructed backend processes had an enforced test-only external socket guard; each reported **zero external connection attempts**. Browser external HTTP/WebSocket requests and unexpected console/page errors were **zero**. The fixture delivered exactly three new observations. No Yahoo, broker, AI/model, or other provider session/request occurred. Read-only GitHub ref queries and the failed npm-registry audit are separate tooling activity.

Focused-run browser HTTP accounting: history GET 2, indicator-value GET 7, account-list GET 6, account create 1, state GET 15, order-history GET 13, fill-history GET 13, actions POST 6; **63 total**. Separate test API requests were three fixture advances, two identical retries, one historical lookup, and two network-counter reads; the owned process helper also made two successful health checks. Two local market WebSockets connected. These are observed counts for this run, not provider subscriptions.

### Preliminary checks and corrections

The first combined focused backend run passed 44/45: a draft test row intended as a correction lacked a verified event identity and was correctly treated as independent. The fixture was corrected to carry its verified revision chain; production observation identity rules were preserved. An API test initially expected an historical account projection on accepted retry; it was corrected to assert original order/fill identity while allowing a current projection. Review added safe 422 validation for malformed interval evidence before stream capture, guarded replay-generation mismatch before cursor writes, and covered account-cap concurrency and ambiguous 5xx responses. None required a schema, dependency, or SMA change.

The first actual focused browser attempt failed during setup: ten-second backend readiness ended in `ECONNREFUSED`, with no Uvicorn startup output or UI assertions. Separate bounded probes found factory/lifespan readiness in approximately 4.8-7.1 seconds, no deadlock, and no external-network attempt; that preliminary startup delay's cause was not proven. The second attempt completed the numeric and ledger assertions but failed the immediate port-closure check during restart. A subsequent strict check found the port closed, with the owned process gone. A first new-fixture-only condition poll then produced the third focused pass without increasing test bounds or inserting blind sleeps.

The first managed complete run was **2 passed, 6 failed, 2 not run at the then-current 120-second global bound**, not a pass. Six existing backend-dependent tests failed at the same shared helper's immediate `Port 8000 still accepts connections` check after child closure. The new simulated flow passed in 19.4 seconds and the routed timeframe test passed; both replay cases were not reached. Later native checks found no listeners or remaining logged owned processes. The second harness correction moved bounded condition polling into the shared cleanup helper and removed the redundant new-fixture adapter. After confirmed owned-child closure, it retries only the exact positive port-open result at 100 ms intervals for at most five seconds, clamping each socket timeout to the remaining budget. Closure still requires `ECONNREFUSED`/`ECONNRESET`; unknown status, permission failure, timeout, or a persistent listener fails. No additional process termination, unrelated-PID lookup, unconditional pass, or application behavior change was added. That correction preserved all existing nine browser test bodies, the 45-second default, the 75-second scoped replay limit, and the then-current 120-second global bound. The later authorized global-bound refinement and successful normal-PowerShell result are recorded below.

### Complete verification and review boundary

| Check | Observed result |
| --- | --- |
| Complete backend, `backend/.venv/Scripts/python.exe -B frontend/.cache/run-backend-tests.py --timeout 300` | **199 passed in 65.863 seconds**, using the established Windows-compatible host runner. Its explicit backend-only guard is bounded at 300 seconds; browser bounds are unchanged. Includes all 152 earlier cases plus 13 math, 24 store, and 10 API/integration cases. |
| `backend/.venv/Scripts/python.exe -B -m pip check` | No broken requirements found. |
| Python AST syntax | All **42** eligible Python files passed, without writing bytecode. |
| Shared cleanup helper focus | **18 passed**, including all 13 earlier cases and five new virtual-clock cases. Transient release requires confirmed closure, persistent-open cases fail at the exact five-second release bound, and unknown/permission/timeout failures never become passes. |
| All frontend checks, `node --experimental-vm-modules --test` with every `frontend/checks/*.test.js` path | **63 passed in 1,256.49 ms**: 18 cleanup, 14 SMA, 16 saved-configuration, and 15 account/recovery/retirement cases. |
| ESLint, `npm.cmd --prefix frontend run lint` | Passed with zero warnings. |
| Production build, `npm.cmd --prefix frontend run build` | Passed: **30 modules in 2.82 seconds**, script `index-DR_fuir8.js`. |
| Constructed test factory's writable-target boundary | Protected original and disposable v1 paths were refused before recorder construction; generated v2 was accepted with its one baseline row unchanged. The factory opens schema validation read-only/query_only and performs no implicit migration. |
| JavaScript syntax | All **20** eligible JavaScript files passed; the production build also compiled the Vue components. |

After the shared cleanup correction, the smallest existing health/outage/recovery browser check stopped at initial readiness in **12.4 seconds**, before any cleanup assertion: no Uvicorn startup output and ten seconds of `ECONNREFUSED`. No further full-suite retry was made. One separately bounded 20-second, owned-child import-timing diagnostic observed spawn at 0.044 seconds, first Python stderr at 0.265, Uvicorn process logging at 13.579, lifespan ready at 13.596, and HTTP 200 with exact `{"status":"healthy"}` at 13.667. Existing pandas/exchange-calendar imports dominated; paper-module cumulative imports were approximately 0.09/0.15 seconds. Instrumentation itself adds overhead, so those times do not prove the failed uninstrumented child's exact cause/duration. They establish successful local HTTP and no lifespan deadlock in that diagnostic. The owned child exited and its listener closed.

### Final Prompt 09H normal-PowerShell acceptance

The student supplied two completed normal-PowerShell runs. The first reached **8 passed and 2 not run** when the entire suite hit its **120-second global limit**. No test assertion failed, and both ports were released. This remains preliminary history, rather than a full pass. The second and final bounded run used `--global-timeout=180000` and reported **10 Playwright tests passed in 2.0 minutes**. Its final listener check found **no listeners on ports 8000 or 5173**. This successful result supersedes the pending complete-suite status and the preliminary global timeout.

The current complete-suite global bound is **180 seconds**. The existing individual limits remain unchanged: **45-second default**, **75 seconds for the long two-run replay test**, ten-second backend readiness, and the bounded owned-process cleanup checks. Only the command-line whole-suite allowance changed; no test assertion, application behavior, replay timing, dependency, or configuration was changed. The repeatable command from the project root with ports free is:

```powershell
npm.cmd --prefix .\frontend run test:connection -- --global-timeout=180000
```

The successful simulated execution browser flow matched the independent SQLite oracle and Vue account: buy 4 at 100 left cash 600, shares 4, average 100, realized 0; sell 1 at 110 left cash 710, shares 3, average 100, realized 10; close of stored quantity 3 at 105 left cash **1025**, shares **0**, average **Unavailable**, realized **25**. Exactly **four orders** remained (three filled and one safely rejected sell), with **three fills** and **three fill snapshots**. Position version ended at **3**; the successful fill ledger reported state versions **2, 4, 6**. The retained rejection did not change cash, holdings, or fills; hold/wait remained no-ops. Backend restart preserved the complete ledger. Identical retries returned their original results without duplicate orders, fills, snapshots, or mutations, and historical request lookup passed.

Existing health/outage/recovery, recorded-feed, SMA, saved-range, stale-response/socket, and replay regressions all passed. **Application errors, external browser requests, Yahoo/provider requests, and Python external attempts were zero.** Expected intentional outage and teardown `ECONNREFUSED`/`ECONNRESET` messages were non-failing. This is constructed simulated execution and offline regression evidence, separate from the earlier live Yahoo capture. This documentation finalization uses the supplied successful result and reruns neither Playwright nor a provider connection.

The production-only audit attempt used a 10-second fetch timeout and zero retries; it failed with `ENOTFOUND registry.npmjs.org`, exit 1. This is an unavailable fresh audit, not a vulnerability finding or a new pass. The previously verified zero-vulnerability production result remains historical evidence with manifests/locks unchanged. No dependency or machine-level update was made.

Final non-service audit passed: **111 candidate text files**, **36 Markdown files/146 local links and anchors**, **42 Python/20 JavaScript syntax checks**, **43 protected hashes plus 49 other unchanged baseline paths**, all **27 prior prompt-tree files** and **22 foundation prompt/data Git blobs**. All four previous PNGs are byte-identical. The new screenshot passed PNG chunk CRC/metadata checks, containing only image chunks and no text/EXIF metadata. Credential/private-path/runtime/generated-output/dependency tracking and staged-content checks passed; the index is empty. The old nine browser test bodies, Playwright configuration, Vite setup, indicator math, migration/schema module, dependencies/locks, Part 4.1 report, and approved plan are unchanged. Only the narrowly justified shared process helper and its focused tests changed in the earlier harness. `git diff --check` passed, with one informational LF-to-CRLF notice.

| Protected evidence, before and after | Observed result |
| --- | --- |
| Original Part 4.1 SQLite access | Read-only URI, `query_only=1`, schema 1, 226 rows/distinct fingerprints, maximum ID 226, integrity `ok`, zero FK violations, no sidecars. |
| Original SHA-256 before | `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8` |
| Original SHA-256 after | `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8` |
| Existing v2 schema, validated in memory only | Same 60-object signature SHA-256 `fe360a96f0e920d622aab043e978f054968a9dc134c3675021180bea9c10e4b0`; no schema/module modification or runtime migration. |
| Installed dependencies | All 40 Python pins, 133 applicable npm entries, and eight direct frontend pins match unchanged locks. |

The exact **25-file** review scope is:

```text
README.md
backend/app/main.py
backend/app/market_feed.py
backend/app/paper_accounts.py
backend/app/paper_math.py
backend/app/paper_routes.py
backend/app/paper_streams.py
backend/app/replay_routes.py
backend/tests/paper_fixture.py
backend/tests/test_indicator_routes.py
backend/tests/test_paper_accounts.py
backend/tests/test_paper_math.py
backend/tests/test_paper_routes.py
docs/design-pipeline.md
docs/evidence/09h-constructed-account.png
docs/verification.md
frontend/checks/backend-service.test.js
frontend/checks/paper-account-view.test.js
frontend/src/components/CandleHistory.vue
frontend/src/components/PaperAccount.vue
frontend/src/paperAccountView.js
frontend/tests/backend-service.js
frontend/tests/paper-execution.spec.js
handoffs/current.md
prompts/09h-part-4-2-simulated-execution.md
```

No runtime migration, provider connection, Part 4.1 report change, instructor-material change, Git write, or main modification is authorized. Full P&L/valuation history (Prompt 09I), account reset, backtests, historical retrieval, CI, and Part 4.3 remain deferred. Stop for review; suggested commit subject: `Add atomic simulated order execution`.

Final native listener checks found **no listeners on 8000 or 5173**. Logged owned backend/worker processes, including the diagnostic launcher and Python child, were gone; disposable smoke-test databases/directories were removed. No unrelated process was terminated. Node VM/NO_COLOR notices, asyncio slow-task diagnostics, Git line-ending notices, and intentional outage/teardown `ECONNREFUSED`/`ECONNRESET` logs are distinct from the recorded readiness/cleanup failures. Feature local/tracking/actual remote remain `11e9b62f6204c4ec6cca2c8713fee3c7f2c9d0ff`, and main local/tracking/actual remote remain `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`. Worktree changes are the 25 reviewed files above; the index is empty.

### Prompt 09H documentation finalization and publication review

This continuation records the student's successful normal-PowerShell evidence and changes only README, design notes, this verification record, and the handoff. Application/test code, the saved prompt, dependencies/locks, all images, the Part 4.1 report, instructor materials, and recorded observations remain unchanged. No browser suite, provider, service, or runtime-migration storage was opened for this finalization.

Repeated checks passed: **111 candidate text files**, **36 Markdown files/148 local links and anchors**, **42 Python/20 JavaScript syntax checks**, **43 protected plus 49 unrelated baseline hashes**, all **27 prior prompt-tree files/22 foundation blobs**, and PNG CRC/metadata checks. The protected original was inspected only through read-only/query_only SQLite: schema 1, 226 rows/distinct fingerprints/max ID, integrity `ok`, zero FK violations/sidecars, and unchanged `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. The existing 60-object v2 signature was checked in disposable memory only; no writable runtime was accessed. All 40 Python pins/133 applicable npm entries/eight direct pins match their locks. `pip check` found no broken requirements; ESLint passed with zero warnings; the **30-module build passed in 1.79 seconds**, retaining `index-DR_fuir8.js`. `git diff --check`, exact 25-file scope, empty-index, and native zero-listener checks passed. The production audit was not rerun; the prior zero-vulnerability result and later managed registry-DNS limitation remain accurately distinguished.

The separate self-contained normal-PowerShell publication script is prepared for review, not executed. It requires the starting feature SHA and unchanged local/tracking/actual remote main, pins the exact 25 reviewed files and screenshot, verifies read-only recording/staged schema/evidence/safety, checks committed contents against reviewed staged blobs, and allows only the feature push with no tags. It then requires matching local/tracking/actual remote feature SHAs, unchanged main, and a clean worktree/index. Its reviewed SHA-256 is supplied with the review handoff; no staging, commit, push, merge, or Git metadata write occurs in this turn.

## Prompt 09I - simulated P&L history and safe reset

The complete newest `Pasted text(9).txt` was read (348 lines). Its 14,517-byte verbatim original is kept in ignored local storage, SHA-256 `8908e02f31c68dfc7fa9345d4bbfcad280be2aac28648bcfb65ab4841536e584`. The student explicitly approved replacing its single private absolute project path in the [public prompt record](../prompts/09i-part-4-2-pnl-history.md) with a repository-root reference; every other byte of content is preserved. The public copy is 14,504 bytes, SHA-256 `07b829b440d02ba3d443f624a06364a0f04d5ff39e6643ed7091901d4ae20d25`. All earlier prompts and instructor CSVs remain unchanged.

### Repository and preservation gate

Preflight passed before edits: `feature/assignment-4-part-2`; HEAD/tracking/actual GitHub feature `bae93121f91a0d672237b15bbc767f38cad7bad0` (`Add atomic simulated order execution`); local/tracking/actual main `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`; clean worktree/index; no Git operation; expected origin; no port 8000/5173 listeners. Actual remote refs were inspected read-only. The original recording opened only read-only/immutable/query_only: schema 1, 226 rows/distinct fingerprints/max ID, integrity `ok`, FK violations 0, sidecars 0, unchanged SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`.

The existing Python environment was suitable. All 40 Python pins, 133 applicable npm entries, and eight direct frontend pins matched their locks; no environment/package was installed or changed. A preservation baseline pins all 116 tracked paths plus the original recording, with 45 protected files including all 28 prior prompt-tree files, five earlier evidence PNGs, schema/migrations, plan, disclosure, report, CSVs, and dependencies. The existing 60-object v2 signature remains `fe360a96f0e920d622aab043e978f054968a9dc134c3675021180bea9c10e4b0`.

### P&L and reset contract

The existing exact service/schema handles immutable fill/completed-candle snapshots, current valuation projections, and archive-and-create reset. No schema change, parallel ledger, dependency, provider, or WebSocket protocol is introduced. The two new operations are bounded `GET /api/paper/accounts/{account_id}/pnl` (cursor/limit 1-100) and explicit `POST /api/paper/accounts/{account_id}/reset`, bringing the exact inventory to 17 HTTP operations and the same two market/replay WebSockets. The [design](design-pipeline.md#prompt-09i-simulated-pl-history-and-safe-reset) records the event identities, interval policy, mark provenance, prefix authority, and safe error contract.

Completed marks use only the latest completed candle from the coordinator-owned revealed prefix and existing candle/aggregation functions. Forming and flat/archived contexts create no routine rows. The mark timestamp is its exchange-aligned interval end. The durable valuation interval follows the latest persisted validated order basis, independently of chart-only GET changes. Fingerprints cover one candle and its completion/coverage metadata, so an older correction cannot contaminate the latest mark's identity. Unchanged latest content is a no-op despite later clocks or unrelated prefixes. An actual A-to-B-to-A content transition uses its advancing trusted reveal identity, preserving all three correction events. Global latest account/context pricing time never regresses; current financial totals are recomputed from current holdings/cost/cash, rather than copying an older position's totals. Immutable fill prices/times and prior rows remain intact.

Reset resolves its durable old-account-bound request receipt before stale-version/context checks. One transaction archives the old account, consumes one state version, cancels a pending order with `account_reset`, and creates a new flat active account/context linked by `supersedes_account_id`, with state/position versions zero. It creates no close fill, P&L row, or deletion. All old balances, orders, fills, snapshots, and observations remain available. A new stale/conflicting/archived request fails safely; identical retry returns the same successor after restart. SQL and owned replay-attachment reconciliation must finish together before HTTP cancellation is propagated. The client freezes the original UUID/body and reviewed state version, looks up ambiguous results before an explicit identical retry, validates the returned successor's identity/name/cash/context, and never lets historical acknowledgements overwrite a newer selection.

### Independent deterministic reference

The writable fixture uses a generated v1 source, a verified byte-for-byte disposable copy, and explicit migration of that copy only. The source stays unchanged. The browser injects queued observations through the normal recorder/service path and advances a trusted test clock across real candle-completion boundaries. A read-only SQLite oracle uses raw stored facts and independent exact arithmetic, with no production accounting-function call.

| Event | Cash | Shares | Average cost | Market value | Realized | Unrealized | Equity | Total | Position / state version |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |
| Buy 4 at 100 | 600 | 4 | 100 | 400 | 0 | 0 | 1000 | 0 | 1 / 2 |
| Completed mark 110 | 600 | 4 | 100 | 440 | 0 | 40 | 1040 | 40 | 1 / 3 |
| Sell 1 at 110 | 710 | 3 | 100 | 330 | 10 | 30 | 1040 | 40 | 2 / 5 |
| Completed mark 95 | 710 | 3 | 100 | 285 | 10 | -15 | 995 | -5 | 2 / 6 |
| Close stored 3 at 105 | 1025 | 0 | Unavailable | 0 | 25 | 0 | 1025 | 25 | 3 / 8 |

The independent calculations are `1000-4*100=600`, `4*(110-100)=40`, `600+110=710` with realized `110-100=10`, then `3*(95-100)=-15`, equity `710+3*95=995`, and total `10-15=-5`. Closing adds `3*105=315` to cash and `3*(105-100)=15` to realized, giving cash/equity 1025 and realized/total 25. The completed browser run, read-only SQLite oracle, and Vue matched every row above: exactly three fills and five snapshots, with no initial row and no order for a mark. Reset archived old state 8 to 9, retained its five rows/three fills, and created a new $1,000 flat account with versions zero and empty history. A separate average-cost regression buys two at 100 and two at 120: cost `440/4=110`; selling one at 130 realizes 20 and leaves three at average 110.

### Preliminary verification and corrections

The first focused frontend run passed 25/26: a fresh account-list response restored action authority before the current account GET arrived. Keeping authority null until that fresh projection fixed it. All 26 focused account cases and all 74 frontend cases subsequently passed, including all 15 prior account cases and 11 new cases for P&L, reset, lookup, and retirement. Review added canonical name/cash checks to reset-result lookup. The final 74-case run passed in 444.6539 ms, with zero-warning ESLint and a 30-module build in 1.20 seconds (`index-C0F3ukpp.js`).

The first service focus passed 51/52: the restored-A fixture reused identical provider content and was correctly suppressed by the existing recorder. Supplying distinct verified revision evidence corrected the fixture; observation identity policy was unchanged. The next 52 cases passed in 10.805 seconds. Review added a further replay-reset prefix case before the final service run.

The initial integration focus passed 21 tests (seven new and fourteen existing inventory/indicator cases) in 25.904 seconds. Expanded cancellation cases then exposed a real replay-context gap: a committed reset/create could lose its attachment before a cancelled HTTP handler finished. Runs reported 7/8 and 17/19, with cancellation tests failing; these are not complete passes. Starlette's AnyIO level cancellation could interrupt a plain asyncio drain. Shielding both the owned SQL/reconciliation operation and its cancellation drain with the already-installed AnyIO 4.16.0 fixed it, while preserving cancellation propagation and rollback. The two focused real HTTP-cancellation cases passed in 2.318 seconds; all 19 integration/paper API cases then passed in 22.091 seconds. No dependency or lock changed.

### Completed automated checks

| Check | Observed result |
| --- | --- |
| Service/math focus | 52 passed in 10.805 seconds before the final extra replay-reset case; final 16 new service cases passed in 3.321 seconds. |
| Integration/API focus | 19 passed in 22.091 seconds: nine new P&L/reset integration cases and ten prior paper API regressions. The earlier 21-case inventory/indicator focus also passed. |
| Complete backend, `backend/.venv/Scripts/python.exe -B frontend/.cache/run-backend-tests.py --timeout 300` | **224 passed in 96.687 seconds**, including all 199 prior cases and 25 new cases. The existing bounded Windows-compatible host runner was used. |
| All frontend checks | **74 passed**, including 26 account cases and every prior cleanup/SMA/configuration case; repeated after the final copy clarification in 221.1398 ms. |
| `pip check` | No broken requirements found. |
| ESLint | Passed with zero warnings. |
| Production build | 30 modules; final post-copy build passed in 1.00 second, `index-C4cF-fZC.js`. The earlier pre-copy build passed in 1.13 seconds. |
| Complete Playwright suite | **11 passed in 1.6 minutes**, exit 0; the new P&L/reset test passed in **11.2 seconds**. Actual Vite, owned Uvicorn children, and installed Chrome were used. |

### Browser history and final acceptance

An actual bounded Node loopback HTTP probe passed and its owned ephemeral listener closed. Prior checkpoint loopback restrictions were not assumed. An early offline fixture-inspection tool call stalled for 1,411 seconds and was interrupted; it supplies no passing evidence and left no owned service or directory. The first focused browser attempt exposed fixture setup ordering: the guarded seed path was checked before the new disposable file existed. Creating that exclusive fixture file before copying/initializing the owned test database corrected only the new fixture. The next focus stopped at the unchanged ten-second readiness deadline, receiving `ECONNREFUSED` despite Uvicorn startup output; no UI assertion ran. A separately bounded direct startup diagnostic reached listening at 10.752 seconds and exact healthy HTTP 200 at 10.851 seconds, then stopped its owned child and closed the port. This was startup latency, rather than evidence of loopback denial; no readiness timeout was increased.

A supplemental actual-Chrome/production-ASGI run exercised the unchanged new browser body successfully in 28.209 seconds, including restart and SQL comparison. It did not establish Vite proxy/launcher acceptance. The final complete local-stack command then passed all eleven tests and superseded the preliminary readiness and pending-browser status:

```powershell
npm.cmd --prefix .\frontend run test:connection -- --global-timeout=180000
```

The complete suite retains the 180-second global bound, 45-second individual default, and scoped 75-second two-run replay bound. All ten prior browser test bodies, shared launch/cleanup helpers, Playwright configuration, and Vite setup are unchanged. Health/outage/recovery, recorded-feed updates, SMA and saved-range indicators, retired HTTP/WebSocket results, simulated execution, and both replay runs passed. The existing replay test independently matched close 105/volume 0 and retained six rows and SHA-256 `824796bdb1735671dc73e27214e514829bc5500ab68627db2a250dc79778382a`.

The new P&L flow verified every five-row reference above. Fill IDs 1/2/3 correspond to snapshots 1/3/5 and observations 2/4/6; completed-candle snapshots are 2/4. The successive revealed prefixes are 2/3/4/5/6. Fill state versions are 2/5/8; marks consume state versions 3/6 and do not change position version. Valuation source is `constructed_pnl_test`. Original source/receipt times and mark times are retained:

| Observation ID | Source UTC | Receipt UTC | Role |
| --- | --- | --- | --- |
| 1 | `2026-11-09T14:30:00.000000Z` | `2026-11-09T14:30:01.000000Z` | Initial seed, no account snapshot |
| 2 | `2026-11-09T14:30:10.000000Z` | `2026-11-09T14:30:11.000000Z` | Buy fill at 100 |
| 3 | `2026-11-09T14:30:50.000000Z` | `2026-11-09T14:30:51.000000Z` | Forming 110, marked only at `14:31:00Z` completion |
| 4 | `2026-11-09T14:31:10.000000Z` | `2026-11-09T14:31:11.000000Z` | Sell fill at 110 |
| 5 | `2026-11-09T14:31:50.000000Z` | `2026-11-09T14:31:51.000000Z` | Forming 95, marked only at `14:32:00Z` completion |
| 6 | `2026-11-09T14:32:10.000000Z` | `2026-11-09T14:32:11.000000Z` | Fixed-quantity close fill at 105 |

Reset request `b9d1837b-e572-4e13-a690-9a2fcfbb237a` archived account 1 at state version 9, position version 3, cash/equity 1025, and realized/total 25. Active successor 2 links to account 1, with cash/equity 1000, zero shares/realized/unrealized/total, unavailable average cost, versions zero, and no orders/fills/snapshots. Reset added no close fill or valuation. An actual owned-backend restart preserved all three old orders/fills and five snapshots, both accounts, and their reset link. Original action/reset identical retries, original request lookup, conflicting payload rejection, archived new-action rejection, bounded history, and stale UI retirement passed without duplicate mutation.

| Constructed database preservation | Before / after result |
| --- | --- |
| Generated immutable v1 source SHA-256 | `85a1634f316a126e0f31a208e51bc2880d23a405e5752f2d3eb4219a90d0c287`, unchanged |
| Six target observation rows, canonical digest | `9a9a736405b6f852eef5a7e9e26e6619d0da855d4a0c0122a0ff580cbd6f9eb2`, unchanged through reset/restart |
| Writable target | Verified byte-for-byte source copy, explicitly migrated to existing v2; only intended account/P&L state changed. No whole-file unchanged-hash claim is made for this writable copy. |

The new flow made **110 browser HTTP requests**, **19 separate local test API requests**, seven deterministic fixture advances, and two local market-WebSocket subscriptions across two owned backend processes. Browser application errors and external requests were **zero**; both Python processes reported **zero external attempts**. Yahoo/provider, broker, and model requests were zero. Read-only GitHub ref inspection is separate from application traffic. Expected intentional-outage `ECONNREFUSED`, WebSocket-teardown `ECONNRESET`, Node VM/NO_COLOR notices, asyncio slow-task diagnostics, and Git line-ending notices were non-failing. The prior zero-vulnerability production audit remains historical evidence with unchanged locks; no fresh audit pass is claimed, and the previously recorded registry-DNS limitation remains accurate.

Final review clarified one display-only explanation from "latest accepted order" to "most recent recorded order": persisted safely rejected/cancelled orders also carry the validated interval basis. The query, accounting, event policy, and browser assertions are unchanged. All 74 frontend checks, zero-warning ESLint, syntax, and build passed again after this copy correction. The complete eleven-test result and screenshot precede that wording-only change; their all-filled reference is unaffected. No additional provider connection or unnecessary full-suite retry was made.

The [public-safe screenshot](evidence/09i-constructed-pnl.png) is the unmodified image from this final complete run, SHA-256 `69620cbe6faf247293e38f96c4bb55cbc2c248ee2199ac1f6a1825e3c666112a`. Visual inspection confirmed simulated labels, all five rows, exact current totals, valuation source/times, the archived account, and the successor link. It contains no private path. This primary image replaces the earlier supplemental image; the five prior evidence images remain byte-identical.

### Final preservation and review boundary

The final audit passed across **122 candidate files/116 text files**, **37 Markdown files/160 local links and anchors**, **45 Python/21 JavaScript syntax checks**, **45 protected hashes plus 59 other unchanged baseline paths**, all **28 prior prompt-tree hashes**, and all **22 foundation prompt/data Git blobs**. All six PNGs passed chunk CRC/metadata checks; the primary screenshot hash and 14 frozen source/test/public-prompt hashes were enforced. Credential, private-path, text-control, runtime-database/sidecar, generated-output, dependency-directory, ignored-file, empty-index, exact-scope, and `git diff --check` checks passed. All 40 Python pins, 133 applicable npm entries, and eight direct frontend pins still match their locks. Actual GitHub feature/main refs were separately rechecked read-only and match local/tracking refs.

The exact 19-file review scope is:

```text
README.md
backend/app/main.py
backend/app/market_feed.py
backend/app/paper_accounts.py
backend/app/paper_routes.py
backend/app/paper_streams.py
backend/tests/pnl_fixture.py
backend/tests/test_indicator_routes.py
backend/tests/test_pnl_accounts.py
backend/tests/test_pnl_routes.py
docs/design-pipeline.md
docs/evidence/09i-constructed-pnl.png
docs/verification.md
frontend/checks/paper-account-view.test.js
frontend/src/components/PaperAccount.vue
frontend/src/paperAccountView.js
frontend/tests/pnl-history.spec.js
handoffs/current.md
prompts/09i-part-4-2-pnl-history.md
```

All logged owned browser-suite backend/worker processes exited, the new P&L disposable directories were removed, and final native checks found no listeners on 8000 or 5173. One ignored replay fixture predating this checkpoint was left untouched; no unrelated process or data was terminated/deleted. The protected original recording retains schema 1, 226 rows, integrity `ok`, zero FK violations/sidecars, and its exact original hash above. The v2 schema signature was checked in memory only; no runtime migration storage was opened. Unrelated source/tests, schema, dependencies, earlier prompts/CSVs/evidence/report, and account ledgers outside the intended disposable fixtures are preserved.

No provider call, Git write, runtime migration, or main modification occurred. Feature HEAD/tracking/actual remote remain `bae93121f91a0d672237b15bbc767f38cad7bad0`; main's three refs remain `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`. The index is empty. No normal-PowerShell rerun is pending for this checkpoint. All new evidence is constructed/simulated; it does not establish new live Yahoo receipt, financial advice, or future profitability. Historical retrieval, backtesting, CI, runtime migration, model/agent work, final report/video, and Canvas remain outside scope. Stop for review before publication; suggested subject: `Add simulated P&L history and safe reset`.

### Prompt 09I publication review

The student confirmed the observed 224-backend/74-frontend/11-browser results and exact five-row/reset evidence above. This continuation reviews README, design, verification, and handoff wording without adding behavior. README/design need no further correction. Only this record and the handoff receive publication-review notes; application/tests, the reviewed PNG, dependencies, schema, prompts, and observations remain unchanged. The browser suite and backend suite are not rerun; no provider connection or runtime migration occurs.

Repeated non-browser checks passed: 37 Markdown files/160 local links and anchors, 116 candidate text safety scans, 45 Python/21 JavaScript syntax checks, 45 protected plus 59 unrelated hashes, 28 prior prompt-tree hashes/22 foundation prompt/data blobs, the approved public prompt substitution, all six PNG CRC/metadata checks, and exact 19-file scope. Read-only/query_only original SQLite still reports schema 1, 226 rows, integrity `ok`, zero FK violations/sidecars, and the unchanged protected hash. The existing 60-object v2 signature is checked in disposable memory only. All 40 Python pins/133 applicable npm entries/eight direct frontend pins match unchanged locks. `pip check` found no broken requirements; ESLint passed with zero warnings; the 30-module production build passed in 1.01 seconds, retaining `index-C4cF-fZC.js`. `git diff --check`, empty-index, unchanged local/tracking/actual remote refs, and zero-listener checks passed. Prior zero-vulnerability audit evidence and the later managed DNS limitation remain distinguished; no new audit result is claimed.

A self-contained feature-only publication script is prepared separately in ignored `frontend/.cache/publish-09i.ps1`. It pins the reviewed 19 raw-file hashes and Git blob identities, protected/unrelated files, the screenshot, and original recording. It requires the approved origin and exact local/tracking/actual remote refs, validates working/staged/committed contents and safety, checks the recording before staging/commit/push and after push, and permits only the resulting commit to the feature ref with no force or tag following. It neither switches nor modifies/pushes main. The script is for review and is not executed. Its final SHA-256 and Windows PowerShell 5.1 parsing/simulated-failure validation are reported with the review handoff, avoiding a circular document/script hash. No staging, commit, push, merge, or Git metadata write occurs in this continuation.

Publication-script validation passed with actual **Windows PowerShell 5.1.26100.10068**, zero parser errors, **54 fake-only orchestration scenarios**, **three isolated native-helper groups**, and **51 Python verifier cases**. Scenarios cover ref/origin/scope/hash/evidence drift, recording rejection at all four gates, staging/commit/push failures, staged/committed content and safety, and final clean/synchronized state. The native groups exercise nine argument edge cases, UTF-8/80,000-byte stdin, empty stdout, nonzero exit, and bounded termination/closure of only a harmless owned child. Extracted real Python scanners/preservation functions are exercised separately from mocked control-flow failures, and the extracted read-only candidate audit passes against this checkout. The actual publication orchestration is never executed; simulations replace external boundaries and refuse unexpected operations.

Preliminary script review found two Windows compatibility issues before publication: .NET Framework lacks `ProcessStartInfo.StandardInputEncoding`, and PowerShell function calls require a quoted literal `'--'` to preserve the Git argument separator. The ignored script now writes UTF-8 through the owned stdin byte stream and preserves the literal separator. Full main refs avoid tag/branch ambiguity. These changes affect only the publication helper, not application/test behavior. The host restricted launching the validation harness with `-File`; its same code was validated through inline `-Command` without changing execution policy. No dependency, machine setting, provider connection, or Git write was needed. Final file/blob pins and the validation results are rechecked after the documentation freeze; the reviewed script hash is supplied separately.

## Prompt 09J - deterministic sequential SMA backtesting

The complete newest `Pasted text(10).txt` was read, all 503 lines/17,113 UTF-8 bytes. The [saved prompt](../prompts/09j-part-4-2-backtesting.md) is verbatim, with no private-path substitution, SHA-256 `a164170c827dbdb8d4179a4f80a450934bbf97cb2b8a19b9438949f4bf41b029`. All required instructions, design/plan/verification/handoff records, earlier assigned prompts, and relevant source/test patterns were reviewed before editing. Intermittent workspace reconnections interrupted read-only commands; pinned GitHub content at the clean starting commit supplied remaining document reads. These were environment transport errors, not application-test failures.

### Preflight and preservation boundary

The mandatory gate passed before any tracked edit: branch `feature/assignment-4-part-2`; HEAD/tracking/actual GitHub feature `850fd87351763f1ac98f7884162bf89df989b437` (`Add simulated P&L history and safe reset`); local/tracking/actual main `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`; clean worktree/index, no Git operation, approved origin, and no listeners on 8000/5173. The original recording opened read-only/immutable with `query_only=1`: schema 1, 226 rows/distinct fingerprints/max ID, integrity `ok`, zero FK violations/sidecars, and unchanged before/after SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`.

Existing Python 3.14.7, Node 24.20.0, npm 11.19.0, and PowerShell work; all 40 Python pins, 133 applicable npm entries, and eight direct frontend pins match unchanged locks. Before source edits, ignored baselines captured all 122 tracked files plus the original recording, including 47 protected paths (29 prior prompt-tree files and six earlier PNGs). The approved v2 schema already contains all seven backtest/dataset tables; its existing 60-object signature remains the preservation boundary. No new dependency, schema change, runtime migration, provider connection, or Git write is authorized.

### Independent constructed reference

The eleven one-minute AAPL candles start at `2026-11-09T14:30:00Z`. With SMA 2/3, initial cash 1000, quantity 4, and zero fees/slippage, independent Fraction arithmetic gives decisions at candle indices 5/7/9/11. Their orders are buy/close/buy/close; the first three fill at later candle opens 6/8/10 for prices 8/12/18. The last close remains `unfilled/no_next_candle`, leaving four shares open. The close-equity sequence is `1000,1000,1000,1000,1000,996,972,1016,1016,1024,948`. Final cash is 944, average cost 18, realized 16, unrealized -68, total/absolute return -52, final equity 948, and percentage return -5.2%. Maximum drawdown is `(1024-948)/1024=19/256`, or 7.421875%, including initial equity in the peak calculation. These are expected values; observed run/browser results are recorded only after their completed checks.

The processor resolves eligible pending orders using only the current open before close valuation, writes one close-equity point, advances the shared confirmed SMA state, and submits any later-candle action. Adjacent boundary equality is allowed; a later candle identity is required. A delayed signal cannot backdate execution into an open preceding its availability. Each candle's evidence commits atomically; a failed run retains earlier valid committed rows with null terminal metrics and a safe code. Manual-account tables remain separate.

### Implementation and API evidence

Prompt 09J adds `backtest_engine.py`, `backtest_store.py`, and `backtest_routes.py`, plus the accessible `BacktestWorkstation.vue`. The implementation reuses the verified completed-candle SMA state and exact simulated-account arithmetic. It imports only immutable constructed datasets, persists each run in the existing seven schema-v2 backtest tables, and never reads future candles during a decision. Nine operations bring the route inventory to 26 HTTP operations; both existing WebSockets and their version-1 messages are unchanged. Default startup keeps storage unavailable. Tests use only explicit disposable v2 databases, and no provider or broker request occurred.

The explicit index regression `test_all_histories_paginate_and_zero_based_equity_cursor_is_valid` converts logical candle/equity indexes to zero-based values, verifies `next_cursor == "0"`, and paginates decisions, orders, fills, and equity. After the saved indexing correction, the 38 focused engine/store/route tests passed in 17.738 seconds. Complete backend discovery then passed **262 tests in 123.648 seconds**. Non-failing pandas and asyncio timing diagnostics were retained; no test was skipped or weakened.

The frontend module checks passed **92 tests** with the required Node VM-modules flag. ESLint passed with zero warnings, Vite transformed 33 modules in the successful production build, and `pip check` reported no broken requirements. The first local Node invocation omitted the VM flag and produced one module-loader error; the corrected project command passed and supersedes that command-only mistake.

### Browser acceptance and corrections

The first focused browser attempts exposed evidence-harness defects, not engine result mismatches: the summary test looked for values through a `<dl>` locator that did not select the sibling `<dd>`; the independent oracle and expected-action list called warm-up `skip` while the shared engine/reference correctly used `wait`; and the multi-run fixture checker retained the stale oracle wording. Those three expectations were corrected without changing application arithmetic or weakening any result assertion. Focused Chrome then passed both retirement and complete constructed-run flows. It verified persistence across a real backend restart, identical request retries, stale-response protection, zero unexpected application errors, zero browser external requests, and the exact SQL/API/Vue result.

The new backtest app factory has a heavier cold import than the earlier factories and repeatedly exceeded their shared ten-second readiness default. `backendService` now accepts an optional readiness value while retaining ten seconds for every existing caller; only the new backtest fixture requests 15 seconds, inside its bounded 20-second setup slot. Individual test timeouts and all legacy assertions remain unchanged.

The first complete run under `--global-timeout=180000` reached **7 passed, 6 not run** with no assertion failure before the global deadline, and cleanup released both ports. The final bounded command was:

```powershell
npm.cmd --prefix .\frontend run test:connection -- --global-timeout=300000
```

It passed **all 13 Playwright tests in 4.6 minutes**. Existing health/outage/recovery, market data, SMA, saved configuration, paper execution, P&L/reset, replay, request-retirement, and cleanup regressions all passed alongside the new backtest flows. Expected intentional-outage and teardown `ECONNREFUSED`/`ECONNRESET` output was non-failing. No application service remained listening on ports 8000 or 5173 afterward.

### Exact constructed result and evidence

The independent SQLite oracle, API, and Vue matched four orders, three fills, and the complete eleven-point equity curve. Fills were 4 shares at opens 8, 12, and 18. The last close order remained unfilled with `no_next_candle`. Final values were cash 944, quantity 4, average cost 18, realized P&L 16, unrealized P&L -68, market value 4 (four shares at final close 1), total/absolute return -52, equity 948, percentage return -5.2%, and drawdown `19/256` = 7.421875%. The public-safe [constructed screenshot](evidence/09j-constructed-backtest.png) has SHA-256 `9a2327a589743981aa9f4eda6be3aae5333557df9c7d793eba06ddc5a9fce3ef` and visibly includes provenance, settings, terminal results, the curve/table, decisions, orders, fills, the unfilled reason, and limitations.

This evidence establishes that the implementation follows the documented sequential strategy and exact accounting for the constructed fixture. It does not establish profitability on unseen data, include transaction costs/slippage, download historical Yahoo data, force final liquidation, place a real order, or provide financial advice. Historical provider retrieval, CI/GitHub Actions, runtime migration, models/agents, final Part 4.2 report/video, and Canvas submission remain separate checkpoints.

### Final preservation and review boundary

After the browser pass and documentation edits, the 38 focused backtest tests passed again in 17.581 seconds, all 92 frontend checks passed again, ESLint remained at zero warnings, and the 33-module production build passed. The final documentation check validated 172 local links/anchors across 38 project Markdown files. Safety scanning passed across all 21 changed text files, and `git diff --check` passed with only Git's existing LF-to-CRLF notices.

The protected recording was reopened read-only/immutable and independently reported schema 1, integrity `ok`, zero foreign-key violations, 226 rows, 226 distinct fingerprints, maximum observation ID 226, and zero sidecars. Its before/after SHA-256 remained `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. The final screenshot hash remained `9a2327a589743981aa9f4eda6be3aae5333557df9c7d793eba06ddc5a9fce3ef`. Ports 8000/5173 had no listeners, the Git index was empty, feature HEAD/tracking matched `850fd87351763f1ac98f7884162bf89df989b437`, and local/tracking main matched `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`.

The earlier ignored diagnostic directory, `backend/backtest-probe-df0svs3d/`, held a disposable constructed SQLite copy from cold-start timing. The initial exact-path removal was denied by command policy; that remains historical cleanup evidence. The student subsequently confirmed cleanup, and the publication review independently verified that the directory no longer exists. No diagnostic-directory cleanup remains pending. Nothing is staged, committed, pushed, merged, or migrated at this review boundary.

### Prompt 09J publication preparation after verified cleanup

This continuation uses the completed 262-backend/92-frontend/13-browser evidence without rerunning the backend or browser suites. Only README, design, verification, and handoff wording changes: confirmed cleanup replaces the stale deletion instruction; final market value is corrected to `4*1=4`; import idempotency is accurately described as content/provenance identity; the exact nine operations, cursor kinds, hold/wait behavior, and current 300-second browser command are documented. All application/test bytes, prior prompts/data, dependencies, schema, and evidence images remain unchanged from the reviewed checkpoint.

Repeated checks passed across 135 candidate files/128 text files, 38 Markdown files/172 local links and anchors, 52 Python/24 JavaScript syntax checks, 47 protected plus 67 other unchanged baseline paths, all 29 prior prompt-tree hashes, and 22 foundation prompt/data Git blobs. Seventeen frozen source/test/public-prompt hashes and the reviewed PNG hash are enforced; all seven images pass CRC/metadata checks. Credential/private-path/runtime/sidecar/generated/dependency/ignored-file scans, exact 22-file scope, empty index, no Git operation, `git diff --check`, and zero listeners on 8000/5173 pass. Original SQLite is inspected read-only/immutable/query_only and retains schema 1, 226 rows, integrity `ok`, zero FK violations/sidecars, and the exact original hash above. The existing 60-object v2 signature is checked in memory only. All 40 Python pins/133 applicable npm entries/eight direct frontend pins match unchanged locks. `pip check` found no broken requirements; ESLint passed with zero warnings; the 33-module build passed in 6.47 seconds (`index-BLCMnYr1.js`). Local/tracking/actual remote feature and main refs match the required starting SHAs. No provider, service, runtime migration, or Git write occurs here.

The self-contained, ignored `frontend/.cache/publish-09j.ps1` is prepared for review, not executed. It pins all 22 reviewed raw hashes, all 135 candidate Git blob identities and modes, protected/unrelated files, the original recording, and the evidence PNG. It checks recording preservation and completed probe cleanup before staging, before commit, before push, and after push; validates complete working/staged/committed contents and safety; requires the approved single origin and exact local/tracking/actual remote refs; and permits only one resulting single-parent feature commit with subject `Add deterministic sequential SMA backtesting` and a no-force/no-tags feature push. It never switches, merges, modifies, or pushes main. Its final SHA-256 is reported separately to avoid a circular document/script hash.

Actual Windows PowerShell 5.1.26100.10068 parsing passed with zero errors. Validation passed 55 AST-based fake-only publication scenarios, three isolated native-helper groups, and 56 Python pure/model verifier cases, plus the real extracted read-only candidate audit. Cases cover origin/ref/scope/raw/blob/mode/evidence drift, the four recording gates, incomplete cleanup, unsafe contents, commit parent/subject, failed staging/commit/push, final synchronization and clean state. Native checks cover nine argument edge cases, Unicode/80,000-byte UTF-8 input, empty output, nonzero exit, and bounded cleanup of only a harmless owned child. Simulations replace external boundaries and reject unexpected operations; the actual publication orchestration never runs. The same checks are repeated after the final documentation pins are regenerated.

A preparation-only filename replacement initially targeted the old ignored publisher instead of the new filename. It was caught before publication validation or execution. The old 09I helper was restored byte-for-byte and independently checked against its original 62,738-byte SHA-256 `80227becb2dac4a264223a1ef62ee30245a5ea981256425be0b48b95bb968dc7`; the new script path and ignore checks were then corrected. No application, test, evidence, runtime database, or Git metadata changed as a result. Git's existing line-ending notices remain informational. Stop for review before executing the publication script.

The exact reviewed publication scope is:

```text
README.md
backend/app/indicators.py
backend/app/main.py
backend/app/backtest_engine.py
backend/app/backtest_routes.py
backend/app/backtest_store.py
backend/tests/test_indicator_routes.py
backend/tests/backtest_fixture.py
backend/tests/test_backtest_engine.py
backend/tests/test_backtest_routes.py
backend/tests/test_backtest_store.py
docs/design-pipeline.md
docs/evidence/09j-constructed-backtest.png
docs/verification.md
frontend/src/App.vue
frontend/tests/backend-service.js
frontend/checks/backtest-view.test.js
frontend/src/backtestView.js
frontend/src/components/BacktestWorkstation.vue
frontend/tests/backtest.spec.js
handoffs/current.md
prompts/09j-part-4-2-backtesting.md
```

## Prompt 09K - bounded historical snapshot and reproducibility

The newest attachment, `Pasted text(20261207-030718).txt`, was read completely (374 lines/14,750 UTF-8 bytes), together with all required instructions, README, approved plan, design, verification/handoff, and Prompt 09J before editing. The [public prompt](../prompts/09k-part-4-2-historical-yahoo-backtest.md) changes only its one private absolute project path to a repository-root reference. Its 14,737 bytes have SHA-256 `64f05e0a44ea5d6b8b48fa0e444253d54a129f0369f4ded957daf38838d08abc`; the ignored verbatim original is `35d8e41a9f26b90cfb43c58b69d1b045e3c1cdbddcb4ef82c0e707525498beac`. A byte-level proof confirms every other byte, including the lack of a trailing newline, is preserved.

### Preflight and protected boundaries

Before tracked edits, feature local/tracking/actual remote matched `cc08a015290440e8a9139992b09abddcd85583bf` (`Add deterministic sequential SMA backtesting`); main's three refs matched `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`. The branch, approved origin, clean worktree/empty index, no Git operation, and free ports passed. A no-lifespan production OpenAPI inspection confirmed 26 HTTP operations and the existing `/api/market-feed` and `/api/replay/stream` WebSockets. All 40 Python pins, 133 applicable npm lock entries and eight direct frontend pins matched installed versions. No dependency changed.

The original recording opened read-only/immutable with `query_only=1`: schema 1, 226 observations/distinct fingerprints/maximum ID, integrity `ok`, no foreign-key violations or sidecars. Before/after SHA-256 remains `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. Ignored baselines captured 135 tracked files plus the original recording and 49 protected paths, including all prior prompt/data files and seven PNGs. Only generated disposable v1 sources/copies are migrated for offline tests; their originals are hashed before/after. The protected recording is neither written nor migrated. No historical evidence target was created after the real retrieval failed.

### Original managed-shell retrieval - failed, no retry

An exclusive single-use owned-process harness invoked installed yfinance 1.8.0 once. It used AAPL only, `start=2025-01-01`, exclusive `end=2026-01-01`, `interval=1d`, `prepost=False`, `actions=True`, `auto_adjust=False`, `back_adjust=False`, `repair=False`, `keepna=True`, `rounding=False`, `timeout=10`. Application/checkpoint retries were zero; a parent process enforced the separate 30-second total bound and closed its owned child. A project-local ignored cache was selected before ticker creation. Provider logs/raw payloads, cookies, crumbs, URLs and environment contents were not printed or saved as evidence.

| Observed field | Result |
| --- | --- |
| Top-level history attempts / checkpoint retries | 1 / 0 |
| Observable Session HTTP calls | 3 GET attempts |
| Host categories | Finance 1; Yahoo support 2 |
| HTTP responses / successful calls | 0 / 0 |
| Failed calls / final local error category | 3 / `DNSError` |
| Safe result code | `historical_retrieval_failed` |
| Retrieval / full harness elapsed | 0.198 s / 5.366 s |
| Owned child closed / protected hash unchanged | true / true |
| Accepted real candles, actual range, content/provenance hashes | Unavailable; no accepted snapshot |
| Real historical run and public 09K screenshot | Not created |

Counts instrument Session request calls; lower-level DNS/internal redirects are not independently counted. At this preliminary checkpoint there was no second top-level call, retry, alternate range/symbol/provider, streaming WebSocket, broker or model request, and real historical receipt remained unverified. No manufactured or injected result substituted for the failure. The later separately authorized normal-PowerShell success is recorded in [Prompt 09K-B](#prompt-09k-b---successful-saved-yahoo-historical-evidence); it supersedes that unverified receipt status. Existing Part 4.1 live AAPL receipt and offline replay remain separate successful evidence.

### Adapter, immutable import and UI

The adapter validates daily labels against the existing XNAS/XNYS schedule, preserving source `America/New_York` and normalized UTC, literal requested dates versus actual session range, retrieval/library/action/gap metadata and canonical candle identities. Requested date boundaries normalize to local-midnight `05:00Z`; session open/close normalization handles holidays, DST and early closes. Duplicate/unordered/nonmidnight/non-session rows, invalid OHLC, non-finite or nonpositive prices and invalid volume fail safely. Missing bars remain gaps. Because installed yfinance sorts/deduplicates and zero-fills volume, the one-shot evidence path checks original quote timestamp order and retains only original timestamp/volume facts before conversion. Null remains unavailable and verified zero remains zero; absent original evidence makes a returned zero unavailable.

Trusted `BacktestStore.import_historical(HistoricalSnapshot)` validates canonical hashes before persistence, binds stable UUID/retrieval provenance and server import UTC, atomically reuses exact snapshots and rejects conflicting facts/provenance without mutation. Public raw HTTP import remains constructed-only and cannot retrieve a provider. Existing tables, schemas, default startup and WebSockets are unchanged. Saved historical runs reuse the 09J event order and exact arithmetic. The additive HTTP equity display coordinate `chart_drawdown_value` is calculated on the server in percent units; exact stored drawdown and formatted percentages remain unchanged.

The Vue panel labels historical snapshots, static/not-live state and injected fixtures explicitly. It displays requested/actual bounds, count, timezone, unadjusted policy, retrieval/library/action/gap evidence, fingerprints, settings, histories, terminal/open/flat outcomes and limitations. Separate labeled equity/drawdown panes and their accessible table consume server results. A reviewed listing-retirement edge could let a delayed pre-selection dataset page clear a newer selection; dataset/run listing controllers now retire on selection/settings changes alongside run/history generations. Deterministic tests force both historical-to-constructed and constructed-to-historical late delivery. No browser-side strategy/accounting calculation was introduced.

### Independent offline fixture and verification

The injected fixture uses 50 regular sessions with SMA 5/20, initial cash 10000, ten shares, zero fees/slippage, and no forced liquidation. The independently calculated upward signal is at ordinal candle 30, followed by buy ten at ordinal 31 open 113; downward signal at ordinal 42 closes ten at ordinal 43 open 89. Canonical imported indices are zero-based (signals 29/41, fills 30/42). Final cash/equity is 9760, flat, average cost unavailable, realized/total/absolute return -240, unrealized 0 and percentage return -2.4%. Initial equity participates in the peak; peak 10170 gives maximum drawdown 41/1017. These are deliberately constructed facts, not captured Yahoo values.

The independent reference imports only standard-library modules and recomputes fresh prefix SMA sums and accounting with Fraction/Decimal. It audits raw SQLite read-only/query_only, every decision/information fingerprint/order/fill/equity/summary and dataset content/provenance identity, batch versus stepwise processing, future-only edits/appends, delayed-open eligibility, insufficient-cash rejection, initial-peak drawdown, final unfilled/open positions, restart and byte-identical identical import/run retries. A populated manual account/order/fill/P&L digest remains unchanged. Test socket/DNS guards assert zero external attempts.

The focused Chrome/SQLite run independently matched all 50 decisions/equity points, 19 warm-up decisions, 37 wait actions, 11 hold actions, one buy, one close, two crossovers, two filled orders/fills, and zero final unfilled orders. Its injected dataset content hash is `268e73fe97cae1e0b62207e405cd1fbbf08a95dfb0e480f9c4cc6860bcb06744`; provenance hash is `4d78fe08f225951902dc0d9c78f1d32d9e6ee548a08e88100a023f8f64627ac8`. Its saved database hash `78e13c5d0c664a3babe4ad5c7801f18b196933cd1cb12fe1966e34e364d4523f` remained identical through request retries and backend restart; its generated v1 source stayed `18d144ee2a19743fa8d71cac38000f070d6179037ea15339fd73ccede3579302`. These hashes identify the disposable constructed fixture, not a Yahoo receipt or the protected Part 4.1 capture.

Smallest relevant checks passed before complete discovery: 15 adapter tests, 38 historical/legacy store/route tests, and 12 independent-reference tests. Initial adapter drafting produced 13 passes/two fixture-construction errors because pandas inferred incompatible assignment dtypes; explicit object fixture columns fixed those errors. One expanded store run reached 35/36 because a new assertion was placed under the wrong test method and referenced `first` out of scope; correcting the test boundary produced the passing rerun. No production assertion was removed. A read-only shell probe also found `rg` unavailable and used native PowerShell/Python reads instead.

Complete backend discovery passed **301 tests in 141.877 seconds** using the established process-local Windows polling-loop runner (`python -B frontend/.cache/run-backend-tests.py --timeout 300`). All frontend Node checks passed **101/101** with the required VM-modules flag; ESLint passed with zero warnings, `pip check` found no broken requirements, and the production build passed (33 modules). Non-failing notices included the installed exchange-calendar/pandas deprecation, asyncio slow-task diagnostics, Node VM warnings and Git line endings. Prior production-only npm audit remains historical **zero vulnerabilities**; no fresh registry/audit success is claimed and the later managed-shell DNS limitation remains accurate. Dependency declarations and locks are unchanged.

The first focused browser command ran only the two new historical cases under a 120-second global bound and reported **two failed**. The first exceeded the new fixture's 20-second setup slot after its separately bounded create/readiness phases; Uvicorn reached exact healthy HTTP 200. The second correctly received a retired response but its harness waited for `Response.json()` even though the controller can reject a stale generation before parsing. AutoLoop cycle 1 changes only the new test harness: its setup slot is 35 seconds for the existing 15-second seed plus 15-second readiness phases and overhead; its body limit remains 45 seconds, and all earlier test limits are unchanged. An owned body copy and fetch-delivery acknowledgement replace the invalid JSON-consumption acknowledgement, preserving forced late delivery and all six dataset/run/equity cross-origin assertions without sleeps. The focused rerun passed **both tests in 1.4 minutes** (new bodies 28.7 and 17.7 seconds). It verified all exact reference values, both chart panes/table, restart, identical/conflicting retries, database/source/manual preservation, zero application errors, zero browser external requests and zero Python external attempts. Expected WebSocket-teardown `ECONNRESET` was non-failing. The complete suite remains a separate acceptance check.

An earlier managed-shell offline fixture-probe tool call stalled and was aborted without a result; it made no browser/service launch. Subsequent inspection found no owned probe directory. Process command-line inspection through CIM was unavailable in this environment, so no process was terminated through an unverified PID/name/port. The first focused setup timeout left one owned disposable directory after releasing both ports. Its two regular generated databases were inspected read-only (zero observations, injected metadata only, no run), verified not to alias the protected recording, and removed by exact filename before removing the empty directory; no recursive deletion or manual process termination was used. Owned browser-service cleanup remains checked through child handles and actual port closure. No actual historical screenshot is produced from injected data.

### Complete browser acceptance and review boundary

With the focused correction frozen, the complete command was:

```powershell
npm.cmd --prefix .\frontend run test:connection -- --global-timeout=300000
```

It exited zero with **15 tests passed in 4.3 minutes**. No global-bound increase was needed. All 13 earlier tests remain unchanged and passed alongside the two new historical flows: health and intentional backend outage/recovery, recorded feed and upstream outage/recovery, timeframe/retired-socket rejection, confirmed SMA and saved range configuration, atomic execution, P&L/reset, constructed backtesting, and two-run read-only replay. The two-run replay matched independent close 105/volume 0 and preserved six rows and SHA-256 `824796bdb1735671dc73e27214e514829bc5500ab68627db2a250dc79778382a`. Browser application errors, routine browser external/provider requests and instrumented Python external attempts were zero. Expected intentional-outage HTTP 500/`ECONNREFUSED`, WebSocket teardown `ECONNRESET`, and Node color notices were non-failing.

Final preservation and safety checks passed for exactly 16 changed files, 143 eligible files/136 text files, 39 Markdown files/181 local links and anchors, 58 Python/25 JavaScript syntax checks, 49 protected and 128 other unchanged baseline paths, 30 prior prompt-tree files, 22 foundation prompt/data blobs and all seven PNGs. The 12 source/test/public-prompt hashes are frozen after the browser-harness correction; subsequent changes are documentation only. The exact public prompt substitution, credentials/private-path/runtime/sidecar/generated/dependency/ignored-file scans, installed locks, empty index, unchanged refs, `git diff --check`, read-only original recording and memory-only 60-object schema-v2 signature all passed again. Independent final checks confirmed the same scope and preservation results. Get-NetTCPConnection and netstat found no listeners on ports 8000/5173; direct Node TCP probes returned `ECONNREFUSED` for both. All checkpoint-owned browser-service children completed cleanup, and no historical smoke/probe directory remains. Final local/tracking/actual GitHub feature remains `cc08a015290440e8a9139992b09abddcd85583bf`; main remains `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`. No staging, commit, push, merge, provider retry, protected migration, CI or final Part 4.2 submission work is performed.

The review scope is:

```text
README.md
backend/app/backtest_store.py
backend/app/historical_yahoo.py
backend/tests/historical_fixture.py
backend/tests/historical_reference.py
backend/tests/test_historical_reference.py
backend/tests/test_historical_store.py
backend/tests/test_historical_yahoo.py
docs/design-pipeline.md
docs/verification.md
frontend/checks/backtest-view.test.js
frontend/src/backtestView.js
frontend/src/components/BacktestWorkstation.vue
frontend/tests/historical-backtest.spec.js
handoffs/current.md
prompts/09k-part-4-2-historical-yahoo-backtest.md
```

### Prompt 09K-B - successful saved Yahoo historical evidence

The [09K-B prompt](../prompts/09kb-finalize-historical-evidence.md) authorizes finalizing saved evidence only. No Yahoo, other provider, or external network request is made in this continuation. The original managed-shell DNS failure above remains preliminary history. The first normal-PowerShell 09K-A execution stopped at its closed-port preflight before reservation or provider access (`not_attempted`, top-level/provider counts 0/0); the additional authorization was still unused. The ignored script's corrected bounded probe explicitly inspects faulted tasks and accepts only `ConnectionRefused` as closed while retaining the mandatory listener inventory. The later separately authorized normal-PowerShell run succeeded. No further provider attempt is authorized or needed.

#### Successful retrieval and immutable snapshot

The saved sanitized `frontend/.cache/09ka-historical-evidence/summary.json` reports `outcome=verified`, `retrieval_outcome=accepted`, one top-level yfinance history operation, zero application retries, and **10.958 seconds** provider time within the 30-second overall bound. Four observable Session GET calls returned **three HTTP 200 and one HTTP 404** (finance category 3, Yahoo-support category 1). The summary's four succeeded calls mean four returned HTTP responses, including the 404; they do not mean four HTTP-success statuses. Lower-level redirects/DNS activity are not separately counted. There was no streaming subscription, alternate symbol/range/provider, broker, or model request.

| Snapshot field | Observed saved value |
| --- | --- |
| Source / origin / dataset ID | `yahoo_finance` / `historical_yahoo` / `1` |
| Symbol / interval / adjustment | AAPL / `1d` / unadjusted |
| Requested date range | `2025-01-01` inclusive through `2026-01-01` exclusive |
| Requested normalized UTC bounds | `2025-01-01T05:00:00.000000Z` through exclusive `2026-01-01T05:00:00.000000Z` |
| First / last candle UTC | `2025-01-02T14:30:00.000000Z` / `2025-12-31T14:30:00.000000Z` |
| Actual final session end UTC | `2025-12-31T21:00:00.000000Z` |
| Expected / observed / missing sessions | 250 / 250 / 0 |
| Source / normalized timezone | `America/New_York` / UTC |
| Calendar requested / resolved / version | XNAS / XNYS / 4.13.2 |
| Retrieval / server import UTC | `2026-12-07T06:34:59.691005Z` / `2026-12-07T06:35:04.899023Z` |
| Library | yfinance 1.8.0 |
| Actions / gaps / daily volume | Actions requested; four dividend records; no missing-bar synthesis or forward fill; vendor daily interval shares, null unavailable and verified zero preserved |

Dividend metadata is `0.25` on 2025-02-10 and `0.26` on each of 2025-05-12, 2025-08-11 and 2025-11-10. The simulated account credits none of these dividends and makes no split adjustment to holdings. The request used `auto_adjust=False`, `back_adjust=False`, `actions=True`, `prepost=False`, `repair=False`, `rounding=False`, `keepna=True`, and per-request timeout 10 seconds. The immutable snapshot is static, not live, and may include later vendor corrections; it does not reconstruct point-in-time historical receipt.

| Saved identity | SHA-256 |
| --- | --- |
| Saved sanitized summary | `51c1656ec5699638530137d5011fc372b1b72c90cc8be6ba0ea6a8080380e9f2` |
| Dataset content | `51d7a6405af9ba21de6577ee095680712e07277e5353a1e8004703e92c17fef4` |
| Dataset provenance | `8ce3218495ab3f9b1ac92c7b5fd1acdb081665a0ee48b3f10dfe2d0c109a6fdc` |
| Dataset rows | `1299ddfae6c70b8999784ce9e85af8f9769f4df5793ab94dbc3c7d96bd851161` |
| Evidence database | `82bb13ac528f3e8e8b4ad3231f6ae7f7647abcc89ddc245e2189e1527f2f7a0c` |
| Run request | `9300681643481bc7533de262bae4e94400d14952274fbefaf4731c4116fae508` |
| Run settings | `1f651b967cf3f7a90dc08093f86c4323991a064dc50e276ceebda6f0e4291023` |
| Complete run evidence | `a4682c533f460e56d4ca8d698ae6713c5c66c3d35ff972942db3a03ade609a63` |
| Empty isolated manual ledger | `36dca0996f51381455806fd9cd874fb99f0c168545ef85ffc79895477a80d887` |

#### Exact saved run and independent result

Completed run `1` uses SMA **5/20**, initial cash **10000 USD**, entry size **10 whole shares**, zero fees/slippage, long-only/no borrowing/shorting, and no forced liquidation. The existing server processor fills a prior eligible pending order at a later candle open, marks equity at close, advances confirmed prefix-only SMA, then submits any next order. The saved results have 250 decisions and 250 equity points, 17 crossovers (up 8/down 9), 19 warm-up decisions, 214 no-crossover decisions, actions buy 8/close 8/hold 129/wait 105, 16 orders/16 fills, and zero rejected or final unfilled orders.

| Terminal metric | Exact saved result | Display |
| --- | --- | --- |
| Cash / equity | `9733.0000305175778` (`48665000152587889/5000000000000`) | `9733.00` |
| Shares / average cost | 0 / null; final position flat | `0` / `Unavailable` |
| Realized / total / absolute P&L | `-1334999847412111/5000000000000` | `-267.00` |
| Unrealized P&L | 0 | `0.00` |
| Percentage return | `-1334999847412111/500000000000000` percent | `-2.669999694824222%` (approximately -2.67%) |
| Maximum drawdown | `6820001220703127/101019000244140624` | `6.751206%` |

The independently written standard-library Fraction/SQLite processor was rerun against the actual saved rows read-only and matches all 250 decisions, 250 close-equity points, 16 orders/16 fills, terminal accounting and maximum drawdown exactly. Canonical dataset content/provenance, candle fingerprints, dataset-row, request/settings and complete run-evidence hashes match independently. Normalized saved OHLC/volume facts equal the stored candles; stored provenance matches the normalized snapshot plus the existing importer's request-ID/retrieval-time envelope. A preliminary audit assertion was corrected to include that legitimate envelope, with no application change. The negative result is recorded without a profitability requirement. Returns exclude dividend credits, split-adjusted holdings, fees, slippage, spread, latency, liquidity constraints, taxes and market impact; they are simulated and provide neither financial advice nor evidence of future profitability.

The saved normal-PowerShell restart evidence reports a fresh service process, identical dataset retry and identical run retry returning the same identities, with the evidence database SHA-256 unchanged before/after at `82bb13ac528f3e8e8b4ad3231f6ae7f7647abcc89ddc245e2189e1527f2f7a0c`. The explicit ignored evidence database is schema 2, integrity `ok`, zero foreign-key violations and zero sidecars, with one dataset/250 candles, one run/250 decisions/250 equity points/16 orders/16 fills. Observations, configurations and every manual-account/position/order/fill/P&L table are empty. This evidence is separate from the injected 50-session fixture (equity 9760, P&L -240) and the constructed eleven-candle 09J case (equity 948, P&L -52).

The protected Part 4.1 original was checked read-only/immutable with `query_only=1`: schema 1, 226 observations, integrity `ok`, zero FK violations/sidecars and unchanged before/after SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. Neither this original nor the accepted evidence database is migrated or rewritten in 09K-B. Runtime databases/provider cache remain ignored and untracked; raw provider content is not copied into public evidence.

#### Saved historical browser display and final checks

The focused actual saved-historical display **passed in installed Chrome in 24.762 seconds**. It used the production ASGI application reading the explicit saved database read-only and actual static production-built Vue assets over Playwright-routed local transport. These were actual saved server responses, not reconstructed data or browser-side strategy/accounting results. This focused routed display is distinct from a direct Chrome HTTP-navigation pass; the separate direct-service preliminary outcomes below remain recorded honestly.

The UI selected saved dataset 1/run 1 without an import, new run, retry or write. It verified **Yahoo Finance historical snapshot**, **Static snapshot — not live**, **Historical backtest — simulated**, AAPL/1d, unadjusted prices, requested/actual bounds/count/timezones, retrieval/library/content/provenance evidence, four uncredited dividends, SMA 5/20, initial USD 10000, entry size 10, the 16-order/16-fill result, final equity `9733.00`, P&L `-267.00`, return `-2.669999694824222%`, maximum drawdown `6.751206%`, flat state, and explicit non-advice/future-profitability limitations. The injected-fixture label was absent. All visible cells for **250 equity points, 250 decisions, 16 orders and 16 fills** matched saved server GET results exactly. The canvas rendered, and source inspection confirms its equity/drawdown coordinates consume server-returned fields; Vue renders those values without strategy/accounting calculations. Browser application errors, browser external requests and writes were **0**; instrumented Python external attempts, HTTP writes and SQLite file-write attempts were **0**, with provider disabled and one disposable in-memory schema validation.

The [actual saved-Yahoo screenshot](evidence/09k-historical-yahoo-backtest.png) is **1440 × 2336**, **226,629 bytes**, SHA-256 `374cbee8582d578b80383bd232c343c676e29e7ca09ded7ac0362776a6b1604e`. Visual inspection confirmed readable continuous actual UI, correct static/historical/simulation labels, provenance, curves/settings and the negative result, with no private path, credential, cookie, raw provider payload or sensitive metadata. The image was captured from the application without editing, reconstruction or compositing; prior evidence PNGs are unchanged.

The preliminary direct-service saved-browser launcher was first blocked by Windows script execution policy before its workflow ran. A rerun used a process-only execution-policy override, with no machine-policy change. That attempt ended at bounded local HTTP readiness after **27.864 seconds**, so it establishes no browser pass. The ignored read-only guard had also rejected the disposable `sqlite3.connect(':memory:')` used to compare the approved schema signature, causing the saved store to report unavailable. Only the ignored wrapper was corrected to allow that exact in-memory validation; evidence/protected file connections remain read-only. A factory smoke check then enabled saved run 1 at equity `9733.00`, with one memory-schema validation, provider disabled, unchanged database hashes, and zero external, HTTP-write, or SQLite-file-write attempts. No application/test behavior changed.

The second direct-service attempt reached healthy backend/Vite readiness and read the saved server results through Node HTTP, but installed Chrome timed out during its 15-second navigation to the local frontend before dataset/run selection. The attempt ended after **76.323 seconds**, with zero application errors, external requests or write attempts, and is not a focused browser pass. Both attempts verified owned-process cleanup and initial/final TCP `ConnectionRefused` on ports 8000/5173, with both database hashes unchanged. The Windows listener-inventory API returned `AccessDenied`, so an unrestricted listener-inventory pass is not claimed. No provider operation was attempted. The successful production-ASGI/static-Vue routed Chrome check above supplies the focused saved-result evidence without claiming complete direct HTTP browser acceptance.

The successful owned ASGI/browser runner completed in **52.575 seconds** and verified job/process cleanup. Its Python bridge exited zero and closed, all owned browser children were stopped, and final direct TCP checks returned `ConnectionRefused` for ports 8000 and 5173. The .NET listener-inventory API remained blocked with `AccessDenied`; a separate CIM positive-control inventory check was also unavailable and could not observe its own listener. That control stopped only its owned listener and closed its job, followed by another successful direct TCP refusal check on both ports. No unrestricted OS listener-inventory pass is claimed. Evidence database SHA-256 after display remains `82bb13ac528f3e8e8b4ad3231f6ae7f7647abcc89ddc245e2189e1527f2f7a0c`; protected original remains `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. The ignored evidence database stays untracked. Zero additional provider operations occurred.

Fresh non-browser checks passed: **101 frontend checks** (2.105 seconds), `pip check` with no broken requirements, syntax for **58 Python/25 JavaScript files**, zero-warning ESLint, and the **33-module production build** (14.40 seconds). No Python bytecode was generated. Initial verification command launches briefly returned an exec-server transport-disconnection error; successful bounded reruns produced these observed results. The independent saved-data audit used `mode=ro`, `immutable=1`, `query_only=1` and an audit guard, recording zero socket attempts. Saved restart/idempotency claims are validated from existing accepted evidence rather than rerunning a write operation.

The preceding complete offline acceptance remains **301 backend tests in 141.877 seconds**, **101 frontend checks**, and **15 Playwright tests in 4.3 minutes** under the existing 300-second global bound. No application/test behavior is changed for this evidence-only continuation, so that full suite is not rerun unnecessarily. Existing two market/replay WebSocket contracts and 26 HTTP operations remain unchanged. The prior zero-vulnerability production-only audit is retained as historical evidence; no fresh network audit is attempted and its managed-shell DNS limitation remains accurate. This checkpoint stops for review before staging, commit, push, merge, CI, Part 4.2 final report/video, or Canvas work.

The final offline audit passed for the exact **18-file review scope**: 145 eligible files, 137 text files, 40 Markdown files and 194 local links/anchors; 139 of the 143 previously reviewed raw-file/Git-blob pins preserved, with only the four approved documents allowed to change; 49 protected paths including 30 prior prompt-tree files, 128 unrelated baseline paths, 22 instructor/foundation blobs and all 12 frozen 09K source/test/public-prompt identities preserved. All eight PNGs passed signature, CRC, dimensions, final-chunk/trailing-byte and metadata checks; the new image contains no text or EXIF metadata. Credential, private-path, runtime/sidecar, generated-output, dependency-directory, ignored-file and candidate-content scans passed. Installed locks still match 40 Python pins, eight direct frontend pins and 133 applicable npm packages. The 60-object disposable schema-v2 signature, 26 HTTP operations/two WebSockets, 58 Python/25 JavaScript syntax files, read-only database evidence, empty index, unchanged local/tracking feature/main refs and `git diff --check` passed. No actual remote ref was queried in this network-free continuation.

Three preliminary final-audit helper refusals were Windows compatibility checks, not application failures: Python's subprocess audit event supplied a native command-line string, the standard-library OS-version lookup used the fixed trusted `System32/cmd.exe /c ver` command, and filesystem-relative paths used backslashes while Git returned forward slashes. Only the ignored checker was corrected to parse native arguments, permit that exact local version command and compare canonical path separators. All security/preservation assertions remained enabled, and the complete corrected audit passed. The earlier documentation-write transport disconnection did not change source or recorded data.

## Prompt 09L - deterministic Windows CI and clean checkout

Current acceptance: the student executed the reviewed normal-PowerShell Startup, Browser and Strict gates successfully. Browser passed all fifteen tests in 163.054 seconds; Strict passed, including fifteen browser tests in 153.440 seconds. The [final three-gate record](#final-normal-powershell-three-gate-acceptance) supersedes the pending local instructions in the chronological history below. Earlier failures remain failures; no completed suite is relabeled. Hosted runs through [#7](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48365799291) remain recorded failures. [Run #8](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48378968522) tested the selected-checkout runtime correction and is the first run whose application and isolated clean-checkout jobs both passed with cleanup. The documentation-triggered workflow on the final feature HEAD is still required; see the [run-8 evidence](#eighth-hosted-actions-run-and-first-complete-hosted-pass).

Previous review stop, preserved as history and superseded by the final three-gate acceptance: the later student-observed fresh Startup result justifies a 15-second shared test-backend readiness allowance, without changing application behavior, functional assertions, dependency locks, individual Playwright deadlines or the 300-second global bound. Focused helper/verifier/artifact/controller checks passed and corrected existing-source startup passed three launch types. The subsequent complete source browser regression failed: five passed, one failed, one timed out, one interrupted and seven pending at 300.985 seconds (native 306.422). Corrected fresh Startup stopped at managed isolated cloning before installation/backend launch; fresh Browser and Strict were not run. The current required normal-PowerShell gates are Startup, Browser 15/15, then Strict once. Earlier successes and failures remain historical evidence; no new full clean-checkout or hosted pass is claimed. See the [latest correction and results](#clean-checkout-measured-readiness-and-approved-15-second-correction).

The latest `Pasted text(20261208-000527).txt` was read completely: 356 lines and 13,169 UTF-8 bytes. The [public prompt](../prompts/09l-part-4-2-ci-clean-checkout.md) replaces only the private absolute project path with a repository-root reference; the verbatim original stays ignored. Mandatory reading covered all required governance/design/report records and Part 4.2 prompts, including every character of this verification history and the handoff, before editing.

### Published baseline and preflight

The read-only preflight confirmed feature HEAD, tracking ref and actual GitHub ref at `437e1c846ffce505bf63eeb7e21849edc1552fdc`, the published 09K implementation/evidence commit. Local, tracking and actual remote main remain `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`. Origin is the approved public repository, and the worktree/index were clean before the 09L prompt record and implementation edits. Earlier 09K/09K-B paragraphs recording pre-publication `cc08...` remain historical and do not describe this new gate.

CPython 3.14.7, Node.js 24.20.0 and npm 11.19.0 were observed. All 40 Python lock pins, eight direct frontend pins and 133 applicable npm entries matched; dependency declarations and locks are unchanged. Fresh TCP probes returned `ConnectionRefused` on 8000/5173. Windows listener enumeration remained denied and is recorded as unavailable, not a passed inventory check. No service or provider was started for the gate.

The protected recording was opened read-only: schema 1, 226 observations, integrity `ok`, zero FK violations and no sidecars, unchanged SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. It remains ignored/untracked and is not a CI input. The ignored actual historical evidence database remains separate at SHA-256 `82bb13ac528f3e8e8b4ad3231f6ae7f7647abcc89ddc245e2189e1527f2f7a0c`; CI uses constructed and injected fixtures, never that private snapshot or a new Yahoo request.

### Implemented verification contract

The [workflow](../.github/workflows/windows-checks.yml), tracked PowerShell runners and offline guard/sanitizer implement the contracts in the [design](design-pipeline.md#prompt-09l-deterministic-windows-ci-and-clean-checkout) and [README](../README.md#deterministic-windows-ci-and-clean-checkouts). The README records every official action's reviewed release and full commit SHA. Branch-push/PR/manual triggers, `contents: read`, per-ref supersession cancellation, 20/30-minute Windows job limits, exact runtime/lock checks, installed Chrome, 300-second complete browser bound and all individual test deadlines remain explicit.

Only installation and the current production npm audit use official package registries. Application checks afterward use `LMWS_TEST_OFFLINE=1`, Python/Node child-propagating guards and browser HTTP/WebSocket restrictions. Controlled negative tests must show actual blocking of an external destination before access; a reported offline flag alone is not a pass. There is no production behavior change, dependency update, provider request or real-order feature.

### Observed 09L results

| Required check | Observed at the recorded stage |
| --- | --- |
| Preflight refs, clean state, locked versions and protected original | Passed as recorded above; listener inventory unavailable separately |
| Workflow/PowerShell parsing and static preservation/safety checks | Current final checks passed PowerShell 5.1/7 parsing plus preservation/safety across 172 files, 51 protected files, eight evidence images, 41 Markdown files and 243 links/anchors. Syntax passed for 67 Python and 35 JavaScript files; dependency locks matched |
| Focused Python/Node/browser offline guard tests, including children | Previously passed: 12 Python guard plus three fixture tests in 8.208 seconds, affected 12-test rerun in 30.714 seconds, all 11 original Node checks in 16.972 seconds and direct ESM Playwright integration. Cycle 1 then passed all 14 guard plus 23 helper checks together: 37 tests in 1.775 seconds |
| Failure-artifact sanitizer tests | Current diagnostic follow-up passed **24 artifact checks in 3.484 seconds** plus actual constructed Node-to-Python report validation. Earlier 19 checker/sanitizer and actual-summary results remain history |
| Clean-checkout verifier focused failure/success cases | The current selected-runtime correction passes **97/97 native Windows PowerShell checks**, including all prior sibling checkout/scratch topology contracts plus exact selected-checkout interpreter validation. The run-7 topology correction's 96/96 result and prior 55/71/87/89-case stages remain historical |
| Complete backend suite and `pip check` | Final current-project discovery passed **336 tests in 74.513 seconds**, owned step 79.042 seconds; current `pip check` passed. Earlier 335/40-case results remain history. This uses the existing working-tree environment, not fresh-checkout dependency acceptance |
| Complete frontend focused checks, syntax, zero-warning ESLint and build | Browser-diagnostic follow-up passed **all 134 frontend checks in 1707.0513 ms** (owned 1.97 seconds), zero-warning ESLint (8.235 seconds) and production build (3.135 seconds). Earlier 120-check/33-module results remain historical; final source syntax and preservation checks follow the documentation freeze |
| Complete installed-Chrome suite under 300 seconds | Final corrected run passed **all 15 tests in 3.7 minutes**, exit 0; owned step 224.501 seconds within the original 300-second global/native 330-second bounds. Initial one-pass/five-fail/nine-not-run and focused failures remain historical, superseded only for current working-tree browser acceptance |
| Current official-registry production npm audit | The later normal-PowerShell strict run passed this step: exit 0 in 2.882 seconds. The retained summary contains no numeric vulnerability count, so no fresh zero count is invented. Earlier managed DNS failures remain historical |
| Actual isolated checkout verification | Run #8's hosted isolated job passed independent/no-hardlink checkout, fresh Python/npm locks, deterministic and persistence checks, the PowerShell verifier, lint/build, **15/15 Chrome cases** and final owned cleanup. The preceding provisional candidate `47aa59f...` remains local history |
| Owned-process, database/sidecar, temporary checkout/output and port cleanup | Explicit cleanup removed six verified fixture directories/nine database files, all owned control/clone trees, and eight hash-pinned build/test-output files through resolved-subpath/no-reparse checks. Independent backend inventory contains only the unchanged protected original, no fixture DB/sidecar. Owned closure/TCP refusal passed on both ports; native TCP netstat succeeded with zero 8000/5173 listening rows. .NET inventory remains unavailable; the cleanup-only flag is not used alone |
| Real GitHub-hosted workflow | Runs [#1](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48088972173) through [#7](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48365799291) are retained failed history. [Run #8](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48378968522) is the first complete pass of both required jobs. The documentation-triggered final-HEAD run remains required |

The preceding accepted implementation results remain 301 backend tests in 141.877 seconds, 101 frontend checks and 15 Playwright tests in 4.3 minutes. Those are historical 09K results; fresh 09L results are listed separately above. The earlier normal-PowerShell zero-vulnerability audit and the current managed registry-DNS limitation remain accurately distinguished. Unobserved local/hosted results are never recorded as passing.

### Saved-draft continuation and preliminary checks

The reconnected workspace retained the reviewed 09L drafts, feature/main SHAs and empty index. The complete current instructions, README, design, verification history, handoff, prompt and diff were reread before continuing. No draft was discarded, implementation restarted, dependency changed or provider contacted.

The two known defects were confined to the new checker/workflow: the private-path scanner matched source regexes and relative paths as if they were machine-private paths, and the clean-checkout workflow omitted the mandatory `-SourceRepository` argument. The scanner now recognizes actual drive/UNC/user-home/file-URI paths while retaining refusal tests; its negative file-URI fixture constructs the same value without embedding a private-path-shaped literal in candidate source. The workflow now passes the current checkout explicitly. Focused policy checks and the full checker passed afterward.

An additional sanitizer negative test showed that free-form string fields could carry compact constructed JSON despite the filename/schema allowlist. Field-specific identifier/status/runtime/commit validation corrected that test-only artifact boundary. The initial targeted rejection failure is superseded by 19 passing checker/sanitizer checks and two validated actual summaries; raw provider-like content remains forbidden.

The initial Node boundary run reached 10/11, and an isolated installed-Playwright import also reached the existing 15-second child bound without an assertion result. An unguarded cold import likewise timed out. The final warmed run passed all 11 checks with the same limits; its Playwright case completed in 8.171 seconds. No timeout was increased and no boundary assertion was removed. A first separate-process fixture seed reached its 60-second bound before restart inspection; its verified owned directory was removed. The bounded retry passed separate native seed/restart processes, preserving saved configuration/account state, schema-2 integrity/FKs, source/database hashes and zero external attempts. Its independent constructed result remained equity `948.00`, P&L `-52.00`, four open shares and one unfilled order. These generated-fixture results do not substitute for an actual clean checkout.

Preliminary concurrent backend/frontend stage attempts ended with `cleanup_unconfirmed`; that diagnostic initially masked the earlier native-step failure, so no underlying product cause or pass is invented. The runner now records failed native steps, preserves the original failure code with a separate cleanup warning, and clears stale preflight cleanup evidence. Three focused regressions bring the verifier total to 15 passing checks. The later serial backend and frontend stages passed, with owned process closure, TCP refusal and generated-runtime cleanup confirmed. Non-failing pandas deprecation/asyncio slow-task diagnostics remained in ignored raw logs and are not artifact inputs.

Two transport-mode clone attempts using `--no-local --no-hardlinks` failed before checkout; a third local-filesystem attempt using `--local --no-hardlinks` also failed. The captured Windows Git/MSYS diagnostic reported access restriction `0xC0000022`. Each attempt removed only its verified owned disposable directory. The final verifier uses the local no-hardlink form and rejects shared object alternates/common directories, but neither locked installation in an actual isolated checkout nor a tested 09L committed tree is established by these failed attempts. No machine-wide permission/policy change was made.

The current production audit used this bounded command, with zero registry retries. It returned exit 1/DNS `ENOTFOUND`, not a vulnerability assessment:

```powershell
npm.cmd --prefix .\frontend audit --omit=dev --json --registry=https://registry.npmjs.org --fetch-retries=0 --fetch-timeout=10000 --cache .\frontend\.cache\npm-audit-09l
```

### Fresh complete browser failure

The full installed-Chrome run under the offline boundary reported **one passed, five failed and nine did not run in 5.0 minutes**. The existing 300-second global deadline and teardown deadline were reached; the owned wrapper exited 1 after 313.77 seconds. This run is not passing evidence and does not supersede the earlier normal-PowerShell 09K acceptance with a new success.

The observed failures were: the constructed-backtest fixture's Python `execFileSync` reached `ETIMEDOUT`; retired-backtest setup received `ECONNREFUSED` throughout its existing 15-second readiness allowance; health and recorded-feed setup likewise received `ECONNREFUSED` during their ten-second readiness allowances; and the injected-historical case reached its 45-second limit, followed by an undefined child reference in the readiness loop during teardown. These are observed setup/timing/teardown failures. Their underlying cause is not fully established, so they are not all attributed to an environmental restriction. No functional assertion, individual timeout, cancellation rule or provider guard was weakened. This incomplete run does not establish an unexpected-application-console-error-free result.

After the owned browser job exited, fresh TCP probes confirmed `ConnectionRefused` on both 8000 and 5173. Listener inventory remained unavailable. Both proven owned leftover fixture directories were subsequently removed after resolved-path, no-reparse and exact-filename checks; pre-existing fixture storage was preserved. These observations establish post-failure owned cleanup, not browser acceptance. Complete browser acceptance still requires a successful bounded run; actual clean-checkout execution and current registry audit also remain unverified. Final port/database probes must follow any further diagnostic run.

### Focused health retry and workspace interruption

The subsequent focused health/outage/recovery browser retry failed **one test**. It retained the existing 45-second individual deadline and used a bounded 60-second global allowance for that single case; its owned wrapper completed in **59.111 seconds**. Review of the saved diagnostic confirmed ten seconds of backend-readiness `ECONNREFUSED`. This is another failed readiness result, not health/outage/recovery or complete-suite acceptance. The owned process closed, and fresh TCP probes returned `ConnectionRefused` on both 8000 and 5173. Listener inventory remained unavailable.

The two known current-checkpoint leftover fixture directories, `backend/tmpsdaroyb1` and `backend/backtest-smoke-historical-axigJm`, were removed through the separately completed native PowerShell cleanup. Its exit-zero result confirmed each exact directory absent after resolved-path, no-reparse and exact-filename checks. The five older smoke-database paths were preserved. This cleanup did not target either saved evidence database and does not substitute for final post-diagnostic preservation and generated-output checks.

The workspace then rejected process creation and the final documentation patch with `invalid_sandbox_permission_path`: the Windows sandbox had received a non-Windows workspace entry. That interrupted the final scans before execution and prevented the focused-failure note from being saved at that time. The current continuation recovered the Windows workspace and reread the complete saved records and diff. Its read-only gate confirmed the same feature/main SHAs, empty index and exact 24-file saved scope, with no unexpected or partially written files. All 141 unrelated starting tracked files, 32 prior prompt/data files and eight evidence PNGs were preserved. Read-only original SQLite again matched schema 1, 226 observations, integrity `ok`, zero FK violations/sidecars and its documented SHA-256; the separate historical evidence hash also matched. These are resumed-gate results, not a successful 15-test run or genuine clean-checkout result.

The continuation preserves the saved passing results and uses at most five in-scope source-code correction cycles. Each actual correction and affected focused result is recorded separately; workspace recovery alone supplies no application-test pass. No functional assertion, individual deadline, offline guard, dependency or protected database was changed to bypass the earlier failures.

### Source correction cycle 1 of 5

Review of installed Playwright established that a function URL matcher becomes a catch-all routing pattern. The original browser guard therefore round-tripped ordinary local requests through the test worker even when its URL check allowed them. The guard now uses a serializable regular expression that leaves only the canonical project loopback authorities on ports 8000/5173 outside interception. Other HTTP(S)/WebSocket candidates still reach the URL parser: noncanonical loopback is considered by its real authority, deceptive user-info does not disguise an external hostname, and external or malformed candidates fail closed. This removes unnecessary local routing work without changing offline enforcement.

The readiness loop also had a real ownership race: teardown could clear its shared child while an awaited health probe was outstanding. Startup now retains its exact child and generation across probes and rejects retired startup, including a late healthy response. It refuses a second start while an earlier process remains owned. Simultaneous stop callers share the same termination/port-confirmation promise, including the same real failure, rather than racing separate cleanup operations. The direct Uvicorn command, exact HTTP 200/body readiness requirement, ten-second default readiness, individual test deadlines, and bounded owned-only termination checks remain unchanged.

This cycle changes only `scripts/offline/browser.cjs`, `frontend/checks/offline-network.test.js`, `frontend/tests/backend-service.js`, and `frontend/checks/backend-service.test.js`. The latter two are the intentionally added existing-file changes after the 24-file saved gate; expected total scope is now 26 files. The other 139 starting tracked paths remain outside the intended changes and are subject to the final preservation audit. No application calculation, data schema, dependency or recorded evidence is changed.

The actual helper/guard focus passed **37 tests in 1.775 seconds**: 23 process-helper cases and 14 offline-boundary cases, including retired readiness, shared cleanup success/failure and loopback/external authority checks. Syntax and `git diff --check` passed. The unchanged actual health/outage/recovery browser case then passed **one test in 23.2 seconds**, with an owned wrapper duration of **26.821 seconds**. Its 45-second individual deadline, ten-second readiness and 60-second single-case global bound were retained. Owned closure, TCP refusal on both project ports and runtime preservation were confirmed; listener inventory remained unavailable. This focused pass supersedes the earlier failed health focus only, not the failed complete-suite result. Historical restart and complete-suite acceptance are still separate pending checks.

Separate native Node/Python child-to-parent HTTP controls returned 200. An unprofiled Uvicorn control reached its first health response in 4.685 seconds, within the existing ten-second allowance. The instrumented `-X importtime` run took about 24.5 seconds and must not be treated as an unavoidable startup requirement; guard checking accounted for about 0.6% of its import time. These observations did not justify changing the Python guard, application imports or test bounds.

An independent bundle-based clone control also reached the exact published base with a clean checkout, no ignored inputs and no hard links, while leaving the source index unchanged. Its temporary bridge was unavailable between subsequent host executions. This establishes that specific clone control only; the complete locked-install/verifier workflow, all checkout acceptance cases and its final cleanup still require direct observed results. No cycle-2 source change or successful complete clean checkout is inferred from the control.

### Source correction cycle 2 of 5

Cycle 2 changes only the existing 09L drafts `scripts/ci-common.ps1`, `scripts/owned-process.cs`, `scripts/verify-clean-checkout.ps1`, `scripts/tests/verifier-tests.ps1`, and `.github/workflows/windows-checks.yml`. The verifier now requires complete source history, creates and verifies a committed-object bundle, checks its exact HEAD, and clones it without hard links. Independent-storage, object-link-count and full `git fsck` checks follow. Shallow input is explicitly refused rather than producing an incomplete bundle. The GitHub job has a separate approved-workspace-only full-history preparation step using an exact-commit fetch with no tags, no submodules and an empty refmap; normal verifier invocation does not silently fetch or modify a shallow source. Cleanup retains the original failure and nulls unconfirmed evidence if removal or final port checks also fail.

The first new-test run failed because a regression's `finally` block still used a mocked remover. Correcting that test source is counted separately below, rather than being folded into this cycle. No actual locked-install clean-checkout acceptance is inferred from the bundle implementation.

### Source correction cycle 3 of 5

Cycle 3 corrects the teardown restoration in the new PowerShell regression after that failed run: restore the real removal function before final cleanup and use the retained owned-directory identity. This is a test-source correction and consumes a separate cycle. It does not remove an assertion or convert a cleanup failure into a pass.

After this correction, all **30 native Windows PowerShell 5.1 verifier tests passed**, with an owned wrapper duration of **11.308 seconds**. The prior 15 checks remain. This focused result does not establish that locked dependencies or all application/browser acceptance checks have completed in a genuine disposable checkout; those remain pending.

### Source correction cycle 4 of 5

Cycle 4 changes exactly four callback declarations across the existing `frontend/tests/backtest.spec.js` and `frontend/tests/historical-backtest.spec.js`: each lists its backend fixture before page/context/request. This follows the installed runner's argument-dependency setup order. Test bodies, fixture/body/global bounds, expected calculations, restart, stale-result, database/hash and zero-provider assertions are unchanged. These two intentionally added existing-file changes brought the working scope to **28 files** at this point; final preservation checks remain separate. Earlier private log filenames labeled this fixture-order workstream `cycle3`; those labels are retained as history, not used as the global source-correction counter.

The earlier cycle-1 historical restart focus reached its 90-second global bound and reported **one not run**, despite logs reaching local HTTP operations including the network-counter endpoint. That is partial execution, not a passing test. After the fixture-order correction, the historical focus **failed one test**; its owned wrapper took **56.079 seconds**. Python fixture creation through `execFileSync` reached the existing **15-second** bound before substantive test-body assertions (reported body time 33 ms). Owned closure, TCP refusal on 8000/5173 and runtime preservation were confirmed; listener inventory remained unavailable.

A subsequent phase probe reproduced the 15-second fixture-create timeout after Chrome launched. It observed context closure in 217 ms and Vite HTTP closure in 41 ms, so it does not establish a Vite teardown hang. This led to the separately authorized fifth correction below, without changing a deadline or the recorded failed result.

### Source correction cycle 5 of 5 and source freeze

The fifth source correction is confined to `backend/tests/historical_fixture.py` and `backend/tests/test_historical_reference.py`. `BacktestStore` is imported inside `create_fixture` instead of eagerly at module import. Creation still calls the same store and normalization/calculation functions; the move directly avoids unnecessary calculation/server dependencies in inspect-only fixture processes and does not itself prove faster creation. A fresh-process regression refuses those heavy imports, compares the complete inspection evidence with the normal result, and requires both generated database files to remain byte-identical. The focused historical rerun passed **40 tests in 5.663 seconds**, with an owned wrapper duration of **8.363 seconds**. This includes the new inspection regression; it is not a historical browser or complete 336-test pass.

This consumes the fifth and final source-code correction cycle. Source is frozen: no further seed/server changes are authorized in this AutoLoop. Remaining work is bounded verification, owned cleanup, preservation/safety checks and accurate documentation. The saved scope is **30 files**, including the two test-only paths above. The final current-environment 336-backend/120-frontend/15-browser results below subsequently passed; full locked-install clean-checkout acceptance did not.

The software-registry diagnostic queried DNS only for `pypi.org`, `files.pythonhosted.org` and `registry.npmjs.org`; each returned Windows error 11001. It is not a new npm vulnerability assessment, provider request or installation result. Separate offline inspection rehashed all 133 exact-lock npm tarballs with SHA-512, totaling 19,377,379 bytes, without copying/installing them or making a network request. The Python cache held 17 compatible artifacts for the 40 pins, with 23 missing. The later installation attempts below are separate evidence; cached integrity alone does not establish a complete clean installation.

### Final matrix invocation preliminary

A preliminary nested owned-PowerShell backend-stage invocation exited 1 after **10.42 seconds**, before any checks, with `CommandNotFoundException` and safe category `verification_failed`. **No backend tests ran in that attempt.** A separate Windows PowerShell 5.1 diagnostic passed Git, port, runtime, Node and `Require-CiRuntime` checks; those controls do not establish the failed invocation's exact underlying cause. The ordinary native PowerShell 5.1 `-File` invocation of the same runner then passed, retaining its inner owned commands, offline guards and deadlines. The earlier failure is invocation/configuration history, not a backend test count, application failure or sixth source correction.

The actual final backend stage exited 0: **336 unittests passed in 74.513 seconds** (owned test step 79.042), all **30 PowerShell verifier checks passed** (7.117), and syntax passed (3.79). Its default synthetic/health/history/missing-replay check passed in **4.175 seconds**, with no missing-database creation, provider creation or external attempt. Separate generated-database seed/restart processes passed in **5.866/5.144 seconds**, retaining saved configuration 1, account cash 1000, schema 2/integrity `ok`/FK 0, unchanged read-only/source evidence, and independent constructed equity `948`/P&L `-52`/four open shares/one unfilled order, with external attempts zero. These are current working-tree/existing-environment results, not clean-clone acceptance. Owned closure, TCP refusal on both project ports and runtime preservation passed; listener inventory remained unavailable.

The following final frontend stage exited 0: **120 of 120 checks passed in 2718.9145 ms** (owned step 2.911 seconds), syntax passed in **5.979 seconds**, `--max-warnings 0` ESLint passed in **9.204 seconds**, and production build passed with **33 modules** (owned step 4.123 seconds; Vite 1.52 seconds). The generated bundle was 367.09 kB/gzip 118.93 kB. Owned closure, TCP refusal and runtime preservation passed; listener inventory remained unavailable.

The final complete installed-Chrome run then exited 0 with **15 tests passed in 3.7 minutes**. The owned step took **224.501 seconds**, within the unchanged 300-second whole-suite and 330-second native wrapper bounds. Existing functional assertions, individual deadlines, both complete replay runs, database/order/hash comparisons and strict application-error/external/provider assertions all passed under the offline guard. Expected intentional-outage `ECONNREFUSED` and WebSocket-teardown `ECONNRESET` remained non-failing. This is scoped application-test evidence, not an operating-system or Chrome-internal global network audit. It supersedes the earlier failed full run for the current corrected working tree without erasing that history.

After this browser run the owned job closed, both 8000 and 5173 refused TCP, and runtime preservation passed. Independent backend runtime inventory found only the protected `backend/data/observations.sqlite3` at its documented original hash, with no fixture database or sidecar left. Exact resolved-subpath/no-reparse cleanup removed eight hash-pinned generated build/test-output files while preserving all eight evidence PNGs. The final native all-protocol `netstat -ano` succeeded with zero 8000/5173 listening rows; .NET inventory remained unavailable. The final guarded sanitizer prepared two allowlisted actual summary JSON files successfully; no artifact was uploaded. These are independent cleanup/content observations, not reliance on the cleanup-only flag. Post-documentation verification passed against all 165 candidate files: 51 protected files, eight PNGs, 41 Markdown files and 216 local links/anchors; all 40 Python, eight direct Node and 133 applicable Node lock entries matched, and syntax passed for 67 Python and 28 JavaScript files. The final exact scope remains 30 files (ten modified, twenty new), with an empty index, 135 unrelated starting files and all prior instructor/prompt/data/evidence hashes preserved. Both saved database read-only integrity/hash checks passed; no disposable SQLite/sidecar, build directory or browser test output remained. Final all-protocol netstat and TCP refusal confirmed both project ports closed. Git diff checking passed with four non-failing LF-to-CRLF notices. No provider access, protected migration or Git publication occurred.

The current preservation control confirmed **135 starting tracked paths outside the intended changes**, **32 prior prompt/data files**, and **eight evidence PNGs** unchanged. Feature and main refs remained at the documented starting SHAs with an empty index. Read-only protected evidence retained schema 1/226 observations/integrity `ok`/FK 0/no sidecars and SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. The separate historical database retained schema 2, one 250-candle dataset, one run with 250 decisions/equity points and 16 orders/fills, empty manual ledgers, and SHA-256 `82bb13ac528f3e8e8b4ad3231f6ae7f7647abcc89ddc245e2189e1527f2f7a0c`. These preserved private databases remain ignored/untracked and are not clean-checkout inputs.

### Actual disposable checkout and locked-install attempts

The first strict clean-verification controller stopped during clean-base cloning with `Filename too long` in the managed host's deep temporary path. A second attempt used process-local Git long-path handling and reached an independent clean base with full Git integrity and preservation checks, but the inner verifier returned `isolated_clone_failed`. Both verified owned roots were removed, with source index/runtime, protected evidence and TCP refusal preserved. A separate proposed workspace-location configuration was unavailable and stopped before running the controller; it is not another clean-verification run.

A later verification-only process selected an explicit approved shorter temporary root and process-local `core.longpaths`; no machine or persistent Git setting changed. It produced a genuine independent exact-base checkout without hard links: the isolated checkout step passed in **1.167 seconds**, clean-base full Git/preservation checks in **9.216 seconds**, and fresh venv creation in **12.463 seconds**. Strict `install_python_lock` then **failed with exit 1 in 2.017 seconds**, recorded as `check_failed_install_python_lock`, not `registry_dns_unavailable`. The raw pip log was inside the subsequently removed owned clone, so the exact pip cause is not retained and is not attributed to DNS. The independently observed DNS failures above do not establish that missing cause. Later application acceptance checks were not reached.

A separate clean-base Node control passed against committed **`437e1c846ffce505bf63eeb7e21849edc1552fdc`**, using the reviewed external controller and verified official cached package archives. It freshly installed with `npm ci --offline --ignore-scripts` in **6.253 seconds**, matched all **133 applicable locked packages/eight direct pins**, and passed that base commit's **101 frontend checks in 0.614 seconds**, JavaScript syntax in **2.748 seconds**, zero-warning lint in **4.796 seconds**, and production build in **3.244 seconds**. This is a fresh locked npm installation from verified archives and committed-base frontend evidence. It is not the current 120-check result, a fresh Python installation, a new vulnerability audit, or full current-09L clean-checkout acceptance. No existing node_modules/environment was copied into the clone.

The completed controls removed all their verified owned disposable trees. Source index/runtime and the original recording/historical saved database remained preserved; final TCP probes refused connections on both 8000 and 5173. Listener inventory remained unavailable. A separate current-project `pip check` passed; that does not make the failed fresh Python installation pass.

### Independent cleanup proof and remaining frozen limitation

The explicit filesystem cleanup verified removal of **six exact leftover fixture directories containing nine database files**, preserving both saved evidence databases. The completed matrix was followed by independent inventory showing no fixture database/sidecar, exact removal of generated build/test output, owned closure and TCP refusal. This is independent filesystem/process evidence, not an interpretation of a summary flag.

The frozen runner has a remaining limitation: a cleanup-only invocation snapshots a fresh runtime baseline. A fixture file already present at that invocation's start can remain while `runtime_files_removed` reports true, because the comparison observes no new file relative to that fresh baseline. The preceding failed verification remains failed; this does not create an unconditional passing suite. Nevertheless the flag alone does not prove all disposable files are gone. Independent final filesystem inventory and explicit verified ownership-safe deletion are required. No sixth source correction is made to hide or revise this limitation.

The clean-checkout verifier requires a clean exact full-history source commit and creates an isolated no-hardlink checkout outside it. A pre-publication test of clean base `437e1c...` through an external new controller identifies both facts and is not verification of a future 09L committed tree. Failure artifacts permit only sanitized fixed-schema summary JSON with three-day retention; raw logs/screenshots/traces, environments, private paths, provider caches and SQLite are not upload inputs. Cleanup acts only on owned process trees and verified disposable paths, records unavailable inventory separately, and fails when owned exit or TCP closure cannot be confirmed.

The preceding review stopped under **condition B** after all five source-code correction cycles: current existing-environment 336/120/15 and 30-verifier acceptance passed, but strict fresh Python installation/full clean-checkout acceptance did not. The qualified cached-archive Node/base-101 control is not substituted for that missing result. The cleanup-only baseline limitation remains disclosed. No staging, commit, push, merge, final report/video or Canvas action occurs; main and both saved recordings remain protected. No further provider attempt is authorized or needed. Hosted CI remains pending reviewed publication and observation.

### Normal-PowerShell fresh locked Python follow-up

The student supplied successful normal-Windows-PowerShell evidence after the five-cycle review stop: all **40 locked Python packages** downloaded from official PyPI and installed into a **new disposable virtual environment** under CPython 3.14.7. `pip check` reported `No broken requirements found.` FastAPI, yfinance, exchange-calendars and websockets imported successfully; the output reported `Fresh locked Python environment passed.` The disposable environment was removed, and the student reported only the expected Prompt 09L working-tree changes. This is student-observed standalone fresh-install evidence, not a Codex-observed full clean-checkout result.

That result establishes lock/wheel compatibility. The preceding verifier installation exit 1 after 2.017 seconds therefore remains an **environment, launcher or verifier-path failure**, not a dependency incompatibility. The controlled reproductions below now classify the current managed-environment failure without changing the lock or interpreting it as incompatibility. The previous five-cycle stop remains history; the latest request separately authorizes the smallest required verifier/harness correction and genuine independent checkout verification. Dependencies, application behavior, functional assertions, offline enforcement and cleanup requirements remain unchanged. The already passing working-tree 15-test browser result is retained unless a new correction affects its source or harness. No application-data provider request or fresh npm-audit pass is inferred from this evidence.

### Controlled installation diagnosis

A new instrumented genuine checkout of exact base `437e1c846ffce505bf63eeb7e21849edc1552fdc` passed independent/no-hardlink and full Git-integrity checks. Fresh venv creation passed in **10.420 seconds**. The exact nonverbose locked installer then failed with exit 1 in **1.561 seconds**; its 172-byte diagnostic exposed only a no-matching-distribution marker. A separate controlled fresh-venv probe used the same 40-package lock, official registry and zero-retry flags, adding only pip `-vv` diagnostic verbosity. It failed with exit 1 in **1.623 seconds** and exposed **Windows DNS error 11001, NameResolution and getaddrinfo markers**, alongside the no-matching-distribution symptom. Certificate, proxy, launcher and import-failure markers were absent; no inherited offline flag or guard path was active. Separate official-registry DNS probes for PyPI and npm likewise returned 11001.

The observed cause is the managed environment's registry DNS failure; normal pip verbosity with zero retries had suppressed its useful diagnostic. The student's successful normal-PowerShell fresh installation independently proves that the locked CPython 3.14.7 wheel set is compatible. No dependency or timeout correction is justified. The implemented minimal correction preserves the original nonverbose installer invocation, 600-second bound, zero retries and 8 MiB output limit. Only after an installation failure with the no-matching-distribution symptom, the same fresh interpreter may run a separately bounded 15-second DNS diagnostic against the fixed official PyPI host. A confirmed DNS error may yield the safe `registry_dns_unavailable` category; successful resolution, a diagnostic failure or timeout must preserve the original installation failure. This is not an installation retry. Outer cleanup must preserve an approved child failure category without copying raw logs or paths. The one-off `-vv` probe remains diagnosis evidence only; using it permanently could exceed the existing successful-install output limit. The observed focused tests and post-correction classified strict-checkout result are recorded below. Full clean-checkout acceptance is still blocked at registry installation; no audit or application acceptance pass is inferred.

Both owned clone roots and the controlled disposable probe environments were removed, with source/index/runtime and the protected recording unchanged and both project ports refusing TCP. No application-data provider was created or contacted. This continuation does not rerun the already passing working-tree 15-test browser suite because no browser source or harness changed.

### Verifier diagnostic correction and classified clean-checkout result

Only three existing 09L PowerShell files changed for the narrow correction: `scripts/run-checks.ps1`, `scripts/verify-clean-checkout.ps1` and `scripts/tests/verifier-tests.ps1`. The original nonverbose pip arguments, official registry, 40-package lock, 600-second installer bound, zero retries and 8 MiB native-output limit are unchanged. Only a failed no-matching-distribution symptom permits a separate **15-second** fixed-PyPI DNS diagnostic through the same fresh interpreter. Installation success performs no diagnostic; no path retries installation. Unconfirmed DNS, diagnostic errors or timeout preserve the original install failure. The outer verifier propagates a safe bounded identifier (maximum 128 characters), rejects malformed/private content, retains the primary failure if cleanup also fails, and clears stale cleanup evidence. All **40 native Windows PowerShell 5.1 verifier checks passed**: the prior 30 plus ten regressions.

The post-correction genuine checkout tested exact published base **`437e1c846ffce505bf63eeb7e21849edc1552fdc`** with the reviewed external working-tree controller. Independent/no-hardlink/full Git checks passed in **0.865 seconds**, preservation in **15.587 seconds**, and fresh venv creation in **13.134 seconds**. The unchanged pip installation then failed exit 1 in **1.931 seconds**. Its diagnostic confirmed registry DNS failure, and **both tracked child and parent verifier results reported `registry_dns_unavailable`**. The ignored pre-publication controller's outer envelope retained an overall failed status; its nested results preserve the classified cause. This is a directly observed current DNS failure. The original 2.017-second run's deleted stderr remains unrecoverable, so its exact original inner error is not retrospectively claimed.

Full clean-checkout verification remains **blocked**, not passing: npm installation and clean-checkout deterministic, persistence, browser and full offline-acceptance checks were not reached. The separate standalone normal-PowerShell Python success and cached-npm/base-101 control cannot substitute for those outcomes. Existing working-tree 336/120/15 evidence is retained; this correction affects no application or browser harness source and the already passing 15-test suite was not rerun. No new vulnerability count is claimed.

Both owned clone roots were removed. Source index/runtime remained unchanged; the protected recording again matched read-only schema 1, 226 observations, integrity `ok`, zero FK violations/sidecars and before/after SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. Both project ports refused TCP; .NET listener inventory remained unavailable separately. No application-data provider was created or contacted.

The remaining local normal-PowerShell verification uses the reviewed ignored controller from this development root (not a public clean-checkout input), SHA-256 `269f7b14f7e6b7f9526f877e5bcb6d7694bd4729579e4614b355cf5a45f93270`:

```powershell
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File .\frontend\.cache\run-09l-clean-base.ps1 -Mode Strict
```

The controller rechecks the exact refs, empty index, protected recording and owned resources and creates a genuine independent checkout; a command being supplied is not evidence that its normal-PowerShell full run passed. Hosted CI remains pending reviewed publication and observation.

The final affected CI focus passed **34 tests in 4.583 seconds**, with an owned wrapper of **9.07 seconds**, exit 0 and owned closure confirmed, under the complete `Set-CiOffline` boundary. The total comprises **six policy, thirteen sanitizer, twelve offline-boundary and three fixture checks**. Current-project `pip check` again reported `No broken requirements found.` These and the 40 native PowerShell verifier checks are fresh follow-up results. The already passing complete 336-backend/120-frontend/15-Playwright matrix is retained without a redundant full browser rerun because the narrow correction changes only verifier diagnostics/failure propagation, not application or browser-test behavior. Full clean-checkout acceptance remains blocked by directly observed registry DNS; npm installation/audit and checkout application/persistence/browser acceptance were not reached. No fresh npm-audit count or hosted CI pass is claimed.

### Normal-PowerShell strict checkout: browser-only failure

The student supplied a subsequent normal-PowerShell strict result, also available in the saved ignored structured summary for exact reported base `437e1c846ffce505bf63eeb7e21849edc1552fdc` with the reviewed external working-tree controller. This is normal-PowerShell evidence, not a fresh Codex execution or a hosted Actions pass. Independent/no-hardlink checkout, fresh Python installation (72.622 seconds), fresh npm installation (21.603), dependency verification, `pip check`, syntax, **336 backend tests**, **40 PowerShell verifier checks**, synthetic health/history and safe missing-replay behavior, generated configuration/account persistence across restart, frontend checks, zero-warning ESLint and production build all passed. The production npm-audit step passed exit 0 in **2.882 seconds**; its numeric vulnerability totals were not retained, so no fresh zero count is claimed.

The only failed stage was **`playwright_chrome`**, exit **1** after **302.576 seconds**, with `check_failed_playwright_chrome`. The existing **15-pass source-worktree browser result, owned step 224.501 seconds**, remains valid separate evidence within the same 300-second bound. The failed strict summary does not identify how many browser cases completed, the active/final failing test, or its exact error. No cause is assigned yet to readiness, cold startup, fixtures, ownership, teardown or an application assertion, and no unexpected-application-error-free claim is inferred from this incomplete browser result. The next work is a focused browser-phase diagnostic, not a blind complete-verifier repetition or timeout increase.

The saved outer cleanup confirms `owned_closed=true`, both project ports in `tcp_refused`, `listener_inventory=verified_no_listeners`, `runtime_files_removed=true`, two owned directories removed, and source index/runtime unchanged. The protected recording retained read-only schema 1, 226 rows, integrity `ok`, zero FK violations/sidecars and before/after SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. The inner result still has null cleanup and a `cleanup_unconfirmed` warning; its origin and any later confirmed cleanup must be distinguished before changing that warning. No failure is silently converted into a pass. Assertions, individual deadlines, offline enforcement and the **300-second global browser bound** remain unchanged. No source dependency, protected data or application-provider request is authorized by this continuation.

### Narrow browser diagnostic continuation

The original normal-PowerShell strict run's Playwright raw output was deleted with its owned checkout. The preserved summary gives exit 1/302.576 seconds but no completed/active/failing test inventory or exact browser error; those details cannot be recovered or invented. This continuation adds `scripts/playwright-reporter.cjs` and `frontend/checks/playwright-reporter.test.js`, bringing the reviewed working scope from 30 to **32 files**. Existing harness/runner/verifier/sanitizer paths implement bounded progress preservation; application source, dependencies, assertions, individual deadlines and the 300-second global browser bound remain unchanged.

The reporter stores a run/commit-bound, maximum-64-KiB `playwright-summary.json`: every test's title, relative file/line, status and timing; active test/step; sanitized error category/details; stdout/stderr byte counts and fixed markers; and checkout/test-root/backend-interpreter/harness-fingerprint provenance. Raw stream content, private paths, URLs, headers, environment/provider data and unapproved files are excluded. Atomic temporary output is outside `ci-results`. Independent Python validation is required before retaining the report outside the disposable checkout. All 15 tests must be passed, with no active case/error and matching provenance, before browser acceptance; a partial, skipped or malformed report cannot pass.

The diagnostic implementation passed **14 Node checks in 3.512 seconds**, **24 artifact checks in 3.484 seconds**, actual constructed Node-JSON/Python-validator interoperability and **55 native Windows PowerShell 5.1 verifier checks**. Four conservative source-correction cycles were counted: initial diagnostics; replacement of an unavailable real-junction negative-test operation (`EPERM`) with a controlled reparse double; isolation of a mock test's output and a preservation regression; and atomic temporary reporter output outside the artifact allowlist directory. The earlier 54-check run exposed a meaningful test side effect: a mock wrote 33 bytes over the ignored old source 15-test raw log. Its structured passing JSON and documentation remained preserved. The mock was moved into an owned disposable test directory and the new preservation regression passed in the 55-check run. The old raw log was not reconstructed, and no new 15-test pass is invented from it.

A real fully routed source-worktree reporter/API integration probe then **failed one test** at the unchanged **45-second** navigation deadline, before substantive application assertions; its owned wrapper took **83.562 seconds**. The new report preserved `frontend/tests/connection.spec.js:229`, navigation at line 286, error and timing, with zero passed cases. Owned closure and TCP refusal followed. This was a source diagnostic, not the requested genuine clean-checkout browser reproduction or a 15-test acceptance run.

The later instrumented probe through ordinary Windows PowerShell 5.1 **passed one test**: test duration **9.824 seconds**, reporter duration **15.279 seconds**, native wrapper **18.1 seconds**, owned closure confirmed. Its report had zero errors and matching provenance. The local HTTP observer recorded **26 requests with HTTP 200** and approximately **6.3-6.5 seconds** for source transforms. Launcher, cache warmth and instrumentation changed together; the improvement does not establish which factor caused the first probe failure or the original normal-PowerShell 302.576-second outcome. No readiness, fixture, ownership, teardown or application-assertion defect is claimed without evidence.

The subsequent genuine **browser-only** checkout tested exact reported base `437e1c846ffce505bf63eeb7e21849edc1552fdc` with the reviewed external controller. Independent/no-hardlink checkout passed in **1.025 seconds**, preservation in **10.074 seconds** and fresh venv creation in **11.640 seconds**. Fresh Python installation failed exit 1 in **1.386 seconds**, with `registry_dns_unavailable`; npm and Chrome were not reached, and `browser_report` was null. Both owned roots were removed, source index/runtime remained unchanged, the protected schema-1/226-row recording retained its exact hash/integrity/FK/sidecar evidence, and both ports refused TCP. .NET listener inventory remained unavailable separately. This is a software-registry limitation of the current managed attempt, distinct from the normal-PowerShell strict browser failure. It is not a clean-browser or complete-verifier pass.

The tracked clean verifier supports `-CheckStage browser` (default `all`), retaining fresh locked installations, dependency/pip/audit setup and offline/process ownership while running the focused browser phase only. The existing 300-second Playwright, 330-second native and 900-second outer native bounds are preserved. A full strict rerun was **not** repeated because the required focused clean-checkout 15/15 gate was not met. The reviewed ignored local controller for the next normal-PowerShell browser-only run has SHA-256 `038cd77f514223a3952e4c70461e49c95119e45f69f95e7d90e4fe4fe698c447`:

```powershell
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File .\frontend\.cache\run-09l-clean-base.ps1 -Mode Browser
```

Only after its preserved report establishes all 15 passing tests should one full strict verifier run occur. The source-worktree 15/15 result and the later single-case diagnostic pass remain separate. Final independent safety/preservation/cleanup checks follow the documentation freeze; no new provider, dependency, Git publication or hosted CI result is authorized or claimed.

### Final non-browser checks for browser diagnostics

After the narrow reporter/harness changes, the affected CI focus passed **45 tests in 3.493 seconds**, with native owned step **9.47 seconds**, exit 0 and owned closure confirmed. Current-project `pip check` reported `No broken requirements found.` The complete frontend suite passed **134 checks in 1707.0513 ms** (owned **1.97 seconds**, exit 0), `--max-warnings 0` ESLint passed in **8.235 seconds**, and the production build passed in **3.135 seconds**. These checks ran under the offline guard. The earlier 14-reporter and 24-artifact focuses are included where applicable rather than added to the complete totals; all **55 native PowerShell verifier checks** also passed. The prior full 336-backend/15-browser outcomes remain separately labeled historical/current-worktree evidence, not a new full backend or clean-browser run.

The normal-PowerShell production audit step is recorded as passed **exit 0**, not as a newly observed numeric zero-vulnerability total. The original 302.576-second clean-browser cause remains unknown because its raw progress was not retained. Current diagnostics preserve future per-test evidence, but the source probe and the managed browser-only DNS-blocked attempt do not establish **15/15 in the clean checkout**. Therefore no complete strict verifier was blindly repeated: require the normal-PowerShell browser-only report to pass all 15 cases first, then run the complete strict verifier once. The 300-second global and all individual browser deadlines and functional assertions remain unchanged. Final independent verification passed against 167 candidate files, 51 protected files, eight PNGs, 41 Markdown files and 218 local links/anchors. All 40 Python, eight direct Node and 133 applicable Node pins matched; syntax passed for 67 Python and 30 JavaScript files. The exact 32-file scope has ten modified and twenty-two new files, with an empty index; all 135 unrelated baseline files, 32 prior prompt/data files, images, locks and the Part 4.1 report were preserved. Both saved databases passed read-only schema/count/integrity/FK/sidecar/hash checks and remain ignored/untracked. Independent runtime inventory contained only the protected original. Four pinned build/browser-output files and the two generated sanitized summaries were removed safely; no reporter temporary file remained. Both real source-probe reports passed standalone and embedded privacy/schema validation, and the current failed structured summaries passed sanitization. Final TCP refusal and all-protocol netstat confirmed no listener on 8000 or 5173; the separate .NET inventory limitation remains explicit. Git diff checking passed with four non-failing line-ending notices. The full clean-browser acceptance and original 302.576-second cause remain unverified; no new full strict run or hosted CI pass is claimed. Nothing is staged, committed, pushed, merged or published.

### Normal-PowerShell browser report and backend-startup continuation

The student subsequently executed the reviewed Browser-mode controller in normal Windows PowerShell. The saved sanitized result identifies exact published base **`437e1c846ffce505bf63eeb7e21849edc1552fdc`** and `external_reviewed_working_tree_controller`; it is not a future committed 09L tree or hosted CI result. The independent no-hardlink checkout passed in **1.568 seconds**, fresh venv creation in **9.194 seconds**, Python lock installation in **118.643 seconds**, npm lock installation in **5.749 seconds**, dependency verification in **1.595 seconds**, and `pip check` in **0.886 seconds**. The production npm-audit step passed exit 0 in **5.346 seconds**. Its numeric vulnerability totals are absent from the retained summary, so no fresh zero count is claimed.

The complete browser inventory records **7 passed, 2 failed, 1 timed out, 1 interrupted and 4 pending**. The global report elapsed **300,038 ms**, while `playwright_chrome` exited **1** after **305.881 seconds**; its failure remains `check_failed_playwright_chrome`.

| Case IDs | Observed result | Preserved evidence |
| --- | --- | --- |
| 1-2 | Passed | Constructed sequential backtest and retired backtest responses |
| 3 | Failed | Health/outage/recovery setup: backend readiness timed out after ten seconds, last probe `ECONNREFUSED`; helper line 117 |
| 4 | Failed | Recorded-input/upstream-recovery setup: the same ten-second readiness failure and helper location |
| 5 | Passed | Timeframe delayed-request and retired-socket rejection |
| 6 | Timed out | Injected historical restart case: 45,000-ms test deadline at line 113; local API POST `ECONNREFUSED` at line 62 |
| 7-10 | Passed | Retired historical responses, both SMA cases, atomic simulated execution/restart |
| 11 | Interrupted | P&L/reset case at the unchanged 300-second global bound; last reported active step `pnlBackend` fixture |
| 12-15 | Pending | Both saved-range cases and both replay cases never started |

The two readiness failures are recorded in `frontend/tests/backend-service.js`; the historical error locations are in `frontend/tests/historical-backtest.spec.js`. These are relative source locations, not machine-private paths. Per-test recorded durations can exclude fixture/teardown time and are not summed to reconstruct the whole run. Sanitized errors, timings and source fingerprints were retained successfully. Global `backend_started`/`backend_ready` markers do not identify which individual failed launch bound or exited, so this report alone does not establish a cold-start, guard, interpreter/cwd, ownership or application cause. A new narrow startup diagnostic is required; no readiness or functional deadline is changed on this evidence alone.

Outer cleanup passed: `owned_closed=true`, TCP refusal on **8000 and 5173**, `listener_inventory=verified_no_listeners`, runtime files removed, and both owned directories removed. Source index/runtime were unchanged. The child warning became `inner_cleanup_unconfirmed_resolved` only after those outer proofs; the failed browser result remains failed. The protected original retained read-only schema **1**, **226 observations**, integrity **`ok`**, zero FK violations/sidecars, and before/after SHA-256 **`bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`**. This does not repeat or modify the original recording.

Full strict verification correctly did not start after this browser-only failure. The continuation first instruments/reproduces the affected backend launches under the same fresh environment, cwd, offline guard and ownership conditions, then requires affected connection/historical checks and all **15** browser cases within the unchanged **300-second** bound before one full strict rerun. Assertions, individual deadlines, dependency locks, provider prohibition and cleanup requirements remain intact. The earlier source-worktree 15/15 pass, strict 302.576-second failure and managed DNS failure remain separate historical observations; no new provider request, hosted pass or complete clean-checkout acceptance is claimed.

### Measured backend-startup diagnostics and remaining clean-checkout gate

The narrow continuation adds the opt-in `scripts/backend-startup.cjs` observer, `scripts/probe-backend-startup.cjs` and `frontend/checks/backend-startup.test.js`, bringing the exact review scope to **35 files**. The observer retains the same direct child command, working environment, health requirement and timing. Each launch records its UTC spawn, classified checkout interpreter/cwd, exact owned child PID, exit/close code or signal, first probe, successful readiness, last probe category, overlap and Python/Node guard presence. The reporter binds bounded sanitized stdout/stderr samples/categories to a unique active launch and flags ambiguous attribution. No absolute interpreter path, environment dump, credential or provider payload is retained. Its 64-KiB report and independent field/size/privacy validation remain enforced. Reporter write metrics measure overhead without claiming an optimization.

The first real probe used the **existing source environment**, not fresh dependencies. It exited **1** in **68.579 seconds**, with owned closure and all three per-case cleanups confirmed:

| Launch | Unchanged helper bound | Observed outcome |
| --- | --- | --- |
| Synthetic `app.main:app` | 10 seconds | Helper failed; no healthy response by the separately bounded 30-second diagnostic observation; child remained owned until termination |
| Recorded fixture | 10 seconds | Helper failed; exact healthy HTTP 200 was later observed at **12.411 seconds**, recorded as a failed-deadline result |
| Injected historical fixture | Existing 15 seconds | Seed **10.527 seconds**, readiness **10.758 seconds**, helper passed |

Interpreter/cwd classifications matched the selected checkout, both guard settings were present and no launch overlap was observed. Owned termination/closure passed. These observations show variable existing-environment startup, not a proven cause of the clean-checkout failure. A later single guarded source import of `app.main` completed in **3.934 seconds** (owned **5.265 seconds**); it does not establish which process phase consumed the earlier bound. No readiness increase, application import change or functional timeout correction was made.

The genuine fresh-environment startup path was then attempted without provider access. The default managed temporary path failed base cloning with a path-too-long result. A shorter process-local temporary root and process-only Git long-path setting allowed the independent base clone and preservation checks, but inner isolated cloning failed before any dependency installation, backend launch or browser test. A diagnostic repeat retained **`isolated_clone_failed`** with **`clone_failure_unclassified`** instead of assigning an unsupported native cause. Both owned trees were removed; source index/runtime and the protected recording were unchanged, and both ports refused TCP. .NET listener inventory was unavailable and is not called a passed inventory check. These failures do not establish fresh-startup timing, a lock incompatibility or a browser/application defect; no registry/audit stage was reached during these attempts.

The affected source browser focus subsequently passed **all five cases**, exit **0**, owned step **95.281 seconds**, with a validated report and **zero errors**. It covered both connection/backend cases, routed timeframe retirement and both injected-historical/restart/retirement cases. Six exact owned backend launches reached healthy HTTP 200 after **5.131, 4.372, 4.500, 4.668, 5.900 and 3.553 seconds** respectively, all inside their existing allowances. Each used the classified checkout venv/backend cwd with both guards present; overlap count was zero, and all six exit/close records confirmed owned `SIGKILL` termination. The report measured **1,098 completed checkpoint writes**, **8,369.3411 ms** cumulative write time and **142.5581 ms** maximum write time. No speedup is attributed to those measurements. Owned closure and TCP refusal passed; separate final filesystem/listener checks remain required because the source probe's unset runtime baseline did not itself establish `runtime_files_removed`.

Focused diagnostic checks passed **23 startup-observer/offline checks**, **19 reporter checks**, **27 artifact checks** and **60 native PowerShell verifier checks**. These focus counts are not added to historical complete-suite totals. This five-case source pass does not satisfy clean-checkout 15/15. The unchanged **300-second** global, 45-second individual default, 75-second replay bound, all functional assertions, offline enforcement, exact healthy body and owned cleanup requirements remain intact. No fresh audit was performed in this diagnostic continuation; the successful prior normal-PowerShell audit step remains exit 0 with no retained numeric count.

At that review stop, the next normal-PowerShell action was **Startup mode only**, using the then-reviewed ignored controller SHA-256 **`b450a05a594ce792c3f9e0c98d6ef496903206ad2f131ac8c2a8284dd583dea6`** from the development root:

```powershell
powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File .\frontend\.cache\run-09l-clean-base.ps1 -Mode Startup
```

That earlier instruction stopped for the resulting sanitized evidence and required an affected clean-checkout `Focused` phase after successful startup; only its pass permits the complete `Browser` phase. Require all **15** clean-browser cases within **300 seconds**, then run the complete `Strict` verifier **once**. The dirty source is not staged or copied into a fake clean checkout; pre-publication tests remain exact base `437e1c...` plus reviewed external-controller evidence. No complete browser/strict rerun, provider request, protected migration, Git publication or hosted CI pass is claimed here.

The final affected non-browser checks passed **48 CI-focused backend tests in 38.124 seconds**, **all 148 frontend checks in 35.202 seconds**, **60 native PowerShell verifier checks**, **14 ignored-controller checks**, `pip check`, zero-warning ESLint and the production build (**8.30 seconds**). These are current-project focus/full-frontend results, not a new complete backend or clean-checkout pass. One preliminary unittest invocation from the repository root reached 46 tests with a fixture `ModuleNotFoundError`; correcting only the command's working directory to `backend` yielded the 48-test pass. An initial dependency check without `-X utf8` failed on console encoding; the established UTF-8 invocation passed all **40 Python and 133 applicable Node lock pins**. Neither invocation issue was changed into an application-source fix. Non-failing experimental-VM-module, pandas-version and asyncio slow-task warnings remain separate from assertions. Local/tracking feature and main refs retained their expected SHAs; a fresh actual-GitHub-ref query failed DNS with exit 128, so actual remote equality is not freshly claimed.

Independent final cleanup confirmed owned closure, explicit **`ConnectionRefused`** on **8000 and 5173**, and zero listening rows for either port in successful all-protocol `netstat` inventory. .NET listener enumeration remained unavailable separately. Direct filesystem inventory contained exactly the unchanged protected original backend database, with no disposable database or sidecar; all owned clone/controller temporary roots were absent. Verified resolved-boundary/no-reparse cleanup removed generated `frontend/dist` and `frontend/test-results` while preserving draft caches and saved evidence. These independent results establish final resource absence rather than relying on the earlier source probe's unset-baseline flag. They do not establish fresh-checkout browser or complete strict acceptance. Nothing was staged, committed, pushed, merged or migrated, and no application-data provider was contacted. Final canonical checks passed for **170 candidate files, 51 protected files, eight PNGs, 41 Markdown files and 225 local links/anchors**; syntax passed for **67 Python and 33 JavaScript files**, and all **40 Python, eight direct Node and 133 applicable Node lock pins** matched. All **135 unrelated baseline files, 32 prior prompt/data files and eight evidence images** remained unchanged. Both saved databases passed read-only schema/count/integrity/FK/sidecar/hash checks. Exact scope remained **35 files: ten modified and twenty-five new**, with an empty index and correct local/tracking refs. `git diff --check` passed with four non-failing line-ending notices. Actual remote ref refresh remains DNS-blocked, and clean-browser 15/15/full Strict acceptance remains pending.

### Clean-checkout measured readiness and approved 15-second correction

The following paragraphs preserve the measured correction and the earlier review stop. Their then-pending local gates have since passed as recorded in the final three-gate acceptance section; their failures and measurements remain unchanged.

The student subsequently supplied definitive normal-Windows-PowerShell Startup evidence from the independent fresh checkout. The synthetic backend used the correct checkout venv/backend cwd, both offline guards and an owned child without overlap. It initially refused connections, then returned exactly healthy HTTP 200 after the reported **12.482 seconds**, beyond its **10-second** helper limit; its outcome remained `ready_after_failed_helper_bound`, with cleanup confirmed. Recorded input became healthy in **7.590 seconds** within ten seconds. Historical creation took **7.994 seconds** and readiness **8.104 seconds** within its existing fifteen-second allowance. No wrong interpreter/cwd, guard failure, ownership overlap, port leak or protected-recording change was observed.

The retained structured helper summary records synthetic `late_ready_ms=12418`; its timestamped spawn/readiness events span 12413 ms. Those retained diagnostic measurements and the student's reported 12.482-second observation are distinguished rather than silently made identical. All establish the relevant bounded fact: exact health arrived after ten and before fifteen seconds. Fresh Python/npm installations and the normal-PowerShell production-audit step passed; the retained audit result has exit 0 rather than a numeric vulnerability total. The protected original retained schema 1/226 rows/integrity `ok`/FK 0/sidecars 0/hash `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`, and owned/TCP/listener/runtime cleanup passed.

The authorized correction raises only `backendService`'s default readiness allowance from **10,000 to 15,000 ms**, matching the already established historical allowance. It is infrastructure startup readiness, not an application deadline or functional assertion. Existing 45-second default tests, scoped 75-second replay, explicit fixture slots, the **300,000-ms** complete-suite limit, direct launcher, exact healthy body, offline boundary and all substantive functional/database/order/hash/provider assertions remain unchanged. Fatal invalid status/body, access denial, unknown local errors, early child exit and retired ownership are rejected; only bounded transient startup outcomes may retry. A healthy result arriving beyond fifteen seconds fails. Owned cleanup remains mandatory after either successful or failed readiness, including its port check.

The affected focused checks passed **35 helper tests** (248.435 ms), **71 PowerShell verifier tests**, **30 artifact tests** (1.280 seconds), and **15 ignored-controller tests**. The virtual-clock helper checks prove health after ten but before fifteen succeeds, health beyond fifteen fails, early exit/invalid health/access denial fail without waiting for the startup budget, and owned closure/port failure cannot become a pass. These are deterministic harness checks, not fresh browser acceptance.

A clean clone of published base `437e1c846ffce505bf63eeb7e21849edc1552fdc` still contains the prior ten-second helper. The pre-publication verifier now supports an **explicit, fixed-path, hash-pinned reviewed test-helper overlay** rather than silently changing that base or pretending the new helper ran unmodified from it. It permits only `frontend/tests/backend-service.js`, verifies the original blob and reviewed canonical SHA-256 **`b640bb73ed0726641ff90536d6d2d7be6431a7618e7559896ac27dda163c0d81`**, records safe `backend_helper_overlay` provenance, rechecks the executed bytes, and restores the original helper before the clean-state check. Application/specification files, locks and ignored inputs are not copied. Default clean verification does not opt in. Results must identify both application base and reviewed harness; a future published 09L commit and real hosted CI still require their own evidence.

The first corrected Startup invocation stopped safely before the inner clone, installation, overlay or backend at `reviewed_backend_helper_hash_required`. PowerShell's case-insensitive/dynamic dot-sourcing cleared the ignored controller's similarly named pin variable through a verifier parameter default. Renaming that ignored local pin to `reviewedBackendHelperPin` fixed the collision; the extra regression proves dot-sourcing cannot clear it and brought the ignored-controller checks from fourteen to **fifteen passing**. This preliminary refusal was not a readiness or application failure. Cleanup and protected/source preservation passed.

The next corrected genuine Startup attempt stopped at **`isolated_clone_failed` / `clone_failure_unclassified`** in the managed host, before installation, overlay or backend launch. Both owned trees were removed, source index/runtime and protected recording remained unchanged, and both ports refused TCP. No corrected fresh Startup pass is inferred; normal-PowerShell fresh qualification is still required. Consequently **Browser mode and Strict mode were not started** in this continuation.

The separately labeled **existing-source** startup diagnostic passed **all three launch types**, native step **9.885 seconds**: synthetic **2.882 seconds**, recorded **1.998 seconds**, historical seed **2.106 seconds** and readiness **2.225 seconds**. Each helper used **15,000 ms**, every case reported `ready_within_existing_bound`, and all per-case owned cleanups passed. These supplementary source measurements do not replace a corrected fresh-checkout Startup result.

Because helper behavior changed, the complete existing-source browser suite was rerun under the unchanged bound. It **failed**: **5 passed, 1 failed, 1 timed out, 1 interrupted and 7 pending**, global report **300,985 ms**, native step **306.422 seconds**, exit **1**. The constructed-backtest first case exhausted an explicit **15-second** allowance that it already had before this default change. It used the correct venv/cwd/guards, no overlap, no spawn error, and no observed natural exit or Uvicorn startup/error output before owned termination at approximately **15.372 seconds**; the same factory in the next case reached health at **6.601 seconds**. No further increase or cause assignment is justified by those facts alone. The retired-historical-response case reached its unchanged **45-second** deadline while the expected `9760` locator was absent; the disposed API request context reported by a route callback is a secondary teardown/deadline observation, not proof of a new application defect. The global bound interrupted the SMA case and left seven tests pending. No complete-suite or unexpected-error-free pass is claimed. Owned closure and TCP refusal on 8000/5173 passed; .NET listener inventory remained unavailable separately.

At that earlier review stop, the remaining normal-PowerShell order was **Startup**, then **Browser** requiring exactly 15 passed within 300 seconds, then **Strict once**, stopping immediately if a mode failed. That sequence subsequently passed as recorded below; do not repeat the completed suites. The then-revised ignored controller SHA-256 was **`6e96e3be8d3fff84a1659f8660085f0f6445ebcef2788f98ba6e33c8331b2415`**, supplied with that gated block; the earlier `b450...` controller identity is historical. No additional Focused-mode prerequisite or blind full-verifier retry is required by this correction. No application-data provider, protected migration, dependency change or Git publication was performed. The observed non-browser, preservation and independent resource results follow below.

At that earlier review stop, non-browser verification passed **353 backend tests in 184.199 seconds** (owned step 195.551 seconds), **all 160 frontend checks in 4.419 seconds** (owned step 4.728 seconds), **71 PowerShell verifier checks**, **15 ignored-controller checks**, `pip check`, zero-warning ESLint and the production build (**3.93 seconds**). The complete backend/frontend runs used the CI offline guard; the 30 artifact and 35 helper focus cases are included where applicable rather than added again. Node's experimental VM-module notice remained non-failing. These working-tree results do not convert the failed source-browser run or clone-blocked fresh gates into acceptance. No fresh registry audit was reached; retain the earlier successful normal-PowerShell audit step without inventing a current numeric vulnerability count.

Final independent checks passed for **170 candidate files, 51 protected files, eight evidence PNGs, 41 Markdown files and 229 local links/anchors**. Syntax passed for **67 Python and 33 JavaScript files**; all **40 Python, eight direct Node and 133 applicable Node lock pins** matched. All **135 unrelated baseline files, 32 prior prompt/data files and eight images** remained unchanged. Read-only/immutable/query-only inspection retained the protected original at schema 1/226 observations/integrity `ok`/zero FK violations and sidecars/SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`; the separate historical database retained schema 2/250 candles/16 orders and fills and SHA-256 `82bb13ac528f3e8e8b4ad3231f6ae7f7647abcc89ddc245e2189e1527f2f7a0c`. Both remain ignored and untracked. Final owned closure, explicit TCP `ConnectionRefused` on 8000/5173 and successful all-protocol netstat inventory with **zero listeners** passed; .NET listener enumeration remained unavailable separately. Independent backend inventory contained only the unchanged protected original, no disposable database or sidecar. All owned clone/controller directories were removed; verified-boundary/no-reparse cleanup removed generated dist/test-results, including the two new failure contexts, while preserving drafts and saved evidence. Exact Git scope remains **35 files: ten modified and twenty-five new**, with an empty index and unchanged local/tracking feature/main refs. `git diff --check` passed with four non-failing line-ending notices. At that earlier stop, no actual remote equality, fresh numeric audit, corrected fresh Startup/Browser/Strict or hosted CI pass was inferred. The final observed three-gate result below supplies local acceptance; actual remote equality and hosted CI still require their separate checks. No provider request, protected migration, staging, commit, push or merge occurred.

### Final normal-PowerShell three-gate acceptance

The student executed the reviewed normal-Windows-PowerShell **Startup -> Browser -> Strict** block once in that order, stopping rules intact. All three latest saved sanitized reports have `status=passed`, null failure/error categories and unchanged source index/runtime. This final observation supersedes the earlier managed installation/clone failures, partial browser inventories, source-only successes and failed source rerun as the current local acceptance result; it does not relabel those earlier runs as passing. The completed application suites were not rerun in this documentation/publication finalization.

| Gate | Observed final result | Retained owned step |
| --- | --- | --- |
| Startup | Passed all three launch types inside the reviewed 15,000-ms allowance: synthetic 6.938 seconds, recorded 2.316 seconds, historical 1.364-second seed and 1.658-second readiness; all case cleanups confirmed | Startup probe 17.626 seconds, exit 0 |
| Browser | **15 tests passed in 163.054 seconds**, errors empty, matching checkout/interpreter/harness provenance | `playwright_chrome` 164.949 seconds, exit 0 |
| Strict | Complete strict verification passed, including **15 browser tests in 153.440 seconds**, errors empty and matching provenance | `playwright_chrome` 154.425 seconds, exit 0 |

Each gate passed a genuine independent/no-hardlink checkout, fresh locked Python and npm installation, exact runtime/dependency verification, `pip check` and the production npm-audit step. Strict additionally passed backend and frontend checks, the PowerShell verifier, syntax, default synthetic health/history and safe missing-replay behavior, generated saved-indicator/account persistence across restart, constructed reference backtesting, offline enforcement, zero-warning ESLint and production build. The retained Strict backend/frontend/PowerShell step summaries report passes and elapsed times, not numeric test totals; the separately observed current-source **353 backend/160 frontend/71 PowerShell** counts above are not substituted as clean-checkout counts. Strict's backend step passed in 47.747 seconds, PowerShell in 5.618 seconds, generated seed/restart in 1.842/1.653 seconds, frontend in 0.339 seconds, lint in 2.475 seconds and build in 2.305 seconds.

Fresh Python/npm installation steps passed in **117.100/6.399 seconds** (Startup), **98.040/16.373 seconds** (Browser), and **67.989/4.568 seconds** (Strict). The respective production audit steps passed **exit 0** in **2.450/2.332/1.331 seconds**. Numeric vulnerability totals are absent from these retained summaries, so no new numeric zero count is invented. The earlier managed registry-DNS symptom remains environmental history, not dependency incompatibility or an unresolved failure of these final normal-PowerShell installations.

The measured correction remains only the default test-backend readiness allowance from ten to fifteen seconds, justified by the earlier fresh synthetic exact-health observation after the old deadline. Fatal health/status/body, access-denial, early-exit, ownership and cleanup failures remain failures. Functional assertions, direct Uvicorn launch, exact HTTP 200/body, individual 45-second default/scoped 75-second replay deadline and **300,000-ms** whole-suite limit are unchanged. Both final browser inventories contain exactly fifteen passed cases, covering health/outage/recovery, recorded-feed updates, stale request/socket retirement, confirmed SMA, saved ranges, atomic simulated execution, P&L/reset, two-run read-only replay, constructed sequential backtesting and injected historical provenance/reference/retirement behavior. No application-data provider was contacted.

The tested application base is **`437e1c846ffce505bf63eeb7e21849edc1552fdc`**, through the reviewed external controller SHA-256 **`6e96e3be8d3fff84a1659f8660085f0f6445ebcef2788f98ba6e33c8331b2415`**. Every result explicitly records the fixed helper-only overlay: original Git blob **`0f3232a776de1b963b2fd77cd85cd4cf78fc5777`**, reviewed canonical SHA-256 **`b640bb73ed0726641ff90536d6d2d7be6431a7618e7559896ac27dda163c0d81`**, raw SHA-256 **`df2f7bede0f41b894a77b2930cf18625e783ae25131122c41857f5560251446a`**. Both browser report fingerprints match that executed helper. Original clone bytes were restored before the final clean-state check/removal. No application/specification file, dependency, ignored database or provider cache was overlaid. These results establish application-base plus reviewed-harness qualification, not an untouched old-helper run, a future commit result or hosted CI success.

All three modes confirmed `owned_closed=true`, both owned temporary directories removed, `runtime_files_removed=true`, explicit TCP refusal on **8000 and 5173**, and listener inventory **`verified_no_listeners`**. This is normal-PowerShell inventory evidence, distinct from earlier unavailable managed .NET enumeration. The source index and runtime remained unchanged. Every before/after protected-recording snapshot retained **schema 1, 226 observations, integrity `ok`, zero foreign-key violations, zero sidecars** and SHA-256 **`bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`**. The only informational provenance warnings are `reviewed_backend_helper_overlay` and `external_controller_for_base_commit`; no cleanup failure was hidden.

At the pre-publication review stop, local acceptance was complete and the reviewed 35-file scope was ready for final documentation/safety/preservation/Git-scope checks and an unexecuted hash/blob-pinned feature publisher. Nothing was staged, committed, pushed, merged or migrated during that finalization. Hosted CI was **pending** at that pre-publication stop. The subsequent published run is recorded below; neither required hosted job has yet completed successfully together. No completed suite, provider connection, final report/video or Canvas action is required now.

### First hosted Actions run and frontend-check diagnostics

The reviewed 35-file commit was published as `6331f3cbf31820ef1a6c34fb4215059e5fc9d5dd` on `feature/assignment-4-part-2`, without force or tags. This continuation independently confirmed local/tracking/actual-remote feature equality and unchanged local/tracking/actual-remote main `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f` at the approved origin. The index was empty, but the expected clean-worktree condition did **not** hold at entry: the ten-path frontend-diagnostics draft documented below was already present as eight modified and two untracked files. Those changes were preserved and reviewed in place; no unrelated change, main switch, merge or push was performed.

[Windows deterministic checks #1](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48088972173) was push-triggered for that exact feature commit on 2026-12-08. GitHub records the run from **15:04:10 through 15:07:06 UTC**, **176 seconds**, with final `completed/failure`. The application job ran from **15:04:13 through 15:07:05 UTC**, **172 seconds**. The hosted runner was runner 2.338.2 on Windows Server 2025, image `windows-2025-vs2026` version `20261129.326.1`. It is not a hosted CI pass.

| Hosted job or step | Final status | Exact UTC interval / timestamp delta | Observed evidence |
| --- | --- | --- | --- |
| [`Windows application verification`](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48088972173/job/147557075664) | Failure | 15:04:13-15:07:05 / 172 s | Tested `6331f3cbf31820ef1a6c34fb4215059e5fc9d5dd` |
| Set up job | Success | 15:04:13-15:04:14 / 1 s | Runner initialized |
| Check out the exact event commit | Success | 15:04:14-15:04:21 / 7 s | Exact event SHA checked out; credentials were not persisted |
| Set up locked CPython | Success | 15:04:21-15:05:03 / 42 s | Locked CPython 3.14.7 selected |
| Set up locked Node.js | Success | 15:05:03-15:05:10 / 7 s | Locked Node.js 24.20.0 selected |
| Preservation, locked installation, pip check and production audit | Success | 15:05:10-15:05:54 / 44 s | Locked installs, dependency checks and audit passed; audit exit 0 in 0.529 s with no retained numeric vulnerability total |
| Deterministic backend and calculation checks | Success | 15:05:54-15:06:41 / 47 s | Backend, PowerShell verifier, syntax and generated synthetic/persistence checks passed |
| Frontend checks, syntax, zero-warning lint and production build | Failure | 15:06:41-15:06:51 / 10 s | Inner `frontend_checks` exited 1 after 1.189 s; later JavaScript syntax, lint and build checks in this step were not reached |
| Complete installed-Chrome suite with the 300-second bound | Skipped | 15:06:51 / 0 s | No hosted Chrome result exists |
| Verify owned cleanup and released ports | Failure | 15:06:51-15:07:00 / 9 s | Step propagated `previous_check_failed`; its actual cleanup fields all passed as detailed below |
| Prepare only approved failure summaries | Success | 15:07:00-15:07:01 / 1 s | Sanitizer accepted exactly two approved summary JSON files |
| Upload sanitized failure summaries | Success | 15:07:01-15:07:02 / 1 s | Uploaded the approved artifact with three-day retention |
| Post Set up locked Node.js / CPython | Skipped | 15:07:02 / 0 s | No post action was required |
| Post Check out the exact event commit | Success | 15:07:02-15:07:03 / 1 s | Checkout post action completed |
| Complete job | Success | 15:07:03 / 0 s | Job finalization completed without changing the earlier failure |
| [`Isolated clean-checkout verification`](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48088972173/job/147559209604) | Skipped | Dependency resolution at 15:07:06; no executable steps | Required application job failed. GitHub's API reports a completion timestamp one second before its skipped-job start, so no runtime is inferred from that inconsistent pair |

The failed job's own summary still proved `owned_closed=true`, `tcp_refused=[8000,5173]`, `listener_inventory=verified_no_listeners` and `runtime_files_removed=true`. The cleanup step failed only because it retained the earlier `previous_check_failed`; there is no hosted process, port or runtime-file leak in the retained evidence. The uploaded artifact was `windows-checks-48088972173-1`, artifact ID `16180192661`, 1,095 bytes, SHA-256 `05f6856958fc98784f5d2cfcb089f864ba0efd21d891afb31c7f66a0fb817cd6`. It contained the two sanitized summaries, not raw Node stdout/stderr, an environment dump, a database, a trace or a screenshot.

The hosted output identifies the failed Node-check stage but does not identify its case or assertion. The exact guarded frontend invocation passed all 160 checks locally, including a second reproduction with CI environment markers. This evidence does not establish an application, timeout or working-directory defect. The correction therefore adds only [bounded console diagnostics](../scripts/node-test-reporter.cjs), with [focused checks](../frontend/checks/node-test-reporter.test.js): a Node test summary plus at most eight failed-case records, retaining test names, project-relative locations, safe categories, redacted message/details and timing. Existing redaction is reused; raw test stdout/stderr, environment content and private paths are not forwarded. The artifact allowlist remains the existing three approved JSON types. The runner preserves the original exit status, so diagnostics cannot convert failure into success.

Focused verification used the existing environment: Windows NT 10.0.26300.0, PowerShell 7.7.0, CPython 3.14.7, Node.js 24.20.0 and npm 11.19.0. The dependency manifests remain `backend/requirements.lock.txt` and `frontend/package-lock.json`; no install or manifest/lock change was needed. A preliminary inventory command checked the nonexistent shorthand `backend/requirements.lock` and reported `False`; the corrected file inventory found the actual `.lock.txt` file. That was a probe-path mistake, not a missing lock.

| Focused check | Expected result | Observed result | Remaining check |
| --- | --- | --- | --- |
| `powershell.exe -NoLogo -NoProfile -NonInteractive -ExecutionPolicy Bypass -File .\scripts\tests\verifier-tests.ps1` | Reporter invocation/schema/privacy/failure propagation plus all prior verifier contracts pass | **79 checks passed**, exit 0 | Corrected hosted execution still required |
| Guarded `node.exe --experimental-vm-modules --test .\frontend\checks\node-test-reporter.test.js` | Seven reporter cases pass without forwarding stdout/stderr, environment/provider text, secrets or private paths | First launch failed before test loading because the command put incorrectly quoted Windows backslashes in `NODE_OPTIONS`; corrected `--require=<resolved path>` launch passed **7/7 in 1,621.5946 ms**, and the publication recheck passed **7/7 in 2,200.9046 ms** | None for the focused reporter implementation |

Final non-suite verification passed `scripts/check-project.py --mode preservation --include-untracked`: **172 candidate files, 51 protected files, eight evidence PNGs, 41 Markdown files and 240 local links/anchors**. `git diff --check` passed with four informational LF-to-CRLF notices. The final index is empty; the exact draft scope is `README.md`, `docs/design-pipeline.md`, `docs/verification.md`, `handoffs/current.md`, `scripts/ci-common.ps1`, `scripts/run-checks.ps1`, `scripts/tests/verifier-tests.ps1`, `scripts/verify-clean-checkout.ps1`, new `frontend/checks/node-test-reporter.test.js`, and new `scripts/node-test-reporter.cjs`. Local/tracking/actual-remote feature remains `6331f3cbf31820ef1a6c34fb4215059e5fc9d5dd`; all three main refs remain `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`.

The first ad hoc SQLite probe used nonexistent column `id` and produced `sqlite3.OperationalError`; its PowerShell envelope also failed to propagate that Python exit, so it supplies no database evidence. The corrected read-only/immutable/query-only probe used `observation_id` and passed: schema 1, 226 rows/distinct fingerprints, maximum observation ID 226, integrity `ok`, zero foreign-key violations/sidecars, and identical before/after SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. An initial one-second TCP helper reported timeouts because it did not inspect faulted connection tasks; zero-listener `netstat` was observed but that helper supplied no refusal evidence. The corrected bounded probe inspected the task faults and received explicit `ConnectionRefused` for both 8000 and 5173, with zero matching listening rows.

The hosted case-level cause remains unknown until the corrected diagnostics run on GitHub. No backend, complete frontend, browser, lint, build, audit or clean-checkout suite was rerun in this continuation. The earlier local Startup/Browser/Strict passes remain valid historical qualification, not a replacement for either skipped hosted gate. The student has now authorized staging exactly these ten files, committing them as `Add hosted frontend failure diagnostics`, pushing only `feature/assignment-4-part-2` without force or tags, and monitoring a bounded three-cycle hosted AutoLoop. That authorization does not extend to a dependency change, secret, provider call, weakened test, force push, tag, main modification, merge, or final report/video work. Final Part 4.2 report/video/merge preparation remains deferred until the final feature HEAD passes both required hosted jobs.

### Second hosted Actions run and test-fixture correction

The authorized diagnostic commit `dd94e8563d1c2ce7b586fa816ebbf6dcb12d7383` contains exactly the reviewed ten files with subject `Add hosted frontend failure diagnostics` and parent `6331f3cbf31820ef1a6c34fb4215059e5fc9d5dd`. It was pushed without force or tags only to `feature/assignment-4-part-2`; local, tracking and actual-remote feature refs matched afterward, while all main refs remained `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f` and the source worktree/index were clean.

[Windows deterministic checks #2](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48098182583) tested that exact commit. GitHub records the run from **15:48:58 through 15:52:14 UTC**, **196 seconds**, and its application job from **15:49:01 through 15:52:13 UTC**, **192 seconds**, both ending in failure. Locked setup/installations, dependency verification, `pip check`, production audit, project syntax, backend tests, the PowerShell verifier, default synthetic/missing-replay checks and generated persistence/restart checks passed. The production audit exited 0 in **0.635 seconds**, without a retained numeric vulnerability total. `frontend_checks` then exited 1 in **1.832 seconds**; JavaScript syntax/lint/build, Chrome and dependent isolated clean checkout were not reached.

The new bounded diagnostics supplied the missing case evidence: the Node summary reported **167 tests, 150 passed and 17 failed**. The first eight retained failure records are all in `frontend/checks/playwright-reporter.test.js` and all fail during reporter construction with `LMWS_BROWSER_REPORT_REPARSE`. Source inspection shows that the failing file's owned fixture creates each fake checkout below the raw `os.tmpdir()` spelling. This is consistent with a hosted runner temp-path alias or other noncanonical spelling causing the unchanged production guard to reject `realpath(root) != root` before the fixture's assertions; the sanitized diagnostics intentionally retain neither absolute path, so the exact hosted spelling is unavailable. The remaining nine failures are not individually printed because the diagnostic limit is intentionally eight; no name or error is invented for them.

Actual cleanup again passed: `owned_closed=true`, TCP refusal on 8000/5173, `listener_inventory=verified_no_listeners` and `runtime_files_removed=true`; the cleanup step retained the earlier `previous_check_failed`. The sanitizer uploaded exactly two approved JSON summaries as `windows-checks-48098182583-1`, artifact ID `16185641598`, 1,101 bytes, SHA-256 `9b1d25c6a8e847ef0bc03fced56b0f4a00be01832a6b8cd6e29ef0272b449584`, with three-day retention. The artifact metadata and the two corresponding sanitized summaries in the exact job log were inspected; neither contains raw Node output, environments, databases, traces or screenshots.

AutoLoop correction cycle 1 changes only the Playwright-reporter test fixture: it resolves the owned temporary root through `fs.realpathSync.native` before `mkdtempSync` and verifies cleanup against that same canonical root. Production `scripts/playwright-reporter.cjs`, its `noLinks` boundary, the controlled reparse refusal test, every application/functional assertion, dependency lock, offline guard, timeout and cleanup requirement remain unchanged.

Two attempts to launch an additional junction-backed alias reproduction were rejected by the command safety layer before `CreateProcess`; neither created a process or changed the filesystem, so neither supplies a pass or application failure. The normal guarded focused command then passed **26/26 tests in 1,264.3335 ms**: all 19 Playwright-reporter cases plus all seven Node diagnostic-reporter cases. The unchanged controlled reparse-parent refusal case passed inside that total. JavaScript syntax, the 172-file/51-protected/eight-image/41-Markdown/240-link preservation scan and `git diff --check` also passed. No provider, secret, dependency change, force push, tag, main modification or merge is authorized.

### Third hosted Actions run, exhausted retry, and backend diagnostics

AutoLoop cycle 1 was committed as `be926855cf268fbaf3316e4cbdaada700a3cfb8f` with subject `Canonicalize hosted reporter test fixture` and parent `dd94e8563d1c2ce7b586fa816ebbf6dcb12d7383`. It changed only `frontend/checks/playwright-reporter.test.js` plus README/verification/handoff evidence and was pushed without force or tags only to `feature/assignment-4-part-2`. Local, tracking and actual-remote feature refs matched afterward, all main refs remained `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`, and the worktree/index were clean.

[Windows deterministic checks #3](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48100508936) tested that exact commit. Attempt 1 ran from **16:00:29 through 16:10:43 UTC**, **614 seconds**, and ended in failure. The application job ran from **16:00:31 through 16:06:24 UTC**, **353 seconds**, and passed every step. Its production audit exited 0 in **0.645 seconds**; no numeric vulnerability count is inferred. Backend tests passed in **34.085 seconds**. The frontend reporter recorded **167/167 passing tests in 1,611.9579 ms** and the owned step took **1.72 seconds**. Installed Chrome passed **15/15**; the browser report elapsed **118.672 seconds** and the owned `playwright_chrome` step elapsed **119.721 seconds**. Syntax, zero-warning lint, production build and actual cleanup passed. Cleanup retained `owned_closed=true`, TCP refusal on 8000/5173, `listener_inventory=verified_no_listeners` and `runtime_files_removed=true`; failure-only artifact steps were correctly skipped for this passing job.

The dependent isolated clean-checkout job ran from **16:06:26 through 16:10:42 UTC**, **256 seconds**, and failed only after reaching `backend_tests`. Exact checkout/no-hardlink verification passed in **0.574 seconds**; fresh Python and npm lock installations passed in **26.531** and **30.210 seconds**. Preservation, dependency verification, `pip check`, production audit and syntax passed; the audit exited 0 in **0.603 seconds**. `backend_tests` then exited 1 after **69.222 seconds**. Browser work was not reached. Actual cleanup still passed all four fields, while the cleanup step correctly propagated `previous_check_failed`.

The first-attempt failure artifact was `clean-checkout-48100508936-1`, artifact ID `16186237197`, 1,072 bytes, SHA-256 `ec1122914e726f107416e42fcb10343a5c3987613ba925b7c08f6e1dff5a7703`. It contains only the approved verification and cleanup summaries. Those summaries identify `check_failed_backend_tests`, exit 1 and the elapsed stage, but retain no test identity, traceback, assertion, path, environment or raw stderr.

Because the identical commit's application backend checks had passed, the single user-authorized no-source failed-job retry was used as a distinct transient audit. Attempt 2 ran from **16:14:30 through 16:18:34 UTC**, **244 seconds**. GitHub carried forward the successful application job rather than rerunning it. The new isolated job ran from **16:14:36 through 16:18:33 UTC**, **237 seconds**, and reproduced the failure. Exact checkout/no-hardlink verification passed in **0.434 seconds**; fresh Python/npm lock installation passed in **21.239/35.695 seconds**; both preservation checks, dependency verification, `pip check`, production audit and syntax passed. The audit exited 0 in **0.573 seconds**. `backend_tests` again exited 1 after **69.172 seconds**. Actual cleanup again reported owned closure, TCP refusal on both ports, verified zero listeners and removed runtime files; `previous_check_failed` remained the only cleanup-step failure.

The retry artifact was `clean-checkout-48100508936-2`, artifact ID `16188380107`, 1,067 bytes, SHA-256 `08ff409e11f824666bf6533527385c41976238fda1536ff69cb57c2f0134c7e0`, with three-day retention. Its two files were inspected directly in memory: `cleanup-summary.json` is 376 bytes with SHA-256 `d4a0d80fdad1198bcc1ef85cb569e677e9d7659c1c8e64adbaec1a9d83c4fafa`; `verification-summary.json` is 2,052 bytes with SHA-256 `a4106981fe02d95f359b33bd6bac1c162e8b4c8636ef647aa78a115d34fb06a6`. They repeat only the safe stage/count/timing/cleanup evidence and expose no backend case or assertion. The exact attempt-2 job log and both summaries agree. The one blind-retry allowance is now exhausted; no second no-source retry is permitted.

Two near-identical isolated failures establish a repeatable clean-checkout-context problem but not a specific source defect. AutoLoop cycle 2 therefore changes no application/test behavior, assertion, dependency lock, offline boundary, timeout or cleanup rule. `scripts/run-checks.ps1` parses only strict, separator-bound `unittest` `FAIL:`/`ERROR:` identities from failed-backend stderr and the final `Ran ...`/whitelisted `FAILED (...)` counts. It emits at most eight fixed-schema identity/category records plus one numeric summary, each line and total output bounded and independently revalidated before any console write. Tracebacks, assertion/exception messages, paths, URLs, environment text, provider narrative and raw stdout/stderr are never forwarded. Missing, malformed or inconsistent diagnostics add only `backend_diagnostics_rejected`; the original `check_failed_backend_tests` and nonzero exit remain authoritative, with no retry.

Focused Windows PowerShell verification passed **85/85**. The new cases confirm the exact `python -X utf8 -B -m unittest discover -s tests -v` selection, backend cwd and 600-second bound; safe FAIL/ERROR identity output; privacy exclusion; an eight-record cap with complete final counts; atomic rejection of unknown counters, over-bound timing, mismatched identities, missing/duplicate summaries; one native invocation; and preservation of the original failure when diagnostics are missing. Both PowerShell 7 and Windows PowerShell 5.1 parsers accepted the affected files. No completed backend/frontend/browser/strict suite was rerun, no provider was contacted, and no dependency was installed or changed.

Final safety checks remained read-only. An initial preservation invocation mistakenly enabled the clean-checkout-only `--require-private-data-absent` switch and correctly returned `private_database_present_in_clean_checkout` because this development worktree intentionally retains the ignored protected recording; rerunning the documented current-worktree preservation mode passed **172 files, 51 protected files, eight evidence images, 41 Markdown files and 240 local links**. The first read-only SQL probe used nonexistent column `id` and stopped with `no such column: id`; the corrected schema-aware query used `observation_id`. Both attempts opened the database with `mode=ro&immutable=1`/`query_only=ON` and made no write. The corrected inspection retained schema 1, integrity `ok`, zero foreign-key violations, 226 observations/maximum observation ID 226, zero sidecars and identical before/after SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. Native checks reported explicit TCP refusal on 8000/5173 and `verified_no_listeners`; local `runtime_files_removed` is not used as an absence claim because the protected ignored recording is intentionally present. `git diff --check`, empty-index, unchanged workflow/locks/offline-boundary diffs, exact five-file scope and actual remote/local/tracking ref checks passed. Feature remained `be926855cf268fbaf3316e4cbdaada700a3cfb8f` before this correction commit; all main refs remained `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`.

### Fourth hosted Actions run and final diagnostic transport correction

AutoLoop cycle 2 was committed as `31a708c91aa0d4fbaafbcf6dd502df3b9582ec7d` with subject `Add bounded backend failure diagnostics` and parent `be926855cf268fbaf3316e4cbdaada700a3cfb8f`. The commit contains exactly the two diagnostic/test files plus README/verification/handoff evidence. It was pushed without force or tags only to `feature/assignment-4-part-2`; local, tracking and actual-remote feature refs matched afterward, all main refs remained `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`, and the worktree/index were clean.

[Windows deterministic checks #4](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48107678538) tested that exact commit from **16:34:47 through 16:43:56 UTC**, **549 seconds**, and ended in failure. The application job ran from **16:34:50 through 16:39:15 UTC**, **265 seconds**, and passed every step. Its production audit exited 0 in **0.473 seconds**, without a retained numeric vulnerability total. Backend tests passed in **27.954 seconds** and the PowerShell verifier in **4.016 seconds**. The frontend reporter recorded **167/167 passing tests in 1,185.5592 ms**; the owned step took **1.267 seconds**. Installed Chrome passed **15/15** with report elapsed **90.420 seconds** and owned step elapsed **91.138 seconds**. Syntax, zero-warning lint, production build and actual cleanup passed; failure-artifact steps were correctly skipped.

The dependent isolated clean-checkout job ran from **16:39:18 through 16:43:55 UTC**, **277 seconds**, and failed only at `backend_tests`. Exact checkout/no-hardlink verification passed in **0.632 seconds**; fresh Python/npm lock installation passed in **30.395/29.988 seconds**; both preservation checks, dependency verification, `pip check`, production audit and syntax passed. The audit exited 0 in **0.623 seconds**. `backend_tests` exited 1 after **73.700 seconds**. Actual cleanup again retained `owned_closed=true`, TCP refusal on 8000/5173, `listener_inventory=verified_no_listeners` and `runtime_files_removed=true`; the cleanup step propagated `previous_check_failed`.

The artifact was `clean-checkout-48107678538-1`, artifact ID `16188064661`, 1,073 bytes, SHA-256 `23f2529996aa6a1d5a6e55c66c065e3e7c187fc1a2c29bbe514504b9a42d7332`, with three-day retention. Its two files were inspected directly in memory: `cleanup-summary.json` is 376 bytes with SHA-256 `be522d61f5002380ba823cd37aadb83534d8cebc36b0d1b6f2da7443d9443994`; `verification-summary.json` is 2,052 bytes with SHA-256 `e37dbc8d028f2b3404deb02d9bad13fcb771f51867eb63967fe39ff7ea959f0b`. They contain only the safe stage/timing/cleanup evidence and no test identity, traceback, assertion, path, environment or raw output. The exact job log agrees.

The inner cycle-2 parser did not add `backend_diagnostics_rejected`, so its strict parsing did not fail. Source inspection identified the remaining evidence gap: `verify-clean-checkout.ps1` launches the inner `run-checks.ps1` through `Invoke-CiNative`, captures all child stdout in `$checks.Output`, reads only the child's sanitized summary JSON, and then removes the owned checkout. The already-sanitized `LMWS_BACKEND_TEST` lines therefore never crossed the outer controller boundary. This is a diagnostic-transport defect, not evidence for changing an application test, assertion, timeout, lock or offline behavior.

AutoLoop cycle 3—the third and final permitted source correction—adds only `Write-CiChildBackendDiagnostics` to that outer controller. It selects the fixed-prefix child records, independently validates exact keys/types/identifiers/count coherence, reconstructs canonical JSON, caps input at 1 MiB/20,000 child lines upstream, output at eight identities plus one summary/1 KiB per line/16 KiB total, and writes only after atomic validation. It forwards no traceback, message, path, URL, environment, provider narrative or other child output. Missing or malformed transport adds only `backend_diagnostics_transport_rejected`; `check_failed_backend_tests`, the child exit, one invocation and cleanup remain unchanged.

The first focused 87-check run reached the new transport case and failed its aggregated test assertion as `backend_diagnostic_transport_or_failure_changed`; a direct PowerShell 5.1 round trip then proved the validator emitted exactly the two canonical safe records. Splitting the test assertion identified `valid_backend_transport_added_warning`; one diagnostic rerun named that warning as the pre-existing mock-only `external_controller_for_base_commit`, expected because the test controller is outside its constructed checkout. The expectation was narrowed to retain that established warning while refusing any transport warning, and the next run passed 87/87. Independent reviews then identified two fail-closed edge cases before publication: a declared total above eight had to require exactly eight retained identities, and array-valued `kind`/`category` could otherwise exploit PowerShell comparison semantics. The validator now requires scalar schema version/kind/category fields and exactly `min(failures + errors, 8)` records. New tests prove 9-to-8 acceptance, 9-to-7/0 atomic rejection, and private array-valued schema rejection. The final focused run passed **89/89**, including valid double-validation/forwarding, raw-narrative exclusion, invalid-transport atomicity, original failure preservation and owned checkout removal. PowerShell 7 and Windows PowerShell 5.1 syntax parsing passed. No backend, frontend, browser, strict, lock-install or audit suite was rerun locally; no provider was contacted and no dependency changed.

Final cycle-3 safety checks passed for **172 files, 51 protected files, eight evidence images, 41 Markdown files and 240 local links**. Read-only/query-only protected-recording inspection retained schema 1, 226 observations/maximum observation ID 226, integrity `ok`, zero foreign-key violations/sidecars and unchanged before/after SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. Both project ports explicitly refused TCP and listener inventory found zero listeners; local `runtime_files_removed=false` only reflects the intentionally present protected ignored recording and is not used as cleanup proof. The workflow, dependency manifests/locks, offline guard and inner runner have no diff. `git diff --check`, empty index and exact five-file scope passed. Before the final correction commit, local/tracking/actual-remote feature refs all remained `31a708c91aa0d4fbaafbcf6dd502df3b9582ec7d`; all main refs remained `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`.

### Fifth and sixth hosted Actions runs and sibling-scratch topology correction

[Windows deterministic checks #5](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48112354941) tested `f036d42b49b0adc59555f49feea4f98fb6fb2218` on `feature/assignment-4-part-2`. The application job ran from 2026-12-08 16:57:34Z through 17:03:05Z and passed checkout, locked runtimes, preservation/installation/`pip check`/production audit, backend, frontend/lint/build, all 15 installed-Chrome cases and cleanup. The dependent isolated job ran from 17:03:07Z through 17:06:54Z. It passed exact checkout and fresh runtime setup, then the isolated verifier failed at its backend phase; the bounded sanitized child evidence identified exactly `test_ci_offline.OfflineBoundaryTests.test_child_environment_reasserts_both_guards_and_preserves_options`. The cleanup command completed its actual ownership/port work and deliberately propagated the prior failure, after which the sanitized artifact was prepared and uploaded.

Direct nested-checkout reproduction showed that the test incorrectly required the effective imported offline guard module to originate from the disposable inner checkout even when an outer controller had already imported and reasserted the same fail-closed guard. Commit `890d8547c8ab2f3ea2be9a27a81dd1da5ba22181` changed only that provenance assertion: it still requires both guard mechanisms, the effective imported guard in the child environment and preservation of existing Python/Node options. No application code, dependency, command, timeout, cleanup or offline rule changed.

[Windows deterministic checks #6](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48355460827) tested that exact commit. Its application job ran from 2026-12-09 16:56:58Z through 17:01:48Z (**290 seconds**) and passed every required stage. The retained summary reports production audit exit 0 in **0.531 seconds**, backend checks in **29.625 seconds**, PowerShell verifier checks in **4.199 seconds**, **167/167** frontend checks with the test reporter at **1264.0257 ms**, lint in **3.770 seconds**, build in **2.332 seconds**, and **15/15** Chrome cases in **99.855 seconds** (**100.694-second** owned step). Actual cleanup passed, and failure-artifact steps were correctly skipped.

The run-6 isolated job ran from 17:01:50Z through 17:05:46Z (**236 seconds**). Exact checkout completed in **0.612 seconds**; fresh locked Python/npm installation completed in **23.919/27.110 seconds**; preservation ran in **4.578/4.462 seconds**; dependency, `pip check`, production audit and syntax passed in **0.230/0.408/0.608/3.103 seconds**; and all backend checks passed in **58.381 seconds**. Only `powershell_verifier_tests` failed, after **2.334 seconds**, so smoke, frontend and browser phases were not started. Final cleanup retained the original `previous_check_failed` result while confirming `owned_closed=true`, `runtime_files_removed=true`, TCP refusal on 8000/5173 and `listener_inventory=verified_no_listeners`. The sanitized artifact `clean-checkout-48355460827-1` was 1,085 bytes with SHA-256 `6fbd712aee4ed75d312f7f5a604a01fc98ab4aa914f3d046ea4bd982eabf3f87`; its cleanup and verification summaries had SHA-256 `2f89049ce2a22cfa6082f66e97f880969a5c6f5daeb749d8acf6c16e73f545e9` and `fe34e9d512db691a86d77b7cf3cf3217ec20b4a70ba0a7f3053c4413d6909398`.

The exact external-controller reproduction established the relevant ancestry: the old controller created the selected checkout as `<owned-run-root>/checkout` and then set `LMWS_CI_TEMP_ROOT` to `<owned-run-root>`, so the configured disposable parent contained the checkout. A later verifier operation correctly refused that relationship. `scripts/ci-common.ps1` and its `disposable_parent_refused` protection remain unchanged. The narrow correction creates a token-marked `<owned-run-root>/scratch` sibling after validating the checkout, proves that checkout and scratch are unequal and contain neither one another, and sets only `LMWS_CI_TEMP_ROOT` to that scratch directory for the child. Existing `TEMP`/`TMP` values are not redirected. The controller restores the exact previous override and still removes only the separately token-marked top-level run root in its existing verified `finally` cleanup.

Focused regression coverage now proves the valid sibling topology and paths with spaces, rejects scratch-containing-checkout, checkout-containing-scratch and equality, requires exact run-root/scratch marker tokens and ordinary non-reparse directories, accepts separator-bounded common-prefix siblings, keeps nested child disposables below scratch/outside checkout, refuses cleanup at the root boundary, preserves an adjacent sentinel and restores the exact prior environment. PowerShell 7 and Windows PowerShell 5.1 syntax parsing passed. The native verifier suite passed **96/96**. A patched external-controller/inner-checkout reproduction also passed all 96 checks, reported a common parent and valid scratch marker, exposed only scratch as `LMWS_CI_TEMP_ROOT`, and removed the owned root.

The focused offline/CI matrix passed **51 Python tests in 5.047 seconds** and **40 Node tests in 1465.1439 ms**. A disposable provisional commit `947aa803a43dc70986107e720e8c07b77c299cde` containing exactly the two script changes then passed the complete clean-checkout verifier: independent checkout, fresh Python/npm installation, preservation, dependency/`pip check`/production audit, syntax, backend and verifier suites, synthetic/missing-replay and restart-persistence checks, frontend checks, zero-warning lint, build, and **15/15 installed-Chrome cases**. The browser report elapsed **172.338 seconds** and its owned step **174.064 seconds**. Final cleanup confirmed owned closure, TCP refusal/zero listeners on 8000/5173 and removed runtime files; the provisional root was removed. At that point this was local qualification only and the topology correction's hosted workflow remained pending. Run #7 below subsequently tested that correction and exposed the separate verifier-runtime defect; no hosted pass, merge, report/video finalization or main change is claimed.

Final pre-publication safety checks passed for **172 files, 51 protected files, eight evidence images, 41 Markdown files and 241 local links/anchors**. All **40 Python**, eight direct Node and **133 applicable Node** locks matched; syntax passed for **67 Python and 35 JavaScript files**; `pip check` reported no broken requirements; ESLint passed with zero warnings; and Vite 7.3.8 built 33 modules into a uniquely owned disposable output directory that was then removed. The protected original remained schema 1 with 226 observations, integrity `ok`, zero foreign-key violations/sidecars and SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. The separate historical evidence remained schema 2 with 250 historical candles, integrity `ok`, zero foreign-key violations/sidecars and SHA-256 `82bb13ac528f3e8e8b4ad3231f6ae7f7647abcc89ddc245e2189e1527f2f7a0c`. The established cleanup probe reported owned closure, `ConnectionRefused` and verified zero listeners on 8000/5173, runtime cleanup true, zero matching owned processes and zero owned temporary roots. The index remained empty and the exact review scope was five files: the controller, its verifier tests and the three required evidence documents. Local, tracking and actual-remote feature remained `890d8547c8ab2f3ea2be9a27a81dd1da5ba22181`; local, tracking and actual-remote main remained `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`. No dependency, lock, application, workflow, inner runner, offline guard or provider behavior changed.

### Seventh hosted Actions run and selected-checkout runtime correction

[Windows deterministic checks #7](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48365799291) tested topology commit `438703c1f55451f7243ff4595b3fdddd43e5ce5d` on `feature/assignment-4-part-2` and ended in failure. The application job ran from 2026-12-09 17:46:54Z through 17:51:11Z (**257 seconds**) and passed every required stage. Its retained summary records production-audit exit 0 in **0.450 seconds**, backend checks in **24.058 seconds**, PowerShell verifier checks in **3.785 seconds**, **167/167** frontend checks with reporter duration **1,159.276 ms** and owned-step duration **1.234 seconds**, zero-warning lint in **2.952 seconds**, production build in **1.917 seconds**, and **15/15** installed-Chrome cases with report/owned durations **85.776/86.450 seconds**. Actual cleanup passed and failure-artifact steps were correctly skipped.

The dependent isolated job ran from 17:51:13Z through 17:56:28Z (**315 seconds**). Exact no-hardlink checkout passed in **0.531 seconds**; fresh locked Python/npm installation passed in **26.354/53.461 seconds**; preservation, dependency, `pip check`, production audit and syntax passed in **3.794/0.203/0.356/0.539/2.556 seconds**; and all backend checks passed in **92.285 seconds**. Only `powershell_verifier_tests` failed, after **2.211 seconds**, so smoke, frontend and browser phases were not started. Final cleanup preserved `previous_check_failed` while confirming `owned_closed=true`, `runtime_files_removed=true`, TCP refusal on 8000/5173 and `listener_inventory=verified_no_listeners`. The uploaded artifact `clean-checkout-48365799291-1`, artifact ID `16313039739`, is 1,091 bytes with SHA-256 `11231d99f5fb821c289286d86e6c76ed602602aec17ebf2d79e0c89ba5f74060`; its cleanup and verification summaries have SHA-256 `868f1d7a6cf54b43fbc7d08615db18586a8b7c686087bd28ff67e44327b1fd37` and `c1a16b732443b750a1890edfb03994560495db72aefd5941d231f1bf790c66f9`.

The exact external-controller reproduction failed consistently twice at verifier case `browser progress validates its schema and current run context`. The then-current `scripts/tests/verifier-tests.ps1:251` constructed `$realPython` below `<controller>`, while the fresh locked interpreter existed only at `<selected-checkout>/backend/.venv/Scripts/python.exe`; controller and checkout were separate owned repositories and checkout/scratch were valid siblings. Process creation therefore threw fixed code `owned_process_create_failed` from `scripts/owned-process.cs:127` before the browser-report assertion ran. The two complete verifier attempts exited 1 after **5.348/4.003 seconds**, each with 25 preceding passes. Their raw stdout/stderr remain only in an ignored uniquely owned diagnostic directory and are not part of this change.

The narrow correction changes only `scripts/tests/verifier-tests.ps1` before evidence documentation. It resolves the selected project from the actual working directory before any test doubles replace Git or cleanliness helpers; requires that directory to be its exact Git top level; validates the selected commit and the workflow commit when present; applies the existing full source/lock validation to an external selected checkout; and constructs only the expected selected-root `backend/.venv/Scripts/python.exe`. The selected root and every runtime path component must exist with the correct directory/file type, remain inside the selected checkout and contain no reparse point. The existing locked-runtime validator runs before report validation. Controller-root sanitizer fixtures remain controller-root fixtures, the ordinary co-located case remains supported, and no controller-venv fallback exists. A direct negative probe with a valid outer venv and missing inner venv stopped at `selected_python_unavailable`.

PowerShell 7.7.0 and Windows PowerShell 5.1 syntax parsing passed. The same-root verifier suite passed **97/97**; the exact run-7 external-controller topology then passed all **97/97** checks twice, exit 0 in **13.713/10.445 seconds**, with owned closure, empty marked scratch directories, removed owned roots and no controller venv. The guarded focused matrix passed **51/51 Python tests in 4.239 seconds** and **40/40 Node offline/reporter tests in 1,256.701 ms**. A disposable provisional candidate commit `47aa59f37ac796a3918253ed9a84e9fef973d96f`, containing only the verifier correction, passed the complete clean-checkout verifier in **500.421 seconds**: exact independent checkout, fresh locks, preservation, dependency/`pip check`/production audit, syntax, backend and 97-case verifier suites, generated persistence, 167 frontend checks, zero-warning lint, build and **15/15** installed-Chrome cases. The browser report/owned step took **174.866/176.723 seconds**. Final cleanup confirmed owned closure, runtime-file removal and no listeners on 8000/5173.

The pre-documentation safety gate passed for **172 files, 51 protected files, eight evidence images, 41 Markdown files and 241 local links/anchors**; all 40 Python/eight direct Node/133 applicable Node pins and 67 Python/35 JavaScript syntax checks matched. `pip check`, zero-warning ESLint, a 33-module disposable Vite build and `git diff --check` passed. The post-documentation gate passed with **242 local links/anchors**. Read-only database checks retained schema 1/226 observations and schema 2/250 historical candles, integrity `ok`, zero foreign-key violations and no sidecars; hashes remained `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8` and `82bb13ac528f3e8e8b4ad3231f6ae7f7647abcc89ddc245e2189e1527f2f7a0c`. Ports 8000/5173 refused TCP with verified zero listeners, and the final inventory found zero matching owned processes and zero owned system-temp roots. Application code, dependencies/locks, workflow, assertions, offline guards, deadlines, process ownership and cleanup rules have no diff. At that pre-publication stop this remained local qualification; no hosted pass, merge, report/video finalization or main modification was claimed.

### Eighth hosted Actions run and first complete hosted pass

[Windows deterministic checks #8](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48378968522) tested correction commit `df82bf94c317ba6f65c00b6771246978713c8790`, subject `Fix verifier runtime lookup in external checkout`, on `feature/assignment-4-part-2`. GitHub reports the workflow completed successfully. Every step in both required jobs passed; failure-summary preparation/upload were correctly skipped and the run has no artifacts.

The application-job log spans 2026-12-09 18:51:57.7286429Z through 18:58:25.4533385Z, **387.725 seconds**. Fresh Python/npm lock installation passed in **19.995/4.440 seconds**; dependency verification and `pip check` passed in **0.235/0.401 seconds**; and the official-registry production audit exited 0 in **0.699 seconds**. Backend tests passed in **35.217 seconds** and the PowerShell verifier in **5.578 seconds**. The bounded reporter recorded **167/167** frontend checks in **1,573.5076 ms**; its owned step took **1.668 seconds**. Zero-warning lint and build passed in **3.289/2.833 seconds**. Installed Chrome passed **15/15** with zero report errors, report elapsed **117.564 seconds** and owned-step elapsed **118.593 seconds**. Final cleanup retained `owned_closed=true`, `runtime_files_removed=true`, TCP refusal on 8000/5173 and `listener_inventory=verified_no_listeners` with no warnings or failure code.

The dependent isolated-job log spans 18:58:30.5565006Z through 19:06:10.9143876Z, **460.358 seconds**. Exact independent no-hardlink checkout passed in **0.643 seconds**. Fresh Python/npm lock installation passed in **27.175/29.682 seconds**; dependency verification, `pip check`, production audit and syntax passed in **0.259/0.466/0.716/3.038 seconds**. Backend tests passed in **83.964 seconds**, and the previously failing PowerShell verifier passed in **6.540 seconds**. Generated smoke/persistence, frontend checks, second syntax, zero-warning lint and build all passed; their retained durations were **1.642/2.312/1.533/1.787/3.085/4.371/11.609 seconds**. Installed Chrome passed **15/15** with zero report errors, report elapsed **151.515 seconds** and owned-step elapsed **152.767 seconds**. Final cleanup again confirmed owned closure, runtime removal, TCP refusal and verified zero listeners on both project ports, with no warnings or failure code.

Run #8 establishes the first complete hosted pass for the source correction while retaining runs 1-7 as failed historical evidence. It does not modify main and does not authorize merge, final report/video work or Canvas submission. The next authorized step is the documentation-only commit `Record successful hosted Windows CI`; the workflow it triggers must also pass both jobs and cleanup before the final feature HEAD is ready for review.

### Ninth hosted Actions run and accepted prior final head

[Windows deterministic checks #9](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48383266592) tested documentation commit `006c51296ae6d5f431f048319e381ef4f8f14afc`, subject `Record successful hosted Windows CI`, on `feature/assignment-4-part-2`. Both required jobs completed successfully; failure-summary steps were correctly skipped and the run has zero artifacts.

The application log span was **259.209 seconds**. It passed fresh locked setup, `pip check`, production audit exit 0, backend and PowerShell checks, **167/167 frontend checks**, zero-warning lint, production build, **15/15 installed-Chrome cases**, and final cleanup. The isolated committed-files-only log span was **379.521 seconds** and again passed exact checkout, fresh locks, audit, backend, PowerShell, **167/167 frontend checks**, lint/build, **15/15 Chrome cases**, and cleanup. Both jobs retained owned closure, TCP refusal and verified zero listeners on ports 8000/5173. Run #9 established the accepted feature baseline used for the later final report/video preparation; it did not modify main.

### Tenth hosted Actions run and saved-candlestick source acceptance

The final video review identified one genuine presentation blocker: the immutable saved Yahoo OHLC rows and saved SMA decisions were available in the historical evidence database, but the actual Vue backtest view did not render that historical candlestick/SMA/crossover evidence. The narrow correction adds a bounded read-only `GET /api/backtests/{run_id}/candles` page bound to the selected run/dataset, preserves exact decimal strings, and supplies finite display coordinates. Vue validates completed candles and `timestamp < end <= available`, joins each saved decision to its immutable candle without recalculating the SMA or signal, and renders the chart only for the verified Yahoo historical dataset. Constructed datasets retain constructed labeling and do not receive the Yahoo chart. Existing trading/accounting engines, application startup, dependency locks, offline guards, assertions, deadlines, provider behavior and cleanup are unchanged.

Focused local verification passed all **40 affected backend tests**, **168/168 frontend checks**, both saved-historical browser cases, zero-warning ESLint and the production build. The final browser cases verified the actual canvas, source/static labels, SMA 5/20, both crossover directions, completed-candle/later-open wording, rendered-marker counts, chart recreation across selection changes, and absence of the Yahoo chart for constructed data. The read-only source review found no application write path or provider URL.

Commit [`51f74810b4249a23e0723701a6a924c1696dcd36`](https://github.com/srinidhid2004-design/live-market-workstation/commit/51f74810b4249a23e0723701a6a924c1696dcd36), subject `Add saved historical candlestick evidence`, contains exactly that nine-file source/test correction. [Windows deterministic checks #10](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48495159547) tested the commit and completed successfully. Both required jobs passed every required stage; failure-summary preparation/upload steps were skipped and the run has zero artifacts.

The application-job log spans 2026-12-10 07:23:05.1427105Z through 07:28:32.9773105Z, **327.835 seconds**. Fresh Python/npm lock installation passed in **20.036/4.775 seconds**; `pip check` and the production audit passed with exit 0 in **0.411/0.598 seconds**. Backend and PowerShell verification passed in **35.759/5.495 seconds**. It then passed **168/168 frontend checks in 1,612.0165 ms**, zero-warning lint in **4.206 seconds**, production build in **2.691 seconds**, and **15/15 installed-Chrome cases**. The Chrome report elapsed **115.436 seconds** and its owned step **116.460 seconds**. Final cleanup recorded `owned_closed=true`, `runtime_files_removed=true`, `tcp_refused=[8000,5173]`, and `listener_inventory=verified_no_listeners`.

The dependent isolated-job log spans 07:28:38.2122710Z through 07:35:25.8767286Z, **407.664 seconds**. Exact committed-files-only no-hardlink checkout passed in **0.621 seconds**. Fresh Python/npm lock installation passed in **28.521/34.190 seconds**; `pip check` and the production audit passed with exit 0 in **0.459/0.655 seconds**. Backend and PowerShell tests passed in **66.512/6.314 seconds**; frontend checks, zero-warning lint and production build passed in **1.735/3.656/2.980 seconds**. Installed Chrome passed **15/15**; its report elapsed **125.590 seconds** and its owned step **126.652 seconds**. Cleanup recorded the same owned closure, removed runtime files, TCP refusal and verified zero listeners. Run #10 is the hosted acceptance for the assessed implementation source.

## Assignment 4 Part 2 final silent demonstration and submission report

The final 45.8-second silent recording uses four actual Vue application tabs. The historical indicator view reads the immutable saved real Yahoo AAPL daily dataset and visibly shows **250 candlesticks**, **250 saved decisions**, **SMA 5/20**, **8 upward and 9 downward crossover markers**, and the labels **Yahoo Finance historical snapshot** and **Static snapshot — not live**. Completed-candle and later-open/no-lookahead wording remains visible. This is static saved historical evidence, not a live stream or point-in-time historical receipt reconstruction.

The Paper Account view uses a disposable constructed known-accounting fixture prepared through the actual Vue controls and copied for read-only display. It shows five P&L snapshots, three simulated orders, three fills, cash/equity **1025.00**, realized P&L **25.00**, unrealized P&L **0.00**, and zero shares. This constructed input establishes known accounting behavior; it is not vendor market evidence. The saved historical-backtest views show the immutable run's SMA 5/20 settings, **16 simulated trades**, final equity **9733.00**, return **-2.669999694824222%**, maximum drawdown **6.751206%**, and all **250 equity/drawdown points**. Every account, order, fill, P&L result and backtest is simulated; there is no broker or real order.

The first four-tab launcher attempt stopped before recording readiness with `video_browser_arrange_failed`: the ignored arranger still expected the earlier button label `Load more saved historical candlesticks` after the truthful generic label became `Load more saved immutable candlesticks`. Its failure handler removed the exact Chrome profile, service processes and uniquely owned root and left both ports closed. The ignored-only locator was corrected; no tracked source, assertion, deadline or safety boundary changed. The final launch then returned `ready_for_silent_recording`, arranged all four tabs, and its exact `Stop` action returned `cleaned`.

Final launcher evidence recorded zero browser console/page errors, browser external requests, Python external attempts, application-provider requests, write HTTP attempts, historical-database writes, broker connections and AI-provider connections. The saved historical database was opened read-only. Cleanup preserved the disposable fixture until deletion, removed the uniquely owned root and exact service/Chrome process trees, released ports 8000/5173 with verified zero listeners, and left no active pointer or error log. The protected original remained SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`; the saved historical database remained `82bb13ac528f3e8e8b4ad3231f6ae7f7647abcc89ddc245e2189e1527f2f7a0c`; neither had a journal, WAL or SHM sidecar.

The initially supplied export was rejected before merge after independent Windows and Chrome metadata measured 136.3 seconds, outside the required 30-60-second range. The compliant replacement is [finaldemo4.2.mp4](https://drive.google.com/file/d/1sIGHZ32LG2VjqWnPzBfXDxUvLDTaL6MC/view?usp=sharing). An unauthenticated cookie-free request to its public share page returned HTTP 200; cookie-free public content retrieval returned HTTP 200, content type `video/mp4`, filename `finaldemo4.2.mp4`, and declared length 52,533,026 bytes. The downloaded length matched, its SHA-256 was `45df8513f34e69621ec5caac3d6f565f9935756ae2ebe6b3b9483a6cc7687381`, and installed Chrome measured exactly **45.8 seconds**, within the required range. The uniquely owned verification copy was removed. The [Assignment 4 Part 2 report at its merged main commit](https://github.com/srinidhid2004-design/live-market-workstation/blob/659a77b8c610b1f916aed5e661f696d1c4fc4d50/report.md) links the public repository, assessed source commit, hosted source workflow, implementation/evidence documents and video. The corrective documentation commit, its required hosted workflow, the authorized no-fast-forward merge and the main-branch workflow remain pending at documentation time. Canvas upload remains a manual student action and is not performed here.

## Prompt 10A minimum integrated Part 4.3 core

### Starting state and dependency check

Local `main`, `origin/main` and the actual remote all resolved to `659a77b8c610b1f916aed5e661f696d1c4fc4d50`, with an empty index and clean tracked worktree. Branch `feature/assignment-4-part-3` was created at that exact commit. Windows reported the locked Python 3.14.7 and Node v24.20.0 runtimes; installed `httpx` was 0.28.1. The existing Python and Node manifests/locks were reused unchanged. Official OpenAI documentation was checked for Responses strict JSON-schema output, Base64 image input and the server-mediated browser WebRTC flow through the Realtime calls endpoint. No provider request was made.

The complete student prompt was saved at [prompts/10a-part-4-3-minimum-integrated-ai.md](../prompts/10a-part-4-3-minimum-integrated-ai.md), with only the private repository path replaced by `<project-root>`. The workflow push filter now includes exactly `feature/assignment-4-part-3`; existing main/Part 2/PR/manual triggers, permissions, jobs, deadlines, offline guards and cleanup remain unchanged.

### Implemented contract

`create_app` now composes an injected AI provider with the existing optional backtest and paper stores. Default startup uses an unavailable adapter and does not read `OPENAI_API_KEY`. The fake adapter is deterministic and inspectable. The explicitly selected live adapter uses one direct Responses request per decision, strict `buy`/`sell`/`hold` JSON schema, bounded output/timeouts, no automatic decision retry and fixed refusal/incomplete/timeout/unavailable/invalid codes. It uses separately configured response, vision and realtime model names rather than claiming an organization model is available.

The model context selects only a completed decision/candle from a verified saved AAPL Yahoo historical 1d run with SMA 5/20. It includes curated timestamps/fingerprints and the current simulated account values/versions and receives a canonical version. The checked cycle validates that version before and after the model call, fixes one share, enforces crossover agreement and cash/position/pending rules, then reuses `PaperStore.basis` and `PaperStore.action`. Existing request hashes, position/context versions, pending-order checks, atomic accounting and next-eligible-observation fill remain authoritative. Chat, chart vision and audio have no mutation route. Skips/latest result and six chat pairs are deliberately bounded in process memory; accepted orders/fills remain in the existing ledger.

The Vue assistant shows mocked/live/unavailable/connecting/connected/failed states, exact sanitized context, model result, SMA signal, validation/action/skip, and resulting account state. Chat shows bounded grounding/history. Vision calls Lightweight Charts `takeScreenshot(true, false)`, previews the actual PNG and shows the server-computed image identity/metadata plus interpretation. Audio requests the microphone only after Connect; mocked mode returns a local transcript, while live mode creates WebRTC/data-channel state and exchanges SDP only through the backend. Disconnect, failure and unmount stop tracks and close the peer. All panels retain the conspicuous simulated/no-broker labels.

### Focused checks and bounded corrections

The final focused backend invocation passed **7/7 tests in 7.880 seconds**. It verified valid buy/hold/sell strict parsing, malformed/schema-invalid/refused/incomplete/timeout failures with one call and no retry, explicit live/key/model gating, an explicitly labeled injected historical-provider fixture, crossover disagreement skip, stale version without provider call, invalid/timeout skip, explicit duplicate-request skips before and after the original fill, and a pending BUY that remained unfilled until the next constructed observation. The fixture is deterministic provider-shaped input, not proof of a Yahoo receipt; the ignored live helper uses a disposable copy of the separately protected saved real Yahoo database. Chat, valid PNG bytes and forced audio failure left account/order/fill evidence unchanged. The default app stayed unavailable without a provider operation.

The final frontend helper checks passed **3/3 in 162.977 ms**. They verified server-derived selection, actual chart screenshot invocation with overlays/no crosshair, strict capture failure, recognized transcript event projection, printable content and the 2,000-character per-entry bound.

The focused installed-Chrome case used three bounded correction cycles. Attempt 1 reached the application but found no chart canvas because the empty constructed execution stream had no display row. The fixture was changed to reveal one owned local observation. Attempt 2 reached the bot result and exposed an ambiguous test locator because both validation and action truthfully read `skipped`; the assertion was scoped to the Action field. Attempt 3 exposed the existing display convention `1000.00` rather than the test's `$1,000.00` expectation and showed that the just-revealed minute was still forming; the assertion was corrected and fixture evaluation moved one minute later without changing the saved observation. The final run passed **1/1 in 11.8 seconds** (15.523-second owned invocation).

That browser case visibly exercised deterministic HOLD/skip, bounded grounded chat, an actual rendered-chart PNG preview and fake vision interpretation, retirement of a delayed microphone promise after Disconnect, a successful mocked user/assistant audio transcript, and a separately forced audio failure. Three fake microphone tracks were stopped: the late retired stream, the successful session and the failed session. Cash, quantity and position version matched their starting values, and orders/fills remained empty. Provider capability order was exactly decision, chat, vision, audio, audio; the retired pre-session path made no provider call. Page/console errors, external browser requests and Python external attempts were all zero; the backend and port cleanup completed.

### Complete local gate and correction record

The first complete backend gate exposed only the explicit OpenAPI inventory assertion: seven newly reviewed `/api/ai` routes were present but not yet listed. The exact route set and method total were extended without changing a route or deadline. The focused case then passed. After the final duplicate-response correction, the fresh complete backend gate passed **360/360 tests in 78.371 seconds**, **97/97 PowerShell verifier cases in 11.222 seconds**, default synthetic/replay absence, generated persistence seed/restart, syntax and cleanup. One intermediate rerun correctly retained the earlier failed summary as `previous_check_failed`; only the two ignored local summary JSON files were removed before the standalone green record.

The first complete 16-case browser gate exposed two compatibility effects from mounting the assistant in every view: its notice duplicated an existing global `status` landmark, and a local `/api/ai/status` request ran during page load inside test fixtures that intentionally reject unexpected routes. Provider discovery was deferred until the user's first assistant action, and the duplicate role was removed while retaining `aria-live`. A focused AI/connection/replay regression set passed **6/6 in 44.8 seconds**. Three reporter I/O entries in that first run were caused by a concurrent diagnostic read of the Windows checkpoint file; no reporter source was changed, and the checkpoint was not read during the final run.

The fresh frontend gate passed **171/171 checks in 1.579 seconds**, project syntax, zero-warning ESLint in 4.918 seconds and the 36-module production build in 3.390 seconds. The final full installed-Chrome run passed **16/16 in 223.304 seconds** under the unchanged 300-second global deadline, with zero reporter errors and the new AI spec/fixture included in the six-file harness identity. The final runner confirmed owned process closure, runtime-file cleanup, TCP refusal and verified zero listeners on ports 8000/5173.

`check-project.py --mode all --include-untracked` passed across **183 candidates**, **51 protected identities**, **42 Markdown files/265 local links**, 40 Python pins, 133 applicable Node pins, 73 Python syntax targets and 38 JavaScript syntax targets. The protected Part 4.1 recording remained SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`; the saved Part 4.2 historical database remained `82bb13ac528f3e8e8b4ad3231f6ae7f7647abcc89ddc245e2189e1527f2f7a0c`; neither had a journal, WAL or SHM sidecar. The ignored secure helper remained untracked and parsed under PowerShell 5.1. At the Prompt 10A checkpoint, live OpenAI text/vision/audio behavior remained unverified and required the ignored secure launcher plus separately supplied available model names. No Yahoo, OpenAI, AI-provider or broker request occurred during implementation or automated verification. Commit, push and hosted workflow evidence remained pending at that checkpoint.

## Prompt 10B bounded live OpenAI verification

### Stopped diagnostic pass and narrow correction

The first authorized live pass made one upstream decision request, one chat request, one vision request and four Realtime session requests. The decision returned successfully. The chat and vision providers returned bounded useful text containing ordinary line breaks, but the local adapter rejected it because its free-form validator used `str.isprintable()`. The Realtime endpoint returned valid SDP with HTTP 201 Created, but the adapter incorrectly accepted only HTTP 200. One intended audio action unexpectedly reached the local audio route four times before the failure was understood. The run stopped, retained only sanitized application errors, published no evidence and completed owned cleanup. No model replacement or diagnostic provider request occurred.

The correction is limited to these observed compatibility boundaries. Chat and vision accept nonblank text of 1–2,000 characters containing printable characters plus LF or CRLF, while rejecting bare CR and every other control; the strict structured decision path remains single-line. The provider request helper keeps HTTP 200 as its default and the Realtime SDP path explicitly accepts only 200 or 201, so 202, 204, every other non-2xx/2xx status, malformed SDP and oversized output still fail closed. No application action rule, timeout, dependency, offline boundary, cleanup requirement or decision schema changed.

Deterministic browser coverage then proved the one-click lifecycle before another live call. While a microphone promise was pending, Connect was disabled and a programmatic repeated click created no route/provider request; Disconnect plus the late microphone resolution stopped its track and still created no request. One deliberate successful Connect created exactly one frontend `/api/ai/audio/session` request, one backend route invocation and one fake-provider request. Disconnect created no extra call. A second isolated successful Connect used the application's keyed `Open replay` unmount and likewise created exactly one of each; unmount added none and stopped the track. The focused lifecycle case passed **1/1 in 8.0 seconds**, the complete assistant spec passed **2/2 in 14.7 seconds**, provider/route checks passed **11/11 in 4.811 seconds**, and assistant-view helpers passed **3/3 in 173.3108 ms**. Page, console and external-request errors were zero.

The first corrected launcher invocation exited before the key prompt: `git diff --check` wrote non-failing LF-to-CRLF notices to stderr, and PowerShell 5.1 promoted them to `NativeCommandError` under Stop error handling. No key was entered and no provider request occurred. The ignored helper was corrected only to suppress that non-failing stderr while checking Git's exit code and restoring the prior error preference; it passed PowerShell 5.1 syntax and remained ignored/untracked.

### Final corrected live acceptance

The corrected pass used `gpt-6.2-sol` for decision, chat and vision and `gpt-realtime-2.1` for audio. Exactly one successful application POST reached each of `/api/ai/bot-cycles`, `/api/ai/chat`, `/api/ai/vision` and `/api/ai/audio/session`, with no automatic retry. Each produced exactly one corresponding upstream request. Together with the stopped diagnostic pass, Prompt 10B's cumulative upstream totals are therefore **two decision, two chat, two vision and five Realtime requests**; the final accepted pass itself is exactly one of each.

The live checked cycle returned `hold` with confidence `0.94`. Its immutable saved Yahoo Finance historical AAPL daily context used the completed 2025-12-31 candle: close `271.8599853515625`, SMA 5 `273.18199462890625`, SMA 20 `275.472497558593755`, side below/below and crossover `none`. Application validation/action were `skipped` with reason `model_hold`. The disposable simulated account remained cash `1000.00`, position `0 AAPL`, realized P&L `0.00` and unrealized P&L `0.00`; there was no order, broker or real-money action.

The one grounded chat answer referred only to the supplied saved Yahoo historical SMA facts, simulated account and existing one-share/account safety rules and did not invent a live market fact. The one vision request used actual rendered PNG bytes from the Vue chart. That separately labeled chart is the helper's constructed one-minute execution view, not the saved Yahoo daily evidence; its single visible `100.00` mark was truthfully insufficient to establish a 5/20 relationship, crossover or trend, and vision caused no account change. The saved Yahoo context, constructed execution pixels and simulated account evidence remain deliberately distinct.

The student manually clicked Connect once, allowed the microphone and asked, “What is the current AAPL SMA signal, and is any real money involved?” The Realtime session connected, accepted microphone input and returned audible assistant speech. The student confirmed the audio worked excellently. The visible assistant transcript described the saved AAPL price below both averages, 5-day below 20-day, no crossover, a HOLD/no-position result and an all-cash simulated account. The captured UI supplies equivalent connected/microphone evidence but does not show a user transcript. After capture, one Disconnect returned the UI to `Session: disconnected` and `Microphone: off`; microphone tracks stopped and raw audio was not retained. Sanitized backend error-line count was zero.

Provider usage/cost was not retained and was not queried because another provider request was outside authorization. The pass made no Yahoo request, broker connection, web search, file upload or other provider request.

### Sanitized evidence, cleanup and publication boundary

The [decision/chat/vision evidence](evidence/10b-live-ai-decision-vision.png) is 830×844, SHA-256 `5514c997062ae219e77af03609a3a516ba73e061a4cc126c75ea4db929b47509`, with PNG filesystem metadata time `2026-12-10T12:45:05.880Z`. The [audio evidence](evidence/10b-live-ai-audio.png) is 830×554, SHA-256 `32efd6ea851836e5cb12c90c5dc98fcf038ddd2e0f6b9a5b59964bea4013f214`, with metadata time `2026-12-10T12:43:50.723Z`. These are file-save times, not provider-call timestamps. Both contain only ordinary PNG color/resolution metadata and were visually checked for the real Vue application and absence of keys, private paths, browser chrome/developer tools, raw headers/cookies/payloads, unrelated tabs and personal information.

After the student pressed Enter, the launcher's `finally` cleanup closed its owned backend/frontend trees, removed the disposable database/root, cleared live key/model variables and retained no raw capture or secret-bearing request/response log. Ports 8000 and 5173 had zero listeners. The protected Part 4.1 recording remained SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`; the saved Part 4.2 historical database remained `82bb13ac528f3e8e8b4ad3231f6ae7f7647abcc89ddc245e2189e1527f2f7a0c`; neither gained a journal, WAL or SHM sidecar. The key was absent from environment, owned process command lines, files, logs, screenshots and the Git diff.

Final current-tree verification passed **11/11 provider/route tests in 6.235 seconds**, `pip check`, **3/3 assistant-view helpers in 98.6535 ms**, zero-warning ESLint, the 36-module production build in 2.00 seconds, and the complete assistant browser spec **2/2 in 18.1 seconds**. The first backend command at this final checkpoint mistakenly repeated the `backend` directory in its executable path and did not run; it was discarded as evidence and the corrected command produced the passing 11-test result. The first preservation pass identified one stale README link to the superseded Prompt 10A handoff heading; only that local link was advanced to the Prompt 10B handoff, after which `check-project.py --mode all --include-untracked` passed **186 candidates, 51 protected identities, 10 PNGs, 43 Markdown files/273 local links, 40 Python pins, 133 applicable Node pins, 73 Python syntax targets and 38 JavaScript syntax targets**. That check also passed the repository credential/private-path scan and canonical protected identity checks. Windows PowerShell **5.1.26100.10248** parsed the ignored helper with zero syntax errors; it remained ignored and untracked. `git diff --check` exited 0 with only four non-failing line-ending notices.

Prompt 10B source/tests/evidence/documentation were published as commit `0f3d8cb95466d269f9485842b947134da8109497`, subject `Record live Part 4.3 AI evidence`, on `feature/assignment-4-part-3`. Main remained unchanged; merge, final report/video work and Canvas submission remained outside this checkpoint.

### Hosted run #16 range transient and full-suite inventory correction

[Windows deterministic checks #16](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48551353319) tested exact commit `0f3d8cb95466d269f9485842b947134da8109497`. Checkout, locked runtimes, preservation, fresh installation, `pip check`, production audit, backend/PowerShell checks, 171/171 frontend checks, syntax, zero-warning lint and production build all passed. The Chrome report ran 17 tests in 133.361 seconds and passed 16, including both Prompt 10B AI cases. The sole failure was `saved Range 2 and Range 3 survive refresh and reject a zero window without replacing valid output`: `frontend/tests/range-configurations.spec.js:68` expected three table rows, received zero for 14 polls over the unchanged 5,000-ms assertion bound. The failed test lasted 5.982 seconds. The installed-Chrome step lasted 134.382 seconds.

The downloaded sanitized artifact ZIP was inspected in memory and not retained. Its SHA-256 was `486ac9674e81747b62759cd04d77482a07c28d864af78d17153c5f2c3ec97817`. It recorded exact tested commit/context, a healthy owned `tests.range_fixture:create_range_test_app` backend with both offline guards, no spawn error or overlap, and no active test/step after completion. The next independent test in the same specification passed the same initial history/configuration/value sequence. Cleanup recorded `owned_closed=true`, `runtime_files_removed=true`, TCP refusal on 8000/5173, `verified_no_listeners` and no warning; its step retained the browser failure as `previous_check_failed`. The dependent isolated job was correctly skipped.

One preliminary local command used a Windows backslash as Playwright's file regular expression, selected no tests and left zero ports/roots; it is not counted as verification. Two corrected, separate installed-Chrome invocations then ran only `range-configurations.spec.js` from independently clean owned state with the tracked Python/Node offline guards and no live key/model environment. Both passed 2/2, in 17.3 and 15.9 seconds of Playwright-reported time (17.791 and 16.431 seconds owned elapsed), with zero starting/ending `range-smoke-*` roots and zero port listeners. The hosted row-count failure is therefore classified as a non-reproduced transient. No range source, fixture, functional assertion, expected row count, five-second assertion bound or other browser deadline changed.

Source inspection found a separate deterministic CI defect that made a no-source rerun invalid: Prompt 10B added a second assistant browser case, raising the complete suite from 16 to 17, while `scripts/run-checks.ps1` still selected 16 and `Assert-CiBrowserPassed` accepted only 5 or 16. A successful 17/17 unchanged rerun would therefore fail `browser_report_incomplete`. The narrow correction changes only the complete-suite invariant to exactly 17 in `scripts/ci-common.ps1`, `scripts/run-checks.ps1` and the constructed verifier report. The focused five-case mode remains exactly five; incomplete, failed, provenance-mismatched and focused-as-full reports still fail.

Post-correction checks passed **97/97 PowerShell verifier cases**, **171/171 frontend checks in 1.698 seconds**, zero-warning ESLint, the 36-module build in 1.55 seconds and the exact range specification **2/2 in 21.3 seconds** (21.962 seconds owned elapsed). Preservation/dependency/link/privacy/syntax checks passed across 186 candidates, 51 protected identities, 10 PNGs, 43 Markdown files/273 local links, 40 Python pins, 133 applicable Node pins, 73 Python files and 38 JavaScript files. The exact range rerun began and ended with no owned range root, no project-port listener and no live key. No OpenAI, Yahoo, broker or other application-provider call occurred.

### Hosted run #17 complete Part 4.3 source acceptance

[Windows deterministic checks #17](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48554523525) tested exact commit `58cae98c58e00edbf66802b1df9a8f995701df5d`, subject `Fix complete browser suite inventory`, on `feature/assignment-4-part-3`. The run started at `2026-12-10T13:16:55Z`, completed at `2026-12-10T13:29:15Z`, and concluded `success` on its first attempt.

The Windows application job passed from `13:16:58Z` through `13:22:37Z` (5 minutes 39 seconds). Exact checkout, locked CPython/Node setup, preservation, fresh installation, `pip check`, production audit, backend/PowerShell checks, **171/171 frontend checks in 1597.993 ms**, syntax, zero-warning lint, production build and the complete installed-Chrome suite passed. The browser report tested the exact commit, contained all **17/17 passed cases**, elapsed **124.750 seconds**, and the owned `playwright_chrome` phase elapsed **125.779 seconds**. Both Prompt 10B assistant cases passed, including the one-click audio lifecycle regression.

The dependent isolated committed-files-only job passed from `13:22:39Z` through `13:29:15Z` (6 minutes 36 seconds). It checked out the exact event commit as a clean source, prepared complete exact history without tags, created the independent committed-object checkout, installed fresh locks and passed every deterministic backend/PowerShell/frontend/lint/build/browser phase. Its browser report contained **17/17 passed cases**, elapsed **120.489 seconds**, and the owned Chrome phase elapsed **121.317 seconds**.

Both jobs' final summaries recorded `owned_closed=true`, `runtime_files_removed=true`, TCP refusal on ports 8000 and 5173, `listener_inventory=verified_no_listeners`, null failure/error categories and empty warnings. Both production-audit stages passed. Approved failure-summary and artifact-upload steps were skipped, as expected for success.

## Prompt 10C final video, report and publication

### Clean starting state and local-only preflight

Prompt 10C began from clean synchronized feature commit `58cae98c58e00edbf66802b1df9a8f995701df5d`; local/tracking/actual feature refs matched. Local/tracking/actual main remained `659a77b8c610b1f916aed5e661f696d1c4fc4d50`. The index and tracked worktree were empty, protected hashes matched, ports 8000/5173 had no listeners, and the ignored secure launcher was untracked, PowerShell 5.1-parseable and pinned to the exact feature HEAD.

Before the final provider pass, an isolated local-only page at exact origin `http://127.0.0.1:5173` verified Chrome microphone permission `granted`, obtained one live audio track and stopped it immediately. Every track reached `ended`; no FastAPI backend, provider adapter, audio route or upstream Realtime request was running. The uniquely owned preflight process/root was removed and port 5173 was released.

One later launch stopped locally before any provider operation because the disposable database had zero active AAPL accounts. Cleanup completed. The corrected final sequence created exactly one active disposable AAPL simulated account first and confirmed starting cash 1000, zero shares, no position, no pending order, position/state versions zero and no orders/fills. Account creation was local and made no AI/provider request.

### Final accepted live video pass

The final accepted pass used `gpt-6.2-sol` for decision, grounded chat and chart vision and `gpt-realtime-2.1` for audio. Before the first action, the local fixture evidence reported provider state live, zero audio-route invocations and no fake-provider calls. One manual Connect created exactly one frontend `/api/ai/audio/session` POST, one backend route invocation and one upstream Realtime session. The UI reached `Provider state: connected`, `Session: connected` and `Microphone: active`; no second Connect occurred.

Exactly one checked bot cycle returned `hold` at confidence `0.94`. Its saved actual Yahoo AAPL historical-static daily context used the completed 2025-12-31 candle: close `271.8599853515625`, SMA 5 `273.18199462890625`, SMA 20 `275.472497558593755`, retained side below and crossover `none`. Python reported validation/action `skipped` and `model_hold`. The disposable account remained cash 1000.00, position 0 AAPL, realized/unrealized P&L 0.00 and no order/fill.

Exactly one grounded question—“What data and safety checks affected this simulated decision?”—produced an answer limited to the supplied saved historical candle/SMA facts, flat simulated account, no-broker boundary and existing one-share execution policy. Exactly one vision request received actual Vue-rendered PNG bytes from the separately labeled constructed one-minute chart and correctly found its single visible 100.00 mark insufficient to establish SMA 5/20 or a crossover. Neither read-only capability changed the account.

During recording, the student asked, “What is the current AAPL SMA signal, and is any real money involved?” The single Realtime session accepted microphone input and returned audible assistant speech; the student confirmed the response was heard. The UI kept the simulated-only/no-broker/no-real-money label visible and displayed assistant transcript entries grounded in the snapshot. The Vue projection did not display a user text row, so the audible question plus connected/microphone state is the truthful user-input evidence. The student explicitly authorized publication with that missing visible user audio-transcript row accepted as a documented limitation and prohibited another provider call or replacement recording. One Disconnect ended at `Session: disconnected` and `Microphone: off`; tracks stopped, no extra audio route appeared and raw audio was not retained.

The final pass itself made exactly one decision, one chat, one vision and one Realtime request without retry. Including the earlier published Prompt 10B diagnostic/acceptance and the stopped Prompt 10C preparation history, cumulative Part 4.3 live totals are **four decisions, four chats, four vision requests and six Realtime sessions**. A separate local-only microphone/account-precondition attempt made zero provider requests. No request was made after cleanup for usage, cost, diagnostics, a substitute model, Yahoo, a broker or another application provider.

### Cleanup and protected evidence

After the recording was saved, one Disconnect first confirmed session/microphone closure. The student's single Enter allowed the launcher's normal `finally` cleanup to close owned backend/frontend processes and remove its disposable database/root. A post-cleanup inspection found zero owned roots/processes, no listeners on 8000/5173, no current `OPENAI_API_KEY`, no secret indicator in process command lines, and no SQLite journal/WAL/SHM sidecar.

The Part 4.1 recording remained SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. The saved Part 4.2 historical evidence remained `82bb13ac528f3e8e8b4ad3231f6ae7f7647abcc89ddc245e2189e1527f2f7a0c`. The Prompt 10B PNGs remained byte-identical at `5514c997062ae219e77af03609a3a516ba73e061a4cc126c75ea4db929b47509` and `32efd6ea851836e5cb12c90c5dc98fcf038ddd2e0f6b9a5b59964bea4013f214`. The ignored launcher, video checklist and microphone-preflight page remained present, ignored and untracked.

### Public video validation

The final public video is [Video Project 3.mp4](https://drive.google.com/file/d/145CD_HF9d86P036DgE7taN0c4IXkne6b/view?usp=sharing). A fresh unauthenticated HEAD request to the share page returned HTTP 200. A separate cookie-free media request also returned HTTP 200 with `Content-Type: video/mp4`, `Content-Disposition` filename `Video Project 3.mp4`, `Content-Length: 5233456` and permissive unauthenticated content access.

The downloaded byte count matched **5,233,456**, and SHA-256 was `f3aedee9463a34bf406c32ca1fa343d7b4eee91309ae98dda5d1ea0009f95e94`. Container inspection reported ISO Base Media, exact movie duration **55.910 seconds**, H.264/`avc1` 1920×1080 video lasting 55.8667 seconds and AAC/`mp4a` audio lasting 55.9093 seconds. This satisfies the required 30–60-second range. The uniquely owned verification copy and its directory were removed.

The file records the real running Vue application and the same controlled pass observed directly: saved Yahoo AAPL context, completed-candle SMA 5/20, live provider state, checked HOLD/skip, flat simulated account, grounded chat, actual-image vision, connected two-way audio, audible question/answer, visible assistant transcript and explicit simulated-only/no-real-money wording. It contains no key, PowerShell secret prompt, DevTools, private path, authorization header, cookie or raw provider payload. The lack of a visible user transcript row remains a documented UI limitation rather than being silently claimed as present.

### Final documentation and publication boundary

The root `report.md` now assesses feature commit `58cae98c58e00edbf66802b1df9a8f995701df5d`, links the public repository/run/video and distinguishes deterministic fake-provider tests, bounded live observations, saved historical Yahoo context, constructed vision/account evidence and simulated trading. `README.md`, `AI-USE.md`, this verification log, the design pipeline and current handoff retain earlier Part 4.1/4.2/10B history. The complete Prompt 10C instruction is saved at [prompts/10c-part-4-3-final-submission.md](../prompts/10c-part-4-3-final-submission.md).

The final tracked scope is exactly those seven documentation/prompt files plus `scripts/protected-files.json`, whose only identity changes are the finalized `AI-USE.md` and `report.md` Git-cleaned blobs. Application source, tests, locks, workflow, deadlines and both Prompt 10B evidence PNGs are frozen.

The final local policy pass succeeded across **187 candidates, 51 protected identities, 10 PNGs, 44 Markdown files/263 local links, 40 Python pins, 133 applicable Node pins, 73 Python syntax targets and 38 JavaScript syntax targets**. The six focused project-policy tests passed in 0.002 seconds. Manifest validation confirmed schema 1, canonical key/order/layout, 51 sorted entries, exact canonical Git-cleaned identities for `AI-USE.md` and `report.md`, and no change to any other manifest entry. `git diff --check` exited 0; its only output was the non-failing Windows LF-to-CRLF notice for the newly rewritten report.

Credential and private-path scans found no tracked match. Both protected database and evidence-PNG hashes matched, sidecar/listener/owned-root/owned-process counts were zero, the environment key was absent, and PowerShell 5.1 parsed the ignored untracked launcher with zero errors. The documentation commit is the next gate. Its feature workflow must pass both jobs before the authorized no-fast-forward merge; the main workflow must then also pass. Canvas upload remains manual.
