#!/usr/bin/env python3
"""
SHATrade v4.0 Headless Verification, 2-Bucket Portability, E2E Stress & MTF Backtest Runner.
Runs:
  1. Strict DAG + Bucket 1 Portability Gate (zero MT5 leaks in Core/ & Strategies/)
  2. All 5 MQL5 test scripts compiled against tests/mql5_shim.hpp
  3. 33 E2E Kernel stress, regression & portability scenarios (incl. mock adapter swap, IStrategy hot-swap, coexistence)
  4. 9 real historical FX backtests across M1, M15, H1, H4, D1 (EURUSD, GBPUSD, USDJPY)
"""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHIM = Path(__file__).resolve().parent / "mql5_shim.hpp"
DATA_DIR = Path(__file__).resolve().parent / "data"

LAYERS = {
    "Shared": 0,
    "Platform": 1,
    "State": 2,
    "MarketPlatform": 2,
    "Signals": 3,
    "Risk": 3,
    "Execution": 3,
    "Portfolio": 4,
    "PositionManager": 4,
    "Kernel": 5,
}

STRATEGY_ALLOWED_CORE = {"Shared", "MarketPlatform", "Signals"}

DTO_NAMES = (
    "Bar|TradeEvent|SymbolMeta|TickInfo|MarketSnapshot|EntrySignal|ExitAdvice|PositionInfo|"
    "OrderInfo|SendRequest|SendResult|DealInfo|StateConfig|Telemetry|"
    "MarketConfig|RiskContext|SizingDecision|OrderIntent|ExecPolicy|"
    "ExecRequest|ExecReport|DeferredBracket|ReconcileReport|PortfolioState|"
    "PortfolioDecision|PMTrailConfig|PMConfig|PMPositionTrack|PMTrailDecision|"
    "PMStepResult|KernelConfig|KernelContext|EMACrossConfig|MaxHoldConfig|RetInfo"
)

static_errors = []


def sfail(msg):
    static_errors.append(msg)
    print(f"[STATIC FAIL] {msg}")


def gather_files():
    return sorted(list((ROOT / "SHATrade").rglob("*.mqh")) + list((ROOT / "SHATrade").rglob("*.mq5")))


def strip_comments(text):
    text = re.sub(r"//.*", "", text)
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return text


def strip_strings(text):
    return re.sub(r'"(?:\\.|[^"\\])*"', '""', text)


def block_layer(path: Path):
    rel = path.relative_to(ROOT).parts
    if len(rel) >= 3 and rel[0] == "SHATrade" and rel[1] == "Core":
        blk = rel[2]
        return "Core", blk, LAYERS.get(blk, 99)
    if len(rel) >= 3 and rel[0] == "SHATrade" and rel[1] == "Strategies":
        return "Strategies", rel[2], None
    if len(rel) >= 3 and rel[0] == "SHATrade" and rel[1] == "Platform":
        return "Platform", rel[2], None
    return None, None, None


def static_checks(files):
    print(f"=== Static checks on {len(files)} MQL5 files (2-Bucket v4.0) ===")
    guards = {}
    graph = {}

    mql4_forbidden = [
        (r"#property\s+strict", "#property strict"),
        (r"\bOrderSelect\s*\([^,)]+,", "MQL4 2-arg OrderSelect("),
        (r"\bSELECT_BY_POS\b|\bSELECT_BY_TICKET\b", "MQL4 SELECT_BY_*"),
        (r"\bOrdersHistoryTotal\s*\(", "OrdersHistoryTotal("),
        (r"\bMarketInfo\s*\(", "MarketInfo("),
        (r"\bRefreshRates\s*\(", "RefreshRates("),
        (r"\bOP_BUY\b|\bOP_SELL\b", "OP_BUY/OP_SELL"),
    ]
    cpp_forbidden = [
        (r"\bnullptr\b", "nullptr"),
        (r"->", "-> operator"),
        (r"\bstd::", "std::"),
        (r"\bauto\s+[A-Za-z_]", "auto variable"),
        (r"\bconstexpr\b", "constexpr"),
        (r"\bstatic_assert\b", "static_assert"),
        (rf"=\s*(?:{DTO_NAMES})\s*\(\s*\)\s*;", "temporary struct ctor assignment"),
    ]
    # Strict Bucket 1 portability gate: zero MT5 APIs, I/O, native types, or enums in Core/ & Strategies/.
    bucket1_mt5_forbidden = [
        (r"<Trade/Trade\.mqh>", "<Trade/Trade.mqh>"),
        (r"\bCTrade\b", "CTrade"),
        (r"\bPositionSelect\b|\bPositionSelectByTicket\b|\bPositionClose\b|\bPositionGetTicket\b|\bPositionsTotal\b", "Position* broker API"),
        (r"\bOrdersTotal\b|\bOrderGetTicket\b|\bOrderSelect\b|\bOrderCalcMargin\b", "Order* broker API"),
        (r"\bSymbolInfoDouble\b|\bSymbolInfoInteger\b|\bSymbolInfoTick\b|\bSymbolInfoSessionTrade\b|\bSymbolSelect\b", "SymbolInfo* API"),
        (r"\bCopyRates\b|\biTime\s*\(|\biBarShift\s*\(|\bBars\s*\(", "MT5 rates/bar API"),
        (r"\b(iClose|iOpen|iHigh|iLow|iVolume|iTickVolume|iRealVolume|iBars)\s*\(", "MT5 i* series API"),
        (r"\b(CopyClose|CopyOpen|CopyHigh|CopyLow|CopyTime|CopyTickVolume|CopyRealVolume|CopySpread|CopyBuffer)\s*\(", "MT5 Copy* API"),
        (r"\b(iMA|iATR|iRSI|iMACD|iBands|iStochastic|iCustom|IndicatorRelease)\s*\(", "MT5 indicator handle API"),
        (r"\bAccountInfoDouble\b|\bAccountInfoInteger\b|\bTerminalInfoInteger\b|\bMQLInfoInteger\b", "Account/Terminal/MQLInfo API"),
        (r"\b(SymbolInfoString|AccountInfoString|TerminalInfoDouble|TerminalInfoString|MQLInfoString)\s*\(", "MT5 *InfoString/Double API"),
        (r"\bHistoryDealSelect\b|\bHistorySelectByPosition\b|\bHistoryDealsTotal\b|\bHistoryDealGet\w+\b", "HistoryDeal* API"),
        (r"\b(OrderSend|OrderSendAsync|OrderCheck)\s*\(|\bPositionGet\w+\s*\(|\bOrderGet\w+\s*\(", "MT5 direct Order/Position API"),
        (r"\bTimeCurrent\s*\(|\bTimeTradeServer\s*\(|\bTimeToStruct\s*\(|\bTimeToString\s*\(|\bTimeLocal\s*\(|\bTimeGMT\s*\(", "MT5 time API"),
        (r"\bPeriodSeconds\s*\(|\bGetTickCount\s*\(|\bGetMicrosecondCount\s*\(", "MT5 timing API"),
        (r"\bTIME_DATE\b|\bTIME_SECONDS\b", "MT5 TIME_* enum"),
        (r"\bFileOpen\b|\bFileWrite\b|\bFileFlush\b|\bFileClose\b|\bFolderCreate\b", "MT5 file I/O API"),
        (r"\bPrintFormat\s*\(|\bPrint\s*\(|\bComment\s*\(|\bAlert\s*\(|\bSendNotification\s*\(|\bSendMail\s*\(|\bWebRequest\s*\(", "MT5 UI/Print/Net API"),
        (r"\bGlobalVariable\w+\s*\(|\bObject(Create|Delete|Find|Set\w*|Get\w*|Move|Name|Total)\s*\(", "MT5 GlobalVariable/Object API"),
        (r"\b(ChartID|ChartSymbol|ChartPeriod|ChartRedraw)\s*\(", "MT5 Chart API"),
        (r"\bGetLastError\s*\(|\bResetLastError\s*\(|\bSleep\s*\(|\bGetTickCount64\s*\(", "MT5 runtime API"),
        (r"\bEventSetMillisecondTimer\b|\bEventSetTimer\b|\bEventKillTimer\b", "MT5 timer API"),
        (r"\bMqlRates\b|\bMqlTick\b|\bMqlDateTime\b|\bMqlTradeTransaction\b|\bMqlTradeRequest\b|\bMqlTradeResult\b", "MT5 Mql* struct"),
        (r"\bENUM_TIMEFRAMES\b|\bPERIOD_\w+\b", "MT5 timeframe enum"),
        (r"\bENUM_ORDER_TYPE\b|\bENUM_ORDER_TYPE_FILLING\b|\bORDER_TYPE_\w+\b|\bORDER_FILLING_\w+\b", "MT5 order enum"),
        (r"\bENUM_SYMBOL_\w+\b|\bSYMBOL_TRADE_\w+\b|\bSYMBOL_FILLING_\w+\b", "MT5 symbol enum"),
        (r"\bENUM_DEAL_\w+\b|\bDEAL_ENTRY_\w+\b|\bPOSITION_TYPE_\w+\b", "MT5 deal/position enum"),
        (r"\bTRADE_RETCODE_\w+\b|\bTRADE_TRANSACTION_\w+\b", "MT5 trade retcode/transaction enum"),
        (r"\bINIT_SUCCEEDED\b|\bINIT_FAILED\b|\b_Symbol\b|\bPeriod\s*\(\s*\)", "MT5 chart/init macro"),
        (r"\bAdapterMT5\b|\bPlatformMT5_Bind\b", "Platform/MT5 symbol"),
        (r"\bPlatform/MT5\b", "Platform/MT5 path"),
    ]

    for f in files:
        raw = f.read_bytes()
        rel = f.relative_to(ROOT)
        if b"\r\n" in raw:
            sfail(f"{rel}: contains CRLF line endings")
        text = raw.decode("utf-8")
        code = strip_comments(text)
        code_no_str = strip_strings(code)
        bucket, src_blk, src_lyr = block_layer(f)
        is_bucket1 = bucket in ("Core", "Strategies")

        if is_bucket1 and f.name.endswith(".inputs.mqh"):
            sfail(f"{rel}: *.inputs.mqh forbidden in Bucket 1 ({bucket}/)")
        if is_bucket1 and re.search(r"^\s*input\s+", code, flags=re.M):
            sfail(f"{rel}: 'input' declaration forbidden in Bucket 1 ({bucket}/)")

        if f.suffix == ".mqh":
            m_ifndef = re.search(r"^\s*#ifndef\s+(\w+)", code, flags=re.M)
            m_define = re.search(r"^\s*#define\s+(\w+)", code, flags=re.M)
            m_endif = re.findall(r"^\s*#endif\b", code, flags=re.M)
            if not m_ifndef or not m_define or m_ifndef.group(1) != m_define.group(1) or len(m_endif) < 1:
                sfail(f"{rel}: missing/mismatched include guard")
            else:
                g = m_ifndef.group(1)
                if g in guards:
                    sfail(f"{rel}: duplicate include guard {g} (also in {guards[g]})")
                guards[g] = rel

        deps = []
        for inc in re.findall(r'#include\s+"([^"]+)"', text):
            if "\\" in inc:
                sfail(f"{rel}: backslash in #include \"{inc}\"")
            target = (f.parent / inc).resolve()
            cur = f.parent.resolve()
            ok = True
            for part in inc.split("/"):
                if part == "..":
                    cur = cur.parent
                elif part == ".":
                    continue
                else:
                    if not cur.exists() or part not in os.listdir(cur):
                        ok = False
                        break
                    cur = cur / part
            if not ok or not target.is_file():
                sfail(f"{rel}: missing include \"{inc}\"")
            else:
                deps.append(target)
                dst_bucket, dst_blk, dst_lyr = block_layer(target)
                if bucket == "Core" and dst_bucket == "Core":
                    if dst_blk != src_blk and dst_lyr >= src_lyr:
                        sfail(f"{rel} (L{src_lyr} {src_blk}): forbidden Core DAG include -> {target.relative_to(ROOT)} (L{dst_lyr} {dst_blk})")
                elif bucket == "Core" and dst_bucket in ("Strategies", "Platform"):
                    sfail(f"{rel}: Core cannot include {dst_bucket}/ -> {target.relative_to(ROOT)}")
                elif bucket == "Strategies":
                    if dst_bucket == "Platform":
                        sfail(f"{rel}: Strategies cannot include Platform/ -> {target.relative_to(ROOT)}")
                    elif dst_bucket == "Core" and dst_blk not in STRATEGY_ALLOWED_CORE:
                        sfail(f"{rel}: Strategies can only include {sorted(STRATEGY_ALLOWED_CORE)}, not Core/{dst_blk}")
                    elif dst_bucket == "Strategies" and dst_blk != src_blk:
                        sfail(f"{rel}: cross-strategy include forbidden -> {target.relative_to(ROOT)}")
        graph[f.resolve()] = deps

        for pat, label in mql4_forbidden:
            if re.search(pat, text if "property" in pat else code):
                sfail(f"{rel}: forbidden MQL4 token {label}")
        for pat, label in cpp_forbidden:
            if re.search(pat, code_no_str):
                sfail(f"{rel}: forbidden C++-only/hazard token {label}")
        if is_bucket1:
            for pat, label in bucket1_mt5_forbidden:
                if re.search(pat, code_no_str):
                    sfail(f"{rel}: Bucket 1 MT5/platform leak ({label})")
        if re.search(r"\b(TODO|STUB|UNIMPLEMENTED)\b", text):
            sfail(f"{rel}: leftover placeholder TODO/STUB/UNIMPLEMENTED")
        for line in text.splitlines():
            if re.match(r"^\s*input\s+(?!group\b)", line) and "//" in line:
                c = line.split("//", 1)[1].strip()
                if len(c) > 63:
                    sfail(f"{rel}: input comment > 63 chars ({len(c)}): {c}")

    color = {}

    def dfs(node, stack):
        color[node] = 1
        for d in graph.get(node, []):
            if d not in graph:
                continue
            if color.get(d, 0) == 1:
                sfail("Include cycle: " + " -> ".join(str(p.relative_to(ROOT)) for p in stack + [d]))
            elif color.get(d, 0) == 0:
                dfs(d, stack + [d])
        color[node] = 2

    for n in graph:
        if color.get(n, 0) == 0:
            dfs(n, [n])

    if not static_errors:
        print("[STATIC PASS] Strict DAG, 0 Bucket 1 MT5 leaks, guards, LF endings, no inputs in Core/Strategies, 0 cycles.")


