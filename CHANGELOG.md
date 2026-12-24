# Changelog

## v4.6.1 (2026-12-24)

### Regression & Verification Remediation
- **PM_RearmBrackets emergency fuse (`PM.TradeLifecycle.mqh`):** Repeated `BRACKET_UNCONFIRMED` results now escalate to `PM_RearmEmergencyClose` at `max_bracket_retries` instead of retrying indefinitely.
- **PM_ExecuteForcedExit reconcile fallback (`PM.ExitExecutor.mqh`):** On `Exec_Reconcile` failure during Kill/DD flatten, logs `PM_FORCED_EXIT_RECON_WARN` and still executes best-effort cancel/close on preserved OMS cached exposure; preserves `CLOSE_SETTLING_ASYNC` 1s re-poll interval when settling.
- **AMP P0-1 hardening (`AMPFuturesBlock.mqh`, `AdapterMT5.mqh`, `Main.mq5`):**
  - Tracks active resting TP targets (`m_active_tp`) so overnight `ORDER_TIME_DAY` expiry is detected and automatically re-armed by `MaintainBroker` when the position remains open.
  - Hardens `reduce_only` restricted-mode bypass by verifying an opposite-side open position with sufficient volume before sending.
  - Handles `RC_SKIPPED` on post-place cancel by checking for an unintended reverse fill (`AMP_TP_POST_PLACE_FILL_SUSPECT`), checks volume mismatch, fails closed on `!LastReadOk()`, logs `AMP_TP_DEINIT_CANCEL_SKIPPED` when disconnected/disallowed, and sweeps on `REASON_INITFAILED`.
  - Replaces silent 5-failure eviction in `RecordPendingTPFailure` with exponential backoff + `AMP_TP_REARM_EXHAUSTED` logging.
- **Execution & PM hardening (`ExecutionOMS.mqh`, `Execution.modify.mqh`, `Execution.recovery.mqh`, `Execution.reconcile.mqh`, `PositionManager.mqh`):**
  - Migrated production Execution/OMS reads to `Platform_GetOpenPositionsChecked` / `Platform_GetOpenOrdersChecked` and cleared `out[]` on `-1` read failures in `AdapterMT5.mqh`.
  - Closed `Execution.modify.mqh` not-found fall-through (`POSITION_NOT_FOUND`), wrong-symbol close scan (`OWNERSHIP_OR_SYMBOL_MISMATCH`), and `Exec_CancelOrder` magic ownership verification.
  - Enforced SL requirement on pending orders when `!allow_naked_entry`; added level-equality bracket readback, per-symbol flatten latch, per-order TTL cancel backoff, `PM_RestoreTracks` validation, bounded 8-slot pending reverse queue (clear-after-emit), ambiguous unresolved deferred guard, and `rep.healed` unresolved check.
- **Kernel, Risk & Shim (`RiskManagement.mqh`, `Kernel.stateio.mqh`, `TSB.util.mqh`, `RuntimeKernel.mqh`, `tests/mql5_shim.hpp`):**
  - Rejects `NaN` `tp_price` (`RISK_NON_FINITE`), fails closed when live tick is unavailable on market entries (`LIVE_TICK_UNAVAILABLE`), tightens drift ceiling to `0.15x` stop distance.
  - Adds automatic legacy 2-arg state-key migration (`shatrade_<sym>_<magic>` -> account-scoped key) and FNV-1a collision suffix in `TSB::SanitizeKey`.
  - Enforces `ORDER_TIME_DAY` and `ORDER_TIME_SPECIFIED` expiry in `tests/mql5_shim.hpp` and adds E2E-119..124.
- **Upgrade Notes:** Attaching v4.6+ defaults (`INP_StateMaxTotalDDPct=8.0`, `INP_StateKillOnTotalDD=true`) to a persisted state already >8% below `peak_equity` will immediately latch `HF_TotalDDReached`; review `INP_ExitMaxHoldBars=240` (force-closes positions after 240 bars) and set `0` to disable.

## v4.6.0 (2026-12-24)
- **P0 Remediation (AMP Resting Limit TP Lifecycle):** Bound resting Limit TP orders to `ORDER_TIME_DAY`, added post-place position revalidation with immediate auto-cancel if the parent position closed mid-flight, and added `CancelAllOwnedRestingTPs()` invoked on `OnDeinit()` via `AMP_Unbind(Kernel_MagicBase(), true)`.
- **AMP Maintenance & Read-Only Getters:** Extracted all mutating AMP TP dedup/resize/orphan-prune/recovery logic out of `GetOpenPositions` into an explicit gated `Platform_MaintainBroker(...)` cycle step; removed `StateManager.mqh` include from `AMPFuturesBlock.mqh`.
- **Contract Honesty & Platform-Neutral Retcodes:** Introduced `RetReason` (`RR_*`), `SendResult.accepted_async`, and `Platform_GetOpenPositionsChecked` / `Platform_GetOpenOrdersChecked` (`-1` error sentinel); eliminated hardcoded MT5 retcodes from Core; hardened `AdapterMT5` (`SYMBOL_FILLING_MODE`, `SYMBOL_TRADE_MODE_*`, fail-closed `IsSessionOpen`, `CopyBars` `-1` error sentinel, `GetAccountInfo` finiteness, `CStateStoreMT5::Load` `INVALID_HANDLE` fail-closed).
- **Execution & PositionManager Hardening:** Persisted deferred bracket intent on `unknown_outcome` sends; enforced unique-match + volume bound on market recovery; added ownership/symbol validation at execution boundary; disallowed naked entries by default; enforced non-Kill tighten-only in `PM_RearmBrackets`; verified modify via reconcile readback; queued `XR_Reverse` across `CLOSE_SETTLING_ASYNC`; fast 1s retry on settling forced exits.
- **Kernel, Risk, Signals & State:** Stamped/validated signal symbol & strategy tag in `SignalRegistry` with 32-block cap; added live-quote sanity check for market sizing and `max_margin_usage_pct` cap on margin overrides; namespaced state keys by account identity (`StateStore_MakeKey(..., account_id)`); surfaced `HF_StateSaveFailed` in health mask; fail-closed `cur_bar_time == 0`; ran entry-loop re-gates on `i >= 0` with session/spread/equity rechecks; scoped `MaxHoldExit` to owned EA magic with weekend-adjusted fallback.
- **Safe Shipped Defaults, Presets, CI & Scripts:** Shipped safe live defaults (`INP_KernelStartPaused=true`, DD caps & kills on, `INP_PortfolioMaxOpenRiskPct=2.0`, `INP_ExecAllowDeferredSL=false`), added `presets/FX_Live_Safe.set` and `presets/AMP_CME_MES_Live.set`, added `RequireSafeTestEnv()` demo/tester guard to all 6 test scripts, added MetaQuotes Authenticode check to `ci.yml`, added `LICENSE`, and updated all documentation to accurate "platform-isolated" framing.
