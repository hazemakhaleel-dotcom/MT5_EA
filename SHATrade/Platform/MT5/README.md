# SHATrade — MT5 Platform Shell (Bucket 2)

This folder is the **only** MT5-bound layer in SHATrade v4.0. Everything inside [`../../Core/`](../../Core/) and [`../../Strategies/`](../../Strategies/) is 100% platform-neutral (Bucket 1).

## Files

- **`AdapterMT5.mqh`**: Sole file importing `<Trade/Trade.mqh>` and calling MQL5 broker/symbol/account/bar/file APIs. Implements `IPlatformAdapter` (`CPlatformAdapterMT5`, 28 methods), `ILogSink` (`CLogSinkMT5`), enum converters (`MT5_*`), `MT5_BuildFillCandidates`, `MT5_TranslateTradeEvent`, and `PlatformMT5_Bind()`.
- **`Inputs.mqh`**: Centralized MT5 `input group` UI parameters (`ENUM_TIMEFRAMES`, `ENUM_ORDER_TYPE_FILLING`, etc.).
- **`Main.mqh`**: Composition root including `Inputs.mqh`, `AdapterMT5.mqh`, `Core/Kernel/RuntimeKernel.mqh`, and active `Strategies/`.
- **`Main.mq5`**: Thin MT5 EA shell (`#property version "4.00"`).

## MT5 Lifecycle Event Routing

```mermaid
flowchart LR
    OI["OnInit()"] --> BND["PlatformMT5_Bind()"]
    BND --> CFG["BuildKernelConfig + ConfigureDefaultPlugins"]
    CFG --> REG["Signals_ClearAll + Signals_RegisterStrategy + Signals_RegisterExit"]
    REG --> KI["Kernel_Init(cfg) (BindMagicBaseAll + ResetAll)"]
    KI --> TMR["EventSetMillisecondTimer (if enabled)"]

    OT["OnTick()"] --> KT["Kernel_Tick()"]
    OM["OnTimer()"] --> KR["Kernel_Timer()"]
    TX["OnTradeTransaction()"] --> TR["MT5_TranslateTradeEvent()"] --> KE["Kernel_OnTradeEvent(ev)"]
    OD["OnDeinit()"] --> KDW["EventKillTimer + Kernel_Deinit + Signals_ClearAll"]
```

## Swapping a Strategy (3 Lines)

Implement `IStrategy` inside `SHATrade/Strategies/<MyStrategy>/` (Bucket 1, zero MT5 APIs), include it in `Main.mqh`, and register it in `OnInit()`:

```mql5
CMyStrategy g_my_strategy;
Signals_RegisterStrategy(GetPointer(g_my_strategy), TSB::MagicBase(cfg.magic_base));
```

See the root [README.md](../../../README.md), [SHATrade_Architecture.md](../../../SHATrade_Architecture.md), and [SHATrade_Interfaces.md](../../../SHATrade_Interfaces.md) for the full 2-Bucket design and Cross-Platform Migration Guide.
