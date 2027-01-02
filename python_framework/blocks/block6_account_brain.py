"""Block 6 — The Account Brain (V2.4c): 3-Zone sizing, Universal Soft Brake & 5-cap clamp-to-fit."""
from __future__ import annotations

import math
from typing import Any

import pandas as pd

from ..core.data_loader import CT_TZ, GRAINS, is_trade_same_day_flat_ct
from .contracts import (
    AccountBrainConfig,
    BaseAccountBrain,
    PortfolioResult,
    Sector,
    SymbolProfile,
)


def compute_three_zone_qty(
    equity: float,
    stop_risk_usd: float,
    unit_margin_usd: float,
    med_stop_usd: float,
    is_fast_lane: bool,
    brake_on: bool,
    micro_ceiling: int,
    cfg: AccountBrainConfig,
) -> tuple[int, str]:
    """Pure V2.4c 3-Zone sizing helper aligned 1:1 with MQL5 Risk_BuildOrderWithMeta (SM_ThreeZone)."""
    if not (math.isfinite(equity) and equity > 0.0 and math.isfinite(stop_risk_usd) and stop_risk_usd > 0.0):
        return 0, "invalid_risk"
    cap_pct = cfg.fast_stop_cap_pct if is_fast_lane else cfg.slow_stop_cap_pct
    if cap_pct > 0.0:
        cap_usd = equity * (cap_pct / 100.0)
        if stop_risk_usd > cap_usd + 1e-9:
            return 0, "single_risk_cap"

    tgt_usd = equity * (cfg.target_risk_pct / 100.0)
    if stop_risk_usd > tgt_usd:
        raw_qty = 1
    else:
        floor_usd = max(cfg.risk_floor_mult * med_stop_usd, 1e-9)
        ideal = tgt_usd / max(stop_risk_usd, floor_usd)
        if cfg.round_nearest_integer:
            raw_qty = max(1, int(math.floor(ideal + 0.5)))
        else:
            raw_qty = max(1, int(math.floor(ideal + 1e-12)))

    qty = min(raw_qty, micro_ceiling) if micro_ceiling > 0 else raw_qty
    if cfg.pos_margin_cap_pct > 0.0 and unit_margin_usd > 0.0:
        max_by_pos_mg = max(1, int(math.floor(((cfg.pos_margin_cap_pct / 100.0) * equity) / unit_margin_usd)))
        qty = min(qty, max_by_pos_mg)
    if brake_on:
        qty = max(1, qty // 2)
    return qty, ""


class V24cAccountBrain(BaseAccountBrain):
    """Exact V2.4c portfolio-layer Account Brain (Section 14.2A)."""

    def simulate_portfolio(
        self,
        trades: list[dict[str, Any]],
        profiles: dict[str, SymbolProfile],
        cfg: AccountBrainConfig,
        span_yrs: float,
        med_stop_map: dict[tuple[str, str], float] | None = None,
    ) -> PortfolioResult:
        if cfg.crisis_mode not in ("none", "cond_highvol", "full_10y"):
            raise ValueError(f"Unsupported crisis_mode: {cfg.crisis_mode!r}")
        med_stop_map = med_stop_map or {}

        def _prio(t: dict[str, Any]) -> int:
            se = str(t.get("sub_edge", ""))
            if se in cfg.priority_order:
                return int(cfg.priority_order[se])
            return 10 if int(t.get("is_dflat_cfg", 0)) == 0 else 20

        ordered = sorted(
            trades,
            key=lambda x: (int(x["entry_ts"]), _prio(x), str(x["symbol"]), str(x.get("cfg_id", ""))),
        )

        active: list[dict[str, Any]] = []
        accepted: list[dict[str, Any]] = []
        eq = float(cfg.start_bal)
        peak_eq = eq
        min_eq = eq
        max_dd_usd = 0.0
        max_dd_pct = 0.0
        day_start_eq = eq
        last_ct_day: int | None = None

        brake_on = False
        soft_brake_trips = 0
        daily_locked_day: int | None = None
        daily_kill_trips = 0
        emerg_killed = False
        emerg_trips = 0
        clamped_trades = 0
        skip_counts: dict[str, int] = {}
        peak_margin_pct = 0.0
        qty_sum = 0

        def _bump(reason: str) -> None:
            skip_counts[reason] = skip_counts.get(reason, 0) + 1

        def _ct_day(ts_val: int) -> int:
            d = pd.Timestamp(int(ts_val), unit="s", tz="UTC").tz_convert(CT_TZ)
            return d.year * 10000 + d.month * 100 + d.day

        def _update_dd(cd: int) -> None:
            nonlocal peak_eq, min_eq, max_dd_usd, max_dd_pct
            nonlocal brake_on, soft_brake_trips, daily_locked_day, daily_kill_trips, emerg_killed, emerg_trips
            if eq > peak_eq:
                peak_eq = eq
            if eq < min_eq:
                min_eq = eq
            dd_u = peak_eq - eq
            dd_p = (100.0 * dd_u / peak_eq) if peak_eq > 0 else 0.0
            if dd_u > max_dd_usd:
                max_dd_usd = dd_u
            if dd_p > max_dd_pct:
                max_dd_pct = dd_p
            d_dd = (100.0 * max(0.0, day_start_eq - eq) / day_start_eq) if day_start_eq > 0 else 0.0

            if cfg.soft_dd_pct > 0.0:
                if (not brake_on) and dd_p >= cfg.soft_dd_pct:
                    brake_on = True
                    soft_brake_trips += 1
                elif brake_on and dd_p <= cfg.soft_reset_pct:
                    brake_on = False
            if cfg.hard_daily_pct > 0.0 and daily_locked_day != cd and d_dd >= cfg.hard_daily_pct:
                daily_locked_day = cd
                daily_kill_trips += 1
            if cfg.emergency_kill_pct > 0.0 and (not emerg_killed) and dd_p >= cfg.emergency_kill_pct:
                emerg_killed = True
                emerg_trips += 1

        def _close_up_to(ts_limit: int) -> None:
            nonlocal active, eq, day_start_eq, last_ct_day
            closing = [a for a in active if a["exit_ts"] <= ts_limit]
            if not closing:
                return
            closing.sort(key=lambda a: a["exit_ts"])
            active = [a for a in active if a["exit_ts"] > ts_limit]
            for a in closing:
                cd = _ct_day(a["exit_ts"])
                if last_ct_day is None or cd > last_ct_day:
                    day_start_eq = eq
                    last_ct_day = cd
                eq += a["pnl_scaled"]
                _update_dd(cd)

        for t in ordered:
            ets = int(t["entry_ts"])
            _close_up_to(ets)
            cd = _ct_day(ets)
            if last_ct_day is None or cd > last_ct_day:
                day_start_eq = eq
                last_ct_day = cd
            _update_dd(cd)

            if emerg_killed:
                _bump("emergency_kill")
                continue
            if daily_locked_day == cd:
                _bump("daily_kill")
                continue

            sym = str(t["symbol"])
            prof = profiles[sym]
            is_fast = bool(t.get("is_dflat_cfg", 1 if prof.is_day_flat else 0))
            d_dir = int(t["dir"])

            if sum(1 for a in active if a["symbol"] == sym) >= cfg.max_per_sym:
                _bump("per_sym")
                continue
            is_ag = (prof.sector == Sector.GRAINS) or (sym in GRAINS)
            if is_ag and cfg.max_ag_open_trades > 0:
                if sum(1 for a in active if a["is_ag"]) >= cfg.max_ag_open_trades:
                    _bump("ag_max_open")
                    continue

            use_df = is_fast and is_trade_same_day_flat_ct(sym, ets, int(t["exit_ts"]))
            mg_1 = float(prof.day_margin_usd if use_df else prof.ovn_margin_usd)
            if use_df and eq > 100000.0:
                mg_1 *= 2.0
            if cfg.crisis_mode == "full_10y" or (cfg.crisis_mode == "cond_highvol" and bool(t.get("high_vol", False))):
                mg_1 *= 2.0 if use_df else 1.25

            dpp = float(t.get("dpp_eff", prof.dpp_eff))
            rt_fee = float(t.get("rt_fee", prof.rt_fee_usd))
            stop_risk_usd = abs(float(t["entry_px"]) - float(t["sl_init"])) * dpp + rt_fee
            cfg_key = str(t.get("cfg_id") or t.get("sub_edge", ""))
            med_sl = float(med_stop_map.get((sym, cfg_key), stop_risk_usd))

            qty, skip_r = compute_three_zone_qty(
                equity=eq,
                stop_risk_usd=stop_risk_usd,
                unit_margin_usd=mg_1,
                med_stop_usd=med_sl,
                is_fast_lane=is_fast,
                brake_on=brake_on,
                micro_ceiling=prof.micro_ceiling,
                cfg=cfg,
            )
            if qty <= 0:
                _bump(skip_r)
                continue

            pre_clamp = qty
            cap_pct = cfg.fast_stop_cap_pct if is_fast else cfg.slow_stop_cap_pct
            cap_usd = (eq * (cap_pct / 100.0)) if cap_pct > 0.0 else 0.0
            used_mg = sum(a["mg_scaled"] for a in active)
            open_rk = sum(a["risk_scaled"] for a in active)
            fx_same_rk = sum(a["risk_scaled"] for a in active if a["usd_fx_dir"] != 0 and a["usd_fx_dir"] * a["dir"] == prof.usd_fx_dir * d_dir) if prof.usd_fx_dir != 0 else 0.0
            ag_rk = sum(a["risk_scaled"] for a in active if a["is_ag"]) if is_ag else 0.0

            mg_lim = eq * (cfg.max_margin_pct / 100.0)
            rk_lim = eq * (cfg.max_open_risk_pct / 100.0)
            fx_lim = eq * (cfg.max_fx_same_dir_risk_pct / 100.0)
            ag_lim = eq * (cfg.max_ag_open_risk_pct / 100.0)

            block_reason = ""
            while qty >= 1:
                q_rk = qty * stop_risk_usd
                if cap_pct > 0.0 and q_rk > cap_usd + 1e-9:
                    block_reason = "multi_single_risk_cap"
                    qty -= 1
                    continue
                if cfg.max_margin_pct > 0.0 and mg_1 > 0.0 and (used_mg + qty * mg_1) > mg_lim + 1e-9:
                    block_reason = "margin_cap"
                    qty -= 1
                    continue
                if cfg.max_open_risk_pct > 0.0 and (open_rk + q_rk) > rk_lim + 1e-9:
                    block_reason = "open_risk_cap"
                    qty -= 1
                    continue
                if prof.usd_fx_dir != 0 and cfg.max_fx_same_dir_risk_pct > 0.0 and (fx_same_rk + q_rk) > fx_lim + 1e-9:
                    block_reason = "usd_fx_cap"
                    qty -= 1
                    continue
                if is_ag and cfg.max_ag_open_risk_pct > 0.0 and (ag_rk + q_rk) > ag_lim + 1e-9:
                    block_reason = "ag_risk_cap"
                    qty -= 1
                    continue
                break

            if qty <= 0:
                _bump(block_reason or "cap_skip")
                continue
            if qty < pre_clamp:
                clamped_trades += 1

            mg_scaled = qty * mg_1
            if eq > 0:
                peak_margin_pct = max(peak_margin_pct, 100.0 * (used_mg + mg_scaled) / eq)
            rec = dict(t)
            rec["qty"] = int(qty)
            rec["pnl_scaled"] = float(t["pnl_af"]) * qty
            rec["mg_scaled"] = mg_scaled
            rec["risk_scaled"] = qty * stop_risk_usd
            rec["is_ag"] = is_ag
            rec["usd_fx_dir"] = prof.usd_fx_dir
            rec["brake_on"] = brake_on
            active.append(rec)
            accepted.append(rec)
            qty_sum += qty

        _close_up_to(10**15)
        gp = sum(a["pnl_scaled"] for a in accepted if a["pnl_scaled"] > 0)
        gl = sum(-a["pnl_scaled"] for a in accepted if a["pnl_scaled"] <= 0)
        wins = sum(1 for a in accepted if a["pnl_scaled"] > 0)
        pf = (gp / gl) if gl > 1e-12 else (99.99 if gp > 1e-12 else 0.0)
        stopout = 1 if min_eq <= 0.0 else 0
        yrs = max(0.25, float(span_yrs))
        cagr_pct = ((eq / cfg.start_bal) ** (1.0 / yrs) - 1.0) * 100.0 if (eq > 0 and cfg.start_bal > 0) else -100.0

        return PortfolioResult(
            start_bal=float(cfg.start_bal),
            end_eq=float(eq),
            net_pnl=float(eq - cfg.start_bal),
            cagr_pct=float(cagr_pct),
            pf=float(pf),
            trades=len(accepted),
            wins=wins,
            max_dd_usd=float(max_dd_usd),
            max_dd_pct=float(max_dd_pct),
            min_eq=float(min_eq),
            stopout=stopout,
            soft_brake_trips=soft_brake_trips,
            daily_kill_trips=daily_kill_trips,
            emerg_trips=emerg_trips,
            clamped_trades=clamped_trades,
            skip_counts=skip_counts,
            accepted_trades=accepted,
            peak_margin_pct=float(peak_margin_pct),
            avg_qty=(qty_sum / len(accepted)) if accepted else 0.0,
        )
