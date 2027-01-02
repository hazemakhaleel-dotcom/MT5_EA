#!/usr/bin/env python3
"""Phase 13A: Deep Loss-Minimizing Exit Optimization on the Clean 6-Strategy REAL6 Shortlist.

Shortlist (6 uncorrelated keepers on physically-deliverable REAL6, live AMP overnight margins):
  1. S1_UNI    (unifies S1_L / S1_P11: H4->LTF causal trendline breakout)
  2. N3_P11    (H1 Asian-range -> NY breakout; 49.7% of losses were >=0.5R givebacks)
  3. W1_NY     (H1 Zarattini noise-area breakout; 34.1% of losses were >=0.5R givebacks)
  4. S3_NC     (D1->H1 Keltner dip sniper; 36.6% of losses were >=0.5R givebacks)
  5. W3a_LIM10 (D1 IBS<=0.15 dip-buyer; P90 winner MAE=0.71R, hard SL=91% of $ loss)
  6. S2_TRL    (H4 multi-touch S/R breakout; P90 winner MAE=0.42R)

Anti-overfitting discipline:
  - Stage 1 & 2 rank strictly on H1 (2017-2021) using compiled C++20 M1 Bid/Ask parity.
  - Stage 3 audits baseline + top 8 unique H1-ranked configs on FULL 2017-2026 Continuous +
    10 independent Fresh-Deposit calendar years + 2-tick adverse stop slippage.
  - Promotion requires OOS H2 (2022-2026) preservation, 2022-2025 >= 1.15, 2-tick slip >= 1.18,
    and genuine loss/DD improvement (else keep Phase 12 baseline honestly).
  - Causal 6x6 per-symbol matrix printed for all promoted P13 sleeves.

Outputs:
  research/results/loop13a_exit_opt_sweep.csv
  research/results/loop13a_sleeve_before_after.csv
  research/results/loop13a_promoted_configs.json
"""
from __future__ import annotations

import itertools
import json
import shutil
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

SCRIPT_DIR = Path(__file__).resolve().parent
RES_DIR = SCRIPT_DIR.parent / "results"
RES_DIR.mkdir(parents=True, exist_ok=True)
SCRATCH = Path("/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/a28681e4-da42-466d-b9ea-e84fa297e804/scratch")
sys.path.insert(0, str(SCRIPT_DIR))

import mt5_parity_engine as mp
import loop1_pvt_discovery as l1
import loop5_mtf_study as l5
import loop7a_sleeve_opt as l7a
import loop9b_m1_optimize_and_explore as l9b
import loop10_fresh_year_and_portfolio as l10
import loop11c_combined_upgrade as l11c
import loop12b_untried_opts as l12b
import sr_tl_lib as st

REAL6 = mp.DEFAULT_UNIVERSE
YEARS = l10.YEARS
Y_BOUNDS = l10.Y_BOUNDS
FULL_START = l10.FULL_START_TS
H2_START = Y_BOUNDS[2022][0]
FULL_END = l10.FULL_END_TS
MAX_SP_TICKS = 10.0
SP_MODE = "clean_median"


def _build_s1_sig(m: pd.DataFrame, vr_min: float = 0.0, sess: str = "ACT") -> np.ndarray:
    c = m["c"].to_numpy()
    cp = l9b._prev(c)
    hc, hatr, hs200 = m["h_c"].to_numpy(), m["h_atr"].to_numpy(), m["h_sma200"].to_numpy()
    tsup, tres = m["h_tl_sup_next"].to_numpy(), m["h_tl_res_next"].to_numpy()
    ha_ok = np.isfinite(hatr) & (hatr > 0)
    up = ha_ok & np.isfinite(tres) & np.isfinite(cp) & (cp <= tres + 0.15 * hatr) & (c > tres + 0.25 * hatr)
    dn = ha_ok & np.isfinite(tsup) & np.isfinite(cp) & (cp >= tsup - 0.15 * hatr) & (c < tsup - 0.25 * hatr)
    raw = np.where(up & ~dn, 1, np.where(dn & ~up, -1, 0)).astype(np.int8)
    gu, gd = np.isfinite(hs200) & (hc > hs200), np.isfinite(hs200) & (hc < hs200)
    sig = np.where(gu & (raw == 1), 1, np.where(gd & (raw == -1), -1, 0)).astype(np.int8)
    mask = l9b._sess_mask(m, sess) & l9b._valid_hct_mask(m)
    if vr_min > 0.0:
        vr = m["vr"].to_numpy(dtype=np.float64)
        mask &= np.isfinite(vr) & (vr >= vr_min)
    return np.where(mask, sig, 0).astype(np.int8)


