Prompt 09L — Deterministic GitHub Actions and clean-checkout verification

Continue in:

the live-market-workstation repository root

This is an implementation and verification checkpoint. Read the entire prompt before acting.

Objective

Complete the remaining Assignment 4 Part 2 engineering requirement:

“Keep browser tests and run automated checks on pushes using GitHub Actions.”

Implement deterministic Windows CI and prove that the project works from a genuinely clean checkout using only tracked files and locked dependencies.

Do not merge to main or prepare the final Canvas submission in this checkpoint.

Preflight

Before editing anything:

1. Read completely:

   - AGENTS.md
   - README.md
   - docs/part-4-2-implementation-plan.md
   - docs/design-pipeline.md
   - docs/verification.md
   - handoffs/current.md
   - report.md, if present
   - all Part 4.2 prompt records through Prompt 09K

2. Confirm:

   - Current branch is feature/assignment-4-part-2.
   - HEAD, tracking feature, and actual remote feature all equal:

     437e1c846ffce505bf63eeb7e21849edc1552fdc

   - Local main, tracking main, and actual remote main all equal:

     4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f

   - Worktree and index are clean.
   - Origin is:

     https://github.com/srinidhid2004-design/live-market-workstation.git

   - Ports 8000 and 5173 have no listeners.
   - Dependency locks are unchanged.
   - The protected Part 4.1 recording remains ignored and untracked.

3. Verify the protected recording read-only:

   - Path: backend/data/observations.sqlite3
   - Schema version: 1
   - Observation count: 226
   - SQLite integrity: ok
   - Foreign-key violations: zero
   - Sidecars: absent
   - SHA-256:

     bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8

4. Save a public-safe copy of this prompt at:

   prompts/09l-part-4-2-ci-clean-checkout.md

Do not place private absolute paths in the public prompt record. Preserve any verbatim local copy only in an ignored location.

Stop without editing if any preflight invariant fails.

Required implementation

1. GitHub Actions workflow

Add a workflow under `.github/workflows/` that runs on:

- Pushes to main.
- Pushes to feature/assignment-4-part-2.
- Pull requests targeting main.
- Manual workflow dispatch.

The workflow must:

- Use GitHub-hosted Windows runners.
- Use least privilege: `contents: read`.
- Use bounded job timeouts.
- Use concurrency cancellation for superseded runs on the same ref.
- Require no repository secrets.
- Never call Yahoo Finance, a broker, an AI/model provider, or another application data provider.
- Use only official GitHub actions required for checkout, Python, Node, and sanitized failure artifacts.
- Pin every action to a reviewed full commit SHA, not a floating tag.
- Record the human-readable upstream action release corresponding to each SHA in documentation.
- Avoid third-party Marketplace actions.
- Never use force push, tag following, deployment, publication, or mutation of GitHub contents.

Use the locked project runtimes:

- CPython 3.14.7
- Node.js 24.20.0
- backend/requirements.lock.txt
- frontend/package-lock.json

Fail clearly if a locked runtime or installed Chrome is unavailable. Do not silently substitute a different Python, Node, browser, dependency, or package version.

Use the installed Google Chrome channel for Playwright. Do not download an unreviewed browser bundle.

2. CI stages

Create clearly named CI jobs or stages covering all of the following:

A. Preservation and dependency verification

- Confirm protected instructor files and prompt data remain unchanged.
- Confirm ignored runtime databases, dependency directories, caches, build output, credentials, and private paths are not tracked.
- Confirm the clean checkout does not contain the protected Part 4.1 recording or the ignored Prompt 09K evidence database.
- Install Python and frontend dependencies strictly from the tracked locks.
- Run `pip check`.
- Run the production-only npm audit against the official npm registry.
- Verify all installed direct and locked dependencies match the lockfiles.

B. Backend and calculation verification

Run the complete deterministic backend suite, including:

