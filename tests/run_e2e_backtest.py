#!/usr/bin/env python3
"""
SHATrade v4.5 Headless Verification, 2-Bucket Portability, E2E Stress & MTF Backtest Runner.
Runs:
  1. Strict DAG + Bucket 1 Portability Gate + Preset Parity Gate
  2. All 6 MQL5 test scripts compiled against tests/mql5_shim.hpp
  3. E2E Kernel stress, regression, persistence, futures, AMP Option A & portability scenarios (tests/e2e_harness.cpp)
  4. 9 deterministic offline FX backtests (M1/M15/H1/H4/D1) + 2 multi-week CME MES Futures/AMP backtests
"""
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TESTS_DIR = Path(__file__).resolve().parent
SHIM = TESTS_DIR / "mql5_shim.hpp"
HARNESS = TESTS_DIR / "e2e_harness.cpp"
DATA_DIR = TESTS_DIR / "data"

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
    "MarketConfig|MarketMetaEntry|MarketSessionEntry|RiskContext|SizingDecision|OrderIntent|ExecPolicy|"
    "ExecRequest|ExecReport|DeferredBracket|ReconcileReport|PortfolioState|"
    "PMTrailConfig|PMConfig|PMPositionTrack|PMTrailDecision|"
    "PMStepResult|KernelConfig|KernelContext|EMACrossConfig|MaxHoldConfig|RetInfo|AMPFuturesConfig|"
    "CoordExposure|CoordTotals|S6BProfile|S6BWeatherInfo|S6BSetup|S6BTriggerConfig|S6BExitConfig"
)

static_errors = []


def sfail(msg):
    static_errors.append(msg)
    print(f"[STATIC FAIL] {msg}")


def gather_files():
    return sorted(list((ROOT / "SHATrade").rglob("*.mqh")) + list((ROOT / "SHATrade").rglob("*.mq5")))


_LEX_RE = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/', flags=re.S)


def strip_comments(text):
    # Single-pass lexer so // or /* inside string literals are preserved while comments are removed.
    return _LEX_RE.sub(lambda m: m.group(0) if m.group(0).startswith('"') else "", text)


def strip_strings(text):
    return _LEX_RE.sub(lambda m: '""' if m.group(0).startswith('"') else m.group(0), text)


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


def collect_mt5_input_files():
    inputs_path = (ROOT / "SHATrade" / "Platform" / "MT5" / "Inputs.mqh").resolve()
    mt5_dir = inputs_path.parent
    input_files = []
    seen = set()
    queue = [inputs_path]
    while queue:
        cur = queue.pop(0)
        if cur in seen or not cur.is_file():
            continue
        seen.add(cur)
        input_files.append(cur)
        code = strip_comments(cur.read_text(encoding="utf-8"))
        for inc in re.findall(r'^\s*#include\s+"([^"]+)"', code, flags=re.M):
            target = (cur.parent / inc).resolve()
            if mt5_dir in target.parents and target not in seen:
                queue.append(target)
    return input_files


def extract_table_keys(text, heading_prefix):
    lines = text.splitlines()
    idx = next((i for i, ln in enumerate(lines) if ln.startswith(heading_prefix)), None)
    if idx is None:
        return None
    keys = set()
    for ln in lines[idx + 1:]:
        stripped = ln.strip()
        if stripped.startswith("#") or stripped == "---":
            break
        m = re.match(r"^\|\s*\*\*([^*]+)\*\*[^|]*\|", stripped)
        if m:
            keys.add(m.group(1).strip())
    return keys


def _check_set_sync(label, doc_keys, repo_keys):
    if doc_keys is None:
        sfail(f"SHATrade_Guide.md: missing section heading for {label}")
        return
    missing = sorted(repo_keys - doc_keys)
    stale = sorted(doc_keys - repo_keys)
    if missing:
        sfail(f"SHATrade_Guide.md: missing {label}: {missing}")
    if stale:
        sfail(f"SHATrade_Guide.md: stale {label}: {stale}")


