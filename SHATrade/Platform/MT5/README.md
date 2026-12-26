# SHATrade — MT5 Platform Shell (Bucket 2)

This folder is the **only** MT5-bound (and broker-specific) layer in SHATrade v4.6.6. Everything inside [`../../Core/`](../../Core/) and [`../../Strategies/`](../../Strategies/) is strictly platform-isolated (Bucket 1, 0 MT5/AMP API calls).

## Files

- **`AdapterMT5.mqh`**: Sole file importing `<Trade/Trade.mqh>` and calling MQL5 broker/symbol/account/bar/file APIs. Holds a reusable `CTrade m_trade` member (`SetAsyncMode(false)` in ctor), a 1-minute `IsSessionOpen` cache with `ResetCaches()` (called in ctor and `PlatformMT5_Bind()`), single `SYMBOL_TRADE_EXEMODE` read via `MT5_ResolveFillingWithMode`, and empty-list early returns in `GetOpenPositions`/`GetOpenOrders`. Implements `IPlatformAdapter` (`CPlatformAdapterMT5`, 30 interface methods incl. `LastReadOk()`, `GetAccountIdentity()`, `MaintainBroker()`, `ClearBrokerHalt()`, plus `SetAllow24hUndefinedSession()` and `ResetCaches()`; prefers `real_volume` over `tick_volume`; sets `SendResult.bracket_deferred` on async `PLACED`; exposes `SYMBOL_EXPIRATION_TIME` & `tick.last`), `ILogSink` (`CLogSinkMT5`), atomic `IStateStore` (`CStateStoreMT5`: `state/<key>.tmp` → `FileMove FILE_REWRITE` → `state/<key>.dat`), enum converters (`MT5_*`), `MT5_BuildFillCandidates` (`ORDER_FILLING_RETURN` restricted to pending/`EXCHANGE`), `MT5_TranslateTradeEvent`, and `PlatformMT5_Bind()`.
- **`Brokers/AMPFuturesBlock.mqh`**: Standalone, optional **AMP Futures** broker block (disabled by default: `INP_AMPEnable = false`). Uses `*_min` config fields, preserves explicit non-zero user expiry overrides, extracts `FindPositionByKey` and `MakeTPDeferred`, and checks `CanMutateSymbol` lazily inside `MaintainBroker` (while keeping `GetOpenPositions` strictly read-only). Extends `CPlatformAdapterDecorator` (overriding 10 methods, zero direct MT5 API calls) plus `AMP_ApplyConfig` (CME Globex `15:30` entry cutoff / `15:45` flatten / `16:00–17:00` break, `AC_Futures`, `DU_Ticks`, `TPM_LastOrBidAsk`, expiry guards), margin safety multiplier & per-contract floor, optional resting opposite Limit TP orders, and `AMP_IsSyncCorrectionDeal`.
- **`Inputs.mqh`**: Centralized MT5 `input group` UI parameters (`98` non-group inputs, down from `105`: `6` `"HH:MM"` Market schedule strings + `8` AMP inputs + 4 nonce-gated recovery inputs; safe live defaults shipped on; live presets in `presets/`; all comments `<= 63` chars), including multi-asset, schedule, risk, persistence, and `Broker: AMP Futures (Optional)`.
- **`Main.mqh`**: Composition root including `Inputs.mqh`, `AdapterMT5.mqh`, `Core/Kernel/RuntimeKernel.mqh`, `Brokers/AMPFuturesBlock.mqh`, and active `Strategies/`.
- **`Main.mq5`**: Thin MT5 EA shell (`#property version "4.66"`). Parses `"HH:MM"` Market and AMP inputs via `Market_ParseHHMM(...)` into `*_min` fields and automatically disables disk persistence under `MQL_TESTER` so Strategy Tester runs stay isolated; `Kernel_Init` applies the `AssetClass` profile uniformly.

## MT5 Lifecycle Event Routing

```mermaid
flowchart LR
    OI["OnInit()"] --> VI["ValidateInputs() (sweep orphans on fail)"]
    VI --> BND["PlatformMT5_Bind() (Adapter + Log + StateStore)"]
    BND --> CFG["BuildKernelConfig"]
    CFG --> AMP{"INP_AMPEnable?"}
    AMP -->|Yes| AB["AMP_ApplyConfig + AMP_Bind"]
    AMP -->|No| SWP["AMP_SweepOrphanRestingTPsIfDisabled"] --> REG["Signals_ClearAll + RegisterStrategy + RegisterExit"]
    AB --> REG
    REG --> KI["Kernel_Init(cfg) (AssetProfile + LoadState + BindMagicBaseAll + ResetAll)"]
    KI --> TMR["EventSetMillisecondTimer (if enabled)"]

    OT["OnTick()"] --> R1["AMP_RetryDisabledOrphanSweepIfPending"] --> KT["Kernel_Tick()"]
    OM["OnTimer()"] --> R2["AMP_RetryDisabledOrphanSweepIfPending"] --> KR["Kernel_Timer()"]
    TX["OnTradeTransaction()"] --> TR["MT5_TranslateTradeEvent()"] --> KE["Kernel_OnTradeEvent(ev)"]
    OD["OnDeinit()"] --> KDW["EventKillTimer + AMP_Unbind + Kernel_Deinit(SaveState) + Signals_ClearAll + PlatformMT5_Unbind"]
```

## Swapping a Strategy (3 Lines)

Implement `IStrategy` inside `SHATrade/Strategies/<MyStrategy>/` (Bucket 1, zero MT5 APIs), include it in `Main.mqh`, and register it in `OnInit()`:

```mql5
CMyStrategy g_my_strategy;
Signals_RegisterStrategy(GetPointer(g_my_strategy), TSB::MagicBase(cfg.magic_base));
```

See the root [README.md](../../../README.md), [SHATrade_Architecture.md](../../../SHATrade_Architecture.md), and [SHATrade_Interfaces.md](../../../SHATrade_Interfaces.md) for the full 2-Bucket design and Cross-Platform Migration Guide.
