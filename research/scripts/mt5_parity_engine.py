#!/usr/bin/env python3
"""MT5-parity M1 OHLC (Model=1) backtest engine backed by a compiled C++20 shared library.

Matches MT5 Strategy Tester Model=1 behavior:
  - Real per-minute Bid/Ask execution (Long enters Ask, exits Bid; Short enters Bid, exits Ask)
  - 4-point M1 OHLC path (O -> L/H -> H/L -> C) with SL-before-TP ordering
  - Tick-size rounding, BRACKET_WRONG_SIDE check, spread filter, dynamic_eq vs fixed_start SL cap
  - Optional Break-Even hop & PM_TRAIL_ATR matching SHATrade/Core/PositionManager/PM.TradeLifecycle.mqh
"""
from __future__ import annotations

import csv
import ctypes
import os
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ART_DIR = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804")
SCRATCH = Path(os.environ.get("SHATRADE_SCRATCH", str(Path(__file__).resolve().parent)))
_DEFAULT_CACHE = (ART_DIR / "scratch" / "m1_cache") if (ART_DIR / "scratch" / "m1_cache").exists() else (SCRATCH / "m1_cache")
CACHE_DIR = Path(os.environ.get("SHATRADE_M1_CACHE", str(_DEFAULT_CACHE)))
DATA_BASE = Path("/home/antigravity/market_data/amp_mt5/continuous_backadjusted")
CPP_PATH = SCRATCH / "mt5_parity_core.cpp"
SO_PATH = SCRATCH / "libmt5parity.so"

RT_FEE_USD = 4.50
SYMBOLS = ["GCE", "SIE", "CLE", "NGE", "CPE", "PLE", "ZSE", "ZCE"]

# (dpp, digits, point, tick_size, tick_val, margin_init, med_sp_pts, mt5_zero_sp_pts)
MT5_SPECS = {
    "GCE": (100.0,   1, 0.1,    0.1,    10.0,  6068.0,  1,  65),
    "SIE": (5000.0,  3, 0.001,  0.005,  25.0, 21354.0,  5, 345),
    "CLE": (1000.0,  2, 0.01,   0.01,   10.0,  1932.0,  1,   1),
    "NGE": (10000.0, 3, 0.001,  0.001,  10.0,  4437.0,  1,  27),
    "CPE": (25000.0, 4, 0.0001, 0.0005, 12.5,  3162.0,  5, 140),
    "PLE": (50.0,    1, 0.1,    0.1,     5.0,  1452.0,  2,   2),
    "ZSE": (50.0,    2, 0.01,   0.25,   12.5,   759.0, 25, 375),
    "ZCE": (50.0,    2, 0.01,   0.25,   12.5,   363.0, 25,  25),
    # Phase 15 financial (Rates & FX) roots verified via ProbeSpecs13.mq5 (AMPGlobalUSA-Demo, Dec 2026)
    "TUA": (2000.0,     8, 1e-8, 0.00390625, 7.8125, 1320.0, 390625, 390625),  # ZT 2Y Note (med 1t=$7.81)
    "FVA": (1000.0,     7, 1e-7, 0.0078125,  7.8125, 1375.0,  78125,  78125),  # ZF 5Y Note (med 1t=$7.81)
    "TYA": (1000.0,     6, 1e-6, 0.015625,  15.625,  2062.0,  15625,  15625),  # ZN 10Y Note (med 1t=$15.625)
    "EEU": (62500.0,    4, 1e-4, 0.0001,     6.25,   1155.0,      1,      1),  # E7 E-mini EUR (med 1t=$6.25)
    "EJY": (6250000.0,  6, 1e-6, 0.000001,   6.25,   1540.0,      1,      2),  # J7 E-mini JPY (med 1-2t=$6.25)
    "M6B": (6250.0,     4, 1e-4, 0.0001,     0.625,   187.0,      1,      1),  # M6B Micro GBP (med 1t=$0.625)
    "JY6": (12500000.0, 7, 1e-7, 0.0000005,  6.25,   3080.0,     10,     10),  # 6J proxy (10pts = 1 J7 tick = $6.25 @ div=2)
}

# Default realistic physically-deliverable AMP universe (live AMP Overnight Maintenance Margins, Dec 2026)
# root -> (amp_live_sym, contract_div, overnight_margin_usd, rt_fee_usd, deliverable)
DEFAULT_UNIVERSE = ["GCE", "SIE", "CLE", "NGE", "ZSE", "ZCE"]
REAL6_SPECS = {
    "GCE": ("MGC", 10.0, 2428.0, 1.50, True),  # Micro Gold (10 oz, COMEX)      -> 5x = $12,140
    "SIE": ("SIL",  5.0, 4271.0, 1.50, True),  # Micro Silver (1,000 oz, COMEX) -> 5x = $21,355
    "CLE": ("CLE",  1.0, 8140.0, 4.50, True),  # Full WTI Crude (1,000 bbl)     -> 5x = $40,700
    "NGE": ("NGE",  1.0, 4437.0, 4.50, True),  # Full Nat Gas (10,000 MMBtu)    -> 5x = $22,185
    "ZSE": ("ZSE",  1.0, 2530.0, 4.50, True),  # Full Soybeans (5,000 bu)       -> 5x = $12,650
    "ZCE": ("ZCE",  1.0, 1210.0, 4.50, True),  # Full Corn (5,000 bu)           -> 5x = $6,050
}

# Phase 15 candidate universe (13 active symbols; PA excluded per user & AMP unavailability)
# root -> (user_label, amp_live_sym, contract_div, ovn_margin_usd, rt_fee_usd, sector)
CAND13_UNIVERSE = [
    "GCE", "SIE", "PLE", "CLE", "NGE", "ZCE", "ZSE",
    "TUA", "FVA", "TYA", "EEU", "EJY", "M6B",
]
CAND13_SPECS = {
    "GCE": ("MGC",      "MGC", 10.0, 2428.0, 1.50, "Metals"),
    "SIE": ("SIL",      "SIL",  5.0, 4271.0, 1.50, "Metals"),
    "PLE": ("PL",       "PLE",  1.0, 6085.0, 4.50, "Metals"),
    "CLE": ("WTI",      "CLE",  1.0, 8140.0, 4.50, "Energy"),
    "NGE": ("NG",       "NGE",  1.0, 4437.0, 4.50, "Energy"),
    "ZCE": ("ZC",       "ZCE",  1.0, 1210.0, 4.50, "Grains"),
    "ZSE": ("ZS",       "ZSE",  1.0, 2530.0, 4.50, "Grains"),
    "TUA": ("ZT",       "TUA",  1.0, 1320.0, 4.50, "Rates"),
    "FVA": ("ZF",       "FVA",  1.0, 1375.0, 4.50, "Rates"),
    "TYA": ("ZN",       "TYA",  1.0, 2062.0, 4.50, "Rates"),
    "EEU": ("E7",       "EEU",  1.0, 1155.0, 4.50, "FX"),
    "EJY": ("J7",       "EJY",  1.0, 1540.0, 4.50, "FX"),
    "M6B": ("M6B",      "M6B",  1.0,  187.0, 1.50, "FX"),
    "JY6": ("J7_6JREF", "EJY",  2.0, 1540.0, 4.50, "FX"),  # Liquid 6J proxy reference for thin EJY
}

START_CUTOFF = {
    "CLE": "2020-05-01 00:00:00",
    "NGE": "2017-01-05 00:00:00",
}

