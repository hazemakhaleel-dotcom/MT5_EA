"""Block 1 — The Playground: verified AMP physical-delivery SymbolProfile presets."""
from __future__ import annotations

from dataclasses import replace

from .contracts import Lane, Sector, SymbolProfile

AMP_PROFILES: dict[str, SymbolProfile] = {
    "MGC": SymbolProfile(
        symbol="MGC", label="MGC", sector=Sector.METALS, lane=Lane.SLOW,
        digits=1, point=0.1, tick_size=0.1, tick_value=1.0, dpp_eff=10.0,
        ovn_margin_usd=2428.0, day_margin_usd=607.0, rt_fee_usd=1.50,
        max_spread_ticks=10.0, anchor_sma_col="sma200", anchor_prefix="d1_",
    ),
    "GCE": SymbolProfile(
        symbol="GCE", label="MGC(GCE/10)", sector=Sector.METALS, lane=Lane.SLOW,
        digits=1, point=0.1, tick_size=0.1, tick_value=1.0, dpp_eff=10.0,
        ovn_margin_usd=2428.0, day_margin_usd=607.0, rt_fee_usd=1.50,
        max_spread_ticks=10.0, anchor_sma_col="sma200", anchor_prefix="d1_",
    ),
    "TUA": SymbolProfile(
        symbol="TUA", label="ZT", sector=Sector.RATES, lane=Lane.SLOW,
        digits=8, point=1e-8, tick_size=0.00390625, tick_value=7.8125, dpp_eff=2000.0,
        ovn_margin_usd=1320.0, day_margin_usd=330.0, rt_fee_usd=4.50,
        max_spread_ticks=3.0, anchor_sma_col="sma50", anchor_prefix="",
    ),
    "M6E": SymbolProfile(
        symbol="M6E", label="M6E", sector=Sector.FX, lane=Lane.SLOW,
        digits=5, point=1e-5, tick_size=0.0001, tick_value=1.25, dpp_eff=12500.0,
        ovn_margin_usd=231.0, day_margin_usd=57.75, rt_fee_usd=1.50,
        max_spread_ticks=3.0, usd_fx_dir=1, micro_ceiling=12,
        anchor_sma_col="sma200", anchor_prefix="d1_",
    ),
    "M6A": SymbolProfile(
        symbol="M6A", label="M6A", sector=Sector.FX, lane=Lane.SLOW,
        digits=5, point=1e-5, tick_size=0.0001, tick_value=1.00, dpp_eff=10000.0,
        ovn_margin_usd=193.0, day_margin_usd=48.25, rt_fee_usd=1.50,
        max_spread_ticks=3.0, usd_fx_dir=1, micro_ceiling=15,
        anchor_sma_col="sma200", anchor_prefix="d1_",
    ),
    "M6B": SymbolProfile(
        symbol="M6B", label="M6B", sector=Sector.FX, lane=Lane.SLOW,
        digits=4, point=0.0001, tick_size=0.0001, tick_value=0.625, dpp_eff=6250.0,
        ovn_margin_usd=187.0, day_margin_usd=46.75, rt_fee_usd=1.50,
        max_spread_ticks=3.0, usd_fx_dir=1, micro_ceiling=15,
        anchor_sma_col="sma200", anchor_prefix="d1_",
    ),
    "ZME": SymbolProfile(
        symbol="ZME", label="ZM", sector=Sector.GRAINS, lane=Lane.FAST,
        digits=1, point=0.1, tick_size=0.1, tick_value=10.0, dpp_eff=100.0,
        ovn_margin_usd=1705.0, day_margin_usd=511.50, rt_fee_usd=4.50,
        max_spread_ticks=4.0, is_grain=True, fast_flatten_hm=1255,
        anchor_sma_col="sma50", anchor_prefix="d1_",
    ),
    "ZSE": SymbolProfile(
        symbol="ZSE", label="ZS", sector=Sector.GRAINS, lane=Lane.FAST,
        digits=2, point=0.01, tick_size=0.25, tick_value=12.50, dpp_eff=50.0,
        ovn_margin_usd=2530.0, day_margin_usd=759.0, rt_fee_usd=4.50,
        max_spread_ticks=4.0, is_grain=True, fast_flatten_hm=1255,
        anchor_sma_col="sma50", anchor_prefix="d1_",
    ),
    "ZLE": SymbolProfile(
        symbol="ZLE", label="ZL", sector=Sector.GRAINS, lane=Lane.FAST,
        digits=2, point=0.01, tick_size=0.01, tick_value=6.00, dpp_eff=600.0,
        ovn_margin_usd=2310.0, day_margin_usd=693.0, rt_fee_usd=4.50,
        max_spread_ticks=4.0, is_grain=True, fast_flatten_hm=1255,
        anchor_sma_col="sma50", anchor_prefix="d1_",
    ),
    "ZWA": SymbolProfile(
        symbol="ZWA", label="ZW", sector=Sector.GRAINS, lane=Lane.FAST,
        digits=2, point=0.01, tick_size=0.25, tick_value=12.50, dpp_eff=50.0,
        ovn_margin_usd=2255.0, day_margin_usd=676.50, rt_fee_usd=4.50,
        max_spread_ticks=4.0, is_grain=True, fast_flatten_hm=1255,
        anchor_sma_col="sma50", anchor_prefix="d1_",
    ),
    "ZCE": SymbolProfile(
        symbol="ZCE", label="ZC", sector=Sector.GRAINS, lane=Lane.SLOW,
        digits=2, point=0.01, tick_size=0.25, tick_value=12.50, dpp_eff=50.0,
        ovn_margin_usd=1210.0, day_margin_usd=363.0, rt_fee_usd=4.50,
        max_spread_ticks=4.0, is_grain=True, fast_flatten_hm=1255,
        anchor_sma_col="sma50", anchor_prefix="d1_",
    ),
}

# Friendly aliases
AMP_PROFILES["ZT"] = AMP_PROFILES["TUA"]
AMP_PROFILES["ZM"] = AMP_PROFILES["ZME"]
AMP_PROFILES["ZS"] = AMP_PROFILES["ZSE"]
AMP_PROFILES["ZL"] = AMP_PROFILES["ZLE"]
AMP_PROFILES["ZW"] = AMP_PROFILES["ZWA"]
AMP_PROFILES["ZC"] = AMP_PROFILES["ZCE"]


def get_profile(symbol: str, **overrides) -> SymbolProfile:
    """Return a copy of a verified AMP SymbolProfile with optional field overrides."""
    key = symbol.upper()
    if key not in AMP_PROFILES:
        raise KeyError(f"Unknown symbol profile: {symbol!r}. Known: {sorted(AMP_PROFILES)}")
    return replace(AMP_PROFILES[key], **overrides)
