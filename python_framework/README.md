# SHATrade Python 6-Block Strategy & Validation Framework

A clean, portable, **swappable** 6-Block Python + C++20 backtesting SDK that mirrors [`SHATrade/Strategies/SixBlock/`](../SHATrade/Strategies/SixBlock/) in MQL5 **1:1**.

- **Historical research & experiments:** see [`research/`](../research/README.md).
- **Data download & MT5 export scripts:** see [`tools/data_pipeline/`](../tools/data_pipeline/README.md).

## Swappable 6-Block Design

Every block sits behind a clean abstract base class in [`blocks/contracts.py`](blocks/contracts.py). You can replace the internal logic of **any** block later without touching the other five:

| Block | Contract (ABC) | Default Implementation | Role |
| :--- | :--- | :--- | :--- |
| **1. Playground** | `SymbolProfile` | `AMP_PROFILES` (`block1_playground.py`) | Symbol specs, lane (`Slow`/`Fast`), margins, fees, hours, limits |
| **2. Weather** | `BaseWeather` | `StandardWeather` (`block2_weather.py`) | Regime classifier (`TrendUp`, `TrendDown`, `CalmBox`, `Hurricane`) |
| **3. Edge** | `BaseEdge` | 6 built-in + `TemplateEdge` (`block3_edges/`) | Raw setup signal + stop/target/exit rules |
| **4. Trigger** | `BaseTrigger` | `StandardTrigger` (`block4_trigger.py`) | Closed-candle weather gate, direction filter, dedup, order kind |
| **5. Exit Engine** | `BaseExitEngine` | `StandardExitEngine` (`block5_exits.py`) | C++20 M1 Bid/Ask parity execution (`libv23parity.so`) |
| **6. Account Brain** | `BaseAccountBrain` | `V24cAccountBrain` (`block6_account_brain.py`) | 3-Zone sizing, `-8%/-4%` Soft Brake, 5-cap clamp-to-fit, Kill switches |

## Quick Start

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r python_framework/requirements.txt

# Point to your extracted AMP dataset (outside Git):
export SHATRADE_DATA_DIR="$HOME/market_data/amp_mt5"

# Run self-contained unit tests (no external CSV data needed):
python3 python_framework/tests/test_framework.py

# Run cross-language Python <-> MQL5 parity test:
python3 python_framework/tests/test_python_mql5_parity.py
```

`libv23parity.so` auto-compiles via `g++ -std=c++20 -O3 -shared -fPIC` on first run.

## Plugging In a New Strategy (Block 3) or Swapping Another Block

```python
from python_framework import SixBlockPipeline, BaseEdge, EdgeOutput, WeatherMode, SleeveSpec
from python_framework.blocks.block1_playground import get_profile

class MyNewEdge(BaseEdge):
    name = "MY_NEW_EDGE"
    timeframe = "D1"
    weather_mode = WeatherMode.TREND_DIR_ONLY

    def evaluate(self, frames, profile, weather):
        df = frames[self.timeframe]
        # emit +1 (long), -1 (short), or 0 (flat) + sl_dist
        sig = (df["c"] > df["sma50"]).astype("int8").to_numpy()
        return EdgeOutput(self.name, self.timeframe, self.weather_mode, df, sig, 2.0 * df["atr"].to_numpy())

pipe = SixBlockPipeline()  # Pass custom weather=..., trigger=..., or exit_engine=... anytime
```

Once a new edge passes `python_framework.validation.suite.run_validation_suite(...)`, translate only that small Block 3 class into `SHATrade/Strategies/SixBlock/Edges/` — Blocks 1, 2, 4, 5, and 6 are already mirrored in MQL5.