- Health and history behavior.
- Observation persistence and revision handling.
- Candle aggregation and completion.
- SMA and crossover calculations.
- Batch-versus-incremental comparisons.
- Forming-candle exclusion.
- Configured indicators and rolling ranges.
- Simulated orders, fills, cash, positions, realized P&L, unrealized P&L, equity, and reset.
- Replay.
- Constructed backtesting.
- Injected historical-data normalization and backtesting.
- Persistence, restart, idempotency, stale-context rejection, and migration tests.

No provider request may occur during these tests.

C. Frontend verification

Run:

- Every focused Node/frontend check.
- JavaScript syntax checks.
- ESLint with zero warnings.
- Production build.
- The complete Playwright suite using installed Chrome.

Preserve the current functional assertions, including Part 4.1 regressions and all Part 4.2 indicator, account, P&L, replay, constructed-backtest, and historical-backtest cases.

Use the current complete-suite bound of 300 seconds. Do not weaken individual test assertions or hide failures by increasing unrelated timeouts.

D. Cleanup verification

On success and failure:

- Stop only processes owned by the workflow/test harness.
- Never terminate an unrelated process merely because it owns a desired port.
- Verify owned child and descendant processes exited.
- Verify ports 8000 and 5173 accept no connection.
- If listener inventory is available, verify no listeners remain.
- If listener inventory is unavailable, report that limitation distinctly; do not claim it passed.
- Remove disposable databases and sidecars.
- Fail safely if owned cleanup cannot be confirmed.

3. Explicit offline application-test boundary

Package installation and npm audit may access only the official package registries.

After installation, application correctness tests must be offline except for loopback traffic required by FastAPI, Vite, and Chrome.

Add the smallest maintainable CI/test guard necessary to reject non-loopback application network attempts while allowing:

- 127.0.0.1
- localhost
- IPv6 loopback if the harness genuinely uses it

The guard must:

- Apply to Python and Node/browser application-test processes.
- Propagate to owned child processes.
- Produce an understandable failure showing that an external attempt was blocked.
- Avoid changing normal production behavior.
- Have focused tests proving that loopback is allowed and external destinations are rejected.
- Preserve existing zero-provider-call assertions.

Do not use a fake passing flag that merely reports “offline.” Verify the boundary behavior.

4. Clean-checkout verifier

Add a tracked PowerShell verifier compatible with Windows PowerShell 5.1 and PowerShell 7.

Place it in an appropriate tracked scripts directory, such as:

scripts/verify-clean-checkout.ps1

It must:

- Start from a verified clean source commit.
- Create an isolated disposable checkout outside the source tree.
- Check out the exact requested commit without hard links.
- Avoid copying ignored files, local virtual environments, node_modules, caches, build output, runtime databases, or private configuration.
- Install only locked dependencies.
- Follow the documented README setup and verification commands.
- Run the deterministic backend, frontend, build, and browser checks.
- Verify default synthetic startup.
- Verify `/api/health`.
- Verify synthetic `/api/history`.
- Verify the safe missing-replay-database outcome.
- Verify saved indicator configuration and simulated-account persistence using a generated disposable schema-v2 database.
- Verify constructed backtesting without Yahoo access.
- Confirm no provider request occurred.
- Confirm cleanup and released ports.
- Remove the isolated checkout on success and failure.
- Emit a concise sanitized result with the tested commit and check outcomes.

Do not print the user’s absolute project path or other private paths into tracked documentation or uploaded artifacts.

Create focused tests for the verifier’s:

- Ref mismatch refusal.
- Dirty-source refusal.
- Lock mismatch refusal.
- Missing-runtime failure.
- External-network rejection.
- Owned-process cleanup.
- Unrelated-listener refusal.
- Success cleanup.
- Failure cleanup.

5. Failure artifacts

Artifacts must upload only when a job fails.

Before upload:

- Copy only approved diagnostic files into a dedicated sanitized directory.
- Reject credentials, cookies, authorization headers, environment dumps, private absolute paths, raw Yahoo payloads, runtime databases, and provider caches.
- Do not upload the protected recording or Prompt 09K evidence database.
- Prefer concise test summaries, sanitized logs, and approved screenshots.
- Add tests for the sanitizer.
- Use a short retention period.

6. Documentation

Update:

- README.md
- docs/design-pipeline.md
- docs/verification.md
- handoffs/current.md

Document:

- CI triggers and job names.
- Exact locked runtimes.
- Every official action and its pinned full SHA.
- Offline application-test boundary.
- Complete local verification commands.
- Clean-checkout verifier usage.
- Browser and cleanup behavior.
- Failure-artifact policy.
- What CI establishes.
- What CI does not establish.
- That CI never retrieves Yahoo data.
- That the Prompt 09K historical snapshot remains separate evidence.
- That the protected Part 4.1 recording and ignored historical evidence database are not CI inputs.

Add a README GitHub Actions badge only if its repository, workflow filename, and branch reference are accurate.

Verification required before review

Run the smallest focused checks while implementing, then run the complete local verification.

At minimum verify:

- Full backend suite passes.
- Full frontend focused-check suite passes.
- Python and JavaScript syntax passes.
- `pip check` passes.
- ESLint passes with zero warnings.
- Production build passes.
- Complete Playwright suite passes in installed Chrome under the 300-second bound.
- Offline guards allow loopback and reject external requests.
- Clean-checkout verifier succeeds from a disposable checkout.
- Missing replay database has the documented safe outcome.
- Saved configuration and account state persist across restart in the clean checkout.
- Constructed backtest results match the established independent reference.
- No Yahoo, broker, model, or external application request occurs.
- Production-only npm audit reports its current result.
- Workflow and PowerShell files parse correctly.
- Failure-artifact sanitizer tests pass.
- Ports 8000 and 5173 are released afterward.
- Disposable databases, sidecars, processes, checkouts, and generated output are removed.
- Protected database hash remains unchanged.
- Instructor prompts and data remain unchanged.
- `git diff --check` passes.
- Index remains empty.

If the managed shell cannot run loopback, package-registry, Chrome, GitHub, or Windows listener-inventory checks, distinguish that environmental limitation from a product failure. Do not claim an unobserved pass.

Do not weaken tests, change dependencies, or perform a provider request to work around an environmental restriction.

GitHub workflow evidence

Do not stage, commit, or push during this implementation checkpoint, so the real GitHub Actions run will initially remain pending.

Prepare the workflow and local clean-checkout evidence for review. After the reviewed feature commit is later published, a separate continuation will:

- Observe the real push-triggered GitHub Actions run.
- Confirm every required job passes.
- Record the public Actions run URL and commit SHA.
- Inspect any uploaded artifact policy.
- Add final CI evidence to the documentation.

Do not fabricate a GitHub Actions result before the workflow is pushed and observed.

Stopping rules

Stop and request direction if the next action requires:

- A dependency or lockfile change.
- Repository-secret creation.
- Machine-wide policy or permission changes.
- Stopping an unrelated process.
- Destructive cleanup outside a verified disposable directory.
- Provider access.
- A merge to main.
- A push or publication action.

Final review report

Stop for review with nothing staged, committed, pushed, or merged.

Report:

- Exact workflow triggers, jobs, permissions, action pins, runtime pins, and timeouts.
- Backend, frontend, browser, offline-guard, sanitizer, and clean-checkout results.
- npm audit result.
- Clean-checkout commit tested.
- Whether GitHub-hosted CI remains pending publication.
- Port and owned-process cleanup.
- Protected recording state and SHA-256.
- Exact `git status --short`.
- Exact changed-file list.
- Feature/main local, tracking, and actual remote SHAs.
- Any limitation not directly verified.
- Suggested commit subject:

  Add deterministic Windows CI and clean-checkout verification

Do not proceed to final report, video preparation, merge, or Canvas submission in this checkpoint.