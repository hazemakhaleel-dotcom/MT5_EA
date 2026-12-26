# Security Policy

## Supported Versions

| Version | Supported |
| --- | --- |
| `v4.6.x` | Yes |
| `< v4.6.0` | No |

## Reporting a Vulnerability

Please report security, execution-safety, or risk-control issues privately to the repository maintainer rather than opening a public issue with live account details, broker credentials, or log dumps containing account numbers.

Include:
- Affected file(s) and line range(s)
- Reproduction steps (synthetic or historical test case preferred)
- Expected vs. actual risk/execution behavior

## Operational Safety & Known Platform Boundaries

SHATrade is an automated MetaTrader 5 trading system. Before attaching to live capital:

1. **Native MetaEditor64 Verification Gate**: Linux CI runs C++ static/DAG/E2E/backtest verification (`tests/run_e2e_backtest.py`), while the Windows CI job (`mql5-compile` in `.github/workflows/ci.yml`) runs native `MetaEditor64` compilation (`scripts/compile_mql5.ps1`). Confirm both CI jobs pass (`0 errors, 0 warnings`) and run a Strategy Tester / demo dry run before live deployment.
2. **Safe Live Defaults & Multi-Chart Isolation**: `INP_KernelStartPaused` defaults to `true`. When running multiple charts on the same `(symbol, magic_base, account)`, assign a unique `INP_InstanceId` per chart to isolate state persistence files.
3. **Residual MT5 / AMP Resting-TP TOCTOU Window**: On MT5 netting futures accounts with `INP_AMPUseRestingLimitTP = true`, MT5 does not provide native exchange-side OCO linking between an open position and a separate resting limit order. If the parent position closes (e.g., stop-out) in the millisecond window before `MaintainBroker` / `OnTradeTransaction` cancels the resting limit TP, the limit order could fill and open an opposite position. SHATrade mitigates this with synchronous pre-close cancel + post-send recheck + `m_reverse_suspect_halt` emergency Kill, which requires explicit operator clearance (`Kernel_ClearKill()`).
4. **Deposits/Withdrawals & Total DD Latch**: `StateManager` tracks peak equity (`peak_equity`). A large account withdrawal without trading activity can trigger `HF_TotalDDReached` (logged with `STATE_WITHDRAWAL_DD_SUSPECT` when `entries_sent == 0 && exits_sent == 0`). After verifying the drop was a withdrawal rather than a trading loss, operators may reset the latch via `INP_KernelResetTotalDDOnStart = true` paired with a non-empty unique `INP_KernelRecoveryNonce` (1–32 chars `[A-Za-z0-9_-]`) on restart, or via `Kernel_ResetTotalDD()`.
5. **Broker Session Metadata (Fail-Closed)**: For futures/AMP symbols (`AC_Futures` / `INP_AMPEnable = true`), `AMP::CanMutateSymbol` fails closed when broker trading session metadata is unavailable (`IsSessionOpen == false`). Ensure the broker provides valid `SYMBOL_SESSION_TRADE` schedules.

## Accepted Platform & External Residual Risks (v4.6.7 Dual Ledger)

The following structural or external platform constraints cannot be eliminated purely in MQL5 and are explicitly accepted with documented mitigations:

1. **MT5 Non-Atomic Resting Limit TP (`V464-10` / Conditional P0):** MetaTrader 5 / AMP-CQG does not expose exchange-native OCO linking between a position's SL and a separate resting Limit TP order. Mitigation: `CPlatformAdapterAMP` verifies parent position state post-placement, arms a 15-second `m_reverse_watch` on `RC_SKIPPED` cancels, and latches `m_reverse_suspect_halt` (fail-closed) on detected or suspected reverse fills. Default `INP_AMPUseRestingLimitTP = false` unless explicitly enabled.
2. **Closed-Session Orphan Resting TP Sweep (`V464-12`):** While the exchange session is closed, MT5 rejects order cancellations (`CanMutateSymbol == false`). Mitigation: `MaintainBroker` tracks the reopen edge (`m_was_mutable`) and sweeps orphan TPs on the first tick after session reopen.
3. **MT5 Native Windows Compilation Gate (`V464-28`):** Linux headless verification validates C++20 compilation, static DAG/portability checks, `417/417` unit/E2E/backtest assertions, and `98/98` `ResetEnv()` name+value parity, but native Windows `MetaEditor64` compilation must still pass in CI (`.github/workflows/ci.yml` / `scripts/compile_mql5.ps1`) before live deployment.
4. **Single-Threaded Ambient State & Same-Day Manual Cancel Policy (`V464-23`, `V464-30`):** Execution caches (`g_exec_*`) and `LastReadOk()` rely on MT5's single-threaded per-EA event loop; multi-chart deployments on the same symbol+timeframe must assign distinct `INP_KernelMagicBase` (spaced `>= 100`) and verify broker DST offsets (`INP_AMPServerToCTOffsetMin`). Same-day disappearance of a tracked AMP resting TP is treated as an intentional manual cancel (`AMP_TP_MANUAL_CANCEL_DETECTED`) and is not auto-re-armed.
