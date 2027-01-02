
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
    const int8_t*  m1_flat_arr,  // optional nullptr: 1=flatten+block entry, 2=block entry only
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

        if (m1_flat_arr != nullptr && m1_flat_arr[k] != 0) {
            i++;
            continue;
        }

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

            if (m1_flat_arr != nullptr && m1_flat_arr[k] == 1) {
                exit_ts = mts;
                exit_px = (d == 1) ? m1_o[k] : (m1_o[k] + msp);
                reason = 7; // EX_SIG (M1-exact America/Chicago daily flatten)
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
