# SHATrade Guide — User & Architect Overview

SHATrade is a modular, safety-first trading framework for **Futures, Forex, and Stocks**, with an optional plug-in for **AMP Futures**. It runs inside MetaTrader 5 (MT5) today, while keeping all trading logic cleanly separated so you can swap strategies or move to another platform later without rewriting the brain.

- **New to running it?** Read **Part 1 — User Guide** (~2 min).
- **Designing, reviewing, or extending it?** Read **Part 2 — Architect Guide** (~3 min).

---

## Part 1 — User Guide (How to Use SHATrade)

### Quick Start in 5 Steps

```mermaid
flowchart LR
    S1["1. Copy SHATrade/ into MT5"] --> S2["2. Compile Main.mq5 (F7)"]
    S2 --> S3["3. Attach to Chart and Load Preset"]
    S3 --> S4["4. Verify Settings While Paused"]
    S4 --> S5["5. Set StartPaused = false to Run"]
```

1. **Copy** the `SHATrade/` folder into `<MT5 Data Folder>/MQL5/Experts/SHATrade/`.
2. **Compile** `SHATrade/Platform/MT5/Main.mq5` in MetaEditor 5 (**F7**).
3. **Attach** `Main.ex5` to your chart and load a starter preset from `presets/`.
4. **Verify** symbol, timeframe, magic number, session times, and risk limits while the bot starts **paused** (no new trades yet).
5. **Go live (or demo)** by setting `INP_KernelStartPaused = false`. In the **Strategy Tester**, disk state saving turns off automatically so each test starts clean.

### Choosing a Preset

| Preset File | Market | Key Defaults |
| :--- | :--- | :--- |
| [AMP_CME_MES_Live.set](presets/AMP_CME_MES_Live.set) | CME Futures on AMP (MES) | Distance in **ticks**, whole contracts only, **15:30 CT** entry cutoff / **15:45 CT** flatten, 2027 CME early-close dates, margin cushion on, starts paused |
| [AMP_Futures_SRBreak_H4.set](presets/AMP_Futures_SRBreak_H4.set) | Metals/Energy/Grains Futures (`H4` swing) | Active strategy **`SR_BREAK`** (`1`), 3+ touch causal breakout, 12-bar hold, whole contracts (`max 1`), AMP intraday flatten **off** (holds overnight), starts paused |
| [FX_Live_Safe.set](presets/FX_Live_Safe.set) | Forex pairs | Distance in **points**, fractional lots allowed, AMP add-on **off**, max 1 open trade, 0.5% risk per trade, starts paused |

> **Tip:** Both live starter presets (`AMP_CME_MES_Live.set`, `FX_Live_Safe.set`) use conservative defaults (`0.5%` risk/trade, `3%` daily DD, `8%` total DD, `2%` max open risk). `AMP_Futures_SRBreak_H4.set` keeps the live DD caps and starts paused while setting a `15%` single-contract SL cap matching the Python `H4` swing validation.

### Choosing a Strategy

SHATrade uses a single compiled bot (`Main.ex5`) with a top **Strategy Selector** dropdown (`INP_StrategyId`):

- Pick **one active strategy** from the dropdown (`EMA Cross` or `S/R Break`).
- Configure **only that strategy's section** below the dropdown (`Strategy: EMA Cross` or `Strategy: S/R Break`).
- Inactive strategies are never registered or called, so they add **zero overhead** in live trading or the Strategy Tester.
- *Future roadmap:* a parent combiner strategy to blend signals from multiple strategies into one trade decision, and optional standalone `.ex5` binaries for proven winners.

### MT5 Input Groups at a Glance

