#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <tuple>
#include <unordered_map>
#include <utility>
#include <vector>

namespace fs = std::filesystem;

struct Bar {
    int64_t ts = 0;
    double o = 0, h = 0, l = 0, c = 0;
    int64_t tv = 0, rv = 0;
    int spread = 0;
};

// Howard Hinnant days_from_civil (UTC)
static int64_t days_from_civil(int y, unsigned m, unsigned d) {
    y -= (m <= 2);
    const int era = (y >= 0 ? y : y - 399) / 400;
    const unsigned yoe = static_cast<unsigned>(y - era * 400);
    const unsigned doy = (153 * (m + (m > 2 ? -3 : 9)) + 2) / 5 + d - 1;
    const unsigned doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    return static_cast<int64_t>(era) * 146097 + static_cast<int64_t>(doe) - 719468;
}

static void civil_from_days(int64_t z, int &y, unsigned &m, unsigned &d) {
    z += 719468;
    const int64_t era = (z >= 0 ? z : z - 146096) / 146097;
    const unsigned doe = static_cast<unsigned>(z - era * 146097);
    const unsigned yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    y = static_cast<int>(yoe) + static_cast<int>(era) * 400;
    const unsigned doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    const unsigned mp = (5 * doy + 2) / 153;
    d = doy - (153 * mp + 2) / 5 + 1;
    m = mp + (mp < 10 ? 3 : -9);
    y += (m <= 2);
}

static std::string fmt_ts(int64_t ts) {
    int64_t days = (ts >= 0) ? (ts / 86400) : ((ts - 86399) / 86400);
    int64_t rem = ts - days * 86400;
    int y; unsigned m, d;
    civil_from_days(days, y, m, d);
    int hh = static_cast<int>(rem / 3600);
    int mm = static_cast<int>((rem % 3600) / 60);
    int ss = static_cast<int>(rem % 60);
    char buf[32];
    std::snprintf(buf, sizeof(buf), "%04d-%02u-%02u %02d:%02d:%02d", y, m, d, hh, mm, ss);
    return std::string(buf);
}

static bool parse_ts(const char *s, int64_t &out) {
    int y = 0, mo = 0, da = 0, hh = 0, mm = 0, ss = 0;
    if (std::sscanf(s, "%d.%d.%d %d:%d:%d", &y, &mo, &da, &hh, &mm, &ss) != 6) {
        if (std::sscanf(s, "%d-%d-%d %d:%d:%d", &y, &mo, &da, &hh, &mm, &ss) != 6)
            return false;
    }
    if (y < 1970 || y > 2100 || mo < 1 || mo > 12 || da < 1 || da > 31) return false;
    out = days_from_civil(y, static_cast<unsigned>(mo), static_cast<unsigned>(da)) * 86400
          + hh * 3600 + mm * 60 + ss;
    return true;
}

