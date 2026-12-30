#!/usr/bin/env python3
"""Phase 17A: Track 1 — Intraday M15 High-Turnover Daily-Flat Alphas on INTRA12.

Evaluates 6 textbook M15 intraday families (12 variants, zero grid fishing) across
all 12 liquid AMP symbols from the user's approved 13-symbol pool (PA excluded,
illiquid J7/EJY excluded):
  INTRA12 = [GCE, SIE, PLE, CLE, NGE, ZCE, ZSE, TUA, FVA, TYA, EEU, M6B]

Strict AMP Day-Margin Compliance:
  - Hard daily-flat exit signal BEFORE daily close cutoff (17:45->18:00 UTC Grains,
    20:15->20:30 UTC Globex), entries blocked after 17:00 (Grains) / 19:00 (Globex),
    fri_flatten_hm set, hold_b <= 28.
  - Programmatically verifies actual M1 fill daily_flat_pct on every cell.
  - Enforces CLE >= 2020-05-01 and NGE >= 2017-01-05.

Strict H1->H2 Anti-Overfitting Wall:
  - H1 selection window: [2017-01-01, 2022-01-01) ([2020-05-01, 2022-01-01) for CLE).
  - Untouched OOS H2: [2022-01-01, 2027-01-01) at 0t & 2t stop slippage.

Outputs:
  research/results/loop21a_m15_matrix.csv
  research/results/loop21a_m15_survivors.csv
"""
from __future__ import annotations

import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
RES_DIR = SCRIPT_DIR.parent / "results"
RES_DIR.mkdir(parents=True, exist_ok=True)
SCRATCH = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "a28681e4-da42-466d-b9ea-e84fa297e804/scratch"
)
DATA_BASE = Path("/home/antigravity/market_data/amp_mt5/continuous_backadjusted")
sys.path.insert(0, str(SCRIPT_DIR))

import mt5_parity_engine as mp
import loop10_fresh_year_and_portfolio as l10
import loop19a_14sym_strategy_audit as l19a

INTRA12 = ["GCE", "SIE", "PLE", "CLE", "NGE", "ZCE", "ZSE", "TUA", "FVA", "TYA", "EEU", "M6B"]
GRAINS = {"ZCE", "ZSE"}

AMP_DAY_MARGIN: dict[str, float] = {
    "GCE": 607.0, "SIE": 4271.0, "PLE": 1521.25, "CLE": 2035.0, "NGE": 4437.0,
    "ZCE": 363.0, "ZSE": 759.0, "TUA": 330.0, "FVA": 343.75, "TYA": 515.50,
    "EEU": 288.75, "M6B": 46.75,
}
AMP_OVN_MARGIN: dict[str, float] = {
    "GCE": 2428.0, "SIE": 4271.0, "PLE": 6085.0, "CLE": 8140.0, "NGE": 4437.0,
    "ZCE": 1210.0, "ZSE": 2530.0, "TUA": 1320.0, "FVA": 1375.0, "TYA": 2062.0,
    "EEU": 1155.0, "M6B": 187.0,
}

YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
H2_START = Y_BOUNDS[2022][0]
FULL_END = l10.FULL_END_TS
CLE_START = 1588291200  # 2020-05-01 UTC
NGE_START = 1483574400  # 2017-01-05 UTC
SYM_MIN_START = {"CLE": CLE_START, "NGE": NGE_START}


def _wilder_atr(h: np.ndarray, l: np.ndarray, c: np.ndarray, n: int = 14) -> np.ndarray:
    pc = np.r_[c[0], c[:-1]]
    tr = np.maximum(h - l, np.maximum(np.abs(h - pc), np.abs(l - pc)))
    return pd.Series(tr).ewm(alpha=1.0 / n, adjust=False).mean().to_numpy(dtype=np.float64)


