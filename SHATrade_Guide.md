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
| [FX_Live_Safe.set](presets/FX_Live_Safe.set) | Forex pairs | Distance in **points**, fractional lots allowed, AMP add-on **off**, max 1 open trade, 0.5% risk per trade, starts paused |
| [AMP_6B_Slow_ZT_Composite.set](presets/AMP_6B_Slow_ZT_Composite.set) | 2-Year Note (`ZT`), Slow Lane | 6-Block composite (`Calendar TOM` fixed-SL priority over `Donchian 55` ATR trail), 3-Zone sizing (`2.25%` / `6%` cap), `-8%/-4%` Soft Brake, coordinator & 5-cap clamp on |
| [AMP_6B_Slow_MGC_Trendline.set](presets/AMP_6B_Slow_MGC_Trendline.set) | Micro Gold (`MGC`), Slow Lane | 6-Block causal `H4 -> H1` pivot trendline breakout, `H4` ATR trailing, 3-Zone sizing (`2.25%` / `6%` cap), `-8%/-4%` Soft Brake, coordinator on |
| [AMP_6B_Slow_M6E_Keltner.set](presets/AMP_6B_Slow_M6E_Keltner.set) | Micro EUR/USD (`M6E`), Slow Lane | 6-Block `D1 Keltner -> H1` snapback, 24-bar dead-trade cut, max 12 contracts, `4%` same-direction USD FX risk cap, coordinator on |
| [AMP_6B_Fast_ZME_RTHOpen.set](presets/AMP_6B_Fast_ZME_RTHOpen.set) | Soybean Meal (`ZME`), Fast Lane | 6-Block CBOT RTH open continuation (`M30` chart synthesizing the `08:30–09:30 CT` opening bar), hard daily flat `12:55 CT`, `4%` Ag & single-trade cap, max 1 Ag trade, coordinator on |

> **Tip:** `FX_Live_Safe.set` and `AMP_CME_MES_Live.set` are conservative starting templates (`0.5%` risk/trade, `3%` daily DD, `8%` total DD, `2%` open risk). The four `AMP_6B_*.set` presets carry the V2.4c Block 6 portfolio defaults (starting paused for safety). Always verify margins, fees, and timezone offset against your live AMP rate sheet before unpausing.

### Choosing a Strategy

SHATrade uses a single compiled bot (`Main.ex5`) with a top **Strategy Selector** dropdown (`INP_StrategyId`):

- Pick **one active strategy** from the dropdown: `EMA Cross` (`0`) or `Six-Block Modular Framework` (`1`).
- Configure **only that strategy's section** below the dropdown (`Strategy: EMA Cross` or `Strategy: Six-Block Framework`).
- In `Six-Block` mode, you can optionally set a secondary Block 3 edge (`INP_S6BSecondaryEdgeId`) to run a dual-sleeve netting-safe composite under one magic number (`CCompositeStrategy`: open trade holds, flat tie-break favors child 0).
- Inactive strategies are never registered or called, so they add **zero overhead** in live trading or the Strategy Tester.

### MT5 Input Groups at a Glance

