"""Block 5 — The Exit Engine: runs C++20 M1 Bid/Ask parity exits."""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from ..core.data_loader import EPOCH_UTC
from ..core.parity_sim import SimParams, run_m1_parity_sim
from .contracts import BaseExitEngine, EdgeOutput, ExitConfig, OrderKind, SymbolProfile


class StandardExitEngine(BaseExitEngine):
    """Wraps SL/TP/BE/ATR-trail/early-cut/stagnation/max-hold/CT-flatten via libv23parity.so."""

    def simulate(
        self,
        triggered: EdgeOutput,
        m1: dict[str, np.ndarray],
        profile: SymbolProfile,
        exit_cfg: ExitConfig,
        start_ts: int,
        end_ts: int,
        start_bal: float = 15000.0,
        return_trades: bool = True,
    ) -> dict[str, Any]:
        df = triggered.df
        tf_open_ts = df["open_ts"].to_numpy(dtype=np.int64)
        tf_year = df["year"].to_numpy(dtype=np.int32)
        m1_flat = m1.get("m1_flat_ct") if exit_cfg.use_m1_ct_flatten else None
        is_lim = (triggered.metadata.get("order_kind", OrderKind.MARKET.value) == OrderKind.PULLBACK_LIMIT.value)

        params = SimParams(
            dpp=float(profile.dpp_eff),
            point=float(profile.point),
            tick_size=float(profile.tick_size),
            margin=float(profile.unit_margin_usd),
            start_bal=float(start_bal),
            rt_fee=float(profile.rt_fee_usd),
            risk_pct=5.0,
            cap_mode=0,
            hold_bars=int(exit_cfg.hold_bars),
            warmup_bars=1,
            max_spread_ticks=float(profile.max_spread_ticks),
            trail_mode=int(exit_cfg.trail_mode),
            be_trig_r=float(exit_cfg.be_trig_r),
            be_buf_ticks=float(exit_cfg.be_buf_ticks),
            trail_atr_mult=float(exit_cfg.trail_atr_mult),
            min_move_ticks=float(exit_cfg.min_move_ticks),
            dir_mode=0,
            first_profit_min_hold=int(exit_cfg.first_profit_min_hold),
            start_ts=int(start_ts),
            end_ts=int(end_ts),
            record_trades=1 if return_trades else 0,
            max_trades_out=25000 if return_trades else 0,
            slip_stop_ticks=float(exit_cfg.slip_stop_ticks),
            stagn_bars=int(exit_cfg.stagn_bars),
            stagn_min_r=float(exit_cfg.stagn_min_r),
            fri_flatten_hm=int(exit_cfg.fri_flatten_hm),
            limit_pb_sl_frac=float(triggered.metadata.get("limit_pb_sl_frac", 0.0)) if is_lim else 0.0,
            limit_exp_min=int(triggered.metadata.get("limit_exp_min", 0)) if is_lim else 0,
            partial_tp_r=0.0,
            partial_frac=0.0,
            partial_be=0,
            step_trig_r=0.0,
            step_sl_r=0.0,
            early_cut_bars=int(exit_cfg.early_cut_bars),
            early_cut_r=float(exit_cfg.early_cut_r),
            decay_start_bars=0,
            decay_step_r=0.0,
            r_trail_trig_r=0.0,
            r_trail_dist_r=0.0,
        )
        res = run_m1_parity_sim(
            tf_open_ts=tf_open_ts,
            tf_year=tf_year,
            sig=triggered.sig,
            sl_dist=triggered.sl_dist,
            m1=m1,
            params=params,
            exit_sig=triggered.exit_sig,
            m1_flat_mask=m1_flat,
            tp_dist=triggered.tp_dist,
            trail_atr=triggered.trail_atr,
            return_trades=return_trades,
        )
        if return_trades:
            hv_ts = None
            hv_flag = None
            has_close_time = "close_time" in df.columns
            if "d1_atr" in df.columns and "d1_atr_ma50" in df.columns:
                a_col = df["d1_atr"].to_numpy(dtype=np.float64)
                m_col = df["d1_atr_ma50"].to_numpy(dtype=np.float64)
                hv_flag = np.isfinite(a_col) & np.isfinite(m_col) & (m_col > 0.0) & (a_col > 1.5 * m_col)
            elif "atr" in df.columns and "atr_ma50" in df.columns:
                a_col = df["atr"].to_numpy(dtype=np.float64)
                m_col = df["atr_ma50"].to_numpy(dtype=np.float64)
                hv_flag = np.isfinite(a_col) & np.isfinite(m_col) & (m_col > 0.0) & (a_col > 1.5 * m_col)
            if hv_flag is not None and len(df) > 0:
                if has_close_time:
                    hv_ts = ((df["close_time"] - EPOCH_UTC) // pd.Timedelta("1s")).to_numpy(dtype=np.int64)
                else:
                    hv_ts = tf_open_ts
            for t in res["trades_log"]:
                is_hv = False
                if hv_ts is not None and hv_flag is not None:
                    ets = int(t["entry_ts"])
                    side = "right" if has_close_time else "left"
                    idx = int(np.searchsorted(hv_ts, ets, side=side)) - 1
                    if 0 <= idx < len(hv_flag):
                        is_hv = bool(hv_flag[idx])
                t["symbol"] = profile.symbol
                t["label"] = profile.label
                t["sector"] = profile.sector.value
                t["sub_edge"] = triggered.name
                t["cfg_id"] = triggered.metadata.get("cfg_id", triggered.name)
                t["is_dflat_cfg"] = 1 if profile.is_day_flat else 0
                t["high_vol"] = is_hv
        return res