def build_extra_s1_variants(F: dict, gmeta, preps: dict) -> dict[str, dict]:
    """Prepare the 4 S1 unification entry families on REAL6."""
    dmaps = {s: l1.load_daily_levels(s) for s in REAL6}
    h4_lr2 = {
        s: st.add_causal_trendlines(
            st.add_causal_sr_zones(l7a._add_extra_cols(l5.build_tf_frame(s, "H4", dmaps[s])), left=2, right=2),
            left=2, right=2,
        )
        for s in REAL6
    }
    h4_h1_lr2 = {
        s: l7a._attach_h_atrr(st.merge_h4_sr_tl_to_ltf(F["h1"][s], h4_lr2[s]), h4_lr2[s])
        for s in REAL6
    }
    out: dict[str, dict] = {}
    for vname, frames, vr_min, sess, warm in [
        ("M30_LR3_ACT",        F["h4_m30_lr3"], 0.0, "ACT",   490),
        ("M30_LR3_VR12_EUUS",  F["h4_m30_lr3"], 1.2, "EU_US", 490),
        ("H1_LR2_VR12_EUUS",   h4_h1_lr2,       1.2, "EU_US", 205),
        ("H1_LR3_VR12_EUUS",   F["h4_h1_lr3"],  1.2, "EU_US", 205),
    ]:
        vd = {}
        for s in REAL6:
            m = frames[s]
            vd[s] = {
                "tf_meta": gmeta(f"s1x_{vname}_{s}", m),
                "sig": _build_s1_sig(m, vr_min=vr_min, sess=sess),
                "atr": m["h_atr"].to_numpy(dtype=np.float64),
                "warm": warm,
                "df": m,
            }
        out[vname] = vd
    return out


def sim_one(prep: dict, m1: dict, sym: str, cfg: dict, start_ts: int, end_ts: int,
            return_trades: bool = False, slip_ticks: float = 0.0) -> dict:
    atr = prep["atr"]
    sig = prep["sig_chop"] if cfg.get("use_chop618") else prep["sig"]
    sl_arr = (cfg["sl_m"] * prep["sl_override"]) if cfg.get("use_rng") else (cfg["sl_m"] * atr)
    tp_arr = (cfg["tp_m"] * atr) if cfg.get("tp_m", 0.0) > 0.0 else None
    trl_mode = int(cfg.get("trail_mode", 0))
    return mp.sim_default_real6(
        prep["tf_meta"], m1, sym, sig, sl_arr, tp_arr,
        hold_bars=int(cfg["hold_b"]),
        risk_pct=float(cfg.get("rpct", 15.0)),
        sl_cap_mode=cfg.get("cap", "dynamic_eq"),
        spread_mode=SP_MODE,
        max_spread_ticks=MAX_SP_TICKS,
        trail_mode=trl_mode,
        be_trig_r=float(cfg.get("be_r", 0.0)),
        be_buf_ticks=1.0,
        trail_atr_mult=float(cfg.get("trl_m", 0.0)),
        trail_atr_arr=(atr if trl_mode == 3 else None),
        warmup_bars=int(prep["warm"]),
        dir_mode=int(cfg.get("dmode", 1)),
        exit_sig_arr=prep.get("exit_sig"),
        start_ts=start_ts,
        end_ts=end_ts,
        slip_stop_ticks=slip_ticks,
        stagn_bars=int(cfg.get("stagn_bars", 0)),
        stagn_min_r=float(cfg.get("stagn_min_r", 0.0)),
        fri_flatten_hm=int(cfg.get("fri_flatten_hm", 0)),
        limit_pb_sl_frac=float(cfg.get("limit_pb_sl_frac", 0.0)),
        limit_exp_min=int(cfg.get("limit_exp_min", 0)),
        step_trig_r=float(cfg.get("step_trig_r", 0.0)),
        step_sl_r=float(cfg.get("step_sl_r", 0.0)),
        early_cut_bars=int(cfg.get("early_cut_bars", 0)),
        early_cut_r=float(cfg.get("early_cut_r", 0.0)),
        decay_start_bars=int(cfg.get("decay_start_bars", 0)),
        decay_step_r=float(cfg.get("decay_step_r", 0.0)),
        r_trail_trig_r=float(cfg.get("r_trail_trig_r", 0.0)),
        r_trail_dist_r=float(cfg.get("r_trail_dist_r", 0.0)),
        return_trades=return_trades,
    )


def score_h1_fast(prep_map: dict, m1_map: dict, syms: list[str], cfg: dict) -> dict:
    """Strictly H1 (2017-2021) fast score with zero H2 look-ahead."""
    gp2 = gl2 = net = dd_sum = 0.0
    tr = sl_cnt = 0
    los_r = []
    los_u = []
    for s in syms:
        r = sim_one(prep_map[s], m1_map[s], s, cfg, FULL_START, H2_START, return_trades=True)
        tr += r["trades"]
        sl_cnt += r["exits_sl"]
        net += r["net_af"]
        dd_sum += r["eq_dd_usd"]
        dpp = r["dpp_eff"]
        for t in r["trades_log"]:
            p = t["pnl_af"]
            if p > 0:
                gp2 += p
            else:
                gl2 += -p
                r1 = abs(t["entry_px"] - t["sl_init"]) * dpp
                los_r.append(p / max(r1, 1e-9))
                los_u.append(p)
    pf_h1 = gp2 / gl2 if gl2 > 0 else (99.99 if gp2 > 0 else 0.0)
    avg_lr = float(np.mean(los_r)) if los_r else 0.0
    avg_lu = float(np.mean(los_u)) if los_u else 0.0
    ret_dd = net / max(dd_sum, 1.0)
    return {
        "h1_tr": tr, "h1_sl": sl_cnt, "h1_pf": pf_h1, "h1_net": net,
        "h1_dd_sum": dd_sum, "h1_ret_dd": ret_dd,
        "h1_avg_lr": avg_lr, "h1_avg_lu": avg_lu,
    }


