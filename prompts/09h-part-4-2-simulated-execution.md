Implement the next approved Assignment 4.2 checkpoint: Prompt 09H — simulated account, deterministic order handling, and atomic next-observation fills.

Read completely before acting:

- AGENTS.md
- README.md
- handoffs/current.md
- docs/part-4-2-implementation-plan.md
- docs/design-pipeline.md
- docs/verification.md
- prompts/09c-build-paper-trading.md
- prompts/09g-part-4-2-configurable-indicators.md
- backend/app/migrations.py
- the current observation, replay, market-feed, indicator, API, Vue, and test code

Treat the approved Part 4.2 implementation plan as authoritative.

## Repository gate

Before editing, verify:

- Active branch: feature/assignment-4-part-2
- Local/tracking/actual remote feature SHA:
  11e9b62f6204c4ec6cca2c8713fee3c7f2c9d0ff
- Local/tracking/actual remote main SHA:
  4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f
- Worktree and index are clean.
- Origin is:
  https://github.com/srinidhid2004-design/live-market-workstation.git
- Protected Part 4.1 database remains schema 1 with 226 observations, integrity ok, zero foreign-key violations, no sidecars, and SHA-256:
  bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8
- No listeners exist on ports 8000 or 5173.

Stop if any gate differs. Do not reset, switch, pull, merge, amend, or rewrite history automatically.

## Authorized scope

Implement only:

1. A reusable Python simulated-account and action service.
2. Simulated account creation and current-state retrieval.
3. Buy, sell, close, hold, and wait actions.
4. One-pending-order enforcement.
5. Deterministic next-eligible-observation execution.
6. Atomic orders, fills, cash, position, average-cost, realized-P&L, and fill-snapshot transitions.
7. FastAPI account/action/order/fill routes.
8. Accessible Vue account controls and order/fill history.
9. Deterministic constructed and replay-prefix verification.
10. Public-safe constructed evidence.

Do not implement completed-candle valuation history, full P&L presentation, account reset, backtesting, Yahoo historical download, CI, Decision API, AI/model features, agents, broker connections, or Part 4.3 behavior. Those remain later checkpoints.

Do not add or update dependencies.

## Database boundary

Use only explicit disposable schema-v2 databases for implementation and tests.

Never migrate, write, rename, replace, or copy over the protected Part 4.1 database. Pure Part 4.1 replay must remain read-only and unchanged.

Do not perform the separately reserved runtime migration. Do not commit a database.

Recheck the protected database schema, row count, integrity, foreign keys, sidecars, and hash before and after all checks.

## Simulated account rules

Create a clearly labeled local simulated account:

- Default starting cash: $1,000 USD
- AAPL only
- Whole shares only
- Long-only
- No margin, borrowing, or shorting
- Zero fees and zero slippage
- No broker connection or real orders
- Initial cash must be positive and no greater than $1,000,000,000
- Quantity must be a positive whole number from 1 through 1,000,000

Store exact canonical decimal and reduced rational values according to the approved schema and numeric rules. Do not use SQLite REAL arithmetic for accounting. Display rounding is never consumed by calculations.

Create the account and its flat position atomically:

- quantity 0
- average cost unavailable
- position_version 0
- state_version 0
- realized P&L 0/1

Account creation uses a stable request ID and request hash. Identical retries return the original account. Conflicting reuse returns HTTP 409 without mutation.

## Shared action service

Implement one backend action function/service used by every caller. Vue and any future Part 4.3 tool must not bypass it.

Actions:

- buy: requires quantity
- sell: requires quantity
- close: browser omits quantity; server snapshots the entire positive holding inside the acceptance transaction
- hold: read-only no-op; creates no order
- wait: read-only no-op; creates no order

Every buy, sell, or close request includes:

- stable request ID
- expected_position_version
- account/context identity
- symbol
- immutable evidence/basis context and fingerprint
- explicit evaluation time
- current stream prefix/watermark captured by the server, not supplied as an arbitrary browser observation ID

Lookup an existing account/request ID before stale-version and pending-order checks.

Required outcomes:

- Identical accepted-request retry returns its original order/result, including after the order fills.
- Conflicting reuse returns request_conflict without mutation.
- A new stale expected version returns stale_position_version without an order or mutation.
- One existing pending order causes pending_order_exists without a new order or mutation.
- Close while flat returns no_position without inserting an order.
- Hold/wait create no order, fill, snapshot, version change, or balance change.
- Malformed quantities create no order.
- A validated buy with insufficient cash or sell larger than holdings may persist one rejected order with a safe bounded reason and no fill/balance change.
- Do not silently replace the caller’s expected version.
- Do not automatically retry with a new request ID.