def check_guide_sync(input_files):
    guide = ROOT / "SHATrade_Guide.md"
    if not guide.is_file():
        sfail("SHATrade_Guide.md: file missing")
        return
    raw = guide.read_bytes()
    if b"\r\n" in raw:
        sfail("SHATrade_Guide.md: contains CRLF line endings")
    text = raw.decode("utf-8")

    opens = len(re.findall(r"^```mermaid\s*$", text, flags=re.M))
    closes = len(re.findall(r"^```\s*$", text, flags=re.M))
    if opens < 1 or opens != closes:
        sfail(f"SHATrade_Guide.md: invalid Mermaid fences (opens={opens}, closes={closes})")
    for m in re.finditer(r"```mermaid\n(.*?)```", text, flags=re.S):
        if re.search(r"<[a-zA-Z/][^>]*>", m.group(1)):
            sfail("SHATrade_Guide.md: HTML tag found inside Mermaid diagram")

    for lnk in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
        if lnk.startswith(("http://", "https://", "#")):
            continue
        target = lnk.split("#", 1)[0]
        if target and not (ROOT / target).exists():
            sfail(f"SHATrade_Guide.md: broken relative link '{lnk}'")

    repo_groups = set()
    for inp_f in input_files:
        code = strip_comments(inp_f.read_text(encoding="utf-8"))
        repo_groups.update(re.findall(r'^\s*input\s+group\s+"([^"]+)"', code, flags=re.M))
    _check_set_sync("input groups", extract_table_keys(text, "### MT5 Input Groups at a Glance"), repo_groups)

    repo_core = {d.name for d in (ROOT / "SHATrade" / "Core").iterdir() if d.is_dir()}
    _check_set_sync("Core blocks", extract_table_keys(text, "#### Bucket 1 — Core Engine"), repo_core)

    doc_strats_raw = extract_table_keys(text, "#### Bucket 1 — Plug-and-Play Strategies")
    doc_strats = None if doc_strats_raw is None else {k.split("/")[0].strip() for k in doc_strats_raw}
    repo_strats = {d.name for d in (ROOT / "SHATrade" / "Strategies").iterdir() if d.is_dir()}
    _check_set_sync("Strategies", doc_strats, repo_strats)

    brokers_dir = ROOT / "SHATrade" / "Platform" / "MT5" / "Brokers"
    repo_b2 = {"Platform/MT5"} | ({p.stem for p in brokers_dir.glob("*.mqh")} if brokers_dir.is_dir() else set())
    _check_set_sync("Bucket 2 modules", extract_table_keys(text, "#### Bucket 2 — Platform & Broker Shell"), repo_b2)

    preset_dir = ROOT / "presets"
    if preset_dir.is_dir():
        for pf in sorted(preset_dir.glob("*.set")):
            if f"presets/{pf.name}" not in text:
                sfail(f"SHATrade_Guide.md: missing preset 'presets/{pf.name}'")


