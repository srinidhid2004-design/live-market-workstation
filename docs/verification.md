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

The root [report](../report.md) explains the assessed application and links the existing implementation/evidence commit. The [student-added finalization prompt](../prompts/08b-part-4-1-submission-finalization.md) records the requested gates and authorized Git sequence. The existing design and source remain applicable. This checkpoint made zero Yahoo requests or subscriptions.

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

[Public repository](https://github.com/srinidhid2004-design/live-market-workstation) · [Published report](https://github.com/srinidhid2004-design/live-market-workstation/blob/main/report.md) · [Demonstration video](https://drive.google.com/file/d/13_LMt0vXQnsi-PR0Q9yxa5lHuO0lx11B/view?usp=sharing)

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
