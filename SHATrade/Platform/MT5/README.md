# SHATrade — MT5 Platform Shell (Bucket 2)

This folder is the **only** MT5-bound (and broker-specific) layer in SHATrade v4.2. Everything inside [`../../Core/`](../../Core/) and [`../../Strategies/`](../../Strategies/) is 100% platform-neutral (Bucket 1).

## Files

- **`AdapterMT5.mqh`**: Sole file importing `<Trade/Trade.mqh>` and calling MQL5 broker/symbol/account/bar/file APIs. Implements `IPlatformAdapter` (`CPlatformAdapterMT5`, 28 methods; exposes `SYMBOL_EXPIRATION_TIME` & `tick.last`), `ILogSink` (`CLogSinkMT5`), atomic `IStateStore` (`CStateStoreMT5`: `state/<key>.tmp` → `FileMove FILE_REWRITE` → `state/<key>.dat`), enum converters (`MT5_*`), `MT5_BuildFillCandidates`, `MT5_TranslateTradeEvent`, and `PlatformMT5_Bind()`.
- **`Brokers/AMPFuturesBlock.mqh`**: Standalone, optional **AMP Futures** broker block (disabled by default: `INP_AMPEnable = false`). Implemented as a pure decorator (`CPlatformAdapterAMP` over `IPlatformAdapter`, zero direct MT5 API calls) plus `AMP_ApplyConfig` (CME Globex `15:30` entry cutoff / `15:45` flatten / `16:00–17:00` break, `AC_Futures`, `DU_Ticks`, `TPM_LastOrBidAsk`, expiry guards), margin safety multiplier & per-contract floor, optional resting opposite Limit TP orders (avoiding AMP MT5's MIT TP slippage, with scoped orphan pruning & double-entry protection), and `AMP_IsSyncCorrectionDeal`.
- **`Inputs.mqh`**: Centralized MT5 `input group` UI parameters (all comments `<= 63` chars), including multi-asset, schedule, risk, persistence, and `Broker: AMP Futures (Optional)`.
- **`Main.mqh`**: Composition root including `Inputs.mqh`, `AdapterMT5.mqh`, `Core/Kernel/RuntimeKernel.mqh`, `Brokers/AMPFuturesBlock.mqh`, and active `Strategies/`.
- **`Main.mq5`**: Thin MT5 EA shell (`#property version "4.20"`). Automatically disables disk persistence under `MQL_TESTER` so Strategy Tester runs stay isolated.

## MT5 Lifecycle Event Routing

```mermaid
flowchart LR
    OI["OnInit()"] --> BND["PlatformMT5_Bind() (Adapter + Log + StateStore)"]
    BND --> CFG["BuildKernelConfig + Kernel_ApplyAssetClassProfile"]
    CFG --> AMP{"INP_AMPEnable?"}
    AMP -->|Yes| AB["AMP_ApplyConfig + AMP_Bind"]
    AMP -->|No| REG["Signals_ClearAll + RegisterStrategy + RegisterExit"]
    AB --> REG
    REG --> KI["Kernel_Init(cfg) (LoadState + BindMagicBaseAll + ResetAll)"]
    KI --> TMR["EventSetMillisecondTimer (if enabled)"]

    OT["OnTick()"] --> KT["Kernel_Tick()"]
    OM["OnTimer()"] --> KR["Kernel_Timer()"]
    TX["OnTradeTransaction()"] --> TR["MT5_TranslateTradeEvent()"] --> KE["Kernel_OnTradeEvent(ev)"]
    OD["OnDeinit()"] --> KDW["EventKillTimer + Kernel_Deinit(SaveState) + Signals_ClearAll + AMP_Unbind"]
```

## Swapping a Strategy (3 Lines)

Implement `IStrategy` inside `SHATrade/Strategies/<MyStrategy>/` (Bucket 1, zero MT5 APIs), include it in `Main.mqh`, and register it in `OnInit()`:

```mql5
CMyStrategy g_my_strategy;
Signals_RegisterStrategy(GetPointer(g_my_strategy), TSB::MagicBase(cfg.magic_base));
```

See the root [README.md](../../../README.md), [SHATrade_Architecture.md](../../../SHATrade_Architecture.md), and [SHATrade_Interfaces.md](../../../SHATrade_Interfaces.md) for the full 2-Bucket design and Cross-Platform Migration Guide.
