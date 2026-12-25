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

1. **Native MetaEditor64 Verification Gate**: CI runs C++ static/DAG/E2E/backtest verification (`tests/run_e2e_backtest.py`), which validates logic and portability but does not replace native `MetaEditor64` compilation. Compile all `.mq5` targets in MetaEditor 5 (`0 errors, 0 warnings`) and run a Strategy Tester / demo dry run before live deployment.
2. **Safe Live Defaults & Multi-Chart Isolation**: `INP_KernelStartPaused` defaults to `true`. When running multiple charts on the same `(symbol, magic_base, account)`, assign a unique `INP_InstanceId` per chart to isolate state persistence files.
3. **Residual MT5 / AMP Resting-TP TOCTOU Window**: On MT5 netting futures accounts with `INP_AMPUseRestingLimitTP = true`, MT5 does not provide native exchange-side OCO linking between an open position and a separate resting limit order. If the parent position closes (e.g., stop-out) in the millisecond window before `MaintainBroker` / `OnTradeTransaction` cancels the resting limit TP, the limit order could fill and open an opposite position. SHATrade mitigates this with synchronous pre-close cancel + post-send recheck + `m_reverse_suspect_halt` emergency Kill, which requires explicit operator clearance (`Kernel_ClearKill()`).
4. **Deposits/Withdrawals & Total DD Latch**: `StateManager` tracks peak equity (`peak_equity`). A large account withdrawal without trading activity can trigger `HF_TotalDDReached` (logged with `STATE_WITHDRAWAL_DD_SUSPECT` when `entries_sent == 0 && exits_sent == 0`). After verifying the drop was a withdrawal rather than a trading loss, operators may reset the latch via `Kernel_ResetTotalDD()`.
5. **Broker Session Metadata (Fail-Closed)**: For futures/AMP symbols (`AC_Futures` / `INP_AMPEnable = true`), `AMP::CanMutateSymbol` fails closed when broker trading session metadata is unavailable (`IsSessionOpen == false`). Ensure the broker provides valid `SYMBOL_SESSION_TRADE` schedules.