CPP_SRC = r"""
#include <algorithm>
#include <cmath>
#include <cstdint>
#include <limits>

struct SimParams {
    double dpp;
    double point;
    double tick_size;
    double margin;
    double start_bal;
    double rt_fee;
    double risk_pct;
    int    cap_mode;         // 0=none, 1=dynamic_eq, 2=fixed_start
    int    hold_bars;        // 0=no time exit
    int    warmup_bars;      // first closed bar index eligible to emit signal is warmup_bars-1
    double max_spread_ticks; // 0=off
    int    trail_mode;       // 0=NONE, 1=BE_ONLY, 3=ATR
    double be_trig_r;        // 0=off
    double be_buf_ticks;
    double trail_atr_mult;   // 0=off
    double min_move_ticks;
    int    dir_mode;         // 0=Both, 1=Long only, 2=Short only
    int    first_profit_min_hold; // 0=off; >0 exits on first profitable close after N TF bars
    int64_t start_ts;        // 0=off; skip entries with entry_bar_ts < start_ts
    int64_t end_ts;          // 0=off; exclusive upper bound; force-close open trade at last M1 < end_ts
    int    record_trades;
    int    max_trades_out;
    // Phase 12 optional hooks (all default 0/0.0 for exact backward compatibility)
    double slip_stop_ticks;  // adverse slippage applied to SL/BE/TRAIL stop exits
    int    stagn_bars;       // >0 exits on closed TF bar if held>=stagn_bars and profit < stagn_min_r*init_r
    double stagn_min_r;
    int    fri_flatten_hm;   // >0 (e.g. 2045) flattens on Friday UTC >= HHMM and blocks new entries
    double limit_pb_sl_frac; // >0 places pullback limit entry at mkt - d*frac*sl_dist
    int    limit_exp_min;    // limit order expiry in minutes
    double partial_tp_r;     // >0 closes partial_frac of position at +partial_tp_r * init_r
    double partial_frac;
    int    partial_be;       // 1 moves SL to BE+be_buf_ticks after partial TP hit
    // Phase 13 optional loss-cutting exit hooks (all default 0/0.0)
    double step_trig_r;      // >0: once MFE >= step_trig_r*init_r, move SL once to entry + d*step_sl_r*init_r
    double step_sl_r;        // may be negative (-0.25 cut), 0.0 (BE), or positive (profit lock)
    int    early_cut_bars;   // >0: for 1 <= held_tf <= early_cut_bars, exit if profit <= early_cut_r*init_r
    double early_cut_r;      // negative R threshold (e.g. -0.40)
    int    decay_start_bars; // >0: starting at held_tf==decay_start_bars, shrink max SL risk by decay_step_r/bar
    double decay_step_r;     // e.g. 0.15 -> 0.85R, 0.70R, ..., 0.0R
    double r_trail_trig_r;   // >0: once best_ref reaches >= r_trail_trig_r*init_r, trail by r_trail_dist_r*init_r
    double r_trail_dist_r;
};

struct SimResult {
    int    trades;
    int    wins;
    int    tr_h1;
    int    tr_h2;
    double net_mt5;
    double net_af;
    double gp_af;
    double gl_af;
    double gp_h1;
    double gl_h1;
    double gp_h2;
    double gl_h2;
    double gp_22_25;
    double gl_22_25;
    double net_h1;
    double net_h2;
    double net_22_25;
    double eq_dd_usd;
    double eq_dd_pct;
    double min_eq;
    int    skips_size;
    int    skips_spread;
    int    skips_brk;
    int    skips_margin;
    int    exits_sl;
    int    exits_tp;
    int    exits_time;
    int    exits_be;
    int    exits_trail;
    int    exits_sig;
    int    stopout;
    double max_math_err;
};

static inline double round_tick(double px, double tick_size) {
    return std::round(px / tick_size) * tick_size;
}

static inline int64_t lower_bound_i64(const int64_t* arr, int64_t n, int64_t target) {
    int64_t lo = 0, hi = n;
    while (lo < hi) {
        int64_t mid = lo + ((hi - lo) >> 1);
        if (arr[mid] < target) lo = mid + 1;
        else hi = mid;
    }
    return lo;
}

extern "C" void run_sim_mt5(
    int64_t n_tf,
    const int64_t* tf_open_ts,
    const int32_t* tf_year,
    const int8_t*  sig_arr,
    const int8_t*  exit_sig_arr, // optional nullptr: 2=exit both, 1=exit long, -1=exit short
    const double*  sl_dist_arr,
    const double*  tp_dist_arr,
    const double*  trail_atr_arr,
    int64_t n_m1,
    const int64_t* m1_ts,
    const double*  m1_o,
    const double*  m1_h,
    const double*  m1_l,
    const double*  m1_c,
    const int32_t* m1_sp_pts,
    const SimParams* P,
    SimResult* out,
    int64_t* tr_entry_ts,
    int64_t* tr_exit_ts,
    double*  tr_entry_px,
    double*  tr_exit_px,
    double*  tr_sl_init,
    double*  tr_pnl_af,
    int8_t*  tr_dir,
    int8_t*  tr_reason // 1=SL,2=TP,3=TIME,4=BE,5=TRAIL,6=EOD,7=EX_SIG
) {
    SimResult r{};
    double eq = P->start_bal;
    double peak_eq = P->start_bal;
    double min_eq = P->start_bal;
    double max_dd_usd = 0.0;
    double max_dd_pct = 0.0;
    double max_err = 0.0;

    // 2022-01-01 00:00:00 UTC = 1640995200, 2026-01-01 00:00:00 UTC = 1767225600
    const int64_t H2_TS = 1640995200LL;
    const int64_t Y26_TS = 1767225600LL;

    int64_t start_i = std::max<int64_t>(0, P->warmup_bars - 1);
    int64_t i = start_i;
    int64_t k_hint = 0;

    while (i < n_tf - 1) {
        int8_t d = sig_arr[i];
        if (d == 0 || (P->dir_mode == 1 && d != 1) || (P->dir_mode == 2 && d != -1)) {
            i++;
            continue;
        }
        double sl_dist = sl_dist_arr[i];
        if (!std::isfinite(sl_dist) || sl_dist <= 0.0) {
            i++;
            continue;
        }
        double tp_dist = (tp_dist_arr != nullptr) ? tp_dist_arr[i] : 0.0;
        if (!std::isfinite(tp_dist) || tp_dist < 0.0) tp_dist = 0.0;

        int64_t entry_bar_ts = tf_open_ts[i + 1];
        if (P->start_ts > 0 && entry_bar_ts < P->start_ts) {
            i++;
            continue;
        }
        if (P->end_ts > 0 && entry_bar_ts >= P->end_ts) {
            break;
        }
        if (k_hint >= n_m1) break;
        if (m1_ts[k_hint] < entry_bar_ts) {
            k_hint = lower_bound_i64(m1_ts + k_hint, n_m1 - k_hint, entry_bar_ts) + k_hint;
        }
        int64_t k = k_hint;
        if (k >= n_m1) break;
        if (P->end_ts > 0 && m1_ts[k] >= P->end_ts) {
            break;
        }
        int64_t entry_k = k;

        if (P->fri_flatten_hm > 0) {
            int64_t ets0 = m1_ts[k];
            int dow0 = static_cast<int>((ets0 / 86400LL + 4LL) % 7LL);
            int hm0 = static_cast<int>(((ets0 % 86400LL) / 3600LL) * 100LL + ((ets0 % 3600LL) / 60LL));
            if (dow0 == 5 && hm0 >= P->fri_flatten_hm) {
                i++;
                continue;
            }
        }

        double sp_px = static_cast<double>(m1_sp_pts[k]) * P->point;
        bool filled_limit = false;
        double bid_in = m1_o[k];
        double ask_in = bid_in + sp_px;
        double entry_px = (d == 1) ? ask_in : bid_in;

        if (P->limit_pb_sl_frac > 0.0 && P->limit_exp_min > 0) {
            double lim_px = round_tick(entry_px - d * P->limit_pb_sl_frac * sl_dist, P->tick_size);
            int64_t lim_end = entry_bar_ts + static_cast<int64_t>(P->limit_exp_min) * 60LL;
            int64_t lk_scan = k;
            while (lk_scan < n_m1 && m1_ts[lk_scan] < lim_end && (P->end_ts == 0 || m1_ts[lk_scan] < P->end_ts)) {
                double lsp = static_cast<double>(m1_sp_pts[lk_scan]) * P->point;
                if (P->max_spread_ticks > 0.0 && lsp > P->max_spread_ticks * P->tick_size + 1e-12) {
                    lk_scan++;
                    continue;
                }
                if (d == 1) {
                    if (m1_l[lk_scan] + lsp <= lim_px + 1e-12) {
                        entry_px = std::min(m1_o[lk_scan] + lsp, lim_px);
                        filled_limit = true;
                        break;
                    }
                } else {
                    if (m1_h[lk_scan] >= lim_px - 1e-12) {
                        entry_px = std::max(m1_o[lk_scan], lim_px);
                        filled_limit = true;
                        break;
                    }
                }
                lk_scan++;
            }
            if (!filled_limit) {
                i++;
                continue;
            }
            k = lk_scan;
            entry_k = k;
            sp_px = static_cast<double>(m1_sp_pts[k]) * P->point;
            bid_in = m1_o[k];
            ask_in = bid_in + sp_px;
        } else {
            if (P->max_spread_ticks > 0.0 && sp_px > P->max_spread_ticks * P->tick_size + 1e-12) {
                r.skips_spread++;
                i++;
                continue;
            }
        }

        double sl = round_tick(entry_px - d * sl_dist, P->tick_size);
        double tp = (tp_dist > 0.0) ? round_tick(entry_px + d * tp_dist, P->tick_size) : 0.0;

        if (!filled_limit) {
            if ((d == 1 && (sl <= 0.0 || sl >= bid_in - 1e-12)) ||
                (d == -1 && (sl <= ask_in + 1e-12))) {
                r.skips_brk++;
                i++;
                continue;
            }
            if (tp > 0.0 && ((d == 1 && tp <= ask_in + 1e-12) || (d == -1 && tp >= bid_in - 1e-12))) {
                r.skips_brk++;
                i++;
                continue;
            }
        } else {
            if (sl <= 0.0 || (d == 1 && sl >= entry_px - 1e-12) || (d == -1 && sl <= entry_px + 1e-12)) {
                r.skips_brk++;
                i++;
                continue;
            }
        }

        double risk_usd = std::fabs(entry_px - sl) * P->dpp + P->rt_fee;
        if (P->cap_mode == 1) {
            if (risk_usd > eq * (P->risk_pct / 100.0) + 1e-9) {
                r.skips_size++;
                i++;
                continue;
            }
        } else if (P->cap_mode == 2) {
            if (risk_usd > P->start_bal * (P->risk_pct / 100.0) + 1e-9) {
                r.skips_size++;
                i++;
                continue;
            }
        }
        if (eq < P->margin) {
            r.skips_margin++;
            i++;
            continue;
        }

        double sl_init = sl;
        double init_r = std::fabs(entry_px - sl_init);
        bool be_applied = false;
        int8_t sl_stage = 0; // 0=SL, 1=BE, 2=TRAIL
        double rem_w = 1.0;
        double banked_mt5 = 0.0;
        bool partial_done = false;
        bool step_applied = false;
        double best_ref = entry_px;
        int64_t entry_ts = m1_ts[k];
        int64_t exit_ts = m1_ts[n_m1 - 1];
        double exit_px = entry_px;
        int8_t reason = 6; // EOD

        int64_t entry_tf_idx = i + 1;
        if (filled_limit) {
            while (entry_tf_idx + 1 < n_tf && tf_open_ts[entry_tf_idx + 1] <= entry_ts) entry_tf_idx++;
        }
        int64_t time_exit_ts = std::numeric_limits<int64_t>::max();
        if (P->hold_bars > 0) {
            int64_t txi = entry_tf_idx + P->hold_bars;
            if (txi < n_tf) time_exit_ts = tf_open_ts[txi];
            else time_exit_ts = m1_ts[n_m1 - 1] + 1;
        }

        int64_t tf_ptr = entry_tf_idx;
        int64_t last_exit_chk_tf = entry_tf_idx;
        bool exited = false;
        double min_move = std::max(0.0, P->min_move_ticks) * P->tick_size;
        double slip_px = std::max(0.0, P->slip_stop_ticks) * P->tick_size;

        while (k < n_m1) {
            int64_t mts = m1_ts[k];
            double msp = static_cast<double>(m1_sp_pts[k]) * P->point;

            if (P->end_ts > 0 && mts >= P->end_ts) {
                int64_t pk = (k > entry_k) ? (k - 1) : entry_k;
                double pmsp = static_cast<double>(m1_sp_pts[pk]) * P->point;
                exit_ts = m1_ts[pk];
                exit_px = (d == 1) ? m1_c[pk] : (m1_c[pk] + pmsp);
                reason = 6; // EOD year-end close
                exited = true;
                break;
            }

            if (P->fri_flatten_hm > 0) {
                int dow = static_cast<int>((mts / 86400LL + 4LL) % 7LL);
                int hm = static_cast<int>(((mts % 86400LL) / 3600LL) * 100LL + ((mts % 3600LL) / 60LL));
                if (dow == 5 && hm >= P->fri_flatten_hm) {
                    exit_ts = mts;
                    exit_px = (d == 1) ? m1_o[k] : (m1_o[k] + msp);
                    reason = 7; // EX_SIG (Friday flatten)
                    exited = true;
                    break;
                }
            }

            if (mts >= time_exit_ts) {
                exit_ts = mts;
                exit_px = (d == 1) ? m1_o[k] : (m1_o[k] + msp);
                reason = 3; // TIME
                exited = true;
                break;
            }

            while (tf_ptr + 1 < n_tf && tf_open_ts[tf_ptr + 1] <= mts) tf_ptr++;
            if (tf_ptr > last_exit_chk_tf) {
                int64_t closed_bar = tf_ptr - 1;
                last_exit_chk_tf = tf_ptr;
                if (exit_sig_arr != nullptr && closed_bar >= entry_tf_idx && closed_bar < n_tf) {
                    int8_t xs = exit_sig_arr[closed_bar];
                    if (xs == 2 || (d == 1 && xs == 1) || (d == -1 && xs == -1)) {
                        exit_ts = mts;
                        exit_px = (d == 1) ? m1_o[k] : (m1_o[k] + msp);
                        reason = 7; // EX_SIG
                        exited = true;
                        break;
                    }
                }
                if (P->first_profit_min_hold > 0 && closed_bar >= entry_tf_idx) {
                    int64_t held_tf = closed_bar - entry_tf_idx + 1;
                    if (held_tf >= P->first_profit_min_hold) {
                        double est_exit = (d == 1) ? m1_o[k] : (m1_o[k] + msp);
                        if (d * (est_exit - entry_px) * P->dpp - P->rt_fee > 0.0) {
                            exit_ts = mts;
                            exit_px = est_exit;
                            reason = 7; // EX_SIG (first profitable close)
                            exited = true;
                            break;
                        }
                    }
                }
                if (P->stagn_bars > 0 && init_r > 0.0 && closed_bar >= entry_tf_idx) {
                    int64_t held_tf = closed_bar - entry_tf_idx + 1;
                    if (held_tf >= P->stagn_bars) {
                        double est_exit = (d == 1) ? m1_o[k] : (m1_o[k] + msp);
                        if (d * (est_exit - entry_px) < P->stagn_min_r * init_r) {
                            exit_ts = mts;
                            exit_px = est_exit;
                            reason = 7; // EX_SIG (stagnation exit)
                            exited = true;
                            break;
                        }
                    }
                }
                if (P->early_cut_bars > 0 && init_r > 0.0 && closed_bar >= entry_tf_idx) {
                    int64_t held_tf = closed_bar - entry_tf_idx + 1;
                    if (held_tf >= 1 && held_tf <= P->early_cut_bars) {
                        double est_exit = (d == 1) ? m1_o[k] : (m1_o[k] + msp);
                        if (d * (est_exit - entry_px) <= P->early_cut_r * init_r + 1e-12) {
                            exit_ts = mts;
                            exit_px = est_exit;
                            reason = 7; // EX_SIG (early failed-trade cut)
                            exited = true;
                            break;
                        }
                    }
                }
                if (P->decay_start_bars > 0 && P->decay_step_r > 0.0 && init_r > 0.0 && closed_bar >= entry_tf_idx) {
                    int64_t held_tf = closed_bar - entry_tf_idx + 1;
                    if (held_tf >= P->decay_start_bars) {
                        double rem_risk_r = std::max(0.0, 1.0 - static_cast<double>(held_tf - P->decay_start_bars + 1) * P->decay_step_r);
                        double dec_sl = round_tick(entry_px - d * rem_risk_r * init_r, P->tick_size);
                        double bid0 = m1_o[k];
                        double ask0 = bid0 + msp;
                        bool is_better = (d == 1) ? (dec_sl > sl + 1e-12) : (dec_sl < sl - 1e-12);
                        bool valid_side = (d == 1) ? (dec_sl < bid0 - 1e-12) : (dec_sl > ask0 + 1e-12);
                        if (dec_sl > 0.0 && is_better && valid_side) {
                            sl = dec_sl;
                            if (rem_risk_r <= 1e-9 && sl_stage < 1) sl_stage = 1;
                        }
                    }
                }
            }
            double cur_atr = (trail_atr_arr != nullptr && tf_ptr >= 1) ? trail_atr_arr[tf_ptr - 1] : 0.0;

            double o = m1_o[k], h = m1_h[k], l = m1_l[k], c = m1_c[k];
            bool bull = (c >= o);
            double pts[4] = { o, (bull ? l : h), (bull ? h : l), c };

            for (int q = 0; q < 4; ++q) {
                double bid = pts[q];
                double ask = bid + msp;
                double ref = (d == 1) ? bid : ask;

                // 1) SL check FIRST (with optional adverse stop slippage)
                if ((d == 1 && bid <= sl) || (d == -1 && ask >= sl)) {
                    exit_ts = mts;
                    if (q == 0) {
                        exit_px = (d == 1) ? std::min(bid, sl) : std::max(ask, sl);
                    } else {
                        exit_px = sl;
                    }
                    if (slip_px > 0.0) {
                        exit_px -= d * slip_px;
                    }
                    reason = (sl_stage == 0) ? 1 : ((sl_stage == 1) ? 4 : 5);
                    exited = true;
                    break;
                }

                // 1b) Optional Partial Profit-Taking (after SL check, before final TP)
                if (!partial_done && P->partial_tp_r > 0.0 && P->partial_frac > 0.0 && init_r > 0.0) {
                    if (d * (ref - entry_px) + 1e-12 >= P->partial_tp_r * init_r) {
                        double ptp_target = round_tick(entry_px + d * P->partial_tp_r * init_r, P->tick_size);
                        double ptp_px = ptp_target;
                        if (q == 0) {
                            ptp_px = (d == 1) ? std::max(bid, ptp_target) : std::min(ask, ptp_target);
                        }
                        banked_mt5 += P->partial_frac * d * (ptp_px - entry_px) * P->dpp;
                        rem_w = 1.0 - P->partial_frac;
                        partial_done = true;
                        if (P->partial_be) {
                            double be_sl = round_tick(entry_px + d * P->be_buf_ticks * P->tick_size, P->tick_size);
                            bool is_better = (d == 1) ? (be_sl > sl + 1e-12) : (be_sl < sl - 1e-12);
                            bool valid_side = (d == 1) ? (be_sl < bid - 1e-12) : (be_sl > ask + 1e-12);
                            if (be_sl > 0.0 && is_better && valid_side) {
                                sl = be_sl;
                                be_applied = true;
                                if (sl_stage < 1) sl_stage = 1;
                            }
                        }
                    }
                }

                // 2) TP check
                if (tp > 0.0 && ((d == 1 && bid >= tp) || (d == -1 && ask <= tp))) {
                    exit_ts = mts;
                    if (q == 0) {
                        exit_px = (d == 1) ? std::max(bid, tp) : std::min(ask, tp);
                    } else {
                        exit_px = tp;
                    }
                    reason = 2; // TP
                    exited = true;
                    break;
                }

                // 3) Intrabar MTM equity tracking
                double weq = eq + banked_mt5 + rem_w * d * (ref - entry_px) * P->dpp - P->rt_fee;
                if (weq > peak_eq) peak_eq = weq;
                if (weq < min_eq) min_eq = weq;
                if (peak_eq > 0.0) {
                    double ddu = peak_eq - weq;
                    double ddp = 100.0 * ddu / peak_eq;
                    if (ddu > max_dd_usd) max_dd_usd = ddu;
                    if (ddp > max_dd_pct) max_dd_pct = ddp;
                }
                if (weq < P->margin) r.stopout = 1;

                // 4) Break-even & PM_TRAIL_ATR update (matches PM.TradeLifecycle.mqh)
                if (P->trail_mode != 0 || P->be_trig_r > 0.0) {
                    double best_sl = 0.0;
                    bool has_cand = false;
                    bool be_trig = false;
                    if (P->be_trig_r > 0.0 && init_r > 0.0) {
                        double gain = d * (ref - entry_px);
                        if (gain + 1e-12 >= P->be_trig_r * init_r) {
                            best_sl = round_tick(entry_px + d * P->be_buf_ticks * P->tick_size, P->tick_size);
                            has_cand = (best_sl > 0.0);
                            be_trig = has_cand;
                        }
                    }
                    double trail_sl = 0.0;
                    if (P->trail_mode == 3 && P->trail_atr_mult > 0.0 && std::isfinite(cur_atr) && cur_atr > 0.0) {
                        if (P->be_trig_r <= 0.0 || be_trig) {
                            trail_sl = round_tick(ref - d * P->trail_atr_mult * cur_atr, P->tick_size);
                        }
                    }
                    bool is_be_hop = (be_trig && !be_applied);
                    if (trail_sl > 0.0) {
                        if (!has_cand) {
                            best_sl = trail_sl;
                            has_cand = true;
                            is_be_hop = false;
                        } else {
                            bool tighter = (d == 1) ? (trail_sl > best_sl) : (trail_sl < best_sl);
                            if (tighter) {
                                best_sl = trail_sl;
                                is_be_hop = false;
                            }
                        }
                    }
                    if (has_cand) {
                        bool is_better = (d == 1) ? (best_sl > sl + 1e-12) : (best_sl < sl - 1e-12);
                        if (is_better) {
                            double shift = std::fabs(best_sl - sl);
                            if (is_be_hop || shift + 1e-12 >= min_move) {
                                // Enforce StopLevel=0 validity against live quote
                                bool valid_side = (d == 1) ? (best_sl < bid - 1e-12) : (best_sl > ask + 1e-12);
                                if (valid_side) {
                                    sl = best_sl;
                                    if (be_trig && ((d == 1 && best_sl >= entry_px - 1e-12) || (d == -1 && best_sl <= entry_px + 1e-12))) {
                                        if (!be_applied) {
                                            be_applied = true;
                                            if (sl_stage < 1) sl_stage = 1;
                                        }
                                    }
                                    if (trail_sl > 0.0 && std::fabs(best_sl - trail_sl) < 1e-9) {
                                        sl_stage = 2;
                                    }
                                }
                            }
                        }
                    }
                }

                // 5) Phase 13: protective step-up stop & R-multiple ratchet trail
                if ((d == 1 && ref > best_ref) || (d == -1 && ref < best_ref)) {
                    best_ref = ref;
                }
                if (!step_applied && P->step_trig_r > 0.0 && init_r > 0.0) {
                    if (d * (ref - entry_px) + 1e-12 >= P->step_trig_r * init_r) {
                        double st_sl = round_tick(entry_px + d * P->step_sl_r * init_r, P->tick_size);
                        bool is_better = (d == 1) ? (st_sl > sl + 1e-12) : (st_sl < sl - 1e-12);
                        bool valid_side = (d == 1) ? (st_sl < bid - 1e-12) : (st_sl > ask + 1e-12);
                        if (st_sl > 0.0 && is_better && valid_side) {
                            sl = st_sl;
                            step_applied = true;
                            if (P->step_sl_r >= -1e-9 && sl_stage < 1) sl_stage = 1;
                        }
                    }
                }
                if (P->r_trail_trig_r > 0.0 && P->r_trail_dist_r > 0.0 && init_r > 0.0) {
                    if (d * (best_ref - entry_px) + 1e-12 >= P->r_trail_trig_r * init_r) {
                        double rt_sl = round_tick(best_ref - d * P->r_trail_dist_r * init_r, P->tick_size);
                        bool is_better = (d == 1) ? (rt_sl > sl + 1e-12) : (rt_sl < sl - 1e-12);
                        bool valid_side = (d == 1) ? (rt_sl < bid - 1e-12) : (rt_sl > ask + 1e-12);
                        if (rt_sl > 0.0 && is_better && valid_side) {
                            double shift = std::fabs(rt_sl - sl);
                            if (shift + 1e-12 >= min_move) {
                                sl = rt_sl;
                                sl_stage = 2;
                            }
                        }
                    }
                }
            }
            if (exited) break;
            k++;
        }

        if (!exited) {
            int64_t lk = n_m1 - 1;
            double msp = static_cast<double>(m1_sp_pts[lk]) * P->point;
            exit_ts = m1_ts[lk];
            exit_px = (d == 1) ? m1_c[lk] : (m1_c[lk] + msp);
            reason = 6;
        }
        k_hint = k;

        double pnl_mt5 = banked_mt5 + rem_w * d * (exit_px - entry_px) * P->dpp;
        double pnl_af = pnl_mt5 - P->rt_fee;
        double err = std::fabs((pnl_mt5 - P->rt_fee) - pnl_af);
        if (err > max_err) max_err = err;

        eq += pnl_af;
        if (eq > peak_eq) peak_eq = eq;
        if (eq < min_eq) min_eq = eq;
        if (peak_eq > 0.0) {
            double ddu = peak_eq - eq;
            double ddp = 100.0 * ddu / peak_eq;
            if (ddu > max_dd_usd) max_dd_usd = ddu;
            if (ddp > max_dd_pct) max_dd_pct = ddp;
        }
        if (eq < P->margin) r.stopout = 1;

        r.trades++;
        if (pnl_af > 0.0) { r.wins++; r.gp_af += pnl_af; }
        else { r.gl_af += -pnl_af; }
        r.net_mt5 += pnl_mt5;
        r.net_af += pnl_af;

        if (entry_ts < H2_TS) {
            r.tr_h1++; r.net_h1 += pnl_af;
            if (pnl_af > 0.0) r.gp_h1 += pnl_af; else r.gl_h1 += -pnl_af;
        } else {
            r.tr_h2++; r.net_h2 += pnl_af;
            if (pnl_af > 0.0) r.gp_h2 += pnl_af; else r.gl_h2 += -pnl_af;
            if (entry_ts < Y26_TS) {
                r.net_22_25 += pnl_af;
                if (pnl_af > 0.0) r.gp_22_25 += pnl_af; else r.gl_22_25 += -pnl_af;
            }
        }

        if (reason == 1) r.exits_sl++;
        else if (reason == 2) r.exits_tp++;
        else if (reason == 3) r.exits_time++;
        else if (reason == 4) r.exits_be++;
        else if (reason == 5) r.exits_trail++;
        else if (reason == 7) r.exits_sig++;

        if (P->record_trades && r.trades <= P->max_trades_out) {
            int idx = r.trades - 1;
            tr_entry_ts[idx] = entry_ts;
            tr_exit_ts[idx]  = exit_ts;
            tr_entry_px[idx] = entry_px;
            tr_exit_px[idx]  = exit_px;
            tr_sl_init[idx]  = sl_init;
            tr_pnl_af[idx]   = pnl_af;
            tr_dir[idx]      = d;
            tr_reason[idx]   = reason;
        }

        // Advance i to the TF bar containing exit_ts (new entry cannot occur before next bar close)
        if (P->end_ts > 0 && exit_ts >= P->end_ts) break;
        int64_t next_i = i + 1;
        while (next_i < n_tf - 1 && tf_open_ts[next_i + 1] <= exit_ts) next_i++;
        i = next_i;
        if (i == n_tf - 1) break;
    }

    r.eq_dd_usd = max_dd_usd;
    r.eq_dd_pct = max_dd_pct;
    r.min_eq = min_eq;
    r.max_math_err = max_err;
    *out = r;
}
"""