def h1_rank_score(row: dict, base_h1_lr: float) -> float:
    """Balanced H1 ranking: rewards PF, Return/DD, and smaller average loss (no H2 data used!)."""
    pf_c = min(row["h1_pf"], 4.5)
    rdd_c = min(max(row["h1_ret_dd"], -2.0), 8.0)
    if row["h1_net"] <= 0 or pf_c < 1.05:
        return -10.0 + pf_c
    loss_bonus = 1.0 + 0.35 * max(-0.5, min(0.6, (row["h1_avg_lr"] - base_h1_lr)))
    return pf_c * (0.65 + 0.35 * max(rdd_c, 0.1)) * loss_bonus


def audit_full_fy(prep_map: dict, m1_map: dict, syms: list[str], cfg: dict, label: str) -> dict:
    """Full 2017-2026 Continuous + 10 Fresh-Deposit Years + loss KPIs + 2t slippage."""
    dep = mp.real6_deposit(syms)
    cl, cl2 = [], []
    yl = {y: [] for y in YEARS}
    for s in syms:
        live_sym, _, _, fee, _ = mp.REAL6_SPECS[s]
        r = sim_one(prep_map[s], m1_map[s], s, cfg, FULL_START, FULL_END, return_trades=True)
        for t in r["trades_log"]:
            t.update(symbol=s, live_symbol=live_sym, strat=label, margin_eff=r["margin_eff"], dpp_eff=r["dpp_eff"], rt_fee=fee)
        cl.extend(r["trades_log"])
        r2 = sim_one(prep_map[s], m1_map[s], s, cfg, FULL_START, FULL_END, return_trades=True, slip_ticks=2.0)
        for t in r2["trades_log"]:
            t.update(symbol=s, live_symbol=live_sym, strat=label, margin_eff=r2["margin_eff"], dpp_eff=r2["dpp_eff"], rt_fee=fee)
        cl2.extend(r2["trades_log"])
        for y in YEARS:
            ry = sim_one(prep_map[s], m1_map[s], s, cfg, *Y_BOUNDS[y], return_trades=True)
            for t in ry["trades_log"]:
                t.update(symbol=s, live_symbol=live_sym, strat=label, margin_eff=ry["margin_eff"], dpp_eff=ry["dpp_eff"], rt_fee=fee)
            yl[y].extend(ry["trades_log"])

    ev = l12b.eval_v2("AUDIT", label, cl, yl, m1_map, dep=dep)
    cp2 = l10.sim_shared_portfolio(cl2, m1_map, dep, 9.98)
    los_u = [t["pnl_af"] for t in cl if t["pnl_af"] <= 0]
    los_r = [t["pnl_af"] / max(abs(t["entry_px"] - t["sl_init"]) * t["dpp_eff"], 1e-9) for t in cl if t["pnl_af"] <= 0]
    win_u = [t["pnl_af"] for t in cl if t["pnl_af"] > 0]
    w5_cnt = max(1, int(0.05 * len(los_u))) if los_u else 0
    w5_sum = float(sum(sorted(los_u)[:w5_cnt])) if los_u else 0.0
    ev.update({
        "wr_pct": 100.0 * len(win_u) / max(len(cl), 1),
        "slip2t_pf": cp2["pf"],
        "slip2t_h2_pf": cp2["pf_h2"],
        "avg_win_usd": float(np.mean(win_u)) if win_u else 0.0,
        "avg_loss_usd": float(np.mean(los_u)) if los_u else 0.0,
        "avg_loss_r": float(np.mean(los_r)) if los_r else 0.0,
        "worst5_loss_usd": w5_sum,
        "total_loss_usd": float(sum(los_u)),
    })
    return ev


def cfg_tag(cfg: dict) -> str:
    parts = [cfg.get("entry_fam", ""), f"SL{cfg['sl_m']}"]
    if cfg.get("tp_m", 0) > 0:
        parts.append(f"TP{cfg['tp_m']}")
    parts.append(f"H{cfg['hold_b']}")
    if cfg.get("limit_pb_sl_frac", 0) > 0:
        parts.append(f"LIM{int(cfg['limit_pb_sl_frac']*100)}")
    if cfg.get("step_trig_r", 0) > 0:
        parts.append(f"STP{cfg['step_trig_r']}/{cfg['step_sl_r']}")
    if cfg.get("r_trail_trig_r", 0) > 0:
        parts.append(f"RTL{cfg['r_trail_trig_r']}/{cfg['r_trail_dist_r']}")
    elif cfg.get("trail_mode", 0) == 3:
        parts.append(f"BE{cfg.get('be_r',0)}_T{cfg.get('trl_m',0)}")
    if cfg.get("early_cut_bars", 0) > 0:
        parts.append(f"EC{cfg['early_cut_bars']}/{cfg['early_cut_r']}")
    if cfg.get("decay_start_bars", 0) > 0:
        parts.append(f"DC{cfg['decay_start_bars']}/{cfg['decay_step_r']}")
    if cfg.get("stagn_bars", 0) > 0:
        parts.append(f"SG{cfg['stagn_bars']}/{cfg['stagn_min_r']}")
    if cfg.get("fri_flatten_hm", 0) > 0:
        parts.append(f"FRI{cfg['fri_flatten_hm']}")
    if cfg.get("use_chop618"):
        parts.append("CHOP")
    if cfg.get("cap", "") == "fixed_start":
        parts.append(f"FIX{int(cfg.get('rpct',15))}")
    elif cfg.get("cap", "") == "none":
        parts.append("NC")
    else:
        parts.append(f"C{int(cfg.get('rpct',15))}")
    return "_".join(p for p in parts if p)


