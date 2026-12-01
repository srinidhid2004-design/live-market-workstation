# Supplemental Prompt 09e - Part 4.2 foundation

Student-provided planning checkpoint, December 1, 2026. The attached text is preserved below with only its private absolute project path replaced by a project-root reference. Instructor prompts 09a-09d remain unchanged.

The initial request below is historical. The student's [approved refinements](#approval-and-planning-finalization-follow-up) govern the final plan. Only the reviewed planning documents may be published through a manually executed normal-PowerShell block; implementation and any merge into main remain outside this checkpoint.

Work in the existing repository:

`live-market-workstation (existing project root)`

Begin Assignment 4, Part 2: Indicators, Simulated Trading, and Backtesting.

Read completely before acting:

- `AGENTS.md`
- `README.md`
- `AI-USE.md`
- `docs/design-pipeline.md`
- `docs/verification.md`
- `handoffs/current.md`
- Instructor prompts `09a-calculate-moving-averages.md` through `09d-record-profit-and-loss.md`
- Relevant existing candle, replay, SQLite, FastAPI, Vue, and browser-test files

This is a planning and governance checkpoint. Do not implement the SMA, trading, accounting, or backtesting features yet.

## Repository gate

Verify and report:

- Current branch and exact HEAD
- Local and remote `main`
- Clean worktree and index
- Public origin URL
- Part 4.1 final publication commit `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`
- Existing dependency locks and environments
- Existing SQLite schema version, API routes, frontend components, and test commands
- No tracked credential, runtime database, dependency directory, cache, or build output

Create `feature/assignment-4-part-2` from the synchronized final `main`. Do not change or push `main`.

Do not commit or push during this checkpoint. Preserve all Part 4.1 commits, evidence, instructor prompts, and submitted report history.

## Part 4.2 product boundary

All trading must remain simulated. The application must:

- Never connect to a broker
- Never place a real order
- Never present financial advice
- Never promise or imply profitability
- Clearly label simulated accounts, orders, fills, P&L, and backtests
- Keep live, recorded, replay, constructed, and historical/backtest data visibly distinct

Update `AGENTS.md` only as needed to authorize the Part 4.2 scope while preserving all Part 4.1 safety and evidence rules.

## Required design decisions

Create `docs/part-4-2-implementation-plan.md` that defines the following before implementation.

### Indicators and signals

- Default SMA windows: short 5 and long 20, while allowing valid user-selected positive whole-number windows with `short < long`.
- Production calculations occur in Python.
- SMA input consists only of completed candle closes.
- No SMA value exists until the complete window is available.
- The first comparable SMA pair establishes a side but produces no crossover.
- Equality retains the previous non-equal side.
- Only a change from below to above or above to below produces a confirmed crossover.
- Compare using full precision and round only for display.
- A forming candle cannot produce a confirmed signal or simulated order.
- If the interface previews a forming-candle value, label it clearly as provisional, visually distinguish it from confirmed values, and never persist or trade from it.
- Batch and incremental/replay calculations must produce identical confirmed values and signals.
- The instructor’s 2/3-window fixture remains the required hand-calculated reference.
- Use an independent trusted reference for verification, such as a separately implemented oracle or pandas rolling calculations, without making the production implementation depend on that oracle.
- The instructor’s rolling-range indicator and saved configuration behavior will be implemented through the common indicator interface after SMA correctness is established.

### Manual simulated account

Define a long-only, single-currency educational paper account:

- Whole-share quantities only
- No short selling
- No margin or borrowing
- Zero commission and zero slippage for the required known examples
- Configurable starting cash, with a documented default
- Buy, partial sell, close, hold, and wait behavior
- Hold and wait create no order
- Accepted orders fill only at the next eligible market observation after submission
- Pending orders remain pending until a valid eligible price arrives
- Recheck cash and holdings atomically when filling
- Reject invalid quantities, insufficient cash, overselling, duplicate conflicting requests, and unsupported symbols
- Stable request IDs prevent duplicate orders or fills
- Orders, fills, cash, positions, cost basis, and P&L changes use explicit SQLite transactions
- Manual account state remains separate from disposable backtest state

### Accounting

Use weighted-average purchase cost for the long-only account.

Define and document:

- Cash
- Position quantity
- Average cost
- Market value
- Cumulative realized P&L
- Unrealized P&L
- Total equity
- Total P&L
- Valuation price, source, candle time, and completion state
- Behavior when no usable valuation exists
- Idempotent P&L snapshots
- Preservation of earlier accounting history

The instructor’s $1,000 known example must remain an exact acceptance test.

### Backtesting

Use a sequential event-driven backtest so each decision has only information available at that time.

Required default rules:

- User chooses a historical candle dataset, SMA windows, initial cash, and whole-share order quantity.
- Default demonstration parameters are SMA 5/20, $10,000 initial cash, and 10 shares per entry.
- Only completed candles contribute to confirmed indicators.
- A crossover confirmed at completed candle close `t` may submit an order at `t`.
- That order fills at the next eligible completed candle’s open, never at the signal candle’s close.
- If no later candle exists, the order remains unfilled and is reported as such.
- Upward crossover attempts a long entry when flat.
- Downward crossover closes the existing long position.
- Repeated same-side signals create no additional order.
- Cash and position validation use the same accounting rules as the paper account.
- An open position at the final candle is marked to the final completed close and is not silently forced closed.
- Results distinguish realized and unrealized P&L.
- Record the candle and indicator information supporting every decision.
- Preserve signal time separately from fill time.
- No look-ahead access, future-candle reads, global full-series decisions, or retroactive order placement.
- Backtest records must remain separate from the live/manual paper account.

Results should include:

- Initial and final cash
- Final position and average cost
- Realized and unrealized P&L
- Final equity
- Absolute and percentage return
- Orders, fills, and skipped/rejected actions
- Equity curve
- Maximum drawdown
- Trade history with signal and execution evidence
- Dataset symbol, interval, source, date range, candle count, and retrieval/import time
- Explicit educational and historical-performance limitations

A positive return is not required and must not be represented as evidence of future performance.

### Historical data and reproducibility

Plan two evidence paths:

1. Deterministic constructed fixtures for automated correctness, accounting, no-look-ahead, and browser tests.
2. A bounded, labeled Yahoo historical-data observation for the demonstration, stored or snapshotted so routine tests and peer review do not require a live network request.

Document Yahoo/yfinance limitations, requested interval, adjustment choice, timezone handling, missing bars, retrieval time, and the distinction between historical download and the Part 4.1 live WebSocket feed.

Do not make a Yahoo request during this planning checkpoint.

### Persistence and schema migration

Inspect schema version 1 and propose a transactional, forward-only Part 4.2 schema migration that preserves all Part 4.1 observations.

Define the exact planned tables, columns, constraints, foreign keys, idempotency keys, and indexes for:

- Indicator configurations
- Paper accounts
- Orders
- Fills
- Positions or equivalent derived account state
- P&L snapshots
- Backtest runs
- Backtest decisions/orders/fills
- Backtest equity points

Explain which values are stored facts and which are reproducible derived values. Define reset behavior that cannot erase the Part 4.1 recording accidentally.

Do not initialize or modify the runtime database during this checkpoint.

### API and interface plan

Define the planned `/api` routes and WebSocket effects for:

- Indicator types and saved configurations
- Indicator values and crossover evidence
- Paper account state
- Order submission and history
- Fill and P&L history
- Backtest creation, results, and prior runs

Define the Vue interface sections:

- SMA lines, legend, parameters, and confirmed crossover markers
- Provisional-versus-confirmed explanation
- Current confirmed signal
- Clearly labeled simulated account summary
- Buy, sell, close, hold, and wait controls
- Pending/rejected/filled order history
- Realized and unrealized P&L
- Backtest configuration and results
- Equity curve and trade table
- Failure, empty, warm-up, insufficient-history, and unavailable-price states
- Keyboard and screen-reader-readable equivalents for chart-only information

### Verification and CI plan

Define exact checks for:

- Instructor hand-calculated SMA/crossover fixture
- Independent trusted-reference comparison
- Batch versus incremental equality
- Forming-candle exclusion and provisional labeling
- Known manual-account and P&L examples
- Duplicate request and restart persistence
- Insufficient cash and oversell rejection
- No-look-ahead backtest behavior
- Signal-time versus next-candle fill-time separation
- Open final position valuation
- Batch backtest versus stepwise event replay equality
- Browser operation of indicators, simulated orders, account history, and backtesting
- Backend tests, frontend tests, ESLint, production build, production audit, SQLite integrity, and clean service shutdown
- A clean checkout following only the README
- GitHub Actions running deterministic offline checks on pushes without Yahoo access, credentials, or the ignored runtime database

Plan an evidence matrix that clearly labels:

- Hand-calculated
- Independent-reference
- Constructed
- Mocked
- Recorded
- Historical Yahoo
- Live Yahoo
- Automated browser
- Manual browser

## Documentation changes

Create or update only the planning and continuity records necessary for this checkpoint:

- `AGENTS.md`
- `README.md`
- `docs/part-4-2-implementation-plan.md`
- `docs/design-pipeline.md`
- `docs/verification.md`
- `handoffs/current.md`
- `prompts/09e-part-4-2-foundation.md`
- Prompt index if one exists

Do not change application source, tests, dependency declarations, lockfiles, runtime databases, Part 4.1 evidence images, or `report.md` during this checkpoint.

Run Markdown/local-link consistency, credential/private-path scans, instructor-prompt hash checks, and `git diff --check`.

Finish by reporting:

- Branch and exact starting SHA
- Current architecture inventory
- Proposed schema migration
- Planned API surface
- Indicator and crossover rules
- Manual execution and accounting assumptions
- Backtest execution and no-look-ahead rules
- Verification/evidence matrix
- Exact changed files
- Checks performed
- Decisions that still need student approval
- Confirmation that nothing was committed or pushed