| Input Group | What It Controls | Key Things to Check |
| :--- | :--- | :--- |
| **Strategy Selector** | Which strategy runs on this chart | Pick the active strategy (`INP_StrategyId`) |
| **Strategy: EMA Cross** | Entry and exit rules for the EMA Cross strategy | Fast/slow EMA periods, ATR stop/target multipliers, min strength, reversal toggle |
| **Strategy: S/R Break** | Entry and time-exit rules for causal multi-touch S/R breakouts (`H4`) | Pivot left/right bars, ATR/zone width, max age/zones, min touches, break buffer, optional vol filter, direction, SL/TP mult, hold bars |
| **Kernel & Runtime** | Symbol, timeframe, asset profile, timer, pause/kill flags, chart ID | Asset class (`Auto/Forex/Futures/Stocks`), distance unit (`Points/Ticks`), unique magic base per chart, starts paused |
| **Market Data & Session** | Bar lookback, trading hours, daily break, Friday close, holidays, expiry | Session start/end, entry cutoff, exchange break, holiday early-close CSV, timezone offset, stale-quote limit |
| **State & Safety Limits** | Telemetry cadence, daily/total drawdown limits, error storm limit | Daily DD%, peak-equity Total DD%, kill-on-breach switches, consecutive error limit |
| **Shared Exit Signals** | Time-based exits shared across strategies | Maximum bars to hold a trade (`0` turns it off) |
| **Risk Management** | Stop checks, position sizing, margin limit, trading costs | Risk% per trade, min reward:risk, whole-contract toggle, max size cap, round-turn cost per lot |
| **Portfolio Constraints** | How many trades and how much open risk can run together | Max open trades (total & per symbol), max total open risk%, hedging rule, single-strategy netting |
| **Execution / OMS** | Spread limit, slippage tolerance, filling mode, retries, stop deferral | Max spread, preferred filling (`FOK/IOC`), retry count, keep deferred SL `false` for live safety |
| **Position Manager & Trailing** | Break-even, trailing stop style, edit throttles, bracket re-arming | Trailing mode (`None/Fixed/ATR/Percent/BE`), trigger price (`Bid/Ask` vs `Last`), edit cooldown, pending TTL |
| **Broker: AMP Futures (Optional)** | AMP-specific CME rules, margin cushion, and CQG sync filtering | Enable toggle (`false` unless using AMP), 15:30/15:45 CT times, server-to-CT offset, margin multiplier & floor |

### Safety & Recovery Rules (Must-Know for Live Trading)

- **Starts safe by default:** `INP_KernelStartPaused = true` prevents accidental orders on attach, and a duplicate-chart lock blocks two live copies from fighting over the same symbol and magic range.
- **Safety halts survive restarts:** Daily DD, Total DD, Error Storm, and Kill switches are saved to disk so a terminal restart will never wipe out a halt.
- **Kill switch never traps you:** While halted, new trades are blocked, but closing trades and tightening stops are still allowed.

```mermaid
flowchart LR
    HALT["Kill / DD / Error Halt Active"] --> LOG["Read Reason in MT5 Experts Log"]
    LOG --> FIX["Fix Root Cause or Wait for Next Session"]
    FIX --> CLR["Set ClearLatches = true Once (Resets and Stays Paused)"]
    CLR --> RES["Set ClearLatches = false and StartPaused = false to Resume"]
```

**AMP Futures live checklist before unpausing:**
1. Confirm `INP_AMPServerToCTOffsetMin` matches your broker server time vs. Chicago Time (`AMPGlobalUSA` runs on UTC+0: `-360` winter CST, `-300` summer CDT; update on US DST changes).
2. Confirm `INP_AMPMinMarginPerCtr` and `INP_RiskRoundTurnCost` match your current AMP fee/margin sheet.
3. Keep `INP_MarketEarlyCloseDates` updated each year for CME half-day holidays.

---

## Part 2 — Architect Guide (How SHATrade Is Built)

### The Two-Bucket Design

Every file in SHATrade belongs to exactly one of two buckets. An automated check blocks any MT5 or AMP code from leaking into Bucket 1.