def mql5_to_cpp(code):
    code = re.sub(r"^\s*#property\b.*$", "", code, flags=re.M)
    code = re.sub(r"^\s*#include\s+<Trade/Trade\.mqh>\s*$", "", code, flags=re.M)
    code = re.sub(r"^\s*input\s+group\b.*$", "", code, flags=re.M)
    code = re.sub(r"^(\s*)input\s+([A-Za-z0-9_]+)\s+", r"\1inline \2 ", code, flags=re.M)
    iface_pat = re.compile(r"\binterface\s+(\w+)\s*\{(.*?)\};", re.S)
    ret_types = r"(?:bool|string|int|void|double|ulong|long|uint|datetime|RC|RetInfo|AccountMarginMode|Timeframe)"
    while True:
        m = iface_pat.search(code)
        if not m:
            break
        name, body = m.group(1), m.group(2)
        body = re.sub(
            rf"((?:\b{ret_types}\s+|\b(?:IEntrySignalBlock|IExitSignalBlock)\s*\*\s*)\w+\s*\([^;]*?\))\s*;",
            r"virtual \1 = 0;",
            body,
            flags=re.S,
        )
        rep = f"class {name}\n  {{\npublic:\n   virtual ~{name}() = default;\n{body}\n  }};"
        code = code[:m.start()] + rep + code[m.end():]

    for ptr in ("g_entry_blocks\\[[^\\]]+\\]", "g_exit_blocks\\[[^\\]]+\\]", "g_strategies\\[[^\\]]+\\]",
                "g_platform_adapter", "g_log_sink", "strategy", "entry_blk", "exit_blk", "block"):
        code = re.sub(rf"\b({ptr})\.", r"\1->", code)

    code = re.sub(
        r"\b(const\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*&\s*([A-Za-z_][A-Za-z0-9_]*)\s*\[\s*\]",
        r"\1MqlArray<\2> &\3",
        code,
    )
    code = re.sub(
        r"\b(static\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*\*\s*([A-Za-z_][A-Za-z0-9_]*)\s*\[\s*\]\s*;",
        r"\1MqlArray<\2*> \3;",
        code,
    )

    def repl_dyn(m):
        prefix = m.group(1) or ""
        t, n = m.group(2), m.group(3)
        if t in ("return", "else", "case", "if"):
            return m.group(0)
        return f"{prefix}MqlArray<{t}> {n};"

    code = re.sub(
        r"^\s*(static\s+)?([A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\[\s*\]\s*;",
        repl_dyn,
        code,
        flags=re.M,
    )
    code = re.sub(
        r"^(\s*(?:const\s+)?)([A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\[\s*(\d+)\s*\]\s*=",
        r"\1\2 \3[\4] =",
        code,
        flags=re.M,
    )
    code = re.sub(
        r"^(\s*)([A-Za-z_][A-Za-z0-9_]*)\s+([A-Za-z_][A-Za-z0-9_]*)\s*\[\s*(\d+)\s*\]\s*;",
        r"\1MqlArray<\2> \3{\4};",
        code,
        flags=re.M,
    )
    return code


def flatten_includes(entry_path: Path, seen=None):
    if seen is None:
        seen = set()
    entry_path = entry_path.resolve()
    if entry_path in seen:
        return ""
    seen.add(entry_path)
    text = entry_path.read_text(encoding="utf-8")
    out = []
    for line in text.splitlines():
        m = re.match(r'^\s*#include\s+"([^"]+)"\s*$', line)
        if m:
            out.append(flatten_includes(entry_path.parent / m.group(1), seen))
        else:
            out.append(line)
    return "\n".join(out) + "\n"


