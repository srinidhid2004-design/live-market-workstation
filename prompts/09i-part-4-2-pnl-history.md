Prompt 09I — Add simulated P&L history, completed-candle valuation, and safe account reset

Work only inside:

The live-market-workstation repository root

Read completely before acting:

- AGENTS.md
- README.md
- handoffs/current.md
- docs/part-4-2-implementation-plan.md
- docs/design-pipeline.md
- docs/verification.md
- prompts/09d-record-profit-and-loss.md
- prompts/09h-part-4-2-simulated-execution.md
- the existing indicator, candle, replay, paper-account, paper-math, route, migration, Vue, and test code relevant to this checkpoint

Save this prompt verbatim as:

prompts/09i-part-4-2-pnl-history.md

Do not alter instructor prompts 01–14 or prior supplemental prompts.

## Mandatory preflight

Before editing, confirm:

- Active branch is `feature/assignment-4-part-2`.
- Local HEAD, tracking feature, and actual remote feature all equal:
  `bae93121f91a0d672237b15bbc767f38cad7bad0`
- Local, tracking, and actual remote `main` all remain:
  `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`
- Worktree and index are clean.
- No Git operation is in progress.
- Ports 8000 and 5173 have no unrelated listeners.
- Protected recording remains schema 1 with 226 observations, integrity `ok`, zero foreign-key violations, no sidecars, and SHA-256:
  `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`

If any condition differs, stop and report it. Never modify or migrate the protected recording.

## Dependency and architecture boundary

Use the existing Python, Vue, SQLite, exact-arithmetic, candle, replay, and paper-account architecture.

- Add no dependencies and change no dependency declarations or locks.
- Use only explicit disposable schema-v2 database copies for writable tests.
- Do not change the approved 13-table schema unless an actual contradiction makes implementation impossible. If so, stop for review.
- Keep the existing market and replay WebSocket contracts unchanged.
- Add no broker, model, agent, Decision API, credentials, external provider, or real trading behavior.
- Make zero Yahoo or other external application requests.
- Everything must be visibly labeled simulated.
- Vue must render server-owned financial results and must not calculate P&L itself.

## 1. Completed-candle valuation

Extend the shared paper-account service so an open simulated position receives an immutable valuation snapshot when a completed candle becomes available in that account’s currently revealed context.

Use the existing `paper_pnl_snapshots` table. Do not create a parallel ledger.

A qualifying completed-candle event must include and validate:

- account and context identity
- source and data mode
- AAPL symbol
- interval
- completed candle timestamp
- completion state
- coverage
- canonical candle-content fingerprint
- revealed observation/prefix watermark
- evaluation time
- valuation source and time
- positive candle close used as the mark

Rules:

- Forming candles never create confirmed P&L snapshots.
- A completed-candle mark creates no order or fill.
- Only information revealed in the active live, constructed, or replay prefix may be used.
- Replay must never read future stored observations.
- Compute using exact Python Decimal/Fraction arithmetic.
- Reprocessing the same event must create no duplicate row and consume no additional account version.
- Event identity must include account/context, source, symbol, interval, candle timestamp, and canonical completed-candle fingerprint.
- A later revealed correction that changes the latest eligible completed candle may append a new snapshot while preserving the earlier row.
- A correction to an older candle may update chart/indicator evidence but must not move the account’s current valuation time backward or replace the latest mark.
- Never rewrite fill prices or earlier P&L rows.
- Each committed completed-candle valuation advances account `state_version` exactly once but never changes `position_version`.
- If there is no open position, do not create routine completed-candle valuation rows. Existing fill snapshots must still preserve the flat result.

Reuse one trusted backend event-processing path for live, constructed, and replay contexts. Do not let the browser select an arbitrary stored observation or future candle.

## 2. Exact account valuation

For an account with initial cash I, current cash C, quantity q, average cost a, realized P&L R, and usable mark m, return:

- Market value V = q × m
- Equity E = C + V
- Unrealized P&L U = q × (m − a)
- Total P&L T = R + U = E − I

Rules:

- Weighted-average cost remains unchanged after a partial sale.
- A flat account has market value 0, unrealized P&L 0, equity equal to cash, and total P&L equal to cumulative realized P&L without requiring a quote.
- An open account without a usable mark must return market value, unrealized P&L, equity, total P&L, valuation price, and valuation time as unavailable/null.
- Cash, quantity, average cost, and cumulative realized P&L remain known when valuation is unavailable.
- Preserve exact rational/decimal values server-side. Round only display strings using the project’s existing half-even display convention.

Extend the bounded account GET response with the latest usable valuation projection without changing existing meanings.

## 3. P&L history API

Implement the planned bounded endpoint:

GET /api/paper/accounts/{account_id}/pnl

Return cursor-paginated immutable snapshots, with a validated limit from 1 through 100.

Each row must expose enough information for a reviewer to understand and independently audit it:

- snapshot ID
- simulated label
- account and symbol
- event type and stable event identity
- linked fill ID when applicable
- revealed prefix/observation identity
- evaluation timestamp
- valuation source
- valuation timestamp
- interval and completed-candle timestamp when applicable
- completion state and candle fingerprint
- valuation price
- cash
- quantity
- average cost
- position version
- market value
- cumulative realized P&L
- unrealized P&L
- equity
- total P&L

Use safe nulls and `Unavailable` display values rather than invented zeros when an open position lacks a valid mark.

Keep responses bounded and reject malformed account IDs, cursors, and limits safely.

## 4. Vue P&L presentation

Extend the existing simulated-account panel with:

- a clearly titled “Simulated P&L — no real orders” section
- current valuation summary
- valuation source and UTC time
- market value
- cumulative realized P&L
- unrealized P&L
- equity
- total P&L
- an accessible immutable P&L-history table
- event type and fill/candle context
- loading, empty, unavailable, and safe failure states

The table must be understandable using keyboard and screen-reader semantics. Do not rely only on color. Preserve valid displayed history during a failed refresh.

Retire or ignore delayed responses after account selection, replay generation, context, or reset changes. A stale response must never replace a newer account projection.

## 5. Safe account reset

Implement the approved explicit reset endpoint:

POST /api/paper/accounts/{account_id}/reset

Reset must require:

- an explicit confirmation value
- a stable reset request ID
- a validated new account name
- validated starting cash, defaulting to $1,000 when omitted
- the currently expected account state/version needed to reject stale resets safely

Inside one `BEGIN IMMEDIATE` transaction:

- Resolve an identical prior reset request before stale-version checks.
- Archive the old account.
- Increment the old account’s state version for the archive/reset mutation.
- Cancel its single pending order, if present, with reason `account_reset`.
- Create a new active account with a new backend-generated context ID.
- Preserve the same source, symbol, data mode, and replay range.
- Create one new flat position at position version 0.
- Link the new account through `supersedes_account_id`.
- Preserve all old orders, fills, snapshots, balances, P&L history, and observations.
- Create no close order, no fill, and no P&L snapshot merely because reset occurred.
- Delete no rows and accept no filesystem path.

Idempotency rules:

- An identical reset request returns the same new account after restart without another mutation.
- Reusing the same request ID with a different payload returns a fixed safe conflict.
- A stale expected version returns a safe conflict without archiving or creating anything.
- An archived account cannot accept new trading actions.
- Failed or rolled-back resets leave both accounts and any pending order unchanged.

Add an explicit Vue confirmation flow. After success, select the new account and show that the old account is archived with its history still available. Never present reset as deleting history.

## 6. Required deterministic reference

Use a disposable constructed schema-v2 database. Start with $1,000 and produce exactly these five P&L events:

| Event | Cash | Shares | Average cost | Market value | Realized | Unrealized | Equity | Total P&L |
| Initial relevant event | — | — | — | — | — | — | — | — |
| Buy 4 at 100 | 600 | 4 | 100 | 400 | 0 | 0 | 1000 | 0 |
| Completed-candle value at 110 | 600 | 4 | 100 | 440 | 0 | 40 | 1040 | 40 |
| Sell 1 at 110 | 710 | 3 | 100 | 330 | 10 | 30 | 1040 | 40 |
| Completed-candle value at 95 | 710 | 3 | 100 | 285 | 10 | -15 | 995 | -5 |
| Close stored 3 at 105 | 1025 | 0 | Unavailable | 0 | 25 | 0 | 1025 | 25 |

