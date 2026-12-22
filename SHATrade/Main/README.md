# SHATrade — Main Entrypoint

This folder hosts the thin MetaTrader 5 Expert Advisor entrypoint (`Main.mq5`) and the ordered header aggregator (`Main.mqh`).

## Responsibilities

- **`Main.mq5`**: Declares EA metadata (`#property version "3.00"`), instantiates default plug-and-play signal blocks (`CEntryEMACross`, `CExitEMACross`, `CExitMaxHoldBars`), registers them with `Signals`, and forwards MT5 lifecycle events to `RuntimeKernel`.
- **`Main.mqh`**: Aggregates trading block headers in strict DAG order from Layer 0 (`Shared`) through Layer 5 (`Kernel`).

## MT5 Lifecycle Event Routing

```mermaid
flowchart LR
    OI["OnInit()"] --> REG["Signals_Clear* + Signals_Register*"]
    REG --> KI["Kernel_Init()"]
    KI --> TMR["EventSetMillisecondTimer (if enabled)"]

    OT["OnTick()"] --> KT["Kernel_Tick()"]
    OM["OnTimer()"] --> KR["Kernel_Timer()"]
    TX["OnTradeTransaction()"] --> KX["Kernel_OnTradeTransaction()"]
    OD["OnDeinit()"] --> KDW["EventKillTimer + Kernel_Deinit + Signals_Clear*"]
```

## Swapping Signal Plugins

Instantiate your own `IEntrySignalBlock` or `IExitSignalBlock` implementation globally (caller-owned lifetime) and register it inside `OnInit()` before `Kernel_Init()`:

```mql5
CMyEntry g_my_entry;
Signals_RegisterEntry(GetPointer(g_my_entry));
```

See the root [README.md](../../README.md), [SHATrade_Architecture.md](../../SHATrade_Architecture.md), and [SHATrade_Interfaces.md](../../SHATrade_Interfaces.md) for architecture invariants and API contracts.
