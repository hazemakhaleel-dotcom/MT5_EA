# SHATrade Data Pipeline & MT5 Export Tools

This folder contains every tool required to download, build, verify, and import the AMP Global (USA) MT5 historical futures dataset used by `python_framework/`, `research/`, and the MT5 Strategy Tester.

> Raw CSV market data (`~17 GB` uncompressed) is kept outside Git. See [`SHATrade_BacktestData.md`](../../SHATrade_BacktestData.md) for the full inventory and decisions log.

## Layout

```text
tools/data_pipeline/
├── README.md                        # This guide
├── build_tools.sh                   # One-command C++20 build script
├── dataset_builder/
│   ├── build_dataset.cpp            # Core 8-commodity Option 2 continuous builder
│   ├── build_dataset_ext.cpp        # Extended Rates/FX dataset builder
│   ├── build_dataset_v23.cpp        # V2.3 candidate dataset builder (MGC, M6E, M6A, grains)
│   ├── MANIFEST.md                  # Build manifest for original 8 commodities
│   ├── MANIFEST_EXT6.md             # Build manifest for Rates & FX roots
│   └── MANIFEST_V23.md              # Build manifest for V2.3 candidates
└── mt5_export/
    ├── ExportFX.mq5                 # Export FX contracts from AMP MT5
    ├── ExportJY6.mq5                # Export 6J reference contract
    ├── ExportNew6.mq5               # Export Rates/FX roots (TUA, FVA, TYA, EEU, EJY, M6B)
    ├── ExportV23.mq5                # Export V2.3 candidates (MGC, M6E, M6A, ZLE, ZWA, ZME, XC, XB)
    ├── Import_SHAT_CustomSymbols.mq5# Create tradeable SHAT_* custom symbols in MT5
    ├── ListSyms.mq5                 # List available AMP futures symbols
    ├── ProbeSpecs13.mq5             # Probe contract specs (digits, tick, margin) for 13 roots
    └── ProbeSpecsV23.mq5            # Probe live AMP contract specs for V2.3 candidates
```

## 1. Compile the C++20 Tools

```bash
chmod +x tools/data_pipeline/build_tools.sh
bash tools/data_pipeline/build_tools.sh
```

This compiles `build_dataset`, `build_dataset_ext`, `build_dataset_v23`, and `python_framework/core/cpp/libv23parity.so`.

## 2. Restore Pre-Built Data From Private Google Drive

Download the `.tar.gz` archives and checksum files from the private Drive folder **`SHATrade_BacktestData_AMP_2026-12`** into a single temporary directory, then verify and extract:

```bash
# Original 8 commodities (GCE, SIE, CLE, NGE, CPE, PLE, ZSE, ZCE)
sha256sum -c SHA256SUMS.txt
mkdir -p ~/market_data/amp_mt5
for f in amp_mt5_*.tar.gz; do
  tar -xzf "$f" -C ~/market_data/amp_mt5
done

# V2.3 / V2.4 expansion (TUA, FVA, TYA, EEU, EJY, JY6, M6B, M6E, M6A, MGC, ZLE, ZWA, ZME, XC, XB)
sha256sum -c SHA256SUMS_V23.txt
for f in amp_mt5_v23_*.tar.gz; do
  tar -xzf "$f" -C ~/market_data/amp_mt5
done

# Point python_framework/ at your extracted folder:
export SHATRADE_DATA_DIR="$HOME/market_data/amp_mt5"
```

## 3. Refresh Data Directly From AMP MT5

1. Copy the desired `.mq5` exporter scripts from `mt5_export/` into `<AMP MT5 Data Folder>/MQL5/Scripts/` and compile them in MetaEditor64.
2. Run `ProbeSpecsV23.mq5` and the relevant `Export*.mq5` script on an AMP demo chart (outputs write to `MQL5/Files/`).
3. Run the matching `build_dataset*` binary to generate both `contracts/<ROOT>/<CONTRACT>/` (untouched raw bars) and `continuous_backadjusted/<ROOT>/` (volume-rolled Panama additive back-adjusted bars + `roll_schedule.csv`).
4. (Optional) Copy `Import_SHAT_CustomSymbols.mq5` into `MQL5/Scripts/` and run it once inside AMP MT5 to rebuild the tradeable `SHAT_*` custom symbols for Stage 1 Strategy Tester screening.