```mermaid
flowchart TB
    subgraph B1["Bucket 1 - Portable Brain (No MT5, No AMP, No Inputs)"]
        STRAT["Strategies (Plug-and-Play Rules)"]
        CORE["Core Engine (Risk, Orders, Safety, Lifecycle)"]
        STRAT --> CORE
    end

    subgraph B2["Bucket 2 - Platform Shell (Rewrite Only This Folder to Port)"]
        MT5["Platform/MT5 (Inputs, EA Callbacks, Broker Adapter, File Storage)"]
        AMP["Optional AMP Futures Add-On (Toggleable Wrapper)"]
        AMP --> MT5
    end

    MT5 --> CORE
```

- **Bucket 1 (`SHATrade/Core/` + `SHATrade/Strategies/`):** All trading decisions, risk math, safety rules, order tracking, and strategies. If you ever move to NinjaTrader, cTrader, Python, or IBKR, you keep this design and only translate syntax.
- **Bucket 2 (`SHATrade/Platform/MT5/`):** Everything tied to MT5 or a specific broker (UI inputs, broker calls, logging, disk saving, optional AMP rules). Rewrite **only this folder** to switch platforms.

### Layered Architecture Map

Dependencies flow strictly **downward**. Lower blocks never depend on higher blocks, which keeps changes local and prevents spaghetti coupling.

```mermaid
flowchart TD
    SHELL["Platform Shell (Platform/MT5 + optional AMP Add-On)"]
    KERNEL["Runtime Kernel (Conductor and Restart Save/Load)"]
    L4["Portfolio and Position Manager (Caps, Selection, Exits, Trailing)"]
    L3["Signals, Risk, and Execution/OMS"]
    L2["State (Safety/Drawdown) and MarketPlatform (Data/Schedule)"]
    L1["Platform Contract (Swappable Broker Bridge)"]
    L0["Shared (Math, Time, Types, Log and Storage Interfaces)"]

    SHELL --> KERNEL
    SHELL --> L1
    KERNEL --> L4
    KERNEL --> L3
    KERNEL --> L2
    KERNEL --> L1
    L4 --> L3
    L4 --> L2
    L3 --> L2
    L3 --> L1
    L2 --> L1
    L1 --> L0
    L2 --> L0
```

### How Every Cycle Runs (Exit First, Always)

On every price tick or timer pulse, the Kernel runs the same predictable sequence. **Risk reduction always runs before risk addition.**

```mermaid
flowchart TD
    START(["Tick or Timer Event"]) --> SYNC["1. Sync Orders and Positions with Broker"]
    SYNC --> ACC["2. Refresh Account Balance, Equity, and Drawdown"]
    ACC --> MKT["3. Take Market, Quote, and Schedule Snapshot"]
    MKT --> KILL{"4. Kill Switch Active?"}
    KILL -->|Yes| FLAT["Flatten Open Risk (if Market Open) and Stop"]
    KILL -->|No| PM["5. Manage Open Trades First (Forced Exits, Repair SL/TP, Strategy Exits, Trail)"]
    PM --> GATE{"6. Entry Safety Gates All Green?"}
    GATE -->|No| SAVE["Save State (Only if Changed) and Wait"]
    GATE -->|Yes| SIG["7. Ask Active Strategy for Entry Signals"]
    SIG --> RISK["8. Check Rules and Size Position by Risk and Margin"]
    RISK --> PORT["9. Filter by Portfolio Limits and Pick Best Signals"]
    PORT --> SEND["10. Send Approved Orders, Verify Stops, Update Telemetry"]
    SEND --> SAVE
    FLAT --> SAVE
```

### Trade Lifecycle