| Input Group | What It Controls | Key Things to Check |
| :--- | :--- | :--- |
| **Strategy Selector** | Which strategy runs on this chart | Pick `EMA Cross` or `Six-Block` (`INP_StrategyId`) |
| **Strategy: EMA Cross** | Entry and exit rules for the EMA Cross strategy | Fast/slow EMA periods, ATR stop/target multipliers, min strength, reversal toggle |
| **Strategy: Six-Block Framework** | Swappable 6-Block modules, edge choice, weather, trigger, and exit rules | Primary/optional secondary edge, Slow/Fast lane, weather anchor TF, session/flat CT clock, ATR stops, pullback limit, dead-trade cut |
| **Kernel & Runtime** | Symbol, timeframe, asset profile, timer, pause/kill flags, chart ID | Asset class (`Auto/Forex/Futures/Stocks`), distance unit (`Points/Ticks`), unique magic base per chart, starts paused |
| **Market Data & Session** | Bar lookback, trading hours, daily break, Friday close, holidays, expiry | Session start/end, entry cutoff, exchange break, holiday early-close CSV, timezone offset, stale-quote limit |
| **State & Safety Limits** | Telemetry cadence, daily/total drawdown limits, Soft Brake, error storm limit | Daily DD%, peak-equity Total DD%, Soft Brake `-8%/-4%` hysteresis (default off `0%`), kill-on-breach switches, error limit |
| **Shared Exit Signals** | Time-based exits shared across strategies | Maximum bars to hold a trade (`0` turns it off) |
| **Risk Management** | Stop checks, Floor or 3-Zone sizing, Soft Brake halving, margin limit, costs | Risk% per trade, min R:R, `SM_Floor` vs `SM_ThreeZone`, quiet-bar floor, nearest-int rounding, single-trade stop cap%, RT cost |
| **Portfolio Constraints** | Account-wide caps, 5-cap clamp-to-fit, netting/hedging, cross-chart sharing | Max trades, total open risk%, sector/USD FX sign, `ClampToFit`, total margin%, FX/Ag caps, `GlobalVariable` coordinator toggle & TTL |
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

### Swappable 6-Block Architecture (Python & MQL5)

Both `python_framework/` (fast research & validation) and `SHATrade/Strategies/SixBlock/` (live MT5 execution) mirror the exact same **6 swappable blocks**. You can swap out the logic inside **any** block without changing the rest of the pipeline:

```mermaid
flowchart LR
    B1["Block 1: Playground (Symbol Profile)"] --> B2["Block 2: Weather (Regime + Hurricane Guard)"]
    B2 --> B3["Block 3: Edge (Signal Idea / Module A-D, F3, Template)"]
    B3 --> B4["Block 4: Trigger (Closed-Bar Gate + Limit/Market)"]
    B4 --> B5["Block 5: Exits (Flat Clock, Edge Exit, Early Cut, Hold)"]
    B5 --> B6["Block 6: Account Brain (3-Zone Sizing, Soft Brake, 5-Cap Clamp)"]
```

- **Cross-language parity:** `python_framework/tests/test_python_mql5_parity.py` compiles the real MQL5 headers and verifies bar-by-bar parity against Python for Weather, Donchian, RangeFade, CalendarTOM, 3-Zone sizing, and Soft Brake hysteresis.
- **Starter Edge Toolkit:** Donchian-55 (`A_CTA_DON55_B`), Causal `H4->H1` Trendline (`A_TL_H4H1_B`), `D1 Keltner->H1` Snapback (`B_DKELT15_B`), Sideways Keltner Fade (`C_D1_KELT_S5`), Treasury Turn-of-Month (`D_TOM_LS`), CBOT RTH Open Continuation (`F3_CBOT_RTH_K10`), plus a blank `TemplateEdge` for new ideas.

---

### Block-by-Block Reference

Each block below lists its **main job**, **what goes in**, and **what comes out** in plain words.

#### Bucket 1 — Core Engine (`SHATrade/Core/`)