Enforce one pending order through both application logic and the existing partial unique index. Concurrent new requests must create at most one pending order.

## Fill rule

Explain visibly and document:

“A simulated accepted order fills once at the next eligible observed price after submission, with zero fees.”

An already revealed observation cannot fill a newly accepted order.

For live/constructed contexts, the next eligible observation must:

- Match account source, symbol, and context.
- Arrive after order acceptance.
- Have an immutable observation ID greater than the saved submission watermark.
- Have a finite positive price.
- Not be an exact duplicate.
- Not be a verified correction/revision of an earlier event.
- Not have source time earlier than the stored executable source-time watermark.
- Pass the approved 120-second source-time-versus-original-receipt-time freshness rule.
- Not have a future source timestamp relative to its receipt time.

Receipt-ordered observation ID is authoritative when timestamps tie or move backward. Ineligible observations remain retained and advance the account/context cursor but leave the order pending.

For replay:

- Use only the actively revealed prefix of the explicit writable v2 replay context.
- Never inspect future rows already present in SQLite.
- Do not apply current wall time or the 120-second live freshness rule.
- Pause/speed must not change the result.
- Pure original Part 4.1 replay stays separate and read-only.

A browser cannot submit an arbitrary observation ID to force a fill.

## Atomic fill transition

Process one qualifying observation and the pending order inside one BEGIN IMMEDIATE transaction.

Recheck:

- account is active
- context matches
- order is still pending
- request identity
- stored quantity
- current cash
- current holdings
- current position version
- observation eligibility
- numeric limits

Atomically:

- Insert exactly one full fill.
- Set the order to filled with resolution time.
- Update cash.
- Update position quantity.
- Update exact weighted-average cost for buys.
- Preserve average cost on partial sales.
- Update exact cumulative realized P&L on sales/close.
- Set average cost unavailable when flat.
- Increment position_version exactly once.
- Advance state_version.
- Link the fill to the source observation and its source/receipt/execution timestamps.
- Store zero fees.
- Insert the immutable fill P&L snapshot required by the schema.
- Advance the processed observation cursor.

A fill and its fill snapshot share the committed state version. A rollback changes none of these values or versions.

Use unique order/fill/snapshot/version constraints to make event reprocessing idempotent. Restarting the backend must not duplicate a fill.

Close fills exactly the acceptance-time stored quantity. If holdings later grow in an injected test, do not increase the close. If holdings fall below it, reject atomically with position_quantity_unavailable and create no partial fill.

## FastAPI routes

Implement the approved HTTP subset:

- POST /api/paper/accounts
- GET /api/paper/accounts
- GET /api/paper/accounts/{id}
- POST /api/paper/accounts/{id}/actions
- GET /api/paper/accounts/{id}/orders/by-request/{request_id}
- GET /api/paper/accounts/{id}/orders
- GET /api/paper/accounts/{id}/fills

Use bounded cursor pagination with page sizes 1–100 for histories.

Use:

- 422 for malformed requests
- 404 for unknown opaque IDs
- 409 for request conflicts, stale_position_version, pending_order_exists, no_position, and pre-order business conflicts
- 503 for unavailable storage

Return safe reason codes and public messages. Never expose SQL, exception text, provider payloads, credentials, or local paths.

After an ambiguous/lost response, the client must look up the original request ID before retrying. A 404 does not authorize inventing a replacement ID automatically.

Keep the existing market/replay WebSockets unchanged. No paper-account notification WebSocket is required.

## Vue interface

Add a separate accessible section labeled exactly:

“Simulated account — no real orders”

Provide:

- Account name
- Starting cash input defaulting to $1,000
- Create account button
- Cash balance
- Shares held
- Exact/current average-cost view if available
- Position version and broader account state version
- Pending-order status
- Quantity input
- Buy button
- Sell button
- Close position button
- Hold button
- Wait button
- Order history
- Fill history
- Visible explanation of the next-eligible-observation fill rule
- Request IDs, order IDs, status, safe rejection reasons, quantities, prices, observation IDs, and timestamps

Requirements:

- All controls use native labels and keyboard operation.
- Announce meaningful status changes without repeated per-tick interruptions.
- Preserve input after a safe rejection when appropriate.
- Disable conflicting buy/sell/close controls while pending, but still enforce the guard on the backend.
- Keep hold/wait available and clearly explain that they create no order.
- Bind actions to the current account/context and expected_position_version.
- On stale_position_version, refresh current state and require user review; do not silently resubmit.
- Retire delayed responses after account/context/version/reset/mode/timeframe/replay generation changes or component unmount.
- Historical order lookup must not overwrite a newer current account projection.

