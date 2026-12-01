Implement the next approved Assignment 4.2 checkpoint: Prompt 09G — common indicator interface, rolling range, saved configurations, and disposable schema-v2 migration.

Read completely before acting:

- AGENTS.md
- README.md
- handoffs/current.md
- docs/part-4-2-implementation-plan.md
- docs/design-pipeline.md
- docs/verification.md
- prompts/09b-create-chart-indicators.md
- prompts/09f-part-4-2-sma-implementation.md
- the current indicator, candle, replay, API, Vue, and test code

Treat the approved Part 4.2 implementation plan as authoritative. Do not redesign previously approved behavior without identifying a concrete contradiction and stopping for review.

## Repository gate

Before editing, verify:

- Active branch: feature/assignment-4-part-2
- Local/tracking/actual remote feature SHA:
  b9959f02a04f11f4703356c51e72a8a31b4a117a
- Local/tracking/actual remote main SHA:
  4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f
- Worktree and index are clean.
- Origin is:
  https://github.com/srinidhid2004-design/live-market-workstation.git
- Protected Part 4.1 database:
  backend/data/observations.sqlite3
- Protected database SHA-256:
  bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8
- It remains schema version 1, integrity ok, zero foreign-key violations, and 226 observations.
- No listeners exist on ports 8000 or 5173.

Stop if any gate differs. Do not repair, reset, switch, pull, merge, or rewrite history automatically.

## Scope

Implement only:

1. A common backend indicator interface/registry.
2. Rolling price range through that interface.
3. Reuse of the existing SMA implementation through the same interface.
4. Named, versioned indicator configurations stored in SQLite.
5. The approved additive schema-v1-to-v2 migration on disposable databases only.
6. FastAPI configuration/type/value routes.
7. Accessible Vue controls and chart/table output for saved indicator instances.
8. Deterministic offline tests and public-safe constructed evidence.

Do not implement paper accounts, orders, fills, P&L, backtests, historical Yahoo downloads, CI, Decision API, AI/model features, agents, broker connections, or Part 4.3 behavior.

Do not add or update dependencies.

## Protected database rule

Never migrate, write to, rename, replace, copy over, or otherwise modify the protected Part 4.1 database.

Migration implementation and tests must use generated disposable v1 databases or verified disposable byte-for-byte copies. Recheck the protected database SHA-256, row count, schema version, integrity, and absence of sidecars before and after all checks.

Do not perform the separately reserved runtime migration. Do not create a committed database.

## Common indicator contract

Create a Python registry/interface that accepts:

- Indicator type
- Validated type-specific settings
- Ordered completed candles
- Explicit source/mode/symbol/interval context
- Evaluation/replay-prefix context

It returns:

- One timestamped exact value or warm-up gap per completed candle
- Units
- Required warm-up count
- Completion and coverage evidence
- Canonical input/context fingerprints
- Type and settings version

Rules:

- Production calculations stay in Python.
- Vue must not calculate indicator values.
- Use completed candles only.
- Completed partial-coverage candles count but retain visible coverage.
- Do not synthesize missing candles.
- Forming candles produce no confirmed value or marker.
- Late observations and revisions affect only the prefix in which they have arrived.
- Use exact Decimal/Fraction comparisons before display rounding.
- Preserve zero as zero and unavailable as null/“Unavailable”.

Adapt the existing SMA implementation to this interface without duplicating or weakening its verified behavior. Preserve the existing exact 2/3 reference, equality behavior, crossover markers, batch/prefix equality, and 5/20 defaults.

## Rolling price range

Add type `rolling_range`.

For window N:

max(high over the last N completed candles)
minus
min(low over the last N completed candles)

Use the same price units as the instrument.

Validate a positive whole-number window from 1 through 500. Reject booleans, zero, negatives, fractions, NaN/infinity, extra fields, and oversized values.

Required reference:

High/low pairs:

1. (12, 9)
2. (15, 10)
3. (13, 11)

Expected values:

- Range 1: 3, 5, 2
- Range 2: Unavailable, 6, 5
- Range 3: Unavailable, Unavailable, 6

At candle 3:

- Saved “Range 2” must equal 5.
- Saved “Range 3” must equal 6.

Create an independent test oracle that does not call production indicator code. Compare batch output with every incremental prefix.

## Schema v2 and migration

Implement the exact approved additive schema-v2 design in docs/part-4-2-implementation-plan.md.

Because version 2 is the approved complete Part 4.2 schema, create all 13 approved new tables and indexes transactionally, even though this checkpoint uses only indicator_configurations. Do not implement account or backtest behavior yet.

Requirements:

- Preserve the observations table, IDs, rows, indexes, fingerprints, revision links, and sqlite_sequence exactly.
- Enable foreign keys.
- Keep rollback-journal mode.
- Use STRICT tables.
- Validate the complete schema signature.
- For v1, create the approved v2 tables/indexes in one BEGIN IMMEDIATE transaction.
- Set user_version=2 last and commit.
- An injected failure rolls back all DDL and user_version changes.
- A valid v2 database is an idempotent no-op after signature validation.
- Unsupported or malformed versions fail before mutation.
- ObservationStore and ReplayArchive accept schema versions 1 and 2 for the unchanged observation contract.
- Trading/configuration writers require an explicit schema-v2 database.
- Ordinary startup and Part 4.1 replay never auto-migrate anything.
- Reject migration targets resolving to the protected original, its same-file/hard-link alias, or a protected archive.
- Do not expose arbitrary filesystem paths through browser APIs.

