# Assignment 4 Part 3 — Integrated AI Trading Assistant

Status: the Part 4.3 implementation, deterministic verification, bounded live-provider evidence, and compliant 55.910-second in-application demonstration are complete. The assessed implementation commit passed both hosted Windows jobs. Publication of this documentation commit, the authorized merge, and the final main-branch workflow remain required before the repository is considered final. Canvas upload remains manual.

- Public repository: <https://github.com/srinidhid2004-design/live-market-workstation>
- Assessed implementation commit: [`58cae98c58e00edbf66802b1df9a8f995701df5d`](https://github.com/srinidhid2004-design/live-market-workstation/commit/58cae98c58e00edbf66802b1df9a8f995701df5d)
- Assessed hosted workflow: [Windows deterministic checks #17](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48554523525)
- Final demonstration video: [Video Project 3.mp4](https://drive.google.com/file/d/145CD_HF9d86P036DgE7taN0c4IXkne6b/view?usp=sharing) (55.910 seconds)
- Published Prompt 10B live-evidence checkpoint: [`0f3d8cb95466d269f9485842b947134da8109497`](https://github.com/srinidhid2004-design/live-market-workstation/commit/0f3d8cb95466d269f9485842b947134da8109497)

## Completion summary

Part 4.3 adds one focused AAPL AI Trading Assistant to the existing Vue/FastAPI market workstation. It provides a strict model decision, a Python-checked simulated action or safe skip, bounded grounded chat, interpretation of actual rendered chart pixels, and user-started two-way browser audio. The live provider is OpenAI; deterministic tests and GitHub Actions inject a fake provider and block application-provider network access.

All trading is simulated. The application has no broker connection, cannot place a real order, does not control real money, gives no financial advice, and makes no profitability claim. The model never receives authority to choose a symbol, quantity, price, order type, fill, or accounting result.

## Architecture and design decisions

- FastAPI owns provider selection, sanitized context construction, strict response parsing, context-version checks, crossover/risk validation, and safe failure codes. Vue renders results and initiates requests only after explicit user actions.
- Python remains authoritative for completed-candle SMA state, simulated-account versions, orders, fills, cash, positions, realized/unrealized P&L, and next-eligible-observation execution. An accepted AI action reuses the existing idempotent `PaperStore.action` path; the AI layer contains no alternate accounting or fill logic.
- Normal startup installs an unavailable provider and never reads a key. Tests inject a deterministic fake. Live mode requires the explicit flag, backend-only key, and separately configured Responses, vision, and Realtime model names.
- Decision requests use one provider call with zero automatic retry and a strict JSON schema allowing only `buy`, `sell`, or `hold`, a concise explanation, and confidence from 0 through 1.
- Chat, vision, and audio are read-only. Vision receives actual PNG bytes from the rendered Lightweight Charts canvas. Audio uses browser WebRTC through a backend SDP exchange; raw audio is not stored.
- A monotonic audio-generation guard makes repeated Connect actions inert while setup is pending and retires late microphone promises. Disconnect, failure, and unmount stop every acquired track and close the peer connection.

The detailed implementation contract is in the [design pipeline](docs/design-pipeline.md#prompt-10a-minimum-integrated-part-43-core), and the chronological evidence is in [verification](docs/verification.md#prompt-10b-bounded-live-openai-verification).

## Exact model context by capability

| Capability | Model and information supplied | Allowed result | Application authority |
| --- | --- | --- | --- |
| Checked decision | `gpt-6.2-sol`; one versioned saved AAPL daily completed candle, Yahoo historical/static source labels, SMA 5/20 values and side/crossover, immutable dataset/candle identities, and a bounded simulated-account snapshot | Strict `buy`/`sell`/`hold`, concise explanation, confidence 0–1 | Python may submit exactly one simulated share only after every independent check |
| Grounded chat | `gpt-6.2-sol`; the same bounded market/account facts, latest bot result, and at most five recent simulated orders/fills | Bounded explanatory text | None; chat has no action tool |
| Chart vision | `gpt-6.2-sol`; actual rendered PNG bytes plus sanitized AAPL, source/mode, cutoff, and SMA metadata | Bounded chart explanation | None; vision cannot trade |
| Live audio | `gpt-realtime-2.1`; compact saved-workstation/account grounding and the browser SDP offer | SDP answer, audible read-only explanation, and session-safe transcript events | None; audio cannot trade |

The saved historical signal and current disposable account are deliberately separate. The market portion is an immutable **Yahoo Finance historical snapshot / historical static** daily dataset. The writable execution stream is visibly **constructed** and every account result is simulated. No Yahoo request was made during Prompt 10B or Prompt 10C.

## SMA, model decision, and application validation

The accepted live context used the completed AAPL candle at `2025-12-31T14:30:00Z`, available after its completed session at `2025-12-31T21:00:00Z`:

- close: `271.8599853515625`
- SMA 5: `273.18199462890625`
- SMA 20: `275.472497558593755`
- retained side: `below`
- completed-candle crossover signal: `none`
- calculation policy: `completed_candles_only`

BUY is eligible only for an upward completed-candle crossover, enough simulated cash, no pending order, and current context/account versions. SELL is eligible only for a downward crossover, an available simulated share, no pending order, and current versions. HOLD, model/SMA disagreement, malformed/refused/incomplete output, provider timeout/unavailability, stale context, duplicate request, missing execution evidence, or an account-service conflict skips safely.

The live model returned **hold** with confidence **0.94** and explained that SMA 5 was below SMA 20 but no crossover existed and there was no position to sell. Python therefore reported validation `skipped`, action `skipped`, and reason `model_hold`. The disposable account remained cash **1000.00**, position **0 AAPL**, realized P&L **0.00**, unrealized P&L **0.00**, with no order or fill. A HOLD was accepted as the truthful result; no retry was made to force BUY or SELL.

## Grounded chat, actual-image vision, and live audio

The single final chat question asked what data and safety checks affected the simulated decision. The answer stayed within the supplied saved Yahoo historical candle/SMA facts, the flat $1,000 simulated account, the no-broker boundary, and the one-share simulated execution policy. It did not claim a live quote or place an order.

The single final vision request used actual captured pixels from the Vue candlestick chart. The separately labeled constructed one-minute view contained one visible `100.00` mark at the `2026-11-09T14:30:00Z` cutoff. The model correctly said that one mark was insufficient to establish a trend, calculate SMA 5/20, or identify a crossover. Vision caused no account change.

The final Realtime session was created by exactly one Connect action. The UI reached `connected` with the microphone active. The student asked aloud, “What is the current AAPL SMA signal, and is any real money involved?” and confirmed hearing the response. The assistant described the saved signal as none/neutral and distinguished the read-only historical snapshot from live data. The application kept **Simulated only — no broker or real money** visible. One Disconnect ended at `Session: disconnected` and `Microphone: off`; tracks stopped and no raw audio was retained.

The Vue transcript projection displayed assistant turns but did not render a user text row. In the video, the user question is the audible input and the visible connected/microphone state plus assistant transcript are the equivalent two-way-session evidence. This presentation limitation is not described as a complete on-screen user transcript.

## Deterministic tests and failure behavior

The fake provider verifies the complete integration without a key or external application-provider request. It covers valid buy/hold/sell parsing; malformed or schema-invalid JSON; refusal/incomplete output; timeout/unavailable service; model/SMA disagreement; stale context; duplicate request; preserved next-eligible-fill/no-lookahead behavior; bounded non-trading chat; actual image bytes; missing live credentials; audio-session failure; and unchanged account/order/fill state after rejected interactions.

One deliberate audio Connect creates exactly one microphone request, one frontend audio-session POST, one backend route invocation, and one fake upstream exchange. Repeated clicks while connecting are disabled or ignored. Disconnect, unmount, and a microphone promise that resolves after retirement cannot create another session, and every acquired track is stopped.

Prompt 10A's final local gate passed **360/360 backend tests**, **97/97 PowerShell verifier cases**, **171/171 frontend checks**, zero-warning ESLint, the production build, and the then-complete **16/16 Chrome suite in 223.304 seconds**. Prompt 10B's focused final checks passed **11/11 provider/route tests**, **3/3 assistant-view checks**, and **2/2 assistant browser cases**. No accepted assertion, offline guard, lock, timeout, cleanup rule, or simulated-account rule was weakened.

## Hosted Windows verification

[Run #17](https://github.com/srinidhid2004-design/live-market-workstation/actions/runs/48554523525) tested exact assessed commit `58cae98c58e00edbf66802b1df9a8f995701df5d` and passed both required jobs.

| Hosted layer | Observed result |
| --- | --- |
| Windows application verification | Completed successfully in 5 minutes 39 seconds. Locked setup, preservation, `pip check`, production audit, backend/PowerShell/frontend checks, syntax, zero-warning lint, build, and all **17/17 Chrome cases** passed. The browser report elapsed was **124.750 seconds**; the owned Chrome step was **125.779 seconds**. |
| Isolated committed-files-only verification | Completed successfully in 6 minutes 36 seconds. The exact no-hardlink checkout, fresh locks, all deterministic stages, and **17/17 Chrome cases** passed. The browser report elapsed was **120.489 seconds**; the owned Chrome step was **121.317 seconds**. |
| Cleanup | Both jobs reported `owned_closed=true`, `runtime_files_removed=true`, TCP refusal on 8000/5173, `verified_no_listeners`, and no warnings. Failure-summary steps were correctly skipped. |

The final documentation commit and its feature workflow, followed by the authorized no-fast-forward merge and main workflow, are publication gates rather than evidence already claimed by this report version.

## Secret handling and cleanup

The ignored launcher obtains the key only through `Read-Host -AsSecureString`, passes it only to the owned backend process, clears live variables, and never writes or echoes it. The key is absent from URLs, Vue, SQLite, Git, documentation, screenshots, command lines, and retained logs. Provider errors are sanitized; raw provider responses, authorization headers, SDP, audio, cookies, and browser profiles are not retained.

After the final pass, owned backend/frontend processes and the disposable database/root were removed. Ports 8000 and 5173 had no listeners; the key was absent from the environment and process command lines; and no SQLite journal, WAL, or SHM sidecar remained. The protected Part 4.1 recording retained SHA-256 `bd7dd27b4043798b2d29f48078ee913bb9c4383b81ba10ceabb6571fea6088c8`. The protected saved Part 4.2 historical database retained SHA-256 `82bb13ac528f3e8e8b4ad3231f6ae7f7647abcc89ddc245e2189e1527f2f7a0c`.

## Final demonstration and public validation

The 55.910-second video visibly demonstrates the running Vue application rather than static evidence images: saved Yahoo AAPL context, completed-candle SMA 5/20, live provider state, the checked HOLD/skip and account result, grounded chat, actual-image vision, connected audio, audible user question and model speech, visible assistant transcript, and the simulated-only/no-broker/no-real-money boundary.

Fresh unauthenticated, cookie-free checks returned HTTP 200 for both the share page and public media. The media reported MIME `video/mp4`, filename `Video Project 3.mp4`, and size **5,233,456 bytes**. Its SHA-256 is `f3aedee9463a34bf406c32ca1fa343d7b4eee91309ae98dda5d1ea0009f95e94`. The ISO Base Media container duration is **55.910 seconds**; its H.264 1920×1080 video stream is 55.8667 seconds and AAC audio stream is 55.9093 seconds. The owned verification copy was removed.

## Process account and live request counts

The published Prompt 10B record preserves its stopped diagnostic and corrected acceptance: cumulative Prompt 10B upstream totals were two decisions, two chats, two vision requests, and five Realtime sessions. Prompt 10C then had one recording-preparation attempt that made one decision, one chat, and one vision request before a local audio precondition stopped it; a later local-only microphone/account-precondition attempt made zero provider requests. The final accepted Prompt 10C pass made exactly one new decision, one chat, one vision request, and one Realtime session, with no repeat.

Therefore the cumulative authorized Part 4.3 live totals are **four decision requests, four chat requests, four vision requests, and six Realtime session requests**. The final accepted video pass itself is exactly **one / one / one / one**. No request was made after cleanup for usage, cost, diagnostics, another model, Yahoo, a broker, or another application-data provider.

## What the evidence establishes—and does not

The evidence establishes deterministic request/response validation, fail-closed Python control, completed-candle SMA enforcement, reuse of the simulated ledger, duplicate/stale protection, actual chart-byte delivery, bounded chat, user-started audio lifecycle, safe cleanup, and reproducibility on local and hosted Windows environments. The bounded live observations establish that the configured models responded through each integrated route on the observed date.

It does not establish current or future model availability, model quality, market-data accuracy, trading profitability, point-in-time historical reconstruction, a live Yahoo price, broker execution, or investment merit. The static Yahoo snapshot may include later vendor corrections. Vision saw a separate sparse constructed chart, not the saved daily signal chart. Bot/chat state is process-local at this minimum checkpoint. The transcript UI omits a visible user text row. Any model may still be wrong; Python application rules—not model confidence—remain the final simulated-action gate.

## Evidence index

- [README and runbook](README.md)
- [AI-use disclosure](AI-USE.md)
- [Design pipeline](docs/design-pipeline.md)
- [Complete verification log](docs/verification.md)
- [Prompt 10A implementation record](prompts/10a-part-4-3-minimum-integrated-ai.md)
- [Prompt 10B live-evidence record](prompts/10b-part-4-3-live-ai-evidence.md)
- [Prompt 10C finalization record](prompts/10c-part-4-3-final-submission.md)
- [Sanitized decision/chat/vision evidence](docs/evidence/10b-live-ai-decision-vision.png)
- [Sanitized audio evidence](docs/evidence/10b-live-ai-audio.png)
- [Historical Part 4.2 report at its merged main commit](https://github.com/srinidhid2004-design/live-market-workstation/blob/659a77b8c610b1f916aed5e661f696d1c4fc4d50/report.md)
- [Historical Part 4.1 report at its final status commit](https://github.com/srinidhid2004-design/live-market-workstation/blob/4a161b6eea1c0cd61f5cba1afd7fa23d012cbb7f/report.md)

This root-level report is the Canvas-ready Assignment 4 Part 3 submission document after the authorized feature and main workflow gates complete. Canvas upload remains a manual student action and is not performed by the project or its tooling.