def check_presets(input_files):
    declared_types = {}
    for inp_f in input_files:
        code = strip_comments(inp_f.read_text(encoding="utf-8"))
        for typ, name in re.findall(r"^\s*input\s+(?!group\b)([A-Za-z0-9_]+)\s+([A-Za-z0-9_]+)\s*=", code, flags=re.M):
            if name in declared_types:
                sfail(f"{inp_f.relative_to(ROOT)}: duplicate input '{name}'")
            declared_types[name] = typ
    hhmm_keys = {
        "INP_MarketSessionStart", "INP_MarketSessionEnd", "INP_MarketEntryCutoff",
        "INP_MarketBreakStart", "INP_MarketBreakEnd", "INP_MarketFriFlatten",
        "INP_AMPEntryCutoff", "INP_AMPFlatten",
    }
    preset_dir = ROOT / "presets"
    if not preset_dir.is_dir():
        return
    for pf in sorted(preset_dir.glob("*.set")):
        for lineno, raw in enumerate(pf.read_text(encoding="utf-8").splitlines(), 1):
            line = raw.strip()
            if not line or line.startswith(";"):
                continue
            if "=" not in line:
                sfail(f"{pf.relative_to(ROOT)}:{lineno}: invalid preset line '{line}'")
                continue
            k, v = (p.strip() for p in line.split("=", 1))
            if k not in declared_types:
                sfail(f"{pf.relative_to(ROOT)}:{lineno}: unknown input key '{k}' not in Inputs.mqh")
                continue
            typ = declared_types[k]
            if typ == "bool" and v not in ("true", "false"):
                sfail(f"{pf.relative_to(ROOT)}:{lineno}: invalid bool '{v}' for {k}")
            elif typ in ("int", "ulong") or typ.startswith("ENUM_"):
                if not re.fullmatch(r"-?\d+", v) or (typ == "ulong" and int(v) < 0):
                    sfail(f"{pf.relative_to(ROOT)}:{lineno}: invalid {typ} '{v}' for {k}")
            elif typ == "double":
                try:
                    fv = float(v)
                    if not (fv == fv and abs(fv) != float("inf")):
                        raise ValueError("non-finite")
                except ValueError:
                    sfail(f"{pf.relative_to(ROOT)}:{lineno}: invalid double '{v}' for {k}")
            elif k in hhmm_keys and v != "":
                allow_24 = k in ("INP_MarketSessionEnd", "INP_MarketBreakEnd")
                m = re.fullmatch(r"(\d{2}):(\d{2})", v)
                if not m:
                    sfail(f"{pf.relative_to(ROOT)}:{lineno}: invalid HH:MM '{v}' for {k}")
                else:
                    hh, mm = int(m.group(1)), int(m.group(2))
                    if not ((0 <= hh <= 23 and 0 <= mm <= 59) or (allow_24 and hh == 24 and mm == 0)):
                        sfail(f"{pf.relative_to(ROOT)}:{lineno}: out-of-range HH:MM '{v}' for {k}")
            elif k == "INP_MarketEarlyCloseDates" and v != "":
                for tok in (t.strip() for t in v.split(",") if t.strip()):
                    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})=(\d{2}):(\d{2})", tok)
                    if not m:
                        sfail(f"{pf.relative_to(ROOT)}:{lineno}: invalid early-close entry '{tok}'")
                    else:
                        yr, mo, da, hh, mm = map(int, m.groups())
                        if not (1970 <= yr <= 2100 and 1 <= mo <= 12 and 1 <= da <= 31 and 0 <= hh <= 23 and 0 <= mm <= 59):
                            sfail(f"{pf.relative_to(ROOT)}:{lineno}: out-of-range early-close entry '{tok}'")