```mermaid
stateDiagram-v2
    [*] --> Signal: Strategy spots setup
    Signal --> Rejected: Failed risk, margin, or portfolio cap
    Signal --> Sized: Valid stop, reward/risk, and lot size
    Sized --> Approved: Within max trades and open risk cap
    Approved --> OrderSent: Spread and session checks pass
    OrderSent --> Rejected: Broker rejects order
    OrderSent --> Protected: Filled with valid SL/TP attached
    OrderSent --> DeferredRepair: Filled, stop waiting on broker limit
    DeferredRepair --> Protected: Stop attached on retry
    DeferredRepair --> EmergencyClose: Stop failed too many times or crossed
    Protected --> Trailing: Profit hits break-even or trail trigger
    Trailing --> Closed: Stop/TP hit or strategy/session exit
    Protected --> Closed: Stop/TP hit or strategy/session exit
    EmergencyClose --> Closed
    Rejected --> [*]
    Closed --> [*]
```

---

### Block-by-Block Reference

Each block below lists its **main job**, **what goes in**, and **what comes out** in plain words.

#### Bucket 1 — Core Engine (`SHATrade/Core/`)

| Block | Main Functionality | Inputs (Simple) | Outputs (Simple) |
| :--- | :--- | :--- | :--- |
| **Shared** | Common building blocks used everywhere: neutral data types, rounding/indicator math, pure UTC time helpers, unique trade IDs, and abstract logging/storage hooks | Raw numbers, prices, timestamps, log messages, save/load data | Clean prices, EMAs/ATR, UTC keys, trade ownership flags, routed logs and saved text |
| **Platform** | The swappable contract ("socket") between the portable brain and whatever broker platform is plugged in | Broker requests (quotes, bars, positions, send/modify/close orders, save/load identity) | Standardized market data, positions, order results, neutral error reasons, connected status |
| **State** | Tracks account health, daily and peak-equity drawdown, slippage stats, consecutive errors, Pause, and Kill switches | Account equity, trade fills, error counts, safety limits, timezone offset | Current health flags, drawdown percentages, pause/kill decisions, telemetry summaries |
| **MarketPlatform** | Caches symbol rules, trading hours, daily breaks, holidays, contract expiry, and price bars so every block shares one clean view | Symbol, timeframe, schedule settings, current time, raw broker quotes/bars | One consistent market snapshot (spread, session open/cutoff/expiry status, fresh bars) |
| **Signals** | Plug-and-play hub that holds the active strategy's entry and exit blocks and routes calls to them | Registered strategy blocks, magic ID, market snapshot, price bars, open positions | Candidate entry signals and exit/reversal advice (all tagged with the strategy ID) |
| **Risk** | Gatekeeper that checks every trade idea makes sense and calculates a safe, floored position size | Account equity/free margin, risk settings, trading costs, live quote, entry signal | Approved lot/contract size, expected risk amount, reward:risk ratio — or a clear reject reason |
| **Portfolio** | Enforces account-wide exposure caps, open-risk limits, netting/hedging rules, and ranks competing signals | Sized trade intents, open positions, pending orders, portfolio cap rules | Filtered, ranked list of trades allowed to be placed right now |
| **Execution** | Single source of truth for sending, modifying, canceling, and closing orders, plus reconciling against the broker | Approved orders, execution policy (spread, filling mode, retries), broker state | Placed/modified/closed results, deferred stop-repair list, healed position/order cache, slippage report |
| **PositionManager** | Protects open trades using an exit-first waterfall: forced exits, pending TTL cleanup, stop repair, strategy exits, break-even, and trailing | Open positions, pending orders, market snapshot, trailing rules, exit blocks | Close/cancel/stop-move actions, emergency-exit alerts, reversal requests, updated trade tracking |
| **Kernel** | Top-level conductor that runs every cycle in order, applies asset-class profiles, handles trade events, and saves/restores state only when changed | Tick/timer/trade events, full framework config, saved disk state | Coordinated cycle execution, entry safety gate decisions, updated crash-safe state on disk |

#### Bucket 1 — Plug-and-Play Strategies (`SHATrade/Strategies/`)