static std::vector<Bar> load_m1_csv(const fs::path &p) {
    std::vector<Bar> out;
    std::ifstream in(p, std::ios::binary);
    if (!in) return out;
    std::string line;
    std::getline(in, line); // header
    out.reserve(65536);
    while (std::getline(in, line)) {
        if (!line.empty() && line.back() == '\r') line.pop_back();
        if (line.empty()) continue;
        // time,o,h,l,c,tv,rv,spread
        char *cur = line.data();
        char *c1 = std::strchr(cur, ',');
        if (!c1) continue;
        *c1 = '\0';
        Bar b;
        if (!parse_ts(cur, b.ts)) continue;
        char *endp = nullptr;
        b.o = std::strtod(c1 + 1, &endp); if (!endp || *endp != ',') continue;
        b.h = std::strtod(endp + 1, &endp); if (!endp || *endp != ',') continue;
        b.l = std::strtod(endp + 1, &endp); if (!endp || *endp != ',') continue;
        b.c = std::strtod(endp + 1, &endp); if (!endp || *endp != ',') continue;
        b.tv = std::strtoll(endp + 1, &endp, 10); if (!endp || *endp != ',') continue;
        b.rv = std::strtoll(endp + 1, &endp, 10); if (!endp || *endp != ',') continue;
        b.spread = static_cast<int>(std::strtol(endp + 1, &endp, 10));
        if (!std::isfinite(b.o) || !std::isfinite(b.h) || !std::isfinite(b.l) || !std::isfinite(b.c)) continue;
        if (b.o <= 0.0 || b.h <= 0.0 || b.l <= 0.0 || b.c <= 0.0) continue;
        if (b.h < std::max(b.o, b.c)) b.h = std::max(b.o, b.c);
        if (b.l > std::min(b.o, b.c)) b.l = std::min(b.o, b.c);
        if (!out.empty() && b.ts == out.back().ts) {
            out.back() = b;
        } else {
            out.push_back(b);
        }
    }
    if (!std::is_sorted(out.begin(), out.end(), [](const Bar &a, const Bar &b){ return a.ts < b.ts; })) {
        std::sort(out.begin(), out.end(), [](const Bar &a, const Bar &b){ return a.ts < b.ts; });
        std::vector<Bar> dedup;
        dedup.reserve(out.size());
        for (const auto &b : out) {
            if (!dedup.empty() && dedup.back().ts == b.ts) dedup.back() = b;
            else dedup.push_back(b);
        }
        out.swap(dedup);
    }
    return out;
}

static std::vector<Bar> resample(const std::vector<Bar> &m1, int64_t tf_sec) {
    if (tf_sec == 60) return m1;
    std::vector<Bar> out;
    out.reserve(m1.size() / std::max<int64_t>(1, tf_sec / 60) + 16);
    for (const auto &b : m1) {
        int64_t bts = (b.ts / tf_sec) * tf_sec;
        if (out.empty() || out.back().ts != bts) {
            Bar nb = b;
            nb.ts = bts;
            out.push_back(nb);
        } else {
            Bar &cur = out.back();
            if (b.h > cur.h) cur.h = b.h;
            if (b.l < cur.l) cur.l = b.l;
            cur.c = b.c;
            cur.tv += b.tv;
            cur.rv += b.rv;
            if (b.spread < cur.spread) cur.spread = b.spread;
        }
    }
    return out;
}

static void write_csv(const fs::path &p, const std::vector<Bar> &bars, const std::vector<std::string> *tags = nullptr) {
    fs::create_directories(p.parent_path());
    FILE *f = std::fopen(p.c_str(), "wb");
    if (!f) {
        std::cerr << "Failed to open " << p << "\n";
        return;
    }
    static char io_buf[1 << 18];
    std::setvbuf(f, io_buf, _IOFBF, sizeof(io_buf));
    if (tags)
        std::fputs("time,open,high,low,close,tick_volume,real_volume,spread,contract\n", f);
    else
        std::fputs("time,open,high,low,close,tick_volume,real_volume,spread\n", f);
    for (size_t i = 0; i < bars.size(); ++i) {
        const auto &b = bars[i];
        std::string ts = fmt_ts(b.ts);
        if (tags) {
            std::fprintf(f, "%s,%.8f,%.8f,%.8f,%.8f,%lld,%lld,%d,%s\n",
                         ts.c_str(), b.o, b.h, b.l, b.c,
                         static_cast<long long>(b.tv), static_cast<long long>(b.rv),
                         b.spread, (*tags)[i].c_str());
        } else {
            std::fprintf(f, "%s,%.8f,%.8f,%.8f,%.8f,%lld,%lld,%d\n",
                         ts.c_str(), b.o, b.h, b.l, b.c,
                         static_cast<long long>(b.tv), static_cast<long long>(b.rv),
                         b.spread);
        }
    }
    std::fclose(f);
}

