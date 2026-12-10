Prompt 09J — Add deterministic sequential SMA backtesting

Work only in the project root containing AGENTS.md.

Read completely before acting:

- AGENTS.md
- README.md
- handoffs/current.md
- docs/part-4-2-implementation-plan.md
- docs/design-pipeline.md
- docs/verification.md
- prompts/09a-calculate-moving-averages.md
- prompts/09c-build-paper-trading.md
- prompts/09d-record-profit-and-loss.md
- prompts/09f-part-4-2-sma-implementation.md
- prompts/09h-part-4-2-simulated-execution.md
- prompts/09i-part-4-2-pnl-history.md
- existing candle, indicator, accounting, migration, API, Vue, and test code relevant to this checkpoint

Save this prompt verbatim as:

prompts/09j-part-4-2-backtesting.md

Do not modify instructor prompts or earlier supplemental prompt records.

## Mandatory preflight

Before editing, confirm:

- Active branch is `feature/assignment-4-part-2`.
- Local HEAD, tracking feature, and actual remote feature all equal:
  `850fd87351763f1ac98f7884162bf89df989b437`
- Local, tracking, and actual remote `main` all equal:
  `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`
- Worktree and index are clean.
- No Git operation is in progress.
- Ports 8000 and 5173 have no unrelated listeners.
- Protected recording remains schema 1 with 226 observations, integrity `ok`, zero foreign-key violations, no sidecars, and SHA-256:
  `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`

If anything differs, stop and report it.

Never modify, migrate, copy over, or write to the protected recording.

## Architecture and scope

Implement the approved deterministic historical backtest checkpoint using the existing schema-v2 tables:

- `historical_datasets`
- `historical_candles`
- `backtest_runs`
- `backtest_decisions`
- `backtest_orders`
- `backtest_fills`
- `backtest_equity_points`

Do not change the approved 13-table schema unless an actual contradiction makes implementation impossible. If so, stop for review.

Requirements:

- Add no dependencies and do not change dependency declarations or locks.
- Use explicit disposable schema-v2 databases only.
- Default startup must leave backtest storage unavailable unless an explicit validated backtest database is supplied.
- Never auto-create or auto-migrate a runtime database.
- Keep manual paper-account state completely separate from backtest state.
- Reuse the same verified pure indicator and accounting functions where applicable.
- Use a separate backtest persistence adapter.
- Keep both existing WebSocket contracts unchanged.
- Add no notification WebSocket, worker, queue, broker, AI model, agent, credential, or real trading behavior.
- Make zero Yahoo or external provider requests in this checkpoint.
- Label all backtests and outcomes as simulated.
- Do not claim that historical performance predicts future results.

## 1. Immutable constructed dataset import

Implement bounded immutable dataset storage and the planned endpoints:

- `GET /api/backtests/datasets`
- `POST /api/backtests/datasets/import`

The import endpoint must accept validated structured candle data and provenance, never an arbitrary filesystem path or URL.

Validate before one transaction:

- origin is `constructed` for this checkpoint
- source label
- AAPL only
- one supported interval
- requested and actual UTC ranges
- adjustment policy
- source timezone and normalized UTC timezone
- ordered unique candle timestamps
- strictly increasing candle indexes
- positive finite OHLC values
- high/low bounds containing open and close
- completed candles only for a runnable backtest
- end time after start
- availability time at or after candle completion
- integer nonnegative or null volume
- 1 through 10,000 candles
- canonical candle fingerprints
- canonical content and provenance hashes
- bounded valid metadata JSON

The server owns import time and canonical hashes.

Import must be idempotent by content/provenance identity. Reimporting the identical snapshot returns the existing dataset without duplicate candles. Invalid input must commit nothing.

The browser must never supply a local path, remote URL, SQL, or database filename.

Historical Yahoo retrieval is explicitly deferred to a later checkpoint.

## 2. Sequential backtest engine

Implement one deterministic Python event processor usable in both:

- stepwise mode, revealing one completed candle at a time
- batch mode, iterating the same stepwise processor over an immutable dataset

For every completed candle at index i, use this exact event order:

1. Resolve a pending order created by an earlier candle using the current candle’s open.
2. Perform all cash/holding validation and, if eligible, record the fill.
3. Do not expose the current candle’s high, low, or close to the fill calculation.
4. Mark the resulting position using the current candle’s close.
5. Write exactly one equity point for that completed candle.
6. Advance SMA calculations using only closes through index i.
7. Record the decision for index i using only the revealed prefix through i.
8. If that decision creates an eligible strategy action, submit a pending order for a later candle.

No decision may read a future candle.

A signal at candle i must never fill at candle i’s close. It may fill only at the first eligible later completed candle’s open.

Adjacent candles may share a clock boundary. Enforce later candle identity/index rather than requiring a strictly later timestamp.

## 3. Strategy behavior

Defaults shown in the application:

- short SMA: 5
- long SMA: 20
- initial cash: $10,000
- entry quantity: 10 whole shares
- AAPL, long-only
- zero fees
- zero slippage

Validate:

- windows are whole numbers from 1 through 500
- short window is smaller than long window
- initial cash is greater than zero and no more than $1,000,000,000
- quantity is a whole number from 1 through 1,000,000
- reject booleans, fractions, NaN, infinity, unsupported symbols, and malformed identifiers

Strategy rules:

- Warm-up creates no order.
- An upward crossover submits one buy only when flat.
- An upward crossover while already long creates no additional order.
- A downward crossover submits one close only when long.
- A downward crossover while flat creates no order.
- Repeated same-side/no-signal rows create no order.
- Record every candle’s decision, including warm-up, hold, wait, and skip, with a safe reason.
- At most one strategy order may be pending.
- A close snapshots the full positive holding at submission.
- Recheck cash and holdings when the pending order reaches the next candle.
- Never partially fill.
- A final pending order becomes `unfilled` with reason `no_next_candle`.
- Never force liquidation at the final candle.
- An open final position remains open and is valued using the final completed close.

## 4. Persistence and idempotency

Implement:

- `POST /api/backtests`
- `GET /api/backtests`
- `GET /api/backtests/{run_id}`
- `GET /api/backtests/{run_id}/decisions`
- `GET /api/backtests/{run_id}/orders`
- `GET /api/backtests/{run_id}/fills`
- `GET /api/backtests/{run_id}/equity`

Use bounded cursor pagination with limits from 1 through 100.

A run request includes:

- stable UUID request ID
- dataset ID and expected content/provenance identity
- short and long windows
- initial cash
- whole-share entry quantity
- zero-fee and zero-slippage assumptions

Rules:

- Resolve an existing request ID before creating a run.
- Identical retry returns the original run and results after restart.
- Conflicting reuse returns a safe HTTP 409 without mutation.
- Unknown opaque IDs return 404.
- Invalid inputs return safe 422 responses.
- Unavailable storage returns 503.
- Never return SQL, provider payloads, exception details, credentials, or local paths.
- The browser cannot select an arbitrary candle as a fill.
- Backtest runs have no manual `paper_account_id`.
- Manual accounts, orders, fills, P&L rows, and resets remain unchanged.

Persist:

- one decision per candle
- indicator values and retained-side/crossover evidence
- information-prefix index equal to candle index
- candle/settings fingerprints
- action and reason
- accepted orders
- fills with separate signal, execution, and availability times
- one close-equity point per completed candle
- exact peak and drawdown values
- final summary
- an unfilled final order when applicable

A failed run must return a safe failure code. Do not publish fabricated terminal metrics. Preserve only valid committed evidence according to the approved transaction design.

## 5. Exact constructed 11-candle reference

Import an immutable constructed one-minute AAPL dataset beginning at:

`2026-11-09T14:30:00Z`

Use these eleven candles:

| Candle | Open | High | Low | Close | SMA 2 | SMA 3 | Crossover |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| 1 | 12 | 14 | 11 | 13 | Unavailable | Unavailable | None |
| 2 | 12 | 13 | 9 | 10 | 11.5 | Unavailable | None |
| 3 | 9 | 10 | 6 | 7 | 8.5 | 10 | None |
| 4 | 8 | 14 | 7 | 13 | 10 | 10 | None |
| 5 | 14 | 20 | 13 | 19 | 16 | 13 | Upward |
| 6 | 8 | 9 | 6 | 7 | 13 | 13 | None |
| 7 | 6 | 7 | 0.5 | 1 | 4 | 9 | Downward |
| 8 | 12 | 14 | 11 | 13 | 7 | 7 | None |
| 9 | 14 | 20 | 13 | 19 | 16 | 11 | Upward |
| 10 | 18 | 21 | 17 | 20 | 19.5 | 52/3 | None |
| 11 | 18 | 19 | 0.5 | 1 | 10.5 | 40/3 | Downward |

Run this fixture with:

- SMA 2/3
- initial cash $1,000
- entry quantity 4
- zero fees
- zero slippage

Required order/fill sequence:

- Candle 5 upward signal submits a buy.
- It cannot fill at candle 5 close 19.
- It fills four shares at candle 6 open 8.
- Candle 7 downward signal submits a close.
- It fills four shares at candle 8 open 12, realizing 16.
- Candle 9 upward signal submits another buy.
- It fills four shares at candle 10 open 18.
- Candle 11 downward signal submits a close.
- No later candle exists, so the final close is `unfilled/no_next_candle`.
- The final four-share position remains open.

Required close-equity sequence:

`1000, 1000, 1000, 1000, 1000, 996, 972, 1016, 1016, 1024, 948`

Required final summary:

- cash: 944
- quantity: 4
- average cost: 18
- cumulative realized P&L: 16
- unrealized P&L: -68
- total P&L: -52
- final equity: 948
- absolute return: -52
- percentage return: -5.2%
- maximum drawdown: `19/256` = `7.421875%`
- orders: 4
- filled orders: 3
- fills: 3
- unfilled orders: 1
- final order reason: `no_next_candle`
- final position remains open

Maximum drawdown must be computed exactly from the close-equity sequence, including initial equity, using:

`(peak equity − current equity) / peak equity`

Do not calculate drawdown using prices alone.

## 6. No-look-ahead and reproducibility proof

Add explicit tests proving:

- Every decision’s information prefix ends at its own candle index.
- A fill reads the next candle’s open but not its high, low, or close before execution.
- Mutating or appending only future candles cannot change earlier SMA values, signals, decisions, orders, fills, or equity points.
- Candle 5’s signal fills at candle 6 open 8, never candle 5 close 19.
- Batch and stepwise processing produce identical ordered decisions, orders, fills, equity points, final summaries, and dataset identity.
- Restarting the backend preserves the immutable dataset and run.
- Identical retry returns the same run without duplicate rows.
- Conflicting request reuse changes nothing.
- Insufficient-history datasets complete with warm-up decisions and zero trades.
- The final close remains unfilled and the open position remains valued.
- Routine automated checks make zero external requests.

Use a genuinely independent Fraction/SQLite reference for expected values. Do not derive the oracle by calling production backtest functions.

## 7. Vue backtest workstation

Add a separate accessible section titled:

`Historical backtest — simulated`

Include:

- saved immutable dataset selection
- dataset origin/source
- symbol and interval
- candle count and UTC range
- content fingerprint
- SMA window inputs
- starting cash
- entry quantity
- explicit zero-fee and zero-slippage assumptions
- Run backtest button
- progress/completed/failed states
- final cash and open position
- realized, unrealized, and total P&L
- final equity
- absolute and percentage return
- maximum drawdown
- order/fill counts
- unfilled final-order explanation
- warning that historical simulated results are not financial advice and do not establish future profitability

Show:

- an equity curve
- an equivalent accessible equity/drawdown table
- decision history including warm-up/hold/wait/skip reasons
- order history
- fill history with separate signal, execution, and availability times
- pending/unfilled order status
- dataset provenance and run settings