def _compute_daily_session_levels(
    days: np.ndarray, hhmm: np.ndarray, o: np.ndarray, h: np.ndarray, l: np.ndarray,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Strictly causal running daily session levels (updated only on completed/current bars)."""
    n = len(o)
    ah = np.full(n, np.nan, dtype=np.float64)
    al = np.full(n, np.nan, dtype=np.float64)
    lor_h = np.full(n, np.nan, dtype=np.float64)
    lor_l = np.full(n, np.nan, dtype=np.float64)
    uor_h = np.full(n, np.nan, dtype=np.float64)
    uor_l = np.full(n, np.nan, dtype=np.float64)
    us_open_px = np.full(n, np.nan, dtype=np.float64)

    cur_d = -1
    c_ah, c_al = -np.inf, np.inf
    c_lh, c_ll = -np.inf, np.inf
    c_uh, c_ul = -np.inf, np.inf
    c_uo = np.nan

    for i in range(n):
        d = int(days[i])
        if d != cur_d:
            cur_d = d
            c_ah, c_al = -np.inf, np.inf
            c_lh, c_ll = -np.inf, np.inf
            c_uh, c_ul = -np.inf, np.inf
            c_uo = np.nan
        hm = int(hhmm[i])
        hi, lo = float(h[i]), float(l[i])

        if 0 <= hm < 700:
            if hi > c_ah: c_ah = hi
            if lo < c_al: c_al = lo
        if 700 <= hm <= 730:
            if hi > c_lh: c_lh = hi
            if lo < c_ll: c_ll = lo
        if 1300 <= hm <= 1330:
            if hi > c_uh: c_uh = hi
            if lo < c_ul: c_ul = lo
        if hm >= 1330 and np.isnan(c_uo):
            c_uo = float(o[i])

        if hm >= 700 and c_ah > -1e99:
            ah[i], al[i] = c_ah, c_al
        if hm >= 745 and c_lh > -1e99:
            lor_h[i], lor_l[i] = c_lh, c_ll
        if hm >= 1345 and c_uh > -1e99:
            uor_h[i], uor_l[i] = c_uh, c_ul
        if not np.isnan(c_uo):
            us_open_px[i] = c_uo

    return ah, al, lor_h, lor_l, uor_h, uor_l, us_open_px


def _first_per_day(days: np.ndarray, sig: np.ndarray, both_dirs_separate: bool = False) -> np.ndarray:
    """Keep only the first non-zero signal per day (optionally per direction)."""
    out = np.zeros_like(sig)
    cur_d = -1
    fl = fs = False
    for i in range(len(sig)):
        d = int(days[i])
        if d != cur_d:
            cur_d = d
            fl = fs = False
        sv = int(sig[i])
        if sv == 1 and not fl and (both_dirs_separate or not fs):
            out[i] = 1
            fl = True
        elif sv == -1 and not fs and (both_dirs_separate or not fl):
            out[i] = -1
            fs = True
    return out


def build_m15_frames(syms: list[str]) -> dict[str, pd.DataFrame]:
    """Build strictly causal M15 feature frames with daily-anchored VWAP, RVol_TOD, and prior-D1 stats."""
    l19a.register_extended_specs()
    out: dict[str, pd.DataFrame] = {}
    for sym in syms:
        d1 = pd.read_csv(DATA_BASE / sym / "D1.csv", usecols=["time", "open", "high", "low", "close"])
        d_ot = pd.to_datetime(d1["time"], utc=True)
        dh = d1["high"].to_numpy(dtype=np.float64)
        dl = d1["low"].to_numpy(dtype=np.float64)
        dc = d1["close"].to_numpy(dtype=np.float64)
        dhs, dls, dcs = pd.Series(dh), pd.Series(dl), pd.Series(dc)
        d_atr = _wilder_atr(dh, dl, dc, 14)
        d_tr1 = pd.concat([(dhs - dls), (dhs - dcs.shift(1)).abs(), (dls - dcs.shift(1)).abs()], axis=1).max(axis=1)
        d_rng14 = dhs.rolling(14, min_periods=14).max() - dls.rolling(14, min_periods=14).min()
        d_chop14 = (100.0 * np.log10(d_tr1.rolling(14, min_periods=14).sum() / np.maximum(d_rng14, 1e-12)) / np.log10(14.0)).to_numpy()
        d_df = pd.DataFrame({
            "d_avail_ts": (d_ot.dt.floor("D") + pd.Timedelta(days=1)).astype("datetime64[ns, UTC]"),
            "d_atr": d_atr,
            "d_sma50": dcs.rolling(50, min_periods=50).mean().to_numpy(),
            "d_sma200": dcs.rolling(200, min_periods=200).mean().to_numpy(),
            "d_chop14": d_chop14,
            "pdh": dh,
            "pdl": dl,
            "d_c": dc,
        }).sort_values("d_avail_ts")

        m15 = pd.read_csv(
            DATA_BASE / sym / "M15.csv",
            usecols=["time", "open", "high", "low", "close", "tick_volume", "real_volume"],
        )
        ot = pd.to_datetime(m15["time"], utc=True)
        # Filter CLE >= 2020-05-01 and keep warm-up from 2016-07+ for others
        if sym == "CLE":
            keep = ot >= pd.Timestamp("2020-04-01", tz="UTC")
            m15 = m15.loc[keep].reset_index(drop=True)
            ot = ot.loc[keep].reset_index(drop=True)

        o = m15["open"].to_numpy(dtype=np.float64)
        h = m15["high"].to_numpy(dtype=np.float64)
        l = m15["low"].to_numpy(dtype=np.float64)
        c = m15["close"].to_numpy(dtype=np.float64)
        rv = m15["real_volume"].to_numpy(dtype=np.float64)
        tv = m15["tick_volume"].to_numpy(dtype=np.float64)
        vol = np.where(rv > 0.0, rv, np.maximum(tv, 1.0))

        hhmm = (ot.dt.hour * 100 + ot.dt.minute).to_numpy(dtype=np.int32)
        day_id = ((ot - pd.Timestamp("1970-01-01", tz="UTC")) // pd.Timedelta("1D")).to_numpy(dtype=np.int64)
        tick_sz = mp.MT5_SPECS[sym][3]

        atr14 = _wilder_atr(h, l, c, 14)
        cs = pd.Series(c)
        ema20 = cs.ewm(span=20, adjust=False).mean().to_numpy()
        ema50 = cs.ewm(span=50, adjust=False).mean().to_numpy()
        sma20 = cs.rolling(20, min_periods=20).mean().to_numpy()
        sd20 = cs.rolling(20, min_periods=20).std().to_numpy()
        bb_hi = sma20 + 2.0 * sd20
        bb_lo = sma20 - 2.0 * sd20
        kelt_hi = ema20 + 1.5 * atr14
        kelt_lo = ema20 - 1.5 * atr14
        squeeze = ((bb_hi < kelt_hi) & (bb_lo > kelt_lo)).astype(np.int8)
        sqz_cnt = pd.Series(squeeze).shift(1).rolling(6, min_periods=6).sum().to_numpy()
        clv = (2.0 * c - h - l) / np.maximum(h - l, tick_sz)

        # Daily-anchored VWAP
        typ = (h + l + c) / 3.0
        tmp_df = pd.DataFrame({"d": day_id, "pv": typ * vol, "v": vol, "hm": hhmm})
        cpv = tmp_df.groupby("d", sort=False)["pv"].cumsum().to_numpy(dtype=np.float64)
        cv = tmp_df.groupby("d", sort=False)["v"].cumsum().to_numpy(dtype=np.float64)
        vwap = cpv / np.maximum(cv, 1e-12)
        vwap_up8 = vwap > pd.Series(vwap).shift(8).to_numpy()
        vwap_dn8 = vwap < pd.Series(vwap).shift(8).to_numpy()

        # Time-of-day Relative Volume (strictly shifted 1 day inside each hhmm bucket!)
        base_v = tmp_df.groupby("hm", sort=False)["v"].transform(
            lambda x: x.shift(1).rolling(20, min_periods=5).median()
        ).to_numpy(dtype=np.float64)
        rvol_tod = vol / np.maximum(base_v, 1.0)

        # Running session levels
        ah, al, lor_h, lor_l, uor_h, uor_l, us_open_px = _compute_daily_session_levels(day_id, hhmm, o, h, l)

        df = pd.DataFrame({
            "open_time": ot,
            "ot_ns": ot.astype("datetime64[ns, UTC]"),
            "hhmm": hhmm, "day_id": day_id,
            "o": o, "h": h, "l": l, "c": c,
            "prev_c": np.r_[c[0], c[:-1]],
            "prev_h": np.r_[h[0], h[:-1]],
            "prev_l": np.r_[l[0], l[:-1]],
            "atr14": atr14, "ema20": ema20, "ema50": ema50,
            "kelt_hi": kelt_hi, "kelt_lo": kelt_lo, "sqz_cnt": sqz_cnt,
            "clv": clv, "vwap": vwap, "vwap_up8": vwap_up8, "vwap_dn8": vwap_dn8,
            "rvol_tod": rvol_tod,
            "ah": ah, "al": al, "lor_h": lor_h, "lor_l": lor_l,
            "uor_h": uor_h, "uor_l": uor_l, "us_open_px": us_open_px,
        }).sort_values("ot_ns")

        # Merge strictly prior completed D1 bar (avail = next day 00:00 UTC)
        merged = pd.merge_asof(df, d_df, left_on="ot_ns", right_on="d_avail_ts", direction="backward")
        merged = merged.drop(columns=["ot_ns", "d_avail_ts"]).reset_index(drop=True)
        out[sym] = merged
    return out


def build_m15_preps_and_catalog(
    M15: dict[str, pd.DataFrame], syms: list[str],
) -> tuple[dict[str, dict], list[tuple[str, str, str, dict]]]:
    """Build all 12 textbook M15 intraday daily-flat strategies."""
    keys = [
        "I1_ORB_US", "I1_ORB_LON", "I2_VWAP_PB", "I3_SQZ_BO",
        "I4_SWEEP_PD", "I4_SWEEP_ASIAN", "I5_GAO_US", "I5_GAO_MOD", "I6_VWAP_MR",
    ]
    preps: dict[str, dict] = {k: {} for k in keys}

    for s in syms:
        df = M15[s]
        is_gr = s in GRAINS
        cut_hm = 1745 if is_gr else 2015
        estop_hm = 1700 if is_gr else 1900

        tm = mp.prep_tf_arrays(df)
        hhmm = df["hhmm"].to_numpy(dtype=np.int32)
        day_id = df["day_id"].to_numpy(dtype=np.int64)
        c = df["c"].to_numpy(dtype=np.float64)
        pc = df["prev_c"].to_numpy(dtype=np.float64)
        h = df["h"].to_numpy(dtype=np.float64)
        l = df["l"].to_numpy(dtype=np.float64)
        ph = df["prev_h"].to_numpy(dtype=np.float64)
        pl = df["prev_l"].to_numpy(dtype=np.float64)
        atr = df["atr14"].to_numpy(dtype=np.float64)
        e20 = df["ema20"].to_numpy(dtype=np.float64)
        e50 = df["ema50"].to_numpy(dtype=np.float64)
        khi = df["kelt_hi"].to_numpy(dtype=np.float64)
        klo = df["kelt_lo"].to_numpy(dtype=np.float64)
        sqz_c = df["sqz_cnt"].to_numpy(dtype=np.float64)
        clv = df["clv"].to_numpy(dtype=np.float64)
        vwap = df["vwap"].to_numpy(dtype=np.float64)
        v_up = df["vwap_up8"].to_numpy(dtype=bool)
        v_dn = df["vwap_dn8"].to_numpy(dtype=bool)
        rvol = df["rvol_tod"].to_numpy(dtype=np.float64)
        ah, al = df["ah"].to_numpy(dtype=np.float64), df["al"].to_numpy(dtype=np.float64)
        lor_h, lor_l = df["lor_h"].to_numpy(dtype=np.float64), df["lor_l"].to_numpy(dtype=np.float64)
        uor_h, uor_l = df["uor_h"].to_numpy(dtype=np.float64), df["uor_l"].to_numpy(dtype=np.float64)
        u_open = df["us_open_px"].to_numpy(dtype=np.float64)
        d_atr = df["d_atr"].to_numpy(dtype=np.float64)
        d_s50 = df["d_sma50"].to_numpy(dtype=np.float64)
        d_chp = df["d_chop14"].to_numpy(dtype=np.float64)
        pdh, pdl = df["pdh"].to_numpy(dtype=np.float64), df["pdl"].to_numpy(dtype=np.float64)
        d_c = df["d_c"].to_numpy(dtype=np.float64)

        flat_ex = np.where(hhmm >= cut_hm, 2, 0).astype(np.int8)
        can_enter = (hhmm < estop_hm) & np.isfinite(atr) & (atr > 0.0) & np.isfinite(vwap)

        # I1_ORB_US (1345..1645 Globex, 1345..1615 Grains)
        wu = can_enter & (hhmm >= 1345) & (hhmm <= (1615 if is_gr else 1645))
        ul = wu & np.isfinite(uor_h) & (c > uor_h) & (pc <= uor_h) & (c > vwap) & (rvol >= 1.3)
        us = wu & np.isfinite(uor_l) & (c < uor_l) & (pc >= uor_l) & (c < vwap) & (rvol >= 1.3)
        sig_ou = _first_per_day(day_id, np.where(ul & ~us, 1, np.where(us & ~ul, -1, 0)).astype(np.int8))
        preps["I1_ORB_US"][s] = {"tf_meta": tm, "sig": sig_ou, "exit_sig": flat_ex, "atr": atr, "warm": 250, "cut_hm": cut_hm}

        # I1_ORB_LON (0745..1230, skip Grains)
        if is_gr:
            sig_ol = np.zeros(len(c), dtype=np.int8)
        else:
            wl = can_enter & (hhmm >= 745) & (hhmm <= 1230)
            ll = wl & np.isfinite(lor_h) & (c > lor_h) & (pc <= lor_h) & (c > vwap) & (rvol >= 1.3)
            ls = wl & np.isfinite(lor_l) & (c < lor_l) & (pc >= lor_l) & (c < vwap) & (rvol >= 1.3)
            sig_ol = _first_per_day(day_id, np.where(ll & ~ls, 1, np.where(ls & ~ll, -1, 0)).astype(np.int8))
        preps["I1_ORB_LON"][s] = {"tf_meta": tm, "sig": sig_ol, "exit_sig": flat_ex, "atr": atr, "warm": 250, "cut_hm": cut_hm}

        # I2_VWAP_PB
        wpb = can_enter & (hhmm >= (1345 if is_gr else 800)) & (hhmm <= (1645 if is_gr else 1800))
        pbl = wpb & (e20 > e50) & (c > vwap) & v_up & (pl <= vwap + 0.35 * atr) & (c > ph) & (clv > 0.3) & (rvol >= 1.1)
        pbs = wpb & (e20 < e50) & (c < vwap) & v_dn & (ph >= vwap - 0.35 * atr) & (c < pl) & (clv < -0.3) & (rvol >= 1.1)
        sig_pb = _first_per_day(day_id, np.where(pbl & ~pbs, 1, np.where(pbs & ~pbl, -1, 0)).astype(np.int8), True)
        preps["I2_VWAP_PB"][s] = {"tf_meta": tm, "sig": sig_pb, "exit_sig": flat_ex, "atr": atr, "warm": 250, "cut_hm": cut_hm}

        # I3_SQZ_BO
        wsz = can_enter & (hhmm >= (1330 if is_gr else 700)) & (hhmm <= (1645 if is_gr else 1800))
        sq_ok = np.isfinite(sqz_c) & (sqz_c >= 4.0) & np.isfinite(d_s50) & np.isfinite(d_c)
        szl = wsz & sq_ok & (c > khi) & (rvol >= 1.4) & (d_c > d_s50)
        szs = wsz & sq_ok & (c < klo) & (rvol >= 1.4) & (d_c < d_s50)
        sig_sz = _first_per_day(day_id, np.where(szl & ~szs, 1, np.where(szs & ~szl, -1, 0)).astype(np.int8), True)
        preps["I3_SQZ_BO"][s] = {"tf_meta": tm, "sig": sig_sz, "exit_sig": flat_ex, "atr": atr, "warm": 250, "cut_hm": cut_hm}

        # I4_SWEEP_PD
        wsw = can_enter & (hhmm >= (1330 if is_gr else 700)) & (hhmm <= (1645 if is_gr else 1800))
        sw_s = wsw & np.isfinite(pdh) & (h > pdh) & (c < pdh) & (clv < -0.3) & (rvol >= 1.2)
        sw_l = wsw & np.isfinite(pdl) & (l < pdl) & (c > pdl) & (clv > 0.3) & (rvol >= 1.2)
        sig_pd = _first_per_day(day_id, np.where(sw_l & ~sw_s, 1, np.where(sw_s & ~sw_l, -1, 0)).astype(np.int8), True)
        preps["I4_SWEEP_PD"][s] = {"tf_meta": tm, "sig": sig_pd, "exit_sig": flat_ex, "atr": atr, "warm": 250, "cut_hm": cut_hm}

        # I4_SWEEP_ASIAN (skip Grains)
        if is_gr:
            sig_as = np.zeros(len(c), dtype=np.int8)
        else:
            was = can_enter & (hhmm >= 700) & (hhmm <= 1700)
            as_s = was & np.isfinite(ah) & (h > ah) & (c < ah) & (clv < -0.3) & (rvol >= 1.2)
            as_l = was & np.isfinite(al) & (l < al) & (c > al) & (clv > 0.3) & (rvol >= 1.2)
            sig_as = _first_per_day(day_id, np.where(as_l & ~as_s, 1, np.where(as_s & ~as_l, -1, 0)).astype(np.int8), True)
        preps["I4_SWEEP_ASIAN"][s] = {"tf_meta": tm, "sig": sig_as, "exit_sig": flat_ex, "atr": atr, "warm": 250, "cut_hm": cut_hm}

        # I5_GAO_US & I5_GAO_MOD
        trig_hm = 1600 if is_gr else 1730
        ret_us = c - u_open
        wgao = can_enter & (hhmm == trig_hm) & np.isfinite(u_open) & np.isfinite(d_atr) & (d_atr > 0.0)
        gl1 = wgao & (ret_us >= 0.45 * d_atr) & (c > vwap)
        gs1 = wgao & (ret_us <= -0.45 * d_atr) & (c < vwap)
        preps["I5_GAO_US"][s] = {
            "tf_meta": tm, "sig": np.where(gl1, 1, np.where(gs1, -1, 0)).astype(np.int8),
            "exit_sig": flat_ex, "atr": atr, "warm": 250, "cut_hm": cut_hm,
        }
        gl2 = wgao & (ret_us >= 0.30 * d_atr) & (ret_us <= 1.5 * d_atr) & (c > vwap)
        gs2 = wgao & (ret_us <= -0.30 * d_atr) & (ret_us >= -1.5 * d_atr) & (c < vwap)
        preps["I5_GAO_MOD"][s] = {
            "tf_meta": tm, "sig": np.where(gl2, 1, np.where(gs2, -1, 0)).astype(np.int8),
            "exit_sig": flat_ex, "atr": atr, "warm": 250, "cut_hm": cut_hm,
        }

        # I6_VWAP_MR (exit at VWAP cross OR daily flat!)
        wmr = can_enter & (hhmm >= (1400 if is_gr else 900)) & (hhmm <= (1645 if is_gr else 1800)) & np.isfinite(d_chp) & (d_chp > 52.0)
        mrl = wmr & (c <= vwap - 2.2 * atr) & (clv > 0.25)
        mrs = wmr & (c >= vwap + 2.2 * atr) & (clv < -0.25)
        sig_mr = _first_per_day(day_id, np.where(mrl & ~mrs, 1, np.where(mrs & ~mrl, -1, 0)).astype(np.int8), True)
        ex_mr = np.where(
            hhmm >= cut_hm, 2,
            np.where((c >= vwap) & (c <= vwap), 2, np.where(c >= vwap, 1, np.where(c <= vwap, -1, 0))),
        ).astype(np.int8)
        preps["I6_VWAP_MR"][s] = {"tf_meta": tm, "sig": sig_mr, "exit_sig": ex_mr, "atr": atr, "warm": 250, "cut_hm": cut_hm}

    catalog: list[tuple[str, str, str, dict]] = [
        ("I1_ORB_US_B",     "I1_ORB_US",      "I1_ORB_VWAP", dict(sl_m=1.5, tp_m=0.0, hold_b=28, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("I1_ORB_US_L",     "I1_ORB_US",      "I1_ORB_VWAP", dict(sl_m=1.5, tp_m=0.0, hold_b=28, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=1, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("I1_ORB_LON_B",    "I1_ORB_LON",     "I1_ORB_VWAP", dict(sl_m=1.5, tp_m=0.0, hold_b=28, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("I1_ORB_LON_L",    "I1_ORB_LON",     "I1_ORB_VWAP", dict(sl_m=1.5, tp_m=0.0, hold_b=28, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=1, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("I2_VWAP_PB_B",    "I2_VWAP_PB",     "I2_VWAP_PB",  dict(sl_m=1.5, tp_m=0.0, hold_b=24, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("I2_VWAP_PB_L",    "I2_VWAP_PB",     "I2_VWAP_PB",  dict(sl_m=1.5, tp_m=0.0, hold_b=24, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=1, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("I3_SQZ_BO_B",     "I3_SQZ_BO",      "I3_SQUEEZE",  dict(sl_m=1.5, tp_m=0.0, hold_b=24, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("I3_SQZ_BO_L",     "I3_SQZ_BO",      "I3_SQUEEZE",  dict(sl_m=1.5, tp_m=0.0, hold_b=24, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=1, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("I4_SWEEP_PD_B",   "I4_SWEEP_PD",    "I4_LIQ_SWEEP",dict(sl_m=1.25, tp_m=2.5, hold_b=20, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("I4_SWEEP_ASIAN_B","I4_SWEEP_ASIAN", "I4_LIQ_SWEEP",dict(sl_m=1.25, tp_m=2.5, hold_b=20, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("I5_GAO_US_B",     "I5_GAO_US",      "I5_GAO_MOM",  dict(sl_m=1.5, tp_m=0.0, hold_b=14, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("I5_GAO_MOD_B",    "I5_GAO_MOD",     "I5_GAO_MOM",  dict(sl_m=1.5, tp_m=0.0, hold_b=14, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
        ("I6_VWAP_MR_B",    "I6_VWAP_MR",     "I6_VWAP_MR",  dict(sl_m=1.5, tp_m=0.0, hold_b=16, trail_mode=0, dmode=0, cap="fixed_start", rpct=25.0, fri_flat=True)),
    ]
    return preps, catalog


def sim_day_margin_one(
    prep: dict, m1: dict, sym: str, cfg: dict, start_ts: int, end_ts: int,
    slip_ticks: float = 0.0, return_trades: bool = False,
) -> dict:
    """Wrapper enforcing CLE/NGE start bounds and fri_flatten_hm cutoff."""
    eff_s = max(start_ts, SYM_MIN_START.get(sym, FULL_START))
    if eff_s >= end_ts:
        return {"trades": 0, "tr_h1": 0, "tr_h2": 0, "pf_full": 0.0, "pf_h1": 0.0, "pf_h2": 0.0,
                "pf_22_25": 0.0, "net_af": 0.0, "dpp_eff": 0.0, "margin_eff": AMP_OVN_MARGIN[sym], "trades_log": []}
    c2 = dict(cfg)
    if c2.pop("fri_flat", False):
        c2["fri_flatten_hm"] = int(prep.get("cut_hm", 2015))
    # Use day-margin-friendly start_bal_override for standalone edge testing only if high OVN margin
    # (portfolio sim_portfolio_v5 strictly verifies actual fill timestamps!).
    # Ensure CLE/PLE/SIE/NGE don't artificially skip standalone M15 trades on 5x day margin.
    sb = max(5.0 * AMP_DAY_MARGIN[sym], 10000.0)
    return l19a.sim_cand13_one(
        prep, m1, sym, c2, eff_s, end_ts, slip_ticks=slip_ticks,
        return_trades=return_trades, start_bal_override=sb,
    )


def daily_flat_fraction(trades: list[dict], sym: str) -> float:
    """Verify actual M1 fill timestamps close on same UTC day before AMP cutoff."""
    if not trades:
        return 0.0
    cutoff_hm = 1815 if sym in GRAINS else 2045
    ok = 0
    for t in trades:
        ets, xts = int(t["entry_ts"]), int(t["exit_ts"])
        if ets // 86400 == xts // 86400:
            hm = ((xts % 86400) // 3600) * 100 + ((xts % 3600) // 60)
            if hm <= cutoff_hm:
                ok += 1
    return ok / len(trades)


def eval_intraday_cell(sname: str, fam: str, s: str, prep: dict, m1: dict, cfg: dict) -> dict:
    user_lbl, live_sym, _, ovn_mg, fee, sector = mp.CAND13_SPECS[s]
    day_mg = AMP_DAY_MARGIN[s]
    h1_start = max(FULL_START, SYM_MIN_START.get(s, FULL_START))
    h1_0 = sim_day_margin_one(prep, m1, s, cfg, h1_start, H2_START, slip_ticks=0.0, return_trades=True)
    h1_2 = sim_day_margin_one(prep, m1, s, cfg, h1_start, H2_START, slip_ticks=2.0, return_trades=False)
    r0 = sim_day_margin_one(prep, m1, s, cfg, FULL_START, FULL_END, slip_ticks=0.0, return_trades=True)
    r2 = sim_day_margin_one(prep, m1, s, cfg, FULL_START, FULL_END, slip_ticks=2.0, return_trades=False)

    sl_h1 = [abs(t["entry_px"] - t["sl_init"]) * h1_0["dpp_eff"] + fee for t in h1_0["trades_log"]]
    med_sl_h1 = float(np.median(sl_h1)) if sl_h1 else 0.0
    p90_sl_h1 = float(np.percentile(sl_h1, 90)) if sl_h1 else 0.0
    dflat_pct = 100.0 * daily_flat_fraction(r0["trades_log"], s)

    y_net_0, y_net_2 = {}, {}
    y_cnt_0 = {}
    grn0 = grn2 = 0
    for y in YEARS:
        a, b = Y_BOUNDS[y]
        ry0 = sim_day_margin_one(prep, m1, s, cfg, a, b, slip_ticks=0.0, return_trades=False)
        ry2 = sim_day_margin_one(prep, m1, s, cfg, a, b, slip_ticks=2.0, return_trades=False)
        y_net_0[y] = float(ry0["net_af"])
        y_net_2[y] = float(ry2["net_af"])
        y_cnt_0[y] = int(ry0["trades"])
        if y_net_0[y] > 0.0: grn0 += 1
        if y_net_2[y] > 0.0: grn2 += 1

    h1_yrs = [2020, 2021] if s == "CLE" else [2017, 2018, 2019, 2020, 2021]
    h1_vals = np.array([y_net_0[y] for y in h1_yrs], dtype=np.float64)
    h1_grn0 = int(sum(1 for y in h1_yrs if y_net_0[y] > 0.0))
    h1_grn2 = int(sum(1 for y in h1_yrs if y_net_2[y] > 0.0))
    h1_act = int(sum(1 for y in h1_yrs if y_cnt_0[y] > 0))
    best_y = max(h1_yrs, key=lambda y: y_net_0[y])
    ex_best_net = float(sum(y_net_0[y] for y in h1_yrs if y != best_y))
    h1_tstat = float(h1_vals.mean() / max(h1_vals.std(), 1.0))

    tr_h1 = int(h1_0["trades"])
    pf_h1_0 = float(h1_0["pf_full"])
    pf_h1_2 = float(h1_2["pf_full"])
    if s == "CLE":
        pass_strict = int(
            tr_h1 >= 15 and pf_h1_0 >= 1.15 and pf_h1_2 >= 1.05
            and h1_act == 2 and h1_grn0 == 2 and ex_best_net > 0.0
        )
    else:
        pass_strict = int(
            tr_h1 >= 25 and pf_h1_0 >= 1.15 and pf_h1_2 >= 1.05
            and h1_act >= 4 and h1_grn0 >= 3 and ex_best_net > 0.0
        )
    pass_relaxed = int(
        tr_h1 >= (15 if s == "CLE" else 20) and pf_h1_0 >= 1.10 and pf_h1_2 >= 1.03
        and h1_grn0 >= (1 if s == "CLE" else 3)
    )

    row = {
        "source": "P17A_M15", "strat": sname, "family": fam,
        "root": s, "label": user_lbl, "live_sym": live_sym, "sector": sector,
        "day_mg": day_mg, "ovn_mg": ovn_mg, "fee": fee, "daily_flat_pct": dflat_pct,
        "tr_h1": tr_h1, "pf_h1_0t": pf_h1_0, "pf_h1_2t": pf_h1_2,
        "net_h1_0t": float(h1_0["net_af"]), "net_h1_2t": float(h1_2["net_af"]),
        "med_sl_h1_usd": med_sl_h1, "p90_sl_h1_usd": p90_sl_h1,
        "h1_green_yrs": h1_grn0, "h1_green_2t": h1_grn2, "h1_active_yrs": h1_act,
        "h1_ex_best_net": ex_best_net, "h1_tstat": h1_tstat,
        "tr_full": int(r0["trades"]), "tr_h2": int(r0["tr_h2"]),
        "pf_full_0t": float(r0["pf_full"]), "pf_full_2t": float(r2["pf_full"]),
        "pf_h2_0t": float(r0["pf_h2"]), "pf_h2_2t": float(r2["pf_h2"]),
        "pf_22_25": float(r0["pf_22_25"]),
        "net_full_0t": float(r0["net_af"]), "net_full_2t": float(r2["net_af"]),
        "green_yrs_0t": grn0, "green_yrs_2t": grn2,
        "pass_strict": pass_strict, "pass_relaxed": pass_relaxed,
    }
    for y in YEARS:
        row[f"y{y}"] = y_net_0[y]
        row[f"y{y}_2t"] = y_net_2[y]
    return row


def main():
    t0 = time.time()
    print(f"Building M15 causal frames & loading M1 caches for INTRA12: {INTRA12}", flush=True)
    M15 = build_m15_frames(INTRA12)
    m1_map = {s: mp.load_m1(s) for s in INTRA12}
    preps, catalog = build_m15_preps_and_catalog(M15, INTRA12)
    print(f"Built {len(catalog)} M15 strategies x {len(INTRA12)} symbols in {time.time() - t0:.1f}s", flush=True)

    rows = []
    for idx, (sname, pkey, fam, cfg) in enumerate(catalog, 1):
        for s in INTRA12:
            rows.append(eval_intraday_cell(sname, fam, s, preps[pkey][s], m1_map[s], cfg))
        print(f"  Evaluated {idx}/{len(catalog)}: {sname} ({time.time() - t0:.1f}s)", flush=True)

    df = pd.DataFrame(rows)
    df.to_csv(RES_DIR / "loop21a_m15_matrix.csv", index=False)
    shutil.copy2(RES_DIR / "loop21a_m15_matrix.csv", SCRATCH / "loop21a_m15_matrix.csv")

    surv = df[df["pass_strict"] == 1].sort_values(["h1_green_yrs", "h1_tstat"], ascending=[False, False]).copy()
    surv.to_csv(RES_DIR / "loop21a_m15_survivors.csv", index=False)
    shutil.copy2(RES_DIR / "loop21a_m15_survivors.csv", SCRATCH / "loop21a_m15_survivors.csv")

    print("\n=== 1. PHASE 17A (M15 DAILY-FLAT) H1->H2 OOS PERSISTENCE BY FAMILY ===")
    for gate in ["pass_relaxed", "pass_strict"]:
        sub = df[df[gate] == 1]
        ok = int((sub["pf_h2_2t"] >= 1.05).sum()) if not sub.empty else 0
        print(f"  {gate:<14} n={len(sub):>3} | H2_2t>=1.05={ok:>2}/{len(sub):<2} ({100*ok/max(len(sub),1):5.1f}%)")
    for fam, g in df.groupby("family"):
        sr = g[g["pass_strict"] == 1]
        ok = int((sr["pf_h2_2t"] >= 1.05).sum()) if not sr.empty else 0
        print(f"  {fam:<14} tot={len(g):>2} | strict_H1={len(sr):>2} | OOS_H2_2t>=1.05={ok:>2} | med_H1_all={g['pf_h1_0t'].median():.2f} med_H2_all={g['pf_h2_0t'].median():.2f} med_flat={g['daily_flat_pct'].median():.1f}%")

    print(f"\n=== 2. STRICT H1 SURVIVORS ({len(surv)} cells) ===")
    for _, r in surv.iterrows():
        ys = " ".join(f"{r[f'y{y}']:>+5.0f}" for y in YEARS)
        print(
            f"  {r['label']:<4}:{r['strat']:<16} TR1={int(r['tr_h1']):>3} H1={r['pf_h1_0t']:.2f}/{r['pf_h1_2t']:.2f} "
            f"H2={r['pf_h2_0t']:.2f}/{r['pf_h2_2t']:.2f} SL=${r['med_sl_h1_usd']:>4.0f} DM=${r['day_mg']:>4.0f} "
            f"FL={r['daily_flat_pct']:5.1f}% G10={int(r['green_yrs_0t']):>2}/10 | {ys}"
        )

    print("\n=== 3. NEAR-MISSES (pf_h1_2t>=1.02, tr_h1>=15, top 20 by h1_tstat) ===")
    nm = df[(df["pass_strict"] == 0) & (df["pf_h1_2t"] >= 1.02) & (df["tr_h1"] >= 15)].sort_values("h1_tstat", ascending=False).head(20)
    for _, r in nm.iterrows():
        print(
            f"  {r['label']:<4}:{r['strat']:<16} TR1={int(r['tr_h1']):>3} H1={r['pf_h1_0t']:.2f}/{r['pf_h1_2t']:.2f} "
            f"H2={r['pf_h2_0t']:.2f}/{r['pf_h2_2t']:.2f} SL=${r['med_sl_h1_usd']:>4.0f} H1G={int(r['h1_green_yrs'])} "
            f"exB=${r['h1_ex_best_net']:>+6.0f} FL={r['daily_flat_pct']:5.1f}% G10={int(r['green_yrs_0t']):>2}/10"
        )

    n_oos = int((surv["pf_h2_2t"] >= 1.05).sum()) if not surv.empty else 0
    print(f"\nPhase 17A complete in {time.time() - t0:.1f}s | strict_H1={len(surv)} | OOS H2_2t>=1.05={n_oos}")


if __name__ == "__main__":
    main()