static int month_code_num(char c) {
    switch (c) {
        case 'F': return 1;  case 'G': return 2;  case 'H': return 3;
        case 'J': return 4;  case 'K': return 5;  case 'M': return 6;
        case 'N': return 7;  case 'Q': return 8;  case 'U': return 9;
        case 'V': return 10; case 'X': return 11; case 'Z': return 12;
        default: return 0;
    }
}

static std::pair<int, int> parse_contract_ym(const std::string &sym, const std::string &root) {
    std::string rest = sym.substr(root.size());
    int m = month_code_num(rest[0]);
    std::string ystr = rest.substr(1);
    int y = std::stoi(ystr);
    if (ystr.size() == 1) y = 2010 + y;
    else y = 2000 + y;
    return {y, m};
}

struct ContractData {
    std::string sym;
    int year = 0, month = 0;
    std::vector<Bar> m1;
    std::unordered_map<int64_t, int64_t> day_vol;
    int64_t first_day = 0, last_day = 0;
};

struct RollEvent {
    int64_t roll_ts = 0;
    std::string from_sym;
    std::string to_sym;
    double from_close = 0;
    double to_close = 0;
    double diff = 0;       // to_close - from_close
    double cum_offset = 0; // additive offset applied to all bars BEFORE roll_ts
};

static double find_close_near(const std::vector<Bar> &bars, int64_t target_ts, int64_t max_dist_sec) {
    auto it = std::lower_bound(bars.begin(), bars.end(), target_ts,
                               [](const Bar &b, int64_t t){ return b.ts < t; });
    double best = NAN;
    int64_t best_d = max_dist_sec + 1;
    if (it != bars.end()) {
        int64_t d = std::llabs(it->ts - target_ts);
        if (d < best_d) { best_d = d; best = it->c; }
    }
    if (it != bars.begin()) {
        auto prev = std::prev(it);
        int64_t d = std::llabs(prev->ts - target_ts);
        if (d < best_d) { best_d = d; best = prev->c; }
    }
    return best;
}