Stop for review before implementation.

## Approval and planning finalization follow-up

Student instruction, December 1, 2026, preserved below. This approves the plan with refinements and requests preparation of the manual publication block. It does not authorize implementation or Git writes from the managed session.

The Part 4.2 implementation plan is approved with the following final decisions and scope refinements.

Update the planning and continuity documents only. Do not implement SMA, indicator, account, trading, P&L, migration, backtesting, historical retrieval, or CI behavior yet.

### Approved decisions

- Manual simulated account default: $1,000 USD.
- Manual scope: AAPL, whole shares, long-only, no margin, borrowing, shorting, commission, or slippage.
- Backtest defaults: SMA 5/20, $10,000 initial cash, and 10 shares.
- Instructor fixtures use their specified 2/3 windows and $1,000 examples.
- Exact `Decimal`/`Fraction` arithmetic and canonical persisted forms are approved.
- Half-even cent rounding is display-only.
- Proposed resource limits are approved.
- Completed partial-coverage candles may contribute to confirmed indicators, with coverage remaining visible.
- Forming candles produce no confirmed SMA value, crossover, or strategy order.
- Omit the provisional forming-candle preview for Part 4.2.
- Corrections and late arrivals may update visible derived history only when revealed; they never retroactively create, move, cancel, or duplicate a simulated fill.
- The 120-second receipt-relative freshness rule applies only to live/constructed manual execution evidence.
- Replay uses its logical receipt-order clock and does not compare historical events with the current wall clock.
- Reset archives the prior account and creates a new context. It never deletes observations or prior accounting history.
- The later historical demonstration may make one separately authorized, bounded, unadjusted AAPL daily retrieval with complete provenance and a saved immutable snapshot.
- Routine automated checks remain offline.
- No new dependency is approved or required at this planning checkpoint.

### Manual-order simplification

For the first verified implementation:

- Permit at most one pending manual order per simulated account.
- Reject another buy, sell, or close request while an order is pending, using a safe fixed business-rejection code.
- Hold and wait remain no-order actions.
- A close request snapshots the entire position quantity held at acceptance.
- Store that quantity on the accepted order.
- Recheck the stored quantity against the position when the fill becomes eligible.
- Do not let shares acquired after submission silently increase the close quantity.
- If the required quantity is no longer available, reject the pending close atomically without a partial fill.
- Continue using one full fill per accepted order.
- Backtests naturally have at most one pending strategy order because a signal fills, rejects, or becomes unfilled at the next eligible candle before another action is processed.

Update the proposed schema and tests so close orders store their resolved positive quantity rather than a nullable quantity determined later.

### Part 4.1 database protection

Strengthen the migration boundary:

- The original ignored Part 4.1 `backend/data/observations.sqlite3` recording and its documented hash must never be migrated or modified during normal development.
- Migration implementation and automated checks use disposable byte-for-byte copies.
- Before any separately authorized runtime migration, create and verify an ignored archival copy and record both hashes.
- Part 4.1 replay must continue to open the original version-1 database read-only.
- A Part 4.2 writable runtime may use a separately copied and explicitly migrated version-2 database.
- Do not claim that a migrated whole-file hash matches the original capture.
- Do not perform a migration during this planning checkpoint.

### API scope guardrail

The required Part 4.2 implementation should use HTTP for indicator configuration, paper-account state/actions/history, and bounded backtest execution/results.

Keep the existing market and replay WebSockets unchanged and compatible.

Treat the proposed paper-account and backtest notification WebSockets as deferred enhancements. They must not be implemented unless later testing demonstrates that HTTP refresh after committed actions cannot satisfy the required interface. Their absence must not block Part 4.2 completion.

### Planning checkpoint finalization

Update only the existing planning-scope files as necessary:

- `AGENTS.md`
- `README.md`
- `docs/part-4-2-implementation-plan.md`
- `docs/design-pipeline.md`
- `docs/verification.md`
- `handoffs/current.md`
- `prompts/09e-part-4-2-foundation.md`

Preserve every instructor prompt, Part 4.1 report, source file, test, dependency file, evidence image, and runtime database.

Run:

- Markdown and local-link/anchor checks
- Credential and private-path scans
- Instructor-prompt and protected-file hash checks
- `pip check`
- SQLite read-only integrity/hash checks
- `git diff --check`
- Port-listener check

Then provide one exact normal-PowerShell block that:

1. Confirms the branch is `feature/assignment-4-part-2` at starting SHA `4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f`.
2. Stages only the approved planning files.
3. Shows and validates the staged diff.
4. Commits with subject `Plan Assignment 4.2 implementation`.
5. Pushes only `feature/assignment-4-part-2`.
6. Confirms the local and remote feature SHAs match.
7. Confirms `main` and `origin/main` remain unchanged.
8. Confirms the worktree and index are clean.

Do not merge into `main`. Stop after preparing the reviewed manual publication block and report the exact changed files and final decisions.