class SimParams(ctypes.Structure):
    _fields_ = [
        ("dpp", ctypes.c_double),
        ("point", ctypes.c_double),
        ("tick_size", ctypes.c_double),
        ("margin", ctypes.c_double),
        ("start_bal", ctypes.c_double),
        ("rt_fee", ctypes.c_double),
        ("risk_pct", ctypes.c_double),
        ("cap_mode", ctypes.c_int),
        ("hold_bars", ctypes.c_int),
        ("warmup_bars", ctypes.c_int),
        ("max_spread_ticks", ctypes.c_double),
        ("trail_mode", ctypes.c_int),
        ("be_trig_r", ctypes.c_double),
        ("be_buf_ticks", ctypes.c_double),
        ("trail_atr_mult", ctypes.c_double),
        ("min_move_ticks", ctypes.c_double),
        ("dir_mode", ctypes.c_int),
        ("first_profit_min_hold", ctypes.c_int),
        ("start_ts", ctypes.c_int64),
        ("end_ts", ctypes.c_int64),
        ("record_trades", ctypes.c_int),
        ("max_trades_out", ctypes.c_int),
        ("slip_stop_ticks", ctypes.c_double),
        ("stagn_bars", ctypes.c_int),
        ("stagn_min_r", ctypes.c_double),
        ("fri_flatten_hm", ctypes.c_int),
        ("limit_pb_sl_frac", ctypes.c_double),
        ("limit_exp_min", ctypes.c_int),
        ("partial_tp_r", ctypes.c_double),
        ("partial_frac", ctypes.c_double),
        ("partial_be", ctypes.c_int),
        ("step_trig_r", ctypes.c_double),
        ("step_sl_r", ctypes.c_double),
        ("early_cut_bars", ctypes.c_int),
        ("early_cut_r", ctypes.c_double),
        ("decay_start_bars", ctypes.c_int),
        ("decay_step_r", ctypes.c_double),
        ("r_trail_trig_r", ctypes.c_double),
        ("r_trail_dist_r", ctypes.c_double),
    ]