int main(int argc, char **argv) {
    if (argc < 3) {
        std::cerr << "Usage: build_dataset <src_export_dir> <dst_root_dir>\n";
        return 1;
    }
    fs::path src_dir(argv[1]);
    fs::path dst_dir(argv[2]);

    const std::vector<std::pair<std::string, int64_t>> TFS = {
        {"M1", 60}, {"M5", 300}, {"M15", 900}, {"M30", 1800},
        {"H1", 3600}, {"H4", 14400}, {"D1", 86400}
    };

    // 1. Skip AMP native continuous feeds in ext6 builder
    const std::vector<std::pair<std::string, std::string>> NATIVE_CONT = {};
    std::cout << "=== AMP NATIVE CONTINUOUS ===\n";
    for (const auto &[src_sub, name] : NATIVE_CONT) {
        fs::path in_csv = src_dir / src_sub / ("CONT_" + name + "_M1.csv");
        if (!fs::exists(in_csv)) continue;
        auto m1 = load_m1_csv(in_csv);
        for (const auto &[tf_name, tf_sec] : TFS) {
            auto rb = resample(m1, tf_sec);
            write_csv(dst_dir / "amp_native_continuous" / name / (tf_name + ".csv"), rb);
        }
        std::cout << "NATIVE @" << name << ": M1=" << m1.size()
                  << " [" << fmt_ts(m1.front().ts) << " .. " << fmt_ts(m1.back().ts) << "]\n";
    }

    // 2. Process all 9 commodity roots: untouched individual contracts + volume-rolled back-adjusted continuous
    const std::vector<std::pair<std::string, std::string>> ROOTS = {
        {"TUA", "2-Year US Treasury Note / ZT (CBOT Globex)"},
        {"FVA", "5-Year US Treasury Note / ZF (CBOT Globex)"},
        {"TYA", "10-Year US Treasury Note / ZN (CBOT Globex)"},
        {"EEU", "E-mini Euro FX / E7 (CME Globex)"},
        {"EJY", "E-mini Japanese Yen / J7 (CME Globex)"},
        {"M6B", "Micro GBP/USD / M6B (CME Globex)"},
        {"JY6", "Japanese Yen Full / 6J (CME Globex)"}
    };

    std::ofstream manifest(dst_dir / "MANIFEST_EXT6.md");
    manifest << "# AMP Global (USA) MT5 — 6-Financial (Rates & FX) 10-Year Dataset (Option 2 Layout)\n\n";
    manifest << "Exported directly from `AMPGlobalUSA-Demo` (UTC+0 timestamps, real exchange volume in `real_volume`).\n\n";
    manifest << "## Folder Layout\n\n";
    manifest << "- `contracts/<ROOT>/<CONTRACT>/{M1,M5,M15,M30,H1,H4,D1}.csv` — **100% untouched individual futures contracts** (use for exact execution, SL/TP, margin, and per-contract backtesting).\n";
    manifest << "- `continuous_backadjusted/<ROOT>/{M1,M5,M15,M30,H1,H4,D1}.csv` + `roll_schedule.csv` — **volume-rolled Panama back-adjusted continuous series** (use for indicator warm-up across contract rolls and fast multi-year screening; `M1.csv` includes the `contract` column and `roll_schedule.csv` logs every roll timestamp and price adjustment).\n";
    manifest << "- `amp_native_continuous/{GCE,CLE,ZSE}/{M1..D1}.csv` — AMP's own server-provided `@GCE`, `@CLE`, and `@ZSE` continuous feeds for reference.\n\n";
    manifest << "## Dataset Summary\n\n";
    manifest << "| Root | Instrument | Contracts | Date Range (UTC) | Cont M1 Bars | Cont M15 Bars | Cont H1 Bars | Cont D1 Bars | Rolls |\n";
    manifest << "| :--- | :--- | ---: | :--- | ---: | ---: | ---: | ---: | ---: |\n";

    std::cout << "=== 6 FINANCIAL ROOTS (RATES & FX) ===\n";
    std::string only_roots = (argc >= 4) ? std::string(argv[3]) : "";
    for (const auto &[root, desc] : ROOTS) {
        if (!only_roots.empty() && only_roots.find(root) == std::string::npos) continue;
        fs::path rdir = src_dir / root;
        if (!fs::is_directory(rdir)) continue;

        std::vector<ContractData> contracts;
        for (const auto &ent : fs::directory_iterator(rdir)) {
            if (!ent.is_regular_file()) continue;
            std::string fn = ent.path().filename().string();
            const std::string suffix = "_M1.csv";
            if (fn.size() <= suffix.size() || fn.substr(fn.size() - suffix.size()) != suffix) continue;
            std::string sym = fn.substr(0, fn.size() - suffix.size());
            if (sym.rfind(root, 0) != 0) continue;

            ContractData cd;
            cd.sym = sym;
            auto [yr, mo] = parse_contract_ym(sym, root);
            cd.year = yr; cd.month = mo;
            cd.m1 = load_m1_csv(ent.path());
            if (root == "TUA") {
                std::vector<Bar> clean;
                clean.reserve(cd.m1.size());
                for (const auto &b : cd.m1) {
                    if (b.o >= 80.0 && b.h >= 80.0 && b.l >= 80.0 && b.c >= 80.0)
                        clean.push_back(b);
                }
                cd.m1.swap(clean);
            }
            if (cd.m1.empty()) continue;

            // Write untouched raw individual contract in all 7 timeframes
            for (const auto &[tf_name, tf_sec] : TFS) {
                auto rb = resample(cd.m1, tf_sec);
                write_csv(dst_dir / "contracts" / root / sym / (tf_name + ".csv"), rb);
            }

            // Build daily volume map for volume-based rollover
            for (const auto &b : cd.m1) {
                int64_t day = b.ts / 86400;
                int64_t v = (b.rv > 0 ? b.rv : 0);
                cd.day_vol[day] += v;
            }
            cd.first_day = cd.m1.front().ts / 86400;
            cd.last_day = cd.m1.back().ts / 86400;
            contracts.push_back(std::move(cd));
        }

        std::sort(contracts.begin(), contracts.end(), [](const ContractData &a, const ContractData &b) {
            if (a.year != b.year) return a.year < b.year;
            return a.month < b.month;
        });

        // Build ordered union of all trading days
        std::vector<int64_t> all_days;
        {
            std::map<int64_t, bool> dset;
            for (const auto &c : contracts)
                for (const auto &[d, _] : c.day_vol) dset[d] = true;
            for (const auto &[d, _] : dset) all_days.push_back(d);
        }

        if (contracts.empty() || all_days.empty()) continue;

        // Volume-based monotonic front-month schedule
        size_t cur = 0;
        // Start on highest-volume contract on day 0
        {
            int64_t d0 = all_days.front();
            int64_t best_v = -1;
            for (size_t i = 0; i < contracts.size(); ++i) {
                auto it = contracts[i].day_vol.find(d0);
                if (it != contracts[i].day_vol.end() && it->second > best_v) {
                    best_v = it->second;
                    cur = i;
                }
            }
        }

        struct Segment {
            size_t idx;
            int64_t start_day;
            int64_t end_day; // inclusive
        };
        std::vector<Segment> segs;
        segs.push_back({cur, all_days.front(), all_days.front()});

        size_t cand_next = cur;
        int cand_streak = 0;
        for (int64_t d : all_days) {
            int64_t v_cur = 0;
            auto itc = contracts[cur].day_vol.find(d);
            if (itc != contracts[cur].day_vol.end()) v_cur = itc->second;

            // Check next up to 4 chronological contracts for true liquid volume crossover
            size_t best_next = cur;
            int64_t best_v = v_cur;
            bool near_exp = (d >= contracts[cur].last_day - 2);
            for (size_t k = cur + 1; k < contracts.size() && k <= cur + 4; ++k) {
                auto itn = contracts[k].day_vol.find(d);
                if (itn == contracts[k].day_vol.end() || itn->second <= 0) continue;
                if (itn->second > best_v) {
                    best_v = itn->second;
                    best_next = k;
                }
            }
            bool do_roll = false;
            if (best_next != cur) {
                if (near_exp) {
                    do_roll = true;
                } else if (v_cur == 0 && best_v >= 10) {
                    if (cand_next == best_next) cand_streak++;
                    else { cand_next = best_next; cand_streak = 1; }
                    if (cand_streak >= 2) do_roll = true;
                } else if (best_v > v_cur && best_v >= 20) {
                    if (cand_next == best_next) cand_streak++;
                    else { cand_next = best_next; cand_streak = 1; }
                    if (cand_streak >= 2) do_roll = true;
                } else {
                    cand_next = cur; cand_streak = 0;
                }
            } else {
                cand_next = cur; cand_streak = 0;
            }
            if (do_roll) {
                cur = best_next;
                cand_next = cur;
                cand_streak = 0;
                segs.push_back({cur, d, d});
            } else {
                segs.back().end_day = d;
            }
        }

        // Compute roll adjustments between consecutive segments (Panama additive, anchored at latest contract = 0)
        std::vector<RollEvent> rolls;
        std::vector<double> seg_offset(segs.size(), 0.0);
        for (size_t s = 0; s + 1 < segs.size(); ++s) {
            const auto &c_from = contracts[segs[s].idx];
            const auto &c_to = contracts[segs[s + 1].idx];
            int64_t roll_day_ts = segs[s + 1].start_day * 86400;

            // Find first bar of c_to on or after roll_day_ts
            auto it_to = std::lower_bound(c_to.m1.begin(), c_to.m1.end(), roll_day_ts,
                                          [](const Bar &b, int64_t t){ return b.ts < t; });
            int64_t rts = (it_to != c_to.m1.end()) ? it_to->ts : roll_day_ts;
            double to_px = (it_to != c_to.m1.end()) ? it_to->c : c_to.m1.front().c;
            double from_px = find_close_near(c_from.m1, rts, 7 * 86400);
            if (!std::isfinite(from_px)) from_px = c_from.m1.back().c;

            RollEvent re;
            re.roll_ts = rts;
            re.from_sym = c_from.sym;
            re.to_sym = c_to.sym;
            re.from_close = from_px;
            re.to_close = to_px;
            re.diff = to_px - from_px;
            rolls.push_back(re);
        }
        // Backward cumulative offset so newest segment has offset 0.0
        for (int s = static_cast<int>(segs.size()) - 2; s >= 0; --s) {
            seg_offset[s] = seg_offset[s + 1] + rolls[s].diff;
            rolls[s].cum_offset = seg_offset[s];
        }

        // Assemble back-adjusted M1 series
        std::vector<Bar> cont_m1;
        std::vector<std::string> cont_tags;
        cont_m1.reserve(3000000);
        cont_tags.reserve(3000000);
        for (size_t s = 0; s < segs.size(); ++s) {
            const auto &cd = contracts[segs[s].idx];
            int64_t t_min = (s == 0) ? 0 : rolls[s - 1].roll_ts;
            int64_t t_max = (s + 1 < segs.size()) ? rolls[s].roll_ts : INT64_MAX;
            double off = seg_offset[s];
            auto it = std::lower_bound(cd.m1.begin(), cd.m1.end(), t_min,
                                       [](const Bar &b, int64_t t){ return b.ts < t; });
            for (; it != cd.m1.end() && it->ts < t_max; ++it) {
                Bar b = *it;
                b.o += off; b.h += off; b.l += off; b.c += off;
                if (!cont_m1.empty() && b.ts <= cont_m1.back().ts) continue;
                cont_m1.push_back(b);
                cont_tags.push_back(cd.sym);
            }
        }

        // Write roll_schedule.csv
        fs::path cdir = dst_dir / "continuous_backadjusted" / root;
        fs::create_directories(cdir);
        {
            std::ofstream rf(cdir / "roll_schedule.csv");
            rf << "roll_time,from_contract,to_contract,from_close,to_close,price_diff,cum_offset_before_roll\n";
            for (const auto &re : rolls) {
                char buf[256];
                std::snprintf(buf, sizeof(buf), "%s,%s,%s,%.8f,%.8f,%.8f,%.8f\n",
                              fmt_ts(re.roll_ts).c_str(), re.from_sym.c_str(), re.to_sym.c_str(),
                              re.from_close, re.to_close, re.diff, re.cum_offset);
                rf << buf;
            }
        }

        // Write back-adjusted M1 (with contract column) and resampled M5..D1
        std::map<std::string, size_t> tf_counts;
        for (const auto &[tf_name, tf_sec] : TFS) {
            if (tf_sec == 60) {
                write_csv(cdir / "M1.csv", cont_m1, &cont_tags);
                tf_counts[tf_name] = cont_m1.size();
            } else {
                auto rb = resample(cont_m1, tf_sec);
                write_csv(cdir / (tf_name + ".csv"), rb);
                tf_counts[tf_name] = rb.size();
            }
        }

        std::string dr = fmt_ts(cont_m1.front().ts).substr(0, 10) + " .. " + fmt_ts(cont_m1.back().ts).substr(0, 10);
        std::cout << root << " (" << contracts.size() << " contracts, " << rolls.size() << " rolls): "
                  << dr << " | M1=" << tf_counts["M1"]
                  << " M15=" << tf_counts["M15"]
                  << " H1=" << tf_counts["H1"]
                  << " D1=" << tf_counts["D1"] << "\n";

        manifest << "| **" << root << "** | " << desc << " | " << contracts.size()
                 << " | " << dr << " | " << tf_counts["M1"]
                 << " | " << tf_counts["M15"]
                 << " | " << tf_counts["H1"]
                 << " | " << tf_counts["D1"]
                 << " | " << rolls.size() << " |\n";
    }
    
    manifest.close();
    return 0;
}