Use a disposable schema-v2 database for automated/browser configuration persistence and delete it during owned cleanup.

## Indicator configuration persistence

Implement the approved immutable/versioned indicator_configurations design.

Required behavior:

- Each configuration has a stable configuration key and immutable version rows.
- Current versions are queryable by chart key, source, mode, symbol, and interval.
- Each saved instance has its own type, name, window/settings, enabled state, request ID, and version.
- Create uses a stable request ID and request hash.
- Identical request retry returns the original outcome.
- Conflicting reuse returns HTTP 409 without mutation.
- Edit creates a new version, marks the previous projection non-current, and preserves history.
- Stale expected version returns HTTP 409 without mutation.
- Duplicate current names within one chart context are rejected safely.
- Names are trimmed, printable, nonempty, and at most 64 characters.
- A configuration can be disabled through a new immutable version; do not hard-delete evidence.
- All validation happens before or atomically inside a transaction.
- Return bounded public errors without SQL, exception text, local paths, or sensitive data.

## FastAPI routes

Implement the approved HTTP contracts:

- GET /api/indicators/types
- GET /api/indicators/configurations
- POST /api/indicators/configurations
- PUT /api/indicators/configurations/{id}
- Preserve and extend GET /api/indicators/values as needed for named configuration versions.

Maintain existing market/replay WebSockets unchanged.

Use:

- 422 for malformed settings or selection
- 404 for unknown opaque IDs
- 409 for idempotency conflicts, duplicate current names, or stale versions
- 503 for unavailable configuration storage

Keep source, mode, symbol, interval, chart key, configuration version, generation, and replay context explicit. Reject stale/mismatched responses.

## Vue interface

Extend the existing indicator section so the user can:

- Choose an available indicator type supplied by FastAPI.
- Enter a configuration name.
- Enter the type’s validated window.
- Save a named indicator.
- See saved current configurations for the active chart context.
- Inspect each configuration’s type, settings, version, units, warm-up state, and values.
- See rolling-range output alongside the candles with a labeled visual series and keyboard-readable table.
- Disable/edit a configuration through versioned updates.
- Refresh the page and recover saved configurations from SQLite.

Preserve the existing short/long SMA controls, lines, markers, accessible table, and stale-request safeguards.

Required browser flow:

1. Use the labeled three-candle constructed range fixture.
2. Add “Range 2” with window 2.
3. Add “Range 3” with window 3.
4. At candle 3, display 5 and 6 respectively.
5. Refresh the page.
6. Confirm both configurations and values return unchanged.
7. Submit window 0.
8. Show a field-specific safe error.
9. Confirm both valid configurations and their chart/table output remain unchanged.
10. Confirm no unexpected console/page errors or external requests.

Ensure status announcements are useful and not repeated per tick. Preserve visible focus, native labels, and keyboard operation.

## Verification

Add focused tests for:

- Registry/type metadata.
- SMA behavior through the common interface.
- Rolling-range exact reference.
- Independent oracle comparison.
- Batch versus every-prefix equality.
- Forming-candle exclusion.
- Partial coverage and missing gaps.
- Invalid settings and extra fields.
- Migration success on disposable v1 copies.
- Complete observation identity preservation.
- Migration rollback on injected failure.
- Idempotent valid-v2 reopening.
- Malformed/unsupported schema rejection.
- Protected original/same-file alias refusal.
- v1/v2 read-only replay compatibility.
- Configuration create, identical retry, conflicting retry, versioned edit, stale edit, duplicate name, disabled version, restart persistence, and transaction rollback.
- API status codes and bounded errors.
- Vue save/refresh/error preservation.
- Delayed-response retirement across type, settings, chart, timeframe, mode, replay cursor, configuration version, reset, and unmount.
- Existing Prompt 09F SMA and all Part 4.1 regressions.

Run:

- Complete backend suite using the established bounded Windows-compatible runner.
- All focused frontend checks.
- JavaScript syntax checks.
- ESLint with zero warnings.
- Production build.
- Playwright suite where permitted.
- pip check.
- npm production-only audit where reachable.
- SQLite integrity/foreign-key/schema-signature checks.
- Documentation link/anchor checks.
- Credential, private-path, runtime/generated-file, dependency, and staged-content scans.
- git diff --check.
- Final port/listener cleanup.

Routine tests must make zero Yahoo, broker, AI/model, or other external provider requests.

If managed-loopback restrictions prevent the full Playwright suite, run the strongest safe offline/routed checks, document the exact limitation, and provide one bounded normal-PowerShell command for the student. Do not weaken assertions to accommodate the environment.

## Documentation and evidence

Create:

- prompts/09g-part-4-2-configurable-indicators.md
- A public-safe constructed browser screenshot showing Range 2 and Range 3, their values 5 and 6, saved configuration names, and no private information.

Update only relevant existing documentation:

- README.md
- docs/design-pipeline.md
- docs/verification.md
- handoffs/current.md
- any narrowly required source/test files

Clearly distinguish constructed evidence from live/recorded Yahoo evidence.

Record expected and observed results, schema/migration evidence, configuration persistence across refresh, request counts, test counts, limitations, and exact changed-file scope.

## Stop condition

Do not stage, commit, push, merge, migrate the protected runtime database, start a live provider, or modify main.

Stop for review after implementation and verification. Report:

- Starting/final HEAD
- Local/tracking/actual remote branch SHAs
- Exact changed files
- Test and browser results
- Migration evidence
- Protected database before/after evidence
- Provider/external request counts
- Remaining limitations
- Suggested commit subject:
  Add persisted configurable chart indicators