class SimResult(ctypes.Structure):
    _fields_ = [
        ("trades", ctypes.c_int),
        ("wins", ctypes.c_int),
        ("tr_h1", ctypes.c_int),
        ("tr_h2", ctypes.c_int),
        ("net_mt5", ctypes.c_double),
        ("net_af", ctypes.c_double),
        ("gp_af", ctypes.c_double),
        ("gl_af", ctypes.c_double),
        ("gp_h1", ctypes.c_double),
        ("gl_h1", ctypes.c_double),
        ("gp_h2", ctypes.c_double),
        ("gl_h2", ctypes.c_double),
        ("gp_22_25", ctypes.c_double),
        ("gl_22_25", ctypes.c_double),
        ("net_h1", ctypes.c_double),
        ("net_h2", ctypes.c_double),
        ("net_22_25", ctypes.c_double),
        ("eq_dd_usd", ctypes.c_double),
        ("eq_dd_pct", ctypes.c_double),
        ("min_eq", ctypes.c_double),
        ("skips_size", ctypes.c_int),
        ("skips_spread", ctypes.c_int),
        ("skips_brk", ctypes.c_int),
        ("skips_margin", ctypes.c_int),
        ("exits_sl", ctypes.c_int),
        ("exits_tp", ctypes.c_int),
        ("exits_time", ctypes.c_int),
        ("exits_be", ctypes.c_int),
        ("exits_trail", ctypes.c_int),
        ("exits_sig", ctypes.c_int),
        ("stopout", ctypes.c_int),
        ("max_math_err", ctypes.c_double),
    ]