def build_and_run(name: str, entry_path: Path, harness_cpp: str, tmpdir: Path):
    flat = mql5_to_cpp(flatten_includes(entry_path))
    cpp = f'#include "{SHIM}"\n' + flat + "\n" + harness_cpp
    cpp_path = tmpdir / f"{name}.cpp"
    bin_path = tmpdir / f"{name}.bin"
    cpp_path.write_text(cpp, encoding="utf-8")

    res = subprocess.run(
        ["g++", "-std=c++20", "-O1", "-Wno-format-security", str(cpp_path), "-o", str(bin_path)],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        print(f"[BUILD FAIL] {name}\n{res.stderr[:2500]}")
        return False
    run = subprocess.run([str(bin_path)], capture_output=True, text=True)
    print(f"=== RUN {name} (exit={run.returncode}) ===")
    for line in run.stdout.splitlines():
        if "[FAIL]" in line or "SUMMARY" in line or "[SCENARIO" in line or "[BACKTEST" in line or "PASS" in line or "ERROR" in line or "[INFO]" in line:
            print(" ", line)
    if run.stderr:
        print("  STDERR:", run.stderr[:500])
    return run.returncode == 0 and "-> FAIL" not in run.stdout


SCRIPT_MAIN = """
int main() {
    OnStart();
    return (g_failed == 0 ? 0 : 1);
}
"""

E2E_BACKTEST_HARNESS = r"""
#include <fstream>
#include <sstream>

static int g_e2e_pass = 0;
static int g_e2e_fail = 0;
static void ECheck(bool cond, const string& name) {
    if (cond) { g_e2e_pass++; std::printf("[PASS] %s\n", name.c_str()); }
    else { g_e2e_fail++; std::printf("[FAIL] %s\n", name.c_str()); }
    std::fflush(stdout);
}

static void ResetEnv(const string& sym = "EURUSD", long acct_mode = ACCOUNT_MARGIN_MODE_RETAIL_HEDGING) {
    g_env() = MockEnv{};
    g_env().chart_symbol = sym;
    g_env().chart_tf = PERIOD_H1;
    g_env().account_mode = acct_mode;
    g_env().server_time = 1735689600;
    g_env().tick_time = 0;
    g_env().bid = 1.10000;
    g_env().ask = 1.10012;
    g_env().equity = 10000.0;
    g_env().balance = 10000.0;
    g_env().margin_free = 10000.0;
    g_env().calc_pnl = false;
    g_env().commission_per_lot = 0.0;
    PlatformMT5_Bind();
}

static std::vector<MqlRates> LoadCSV(const string& path) {
    std::vector<MqlRates> asc;
    std::ifstream in(path);
    string line;
    std::getline(in, line); // header
    while (std::getline(in, line)) {
        if (line.empty()) continue;
        std::stringstream ss(line);
        string tok;
        MqlRates r;
        std::getline(ss, tok, ','); r.time = std::stoll(tok);
        std::getline(ss, tok, ','); r.open = std::stod(tok);
        std::getline(ss, tok, ','); r.high = std::stod(tok);
        std::getline(ss, tok, ','); r.low = std::stod(tok);
        std::getline(ss, tok, ','); r.close = std::stod(tok);
        std::getline(ss, tok, ','); r.tick_volume = std::stoll(tok);
        asc.push_back(r);
    }
    return asc;
}

static void SetCrossBars(datetime t_now, bool bull, int n = 80, double base = 1.10000) {
    g_env().bars.clear();
    g_env().bars.resize(static_cast<size_t>(n));
    for (int i = 0; i < n; ++i) {
        double px = bull
            ? ((i >= 2) ? (base - (double)(n - i) * 0.00010) : (base + 0.00450))
            : ((i >= 2) ? (base + (double)(n - i) * 0.00010) : (base - 0.00450));
        MqlRates r;
        r.time = t_now - (datetime)(i * 3600);
        r.open = px - 0.00010;
        r.high = px + 0.00035;
        r.low  = px - 0.00035;
        r.close = px;
        r.tick_volume = 100;
        g_env().bars[static_cast<size_t>(i)] = r;
    }
    g_env().server_time = t_now + 60;
    g_env().bid = g_env().bars[0].close;
    g_env().ask = g_env().bid + 0.00010;
}

// Pure in-memory non-MT5 adapter for E2E-23 swap proof (0 MT5 API calls).
struct CMockLogSink : public ILogSink {
    int opens = 0, closes = 0, writes = 0;
    bool Open(const string, const bool) override { opens++; return true; }
    void Close() override { closes++; }
    void Write(const string, const string, const string, const string) override { writes++; }
};

struct CMockPlatformAdapter : public IPlatformAdapter {
    string sym = "SIMUSD";
    Timeframe tf = TF_H1;
    datetime now = 1735689600;
    double bid = 1.20000, ask = 1.20010;
    double equity = 20000.0;
    ulong next_id = 4000;
    int sends = 0, modifies = 0, closes = 0, cancels = 0;
    MqlArray<PositionInfo> open_pos;
    MqlArray<OrderInfo> open_ord;
    std::map<ulong, DealInfo> deals;

    bool GetSymbolMeta(const string s, SymbolMeta& out) override {
        out.Reset(); out.symbol = s; out.digits = 5; out.point = 0.00001; out.tick_size = 0.00001;
        out.tick_value = 1.0; out.tick_value_loss = 1.0; out.contract_size = 100000.0;
        out.lot_step = 0.01; out.min_lot = 0.01; out.max_lot = 100.0;
        out.stop_level_pts = 0; out.freeze_level_pts = 0; out.trading_allowed = true;
        return true;
    }
    void RefreshDynamicLevels(const string, SymbolMeta& meta) override {
        meta.stop_level_pts = 0; meta.freeze_level_pts = 0;
    }
    bool GetTick(const string, TickInfo& out) override {
        out.Reset(); out.time = now; out.bid = bid; out.ask = ask; out.latency_ms = 5; out.valid = true;
        return true;
    }
    bool CopyBars(const string, const Timeframe, const int count, MqlArray<Bar>& bars) override {
        bars.data.resize(static_cast<size_t>(count));
        for (int i = 0; i < count; ++i) {
            bars[i].Reset(); bars[i].time = now - (datetime)(i * 3600);
            bars[i].open = bid; bars[i].high = bid + 0.0005; bars[i].low = bid - 0.0005; bars[i].close = bid;
            bars[i].volume = 50;
        }
        return true;
    }
    bool CopyBarsAtLeast(const string s, const Timeframe t, const int desired, const int, MqlArray<Bar>& bars) override {
        return CopyBars(s, t, desired, bars);
    }
    datetime GetBarTime(const string, const Timeframe, const int shift) override {
        return now - (datetime)(shift * 3600);
    }
    int GetBarsSince(const string, const Timeframe, const datetime f, const datetime t) override {
        return (t >= f) ? static_cast<int>((t - f) / 3600) : -1;
    }
    bool IsSessionOpen(const string, bool& out_open) override { out_open = true; return true; }
    bool GetAccountInfo(double& eq, double& bal, double& mf) override { eq = equity; bal = equity; mf = equity; return true; }
    AccountMarginMode GetAccountMode() override { return AM_Netting; }
    bool IsConnected() override { return true; }
    bool IsTradeAllowed() override { return true; }
    bool CheckMargin(const string, const EntrySide, const double vol, const double, double& m) override {
        m = vol * 1000.0; return true;
    }
    datetime GetServerTime() override { return now; }
    int GetTimeframeSeconds(const Timeframe t) override { return TSB::TimeframeSeconds(t); }
    string GetDefaultSymbol() override { return sym; }
    Timeframe GetDefaultTimeframe() override { return tf; }
    ulong GetTickCountMs() override { return 1000; }
    void SleepMs(const uint) override {}
    RetInfo SendOrder(const SendRequest& req, SendResult& out) override {
        sends++;
        out.Reset();
        ulong id = next_id++;
        PositionInfo p; p.Reset();
        p.ticket = id; p.symbol = req.symbol; p.is_long = (req.side == ES_Long);
        p.volume = req.volume; p.open_price = (req.side == ES_Long ? ask : bid);
        p.sl = req.sl; p.tp = req.tp; p.open_time = now; p.magic = req.magic; p.comment = req.comment;
        open_pos.data.push_back(p);
        out.order_ticket = id; out.deal_ticket = id + 10000; out.position_ticket = id;
        out.price_filled = p.open_price; out.volume_filled = req.volume; out.ret = RetOk("SIM_FILLED");
        DealInfo d; d.Reset();
        d.deal_ticket = out.deal_ticket; d.order_ticket = id; d.position_id = id;
        d.symbol = req.symbol; d.direction = DEAL_DIR_IN; d.volume = req.volume; d.price = p.open_price;
        d.magic = req.magic; d.time = now; deals[d.deal_ticket] = d;
        return out.ret;
    }
    RetInfo ModifyPosition(const ulong ticket, const double sl, const double tp) override {
        modifies++;
        for (auto& p : open_pos.data) {
            if (p.ticket == ticket) { p.sl = sl; p.tp = tp; return RetOk("SIM_MOD"); }
        }
        return RetMake(RC_SKIPPED, 0, "NOT_FOUND");
    }
    RetInfo ClosePosition(const ulong ticket, const int) override {
        closes++;
        for (auto it = open_pos.data.begin(); it != open_pos.data.end(); ++it) {
            if (it->ticket == ticket) {
                DealInfo d; d.Reset();
                d.deal_ticket = next_id++ + 20000; d.position_id = ticket;
                d.symbol = it->symbol; d.direction = DEAL_DIR_OUT; d.volume = it->volume;
                d.profit = 77.50; d.magic = it->magic; d.time = now; deals[d.deal_ticket] = d;
                open_pos.data.erase(it);
                return RetOk("SIM_CLOSED");
            }
        }
        return RetMake(RC_SKIPPED, 0, "NOT_FOUND");
    }
    RetInfo CancelOrder(const ulong) override { cancels++; return RetMake(RC_SKIPPED, 0, "NONE"); }
    int GetOpenPositions(const string sf, const ulong mb, const bool fm, MqlArray<PositionInfo>& out) override {
        out.data.clear();
        for (const auto& p : open_pos.data) {
            if (sf != "" && p.symbol != sf) continue;
            if (fm && !TSB::IsOwnedMagic(p.magic, mb)) continue;
            out.data.push_back(p);
        }
        return static_cast<int>(out.data.size());
    }
    int GetOpenOrders(const string, const ulong, const bool, MqlArray<OrderInfo>& out) override {
        out.data.clear(); return 0;
    }
    bool GetPositionOpenMagic(const ulong pid, ulong& magic_out) override {
        for (const auto& kv : deals) {
            if (kv.second.position_id == pid && kv.second.direction == DEAL_DIR_IN) {
                magic_out = kv.second.magic; return true;
            }
        }
        return false;
    }
    bool GetDealInfo(const ulong dt, DealInfo& out) override {
        auto it = deals.find(dt);
        if (it == deals.end()) return false;
        out = it->second; return true;
    }
    int GetLastErrorCode() override { return 0; }
};

// Plug-and-play dummy strategy for E2E-24 & E2E-25.
struct CDummyEntry : public IEntrySignalBlock {
    string tag;
    int strength = 80;
    bool fire = true;
    int reset_calls = 0;
    EntrySide side = ES_Long;
    string Name() override { return tag; }
    int RequiredBars() override { return 1; }
    void Reset() override { reset_calls++; }
    bool Evaluate(const string sym, const Timeframe, const MarketSnapshot& mkt, const MqlArray<Bar>&, EntrySignal& out) override {
        if (!fire) return false;
        fire = false;
        out.Reset(); out.symbol = sym; out.side = side; out.order_kind = OK_Market;
        out.entry_price = (side == ES_Long ? mkt.ask : mkt.bid);
        out.sl_price = (side == ES_Long ? mkt.ask - 0.00100 : mkt.bid + 0.00100);
        out.tp_price = (side == ES_Long ? mkt.ask + 0.00200 : mkt.bid - 0.00200);
        out.strength_0_100 = strength; out.strategy_tag = tag;
        return true;
    }
};

struct CDummyExit : public IExitSignalBlock {
    string tag;
    ulong owned_magic = 0;
    bool fire = false;
    int reset_calls = 0;
    string Name() override { return tag + "_EXIT"; }
    int RequiredBars() override { return 0; }
    void Reset() override { reset_calls++; }
    bool Evaluate(const PositionInfo& pos, const Timeframe, const MarketSnapshot&, const MqlArray<Bar>&, ExitAdvice& out) override {
        out.Reset();
        if (!fire) return false;
        if (owned_magic != 0 && pos.magic != owned_magic) return false;
        out.exit_now = true; out.reason = XR_Signal; out.strategy_tag = tag;
        return true;
    }
};

struct CDummyBreakoutStrategy : public IStrategy {
    CDummyEntry m_entry;
    CDummyExit  m_exit;
    string tag;
    explicit CDummyBreakoutStrategy(const string& t, int str = 80, EntrySide s = ES_Long) : tag(t) {
        m_entry.tag = t; m_entry.strength = str; m_entry.side = s;
        m_exit.tag = t;
    }
    string Name() override { return tag; }
    void BindMagicBase(const ulong base) override { m_exit.owned_magic = TSB::MagicFor(tag, base); }
    void Reset() override { m_entry.Reset(); m_exit.Reset(); }
    IEntrySignalBlock* EntryBlock() override { return GetPointer(m_entry); }
    IExitSignalBlock*  ExitBlock() override  { return GetPointer(m_exit); }
};

static void RunScenarios() {
    std::printf("[SCENARIO] Running 33 E2E Kernel stress, regression & portability scenarios...\n");

    // 1. Non-reversal exit MUST suppress same-bar opposite re-entry even when entry_on_new_bar_only=false.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_KernelTimeframe = PERIOD_H1;
        INP_KernelEntryOnNewBarOnly = false;
        INP_EntryOncePerBar = true;
        INP_EntryFastEMA = 5; INP_EntrySlowEMA = 12; INP_EntryATRPeriod = 5;
        INP_ExitEnableEMACross = true; INP_ExitAllowReverse = false;
        INP_ExitMaxHoldBars = 0;
        INP_PMTrailMode = PM_TRAIL_NONE;
        INP_StateErrorStormCount = 5;
        INP_MarketMaxStaleSec = 120;
        OnInit();

        datetime bar_t = 1735689600;
        SetCrossBars(bar_t, false);
        MockPos mp;
        mp.ticket = 5001; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10500; mp.sl = 1.10000; mp.tp = 1.12000;
        mp.time = bar_t - 7200; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);

        Kernel_Tick();
        ECheck(g_env().positions.empty(), "E2E-1a: bear cross closes LONG with allow_reverse=false");
        g_env().server_time = bar_t + 120;
        Kernel_Tick();
        ECheck(g_env().positions.empty(), "E2E-1b: unconditional same-bar exit suppression blocks SHORT when entry_on_new_bar_only=false");
        OnDeinit(0);
    }

    // 2. Reversal mode closes LONG and opens fresh SHORT with post-close ATR geometry in same cycle.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        INP_KernelSymbol = "EURUSD";
        INP_KernelEntryOnNewBarOnly = true;
        INP_EntryFastEMA = 5; INP_EntrySlowEMA = 12; INP_EntryATRPeriod = 5;
        INP_ExitEnableEMACross = true; INP_ExitAllowReverse = true;
        INP_PMTrailMode = PM_TRAIL_NONE;
        OnInit();

        datetime bar_t = 1735693200;
        SetCrossBars(bar_t, false);
        MockPos mp;
        mp.ticket = 5002; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10500; mp.sl = 1.10000; mp.tp = 1.12000;
        mp.time = bar_t - 7200; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);

        Kernel_Tick();
        ECheck(g_env().positions.size() == 1 &&
               g_env().positions[0].type == POSITION_TYPE_SELL &&
               g_env().positions[0].sl > g_env().positions[0].open_price &&
               g_env().positions[0].tp < g_env().positions[0].open_price,
               "E2E-2: XR_Reverse closes LONG and opens SHORT with valid post-close SL/TP");
        OnDeinit(0);
    }

    // 3. Stale/quiet tick still expires pending orders & triggers HF_ErrorStorm forced exit on timer.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_MarketMaxStaleSec = 60;
        INP_PMDefaultPendingTTLSec = 300;
        INP_PMTrailMode = PM_TRAIL_NONE;
        OnInit();

        MockOrd mo;
        mo.ticket = 7001; mo.symbol = "EURUSD"; mo.type = ORDER_TYPE_BUY_LIMIT;
        mo.volume = 0.10; mo.price_open = 1.09000; mo.setup_time = g_env().server_time - 600;
        mo.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().orders.push_back(mo);
        g_env().tick_time = g_env().server_time - 300;

        Kernel_Timer();
        ECheck(g_env().orders.empty(), "E2E-3a: stale-tick timer cycle still cancels expired pending order");

        MockPos mp;
        mp.ticket = 7002; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10000; mp.sl = 1.09500; mp.tp = 1.11000;
        mp.time = g_env().server_time - 600; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);
        State_AddHealth(HF_ErrorStorm);
        Kernel_Timer();
        ECheck(g_env().positions.empty(), "E2E-3b: stale-tick timer cycle still executes HF_ErrorStorm forced exit");
        OnDeinit(0);
    }

    // 4. Platform_SendOrder pending order falls back from ORDER_FILLING_RETURN on INVALID_FILL (10030).
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().reject_pending_return = true;
        SendRequest req;
        req.symbol = "EURUSD"; req.side = ES_Long; req.kind = OK_Limit; req.volume = 0.10;
        req.price = 1.09500; req.sl = 1.09000; req.tp = 1.10500;
        req.auto_filling = true; req.filling = FP_FOK;
        SendResult res;
        RetInfo ret = Platform_SendOrder(req, res);
        ECheck(ret.code == RC_OK && res.raw_retcode == TRADE_RETCODE_PLACED &&
               g_env().last_filling == ORDER_FILLING_FOK,
               "E2E-4: pending order falls back cleanly from RETURN to FOK on INVALID_FILL");
    }

    // 5. OnTradeTransaction -> MT5_TranslateTradeEvent -> Kernel_OnTradeEvent dedup & post-deinit ignore.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        OnInit();
        MockDeal d_in;
        d_in.ticket = 90001; d_in.order = 8001; d_in.position_id = 8001; d_in.symbol = "EURUSD";
        d_in.entry = DEAL_ENTRY_IN; d_in.volume = 0.10; d_in.price = 1.10000;
        d_in.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE); d_in.time = g_env().server_time;
        g_env().deals[d_in.ticket] = d_in;
        MockDeal d_out = d_in;
        d_out.ticket = 90002; d_out.entry = DEAL_ENTRY_OUT; d_out.profit = 123.45;
        d_out.magic = 0;
        g_env().deals[d_out.ticket] = d_out;

        MqlTradeTransaction tx; tx.type = TRADE_TRANSACTION_DEAL_ADD; tx.deal = 90002;
        MqlTradeRequest tr; MqlTradeResult res;
        OnTradeTransaction(tx, tr, res);
        OnTradeTransaction(tx, tr, res);
        Telemetry st; State_Get(st);
        ECheck(MathAbs(st.cum_pnl - 123.45) < 1e-6,
               "E2E-5a: manual close resolves ownership via DEAL_POSITION_ID and dedups duplicate deal");

        ReconcileReport post_d;
        Exec_Reconcile(post_d);
        MockDeal d_post = d_out;
        d_post.ticket = 90003; d_post.profit = 555.00;
        g_env().deals[d_post.ticket] = d_post;
        OnDeinit(0);
        tx.deal = 90003;
        OnTradeTransaction(tx, tr, res);
        State_Get(st);
        ECheck(MathAbs(st.cum_pnl - 123.45) < 1e-6 && !Exec_IsDirty(),
               "E2E-5b: post-deinit OnTradeTransaction safely ignored (no PnL/dirty mutation)");
    }

    // 6. Forced exit backoff prevents broker hammering (real 2s -> 4s progression).
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_ExecMaxRetries = 0;
        INP_StateErrorStormCount = 50;
        OnInit();
        MockPos mp;
        mp.ticket = 7701; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10000; mp.sl = 1.09500; mp.tp = 1.11000;
        mp.time = g_env().server_time - 600; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);
        ReconcileReport r6; Exec_Reconcile(r6);
        State_AddHealth(HF_ErrorStorm);
        g_env().close_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE, TRADE_RETCODE_DONE };

        int before = g_env().close_calls;
        PMConfig pmcfg; pmcfg.Reset();
        MarketSnapshot mkt; mkt.Reset(); mkt.symbol = "EURUSD"; mkt.data_valid = false;
        PMStepResult pmres;
        datetime t = g_env().server_time;
        PM_Step("EURUSD", TF_H1, mkt, t + 1, pmcfg, pmres); // attempt 1 -> next try t+3
        bool c1 = (g_env().close_calls == before + 1);
        PM_Step("EURUSD", TF_H1, mkt, t + 2, pmcfg, pmres); // suppressed
        bool c2 = (g_env().close_calls == before + 1);
        PM_Step("EURUSD", TF_H1, mkt, t + 3, pmcfg, pmres); // attempt 2 -> next try t+7
        bool c3 = (g_env().close_calls == before + 2);
        PM_Step("EURUSD", TF_H1, mkt, t + 6, pmcfg, pmres); // suppressed (4s backoff)
        bool c4 = (g_env().close_calls == before + 2);
        PM_Step("EURUSD", TF_H1, mkt, t + 7, pmcfg, pmres); // attempt 3 -> DONE
        ECheck(c1 && c2 && c3 && c4 && g_env().close_calls == before + 3 && g_env().positions.empty(),
               "E2E-6: forced-exit backoff enforces real 2s -> 4s retry spacing");
        OnDeinit(0);
        INP_ExecMaxRetries = 3;
        INP_StateErrorStormCount = 5;
    }

    // 7. Mid-bar Platform_GetBarsSince across a 48-hour weekend gap returns 1.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().bars.clear();
        MqlRates b_mon, b_fri;
        b_mon.time = 1736121600; b_mon.open = b_mon.high = b_mon.low = b_mon.close = 1.10000;
        b_fri.time = 1735945200; b_fri.open = b_fri.high = b_fri.low = b_fri.close = 1.09900;
        g_env().bars.push_back(b_mon);
        g_env().bars.push_back(b_fri);
        const int bs = Platform_GetBarsSince("EURUSD", TF_H1, b_fri.time + 1800, b_mon.time + 60);
        ECheck(bs == 1, "E2E-7: mid-bar Platform_GetBarsSince across weekend returns 1 trading bar (not 48)");
    }

    // 8. Risk_BuildIntents allocates margin to stronger signal first.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MqlArray<EntrySignal> msigs(2);
        msigs[0].symbol = "EURUSD"; msigs[0].side = ES_Long; msigs[0].order_kind = OK_Market;
        msigs[0].entry_price = 1.10000; msigs[0].sl_price = 1.09900; msigs[0].tp_price = 1.10200;
        msigs[0].strength_0_100 = 62; msigs[0].strategy_tag = "WEAK";
        msigs[1] = msigs[0];
        msigs[1].strength_0_100 = 92; msigs[1].strategy_tag = "STRONG";

        RiskContext rc;
        rc.equity = 10000.0; rc.margin_free = 1150.0; rc.risk_per_trade = 1.0;
        rc.min_rr = 1.5; rc.min_stop_pts = 10.0; rc.max_margin_usage_pct = 100.0;
        MqlArray<OrderIntent> intents;
        bool retryable = false;
        const int icnt = Risk_BuildIntents(rc, msigs, TSB_MAGIC_BASE, intents, retryable);
        ECheck(icnt == 2 && intents[0].sig.strategy_tag == "STRONG" &&
               intents[0].sizing.lots > intents[1].sizing.lots && !retryable,
               "E2E-8: Risk_BuildIntents allocates margin to stronger signal first");
    }

    // 9. Transient REQUOTE/TIMEOUT retries succeed on attempt 3.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().send_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_TIMEOUT, TRADE_RETCODE_DONE };
        ExecPolicy pol; pol.Reset(); pol.max_retries = 3; pol.retry_backoff_ms = 0; pol.max_spread_pts = 50.0;
        ExecRequest req; req.Reset();
        req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market;
        req.lots = 0.10; req.sl = 1.09800; req.tp = 1.10400; req.magic = TSB_MAGIC_BASE;
        ExecReport rep = Exec_PlaceEntry(pol, req);
        ECheck(rep.ret.code == RC_OK && rep.attempts == 3 && g_env().positions.size() == 1,
               "E2E-9: transient REQUOTE/TIMEOUT retries succeed cleanly on attempt 3");
    }

    // 10. Repeated INVALID_STOPS trips HF_ErrorStorm latch & Kernel_ResetErrorStorm clears it.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_StateErrorStormCount = 2;
        OnInit();
        g_env().send_retcode_queue = { TRADE_RETCODE_INVALID_STOPS, TRADE_RETCODE_INVALID_STOPS };
        ExecPolicy pol; pol.Reset(); pol.max_retries = 0; pol.max_spread_pts = 50.0;
        ExecRequest req; req.Reset();
        req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market;
        req.lots = 0.10; req.sl = 1.09800; req.tp = 1.10400; req.magic = TSB_MAGIC_BASE;
        ExecReport r1 = Exec_PlaceEntry(pol, req); State_RecordExec(r1.ret);
        ExecReport r2 = Exec_PlaceEntry(pol, req); State_RecordExec(r2.ret);
        ECheck(State_HasHealth((uint)HF_ErrorStorm), "E2E-10a: repeated INVALID_STOPS trips HF_ErrorStorm");
        State_RecordSuccess();
        ECheck(State_HasHealth((uint)HF_ErrorStorm), "E2E-10b: HF_ErrorStorm remains latched after success");
        Kernel_ResetErrorStorm("STRESS_CLEAR");
        ECheck(!State_HasHealth((uint)HF_ErrorStorm), "E2E-10c: Kernel_ResetErrorStorm clears latch");
        OnDeinit(0);
    }

    // 11. DONE_PARTIAL fill flag + partial close retry leave zero exposure.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().send_retcode_queue = { TRADE_RETCODE_DONE_PARTIAL };
        g_env().partial_fill_ratio = 0.5;
        ExecPolicy pol; pol.Reset(); pol.max_retries = 3; pol.retry_backoff_ms = 0; pol.max_spread_pts = 50.0;
        ExecRequest req; req.Reset();
        req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market;
        req.lots = 0.20; req.sl = 1.09800; req.tp = 1.10400; req.magic = TSB_MAGIC_BASE;
        Exec_SetPolicy(pol);
        ExecReport rep = Exec_PlaceEntry(pol, req);
        ECheck(rep.ret.code == RC_OK && MathAbs(rep.volume_filled - 0.10) < 1e-6,
               "E2E-11a: DONE_PARTIAL records exact partial volume via neutral partial_fill flag");

        g_env().partial_close_once = true;
        RetInfo clr = Exec_ClosePosition(rep.position_ticket, "EURUSD");
        ECheck(clr.code == RC_OK && g_env().positions.empty(),
               "E2E-11b: partial close retries remainder until position fully flat");
    }

    // 12. Disconnect preserves OMS cache; reconnect clears flags.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        OnInit();
        MockPos mp; mp.ticket = 9101; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10000; mp.sl = 1.09500; mp.tp = 1.11000;
        mp.time = g_env().server_time; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);
        Kernel_Tick();
        ECheck(Exec_PositionCount("EURUSD") == 1, "E2E-12a: OMS tracks open position while connected");

        g_env().connected = 0;
        Kernel_Timer();
        ECheck(State_HasHealth((uint)HF_Disconnected) && State_HasHealth((uint)HF_ReconcileMismatch) &&
               Exec_PositionCount("EURUSD") == 1,
               "E2E-12b: disconnect flags health mask and preserves cached position");

        g_env().connected = 1;
        Kernel_Timer();
        ECheck(!State_HasHealth((uint)HF_Disconnected) && !State_HasHealth((uint)HF_ReconcileMismatch),
               "E2E-12c: reconnect clears disconnect and reconcile flags");
        OnDeinit(0);
    }

    // 13. AutoTrading disabled sets HF_TradeDisabled without breaking reconcile.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        OnInit();
        g_env().trade_allowed = 0;
        Kernel_Tick();
        ECheck(State_HasHealth((uint)HF_TradeDisabled) && !State_HasHealth((uint)HF_Disconnected) &&
               !State_HasHealth((uint)HF_ReconcileMismatch),
               "E2E-13: AutoTrading disabled sets HF_TradeDisabled without breaking reconcile");
        g_env().trade_allowed = 1;
        Kernel_Tick();
        ECheck(!State_HasHealth((uint)HF_TradeDisabled), "E2E-13b: re-enabling AutoTrading clears HF_TradeDisabled");
        OnDeinit(0);
    }

    // 14. High latency & wide spread flags.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_StateLatencyWarnMs = 500;
        INP_ExecMaxSpreadPts = 20.0;
        OnInit();
        g_env().ping_us = 1500000;
        g_env().ask = g_env().bid + 0.00050;
        Kernel_Tick();
        ECheck(State_HasHealth((uint)HF_LatencyHigh) && State_HasHealth((uint)HF_SpreadTooWide),
               "E2E-14a: latency and wide spread flags activate simultaneously");
        g_env().ping_us = 20000;
        g_env().ask = g_env().bid + 0.00010;
        Kernel_Tick();
        ECheck(!State_HasHealth((uint)HF_LatencyHigh) && !State_HasHealth((uint)HF_SpreadTooWide),
               "E2E-14b: latency and spread flags clear on recovery");
        OnDeinit(0);
    }

    // 15. Custom overnight session (22->06) & flatten_on_session_end safety on snapshot fail.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_MarketUseSessionFilter = true;
        INP_MarketSessionStartHour = 22;
        INP_MarketSessionEndHour = 6;
        INP_PMFlattenOnSessionEnd = true;
        g_env().session_defined = true;
        g_env().session_from_sec = 0;
        g_env().session_to_sec = 86400;
        g_env().server_time = 1735732800;
        OnInit();
        MockPos mp; mp.ticket = 9201; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10000; mp.sl = 1.09500; mp.tp = 1.11000;
        mp.time = g_env().server_time - 600; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);

        g_env().snapshot_fail = true;
        Kernel_Tick();
        ECheck(g_env().positions.size() == 1 && State_HasHealth((uint)HF_DataStale),
               "E2E-15a: snapshot failure sets HF_DataStale and never falsely flattens");

        g_env().snapshot_fail = false;
        g_env().server_time = 1735772400; // 23:00 UTC (inside 22->06 overnight window)
        Kernel_Tick();
        ECheck(g_env().positions.size() == 1,
               "E2E-15c: valid snapshot inside custom overnight session (23:00) does NOT flatten");

        g_env().server_time = 1735732800; // 12:00 UTC (outside 22->06 overnight window)
        Kernel_Tick();
        ECheck(g_env().positions.empty(),
               "E2E-15b: valid snapshot outside custom overnight session flattens position");
        OnDeinit(0);
        INP_MarketUseSessionFilter = false;
        INP_PMFlattenOnSessionEnd = false;
    }

    // 16. Two-step deferred bracket full lifecycle.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 50;
        ExecPolicy pol; pol.Reset(); pol.max_retries = 1; pol.retry_backoff_ms = 0; pol.fill_poll_ms = 0; pol.max_spread_pts = 50.0;
        Exec_SetPolicy(pol);
        Exec_ClearCache();
        Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);

        ExecRequest req; req.Reset();
        req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market;
        req.lots = 0.10; req.sl = g_env().bid - 0.00030; req.tp = g_env().bid + 0.00100;
        req.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        ExecReport rep = Exec_PlaceEntry(pol, req);
        ECheck(rep.ret.code == RC_OK && rep.bracket_status == BRK_DEFERRED &&
               g_env().positions.size() == 1 && g_env().positions[0].sl == 0.0,
               "E2E-16a: StopLevel-blocked SL opens naked and registers BRK_DEFERRED");

        ReconcileReport recon;
        Exec_Reconcile(recon);
        ECheck(Exec_PositionCount("EURUSD") == 1 && g_oms_positions[0].bracket_deferred,
               "E2E-16b: deferred bracket metadata survives OMS reconcile");

        g_env().stop_level_pts = 10;
        g_env().freeze_level_pts = 100;
        g_env().positions[0].sl = g_env().bid - 0.00020;
        MarketSnapshot mkt; Market_Snapshot("EURUSD", mkt);
        bool emg = false;
        g_oms_positions[0].sl = g_env().positions[0].sl;
        RetInfo rf = PM_RearmBrackets(g_oms_positions[0], mkt, g_env().server_time + 5, 3, 1, emg);
        ECheck(rf.code == RC_SKIPPED && rf.msg == "BRACKET_REARM_FROZEN" && !emg,
               "E2E-16c: FreezeLevel pauses re-arm cleanly with RC_SKIPPED");

        g_env().positions[0].sl = 0.0;
        g_env().freeze_level_pts = 0;
        Exec_Reconcile(recon);
        Market_Snapshot("EURUSD", mkt);
        RetInfo rr = PM_RearmBrackets(g_oms_positions[0], mkt, g_env().server_time + 10, 3, 1, emg);
        ECheck(rr.code == RC_OK && g_env().positions[0].sl > 0.0 && ArraySize(g_oms_deferred) == 0,
               "E2E-16d: relaxed StopLevel re-arms SL/TP and clears g_oms_deferred[]");
    }

    // 17. Deferred bracket exhausted retries -> emergency close (verifies aliasing fix).
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 10; g_env().freeze_level_pts = 0;
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        MockPos mp; mp.ticket = 9301; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10000; mp.sl = 0.0; mp.tp = 0.0;
        mp.time = g_env().server_time; mp.magic = TSB_MAGIC_BASE;
        g_env().positions.push_back(mp);
        Exec_MarkBracketDeferred(9301, "EURUSD", 1.09800, 1.10400, 0.0, 0.0);
        ReconcileReport recon; Exec_Reconcile(recon);
        g_env().modify_retcode_queue = { TRADE_RETCODE_INVALID_STOPS, TRADE_RETCODE_INVALID_STOPS };
        MarketSnapshot mkt; Market_Snapshot("EURUSD", mkt);
        bool emg = false;
        PM_RearmBrackets(g_oms_positions[0], mkt, g_env().server_time + 1, 2, 0, emg);
        ECheck(!emg && g_env().positions.size() == 1 && g_oms_positions[0].bracket_rearm_failures == 1,
               "E2E-17a: first failed re-arm increments failure counter without closing");
        Exec_Reconcile(recon);
        ECheck(g_oms_positions.size() == 1 && g_oms_positions[0].bracket_deferred &&
               g_oms_positions[0].bracket_rearm_failures == 1,
               "E2E-17b: failure counter survives OMS reconcile");
        PM_RearmBrackets(g_oms_positions[0], mkt, g_env().server_time + 5, 2, 0, emg);
        ECheck(emg && g_env().positions.empty(),
               "E2E-17c: exhausted deferred bracket retries trigger emergency close");
    }

    // 18. Pause switch blocks new entries while PM continues trailing open position.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_KernelStartPaused = true;
        INP_PMTrailMode = PM_TRAIL_FIXED;
        INP_PMTrailFixedPts = 100.0;
        INP_PMBETriggerR = 0.0;
        INP_PMMinMovePoints = 10;
        INP_PMModifyThrottleSec = 0;
        OnInit();
        datetime bt = 1735689600;
        SetCrossBars(bt, true);
        MockPos mp; mp.ticket = 9401; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.09500; mp.sl = 1.09400; mp.tp = 1.12000;
        mp.time = bt - 7200; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);
        g_env().bid = 1.10300; g_env().ask = 1.10310;
        int sends_before = g_env().send_calls;
        Kernel_Tick();
        ECheck(g_env().send_calls == sends_before && g_env().positions.size() == 1 &&
               g_env().positions[0].sl > 1.09400,
               "E2E-18: Pause blocks new entries while PM continues trailing existing position");
        OnDeinit(0);
        INP_KernelStartPaused = false;
    }

    // 19. Multi-chart magic isolation.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MockPos pa; pa.ticket = 9501; pa.symbol = "EURUSD"; pa.magic = TSB::MagicFor("EMA_CROSS", 900000);
        MockPos pb; pb.ticket = 9502; pb.symbol = "EURUSD"; pb.magic = TSB::MagicFor("EMA_CROSS", 900100);
        MockPos pm; pm.ticket = 9503; pm.symbol = "EURUSD"; pm.magic = 0;
        g_env().positions = { pa, pb, pm };
        Exec_ClearCache();
        Exec_SetScope("EURUSD", 900000, true);
        ReconcileReport recon; Exec_Reconcile(recon);
        ECheck(Exec_PositionCount("EURUSD") == 1 && g_oms_positions[0].ticket == 9501,
               "E2E-19: strict TSB_MAGIC_SPAN=100 isolates chart A from chart B and manual trades");
    }

    // 20. Long-lookback plugin failure does NOT starve shorter-lookback plugin.
    {
        struct CHugeLookback : public IEntrySignalBlock {
            string Name() override { return "HUGE"; }
            int RequiredBars() override { return 99999; }
            void Reset() override {}
            bool Evaluate(const string, const Timeframe, const MarketSnapshot&, const MqlArray<Bar>&, EntrySignal&) override {
                return false;
            }
        };
        struct CShortReady : public IEntrySignalBlock {
            string Name() override { return "SHORT_OK"; }
            int RequiredBars() override { return 5; }
            void Reset() override {}
            bool Evaluate(const string sym, const Timeframe, const MarketSnapshot& mkt, const MqlArray<Bar>& bars, EntrySignal& out) override {
                if (ArraySize(bars) < 5) return false;
                out.Reset(); out.symbol = sym; out.side = ES_Long; out.order_kind = OK_Market;
                out.entry_price = mkt.ask; out.sl_price = mkt.ask - 0.00100; out.tp_price = mkt.ask + 0.00200;
                out.strength_0_100 = 80; out.strategy_tag = "SHORT_OK";
                return true;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().bars.resize(50);
        for (int i = 0; i < 50; ++i) {
            g_env().bars[static_cast<size_t>(i)].time = g_env().server_time - i * 3600;
            g_env().bars[static_cast<size_t>(i)].close = 1.10000;
        }
        CHugeLookback huge; CShortReady short_ok;
        Signals_ClearEntries();
        Signals_RegisterEntry(GetPointer(huge));
        Signals_RegisterEntry(GetPointer(short_ok));
        MarketSnapshot mkt; Market_Snapshot("EURUSD", mkt);
        MqlArray<EntrySignal> out;
        int cnt = Signals_FindEntries("EURUSD", TF_H1, mkt, out);
        ECheck(cnt == 1 && out[0].strategy_tag == "SHORT_OK",
               "E2E-20: huge-lookback plugin cannot starve short-lookback plugin");
        Signals_ClearEntries();
    }

    // 21. Transient GetDealInfo failure marks OMS dirty instead of silently dropping event.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        OnInit();
        ReconcileReport recon; Exec_Reconcile(recon);
        g_env().deal_info_fail = true;
        TradeEvent ev; ev.Reset(); ev.type = TE_DealAdded; ev.deal_ticket = 88888;
        Kernel_OnTradeEvent(ev);
        ECheck(Exec_IsDirty(), "E2E-21: failed deal lookup still marks OMS dirty for reconcile");
        g_env().deal_info_fail = false;
        OnDeinit(0);
    }

    // 22. 500-cycle rapid fault/reconcile/restart chaos stress test.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_KernelEntryOnNewBarOnly = false;
        INP_PMDefaultPendingTTLSec = 600;
        INP_StateErrorStormCount = 50;
        OnInit();
        uint32_t rng = 0xC0FFEE42U;
        auto next_r = [&]() { rng = rng * 1664525U + 1013904223U; return rng; };
        int restarts = 0;
        for (int step = 0; step < 500; ++step) {
            g_env().server_time += 60;
            uint32_t r = next_r() % 100;
            g_env().connected = (r < 5) ? 0 : 1;
            g_env().trade_allowed = (r >= 5 && r < 10) ? 0 : 1;
            g_env().snapshot_fail = (r >= 10 && r < 15);
            g_env().ask = g_env().bid + ((r >= 15 && r < 22) ? 0.00080 : 0.00010);
            g_env().ping_us = (r >= 22 && r < 27) ? 3000000 : 15000;
            if (r >= 27 && r < 30 && g_env().orders.size() < 2) {
                MockOrd mo; mo.ticket = g_env().next_ticket++; mo.symbol = "EURUSD";
                mo.type = ORDER_TYPE_BUY_LIMIT; mo.price_open = g_env().bid - 0.00500;
                mo.setup_time = g_env().server_time - ((step % 2) * 900);
                mo.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
                g_env().orders.push_back(mo);
            }
            if (r == 99) {
                OnDeinit(0);
                OnInit();
                restarts++;
            }
            if (step % 2 == 0) Kernel_Tick(); else Kernel_Timer();
        }
        g_env().connected = 1; g_env().trade_allowed = 1; g_env().snapshot_fail = false;
        g_env().ping_us = 15000; g_env().ask = g_env().bid + 0.00010;
        Kernel_Tick();
        Telemetry st; State_Get(st);
        ECheck(restarts > 0 && std::isfinite(st.current_equity) &&
               !State_HasHealth((uint)HF_Disconnected) && !State_HasHealth((uint)HF_TradeDisabled),
               "E2E-22: 500-cycle chaos stress (disconnects/stales/spreads/restarts) recovers cleanly");
        OnDeinit(0);
    }

    // 23. Non-MT5 Adapter Swap Proof: Core + Strategies run on pure in-memory IPlatformAdapter + ILogSink.
    {
        CMockPlatformAdapter mock_adapter;
        CMockLogSink mock_sink;
        Platform_SetAdapter(GetPointer(mock_adapter));
        Logger_SetSink(GetPointer(mock_sink));

        CDummyBreakoutStrategy strat("SIM_STRAT", 85, ES_Long);
        Signals_ClearAll();
        Signals_RegisterStrategy(GetPointer(strat), TSB_MAGIC_BASE);

        KernelConfig kcfg; kcfg.Reset();
        kcfg.entry_on_new_bar_only = false;
        kcfg.pm_cfg.trail.mode = PM_TRAIL_FIXED;
        kcfg.pm_cfg.trail.fixed_pts = 50.0;
        kcfg.pm_cfg.trail.be_trigger_r = 0.0;
        kcfg.pm_cfg.trail.min_move_pts = 10.0;
        kcfg.pm_cfg.trail.modify_throttle_sec = 0;
        kcfg.risk_per_trade_pct = 1.0;

        bool init_ok = Kernel_Init(kcfg);
        Kernel_Tick(); // enters LONG via mock_adapter
        bool entered = (mock_adapter.sends == 1 && mock_adapter.open_pos.size() == 1);

        // Advance quote +100 pts to trigger trailing SL via mock_adapter.
        mock_adapter.now += 60;
        mock_adapter.bid = 1.20150; mock_adapter.ask = 1.20160;
        Kernel_Tick();
        bool trailed = (mock_adapter.modifies == 1 && mock_adapter.open_pos[0].sl > 1.20000);

        // Trigger exit via dummy strategy exit block & feed synthetic TradeEvent.
        strat.m_exit.fire = true;
        mock_adapter.now += 60;
        Kernel_Tick();
        TradeEvent tev; tev.Reset(); tev.type = TE_DealAdded;
        for (const auto& kv : mock_adapter.deals) {
            if (kv.second.direction == DEAL_DIR_OUT) tev.deal_ticket = kv.first;
        }
        Kernel_OnTradeEvent(tev);
        Telemetry st; State_Get(st);
        Kernel_Deinit(0);

        ECheck(init_ok && entered, "E2E-23a: swapped non-MT5 IPlatformAdapter initializes and enters position");
        ECheck(trailed && mock_adapter.closes == 1 && mock_adapter.open_pos.size() == 0 &&
               MathAbs(st.cum_pnl - 77.50) < 1e-6,
               "E2E-23b: swapped non-MT5 adapter trails, exits, and records TradeEvent PnL");
        ECheck(mock_sink.opens == 1 && mock_sink.writes > 0 && mock_sink.closes >= 1,
               "E2E-23c: swapped non-MT5 ILogSink receives open, writes, and close");

        Signals_ClearAll();
        ResetEnv(); // restores PlatformMT5_Bind()
    }

    // 24. Plug-and-play IStrategy hot-swap & automatic Reset() during Kernel_Init.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        CDummyBreakoutStrategy custom("HOT_SWAP", 90, ES_Short);
        Signals_ClearAll();
        Signals_RegisterStrategy(GetPointer(custom), TSB_MAGIC_BASE);

        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1;
        kcfg.entry_on_new_bar_only = false;
        kcfg.pm_cfg.trail.mode = PM_TRAIL_NONE;
        Kernel_Init(kcfg);
        ECheck(custom.m_entry.reset_calls == 1 && custom.m_exit.reset_calls == 1,
               "E2E-24a: Kernel_Init automatically invokes Reset() on registered IStrategy blocks");

        Kernel_Tick();
        ulong expected_magic = TSB::MagicFor("HOT_SWAP", TSB_MAGIC_BASE);
        ECheck(g_env().positions.size() == 1 && g_env().positions[0].type == POSITION_TYPE_SELL &&
               g_env().positions[0].magic == expected_magic,
               "E2E-24b: custom IStrategy places order with its own isolated hashed magic");

        custom.m_exit.fire = true;
        Kernel_Tick();
        ECheck(g_env().positions.empty(), "E2E-24c: custom IStrategy exit closes its own position cleanly");
        Kernel_Deinit(0);
        Signals_ClearAll();
    }

    // 25. Multi-strategy coexistence: strength priority + strict per-strategy exit ownership.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        CDummyBreakoutStrategy s_weak("STRAT_A", 65, ES_Long);
        CDummyBreakoutStrategy s_strong("STRAT_B", 92, ES_Long);
        Signals_ClearAll();
        Signals_RegisterStrategy(GetPointer(s_weak), TSB_MAGIC_BASE);
        Signals_RegisterStrategy(GetPointer(s_strong), TSB_MAGIC_BASE);

        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1;
        kcfg.entry_on_new_bar_only = false;
        kcfg.portfolio_max_concurrent = 1;
        kcfg.pm_cfg.trail.mode = PM_TRAIL_NONE;
        Kernel_Init(kcfg);
        Kernel_Tick();

        ulong magic_a = TSB::MagicFor("STRAT_A", TSB_MAGIC_BASE);
        ulong magic_b = TSB::MagicFor("STRAT_B", TSB_MAGIC_BASE);
        ECheck(magic_a != magic_b && g_env().positions.size() == 1 && g_env().positions[0].magic == magic_b,
               "E2E-25a: Portfolio picks stronger IStrategy under max_concurrent=1 with distinct magics");

        // Fire Strategy A exit -> MUST NOT close Strategy B's position!
        s_weak.m_exit.fire = true;
        Kernel_Tick();
        ECheck(g_env().positions.size() == 1 && g_env().positions[0].magic == magic_b,
               "E2E-25b: Strategy A exit cannot close Strategy B owned position");

        // Fire Strategy B exit -> closes Strategy B's position cleanly.
        s_strong.m_exit.fire = true;
        Kernel_Tick();
        ECheck(g_env().positions.empty(), "E2E-25c: Strategy B exit closes its own owned position");
        Kernel_Deinit(0);
        Signals_ClearAll();
    }

    // 26. P0-1: HF_Disconnected / HF_TradeDisabled short-circuits PM_Step and does NOT trip HF_ErrorStorm.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_StateErrorStormCount = 2;
        INP_PMTrailMode = PM_TRAIL_FIXED;
        INP_PMTrailFixedPts = 100.0;
        INP_PMBETriggerR = 0.0;
        INP_PMModifyThrottleSec = 0;
        INP_PMMinMovePoints = 10;
        OnInit();

        MockPos mp; mp.ticket = 9601; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.09500; mp.sl = 1.09400; mp.tp = 1.12000;
        mp.time = g_env().server_time - 600; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);
        g_env().bid = 1.10300; g_env().ask = 1.10310;
        g_env().connected = 1; g_env().trade_allowed = 1;
        Kernel_Tick();

        int mods_before = g_env().modify_calls;
        int closes_before = g_env().close_calls;
        g_env().modify_retcode_queue = { TRADE_RETCODE_CONNECTION, TRADE_RETCODE_CONNECTION, TRADE_RETCODE_CONNECTION };
        g_env().connected = 0;
        for (int i = 0; i < 4; ++i) { g_env().server_time += 10; Kernel_Timer(); }
        g_env().connected = 1;
        g_env().trade_allowed = 0;
        for (int i = 0; i < 4; ++i) { g_env().server_time += 10; Kernel_Timer(); }
        g_env().trade_allowed = 1;
        bool no_storm_offline = !State_HasHealth((uint)HF_ErrorStorm) &&
                                g_env().modify_calls == mods_before &&
                                g_env().close_calls == closes_before &&
                                g_env().positions.size() == 1;
        ECheck(no_storm_offline,
               "E2E-26: disconnect/trade-disabled skips PM broker calls and never trips HF_ErrorStorm");
        OnDeinit(0);
    }

    // 27. P0-2: Trailing SL respects StopLevel on existing pos.tp (freeze_level_pts == 0).
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_PMTrailMode = PM_TRAIL_FIXED;
        INP_PMTrailFixedPts = 100.0;
        INP_PMBETriggerR = 0.0;
        INP_PMModifyThrottleSec = 0;
        INP_StateErrorStormCount = 2;
        g_env().stop_level_pts = 30;
        g_env().freeze_level_pts = 0;
        g_env().enforce_stop_level_on_modify = true;
        OnInit();

        MockPos mp; mp.ticket = 9701; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.09500; mp.sl = 1.09400;
        mp.tp = 1.10315; // only 15 pts above bid (< stop_level_pts=30)
        mp.time = g_env().server_time - 600; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);
        g_env().bid = 1.10300; g_env().ask = 1.10310;
        int mods_before = g_env().modify_calls;
        for (int i = 0; i < 4; ++i) { g_env().server_time += 5; Kernel_Tick(); }
        Telemetry st; State_Get(st);
        ECheck(g_env().modify_calls == mods_before && st.total_errors == 0 && !State_HasHealth((uint)HF_ErrorStorm),
               "E2E-27: trailing skips cleanly when pos.tp is inside StopLevel (0 INVALID_STOPS errors)");
        OnDeinit(0);
    }

    // 28. P0-3: Unverified BRK_FAILED tracks unresolved deferral and binds on next reconcile to re-arm SL/TP.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 50;
        g_env().freeze_level_pts = 0;
        g_env().hide_positions_in_poll = true;
        ExecPolicy pol; pol.Reset(); pol.max_retries = 0; pol.fill_poll_ms = 0; pol.max_spread_pts = 50.0;
        Exec_SetPolicy(pol);
        Exec_ClearCache();
        Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);

        ExecRequest req; req.Reset();
        req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market;
        req.lots = 0.10; req.sl = g_env().bid - 0.00030; req.tp = g_env().bid + 0.00100;
        req.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        ExecReport rep = Exec_PlaceEntry(pol, req);
        bool failed_tracked = (rep.ret.code == RC_OK && rep.bracket_status == BRK_FAILED &&
                               ArraySize(g_oms_deferred) == 1 && g_oms_deferred[0].ticket == 0);

        g_env().hide_positions_in_poll = false;
        g_env().stop_level_pts = 10;
        ReconcileReport recon; Exec_Reconcile(recon);
        bool bound_ok = (ArraySize(g_oms_positions) == 1 && g_oms_positions[0].bracket_deferred &&
                         g_oms_deferred[0].ticket == g_oms_positions[0].ticket);
        MarketSnapshot mkt; Market_Snapshot("EURUSD", mkt);
        bool emg = false;
        RetInfo rearm = PM_RearmBrackets(g_oms_positions[0], mkt, g_env().server_time + 5, 3, 1, emg);
        ECheck(failed_tracked && bound_ok && rearm.code == RC_OK && g_env().positions[0].sl > 0.0,
               "E2E-28: BRK_FAILED tracks unresolved deferral, binds on reconcile, and re-arms SL/TP");
    }

    // 29. P0-4: Fixed batch margin budget enforces max_margin_usage_pct across multiple signals.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MqlArray<EntrySignal> msigs(3);
        for (int i = 0; i < 3; ++i) {
            msigs[i].Reset();
            msigs[i].symbol = "EURUSD"; msigs[i].side = ES_Long; msigs[i].order_kind = OK_Market;
            msigs[i].entry_price = 1.10000; msigs[i].sl_price = 1.09990; msigs[i].tp_price = 1.10020;
            msigs[i].strength_0_100 = 80 - i;
            msigs[i].strategy_tag = "MB_" + IntegerToString(i);
        }
        RiskContext rc;
        rc.equity = 50000.0; rc.margin_free = 10000.0; rc.risk_per_trade = 1.0;
        rc.min_rr = 1.5; rc.min_stop_pts = 5.0; rc.max_margin_usage_pct = 50.0; // $5,000 fixed budget
        MqlArray<OrderIntent> intents;
        bool retryable = false;
        int cnt = Risk_BuildIntents(rc, msigs, TSB_MAGIC_BASE, intents, retryable);
        double total_margin = 0.0;
        for (int i = 0; i < cnt; ++i) {
            double m = 0.0;
            OrderCalcMargin(ORDER_TYPE_BUY, "EURUSD", intents[i].sizing.lots, 1.10000, m);
            total_margin += m;
        }
        ECheck(cnt >= 1 && total_margin <= 5000.0 + 1e-6,
               "E2E-29: Risk_BuildIntents caps cumulative batch margin at 50% fixed budget");
    }

    // 30. P0-5 & State invariants: equity <= 0 triggers DD/Kill, backward clock ignored, entries_sent counts RC_OK only.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        StateConfig scfg; scfg.Reset();
        scfg.max_daily_dd_pct = 5.0; scfg.kill_on_daily_dd = true;
        datetime d1 = 1735689600;
        State_Init(scfg, 10000.0, d1);
        g_env().equity = 0.0; g_env().balance = 0.0; g_env().margin_free = 0.0;
        double eq = -1, bal = -1, mf = -1;
        bool acc_ok = Platform_GetAccountInfo(eq, bal, mf);
        State_UpdateAccount(eq, d1 + 60);
        bool dd_zero = (acc_ok && eq == 0.0 && State_HasHealth((uint)HF_DailyDDReached) && State_IsKillActive());

        State_UpdateAccount(9900.0, d1 - 86400); // backward clock jitter must NOT clear DD latch
        bool jitter_safe = State_HasHealth((uint)HF_DailyDDReached);

        State_RecordExec(RetMake(RC_FATAL, 10016, "FAIL"));
        Telemetry st; State_Get(st);
        bool count_fail_ok = (st.entries_sent == 0);
        State_RecordExec(RetOk("OK"));
        State_Get(st);
        bool count_ok = (st.entries_sent == 1);

        ECheck(dd_zero && jitter_safe && count_fail_ok && count_ok,
               "E2E-30: equity<=0 triggers DD/Kill, backward clock ignored, entries_sent counts RC_OK only");
    }

    // 31. P0-6: Market & Close INVALID_FILL fallback + RETURN restricted to EXCHANGE.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().exec_mode = SYMBOL_TRADE_EXECUTION_INSTANT;
        g_env().filling_modes = 0;
        ENUM_ORDER_TYPE_FILLING inst_fill = MT5_ResolveFilling("EURUSD", ORDER_FILLING_RETURN, true);
        g_env().exec_mode = SYMBOL_TRADE_EXECUTION_EXCHANGE;
        ENUM_ORDER_TYPE_FILLING exch_fill = MT5_ResolveFilling("EURUSD", ORDER_FILLING_RETURN, true);
        bool mode_ok = (inst_fill != ORDER_FILLING_RETURN && exch_fill == ORDER_FILLING_RETURN);

        g_env().exec_mode = SYMBOL_TRADE_EXECUTION_MARKET;
        g_env().filling_modes = SYMBOL_FILLING_FOK | SYMBOL_FILLING_IOC;
        g_env().reject_market_fok = true;
        SendRequest sreq; sreq.Reset();
        sreq.symbol = "EURUSD"; sreq.side = ES_Long; sreq.kind = OK_Market;
        sreq.volume = 0.10; sreq.price = g_env().ask; sreq.auto_filling = true; sreq.filling = FP_FOK;
        SendResult sres;
        RetInfo sret = Platform_SendOrder(sreq, sres);
        bool mkt_ok = (sret.code == RC_OK && g_env().last_filling == ORDER_FILLING_IOC && g_env().positions.size() == 1);

        g_env().reject_close_ioc = true;
        ulong pt = g_env().positions[0].ticket;
        RetInfo cret = Platform_ClosePosition(pt, 10);
        bool cls_ok = (cret.code == RC_OK && g_env().last_filling == ORDER_FILLING_FOK && g_env().positions.empty());

        ECheck(mode_ok && mkt_ok && cls_ok,
               "E2E-31: RETURN restricted to EXCHANGE; market & close fallback cleanly on INVALID_FILL");
    }

    // 32. P1-7, P1-8, P1-9: same-bar retry queue on once_per_bar=true, Configure preserves owned_magic, XR_Reverse guards.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        INP_KernelSymbol = "EURUSD";
        INP_KernelEntryOnNewBarOnly = true;
        INP_EntryOncePerBar = true;
        INP_EntryFastEMA = 5; INP_EntrySlowEMA = 12; INP_EntryATRPeriod = 5;
        INP_ExecMaxRetries = 0;
        INP_ExecMaxSpreadPts = 20.0;
        INP_PMTrailMode = PM_TRAIL_NONE;
        OnInit();

        datetime bar_t = 1735689600;
        SetCrossBars(bar_t, true);
        g_env().send_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_DONE };
        Kernel_Tick(); // hits REQUOTE -> queues retry signal on same bar despite once_per_bar=true
        bool queued = g_env().positions.empty();
        g_env().server_time = bar_t + 90;
        Kernel_Tick(); // retries queued signal on same bar and enters!
        bool retried_ok = (queued && g_env().positions.size() == 1);
        OnDeinit(0);

        CEMACrossStrategy ems;
        ems.BindMagicBase(TSB_MAGIC_BASE);
        EMACrossConfig ec; ec.Reset();
        ec.fast_ema = 5; ec.slow_ema = 12; ec.atr_period = 5;
        ec.enable_entry = false; ec.enable_exit = true; ec.allow_reverse = true;
        ec.min_strength = 60; ec.owned_magic = 0;
        ems.Configure(ec);
        PositionInfo p; p.Reset();
        p.ticket = 1; p.symbol = "EURUSD"; p.is_long = true; p.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        SetCrossBars(bar_t + 3600, false);
        MqlArray<Bar> bb;
        Platform_CopyBars("EURUSD", TF_H1, 60, bb);
        MarketSnapshot mkt; Market_Snapshot("EURUSD", mkt);
        ExitAdvice adv;
        bool rev_guarded = ems.ExitBlock()->Evaluate(p, TF_H1, mkt, bb, adv) &&
                           adv.exit_now && adv.reason == XR_Signal; // preserved owned_magic + blocked XR_Reverse when enable_entry=false!

        ECheck(retried_ok && rev_guarded,
               "E2E-32: same-bar retry queue works with once_per_bar=true; Configure keeps owned_magic; XR_Reverse checks enable_entry");
        INP_ExecMaxRetries = 3;
        INP_ExecMaxSpreadPts = 30.0;
    }

    // 33. P1-10 & P1-12: TIMEOUT-but-filled dedup prevents duplicate order; RC_SKIPPED rearm keeps broker SL/TP.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().timeout_still_filled = true;
        g_env().stop_level_pts = 10; g_env().freeze_level_pts = 0;
        ExecPolicy pol; pol.Reset(); pol.max_retries = 2; pol.retry_backoff_ms = 0; pol.max_spread_pts = 50.0;
        Exec_SetPolicy(pol);
        Exec_ClearCache();
        Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);

        ExecRequest req; req.Reset();
        req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market;
        req.lots = 0.10; req.sl = g_env().bid - 0.00200; req.tp = g_env().bid + 0.00400;
        req.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        ExecReport rep = Exec_PlaceEntry(pol, req);
        bool dedup_ok = (rep.ret.code == RC_OK && rep.ret.msg == "RECOVERED_AFTER_RETRY" &&
                         g_env().send_calls == 1 && g_env().positions.size() == 1);

        // P1-12: verify Exec_UpdateBracketRearmState(ticket, true, 0.0, 0.0, now) preserves actual SL/TP.
        g_env().positions[0].sl = 1.09777;
        g_env().positions[0].tp = 1.10555;
        Exec_MarkBracketDeferred(g_env().positions[0].ticket, "EURUSD", 1.09500, 1.11000, 0.0, 0.0);
        ReconcileReport recon; Exec_Reconcile(recon);
        Exec_UpdateBracketRearmState(g_oms_positions[0].ticket, true, 0.0, 0.0, g_env().server_time);
        bool keep_sltp = (MathAbs(g_oms_positions[0].sl - 1.09777) < 1e-6 &&
                          MathAbs(g_oms_positions[0].tp - 1.10555) < 1e-6);

        ECheck(dedup_ok && keep_sltp,
               "E2E-33: TIMEOUT-but-filled recovers without duplicate send; RC_SKIPPED rearm preserves broker SL/TP");
    }
}

struct BTResult {
    string label;
    string tf_name;
    int bars = 0;
    int trades = 0;
    int wins = 0;
    int losses = 0;
    double gross_win = 0.0;
    double gross_loss = 0.0;
    double net_pnl = 0.0;
    double max_dd_pct = 0.0;
    int trails = 0;
    int errors = 0;
    bool ok_life = false;
    bool ok_trades = false;
};

static BTResult RunRealBacktest(const string& sym,
                                const string& csv_path,
                                ENUM_TIMEFRAMES tf,
                                const string& tf_name,
                                int digits,
                                double point,
                                double tick_size,
                                double tick_value,
                                double spread_pts,
                                int fast_ema,
                                int slow_ema,
                                ENUM_PM_TrailMode trail_mode,
                                bool allow_reverse,
                                bool inject_faults,
                                const string& label) {
    BTResult r;
    r.label = label;
    r.tf_name = tf_name;
    auto asc = LoadCSV(csv_path);
    r.bars = static_cast<int>(asc.size());
    if (r.bars < 200) {
        r.ok_life = false;
        r.ok_trades = false;
        return r;
    }

    ResetEnv(sym, ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
    g_env().chart_tf = tf;
    g_env().digits = digits;
    g_env().point = point;
    g_env().tick_size = tick_size;
    g_env().tick_value = tick_value;
    g_env().tick_value_loss = tick_value;
    g_env().tick_value_profit = tick_value;
    g_env().stop_level_pts = 10;
    g_env().freeze_level_pts = 5;
    g_env().equity = 10000.0;
    g_env().balance = 10000.0;
    g_env().margin_free = 10000.0;
    g_env().calc_pnl = true;
    g_env().commission_per_lot = 7.0;

    INP_KernelSymbol = sym;
    INP_KernelTimeframe = tf;
    INP_KernelUseTimer = false;
    INP_KernelEntryOnNewBarOnly = !inject_faults;
    INP_KernelLogToFile = false;
    INP_MarketMaxStaleSec = std::max(3600, PeriodSeconds(tf) * 3);
    INP_StateMaxDailyDDPct = 0.0;
    INP_StateErrorStormCount = inject_faults ? 20 : 5;
    INP_StateLogTelemetry = false;
    INP_EntryEnableEMA = true;
    INP_EntryFastEMA = fast_ema;
    INP_EntrySlowEMA = slow_ema;
    INP_EntryATRPeriod = 14;
    INP_EntryStopATRMult = 2.0;
    INP_EntryTakeATRMult = 3.0;
    INP_EntryStrengthThreshold = 60;
    INP_EntryOncePerBar = true;
    INP_ExitEnableEMACross = true;
    INP_ExitAllowReverse = allow_reverse;
    INP_ExitMaxHoldBars = (tf == PERIOD_D1 ? 60 : 240);
    INP_RiskPerTradePct = 1.0;
    INP_MinRiskReward = 1.4;
    INP_RiskMinStopPts = 5.0;
    INP_RiskMaxMarginPct = 50.0;
    INP_PortfolioMaxConcurrent = 1;
    INP_PortfolioMaxPerSymbol = 1;
    INP_PortfolioAllowHedgingSymbol = false;
    INP_ExecMaxSpreadPts = 80.0;
    INP_ExecMaxRetries = 2;
    INP_ExecRetryBackoffMs = 0;
    INP_PMTrailMode = trail_mode;
    INP_PMBETriggerR = 1.0;
    INP_PMBEBufferPts = 5.0;
    INP_PMMinMovePoints = 20;
    INP_PMModifyThrottleSec = 0;
    INP_PMMaxModPerMin = 60;
    INP_PMMaxSpreadForTrail = 80.0;

    const double start_eq = 10000.0;
    const double half_spread = (spread_pts * point) * 0.5;
    double peak_eq = start_eq;

    OnInit();
    int lookback = std::max(slow_ema * 3 + 20, 120);
    int mods_before = g_env().modify_calls;
    size_t last_seen_closed = 0;

    for (int i = lookback; i < r.bars; ++i) {
        const MqlRates& cur = asc[static_cast<size_t>(i)];
        g_env().bars.clear();
        int take = std::min(lookback, i + 1);
        g_env().bars.reserve(static_cast<size_t>(take));
        for (int s = 0; s < take; ++s) {
            g_env().bars.push_back(asc[static_cast<size_t>(i - s)]);
        }

        if (inject_faults) {
            if (i % 500 == 250) {
                g_env().send_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_DONE };
            }
            if (i % 1200 == 600) {
                OnDeinit(0);
                OnInit();
            }
            g_env().snapshot_fail = (i % 400 == 100);
            g_env().ask = (i % 350 == 50) ? (cur.close + 0.00120) : (cur.close + half_spread);
        } else {
            g_env().snapshot_fail = false;
        }

        std::vector<ulong> hit_tickets;
        for (const auto& p : g_env().positions) {
            if (p.type == POSITION_TYPE_BUY) {
                double bar_bid_lo = cur.low - half_spread;
                double bar_bid_hi = cur.high - half_spread;
                if (p.sl > 0.0 && bar_bid_lo <= p.sl) {
                    hit_tickets.push_back(p.ticket);
                    g_env().bid = p.sl; g_env().ask = p.sl + spread_pts * point;
                } else if (p.tp > 0.0 && bar_bid_hi >= p.tp) {
                    hit_tickets.push_back(p.ticket);
                    g_env().bid = p.tp; g_env().ask = p.tp + spread_pts * point;
                }
            } else {
                double bar_ask_hi = cur.high + half_spread;
                double bar_ask_lo = cur.low + half_spread;
                if (p.sl > 0.0 && bar_ask_hi >= p.sl) {
                    hit_tickets.push_back(p.ticket);
                    g_env().ask = p.sl; g_env().bid = p.sl - spread_pts * point;
                } else if (p.tp > 0.0 && bar_ask_lo <= p.tp) {
                    hit_tickets.push_back(p.ticket);
                    g_env().ask = p.tp; g_env().bid = p.tp - spread_pts * point;
                }
            }
        }
        g_env().server_time = cur.time;
        for (ulong t : hit_tickets) {
            CTrade sim_close;
            sim_close.SetExpertMagicNumber(0);
            sim_close.PositionClose(t, 10);
        }

        g_env().bid = cur.close - half_spread;
        if (!inject_faults || i % 350 != 50)
            g_env().ask = cur.close + half_spread;
        g_env().server_time = cur.time + 1;

        while (last_seen_closed < g_env().closed_deals_log.size()) {
            MqlTradeTransaction tx; tx.type = TRADE_TRANSACTION_DEAL_ADD;
            tx.deal = g_env().closed_deals_log[last_seen_closed++];
            MqlTradeRequest tr; MqlTradeResult tres;
            OnTradeTransaction(tx, tr, tres);
        }

        Kernel_Tick();

        while (last_seen_closed < g_env().closed_deals_log.size()) {
            MqlTradeTransaction tx; tx.type = TRADE_TRANSACTION_DEAL_ADD;
            tx.deal = g_env().closed_deals_log[last_seen_closed++];
            MqlTradeRequest tr; MqlTradeResult tres;
            OnTradeTransaction(tx, tr, tres);
        }

        if (g_env().equity > peak_eq) peak_eq = g_env().equity;
        double dd = (peak_eq - g_env().equity) / peak_eq * 100.0;
        if (dd > r.max_dd_pct) r.max_dd_pct = dd;
    }

    const MqlRates& last = asc.back();
    g_env().snapshot_fail = false;
    g_env().bid = last.close - half_spread;
    g_env().ask = last.close + half_spread;
    g_env().server_time = last.time + 2;
    PM_ForceExit(sym, XR_SessionEnd, "EOT_FLATTEN");
    while (last_seen_closed < g_env().closed_deals_log.size()) {
        MqlTradeTransaction tx; tx.type = TRADE_TRANSACTION_DEAL_ADD;
        tx.deal = g_env().closed_deals_log[last_seen_closed++];
        MqlTradeRequest tr; MqlTradeResult tres;
        OnTradeTransaction(tx, tr, tres);
    }

    for (const auto& kv : g_env().deals) {
        if (kv.second.entry == DEAL_ENTRY_OUT) {
            r.trades++;
            double pnl = kv.second.profit + kv.second.commission * 2.0;
            if (pnl >= 0.0) { r.wins++; r.gross_win += pnl; }
            else { r.losses++; r.gross_loss += std::fabs(pnl); }
        }
    }
    r.net_pnl = g_env().balance - start_eq;
    r.trails = g_env().modify_calls - mods_before;

    Telemetry st; State_Get(st);
    r.errors = st.total_errors;

    r.ok_life = (std::isfinite(r.net_pnl) && g_env().positions.empty() && g_env().balance > 0.0 &&
                 (inject_faults || r.errors == 0));
    r.ok_trades = (r.trades > 0);

    OnDeinit(0);
    return r;
}

int main() {
    RunScenarios();

    std::fflush(stdout);
    int saved_fd = dup(fileno(stdout));
    FILE* nullf = std::fopen("/dev/null", "w");
    dup2(fileno(nullf), fileno(stdout));

    const string data_dir = "__DATA_DIR__";
    std::vector<BTResult> results;
    results.push_back(RunRealBacktest("EURUSD", data_dir + "/EURUSD_M1.csv",  PERIOD_M1,  "M1",  5, 0.00001, 0.00001, 1.0, 12.0, 21, 55, PM_TRAIL_ATR,     false, false, "EURUSD M1  EMA21/55 ATR-Trail"));
    results.push_back(RunRealBacktest("EURUSD", data_dir + "/EURUSD_M1.csv",  PERIOD_M1,  "M1*", 5, 0.00001, 0.00001, 1.0, 12.0, 12, 26, PM_TRAIL_ATR,     true,  true,  "EURUSD M1  CHAOS+RESTART"));
    results.push_back(RunRealBacktest("EURUSD", data_dir + "/EURUSD_M15.csv", PERIOD_M15, "M15", 5, 0.00001, 0.00001, 1.0, 12.0, 21, 55, PM_TRAIL_ATR,     false, false, "EURUSD M15 EMA21/55 ATR-Trail"));
    results.push_back(RunRealBacktest("EURUSD", data_dir + "/EURUSD_H1.csv",  PERIOD_H1,  "H1",  5, 0.00001, 0.00001, 1.0, 12.0, 21, 55, PM_TRAIL_ATR,     false, false, "EURUSD H1  EMA21/55 ATR-Trail"));
    results.push_back(RunRealBacktest("EURUSD", data_dir + "/EURUSD_H1.csv",  PERIOD_H1,  "H1",  5, 0.00001, 0.00001, 1.0, 12.0, 12, 26, PM_TRAIL_BE_ONLY, true,  false, "EURUSD H1  EMA12/26 BE+Reverse"));
    results.push_back(RunRealBacktest("EURUSD", data_dir + "/EURUSD_H4.csv",  PERIOD_H4,  "H4",  5, 0.00001, 0.00001, 1.0, 12.0, 21, 55, PM_TRAIL_ATR,     false, false, "EURUSD H4  EMA21/55 ATR-Trail"));
    results.push_back(RunRealBacktest("EURUSD", data_dir + "/EURUSD_D1.csv",  PERIOD_D1,  "D1",  5, 0.00001, 0.00001, 1.0, 15.0, 21, 55, PM_TRAIL_ATR,     false, false, "EURUSD D1  EMA21/55 ATR-Trail"));
    results.push_back(RunRealBacktest("GBPUSD", data_dir + "/GBPUSD_H1.csv",  PERIOD_H1,  "H1",  5, 0.00001, 0.00001, 1.0, 15.0, 21, 55, PM_TRAIL_ATR,     false, false, "GBPUSD H1  EMA21/55 ATR-Trail"));
    results.push_back(RunRealBacktest("USDJPY", data_dir + "/USDJPY_H1.csv",  PERIOD_H1,  "H1",  3, 0.001,   0.001,   0.67,14.0, 21, 55, PM_TRAIL_ATR,     false, false, "USDJPY H1  EMA21/55 ATR-Trail"));

    std::fflush(stdout);
    dup2(saved_fd, fileno(stdout));
    close(saved_fd);
    std::fclose(nullf);

    std::printf("[BACKTEST] Real multi-timeframe FX framework stress results ($10k, 1%% risk, $7/lot comm):\n");
    int total_bars = 0, total_trades = 0, total_trails = 0;
    for (const auto& r : results) {
        total_bars += r.bars; total_trades += r.trades; total_trails += r.trails;
        const double pf = (r.gross_loss > 0.0 ? r.gross_win / r.gross_loss : (r.gross_win > 0.0 ? 99.99 : 0.0));
        const double wr = (r.trades > 0 ? 100.0 * r.wins / r.trades : 0.0);
        std::printf("[BACKTEST]   %-30s | bars=%5d trades=%3d W/L=%3d/%3d (%4.1f%%) | Net=%+8.2f | PF=%.2f | MaxDD=%5.2f%% | Trails=%3d | Errs=%d\n",
                    r.label.c_str(), r.bars, r.trades, r.wins, r.losses, wr, r.net_pnl, pf, r.max_dd_pct, r.trails, r.errors);
        ECheck(r.ok_life, r.label + ": clean lifecycle, flattened EOT, valid balance/equity");
        ECheck(r.ok_trades, r.label + ": exercised real entry/exit/OMS pipeline");
    }
    std::printf("[BACKTEST]   TOTALS: %d bars processed, %d trades executed, %d trail/SL modifications\n",
                total_bars, total_trades, total_trails);

    std::printf("E2E_AND_BACKTEST SUMMARY: passed=%d failed=%d -> %s\n",
                g_e2e_pass, g_e2e_fail, (g_e2e_fail == 0 ? "PASS" : "FAIL"));
    return (g_e2e_fail == 0 ? 0 : 1);
}
""".replace("__DATA_DIR__", str(DATA_DIR))


def main():
    files = gather_files()
    static_checks(files)
    ok = len(static_errors) == 0

    with tempfile.TemporaryDirectory(prefix="shatrade_test_") as td:
        tmp = Path(td)
        scripts = [
            "Test_Adapter_SymbolInfo",
            "Test_Portfolio_TieBreak",
            "Test_PM_Trailing",
            "Test_Reconcile",
            "Test_E2E_Integration",
        ]
        for s in scripts:
            p = ROOT / "SHATrade" / "Scripts" / f"{s}.mq5"
            if not build_and_run(s, p, SCRIPT_MAIN, tmp):
                ok = False

        bt_harness = '#include <unistd.h>\n' + E2E_BACKTEST_HARNESS
        if not build_and_run("Main_E2E_And_Backtest", ROOT / "SHATrade" / "Platform" / "MT5" / "Main.mq5", bt_harness, tmp):
            ok = False

    if ok:
        print("\n=== ALL STATIC, PORTABILITY, UNIT, E2E & REAL-HISTORY BACKTEST CHECKS PASSED ===")
        return 0
    print("\n=== ONE OR MORE CHECKS FAILED ===")
    return 1


if __name__ == "__main__":
    sys.exit(main())
