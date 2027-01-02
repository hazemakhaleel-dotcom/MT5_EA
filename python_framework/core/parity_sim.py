"""Auto-compiling ctypes wrapper around v2_3_parity_core.cpp (M1 Bid/Ask parity)."""
from __future__ import annotations

import ctypes
import os
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

CPP_DIR = Path(__file__).resolve().parent / "cpp"
CPP_PATH = CPP_DIR / "v2_3_parity_core.cpp"
SO_PATH = CPP_DIR / "libv23parity.so"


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


_LIB: ctypes.CDLL | None = None


def _ensure_compiled() -> Path:
    if not CPP_PATH.exists():
        raise FileNotFoundError(f"Missing C++20 parity source: {CPP_PATH}")
    if (not SO_PATH.exists()) or (SO_PATH.stat().st_mtime < CPP_PATH.stat().st_mtime):
        tmp_so = SO_PATH.with_name(f".{SO_PATH.name}.{os.getpid()}.tmp")
        try:
            subprocess.run(
                ["g++", "-std=c++20", "-O3", "-shared", "-fPIC", str(CPP_PATH), "-o", str(tmp_so)],
                check=True,
            )
            os.replace(tmp_so, SO_PATH)
        except Exception:
            if tmp_so.exists():
                tmp_so.unlink(missing_ok=True)
            raise
    return SO_PATH