The persisted P&L history must contain exactly the five rows after the buy, first valuation, partial sale, second valuation, and close. Do not add a separate initial snapshot unless the existing approved schema explicitly requires it; the instructor sequence requires five event rows.

Confirm:

- exactly three fills
- valuation events create no orders
- final cash $1,025
- final quantity 0
- cumulative realized P&L $25
- final unrealized P&L 0
- final equity $1,025
- final total P&L $25
- partial sale retains average cost 100
- direct read-only SQLite calculations match the API and Vue
- results remain identical after backend restart
- duplicate event delivery creates no duplicate row
- a forming candle creates no row
- a valid corrected latest completed candle can append a new event
- an older correction cannot move the current valuation backward

Also retain the separate average-cost regression: buy 2 at 100 and 2 at 120, then sell 1 at 130, producing average cost 110 and realized P&L 20 with three shares remaining at average cost 110.

## 7. Reset reference

After capturing the five-row history:

- Perform a confirmed reset to a new $1,000 account.
- Verify the old account is archived.
- Verify all five old P&L rows and all three fills remain readable.
- Verify the new account is active, flat, has cash $1,000, position version 0, and no orders, fills, or P&L rows.
- Verify reset creates no close fill.
- Verify identical retry returns the same new account.
- Verify conflicting reuse creates nothing.
- Verify restart preserves the reset link and both account histories.
- Add a separate pending-order reset case and confirm the pending order becomes cancelled with `account_reset`.

## 8. Automated verification

Add or update focused backend, frontend, and browser tests for:

- exact five-row P&L arithmetic
- fill and completed-candle event identity
- duplicate suppression and state-version behavior
- forming-candle exclusion
- corrected latest candle versus older correction
- unavailable open-position valuation
- flat-account zero valuation
- pagination and validation
- restart persistence
- reset atomicity, idempotency, conflict handling, rollback, pending-order cancellation, and preserved history
- stale/delayed frontend-response rejection
- all prior health, outage/recovery, chart, replay, SMA, configurable-indicator, and simulated-execution regressions

Use direct SQLite queries as an independent reference, not the production calculation functions.

Run:

- the complete backend test suite
- focused frontend checks
- JavaScript and Python syntax checks
- `pip check`
- ESLint with zero warnings
- production build
- complete Playwright suite with the current 180-second global bound when loopback access permits
- `git diff --check`
- documentation/link/safety scans
- listener cleanup verification for ports 8000 and 5173

If the managed shell blocks loopback, complete all safe non-loopback and routed checks, document the limitation, and provide exactly one normal-PowerShell command for the final complete suite. Do not claim the complete browser suite passed unless it actually passed.

Create and visually inspect:

docs/evidence/09i-constructed-pnl.png

The screenshot should show the simulated label, the exact five-row P&L evidence, current totals, valuation sources/times, and the preserved archived account/new reset account state if it remains readable at a useful scale. Ensure it contains no private path or sensitive metadata.

## 9. Documentation and preservation

Update only relevant documentation:

- README.md
- docs/design-pipeline.md
- docs/verification.md
- handoffs/current.md
- prompt index/AI disclosure only if genuinely necessary

Clearly distinguish:

- constructed deterministic evidence
- recorded/replay evidence
- live evidence
- future historical/backtest evidence

State that simulated results are not financial advice and do not establish future profitability.

Preserve:

- all prior commits
- instructor prompts
- Part 4.1 report and evidence
- 09F/09G/09H evidence
- protected recording and its exact SHA-256
- dependencies and locks
- existing WebSocket contracts
- earlier account ledgers

Do not start runtime migration, historical Yahoo retrieval, backtesting, GitHub Actions, Decision API, chat/agent work, video recording, final report work, merge, or Canvas submission in this checkpoint.

## Review checkpoint

Stop after implementation and verification.

Do not stage, commit, push, merge, or migrate the protected runtime database.

Report:

- implemented behavior
- exact P&L and reset results
- API-operation count and confirmation that both existing WebSockets are unchanged
- backend/frontend/browser test totals
- provider/external-request counts
- protected database schema/count/integrity/hash
- listener cleanup
- exact changed-file scope
- full `git status --short`
- remaining limitations
- suggested commit subject:

`Add simulated P&L history and safe reset`

If any acceptance requirement cannot be verified, state it plainly and stop for review.