def _dedup_cfgs(cfgs: list[dict]) -> list[dict]:
    seen, out = set(), []
    for c in cfgs:
        k = json.dumps(c, sort_keys=True)
        if k not in seen:
            seen.add(k)
            out.append(c)
    return out


def optimize_sleeve(
    name: str,
    prep_lookup: dict[str, dict],  # entry_fam -> sym -> prep
    m1_map: dict,
    syms: list[str],
    base_cfg: dict,
    stage1_variants: list[dict],
    min_tr_frac: float = 0.60,
    ref_h2_floor: float | None = None,
    alt_ref_cfg: dict | None = None,
) -> tuple[list[dict], list[dict], dict, dict]:
    """Two-stage H1-only exit optimization -> Stage 3 full 10y fresh-year + 2t slippage audit."""
    t_s = time.time()
    base_p = prep_lookup[base_cfg["entry_fam"]]
    b_h1 = score_h1_fast(base_p, m1_map, syms, base_cfg)
    base_lr = b_h1["h1_avg_lr"]
    min_h1_tr = max(12, int(np.floor(b_h1["h1_tr"] * min_tr_frac)))

    # Stage 1: single-mechanism sweep
    s1_cfgs = _dedup_cfgs([base_cfg] + stage1_variants)
    sweep_rows: list[dict] = []
    fam_best: dict[str, list[tuple[float, dict]]] = {}

    for c in s1_cfgs:
        sc = score_h1_fast(prep_lookup[c["entry_fam"]], m1_map, syms, c)
        sc["h1_score"] = h1_rank_score(sc, base_lr) if sc["h1_tr"] >= min_h1_tr else -99.0
        tag = cfg_tag(c)
        row = {"sleeve": name, "stage": 1, "tag": tag, "group": c.get("_grp", "BASE"), **sc}
        sweep_rows.append(row)
        grp = c.get("_grp", "BASE")
        if grp != "BASE" and sc["h1_tr"] >= min_h1_tr and sc["h1_score"] > -10.0:
            fam_best.setdefault(grp, []).append((sc["h1_score"], c))

    # Stage 2: combine best H1 mechanisms across distinct groups (2-way & 3-way)
    top_by_grp: dict[str, list[dict]] = {}
    for g, lst in fam_best.items():
        lst.sort(key=lambda x: x[0], reverse=True)
        top_by_grp[g] = [x[1] for x in lst[:2]]

    s2_cands: list[dict] = []
    # Merge deltas from distinct mechanism groups against base_cfg
    def _delta(c: dict) -> dict:
        return {k: v for k, v in c.items() if k != "_grp" and base_cfg.get(k) != v}

    grps = sorted(top_by_grp.keys())
    clean_base = {k: v for k, v in base_cfg.items() if k != "_grp"}
    for g1, g2 in itertools.combinations(grps, 2):
        for c1 in top_by_grp[g1][:2]:
            for c2 in top_by_grp[g2][:2]:
                mc = dict(clean_base)
                mc.update(_delta(c1))
                mc.update(_delta(c2))
                s2_cands.append(mc)
    # 3-way using #1 from each group (capped cleanly)
    top1_grps = [(g, top_by_grp[g][0]) for g in grps if top_by_grp[g]]
    if len(top1_grps) >= 3:
        for (g1, c1), (g2, c2), (g3, c3) in itertools.combinations(top1_grps, 3):
            mc = dict(clean_base)
            mc.update(_delta(c1))
            mc.update(_delta(c2))
            mc.update(_delta(c3))
            s2_cands.append(mc)

    s2_cfgs = _dedup_cfgs(s2_cands)
    seen_s1 = {json.dumps({k: v for k, v in c.items() if k != "_grp"}, sort_keys=True) for c in s1_cfgs}
    s2_cfgs = [c for c in s2_cfgs if json.dumps(c, sort_keys=True) not in seen_s1]

    for c in s2_cfgs:
        sc = score_h1_fast(prep_lookup[c["entry_fam"]], m1_map, syms, c)
        sc["h1_score"] = h1_rank_score(sc, base_lr) if sc["h1_tr"] >= min_h1_tr else -99.0
        sweep_rows.append({"sleeve": name, "stage": 2, "tag": cfg_tag(c), "group": "COMBO", **sc})

    # Collect top 8 unique H1-ranked candidates for Stage 3 full 10y fresh-year audit
    cfg_by_tag: dict[str, dict] = {cfg_tag(clean_base): clean_base}
    for c in s1_cfgs:
        cc = {k: v for k, v in c.items() if k != "_grp"}
        cfg_by_tag[cfg_tag(cc)] = cc
    for c in s2_cfgs:
        cfg_by_tag[cfg_tag(c)] = c

    ranked = sorted([r for r in sweep_rows if r["h1_tr"] >= min_h1_tr], key=lambda r: r["h1_score"], reverse=True)
    top_tags = []
    for r in ranked:
        if r["tag"] not in top_tags and r["tag"] != cfg_tag(clean_base):
            top_tags.append(r["tag"])
        if len(top_tags) >= 10:
            break

    base_ev = audit_full_fy(base_p, m1_map, syms, clean_base, f"{name}_BASE")
    base_ev["sleeve"] = name
    base_ev["role"] = "BASE"
    base_ev["tag"] = cfg_tag(clean_base)
    base_ev["h1_score"] = round(h1_rank_score(b_h1, base_lr), 3)
    audits = [base_ev]

    if alt_ref_cfg is not None:
        ar = {k: v for k, v in alt_ref_cfg.items() if k != "_grp"}
        aev = audit_full_fy(prep_lookup[ar["entry_fam"]], m1_map, syms, ar, f"{name}_ALT_REF")
        aev["sleeve"] = name
        aev["role"] = "ALT_REF"
        aev["tag"] = cfg_tag(ar)
        aev["h1_score"] = 0.0
        audits.append(aev)

    h2_floor = ref_h2_floor if ref_h2_floor is not None else (base_ev["pf_h2"] - 0.03)
    promoted_cfg = dict(clean_base)
    promoted_ev = dict(base_ev)
    promoted_ev["role"] = "KEPT_BASE"

    for t in top_tags:
        cc = cfg_by_tag[t]
        ev = audit_full_fy(prep_lookup[cc["entry_fam"]], m1_map, syms, cc, f"{name}_C")
        ev["sleeve"] = name
        ev["role"] = "CAND"
        ev["tag"] = t
        ev["h1_score"] = next(r["h1_score"] for r in ranked if r["tag"] == t)
        audits.append(ev)

    # Apply strict anti-overfit promotion rule over H1-ordered candidates
    for ev in audits:
        if ev["role"] != "CAND":
            continue
        loss_imp = (
            ev["avg_loss_r"] > base_ev["avg_loss_r"] + 0.03
            or ev["avg_loss_usd"] > base_ev["avg_loss_usd"] * 0.90  # less negative (closer to 0)
            or ev["fy_ddu"] < base_ev["fy_ddu"] * 0.92
            or ev["fy_ddp"] < base_ev["fy_ddp"] - 1.5
            or (ev["grn"] > base_ev["grn"] and ev["fy_ddp"] <= base_ev["fy_ddp"] + 1.0)
        )
        ok_oos = (
            ev["pf_h2"] >= h2_floor
            and ev["pf_22_25"] >= 1.15
            and ev["slip2t_pf"] >= 1.18
            and ev["fy_gain"] >= base_ev["fy_gain"] * 0.70
            and ev["so"] == 0
            and loss_imp
        )
        if ok_oos:
            promoted_cfg = dict(cfg_by_tag[ev["tag"]])
            promoted_ev = dict(ev)
            promoted_ev["role"] = "PROMOTED"
            break

    print(f"\n[{name}] s1={len(s1_cfgs)} s2={len(s2_cfgs)} ({time.time()-t_s:.1f}s) | h2_floor={h2_floor:.2f}")
    for ev in [base_ev] + ([audits[1]] if alt_ref_cfg else []) + ([promoted_ev] if promoted_ev["role"] == "PROMOTED" else []):
        print(
            f"  {ev['role']:<9} {ev['tag']:<46} tr={int(ev['tr']):>4} PF={ev['pf_full']:.2f}({ev['pf_h1']:.2f}/{ev['pf_h2']:.2f}/{ev['pf_22_25']:.2f}) "
            f"2t={ev['slip2t_pf']:.2f} | AvgL=${ev['avg_loss_usd']:>6,.0f}({ev['avg_loss_r']:+.2f}R) W5=${ev['worst5_loss_usd']:>8,.0f} | "
            f"FY={ev['fy_gain']:+6.1f}%({ev['fy_avg']:+5.1f}%/y) B/W={ev['fy_bst']:+4.0f}/{ev['fy_wst']:+4.0f}% "
            f"DD=${ev['fy_ddu']:>6,.0f}/{ev['fy_ddp']:4.1f}% G={int(ev['grn']):>2}/10"
        )
    if promoted_ev["role"] != "PROMOTED":
        print("  -> No candidate passed all OOS + 2t + loss-cut gates; KEEPING BASELINE.")
        # Also show top 2 H1 candidates for transparency
        for ev in [e for e in audits if e["role"] == "CAND"][:2]:
            print(
                f"     (miss) {ev['tag']:<46} tr={int(ev['tr']):>4} PF={ev['pf_full']:.2f}({ev['pf_h1']:.2f}/{ev['pf_h2']:.2f}/{ev['pf_22_25']:.2f}) "
                f"2t={ev['slip2t_pf']:.2f} AvgL=${ev['avg_loss_usd']:>6,.0f}({ev['avg_loss_r']:+.2f}R) FY={ev['fy_gain']:+6.1f}% DD={ev['fy_ddp']:4.1f}% G={int(ev['grn']):>2}/10"
            )
    return sweep_rows, [base_ev, promoted_ev] + ([audits[1]] if alt_ref_cfg else []), promoted_cfg, promoted_ev