def static_checks(files):
    print(f"=== Static checks on {len(files)} MQL5 files (2-Bucket v4.5) ===")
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
        (r"\b(SymbolName|SymbolsTotal)\s*\(", "SymbolName/SymbolsTotal API"),
        (r"\bCopyRates\b|\biTime\s*\(|\biBarShift\s*\(|\bBars\s*\(", "MT5 rates/bar API"),
        (r"\b(iClose|iOpen|iHigh|iLow|iVolume|iTickVolume|iRealVolume|iBars)\s*\(", "MT5 i* series API"),
        (r"\b(CopyClose|CopyOpen|CopyHigh|CopyLow|CopyTime|CopyTickVolume|CopyRealVolume|CopySpread|CopyBuffer)\s*\(", "MT5 Copy* API"),
        (r"\b(iMA|iATR|iRSI|iMACD|iBands|iStochastic|iCustom|IndicatorRelease)\s*\(", "MT5 indicator handle API"),
        (r"\bAccountInfoDouble\b|\bAccountInfoInteger\b|\bTerminalInfoInteger\b|\bMQLInfoInteger\b", "Account/Terminal/MQLInfo API"),
        (r"\b(SymbolInfoString|AccountInfoString|TerminalInfoDouble|TerminalInfoString|MQLInfoString)\s*\(", "MT5 *InfoString/Double API"),
        (r"\bHistorySelect\s*\(|\bHistoryDealSelect\b|\bHistorySelectByPosition\b|\bHistoryDealsTotal\b|\bHistoryDealGet\w+\b", "History* API"),
        (r"\b(OrderSend|OrderSendAsync|OrderCheck)\s*\(|\bPositionGet\w+\s*\(|\bOrderGet\w+\s*\(", "MT5 direct Order/Position API"),
        (r"\bMarketBook\w*\s*\(", "MT5 MarketBook API"),
        (r"\bTimeCurrent\s*\(|\bTimeTradeServer\s*\(|\bTimeToStruct\s*\(|\bTimeToString\s*\(|\bTimeLocal\s*\(|\bTimeGMT\s*\(", "MT5 time API"),
        (r"\bPeriodSeconds\s*\(|\bGetTickCount\s*\(|\bGetMicrosecondCount\s*\(", "MT5 timing API"),
        (r"\bTIME_DATE\b|\bTIME_SECONDS\b", "MT5 TIME_* enum"),
        (r"\bFile[A-Z]\w*\s*\(|\bFolder[A-Z]\w*\s*\(", "MT5 file/folder I/O API"),
        (r"\bPrintFormat\s*\(|\bPrint\s*\(|\bComment\s*\(|\bAlert\s*\(|\bSendNotification\s*\(|\bSendMail\s*\(|\bWebRequest\s*\(", "MT5 UI/Print/Net API"),
        (r"\bGlobalVariable\w+\s*\(|\bObject(Create|Delete|Find|Set\w*|Get\w*|Move|Name|Total)\s*\(", "MT5 GlobalVariable/Object API"),
        (r"\b(ChartID|ChartSymbol|ChartPeriod|ChartRedraw)\s*\(", "MT5 Chart API"),
        (r"\b(ExpertRemove|TesterStop)\b", "MT5 ExpertRemove/TesterStop"),
        (r"\bGetLastError\s*\(|\bResetLastError\s*\(|\bSleep\s*\(|\bGetTickCount64\s*\(", "MT5 runtime API"),
        (r"\bEventSetMillisecondTimer\b|\bEventSetTimer\b|\bEventKillTimer\s*\(", "MT5 timer API"),
        (r"\bMqlRates\b|\bMqlTick\b|\bMqlDateTime\b|\bMqlTradeTransaction\b|\bMqlTradeRequest\b|\bMqlTradeResult\b", "MT5 Mql* struct"),
        (r"\bENUM_TIMEFRAMES\b|\bPERIOD_\w+\b", "MT5 timeframe enum"),
        (r"\bENUM_ORDER_TYPE\b|\bENUM_ORDER_TYPE_FILLING\b|\bORDER_TYPE_\w+\b|\bORDER_FILLING_\w+\b", "MT5 order enum"),
        (r"\bENUM_SYMBOL_\w+\b|\bSYMBOL_TRADE_\w+\b|\bSYMBOL_FILLING_\w+\b", "MT5 symbol enum"),
        (r"\bENUM_DEAL_\w+\b|\bDEAL_ENTRY_\w+\b|\bDEAL_TYPE_\w+\b|\bORDER_STATE_\w+\b|\bPOSITION_TYPE_\w+\b", "MT5 deal/order/position enum"),
        (r"\bACCOUNT_[A-Z0-9_]+\b|\bCopyTicks\w*\s*\(|^\s*#import\b|^\s*#resource\b", "MT5 account enum / CopyTicks / #import / #resource"),
        (r"\bTRADE_RETCODE_\w+\b|\bTRADE_TRANSACTION_\w+\b", "MT5 trade retcode/transaction enum"),
        (r"\bINIT_SUCCEEDED\b|\bINIT_FAILED\b|\bINIT_PARAMETERS_INCORRECT\b|\bINIT_AGENT_NOT_SUITABLE\b|\b_Symbol\b|\bPeriod\s*\(\s*\)", "MT5 chart/init macro"),
        (r"\bAdapterMT5\b|\bPlatformMT5_Bind\b|\bAMPFutures\w*|\bAMP_", "Platform/MT5/AMP symbol"),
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
        if bucket == "Core" and src_blk not in LAYERS:
            sfail(f"{rel}: unknown Core block '{src_blk}' not registered in LAYERS")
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
            if re.search(pat, code_no_str, flags=re.M):
                sfail(f"{rel}: forbidden C++-only/hazard token {label}")
        if is_bucket1:
            for pat, label in bucket1_mt5_forbidden:
                if re.search(pat, code_no_str, flags=re.M):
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

    input_files = collect_mt5_input_files()
    check_presets(input_files)
    check_guide_sync(input_files)

    if not static_errors:
        print("[STATIC PASS] Strict DAG, 0 Bucket 1 MT5 leaks, preset parity, guide sync, guards, LF endings, no inputs in Core/Strategies, 0 cycles.")


