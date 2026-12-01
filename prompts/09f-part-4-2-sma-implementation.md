Prompt 09F — Implement and verify deterministic SMA/crossover behavior

Continue in the live-market-workstation project.

Repository gate:

- Expected branch: feature/assignment-4-part-2
- Expected local/remote feature HEAD:
  f7f867d5800154c39027d2166e868f270bdf7b35
- Expected main/origin/main:
  4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f
- Require a clean worktree and index before implementation.
- Verify the protected Part 4.1 recording still has SHA-256:
  bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8
- Stop if any expected Git state, protected hash, or existing uncommitted work differs.

Read completely before editing:

- AGENTS.md
- README.md
- prompts/09a-calculate-moving-averages.md
- docs/part-4-2-implementation-plan.md
- docs/design-pipeline.md
- docs/verification.md
- handoffs/current.md
- Existing backend candle, timeframe, history, market-feed, replay, and route code
- Existing Vue chart/feed/replay code and all relevant tests

Save this prompt as:

prompts/09f-part-4-2-sma-implementation.md

Preserve the instructor’s 09A file byte-for-byte.

## Scope

Implement only the first approved Part 4.2 checkpoint:

- Deterministic short and long simple moving averages
- Confirmed crossover calculation
- Bounded read-only indicator API behavior
- Vue SMA controls, chart lines, crossover markers, and accessible numeric evidence
- Deterministic backend, frontend, and browser verification

Do not implement:

- Rolling range or other indicators
- Saved indicator configurations or schema-v2 persistence
- Paper accounts, orders, fills, positions, P&L, or resets
- Backtesting or historical Yahoo download
- GitHub Actions
- Decision API, OpenAI SDK/client, model probabilities, chat, or agents
- New WebSocket fields, commands, or protocols
- Broker or real trading behavior

Do not install or change dependencies. If an unexpected dependency is genuinely required, stop and request approval under AGENTS.md.

Make zero Yahoo, OpenAI, broker, or other external provider requests.

Do not modify, migrate, copy over, or write to the protected Part 4.1 runtime database. Routine tests must use constructed in-memory data or disposable test files.

## Backend calculation

Create a focused production indicator module under backend/app. Reuse existing CandleData, CandleMetadata, and timeframe behavior rather than creating another candle implementation.

The production SMA calculation must:

- Accept ordered candles with their matching metadata.
- Validate equal lengths, unique ordered timestamps, finite closes, and supported metadata.
- Use only candles whose metadata says is_complete=true.
- Include the current completed candle in its window.
- Treat completed partial-coverage candles as valid inputs while retaining their coverage label.
- Never synthesize a missing candle.
- Never use a forming candle for a confirmed SMA value, side, or crossover.
- Omit provisional forming-candle calculations entirely.
- Require positive whole-number windows, rejecting booleans, zero, negative values, fractions, values over 500, and short >= long.
- Default to short 5 and long 20.
- Convert decimal market inputs into an exact Decimal/Fraction representation before averaging and comparison.
- Compare the exact values before any display conversion or rounding.
- Keep the independent oracle out of production imports.

For each candle timestamp, return enough server-owned evidence to determine:

- Short SMA or unavailable
- Long SMA or unavailable
- Retained side: unset, below, or above
- Confirmed crossover: none, upward, or downward
- Completion and coverage
- Window lengths
- Input/context fingerprint

Crossover rules:

- The first non-equal comparable pair establishes a side and produces no crossover.
- If the first comparable pair is equal, the side remains unset.
- Equality after a known side retains that side and produces no crossover.
- Below to above produces upward.
- Above to below produces downward.
- A forming candle produces no confirmed point or marker.

## Required exact reference

Use completed closes:

13, 10, 7, 13, 19, 7, 1

Use short window 2 and long window 3.

Verify every row:

1. Candle 1: short unavailable, long unavailable, side unset, no crossover
2. Candle 2: short 11.5, long unavailable, side unset, no crossover
3. Candle 3: short 8.5, long 10, side below, no crossover
4. Candle 4: short 10, long 10, retained side below, no crossover
5. Candle 5: short 16, long 13, side above, upward crossover
6. Candle 6: short 13, long 13, retained side above, no crossover
7. Candle 7: short 4, long 9, side below, downward crossover

There must be exactly two confirmed crossovers: upward at candle 5 and downward at candle 7.

Add separate equality fixtures covering:

- First comparable pair equal, followed by another equality
- First comparable pair equal, followed by the first non-equal side
- A known side followed by one or more equal pairs
- A later real side change after equality

## Batch and incremental verification

Calculate the full seven-candle batch.

Then reveal one completed candle at a time and recalculate using only that prefix. For every prefix, require the last incremental result and all earlier results to equal the corresponding batch prefix exactly.

Add a forming eighth candle with an extreme close that would otherwise change the averages. Confirm that it creates:

- No confirmed SMA point for that timestamp
- No side transition
- No crossover
- No change to the seven completed results

Add a constructed late correction/revision test that reveals the revised value only at its arrival step. Confirm no earlier replay prefix can access the future revision.

Build an independent test oracle with a separate implementation using Fraction/Decimal or the already-installed pandas rolling calculation. Production code must not import or call this oracle. Compare every available value before display rounding.

## Read-only API

Implement the approved bounded GET /api/indicators/values behavior without changing the existing market or replay WebSocket contracts.

The endpoint must:

- Use backend-owned candle history and indicator calculation.
- Never accept arbitrary raw candle arrays from the browser.
- Support AAPL and the existing five intervals only.
- Support short_window and long_window with the validation rules above.
- Return safe 422 errors for invalid settings or selections.
- Return bounded public errors without exception text, SQL, credentials, provider payloads, or local paths.
- Include symbol, interval, data mode/source context, evaluation time or replay prefix, windows, exact input fingerprint, and timestamped indicator rows.
- Return unavailable values explicitly rather than converting them to zero.
- Preserve zero if zero is ever a valid returned display value.
- Perform no persistence or schema migration.