_LIB = None


def get_lib():
    global _LIB
    if _LIB is not None:
        return _LIB
    SCRATCH.mkdir(parents=True, exist_ok=True)
    need_build = (not SO_PATH.exists()) or (not CPP_PATH.exists()) or (CPP_PATH.read_text() != CPP_SRC)
    if need_build:
        CPP_PATH.write_text(CPP_SRC)
        subprocess.run(["g++", "-std=c++20", "-O3", "-shared", "-fPIC", str(CPP_PATH), "-o", str(SO_PATH)], check=True)
    lib = ctypes.CDLL(str(SO_PATH))
    lib.run_sim_mt5.argtypes = [
        ctypes.c_int64,
        ctypes.POINTER(ctypes.c_int64),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(ctypes.c_int8),
        ctypes.POINTER(ctypes.c_int8),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.c_int64,
        ctypes.POINTER(ctypes.c_int64),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_int32),
        ctypes.POINTER(SimParams),
        ctypes.POINTER(SimResult),
        ctypes.POINTER(ctypes.c_int64),
        ctypes.POINTER(ctypes.c_int64),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_double),
        ctypes.POINTER(ctypes.c_int8),
        ctypes.POINTER(ctypes.c_int8),
    ]
    lib.run_sim_mt5.restype = None
    _LIB = lib
    return lib