def mql5_to_cpp(code):
    code = re.sub(r"^\s*#property\b.*$", "", code, flags=re.M)
    code = re.sub(r"^\s*#include\s+<Trade/Trade\.mqh>\s*$", "", code, flags=re.M)
    code = re.sub(r"^\s*input\s+group\b.*$", "", code, flags=re.M)
    code = re.sub(r"^(\s*)input\s+([A-Za-z0-9_]+)\s+", r"\1inline \2 ", code, flags=re.M)
    iface_pat = re.compile(r"\binterface\s+(\w+)\s*\{(.*?)\};", re.S)
    ret_types = r"(?:bool|string|int|void|double|ulong|long|uint|datetime|RC|RetInfo|AccountMarginMode|Timeframe|S6BWeatherMode)"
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
                "g_platform_adapter", "g_log_sink", "g_state_store", "g_acct_coordinator", "m_inner",
                "m_entry_ref", "m_weather", "m_edge", "m_trigger", "m_exit_engine",
                "strategy", "entry_blk", "exit_blk", "block", "child", "edge_blk",
                "e_don", "e_tmpl", "e_tom", "e_o", "sw_en", "sw_ex", "ce", "ce_ac", "cx_ac"):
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
        ["g++", "-std=c++20", "-O1", "-Wall", "-Wextra",
         "-Wno-unused-parameter", "-Wno-unused-function", "-Wno-format-security",
         str(cpp_path), "-o", str(bin_path)],
        capture_output=True, text=True, timeout=120,
    )
    if res.returncode != 0:
        print(f"[BUILD FAIL] {name}\n{res.stderr[:2500]}")
        return False, 0
    run = subprocess.run([str(bin_path)], capture_output=True, text=True, timeout=120)
    print(f"=== RUN {name} (exit={run.returncode}) ===")
    for line in run.stdout.splitlines():
        if "[FAIL]" in line or "SUMMARY" in line or "[SCENARIO" in line or "[BACKTEST" in line or "PASS" in line or "ERROR" in line or "[INFO]" in line:
            print(" ", line)
    if run.stderr:
        print("  STDERR:", run.stderr[:500])
    m = re.search(r"SUMMARY:\s+passed=(\d+)\s+failed=(\d+)\s+->\s+(PASS|FAIL)", run.stdout)
    if not m:
        print(f"  [FAIL] {name}: missing SUMMARY line")
        return False, 0
    passed_cnt, failed_cnt, verdict = int(m.group(1)), int(m.group(2)), m.group(3)
    if passed_cnt <= 0 or failed_cnt != 0 or verdict != "PASS":
        print(f"  [FAIL] {name}: invalid summary passed={passed_cnt} failed={failed_cnt} verdict={verdict}")
        return False, passed_cnt
    return run.returncode == 0, passed_cnt


SCRIPT_MAIN = """
int main() {
    OnStart();
    return (g_failed == 0 ? 0 : 1);
}
"""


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
            "Test_v42_Safety_MultiAsset_AMP",
            "Test_SixBlock_Architecture",
        ]
        total_passed = 0
        for s in scripts:
            p = ROOT / "SHATrade" / "Scripts" / f"{s}.mq5"
            entry_main = SCRIPT_MAIN
            if s == "Test_SixBlock_Architecture":
                entry_main = "int main() { g_env().is_tester = 0; OnStart(); return (g_failed == 0 ? 0 : 1); }\n"
            passed_ok, cnt = build_and_run(s, p, entry_main, tmp)
            total_passed += cnt
            if not passed_ok:
                ok = False

        harness_src = HARNESS.read_text(encoding="utf-8").replace("__DATA_DIR__", str(DATA_DIR))
        bt_harness = "#include <unistd.h>\n" + harness_src
        passed_ok, cnt = build_and_run("Main_E2E_And_Backtest", ROOT / "SHATrade" / "Platform" / "MT5" / "Main.mq5", bt_harness, tmp)
        total_passed += cnt
        if not passed_ok:
            ok = False

    MIN_EXPECTED_CHECKS = 350
    if total_passed < MIN_EXPECTED_CHECKS:
        print(f"\n[FAIL] Total passed checks ({total_passed}) below minimum gate ({MIN_EXPECTED_CHECKS})")
        ok = False

    if ok:
        print(f"\n=== ALL {total_passed} STATIC, PORTABILITY, UNIT, E2E & REALISTIC BACKTEST CHECKS PASSED ===")
        return 0
    print("\n=== ONE OR MORE CHECKS FAILED ===")
    return 1


if __name__ == "__main__":
    sys.exit(main())