| Block | Main Functionality | Inputs (Simple) | Outputs (Simple) |
| :--- | :--- | :--- | :--- |
| **Shared** | Common building blocks used everywhere: neutral data types, rounding/indicator math, pure UTC time helpers, unique trade IDs, and abstract logging, storage, and cross-chart coordinator ports (`IAccountCoordinator`) | Raw numbers, prices, timestamps, log messages, save/load data, chart exposure slots | Clean prices, EMAs/ATR, UTC keys, trade ownership flags, routed logs, saved text, aggregated peer exposure |
| **Platform** | The swappable contract ("socket") between the portable brain and whatever broker platform is plugged in | Broker requests (quotes, bars, positions, send/modify/close orders, save/load identity) | Standardized market data, positions, order results, neutral error reasons, connected status |
| **State** | Tracks account health, daily and peak-equity drawdown, `-8%/-4%` Soft Brake hysteresis, slippage stats, consecutive errors, Pause, and Kill switches | Account equity, trade fills, error counts, safety limits, timezone offset | Current health flags (incl. Soft Brake), drawdown percentages, pause/kill decisions, telemetry summaries |
| **MarketPlatform** | Caches symbol rules, trading hours, daily breaks, holidays, contract expiry, and price bars so every block shares one clean view | Symbol, timeframe, schedule settings, current time, raw broker quotes/bars | One consistent market snapshot (spread, session open/cutoff/expiry status, fresh bars) |
| **Signals** | Plug-and-play hub that holds the active strategy's entry and exit blocks and routes calls to them | Registered strategy blocks, magic ID, market snapshot, price bars, open positions | Candidate entry signals and exit/reversal advice (all tagged with the strategy ID) |
| **Risk** | Gatekeeper that checks every trade idea and calculates safe Floor or V2.4c **3-Zone Volatility Sizing** (with quiet-bar floor and Soft Brake halving) | Account equity/free margin, risk settings, sizing mode, Soft Brake state, costs, live quote, signal | Approved lot/contract size, risk per lot, expected risk amount, reward:risk ratio — or a clear reject reason |
| **Portfolio** | Enforces account-wide exposure caps, optional **5-cap clamp-to-fit**, cross-chart coordinator totals, netting/hedging rules, and ranks competing signals | Sized trade intents, open positions, pending orders, peer chart totals, sector/FX/Ag/margin cap rules | Filtered, clamped, ranked list of trades allowed to be placed right now |
| **Execution** | Single source of truth for sending, modifying, canceling, and closing orders, plus reconciling against the broker | Approved orders, execution policy (spread, filling mode, retries), broker state | Placed/modified/closed results, deferred stop-repair list, healed position/order cache, slippage report |
| **PositionManager** | Protects open trades using an exit-first waterfall: forced exits, pending TTL cleanup, stop repair, strategy exits, break-even, and trailing | Open positions, pending orders, market snapshot, trailing rules, exit blocks | Close/cancel/stop-move actions, emergency-exit alerts, reversal requests, updated trade tracking |
| **Kernel** | Top-level conductor that runs every cycle in order, publishes coordinator heartbeats, applies asset-class profiles, handles trade events, and saves/restores state | Tick/timer/trade events, full framework config, saved disk state (incl. Soft Brake latch) | Coordinated cycle execution, entry safety gate decisions, updated crash-safe state on disk |

#### Bucket 1 — Plug-and-Play Strategies (`SHATrade/Strategies/`)

| Block | Main Functionality | Inputs (Simple) | Outputs (Simple) |
| :--- | :--- | :--- | :--- |
| **EMACross** | Example plug-and-play trend strategy using fast/slow EMA crossovers with ATR-based stops and targets (plus optional opposite-cross exit/reversal) | Market snapshot, recent bars, open position (for exit), EMA/ATR parameters | Buy/sell entry idea (with stop, target, strength) or exit/reversal advice |
| **SixBlock** | Swappable 6-Block pipeline (Blocks 1–5) mirrored 1:1 with `python_framework/`, shipping 6 starter edges plus `TemplateEdge` | Symbol profile, anchor/chart bars, market snapshot, edge selection, exit settings | Buy/sell entry signal (market or timed pullback limit) and structured exit advice |
| **Common / MaxHoldExit & CompositeStrategy** | Shared helpers: trading-bar max-hold exit (weekend-aware) and netting-safe `CCompositeStrategy` combining multiple child sleeves under one magic | Open position, trading bars, max-hold bar count, child `IStrategy` blocks | Exit-now advice when hold time expires; prioritized/quorum combined entry & routed child exit |

#### Bucket 2 — Platform & Broker Shell (`SHATrade/Platform/MT5/`)