For replay calculations, reconstruct only the currently requested revealed prefix from the existing read-only ReplayArchive/ReplayCursor behavior. The frontend must request only the current replay position received from the active replay session. The endpoint and tests must prove that later observations or revisions are not used for an earlier prefix.

For ordinary market/synthetic history, reuse the same server-side history source and evaluation context used by the chart.

Keep all current WebSocket message shapes and version numbers unchanged.

## Vue interface

Extend the existing CandleHistory interface without replacing its feed/replay safeguards.

Add:

- Short-window control, default 5
- Long-window control, default 20
- Clear labels and help text
- Apply/update action
- Field-specific safe validation messages
- Short SMA and long SMA chart lines with distinct accessible names/colors
- Upward and downward crossover markers
- A legend identifying both windows
- A current confirmed signal/status
- Warm-up explanation showing required and available completed-candle counts
- Explicit text that forming candles do not contribute confirmed indicator values

Use the current active market or replay context when fetching indicator results.

Abort or retire obsolete indicator requests when:

- Window values change
- Timeframe changes
- Market/replay mode changes
- Replay selection resets
- Replay generation/position advances
- Component unmounts

Reject a delayed result whose symbol, interval, mode, selection generation, replay position, windows, evaluation time, or fingerprint does not match the current view.

Do not preload a future replay position.

Do not calculate SMA or crossover logic independently in Vue. Vue renders backend-owned results only.

Provide a keyboard- and screen-reader-readable table or list containing, for each relevant timestamp:

- UTC candle time
- Completion/coverage
- Short SMA
- Long SMA
- Retained side
- Crossover result

The accessible evidence must expose the exact seven-row 2/3 fixture results and both crossover timestamps. Chart-only markers are not sufficient.

## Automated verification

Backend tests must include:

- Every required 2/3 fixture value
- Exactly two crossover signals
- Full batch versus every incremental prefix
- Independent oracle comparison
- Full-precision comparison before display rounding
- Warm-up gaps
- Initial equality behavior
- Equality retaining a known side
- Forming-candle exclusion
- Completed partial-coverage inclusion
- Missing timestamps remaining missing
- Invalid and oversized windows
- Boolean rejection
- Safe API errors
- Replay prefix/revision isolation
- Deterministic input fingerprints
- No database writes or provider calls

Frontend/unit tests must include:

- Default 5/20 controls
- Applying valid 2/3 windows
- Field-specific invalid-window messages
- Lines and legend reflecting backend results
- Exactly two accessible crossover results for the fixture
- Unavailable warm-up values not displayed as zero
- Forming candle producing no confirmed marker
- Delayed/stale response rejection
- Mode/timeframe/replay reset retirement
- No frontend SMA calculation or future replay preload

Browser verification must use deterministic constructed or routed fixture data and must:

- Run the actual Vue interface in installed Chrome.
- Display the seven completed candles.
- Apply windows 2 and 3.
- Show both SMA lines.
- Show upward and downward crossover markers at candles 5 and 7.
- Inspect the accessible table and confirm every required value.
- Add/show a forming eighth candle and confirm it creates no confirmed marker.
- Exercise replay one prefix at a time and confirm batch/prefix equality.
- Report browser console and page errors.
- Keep all tests offline and make zero Yahoo/OpenAI/broker requests.
- Stop only services started by this verification and confirm ports 8000 and 5173 are released.

If the managed shell cannot use loopback, complete all non-loopback checks, preserve the full test assertions, and provide one exact bounded normal-PowerShell command for the student. Do not weaken or skip the test merely to obtain a pass.

## Regression and safety checks

Run:

- Complete backend test suite
- Focused SMA/API tests
- pip check
- Existing frontend tests
- New frontend tests
- ESLint with zero warnings
- Production build
- Existing Playwright regression tests plus the new SMA browser flow
- Production-only npm audit when registry access is available
- git diff --check
- Credential/private-path scan
- Runtime/generated-file and dependency-directory scan
- Protected Part 4.1 file/hash audit
- Instructor prompt hash audit
- Final port/process cleanup check

The existing Part 4.1 health, history, live chart, unavailable-feed, replay, stale-response, and process-cleanup behavior must remain passing.

## Documentation

Update only documentation relevant to this completed checkpoint:

- README.md
- docs/design-pipeline.md
- docs/verification.md
- docs/evidence.md if it exists and is used
- handoffs/current.md
- prompts/09f-part-4-2-sma-implementation.md
- prompt index if one exists

Record:

- Expected and observed seven-row reference values
- Independent-oracle result
- Batch/incremental result
- Forming-candle behavior
- API contract and validation
- Browser-visible lines, markers, and accessible table
- Exact test counts and commands
- Any non-failing warnings
- Clear distinction between constructed/mock evidence and any historical/live evidence

A public-safe screenshot may be retained only if it clearly shows the 2/3 SMA lines, both crossover markers, and no credential, private path, personal information, or runtime secret. Do not retain duplicate or unnecessary screenshots.

## Stop conditions and final report

Do not stage, commit, push, merge, or modify main.

Do not perform schema migration, runtime database writes, historical download, or provider connection.

Finish by reporting:

- Branch and starting/final HEAD
- Exact changed files
- Implementation behavior
- API route and operation-count change
- Exact fixture results
- Batch versus incremental outcome
- Independent-oracle outcome
- Forming-candle outcome
- Browser outcome
- Complete verification results and warnings
- Provider/network request counts
- Protected recording/hash result
- Final Git status
- Suggested commit subject

Stop for review before any Git publication.