Support keyboard access and screen-reader-readable tables. Do not rely only on color.

Handle and visibly distinguish:

- no datasets
- empty selection
- warm-up
- insufficient history
- failed run
- unavailable storage
- invalid settings
- request conflict
- stale selection or delayed response
- open final position
- unfilled final order

Abort or retire delayed requests after dataset, run, or configuration selection changes. A stale response must never replace the currently selected run.

The UI must not calculate trading, P&L, return, or drawdown values.

## 8. Automated and browser verification

Add focused backend, frontend, and Playwright tests for:

- immutable dataset import and idempotency
- invalid OHLC/order/time/completion/count rejection
- exact SMA/crossover rows
- exact decision/order/fill sequence
- exact equity sequence and final summary
- exact maximum drawdown
- batch versus stepwise equality
- no-future-data traps
- final unfilled close
- open final position
- restart persistence
- request idempotency/conflict
- insufficient-history behavior
- pagination and safe validation
- delayed-response retirement
- all prior health, outage/recovery, chart, replay, indicators, saved configurations, paper execution, P&L, and reset regressions

Run:

- complete backend tests
- focused frontend checks
- Python and JavaScript syntax
- `pip check`
- ESLint with zero warnings
- production build
- complete Playwright suite with the existing 180-second global bound when loopback permits
- `git diff --check`
- documentation/link/safety/preservation checks
- listener cleanup on ports 8000 and 5173

If the complete suite genuinely needs a larger global bound because of the added test, preserve every individual timeout and use the smallest justified bounded increase. Document preliminary and final results separately.

Do not claim browser success unless the complete suite actually passes.

Create and visually inspect:

`docs/evidence/09j-constructed-backtest.png`

The evidence should clearly show:

- constructed/simulated labeling
- SMA 2/3 settings
- the equity curve or readable equivalent
- final equity 948
- final open quantity 4 at average cost 18
- realized 16
- unrealized -68
- total P&L -52
- return -5.2%
- maximum drawdown 7.421875%
- three fills
- final unfilled close with `no_next_candle`

Ensure the image contains no private path or sensitive metadata.

## 9. Documentation and preservation

Update only relevant files:

- README.md
- docs/design-pipeline.md
- docs/verification.md
- handoffs/current.md
- prompt index or AI disclosure only if genuinely required

Clearly distinguish:

- constructed deterministic backtest evidence
- future historical Yahoo evidence
- recorded/replay evidence
- existing live evidence

Document what this backtest establishes:

- deterministic strategy execution for the saved fixture
- no-look-ahead event ordering
- exact accounting
- reproducibility

Document what it does not establish:

- future profitability
- real execution quality
- liquidity, slippage, fees, spread, latency, or market impact
- tick-level historical correction timing
- results on other symbols, intervals, or regimes

Preserve:

- protected Part 4.1 recording
- manual paper accounts and P&L history
- prior evidence and commits
- instructor prompts
- dependency files and locks
- existing WebSocket contracts
- default startup behavior

Do not perform runtime migration, historical Yahoo retrieval, CI/GitHub Actions work, Decision API, agent/chat work, video recording, final report preparation, merge, or Canvas submission in this checkpoint.

## Review checkpoint

Stop after implementation and verification.

Do not stage, commit, push, merge, or migrate runtime storage.

Report:

- implemented behavior
- exact 11-candle decisions, orders, fills, equity sequence, and final metrics
- proof of no-look-ahead behavior
- batch/stepwise comparison
- dataset and run idempotency
- API-operation count and unchanged WebSockets
- backend/frontend/browser totals
- provider/external-request counts
- protected recording schema/count/integrity/hash
- listener cleanup
- exact changed-file scope
- full `git status --short`
- limitations and deferred historical Yahoo/CI work
- suggested commit subject:

`Add deterministic sequential SMA backtesting`

If any required result is unverified, state it plainly and stop for review.