| Block | Main Functionality | Inputs (Simple) | Outputs (Simple) |
| :--- | :--- | :--- | :--- |
| **Platform/MT5** | The thin MT5 wrapper: UI inputs (`StrategyInputs/`), validation, duplicate-chart lock, `CoordinatorMT5` (`GlobalVariables`), broker adapter, log printer, atomic disk state | MT5 chart/tick/timer/trade events, user inputs, `.set` preset files, Core requests | Validated settings wired to Kernel, real MT5 orders, shared RAM exposure slots, logs, crash-safe state files |
| **AMPFuturesBlock** *(optional)* | Standalone wrapper for AMP Futures (turned off unless `INP_AMPEnable = true`): CME cutoffs/break, margin safety buffer, and CQG sync-deal filtering | AMP input toggles, order margin checks, broker deal records, Kernel config | Tightened CME schedule defaults, safer margin checks, filtered non-trade sync deals |

---

### How to Extend SHATrade

**Adding a new Block 3 Edge inside `SixBlock` (fastest path):**
1. Copy `python_framework/blocks/block3_edges/template_edge.py` to research and validate your idea with `python_framework/validation/suite.py`.
2. Copy `SHATrade/Strategies/SixBlock/Edges/S6B.Edge.Template.mqh`, implement `IS6BEdge`, add an `S6BEdgeId` enum value, and wire it in `SixBlockStrategy.mqh`.
3. Run `python3 python_framework/tests/test_python_mql5_parity.py` and `python3 tests/run_e2e_backtest.py`.

**Adding a completely new standalone strategy (no `Core/` changes needed):**
1. Create a pure strategy folder in `SHATrade/Strategies/<Name>/` (no MT5 APIs or `input` keywords).
2. Add its MT5 settings section in `SHATrade/Platform/MT5/StrategyInputs/<Name>.inputs.mqh` and include it in `Inputs.mqh`.
3. Add a choice to `ENUM_StrategyId`, include the strategy in `Main.mqh`, and add its validation/registration cases in `Main.mq5`.
4. Update `SHATrade_Guide.md` with the new strategy and input group (CI checks automatically that blocks, strategies, input groups, and presets stay in sync).

**Moving to another platform (e.g. NinjaTrader, cTrader, Python, IBKR):**
1. Keep **Bucket 1** (`Core/` + `Strategies/`) as your blueprint and translate syntax only.
2. Rewrite **only Bucket 2** (`Platform/<NewPlatform>/`) to connect the new broker API, coordinator, logging, disk storage, and any broker-specific add-on wrapper.

---

### Where to Read More

| Document | Best For |
| :--- | :--- |
| [SHATrade_Architecture.md](SHATrade_Architecture.md) | Deep design rules, 6-Block & V2.4c Block 6 architecture, multi-strategy combiner, and cross-platform migration checklist |
| [SHATrade_Interfaces.md](SHATrade_Interfaces.md) | Exact data fields, enums, and method contracts for every block |
| [SHATrade_FolderStructure.md](SHATrade_FolderStructure.md) | Exact file-by-file map and `#include` graph |
| [SHATrade/Platform/MT5/README.md](SHATrade/Platform/MT5/README.md) | MT5 lifecycle wiring, `CoordinatorMT5`, AMP toggle details, and step-by-step strategy registration notes |
| [python_framework/README.md](python_framework/README.md) | Portable Python 6-Block SDK, edge toolkit, swapping blocks, and validation suite |
| [tools/data_pipeline/README.md](tools/data_pipeline/README.md) | AMP MT5 history export scripts and C++20 dataset builders |
| [research/README.md](research/README.md) | Consolidated Phase 1–17 and V1.0–V2.4c research scripts, CSVs, and validation reports |
| [SHATrade_BacktestData.md](SHATrade_BacktestData.md) | Downloaded AMP futures dataset inventory, MT5 custom symbols (`SHAT_*`), and backtest data decisions log |