def _with(base: dict, grp: str, **kw) -> dict:
    d = dict(base)
    d.pop("_grp", None)
    d.update(kw)
    d["_grp"] = grp
    return d


def main():
    t0 = time.time()
    print(f"Loading REAL6={REAL6} frames, D1 CHOP14, M1 caches & S1 unification families...", flush=True)
    F = l7a.build_all_frames()
    l12b.build_d1_regime_cols(F)
    m1_map = {s: mp.load_m1(s) for s in REAL6}
    mc: dict = {}

    def gmeta(k: str, df: pd.DataFrame) -> dict:
        if k not in mc:
            mc[k] = mp.prep_tf_arrays(df)
        return mc[k]

    preps = l11c.build_all_preps(F, gmeta)
    s1_x = build_extra_s1_variants(F, gmeta, preps)

    # Attach causal D1 CHOP_618-masked sig_chop to S3_NC and W3a
    for fam, df_map in [("S3", F["d1_h1"]), ("W3a", F["d1"])]:
        for s in REAL6:
            g = l12b.build_d1_gate_mask(df_map[s], F["d1"][s], "CHOP_618")
            preps[fam][s]["sig_chop"] = np.where(g, preps[fam][s]["sig"], 0).astype(np.int8)

    all_sweep: list[dict] = []
    all_ba: list[dict] = []
    promoted: dict[str, dict] = {}
    print(f"Ready in {time.time()-t0:.1f}s\n", flush=True)

    # ── 1) S1 Unification (compare S1_P11 base + S1_L alt_ref -> 1 clean S1) ──
    s1_syms = ["GCE", "SIE", "CLE", "NGE", "ZSE"]
    s1_base = dict(entry_fam="H1_LR2_VR12_EUUS", sl_m=1.0, tp_m=0.0, hold_b=48, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=1, cap="fixed_start", rpct=25.0)
    s1_alt = dict(entry_fam="M30_LR3_ACT", sl_m=1.0, tp_m=0.0, hold_b=96, trail_mode=3, be_r=1.0, trl_m=1.5, dmode=1, cap="dynamic_eq", rpct=15.0)
    s1_s1 = (
        [_with(s1_base, "ENTRY", entry_fam=ef, hold_b=hb) for ef, hb in [
            ("M30_LR3_ACT", 96), ("M30_LR3_VR12_EUUS", 96), ("H1_LR3_VR12_EUUS", 48),
        ]]
        + [_with(s1_base, "CAP", cap=cp, rpct=rp) for cp, rp in [("dynamic_eq", 15.0), ("dynamic_eq", 25.0)]]
        + [_with(s1_base, "SL", sl_m=x) for x in (0.75, 0.85)]
        + [_with(s1_base, "STEP", step_trig_r=tr, step_sl_r=sr) for tr, sr in [(0.5, -0.25), (0.5, 0.0), (0.65, 0.0), (0.75, 0.0)]]
        + [_with(s1_base, "TRAIL", trail_mode=0, be_r=0.0, trl_m=0.0, r_trail_trig_r=rt, r_trail_dist_r=rd) for rt, rd in [(0.75, 0.65), (1.0, 0.75)]]
        + [_with(s1_base, "TRAIL", be_r=0.75, trl_m=1.25)]
        + [_with(s1_base, "ECUT", early_cut_bars=eb, early_cut_r=er) for eb, er in [(2, -0.50), (4, -0.40), (4, -0.50)]]
        + [_with(s1_base, "DECAY", decay_start_bars=db, decay_step_r=ds) for db, ds in [(6, 0.10), (12, 0.10)]]
        + [_with(s1_base, "STAGN", stagn_bars=sb, stagn_min_r=0.0) for sb in (12, 24)]
        + [_with(s1_base, "FRI", fri_flatten_hm=2045)]
    )
    sw, ba, pc, pev = optimize_sleeve("S1_UNI", s1_x, m1_map, s1_syms, s1_base, s1_s1,
                                      min_tr_frac=0.55, ref_h2_floor=1.25, alt_ref_cfg=s1_alt)
    all_sweep.extend(sw); all_ba.extend(ba)
    promoted["S1_UNI"] = {"cfg": pc, "syms": s1_syms, "prep_key": pc["entry_fam"]}

    # ── 2) N3_P11 (Asian->NY BO; 49.7% giveback losers!) ───────────────────────
    n3_syms = ["GCE", "SIE", "CLE", "NGE"]
    n3_base = dict(entry_fam="N3_P11", sl_m=0.50, tp_m=0.0, hold_b=12, trail_mode=0, be_r=0.0, trl_m=0.0, dmode=1, cap="dynamic_eq", rpct=25.0, use_rng=True)
    n3_s1 = (
        [_with(n3_base, "SL", sl_m=x) for x in (0.40, 0.45)]
        + [_with(n3_base, "HOLD", hold_b=hb) for hb in (10, 16)]
        + [_with(n3_base, "STEP", step_trig_r=tr, step_sl_r=sr) for tr, sr in [(0.4, -0.35), (0.5, -0.25), (0.5, -0.15), (0.5, 0.0), (0.65, -0.15), (0.65, 0.0), (0.75, 0.0)]]
        + [_with(n3_base, "TRAIL", r_trail_trig_r=rt, r_trail_dist_r=rd) for rt, rd in [(0.75, 0.60), (0.75, 0.75), (1.0, 0.65), (1.0, 0.80), (1.25, 0.75)]]
        + [_with(n3_base, "ECUT", early_cut_bars=eb, early_cut_r=er) for eb, er in [(1, -0.50), (2, -0.40), (2, -0.50), (3, -0.40)]]
        + [_with(n3_base, "DECAY", decay_start_bars=db, decay_step_r=ds) for db, ds in [(3, 0.15), (4, 0.20)]]
        + [_with(n3_base, "STAGN", stagn_bars=sb, stagn_min_r=sr) for sb, sr in [(4, 0.0), (6, 0.0), (6, 0.20)]]
        + [_with(n3_base, "FRI", fri_flatten_hm=2045)]
    )
    sw, ba, pc, pev = optimize_sleeve("N3_P11", {"N3_P11": preps["N3_P11"]}, m1_map, n3_syms, n3_base, n3_s1)
    all_sweep.extend(sw); all_ba.extend(ba)
    promoted["N3_P11"] = {"cfg": pc, "syms": n3_syms, "prep_key": "N3_P11"}

    # ── 3) W1_NY (Zarattini Noise-Area; 34.1% giveback losers!) ────────────────
    w1_syms = ["GCE", "NGE"]
    w1_base = dict(entry_fam="W1", sl_m=1.5, tp_m=0.0, hold_b=8, trail_mode=0, be_r=0.0, trl_m=0.0, dmode=1, cap="dynamic_eq", rpct=15.0)
    w1_s1 = (
        [_with(w1_base, "SL", sl_m=x) for x in (1.0, 1.25)]
        + [_with(w1_base, "HOLD", hold_b=hb) for hb in (6, 10)]
        + [_with(w1_base, "STEP", step_trig_r=tr, step_sl_r=sr) for tr, sr in [(0.4, -0.25), (0.5, -0.25), (0.5, 0.0), (0.65, 0.0), (0.75, 0.0)]]
        + [_with(w1_base, "TRAIL", r_trail_trig_r=rt, r_trail_dist_r=rd) for rt, rd in [(0.65, 0.55), (0.75, 0.65), (1.0, 0.65), (1.0, 0.80)]]
        + [_with(w1_base, "ECUT", early_cut_bars=eb, early_cut_r=er) for eb, er in [(1, -0.50), (2, -0.40), (2, -0.50)]]
        + [_with(w1_base, "DECAY", decay_start_bars=db, decay_step_r=ds) for db, ds in [(2, 0.20), (3, 0.20)]]
        + [_with(w1_base, "STAGN", stagn_bars=sb, stagn_min_r=sr) for sb, sr in [(3, 0.0), (4, 0.0), (4, 0.20)]]
        + [_with(w1_base, "FRI", fri_flatten_hm=2045)]
    )
    sw, ba, pc, pev = optimize_sleeve("W1_NY", {"W1": preps["W1"]}, m1_map, w1_syms, w1_base, w1_s1)
    all_sweep.extend(sw); all_ba.extend(ba)
    promoted["W1_NY"] = {"cfg": pc, "syms": w1_syms, "prep_key": "W1"}

    # ── 4) S3_NC (D1->H1 Dip Sniper; 36.6% giveback losers!) ───────────────────
    s3_syms = ["GCE", "SIE", "ZSE", "ZCE"]
    s3_base = dict(entry_fam="S3", sl_m=1.25, tp_m=2.0, hold_b=96, trail_mode=0, be_r=0.0, trl_m=0.0, dmode=1, cap="none", rpct=15.0)
    s3_s1 = (
        [_with(s3_base, "SL", sl_m=x) for x in (0.85, 1.0)]
        + [_with(s3_base, "TP", tp_m=x) for x in (1.5, 2.5)]
        + [_with(s3_base, "STEP", step_trig_r=tr, step_sl_r=sr) for tr, sr in [(0.5, -0.25), (0.5, 0.0), (0.65, 0.0), (0.75, 0.0)]]
        + [_with(s3_base, "TRAIL", r_trail_trig_r=rt, r_trail_dist_r=rd) for rt, rd in [(0.75, 0.55), (0.75, 0.70), (1.0, 0.60)]]
        + [_with(s3_base, "ECUT", early_cut_bars=eb, early_cut_r=er) for eb, er in [(12, -0.50), (24, -0.45), (24, -0.60)]]
        + [_with(s3_base, "DECAY", decay_start_bars=db, decay_step_r=ds) for db, ds in [(24, 0.05), (36, 0.05)]]
        + [_with(s3_base, "STAGN", stagn_bars=sb, stagn_min_r=0.0) for sb in (36, 48)]
        + [_with(s3_base, "CHOP", use_chop618=True)]
        + [_with(s3_base, "CAP", cap="fixed_start", rpct=25.0)]
    )
    sw, ba, pc, pev = optimize_sleeve("S3_NC", {"S3": preps["S3"]}, m1_map, s3_syms, s3_base, s3_s1)
    all_sweep.extend(sw); all_ba.extend(ba)
    promoted["S3_NC"] = {"cfg": pc, "syms": s3_syms, "prep_key": "S3"}

    # ── 5) W3a_LIM10 (D1 IBS Dip-Buyer; P90 winner MAE=0.71R!) ─────────────────
    w3_syms = ["GCE", "SIE", "CLE"]
    w3_base = dict(entry_fam="W3a", sl_m=1.5, tp_m=0.0, hold_b=10, trail_mode=0, be_r=0.0, trl_m=0.0, dmode=1, cap="none", rpct=15.0,
                   limit_pb_sl_frac=0.10, limit_exp_min=480)
    w3_s1 = (
        [_with(w3_base, "LIM", limit_pb_sl_frac=lf, limit_exp_min=le) for lf, le in [(0.0, 0), (0.15, 480)]]
        + [_with(w3_base, "SL", sl_m=x) for x in (0.9, 1.0, 1.15, 1.25)]
        + [_with(w3_base, "HOLD", hold_b=hb) for hb in (5, 7)]
        + [_with(w3_base, "STEP", step_trig_r=tr, step_sl_r=sr) for tr, sr in [(0.4, -0.25), (0.5, -0.25), (0.5, 0.0), (0.75, 0.0)]]
        + [_with(w3_base, "ECUT", early_cut_bars=eb, early_cut_r=er) for eb, er in [(1, -0.45), (1, -0.60), (2, -0.40), (2, -0.55)]]
        + [_with(w3_base, "DECAY", decay_start_bars=db, decay_step_r=ds) for db, ds in [(2, 0.15), (2, 0.20), (3, 0.20)]]
        + [_with(w3_base, "STAGN", stagn_bars=sb, stagn_min_r=0.0) for sb in (3, 4, 5)]
        + [_with(w3_base, "CHOP", use_chop618=True)]
    )
    sw, ba, pc, pev = optimize_sleeve("W3a_LIM10", {"W3a": preps["W3a"]}, m1_map, w3_syms, w3_base, w3_s1, min_tr_frac=0.60)
    all_sweep.extend(sw); all_ba.extend(ba)
    promoted["W3a_LIM10"] = {"cfg": pc, "syms": w3_syms, "prep_key": "W3a"}

    # ── 6) S2_TRL (H4 S/R Break; P90 winner MAE=0.42R!) ────────────────────────
    s2_syms = ["GCE", "SIE"]
    s2_base = dict(entry_fam="S2", sl_m=1.5, tp_m=0.0, hold_b=12, trail_mode=3, be_r=0.0, trl_m=1.0, dmode=0, cap="dynamic_eq", rpct=15.0)
    s2_s1 = (
        [_with(s2_base, "SL", sl_m=x) for x in (0.9, 1.0, 1.25)]
        + [_with(s2_base, "TRAIL", trl_m=tm) for tm in (0.75, 0.85, 1.25)]
        + [_with(s2_base, "HOLD", hold_b=hb) for hb in (8, 16)]
        + [_with(s2_base, "STEP", step_trig_r=tr, step_sl_r=0.0) for tr in (0.4, 0.5, 0.75)]
        + [_with(s2_base, "ECUT", early_cut_bars=eb, early_cut_r=er) for eb, er in [(1, -0.50), (2, -0.45)]]
        + [_with(s2_base, "DECAY", decay_start_bars=db, decay_step_r=ds) for db, ds in [(3, 0.15), (4, 0.20)]]
        + [_with(s2_base, "STAGN", stagn_bars=sb, stagn_min_r=0.0) for sb in (4, 6)]
        + [_with(s2_base, "FRI", fri_flatten_hm=2045)]
    )
    sw, ba, pc, pev = optimize_sleeve("S2_TRL", {"S2": preps["S2"]}, m1_map, s2_syms, s2_base, s2_s1)
    all_sweep.extend(sw); all_ba.extend(ba)
    promoted["S2_TRL"] = {"cfg": pc, "syms": s2_syms, "prep_key": "S2"}

    # ── Causal 6x6 Per-Symbol Matrix for Promoted P13 Sleeves ──────────────────
    print("\n=== CAUSAL 6x6 PER-SYMBOL MATRIX (PROMOTED P13 SLEEVES ACROSS ALL REAL6) ===")
    sym_audit: dict[str, dict] = {}
    for sn, info in promoted.items():
        pc = info["cfg"]
        pk = info["prep_key"]
        pmap = s1_x[pk] if sn == "S1_UNI" else preps[pk]
        row_bits = []
        sa = {}
        for s in REAL6:
            r1 = sim_one(pmap[s], m1_map[s], s, pc, FULL_START, H2_START)
            r2 = sim_one(pmap[s], m1_map[s], s, pc, H2_START, FULL_END)
            tot_net = r1["net_af"] + r2["net_af"]
            live = mp.REAL6_SPECS[s][0]
            sa[s] = {"h1_tr": r1["trades"], "h1_pf": r1["pf_full"], "h2_tr": r2["trades"], "h2_pf": r2["pf_full"], "net": tot_net}
            row_bits.append(f"{live}(H1:{r1['pf_full']:.2f}/{r1['trades']},H2:{r2['pf_full']:.2f},${tot_net/1000:+.1f}k)")
        sym_audit[sn] = sa
        print(f"  {sn:<10}: " + " | ".join(row_bits))

    # Save artifacts & mirror to scratch
    pd.DataFrame(all_sweep).to_csv(RES_DIR / "loop13a_exit_opt_sweep.csv", index=False)
    pd.DataFrame(all_ba).to_csv(RES_DIR / "loop13a_sleeve_before_after.csv", index=False)
    payload = {"promoted": promoted, "sym_audit": sym_audit}
    (RES_DIR / "loop13a_promoted_configs.json").write_text(json.dumps(payload, indent=2) + "\n")
    for fn in ["loop13a_exit_opt_sweep.csv", "loop13a_sleeve_before_after.csv", "loop13a_promoted_configs.json"]:
        shutil.copy2(RES_DIR / fn, SCRATCH / fn)
    shutil.copy2(Path(__file__), SCRATCH / Path(__file__).name)
    print(f"\nDONE loop13a ({len(all_sweep)} total sweep configs) in {time.time()-t0:.1f}s", flush=True)


if __name__ == "__main__":
    main()
