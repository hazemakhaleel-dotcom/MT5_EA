# SHATrade — Main Entrypoint

This folder hosts the centralized EA inputs (`Inputs.mqh`), the thin MetaTrader 5 entrypoint (`Main.mq5`), and the minimal aggregator (`Main.mqh`).

## Responsibilities

- **`Inputs.mqh`**: Consolidates all user `input` groups (starting with `Kernel & Runtime`) so every block under `Include/TradingBlocks/` stays pure, config-driven, and testable without EA input popups.
- **`Main.mqh`**: Includes `Inputs.mqh` and `Kernel/RuntimeKernel.mqh`.
- **`Main.mq5`**: Declares EA metadata (`#property version "3.10"`), builds `KernelConfig`, configures default plug-and-play signal blocks (`CEntryEMACross`, `CExitEMACross` bound to `EMA_CROSS` magic, `CExitMaxHoldBars`), registers them with `Signals`, and forwards MT5 lifecycle events to `RuntimeKernel`.

## MT5 Lifecycle Event Routing

```mermaid
flowchart LR
    OI["OnInit()"] --> CFG["BuildKernelConfig + ConfigureDefaultPlugins"]
    CFG --> REG["Signals_Clear* + Signals_Register*"]
    REG --> KI["Kernel_Init(cfg)"]
    KI --> TMR["EventSetMillisecondTimer (if enabled)"]

    OT["OnTick()"] --> KT["Kernel_Tick()"]
    OM["OnTimer()"] --> KR["Kernel_Timer()"]
    TX["OnTradeTransaction()"] --> KX["Kernel_OnTradeTransaction()"]
    OD["OnDeinit()"] --> KDW["EventKillTimer + Kernel_Deinit + Signals_Clear*"]
```

## Swapping Signal Plugins

Instantiate your own `IEntrySignalBlock` or `IExitSignalBlock` implementation globally (caller-owned lifetime), configure it via your own config struct, and register it inside `OnInit()` before `Kernel_Init(cfg)`:

```mql5
CMyEntry g_my_entry;
Signals_RegisterEntry(GetPointer(g_my_entry));
```

See the root [README.md](../../README.md), [SHATrade_Architecture.md](../../SHATrade_Architecture.md), and [SHATrade_Interfaces.md](../../SHATrade_Interfaces.md) for architecture invariants and API contracts.