Do not yet add the full completed-candle P&L panel; Prompt 09I will do that.

## Required constructed browser sequence

Use a disposable schema-v2 database and a labeled constructed source. No provider call.

1. Create an account with $1,000.
2. Submit buy 4 while flat; verify pending.
3. Deliver a new eligible observation at $100.
4. Verify one fill, cash $600, 4 shares, average cost $100.
5. Retry the identical buy request ID and payload.
6. Verify it returns the original result with no duplicate order/fill/mutation.
7. Submit sell 1.
8. Deliver a new eligible observation at $110.
9. Verify cash $710, 3 shares, average cost still $100, cumulative realized P&L $10.
10. Submit close with no client quantity.
11. Verify the stored accepted close quantity is exactly 3.
12. Deliver a new eligible observation at $105.
13. Verify cash $1,025, 0 shares, average cost unavailable, cumulative realized P&L $25.
14. Attempt to sell 1 while flat.
15. Verify a safe rejection and no fill/balance/position mutation.
16. Use hold and wait and verify neither creates an order or fill.
17. Restart the backend against the same disposable database.
18. Verify exactly three filled orders/fills remain, the rejected result remains understandable, cash is $1,025, shares are 0, and retrying a completed request still returns the original result.

Compare the Vue dashboard with an independent read-only SQLite query. Save a public-safe screenshot showing the final simulated account and order/fill history.

## Additional deterministic tests

Test:

- Account creation idempotency and conflicting reuse.
- Buy/sell/close validation.
- One pending order and concurrent acceptance.
- Idempotency lookup before pending/stale checks.
- Position-version semantics.
- State-version semantics.
- Exact average-cost arithmetic.
- Partial sale retains average cost.
- Close stores acceptance-time quantity.
- Insufficient cash.
- Oversell.
- Close from flat.
- Hold/wait no-op.
- Duplicate observation/event processing.
- Exact repeat exclusion.
- Correction/revision exclusion.
- Late observation exclusion.
- Equal-time independent observation acceptance by receipt order.
- Live/constructed 120-second freshness.
- Replay logical-clock behavior without wall-clock freshness.
- Hidden future replay rows cannot fill.
- Atomic rollback injection at order acceptance and fill transition.
- Restart persistence.
- Stable request lookup after ambiguous response.
- Safe bounded errors.
- Stale/delayed frontend response retirement.
- All Prompt 09F/09G and Part 4.1 regressions.

Use an independent accounting oracle for the $1,000 sequence. Production code must not call the oracle.

## Verification

Run:

- Complete backend suite with the established bounded Windows-compatible runner.
- Focused frontend checks.
- Python and JavaScript syntax checks.
- pip check.
- ESLint with zero warnings.
- Production build.
- Playwright suite where permitted.
- Production-only npm audit where reachable.
- SQLite integrity, foreign-key, schema-signature, account-ledger, and observation-preservation checks.
- Documentation link/anchor checks.
- Credential, private-path, runtime/generated-file, dependency, and staged-content scans.
- git diff --check.
- Final listener/process cleanup.

Routine tests must make zero Yahoo, broker, AI/model, or other external provider requests.

If managed loopback blocks the full Playwright suite, run the strongest safe routed/actual-Chrome checks, preserve all assertions, document the limitation, and provide one bounded normal-PowerShell command for the student.

## Documentation and evidence

Create:

- prompts/09h-part-4-2-simulated-execution.md
- A public-safe screenshot showing the constructed final account, $1,025 cash, zero shares, orders, and three fills.

Update only relevant existing documentation:

- README.md
- docs/design-pipeline.md
- docs/verification.md
- handoffs/current.md
- narrowly required source/test files

Clearly label all activity simulated and constructed. Do not imply profitability, advice, or real trading.

Record expected and observed values, database counts, request/order/fill identities, exact version changes, restart evidence, provider request counts, limitations, and exact changed-file scope.

## Stop condition

Do not stage, commit, push, merge, migrate runtime storage, modify main, or contact a provider.

Stop for review after implementation and verification. Report:

- Starting/final HEAD
- Local/tracking/actual remote SHAs
- Exact changed files
- Test/browser results
- Exact account/order/fill results
- Restart/idempotency evidence
- Protected database before/after evidence
- Provider/external request counts
- Remaining limitations
- Suggested commit subject:
  Add atomic simulated order execution
