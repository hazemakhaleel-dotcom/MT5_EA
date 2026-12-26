# SHATrade — MT5 Platform Shell (Bucket 2)

This folder is the **only** MT5-bound (and broker-specific) layer in SHATrade v4.5. Everything inside [`../../Core/`](../../Core/) and [`../../Strategies/`](../../Strategies/) is 100% platform-neutral (Bucket 1).

## Files

- **`AdapterMT5.mqh`**: Sole file importing `<Trade/Trade.mqh>` and calling MQL5 broker/symbol/account/bar/file APIs. Holds a reusable `CTrade m_trade` member (`SetAsyncMode(false)` in ctor), a 1-minute `IsSessionOpen` cache with `ResetCaches()` (called in ctor and `PlatformMT5_Bind()`), `SYMBOL_FILLING_MODE` bitmask filtering in `MT5_BuildFillCandidates` (`ORDER_FILLING_RETURN` restricted to pending/`EXCHANGE`), `SYMBOL_TRADE_MODE_*` trading guards, and `-1` error sentinels on `CopyBars`/`GetOpenPositions`/`GetOpenOrders`. Implements `IPlatformAdapter` (`CPlatformAdapterMT5`, 27 methods incl. `GetAccountIdentity()` and platform-neutral `RetReason` classification via `MT5_ClassifyReason`; prefers `real_volume` over `tick_volume`; sets `SendResult.bracket_deferred` on async `PLACED`; exposes `SYMBOL_EXPIRATION_TIME` & `tick.last`), `ILogSink` (`CLogSinkMT5`), atomic `IStateStore` (`CStateStoreMT5`: `state/<key>.tmp` → `FileMove FILE_REWRITE` → `state/<key>.dat`), enum converters (`MT5_*`), `MT5_TranslateTradeEvent`, `PlatformMT5_Bind()`, and `PlatformMT5_Unbind()`.
- **`Brokers/AMPFuturesBlock.mqh`** (178 LOC): Standalone, optional **AMP Futures** broker block (disabled by default: `INP_AMPEnable = false`). Uses Option A native MT5 SL/TP only (zero shadow-OMS resting-TP state, zero `StateManager` dependency). Extends `CPlatformAdapterDecorator` overriding only 2 methods (`CheckMargin` for margin safety multiplier/floor and `GetDealInfo` to filter CQG `AMP_IsSyncCorrectionDeal` entries), plus `AMP_ApplyConfig` (CME Globex `15:30` entry cutoff / `15:45` flatten / `16:00–17:00` break, `AC_Futures`, `DU_Ticks`, `TPM_LastOrBidAsk`, expiry guards preserving explicit non-zero user overrides).
- **`Inputs.mqh`**: Centralized MT5 `input group` UI parameters (`93` non-group inputs with live-safe defaults: `INP_KernelStartPaused = true`, `INP_KernelClearLatches = false`, `INP_ExecAllowDeferredSL = false`, `6` `"HH:MM"` Market schedule strings + `INP_MarketEarlyCloseDates`, `7` AMP inputs; all comments `<= 63` chars), verified against `presets/FX_Live_Safe.set` and `presets/AMP_CME_MES_Live.set`.
- **`Main.mqh`**: Composition root including `Inputs.mqh`, `AdapterMT5.mqh`, `Core/Kernel/RuntimeKernel.mqh`, `Brokers/AMPFuturesBlock.mqh`, and active `Strategies/`.
- **`Main.mq5`**: Thin MT5 EA shell (`#property version "4.50"`). Enforces NaN-safe input bounds + `Market_IsCutoffConfigValid` in `ValidateInputs()`, parses `"HH:MM"` Market and AMP inputs via `Market_ParseHHMM(...)` into `*_min` fields, auto-disables disk persistence under `MQL_TESTER`, delegates `AssetClass` profile application to `Kernel_Init`, and calls `AMP_Unbind()` + `PlatformMT5_Unbind()` on error paths and `OnDeinit`.

## MT5 Lifecycle Event Routing

```mermaid
flowchart LR
    OI["OnInit()"] --> VAL["ValidateInputs()"] --> BND["PlatformMT5_Bind() (Adapter + Log + StateStore)"]
    BND --> CFG["BuildKernelConfig"]
    CFG --> AMP{"INP_AMPEnable?"}
    AMP -->|Yes| AB["AMP_ApplyConfig + AMP_Bind"]
    AMP -->|No| REG["Signals_ClearAll + RegisterStrategy + RegisterExit"]
    AB --> REG
    REG --> KI["Kernel_Init(cfg) (AssetProfile + LoadState + BindMagicBaseAll + ResetAll)"]
    KI --> TMR["EventSetMillisecondTimer (if enabled)"]

    OT["OnTick()"] --> KT["Kernel_Tick()"]
    OM["OnTimer()"] --> KR["Kernel_Timer()"]
    TX["OnTradeTransaction()"] --> TR["MT5_TranslateTradeEvent()"] --> KE["Kernel_OnTradeEvent(ev)"]
    OD["OnDeinit()"] --> KDW["EventKillTimer + Kernel_Deinit(SaveState) + Signals_ClearAll + AMP_Unbind + PlatformMT5_Unbind"]
```

## Swapping a Strategy (3 Lines)

Implement `IStrategy` inside `SHATrade/Strategies/<MyStrategy>/` (Bucket 1, zero MT5 APIs), include it in `Main.mqh`, and register it in `OnInit()`:

```mql5
CMyStrategy g_my_strategy;
Signals_RegisterStrategy(GetPointer(g_my_strategy), TSB::MagicBase(cfg.magic_base));
```

See the root [README.md](../../../README.md), [SHATrade_Architecture.md](../../../SHATrade_Architecture.md), and [SHATrade_Interfaces.md](../../../SHATrade_Interfaces.md) for the full 2-Bucket design and Cross-Platform Migration Guide.