def get_parity_lib() -> ctypes.CDLL:
    global _LIB
    if _LIB is None:
        lib_path = _ensure_compiled()
        lib = ctypes.CDLL(str(lib_path))
        lib.run_sim_mt5.restype = None
        lib.run_sim_mt5.argtypes = [
            ctypes.c_int64,
            ctypes.POINTER(ctypes.c_int64),
            ctypes.POINTER(ctypes.c_int32),
            ctypes.POINTER(ctypes.c_int8),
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
        _LIB = lib
    return _LIB


def _pf(gp: float, gl: float) -> float:
    return (gp / gl) if gl > 1e-12 else (99.99 if gp > 1e-12 else 0.0)


def run_m1_parity_sim(
    tf_open_ts: np.ndarray,
    tf_year: np.ndarray,
    sig: np.ndarray,
    sl_dist: np.ndarray,
    m1: dict[str, np.ndarray],
    params: SimParams,
    exit_sig: np.ndarray | None = None,
    m1_flat_mask: np.ndarray | None = None,
    tp_dist: np.ndarray | None = None,
    trail_atr: np.ndarray | None = None,
    return_trades: bool = False,
    max_trades_out: int = 25000,
) -> dict[str, Any]:
    """Execute one M1 OHLC (Model=1) Bid/Ask parity simulation."""
    lib = get_parity_lib()
    tf_ts_c = np.ascontiguousarray(tf_open_ts, dtype=np.int64)
    tf_yr_c = np.ascontiguousarray(tf_year, dtype=np.int32)
    sig_c = np.ascontiguousarray(sig, dtype=np.int8)
    sl_c = np.ascontiguousarray(sl_dist, dtype=np.float64)
    ex_c = np.ascontiguousarray(exit_sig, dtype=np.int8) if exit_sig is not None else None
    mf_c = np.ascontiguousarray(m1_flat_mask, dtype=np.int8) if m1_flat_mask is not None else None
    tp_c = np.ascontiguousarray(tp_dist, dtype=np.float64) if tp_dist is not None else None
    tr_c = np.ascontiguousarray(trail_atr, dtype=np.float64) if trail_atr is not None else None

    m1_ts = np.ascontiguousarray(m1["ts"], dtype=np.int64)
    m1_o = np.ascontiguousarray(m1["o"], dtype=np.float64)
    m1_h = np.ascontiguousarray(m1["h"], dtype=np.float64)
    m1_l = np.ascontiguousarray(m1["l"], dtype=np.float64)
    m1_c = np.ascontiguousarray(m1["c"], dtype=np.float64)
    m1_sp = np.ascontiguousarray(m1["sp_clean"], dtype=np.int32)

    n_tf = len(tf_ts_c)
    if len(tf_yr_c) != n_tf or len(sig_c) != n_tf or len(sl_c) != n_tf:
        raise ValueError("TF array lengths (tf_open_ts, tf_year, sig, sl_dist) must match")
    if ex_c is not None and len(ex_c) != n_tf:
        raise ValueError("exit_sig length must match tf_open_ts")
    if tp_c is not None and len(tp_c) != n_tf:
        raise ValueError("tp_dist length must match tf_open_ts")
    if tr_c is not None and len(tr_c) != n_tf:
        raise ValueError("trail_atr length must match tf_open_ts")

    n_m1 = len(m1_ts)
    if len(m1_o) != n_m1 or len(m1_h) != n_m1 or len(m1_l) != n_m1 or len(m1_c) != n_m1 or len(m1_sp) != n_m1:
        raise ValueError("M1 array lengths (ts, o, h, l, c, sp_clean) must match")
    if mf_c is not None and len(mf_c) != n_m1:
        raise ValueError("m1_flat_mask length must match m1['ts']")
    if return_trades and int(max_trades_out) < 1:
        raise ValueError("max_trades_out must be >= 1 when return_trades=True")

    p_local = SimParams.from_buffer_copy(params)
    p_local.record_trades = 1 if return_trades else 0
    p_local.max_trades_out = int(max_trades_out) if return_trades else 0

    cap_out = int(max_trades_out) if return_trades else 1
    tr_ets = np.empty(cap_out, dtype=np.int64)
    tr_xts = np.empty(cap_out, dtype=np.int64)
    tr_epx = np.empty(cap_out, dtype=np.float64)
    tr_xpx = np.empty(cap_out, dtype=np.float64)
    tr_sli = np.empty(cap_out, dtype=np.float64)
    tr_pnl = np.empty(cap_out, dtype=np.float64)
    tr_dir = np.empty(cap_out, dtype=np.int8)
    tr_rsn = np.empty(cap_out, dtype=np.int8)
    out = SimResult()

    lib.run_sim_mt5(
        n_tf,
        tf_ts_c.ctypes.data_as(ctypes.POINTER(ctypes.c_int64)),
        tf_yr_c.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        sig_c.ctypes.data_as(ctypes.POINTER(ctypes.c_int8)),
        ex_c.ctypes.data_as(ctypes.POINTER(ctypes.c_int8)) if ex_c is not None else ctypes.POINTER(ctypes.c_int8)(),
        mf_c.ctypes.data_as(ctypes.POINTER(ctypes.c_int8)) if mf_c is not None else ctypes.POINTER(ctypes.c_int8)(),
        sl_c.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        tp_c.ctypes.data_as(ctypes.POINTER(ctypes.c_double)) if tp_c is not None else ctypes.POINTER(ctypes.c_double)(),
        tr_c.ctypes.data_as(ctypes.POINTER(ctypes.c_double)) if tr_c is not None else ctypes.POINTER(ctypes.c_double)(),
        n_m1,
        m1_ts.ctypes.data_as(ctypes.POINTER(ctypes.c_int64)),
        m1_o.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        m1_h.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        m1_l.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        m1_c.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        m1_sp.ctypes.data_as(ctypes.POINTER(ctypes.c_int32)),
        ctypes.byref(p_local),
        ctypes.byref(out),
        tr_ets.ctypes.data_as(ctypes.POINTER(ctypes.c_int64)),
        tr_xts.ctypes.data_as(ctypes.POINTER(ctypes.c_int64)),
        tr_epx.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        tr_xpx.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        tr_sli.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        tr_pnl.ctypes.data_as(ctypes.POINTER(ctypes.c_double)),
        tr_dir.ctypes.data_as(ctypes.POINTER(ctypes.c_int8)),
        tr_rsn.ctypes.data_as(ctypes.POINTER(ctypes.c_int8)),
    )
    if out.max_math_err >= 1e-6:
        raise AssertionError(f"Parity simulator math invariant error: {out.max_math_err}")

    res: dict[str, Any] = {
        "trades": int(out.trades),
        "wins": int(out.wins),
        "tr_h1": int(out.tr_h1),
        "tr_h2": int(out.tr_h2),
        "net_af": float(out.net_af),
        "pf_full": _pf(out.gp_af, out.gl_af),
        "net_h1": float(out.net_h1),
        "pf_h1": _pf(out.gp_h1, out.gl_h1),
        "net_h2": float(out.net_h2),
        "pf_h2": _pf(out.gp_h2, out.gl_h2),
        "pf_22_25": _pf(out.gp_22_25, out.gl_22_25),
        "eq_dd_usd": float(out.eq_dd_usd),
        "eq_dd_pct": float(out.eq_dd_pct),
        "min_eq": float(out.min_eq),
        "skips_size": int(out.skips_size),
        "skips_spread": int(out.skips_spread),
        "skips_brk": int(out.skips_brk),
        "skips_margin": int(out.skips_margin),
        "exits_sl": int(out.exits_sl),
        "exits_tp": int(out.exits_tp),
        "exits_time": int(out.exits_time),
        "exits_be": int(out.exits_be),
        "exits_trail": int(out.exits_trail),
        "exits_sig": int(out.exits_sig),
        "stopout": int(out.stopout),
        "dpp_eff": float(params.dpp),
        "margin_eff": float(params.margin),
    }
    if return_trades:
        n_tr = min(int(out.trades), cap_out)
        res["trades_log"] = [
            {
                "entry_ts": int(tr_ets[j]),
                "exit_ts": int(tr_xts[j]),
                "entry_px": float(tr_epx[j]),
                "exit_px": float(tr_xpx[j]),
                "sl_init": float(tr_sli[j]),
                "pnl_af": float(tr_pnl[j]),
                "dir": int(tr_dir[j]),
                "reason": int(tr_rsn[j]),
                "dpp_eff": float(params.dpp),
                "rt_fee": float(params.rt_fee),
                "margin_eff": float(params.margin),
            }
            for j in range(n_tr)
        ]
    return res