| Block | Main Functionality | Inputs (Simple) | Outputs (Simple) |
| :--- | :--- | :--- | :--- |
| **EMACross** | Example plug-and-play trend strategy using fast/slow EMA crossovers with ATR-based stops and targets (plus optional opposite-cross exit/reversal) | Market snapshot, recent bars, open position (for exit), EMA/ATR parameters | Buy/sell entry idea (with stop, target, strength) or exit/reversal advice |
| **SRBreak** | Causal multi-touch support/resistance breakout strategy (`H4` swing, `S2`): tracks confirmed pivot zones and enters only after 3+ touches break cleanly | Market snapshot, closed bars (`bars[1..]`), open position, S/R zone & hold parameters | Buy/sell breakout entry with ATR stop (optional TP) and weekend-aware bar-count exit |
| **Common / MaxHoldExit** | Shared exit helper that closes a trade after a set number of trading bars (ignores weekend gaps) | Open position, trading bars, max-hold bar count, magic ownership | Exit-now advice when holding time expires |

#### Bucket 2 — Platform & Broker Shell (`SHATrade/Platform/MT5/`)

| Block | Main Functionality | Inputs (Simple) | Outputs (Simple) |
| :--- | :--- | :--- | :--- |
| **Platform/MT5** | The thin MT5 wrapper: UI inputs, input validation, duplicate-chart lock, MT5 broker calls, log printer, and atomic disk state storage | MT5 chart/tick/timer/trade events, user inputs, `.set` preset files, Core requests | Validated settings wired to Kernel, real MT5 orders, CSV/terminal logs, crash-safe state files |
| **AMPFuturesBlock** *(optional)* | Standalone wrapper for AMP Futures (turned off unless `INP_AMPEnable = true`): CME cutoffs/break, margin safety buffer, and CQG sync-deal filtering | AMP input toggles, order margin checks, broker deal records, Kernel config | Tightened CME schedule defaults, safer margin checks, filtered non-trade sync deals |

---

### How to Extend SHATrade

**Adding a new strategy (no `Core/` changes needed):**
1. Create a pure strategy folder in `SHATrade/Strategies/<Name>/` (no MT5 APIs or `input` keywords).
2. Add its MT5 settings section in `SHATrade/Platform/MT5/StrategyInputs/<Name>.inputs.mqh` and include it in `Inputs.mqh`.
3. Add a choice to `ENUM_StrategyId`, include the strategy in `Main.mqh`, and add its validation/registration cases in `Main.mq5`.
4. Update `SHATrade_Guide.md` with the new strategy and input group (CI checks automatically that blocks, strategies, input groups, and presets stay in sync).

**Moving to another platform (e.g. NinjaTrader, cTrader, Python, IBKR):**
1. Keep **Bucket 1** (`Core/` + `Strategies/`) as your blueprint and translate syntax only.
2. Rewrite **only Bucket 2** (`Platform/<NewPlatform>/`) to connect the new broker API, logging, disk storage, and any broker-specific add-on wrapper.

---

### Where to Read More

| Document | Best For |
| :--- | :--- |
| [SHATrade_Architecture.md](SHATrade_Architecture.md) | Deep design rules, evolution history, multi-strategy roadmap, and full cross-platform migration checklist |
| [SHATrade_Interfaces.md](SHATrade_Interfaces.md) | Exact data fields, enums, and method contracts for every block |
| [SHATrade_FolderStructure.md](SHATrade_FolderStructure.md) | Exact file-by-file map and `#include` graph |
| [SHATrade/Platform/MT5/README.md](SHATrade/Platform/MT5/README.md) | MT5 lifecycle wiring, AMP toggle details, and step-by-step strategy registration notes |
| [SHATrade_BacktestData.md](SHATrade_BacktestData.md) | Downloaded AMP futures dataset inventory, MT5 custom symbols (`SHAT_*`), and backtest data decisions log |