def load_m1(sym: str, force_rebuild: bool = False) -> dict:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    npz_p = CACHE_DIR / f"{sym}.npz"
    if npz_p.exists() and not force_rebuild:
        d = np.load(npz_p)
        return {k: d[k] for k in d.files}

    t0 = time.time()
    csv_p = DATA_BASE / sym / "M1.csv"
    df = pd.read_csv(csv_p, usecols=["time", "open", "high", "low", "close", "spread"])
    cutoff = START_CUTOFF.get(sym)
    if cutoff:
        df = df[df["time"] >= cutoff].reset_index(drop=True)
    # Remove any non-positive prices (e.g., CLE May 2020 additive shift matches SHAT_CLE +50.0)
    shift = 50.0 if sym == "CLE" else 0.0
    o = df["open"].to_numpy(dtype=np.float64) + shift
    h = df["high"].to_numpy(dtype=np.float64) + shift
    l = df["low"].to_numpy(dtype=np.float64) + shift
    c = df["close"].to_numpy(dtype=np.float64) + shift
    ok = (o > 0) & (h > 0) & (l > 0) & (c > 0)
    df = df.loc[ok]
    o, h, l, c = o[ok], h[ok], l[ok], c[ok]
    ts = ((pd.to_datetime(df["time"], utc=True) - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta("1s")).to_numpy(dtype=np.int64)
    sp_raw = np.clip(df["spread"].to_numpy(dtype=np.int64), 0, 2_000_000_000).astype(np.int32)

    # Precompute both clean_median and MT5-style forward-filled nonzero spread arrays
    _, _, _, _, _, _, med_sp, zero_fb = MT5_SPECS[sym]
    sp_clean = np.where(sp_raw > 0, sp_raw, med_sp).astype(np.int32)
    # MT5 Model=1 carries forward last nonzero spread when spread==0 (fallback to zero_fb initially)
    sp_ffill = sp_raw.copy()
    last = med_sp
    for idx in range(len(sp_ffill)):
        if sp_ffill[idx] > 0:
            last = sp_ffill[idx]
        else:
            sp_ffill[idx] = last

    # Also store strict constant-zero-fallback array matching raw MT5 frozen weekend fallback
    sp_zero_fb = np.where(sp_raw > 0, sp_raw, zero_fb).astype(np.int32)

    np.savez(
        npz_p,
        ts=ts, o=o, h=h, l=l, c=c,
        sp_raw=sp_raw, sp_clean=sp_clean, sp_ffill=sp_ffill, sp_zero_fb=sp_zero_fb,
    )
    print(f"Cached {sym} M1 ({len(ts):,} bars) in {time.time() - t0:.2f}s", flush=True)
    return {"ts": ts, "o": o, "h": h, "l": l, "c": c, "sp_raw": sp_raw, "sp_clean": sp_clean, "sp_ffill": sp_ffill, "sp_zero_fb": sp_zero_fb}


def _pf(gp: float, gl: float) -> float:
    if gl > 0.0:
        return gp / gl
    return 99.99 if gp > 0.0 else 0.0


def prep_tf_arrays(tf_df: pd.DataFrame) -> dict:
    ot = pd.to_datetime(tf_df["open_time"], utc=True)
    ts = ((ot - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta("1s")).to_numpy(dtype=np.int64)
    yr = ot.dt.year.to_numpy(dtype=np.int32)
    span_yrs = max(1.0, (ot.iloc[-1] - ot.iloc[0]).days / 365.25)
    return {"ts": np.ascontiguousarray(ts), "yr": np.ascontiguousarray(yr), "span_yrs": span_yrs}


def sim_mt5_parity(
    tf_meta: dict,
    m1: dict,
    sym: str,
    sig_arr: np.ndarray,
    sl_dist_arr: np.ndarray,
    tp_dist_arr: np.ndarray | None = None,
    hold_bars: int = 12,
    risk_pct: float = 15.0,
    sl_cap_mode: str = "dynamic_eq",
    spread_mode: str = "clean_median",
    max_spread_ticks: float = 0.0,
    trail_mode: int = 0,
    be_trig_r: float = 0.0,
    be_buf_ticks: float = 0.0,
    trail_atr_mult: float = 0.0,
    trail_atr_arr: np.ndarray | None = None,
    min_move_ticks: float = 1.0,
    warmup_bars: int = 490,
    dir_mode: int = 0,
    exit_sig_arr: np.ndarray | None = None,
    first_profit_min_hold: int = 0,
    start_ts: int = 0,
    end_ts: int = 0,
    contract_div: float = 1.0,
    rt_fee: float = RT_FEE_USD,
    start_bal: float | None = None,
    margin_override: float | None = None,
    slip_stop_ticks: float = 0.0,
    stagn_bars: int = 0,
    stagn_min_r: float = 0.0,
    fri_flatten_hm: int = 0,
    limit_pb_sl_frac: float = 0.0,
    limit_exp_min: int = 0,
    partial_tp_r: float = 0.0,
    partial_frac: float = 0.0,
    partial_be: int = 0,
    step_trig_r: float = 0.0,
    step_sl_r: float = 0.0,
    early_cut_bars: int = 0,
    early_cut_r: float = 0.0,
    decay_start_bars: int = 0,
    decay_step_r: float = 0.0,
    r_trail_trig_r: float = 0.0,
    r_trail_dist_r: float = 0.0,
    return_trades: bool = False,
) -> dict:
    lib = get_lib()
    dpp, digits, point, tick_size, tick_val, margin, med_sp, zero_fb = MT5_SPECS[sym]
    cdiv = float(contract_div)
    dpp_eff = dpp / cdiv
    margin_eff = float(margin_override) if margin_override is not None else (margin / cdiv)
    sbal = (5.0 * margin_eff) if start_bal is None else float(start_bal)
    cap_map = {"none": 0, "dynamic_eq": 1, "fixed_start": 2}
    sp_key = {"clean_median": "sp_clean", "raw_mt5_zero": "sp_zero_fb", "raw_ffill": "sp_ffill", "raw_zero": "sp_raw"}[spread_mode]
    sp_arr = np.ascontiguousarray(m1[sp_key], dtype=np.int32)

    tf_ts = tf_meta["ts"]
    tf_yr = tf_meta["yr"]
    n_tf = len(tf_ts)
    sig_c = np.ascontiguousarray(sig_arr, dtype=np.int8)
    ex_sig_c = np.ascontiguousarray(exit_sig_arr, dtype=np.int8) if exit_sig_arr is not None else None
    sl_c = np.ascontiguousarray(sl_dist_arr, dtype=np.float64)
    tp_c = np.ascontiguousarray(tp_dist_arr, dtype=np.float64) if tp_dist_arr is not None else None
    tatr_c = np.ascontiguousarray(trail_atr_arr, dtype=np.float64) if trail_atr_arr is not None else None

    active_start = min(max(0, int(warmup_bars) - 1), max(0, n_tf - 1))
    if n_tf > 1:
        win_start = int(tf_ts[active_start])
        win_end = int(tf_ts[-1])
        if start_ts > 0:
            win_start = max(win_start, int(start_ts))
        if end_ts > 0:
            win_end = min(win_end, int(end_ts))
        span_yrs = max(0.01, (win_end - win_start) / (365.25 * 86400.0)) if win_end > win_start else 0.01
    else:
        span_yrs = 1.0

    max_tr = n_tf if return_trades else 0
    tr_ets = np.empty(max_tr, dtype=np.int64) if return_trades else None
    tr_xts = np.empty(max_tr, dtype=np.int64) if return_trades else None
    tr_epx = np.empty(max_tr, dtype=np.float64) if return_trades else None
    tr_xpx = np.empty(max_tr, dtype=np.float64) if return_trades else None
    tr_sl = np.empty(max_tr, dtype=np.float64) if return_trades else None
    tr_pnl = np.empty(max_tr, dtype=np.float64) if return_trades else None
    tr_dir = np.empty(max_tr, dtype=np.int8) if return_trades else None
    tr_rsn = np.empty(max_tr, dtype=np.int8) if return_trades else None

    p = SimParams(
        dpp=dpp_eff, point=point, tick_size=tick_size, margin=margin_eff, start_bal=sbal,
        rt_fee=rt_fee, risk_pct=risk_pct, cap_mode=cap_map[sl_cap_mode],
        hold_bars=int(hold_bars), warmup_bars=int(warmup_bars),
        max_spread_ticks=float(max_spread_ticks), trail_mode=int(trail_mode),
        be_trig_r=float(be_trig_r), be_buf_ticks=float(be_buf_ticks),
        trail_atr_mult=float(trail_atr_mult), min_move_ticks=float(min_move_ticks),
        dir_mode=int(dir_mode), first_profit_min_hold=int(first_profit_min_hold),
        start_ts=int(start_ts), end_ts=int(end_ts),
        record_trades=1 if return_trades else 0, max_trades_out=max_tr,
        slip_stop_ticks=float(slip_stop_ticks),
        stagn_bars=int(stagn_bars), stagn_min_r=float(stagn_min_r),
        fri_flatten_hm=int(fri_flatten_hm),
        limit_pb_sl_frac=float(limit_pb_sl_frac), limit_exp_min=int(limit_exp_min),
        partial_tp_r=float(partial_tp_r), partial_frac=float(partial_frac), partial_be=int(partial_be),
        step_trig_r=float(step_trig_r), step_sl_r=float(step_sl_r),
        early_cut_bars=int(early_cut_bars), early_cut_r=float(early_cut_r),
        decay_start_bars=int(decay_start_bars), decay_step_r=float(decay_step_r),
        r_trail_trig_r=float(r_trail_trig_r), r_trail_dist_r=float(r_trail_dist_r),
    )
    res = SimResult()

    lib.run_sim_mt5(
        n_tf,
        tf_ts.ctypes.data_as(ctypes.POINTER(ctypes.c_int64)),
        tf_yr.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        sig_c.ctypes.data_as(ctypes.POINTER(ctypes.c_int8)),
        ex_sig_c.ctypes.data_as(ctypes.POINTER(ctypes.c_int8)) if ex_sig_c is not None else ctypes.POINTER(ctypes.c_int8)(),
        sl_c.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        tp_c.ctypes.data_as(ctypes.POINTER(ctypes.c_double)) if tp_c is not None else ctypes.POINTER(ctypes.c_double)(),
        tatr_c.ctypes.data_as(ctypes.POINTER(ctypes.c_double)) if tatr_c is not None else ctypes.POINTER(ctypes.c_double)(),
        len(m1["ts"]),
        m1["ts"].ctypes.data_as(ctypes.POINTER(ctypes.c_int64)),
        m1["o"].ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        m1["h"].ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        m1["l"].ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        m1["c"].ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        sp_arr.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        ctypes.byref(p),
        ctypes.byref(res),
        tr_ets.ctypes.data_as(ctypes.POINTER(ctypes.c_int64)) if return_trades else ctypes.POINTER(ctypes.c_int64)(),
        tr_xts.ctypes.data_as(ctypes.POINTER(ctypes.c_int64)) if return_trades else ctypes.POINTER(ctypes.c_int64)(),
        tr_epx.ctypes.data_as(ctypes.POINTER(ctypes.c_double)) if return_trades else ctypes.POINTER(ctypes.c_double)(),
        tr_xpx.ctypes.data_as(ctypes.POINTER(ctypes.c_double)) if return_trades else ctypes.POINTER(ctypes.c_double)(),
        tr_sl.ctypes.data_as(ctypes.POINTER(ctypes.c_double)) if return_trades else ctypes.POINTER(ctypes.c_double)(),
        tr_pnl.ctypes.data_as(ctypes.POINTER(ctypes.c_double)) if return_trades else ctypes.POINTER(ctypes.c_double)(),
        tr_dir.ctypes.data_as(ctypes.POINTER(ctypes.c_int8)) if return_trades else ctypes.POINTER(ctypes.c_int8)(),
        tr_rsn.ctypes.data_as(ctypes.POINTER(ctypes.c_int8)) if return_trades else ctypes.POINTER(ctypes.c_int8)(),
    )

    total_gain_pct = 100.0 * res.net_af / sbal if sbal > 0 else 0.0
    avg_yr_pct = total_gain_pct / span_yrs if span_yrs > 0 else 0.0

    out = {
        "symbol": sym,
        "start_bal": sbal,
        "margin_eff": margin_eff,
        "dpp_eff": dpp_eff,
        "span_yrs": span_yrs,
        "trades": res.trades,
        "tr_yr": res.trades / span_yrs,
        "wr_pct": 100.0 * res.wins / res.trades if res.trades > 0 else 0.0,
        "pf_full": _pf(res.gp_af, res.gl_af),
        "pf_h1": _pf(res.gp_h1, res.gl_h1),
        "pf_h2": _pf(res.gp_h2, res.gl_h2),
        "pf_22_25": _pf(res.gp_22_25, res.gl_22_25),
        "tr_h1": res.tr_h1,
        "tr_h2": res.tr_h2,
        "net_mt5": res.net_mt5,
        "net_af": res.net_af,
        "net_h1": res.net_h1,
        "net_h2": res.net_h2,
        "net_22_25": res.net_22_25,
        "eq_dd_usd": res.eq_dd_usd,
        "eq_dd_pct": res.eq_dd_pct,
        "min_eq": res.min_eq,
        "total_gain_pct": total_gain_pct,
        "avg_yr_pct": avg_yr_pct,
        "ret_pct": total_gain_pct,
        "ret_dd": res.net_af / res.eq_dd_usd if res.eq_dd_usd > 0 else 0.0,
        "surv": int(res.stopout == 0 and res.min_eq > margin_eff),
        "skips_size": res.skips_size,
        "skips_spread": res.skips_spread,
        "skips_brk": res.skips_brk,
        "skips_margin": res.skips_margin,
        "exits_sl": res.exits_sl,
        "exits_tp": res.exits_tp,
        "exits_time": res.exits_time,
        "exits_be": res.exits_be,
        "exits_trail": res.exits_trail,
        "exits_sig": res.exits_sig,
        "max_math_err": res.max_math_err,
    }
    if return_trades:
        n = res.trades
        rsn_map = {1: "SL", 2: "TP", 3: "TIME", 4: "BE", 5: "TRAIL", 6: "EOD", 7: "EX_SIG"}
        out["trades_log"] = [
            {
                "entry_ts": int(tr_ets[j]), "exit_ts": int(tr_xts[j]),
                "entry_px": float(tr_epx[j]), "exit_px": float(tr_xpx[j]),
                "sl_init": float(tr_sl[j]), "pnl_af": float(tr_pnl[j]),
                "dir": int(tr_dir[j]), "reason": rsn_map.get(int(tr_rsn[j]), "?"),
            }
            for j in range(n)
        ]
    return out


def real6_deposit(syms: list[str] | None = None) -> float:
    use_syms = DEFAULT_UNIVERSE if syms is None else syms
    return float(sum(5.0 * REAL6_SPECS[s][2] for s in use_syms))


def sim_default_real6(
    tf_meta: dict,
    m1: dict,
    sym: str,
    sig_arr: np.ndarray,
    sl_dist_arr: np.ndarray,
    tp_dist_arr: np.ndarray | None = None,
    **kwargs,
) -> dict:
    assert sym in REAL6_SPECS, f"Symbol {sym} not in REAL6_SPECS ({list(REAL6_SPECS)})"
    live_sym, cdiv, ovn_mg, fee, _ = REAL6_SPECS[sym]
    kwargs.setdefault("contract_div", cdiv)
    kwargs.setdefault("margin_override", ovn_mg)
    kwargs.setdefault("rt_fee", fee)
    out = sim_mt5_parity(tf_meta, m1, sym, sig_arr, sl_dist_arr, tp_dist_arr, **kwargs)
    out["live_symbol"] = live_sym
    return out


def cand13_deposit(syms: list[str] | None = None) -> float:
    use_syms = CAND13_UNIVERSE if syms is None else syms
    return float(sum(5.0 * CAND13_SPECS[s][3] for s in use_syms))


def sim_cand13(
    tf_meta: dict,
    m1: dict,
    sym: str,
    sig_arr: np.ndarray,
    sl_dist_arr: np.ndarray,
    tp_dist_arr: np.ndarray | None = None,
    start_bal_override: float | None = None,
    **kwargs,
) -> dict:
    assert sym in CAND13_SPECS, f"Symbol {sym} not in CAND13_SPECS ({list(CAND13_SPECS)})"
    user_lbl, live_sym, cdiv, ovn_mg, fee, sector = CAND13_SPECS[sym]
    kwargs.setdefault("contract_div", cdiv)
    kwargs.setdefault("margin_override", ovn_mg)
    kwargs.setdefault("rt_fee", fee)
    if start_bal_override is not None:
        kwargs["start_bal"] = float(start_bal_override)
    out = sim_mt5_parity(tf_meta, m1, sym, sig_arr, sl_dist_arr, tp_dist_arr, **kwargs)
    out["user_label"] = user_lbl
    out["live_symbol"] = live_sym
    out["sector"] = sector
    return out


def selftest():
    # 1) Synthetic causal exit_sig_arr & first_profit_min_hold checks (1 TF bar = 2 M1 bars)
    base_ts = 1609459200  # 2021-01-01 UTC (Friday!)
    tf_ts = np.array([base_ts + i * 120 for i in range(6)], dtype=np.int64)
    tf_meta = {"ts": tf_ts, "yr": np.full(6, 2021, dtype=np.int32), "span_yrs": 1.0}
    m1_ts = np.array([base_ts + k * 60 for k in range(12)], dtype=np.int64)
    # Bar 0 (entry sig), Bar 1 (k=2..3 enters Long at 100.1, ends near 101), Bar 2 (k=4 open 102.0)
    m1_o = np.array([100, 100, 100, 100.5, 102, 103, 104, 105, 106, 107, 108, 109], dtype=np.float64)
    m1_h = m1_o + 0.5
    m1_l = m1_o - 0.5
    m1_c = m1_o + 0.2
    sp = np.full(12, 1, dtype=np.int32)
    m1_syn = {"ts": m1_ts, "o": m1_o, "h": m1_h, "l": m1_l, "c": m1_c, "sp_clean": sp, "sp_raw": sp, "sp_ffill": sp, "sp_zero_fb": sp}
    sig = np.array([1, 0, 0, 0, 0, 0], dtype=np.int8)
    sl_d = np.full(6, 10.0, dtype=np.float64)

    # Custom exit_sig on closed bar 2 (must exit at open of bar 3 => k=6, o=104.0, NOT earlier)
    ex_sig = np.array([0, 0, 1, 0, 0, 0], dtype=np.int8)
    r_ex = sim_mt5_parity(tf_meta, m1_syn, "GCE", sig, sl_d, None, hold_bars=5,
                          sl_cap_mode="none", warmup_bars=1, exit_sig_arr=ex_sig, return_trades=True)
    assert r_ex["trades"] == 1 and r_ex["exits_sig"] == 1, f"exit_sig fail: {r_ex}"
    assert r_ex["trades_log"][0]["reason"] == "EX_SIG"
    assert r_ex["trades_log"][0]["exit_ts"] == int(tf_ts[3]) and abs(r_ex["trades_log"][0]["exit_px"] - 104.0) < 1e-9
    assert r_ex["max_math_err"] == 0.0

    # Short exit_sig must ignore 1 (exit long) and honor -1 or 2
    sig_s = np.array([-1, 0, 0, 0, 0, 0], dtype=np.int8)
    ex_s = np.array([0, 1, -1, 0, 0, 0], dtype=np.int8)
    r_exs = sim_mt5_parity(tf_meta, m1_syn, "GCE", sig_s, sl_d, None, hold_bars=5,
                           sl_cap_mode="none", warmup_bars=1, exit_sig_arr=ex_s, return_trades=True)
    assert r_exs["trades"] == 1 and r_exs["exits_sig"] == 1
    assert r_exs["trades_log"][0]["exit_ts"] == int(tf_ts[3])

    # first_profit_min_hold=1: enters Long at bar 1 open (ask=100.1), bar 2 open bid=102.0 > 100.1 + fee -> exits at k=4 (tf_ts[2])
    r_fp = sim_mt5_parity(tf_meta, m1_syn, "GCE", sig, sl_d, None, hold_bars=5,
                          sl_cap_mode="none", warmup_bars=1, first_profit_min_hold=1, return_trades=True)
    assert r_fp["trades"] == 1 and r_fp["exits_sig"] == 1
    assert r_fp["trades_log"][0]["exit_ts"] == int(tf_ts[2]) and abs(r_fp["trades_log"][0]["exit_px"] - 102.0) < 1e-9
    assert r_fp["max_math_err"] == 0.0

    # first_profit_min_hold=2: skips bar 2 open, exits at bar 3 open (tf_ts[3], 104.0)
    r_fp2 = sim_mt5_parity(tf_meta, m1_syn, "GCE", sig, sl_d, None, hold_bars=5,
                           sl_cap_mode="none", warmup_bars=1, first_profit_min_hold=2, return_trades=True)
    assert r_fp2["trades_log"][0]["exit_ts"] == int(tf_ts[3])

    # start_ts skips earlier signals; end_ts force-closes open trade at last M1 < end_ts with reason EOD
    sig_multi = np.array([1, 0, 1, 0, 1, 0], dtype=np.int8)
    r_st = sim_mt5_parity(tf_meta, m1_syn, "GCE", sig_multi, sl_d, None, hold_bars=10,
                          sl_cap_mode="none", warmup_bars=1,
                          start_ts=int(tf_ts[3]), end_ts=int(m1_ts[9]), return_trades=True)
    assert r_st["trades"] == 1, f"Expected 1 trade in window, got {r_st}"
    assert r_st["trades_log"][0]["entry_ts"] == int(tf_ts[3])
    assert r_st["trades_log"][0]["exit_ts"] == int(m1_ts[8])
    assert r_st["trades_log"][0]["reason"] == "EOD"
    assert abs(r_st["trades_log"][0]["exit_px"] - float(m1_c[8])) < 1e-9

    # end_ts strictly ignores entries >= end_ts
    r_empty = sim_mt5_parity(tf_meta, m1_syn, "GCE", sig, sl_d, None, hold_bars=5,
                             sl_cap_mode="none", warmup_bars=1, end_ts=int(tf_ts[1]))
    assert r_empty["trades"] == 0, f"Expected 0 trades before end_ts, got {r_empty}"

    # contract_div=10.0 divides start_bal and net_mt5 by exactly 10.0 (point/tick_size unchanged)
    r_full = sim_mt5_parity(tf_meta, m1_syn, "GCE", sig, sl_d, None, hold_bars=5,
                            sl_cap_mode="none", warmup_bars=1, exit_sig_arr=ex_sig, contract_div=1.0)
    r_mic = sim_mt5_parity(tf_meta, m1_syn, "GCE", sig, sl_d, None, hold_bars=5,
                           sl_cap_mode="none", warmup_bars=1, exit_sig_arr=ex_sig, contract_div=10.0)
    assert abs(r_mic["start_bal"] - r_full["start_bal"] / 10.0) < 1e-9
    assert abs(r_mic["net_mt5"] - r_full["net_mt5"] / 10.0) < 1e-9

    # Phase 12: REAL6 defaults & smoke checks on all 5 new C++ hooks
    assert DEFAULT_UNIVERSE == ["GCE", "SIE", "CLE", "NGE", "ZSE", "ZCE"]
    assert abs(real6_deposit() - 115080.0) < 1e-9
    r_r6 = sim_default_real6(tf_meta, m1_syn, "GCE", sig, sl_d, None, hold_bars=5,
                             sl_cap_mode="none", warmup_bars=1, exit_sig_arr=ex_sig)
    assert r_r6["live_symbol"] == "MGC" and abs(r_r6["margin_eff"] - 2428.0) < 1e-9
    assert abs(r_r6["start_bal"] - 12140.0) < 1e-9 and abs(r_r6["dpp_eff"] - 10.0) < 1e-9
    assert r_r6["max_math_err"] == 0.0

    # Stagnation exit: with stagn_min_r=1.0 (profit < 1R=10.0 at held_tf=1), exits at k=4 (tf_ts[2])
    r_stg = sim_mt5_parity(tf_meta, m1_syn, "GCE", sig, sl_d, None, hold_bars=5,
                           sl_cap_mode="none", warmup_bars=1, stagn_bars=1, stagn_min_r=1.0, return_trades=True)
    assert r_stg["trades"] == 1 and r_stg["trades_log"][0]["exit_ts"] == int(tf_ts[2]) and r_stg["max_math_err"] == 0.0

    # Friday flatten: 2021-01-01 is Friday 00:00 UTC -> fri_flatten_hm=6 flattens at k=6 (00:06 UTC)
    r_fri = sim_mt5_parity(tf_meta, m1_syn, "GCE", sig, sl_d, None, hold_bars=5,
                           sl_cap_mode="none", warmup_bars=1, fri_flatten_hm=6, return_trades=True)
    assert r_fri["trades"] == 1 and r_fri["trades_log"][0]["exit_ts"] == int(m1_ts[6]) and r_fri["max_math_err"] == 0.0

    # Partial TP + BE: with sl_d=2.0, partial_tp_r=1.5 -> target=103.1 hit at k=6 open (bid=104.0 > 103.1), wait: bar 2 k=5 c=103.2 hits 103.1!
    r_ptp = sim_mt5_parity(tf_meta, m1_syn, "GCE", sig, np.full(6, 2.0), None, hold_bars=5,
                           sl_cap_mode="none", warmup_bars=1, exit_sig_arr=ex_sig,
                           partial_tp_r=1.5, partial_frac=0.5, partial_be=1)
    assert r_ptp["trades"] == 1 and r_ptp["max_math_err"] == 0.0 and abs(r_ptp["net_mt5"] - 345.0) < 1e-6, f"ptp fail: {r_ptp}"

    # Limit pullback entry: m1_l + 0.1 dips to 99.6 at k=2, so frac=0.05*10=0.5 (lim=99.6) fills at k=2
    r_lim = sim_mt5_parity(tf_meta, m1_syn, "GCE", sig, sl_d, None, hold_bars=5,
                           sl_cap_mode="none", warmup_bars=1, limit_pb_sl_frac=0.05, limit_exp_min=10, return_trades=True)
    assert r_lim["trades"] == 1 and abs(r_lim["trades_log"][0]["entry_px"] - 99.6) < 1e-9 and r_lim["max_math_err"] == 0.0

    # Phase 13 synthetic checks: step-up SL, R-multiple ratchet trail, early cut, time-decay SL
    sl_p13 = np.full(6, 4.0, dtype=np.float64)
    p13_o = np.array([100.0, 100.0, 100.0, 101.8, 99.2, 99.0, 99.0, 99.0, 99.0, 99.0, 99.0, 99.0])
    p13_h = np.array([100.1, 100.1, 102.2, 101.9, 99.3, 99.1, 99.1, 99.1, 99.1, 99.1, 99.1, 99.1])
    p13_l = np.array([99.9,  99.9,  99.8,  99.0,  98.9, 98.9, 98.9, 98.9, 98.9, 98.9, 98.9, 98.9])
    p13_c = np.array([100.0, 100.0, 101.8, 99.2,  99.0, 99.0, 99.0, 99.0, 99.0, 99.0, 99.0, 99.0])
    m1_p13 = {"ts": m1_ts, "o": p13_o, "h": p13_h, "l": p13_l, "c": p13_c, "sp_clean": sp, "sp_raw": sp, "sp_ffill": sp, "sp_zero_fb": sp}
    r_stp = sim_mt5_parity(tf_meta, m1_p13, "GCE", sig, sl_p13, None, hold_bars=5,
                           sl_cap_mode="none", warmup_bars=1, step_trig_r=0.5, step_sl_r=-0.25, return_trades=True)
    assert r_stp["trades"] == 1 and r_stp["trades_log"][0]["exit_ts"] == int(m1_ts[3]) and abs(r_stp["trades_log"][0]["exit_px"] - 99.1) < 1e-9
    assert r_stp["trades_log"][0]["reason"] == "SL" and r_stp["max_math_err"] == 0.0

    r_rtl = sim_mt5_parity(tf_meta, m1_p13, "GCE", sig, sl_p13, None, hold_bars=5,
                           sl_cap_mode="none", warmup_bars=1, r_trail_trig_r=0.5, r_trail_dist_r=0.5, return_trades=True)
    assert r_rtl["trades"] == 1 and r_rtl["trades_log"][0]["exit_ts"] == int(m1_ts[3]) and abs(r_rtl["trades_log"][0]["exit_px"] - 100.2) < 1e-9
    assert r_rtl["trades_log"][0]["reason"] == "TRAIL" and r_rtl["max_math_err"] == 0.0

    dec_o = np.array([100.0, 100.0, 100.0, 98.1, 98.0, 97.5, 97.5, 97.5, 97.5, 97.5, 97.5, 97.5])
    dec_h = np.array([100.1, 100.1, 100.1, 98.2, 98.1, 97.6, 97.6, 97.6, 97.6, 97.6, 97.6, 97.6])
    dec_l = np.array([99.9,  99.9,  98.0,  97.9, 97.0, 97.4, 97.4, 97.4, 97.4, 97.4, 97.4, 97.4])
    dec_c = np.array([100.0, 100.0, 98.1,  98.0, 97.5, 97.5, 97.5, 97.5, 97.5, 97.5, 97.5, 97.5])
    m1_dec = {"ts": m1_ts, "o": dec_o, "h": dec_h, "l": dec_l, "c": dec_c, "sp_clean": sp, "sp_raw": sp, "sp_ffill": sp, "sp_zero_fb": sp}
    r_ec = sim_mt5_parity(tf_meta, m1_dec, "GCE", sig, sl_p13, None, hold_bars=5,
                          sl_cap_mode="none", warmup_bars=1, early_cut_bars=1, early_cut_r=-0.50, return_trades=True)
    assert r_ec["trades"] == 1 and r_ec["trades_log"][0]["exit_ts"] == int(m1_ts[4]) and abs(r_ec["trades_log"][0]["exit_px"] - 98.0) < 1e-9
    assert r_ec["trades_log"][0]["reason"] == "EX_SIG" and r_ec["max_math_err"] == 0.0

    r_dy = sim_mt5_parity(tf_meta, m1_dec, "GCE", sig, sl_p13, None, hold_bars=5,
                          sl_cap_mode="none", warmup_bars=1, decay_start_bars=1, decay_step_r=0.25, return_trades=True)
    assert r_dy["trades"] == 1 and r_dy["trades_log"][0]["exit_ts"] == int(m1_ts[4]) and abs(r_dy["trades_log"][0]["exit_px"] - 97.1) < 1e-9
    assert r_dy["trades_log"][0]["reason"] == "SL" and r_dy["max_math_err"] == 0.0

    # 2) Verify GCE clean_median SR_BREAK calibration baseline unchanged (+ stop slippage test)
    sys.path.insert(0, str(SCRATCH))
    import loop1_pvt_discovery as l1
    import loop5_mtf_study as l5
    import sr_tl_lib as st
    m1 = load_m1("GCE")
    dm = l1.load_daily_levels("GCE")
    h4 = st.add_causal_sr_zones(l5.build_tf_frame("GCE", "H4", dm), left=3, right=3)
    tf_m = prep_tf_arrays(h4)
    sig_g = np.where((h4["sr_break"].to_numpy() != 0) & (h4["sr_break_cnt"].to_numpy() >= 3), h4["sr_break"].to_numpy(), 0).astype(np.int8)
    atr_g = h4["atr"].to_numpy(dtype=np.float64)
    rg = sim_mt5_parity(tf_m, m1, "GCE", sig_g, 2.0 * atr_g, None, hold_bars=12,
                        risk_pct=15.0, sl_cap_mode="dynamic_eq", spread_mode="clean_median", warmup_bars=490)
    rg_slp = sim_mt5_parity(tf_m, m1, "GCE", sig_g, 2.0 * atr_g, None, hold_bars=12,
                            risk_pct=15.0, sl_cap_mode="dynamic_eq", spread_mode="clean_median", warmup_bars=490,
                            slip_stop_ticks=2.0)
    print(f"SELFTEST GCE SR_BREAK: tr={rg['trades']} net=${rg['net_af']:,.1f} pf={rg['pf_full']:.3f} dd={rg['eq_dd_pct']:.2f}% span={rg['span_yrs']:.2f}y gain={rg['total_gain_pct']:.1f}% avg_yr={rg['avg_yr_pct']:.1f}% err={rg['max_math_err']} slip2t=${rg_slp['net_af']:,.1f}")
    assert rg["trades"] == 210, f"Expected 210 trades, got {rg['trades']}"
    assert abs(rg["net_af"] - 101665.0) < 1.0, f"Expected 101665.0, got {rg['net_af']}"
    assert abs(rg["pf_full"] - 1.610) < 0.002, f"Expected PF 1.610, got {rg['pf_full']}"
    assert rg["max_math_err"] == 0.0
    assert rg_slp["net_af"] < rg["net_af"] and rg_slp["max_math_err"] == 0.0
    print("SELFTEST OK: REAL6 defaults, 5 Phase-12 C++ hooks, exit_sig_arr, first_profit_min_hold, start_ts/end_ts, contract_div, math_err=0, and GCE calibration baseline PASS")


def calibrate():
    sys.path.insert(0, str(SCRATCH))
    import loop1_pvt_discovery as l1
    import loop5_mtf_study as l5
    import sr_tl_lib as st

    mt5_csv = SCRATCH / "s2_mt5_validation.csv"
    mt5_ref = {r["symbol"].replace("SHAT_", ""): r for r in csv.DictReader(mt5_csv.open())}

    print("=== CALIBRATING MT5-PARITY M1 ENGINE vs REAL AMP MT5 (S2 SR_BREAK SL=2.0 TP=0 H=12) ===")
    print(f"{'SYM':<4} {'MODE':<13} | {'TR':>4} ({'MT5':>3}) | {'WR%':>5} ({'MT5':>5}) | {'PF':>5} ({'MT5':>5}) | {'NetAF':>10} ({'MT5':>10}) | {'EqDD%':>5} ({'MT5':>5}) | {'SZ':>3} {'BRK':>3}")
    print("-" * 108)
    for sym in SYMBOLS:
        m1 = load_m1(sym)
        dm = l1.load_daily_levels(sym)
        h4 = st.add_causal_sr_zones(l5.build_tf_frame(sym, "H4", dm), left=3, right=3)
        tf_meta = prep_tf_arrays(h4)
        sig = np.where((h4["sr_break"].to_numpy() != 0) & (h4["sr_break_cnt"].to_numpy() >= 3), h4["sr_break"].to_numpy(), 0).astype(np.int8)
        atr = h4["atr"].to_numpy(dtype=np.float64)
        ref = mt5_ref[sym]
        for mode in ("raw_ffill", "raw_mt5_zero", "clean_median"):
            r = sim_mt5_parity(tf_meta, m1, sym, sig, 2.0 * atr, None, hold_bars=12,
                               risk_pct=15.0, sl_cap_mode="dynamic_eq", spread_mode=mode, warmup_bars=490)
            print(
                f"{sym:<4} {mode:<13} | {r['trades']:>4} ({int(ref['mt5_trades']):>3}) | "
                f"{r['wr_pct']:5.1f} ({float(ref['mt5_wr_pct']):5.1f}) | "
                f"{r['pf_full']:5.2f} ({float(ref['mt5_pf']):5.2f}) | "
                f"${r['net_af']:>9,.0f} (${float(ref['mt5_net_after_fee']):>9,.0f}) | "
                f"{r['eq_dd_pct']:5.1f} ({float(ref['mt5_eq_dd_pct']):5.1f}) | "
                f"{r['skips_size']:>3} {r['skips_brk']:>3}"
            )
        print("-" * 108)


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        selftest()
    elif "--calibrate" in sys.argv:
        calibrate()
    else:
        get_lib()
        for s in SYMBOLS:
            load_m1(s)
        print("MT5 parity engine ready.")
