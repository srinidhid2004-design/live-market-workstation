Continue Assignment 4, Part 3 with Prompt 10B: bounded live OpenAI verification and evidence.

Starting checkpoint:

Branch:
feature/assignment-4-part-3

Expected feature commit:
64e44a8435ec849a37a40a5fbcbcc3b8b4ebb4f1

Expected main:
659a77b8c610b1f916aed5e661f696d1c4fc4d50

Prompt 10A and hosted Windows workflow #15 are green. The deterministic fake-provider implementation, decision API, checked simulated bot, grounded chat, chart vision, and WebRTC audio paths already pass automated tests.

The original API key was treated as locally exposed and revoked. I created a rotated project-scoped replacement and stored it securely. Never ask me to paste it into Codex, chat, source code, files, GitHub, logs, screenshots, or documentation.

TIME AND SCOPE

Timebox this checkpoint to 90 minutes.

Do not add optional features, additional providers, models, indicators, tickers, agents, UI redesign, dependency changes, schema migrations, or unrelated refactoring.

Use no more than two narrow source-correction cycles. Do not weaken tests, deadlines, safety checks, offline enforcement, simulated-account rules, or cleanup requirements.

Use current official model IDs:

- Responses model: `gpt-6.2-sol`
- Vision model: `gpt-6.2-sol`
- Realtime model: `gpt-realtime-2.1`

Verify those model contracts against current official OpenAI documentation before the live run. If the organization denies one model, record the exact sanitized error and use at most one documented compatible replacement. Do not probe models repeatedly.

SECURITY AND AUTHORIZATION

I explicitly authorize only this bounded live OpenAI evidence run:

- one live checked decision/bot cycle
- one grounded chat request
- one chart-vision request
- one WebRTC audio session
- one additional diagnostic request only if a selected model is rejected

No Yahoo request, broker connection, real trade, web search, file upload, external tool, or unrelated provider call is authorized.

All trading must remain simulated.

The key must be entered only through the existing ignored secure launcher:

`frontend/.cache/part43-live.ps1`

Review the launcher before execution and confirm:

- it uses `Read-Host -AsSecureString`
- the key is never echoed or persisted
- the key is removed from the parent environment after starting the backend
- protected databases are hash-pinned
- only a disposable copied database is writable
- processes and disposable files are owned and bounded
- ports 8000 and 5173 are released afterward
- no secret-bearing raw request or response is retained

Do not print, inspect, capture, OCR, or enumerate the key. Do not inspect password-manager contents.

Before asking me to run anything, verify:

- correct branch and expected HEAD
- clean tracked worktree and empty index
- expected local/tracking/remote refs
- protected database hashes
- ports 8000/5173 free
- launcher remains ignored and untracked
- no stale owned process or live-evidence directory exists

Then give me this exact project-root command:

powershell -NoProfile -ExecutionPolicy Bypass -File .\frontend\.cache\part43-live.ps1 `
  -ResponsesModel 'gpt-6.2-sol' `
  -VisionModel 'gpt-6.2-sol' `
  -RealtimeModel 'gpt-realtime-2.1'

Tell me to paste the rotated key only when PowerShell displays:

`OpenAI API key (not echoed or persisted):`

The hidden input showing no characters is expected.

LIVE ACCEPTANCE

After the local application is ready, guide or automate the smallest truthful demonstration:

1. Confirm the frontend clearly says the provider is live.

2. Create or reset only the disposable simulated account required by the helper.

3. Run exactly one checked AI bot cycle using saved actual Yahoo AAPL historical context.

Capture and verify:

- exact source/mode label
- completed candle timestamp
- SMA 5/20 values and crossover/side
- bounded account context
- sanitized context/version identifier
- model decision: buy, sell, or hold
- explanation and confidence
- application validation
- resulting simulated action or explicit safe skip
- resulting account state
- no broker or real money

A HOLD, disagreement, or safe skip is acceptable and must not be retried merely to obtain a BUY or SELL.

4. Ask exactly one grounded chatbot question:

“What data and safety checks affected the latest simulated AI decision?”

Verify that the answer refers only to supplied workstation/account context and does not invent live market information.

5. Run exactly one vision interpretation using actual rendered chart PNG bytes.

Ask for a concise interpretation of:

- SMA relationship
- visible crossover state
- what the image establishes
- what remains uncertain

Verify the request used actual image bytes and that vision caused no account change.

6. Start exactly one live WebRTC audio session through a user click.

If Chrome asks for microphone permission, tell me to select Allow.

Ask verbally:

“What is the current AAPL SMA signal, and is any real money involved?”

Require:

- microphone input
- audible model speech
- visible user/assistant transcript or equivalent session evidence
- an answer grounded in the supplied workstation context
- an explicit statement that trading is simulated
- clean Disconnect behavior
- microphone tracks stopped afterward

Do not keep the audio session open longer than necessary.

EVIDENCE

Capture only sanitized evidence needed for grading. Prefer two concise PNGs:

- `docs/evidence/10b-live-ai-decision-vision.png`
- `docs/evidence/10b-live-ai-audio.png`

The evidence must show enough of the real Vue application to prove:

- live provider state
- decision/context/validation/action or skip
- chat or vision result
- connected audio/transcript state
- simulated-only label

The evidence must not show:

- API key
- password manager
- PowerShell secret entry
- private absolute paths
- browser developer tools
- raw authorization headers
- cookies
- raw provider payloads
- unrelated tabs or personal information

Record sanitized metadata:

- UTC timestamps
- exact model IDs
- number and outcome of authorized provider calls
- whether the bot acted or skipped
- simulated account result
- vision image source
- audio connected/disconnected result
- mocked versus live distinction
- provider cost/usage only if available without another provider request

Do not preserve raw audio.

CLEANUP

After evidence is captured, instruct me to press Enter in the launcher window so its `finally` cleanup runs. Do not tell me to close Chrome or terminate PowerShell manually unless the owned cleanup fails.

Require:

- launcher outcome or equivalent evidence of normal cleanup
- key removed from process environment
- owned backend/frontend/browser processes closed
- disposable database/directory removed
- ports 8000/5173 refused connections with no listeners
- original and historical database hashes unchanged
- no sidecars
- no secret in tracked/untracked files, logs, screenshots, process command lines, documentation, or Git diff

If cleanup fails, fix cleanup only. Do not delete broad or unresolved paths.

VERIFICATION AND DOCUMENTATION

Run focused verification appropriate to any evidence-only or narrow corrective changes. Do not rerun every expensive suite unless source code changed.

Update only the necessary records:

- README.md
- docs/design-pipeline.md
- docs/verification.md
- handoffs/current.md
- AI-USE.md if required
- public-safe Prompt 10B record under `prompts/`

Clearly distinguish:

- deterministic mocked acceptance
- live Responses decision/chat
- live vision
- live WebRTC audio
- saved Yahoo market evidence
- simulated execution
- any unavailable or uncertain behavior

Do not finalize `report.md`, record the final submission video, merge, modify main, or submit to Canvas during this checkpoint.

PUBLICATION

If live acceptance, privacy scans, preservation, cleanup, and relevant tests pass:

- stage only the reviewed Prompt 10B evidence/documentation and any strictly necessary narrow correction
- commit with subject:
  `Record live Part 4.3 AI evidence`
- push only `feature/assignment-4-part-3`
- monitor its hosted Windows workflow to completion
- do not merge
- stop for review

FINAL RESPONSE

Report:

- live decision and whether it acted or skipped
- live chat result
- live vision result
- live audio and transcript result
- exact models
- provider request/session counts
- evidence files and hashes
- tests/checks
- cleanup
- secret scan
- commit and hosted workflow
- exact Git state
- any remaining limitation
- estimated time for final video/report/merge
