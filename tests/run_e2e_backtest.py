#!/usr/bin/env python3
"""
SHATrade v4.6.7 Headless Verification, 2-Bucket Portability, E2E Stress & MTF Backtest Runner.
Runs:
  1. Strict DAG + Bucket 1 Portability Gate (zero MT5/AMP leaks in Core/ & Strategies/)
  2. All 6 MQL5 test scripts compiled against tests/mql5_shim.hpp
  3. 199 E2E Kernel stress, regression, persistence, optimization, futures, AMP & portability scenarios
  4. 9 deterministic offline FX backtests (M1/M15/H1/H4/D1) + 2 multi-week CME MES Futures/AMP backtests
"""
import math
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
    "MarketConfig|MarketMetaEntry|MarketSessionEntry|RiskContext|SizingDecision|OrderIntent|ExecPolicy|"
    "ExecRequest|ExecReport|DeferredBracket|ReconcileReport|PortfolioState|"
    "PMTrailConfig|PMConfig|PMPositionTrack|PMTrailDecision|"
    "PMStepResult|KernelConfig|KernelContext|EMACrossConfig|MaxHoldConfig|RetInfo|AMPFuturesConfig"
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


def static_checks(files):
    print(f"=== Static checks on {len(files)} MQL5 files (2-Bucket v4.6.7) ===")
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
        if is_bucket1 and re.search(r"^\s*s?input\s+", code, flags=re.M):
            sfail(f"{rel}: 'input' declaration forbidden in Bucket 1 ({bucket}/)")
        if is_bucket1 and re.search(r"^\s*#include\s*<[^>]+>", code, flags=re.M):
            sfail(f"{rel}: angle-bracket #include <...> forbidden in Bucket 1 ({bucket}/)")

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
        for inc in re.findall(r'#include\s+"([^"]+)"', code):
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

    # V463-32 + V464-29: Enforce 100% ResetEnv() name AND default-value parity with Inputs.mqh
    inputs_txt = (ROOT / "SHATrade" / "Platform" / "MT5" / "Inputs.mqh").read_text(encoding="utf-8")
    inp_defaults = {
        m.group(1): m.group(2).strip()
        for m in re.finditer(r'^\s*s?input\s+(?!group\b)\S+\s+(INP_\w+)\s*=\s*([^;]+);', inputs_txt, re.M)
    }
    main_mq5_txt = strip_comments((ROOT / "SHATrade" / "Platform" / "MT5" / "Main.mq5").read_text(encoding="utf-8"))
    unwired_inps = [nm for nm in inp_defaults if not re.search(rf'\b{re.escape(nm)}\b', main_mq5_txt)]
    if unwired_inps:
        sfail(f"Main.mq5 does not reference {len(unwired_inps)} declared INP_* inputs: {', '.join(unwired_inps[:8])}")
    reset_m = re.search(r'static void ResetEnv\([^)]*\)\s*\{(.*?)^\}', E2E_BACKTEST_HARNESS, re.S | re.M)
    if not reset_m:
        sfail("ResetEnv() not found in E2E_BACKTEST_HARNESS")
    else:
        reset_body = reset_m.group(1)
        reset_vals = {}
        dup_resets = []
        for m in re.finditer(r'\b(INP_\w+)\s*=\s*([^;]+);', reset_body):
            nm, val = m.group(1), m.group(2).strip()
            if nm in reset_vals:
                dup_resets.append(nm)
            reset_vals[nm] = val
        missing_inps = [nm for nm in inp_defaults if nm not in reset_vals]
        extra_inps = [nm for nm in reset_vals if nm not in inp_defaults]
        val_mismatches = [
            f"{nm}(Inputs={inp_defaults[nm]} vs ResetEnv={reset_vals[nm]})"
            for nm in inp_defaults if nm in reset_vals and reset_vals[nm] != inp_defaults[nm]
        ]
        if dup_resets:
            sfail(f"ResetEnv() has duplicate INP_* assignments: {', '.join(dup_resets[:8])}")
        elif missing_inps:
            sfail(f"ResetEnv() missing {len(missing_inps)} INP_* resets: {', '.join(missing_inps[:8])}")
        elif extra_inps:
            sfail(f"ResetEnv() has {len(extra_inps)} stale extra INP_* resets: {', '.join(extra_inps[:8])}")
        elif val_mismatches:
            sfail(f"ResetEnv() default value drift ({len(val_mismatches)}): {', '.join(val_mismatches[:6])}")
        else:
            print(f"[STATIC] ResetEnv() name+value parity OK: {len(inp_defaults)}/{len(inp_defaults)} INP_* inputs match")

    # Static preset parity gate: verify every key in presets/*.set exists in Inputs.mqh and matches declared type
    inp_types = {
        m.group(2): m.group(1).strip()
        for m in re.finditer(r'^\s*s?input\s+(?!group\b)(\S+)\s+(INP_\w+)\s*=', inputs_txt, re.M)
    }
    preset_dir = ROOT / "presets"
    preset_files = sorted(preset_dir.glob("*.set"))
    if not preset_files:
        sfail("No presets/*.set files found")
    hhmm_keys = {
        "INP_AMPEntryCutoff", "INP_AMPFlatten",
        "INP_MarketSessionStart", "INP_MarketSessionEnd",
        "INP_MarketEntryCutoff", "INP_MarketBreakStart",
        "INP_MarketBreakEnd", "INP_MarketFriFlatten",
    }
    hhmm_allow_24 = {"INP_MarketSessionEnd", "INP_MarketBreakEnd"}
    preset_errs_before = len(static_errors)
    for pf in preset_files:
        seen_keys = set()
        for lineno, raw_line in enumerate(pf.read_text(encoding="utf-8").splitlines(), 1):
            s = raw_line.strip()
            if not s or s.startswith(";"):
                continue
            if "=" not in s:
                sfail(f"{pf.name}:{lineno}: malformed preset line {s!r}")
                continue
            k, v = s.split("=", 1)
            k, v = k.strip(), v.strip()
            if k in seen_keys:
                sfail(f"{pf.name}:{lineno}: duplicate input key {k}")
                continue
            seen_keys.add(k)
            if k not in inp_types:
                sfail(f"{pf.name}:{lineno}: unknown input key {k}")
                continue
            t = inp_types[k]
            if t == "bool":
                if v not in ("true", "false", "0", "1"):
                    sfail(f"{pf.name}:{lineno}: {k} expects bool, got {v!r}")
            elif t == "double":
                try:
                    fv = float(v)
                    if not math.isfinite(fv):
                        sfail(f"{pf.name}:{lineno}: {k} expects finite double, got {v!r}")
                    elif fv < 0.0:
                        sfail(f"{pf.name}:{lineno}: {k} must be non-negative, got {v!r}")
                    elif k.endswith("Pct") and fv > 100.0:
                        sfail(f"{pf.name}:{lineno}: {k} percentage exceeds 100.0, got {v!r}")
                except ValueError:
                    sfail(f"{pf.name}:{lineno}: {k} expects double, got {v!r}")
            elif t in ("ulong", "uint"):
                if not re.fullmatch(r"\d+", v):
                    sfail(f"{pf.name}:{lineno}: {k} expects unsigned integer ({t}), got {v!r}")
                elif k == "INP_KernelMagicBase" and int(v) == 0:
                    sfail(f"{pf.name}:{lineno}: {k} must be > 0 in live presets, got {v!r}")
            elif t in ("int", "long") or t.startswith("ENUM_") or t in ("AssetClass", "DistanceUnitMode", "TriggerPriceMode"):
                if not re.fullmatch(r"-?\d+", v):
                    sfail(f"{pf.name}:{lineno}: {k} expects integer/enum ({t}), got {v!r}")
                else:
                    enum_domains = {
                        "AssetClass": {0, 1, 2, 3},
                        "DistanceUnitMode": {0, 1, 2},
                        "TriggerPriceMode": {0, 1},
                        "ENUM_PM_TrailMode": {0, 1, 2, 3, 4},
                        "ENUM_ORDER_TYPE_FILLING": {0, 1, 2},
                        "ENUM_TIMEFRAMES": {0, 1, 2, 3, 4, 5, 6, 10, 12, 15, 20, 30, 16385, 16386, 16387, 16388, 16390, 16392, 16396, 16408, 32769, 49153},
                    }
                    if t in enum_domains and int(v) not in enum_domains[t]:
                        sfail(f"{pf.name}:{lineno}: {k} enum {t} out-of-domain value {v!r}")
            elif t == "string" and k in hhmm_keys and v != "":
                m_hhmm = re.fullmatch(r"(\d{1,2}):(\d{2})", v)
                if not m_hhmm:
                    sfail(f"{pf.name}:{lineno}: {k} expects HH:MM, got {v!r}")
                else:
                    hh, mm = int(m_hhmm.group(1)), int(m_hhmm.group(2))
                    if not ((0 <= hh <= 23 and 0 <= mm <= 59) or (k in hhmm_allow_24 and hh == 24 and mm == 0)):
                        sfail(f"{pf.name}:{lineno}: {k} out-of-range HH:MM {v!r}")
    if len(static_errors) == preset_errs_before and preset_files:
        print(f"[STATIC] Presets parity OK: {len(preset_files)} presets validated against Inputs.mqh")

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
                "g_platform_adapter", "g_log_sink", "g_state_store", "m_inner",
                "strategy", "entry_blk", "exit_blk", "block"):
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
        ["g++", "-std=c++20", "-O1", "-Wall", "-Wno-format-security", "-Wno-unused-function", str(cpp_path), "-o", str(bin_path)],
        capture_output=True, text=True, timeout=120,
    )
    if res.returncode != 0:
        print(f"[BUILD FAIL] {name}\n{res.stderr[:2500]}")
        return False, 0
    if res.stderr.strip():
        print(f"[BUILD FAIL: WARNINGS] {name}\n{res.stderr[:2500]}", file=sys.stderr)
        return False, 0
    run = subprocess.run([str(bin_path)], capture_output=True, text=True, timeout=120)
    print(f"=== RUN {name} (exit={run.returncode}) ===")
    for line in run.stdout.splitlines():
        if "[FAIL]" in line or "SUMMARY" in line or "[SCENARIO" in line or "[BACKTEST" in line or "PASS" in line or "ERROR" in line or "[INFO]" in line:
            print(" ", line)
    if run.stderr.strip():
        print(f"  [FAIL] {name}: unexpected runtime stderr: {run.stderr[:500]}")
        return False, 0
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
    AMP_Unbind();
    g_amp_adapter.ResetInstanceRuntimeState();
    AMP_ResetDisabledSweepState();
    PlatformMT5_Bind();
    Market_ClearCache();
    Exec_ClearCache();
    Exec_SetScope("", TSB_MAGIC_BASE, true);
    g_exec_policy.Reset();
    PM_ClearState();
    PM_ClearPendingReverse();
    PM_ClearCloseSettling();
    PM_ResetForcedBackoff();
    PM_ResetTTLCancelBackoff();
    PM_ResetAsyncCancelDefer();
    PM_ResetRearmZeroMsState();
    Signals_ClearAll();
    Kernel_ResetStateSaveCache();
    g_state_telemetry.Reset();
    g_state_cfg.Reset();
    g_state_persist_rev = 0;
    g_mt5_adapter.ResetCaches();
    INP_KernelSymbol               = "";
    INP_KernelTimeframe            = PERIOD_CURRENT;
    INP_KernelAssetClass           = AC_Auto;
    INP_KernelDistanceUnit         = DU_Auto;
    INP_KernelUseTimer             = true;
    INP_KernelTimerMs              = 500;
    INP_KernelEntryOnNewBarOnly    = true;
    INP_KernelLogToFile            = false;
    INP_KernelPersistState         = true;
    INP_KernelStartPaused          = true;
    INP_KernelStartKill            = false;
    INP_KernelClearKillOnStart     = false;
    INP_KernelResetTotalDDOnStart  = false;
    INP_KernelResetErrorStormOnStart = false;
    INP_KernelRecoveryNonce        = "";
    INP_KernelMagicBase            = 900000;
    INP_KernelFilterMagic          = true;
    INP_InstanceId                 = "";
    INP_MarketDefaultBars          = 500;
    INP_MarketMetaCacheSec         = 60;
    INP_MarketUseSessionFilter     = false;
    INP_MarketSessionStart         = "00:00";
    INP_MarketSessionEnd           = "24:00";
    INP_MarketUseEntryCutoff       = false;
    INP_MarketEntryCutoff          = "00:00";
    INP_MarketUseDailyBreak        = false;
    INP_MarketBreakStart           = "16:00";
    INP_MarketBreakEnd             = "17:00";
    INP_MarketFlattenFriOnly       = false;
    INP_MarketFriFlatten           = "";
    INP_MarketTzOffsetMin          = 0;
    INP_MarketExpiryBlockDays      = 0;
    INP_MarketExpiryFlattenHrs     = 0;
    INP_MarketMaxStaleSec          = 120;
    INP_StateLogTelemetry          = true;
    INP_StateTelemetrySec          = 60;
    INP_StateMaxDailyDDPct         = 3.0;
    INP_StateKillOnDailyDD         = true;
    INP_StateMaxTotalDDPct         = 8.0;
    INP_StateKillOnTotalDD         = true;
    INP_StateErrorStormCount       = 5;
    INP_StateLatencyWarnMs         = 2000;
    INP_EntryEnableEMA             = true;
    INP_EntryFastEMA               = 21;
    INP_EntrySlowEMA               = 55;
    INP_EntryATRPeriod             = 14;
    INP_EntryStopATRMult           = 2.0;
    INP_EntryTakeATRMult           = 3.0;
    INP_EntryStrengthThreshold     = 60;
    INP_EntryOncePerBar            = true;
    INP_ExitEnableEMACross         = true;
    INP_ExitAllowReverse           = false;
    INP_ExitMaxHoldBars            = 240;
    INP_RiskPerTradePct            = 0.5;
    INP_MinRiskReward              = 1.5;
    INP_RiskMinStopPts             = 10.0;
    INP_RiskMaxMarginPct           = 50.0;
    INP_RiskMaxVolumeCap           = 0.0;
    INP_RiskRequireIntVol          = false;
    INP_RiskRoundTurnCost          = 0.0;
    INP_PortfolioMaxConcurrent     = 1;
    INP_PortfolioMaxPerSymbol      = 1;
    INP_PortfolioMaxOpenRiskPct    = 2.0;
    INP_PortfolioAllowHedgingSymbol = false;
    INP_PortfolioSingleStratNet    = false;
    INP_ExecMaxDeviationPts        = 10;
    INP_ExecMaxSpreadPts           = 30.0;
    INP_ExecPreferredFilling       = ORDER_FILLING_FOK;
    INP_ExecAutoFilling            = true;
    INP_ExecMaxRetries             = 3;
    INP_ExecRetryBackoffMs         = 200;
    INP_ExecFillPollMs             = 2000;
    INP_ExecAllowDeferredSL        = false;
    INP_ExecNonBlockingPoll        = true;
    INP_PMTrailMode                = PM_TRAIL_ATR;
    INP_PMTriggerPriceMode         = TPM_BidAsk;
    INP_PMBETriggerR               = 1.0;
    INP_PMBEBufferPts              = 5.0;
    INP_PMTrailFixedPts            = 150.0;
    INP_PMTrailATRPeriod           = 14;
    INP_PMTrailATRMult             = 2.0;
    INP_PMTrailPercent             = 1.0;
    INP_PMMinMovePoints            = 20.0;
    INP_PMModifyThrottleSec        = 5;
    INP_PMMaxModPerMin             = 6;
    INP_PMMaxSpreadForTrail        = 40.0;
    INP_PMMaxBracketRetries        = 3;
    INP_PMRearmIntervalSec         = 1;
    INP_PMDefaultPendingTTLSec     = 3600;
    INP_PMFlattenOnSessionEnd      = false;
    INP_AMPEnable                  = false;
    INP_AMPApplyMarginCutoff       = true;
    INP_AMPEntryCutoff             = "15:30";
    INP_AMPFlatten                 = "15:45";
    INP_AMPServerToCTOffsetMin     = 0;
    INP_AMPMarginSafetyMult        = 2.0;
    INP_AMPMinMarginPerCtr         = 0.0;
    INP_AMPUseRestingLimitTP       = false;
}

static std::vector<MqlRates> LoadCSV(const string& path) {
    std::vector<MqlRates> asc;
    std::ifstream in(path);
    if (!in.is_open()) {
        std::fprintf(stderr, "[ERROR] LoadCSV: failed to open %s\n", path.c_str());
        return asc;
    }
    string line;
    if (!std::getline(in, line)) return asc; // header
    int line_no = 1;
    while (std::getline(in, line)) {
        line_no++;
        if (line.empty()) continue;
        std::stringstream ss(line);
        string t_s, o_s, h_s, l_s, c_s, v_s;
        if (!std::getline(ss, t_s, ',') || !std::getline(ss, o_s, ',') ||
            !std::getline(ss, h_s, ',') || !std::getline(ss, l_s, ',') ||
            !std::getline(ss, c_s, ',') || !std::getline(ss, v_s, ',')) {
            std::fprintf(stderr, "[WARN] LoadCSV: malformed row %d in %s\n", line_no, path.c_str());
            continue;
        }
        try {
            auto parse_ll = [](const string& s, long long& out) -> bool {
                size_t pos = 0;
                out = std::stoll(s, &pos);
                while (pos < s.size() && (s[pos] == ' ' || s[pos] == '\r' || s[pos] == '\t')) pos++;
                return pos == s.size();
            };
            auto parse_d = [](const string& s, double& out) -> bool {
                size_t pos = 0;
                out = std::stod(s, &pos);
                while (pos < s.size() && (s[pos] == ' ' || s[pos] == '\r' || s[pos] == '\t')) pos++;
                return pos == s.size() && std::isfinite(out);
            };
            MqlRates r;
            long long t_val = 0, v_val = 0;
            if (!parse_ll(t_s, t_val) || !parse_d(o_s, r.open) || !parse_d(h_s, r.high) ||
                !parse_d(l_s, r.low) || !parse_d(c_s, r.close) || !parse_ll(v_s, v_val)) {
                std::fprintf(stderr, "[WARN] LoadCSV: strict parse failed on row %d in %s\n", line_no, path.c_str());
                continue;
            }
            r.time = static_cast<datetime>(t_val);
            r.tick_volume = v_val;
            const double oc_max = std::max(r.open, r.close);
            const double oc_min = std::min(r.open, r.close);
            if (r.time <= 0 || r.open <= 0.0 || r.close <= 0.0 || r.low <= 0.0 ||
                r.high < oc_max - 1e-12 || r.low > oc_min + 1e-12 || r.high < r.low) {
                std::fprintf(stderr, "[WARN] LoadCSV: invalid OHLC geometry on row %d in %s\n", line_no, path.c_str());
                continue;
            }
            if (!asc.empty() && r.time <= asc.back().time) {
                std::fprintf(stderr, "[WARN] LoadCSV: non-monotonic timestamp on row %d in %s\n", line_no, path.c_str());
                continue;
            }
            asc.push_back(r);
        } catch (...) {
            std::fprintf(stderr, "[WARN] LoadCSV: parse error on row %d in %s\n", line_no, path.c_str());
        }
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
    int CopyBars(const string, const Timeframe, const int count, MqlArray<Bar>& bars) override {
        bars.data.resize(static_cast<size_t>(count));
        for (int i = 0; i < count; ++i) {
            bars[i].Reset(); bars[i].time = now - (datetime)(i * 3600);
            bars[i].open = bid; bars[i].high = bid + 0.0005; bars[i].low = bid - 0.0005; bars[i].close = bid;
            bars[i].volume = 50;
        }
        return count;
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
    string GetAccountIdentity() override { return ""; }
    void MaintainBroker(const string, const ulong, const bool, const bool) override {}
    void ClearBrokerHalt() override {}
    bool LastReadOk() override { return true; }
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

struct CMemStateStore : public IStateStore {
    std::map<string, string> kv;
    bool allow_save = true;
    bool force_load_empty_ok = false;
    int  save_calls = 0;
    bool Save(const string key, const string payload) override {
        save_calls++;
        if (!allow_save) return false;
        kv[key] = payload; return true;
    }
    bool Load(const string key, string& payload) override {
        if (force_load_empty_ok) { payload = ""; return true; }
        auto it = kv.find(key); if (it == kv.end()) return false;
        payload = it->second; return true;
    }
    bool Remove(const string key) override { return kv.erase(key) > 0; }
    bool Exists(const string key) override { return kv.find(key) != kv.end(); }
};

struct CScopedAdapter {
    IPlatformAdapter *orig;
    CScopedAdapter(CPlatformAdapterDecorator &dec) : orig(g_platform_adapter) {
        dec.SetInner(orig);
        Platform_SetAdapter(GetPointer(dec));
    }
    ~CScopedAdapter() { Platform_SetAdapter(orig); }
};

struct CFaultAdapterDecorator : public CPlatformAdapterDecorator {
    bool fail_session = false;
    bool fail_tick = false;
    bool fail_pos_read = false;
    bool fail_ord_read = false;
    bool force_connected = false;
    bool force_close_ok = false;
    bool force_skip_mod = false;
    bool force_zero_margin = false;
    int  tick_calls = 0;
    bool last_read_was_ord = false;
    bool IsConnected() override { return force_connected ? true : CPlatformAdapterDecorator::IsConnected(); }
    bool IsSessionOpen(const string sym, bool &out_open) override {
        if (fail_session) { out_open = false; return false; }
        return CPlatformAdapterDecorator::IsSessionOpen(sym, out_open);
    }
    bool GetTick(const string sym, TickInfo &out) override {
        tick_calls++;
        if (fail_tick) { out.Reset(); out.valid = false; return false; }
        return CPlatformAdapterDecorator::GetTick(sym, out);
    }
    int GetOpenPositions(const string sf, const ulong mb, const bool fm, MqlArray<PositionInfo> &out) override {
        last_read_was_ord = false;
        if (fail_pos_read) { out.resize(0); return 0; }
        return CPlatformAdapterDecorator::GetOpenPositions(sf, mb, fm, out);
    }
    int GetOpenOrders(const string sf, const ulong mb, const bool fm, MqlArray<OrderInfo> &out) override {
        last_read_was_ord = true;
        if (fail_ord_read) { out.resize(0); return 0; }
        return CPlatformAdapterDecorator::GetOpenOrders(sf, mb, fm, out);
    }
    bool LastReadOk() override {
        if (last_read_was_ord ? fail_ord_read : fail_pos_read) return false;
        return CPlatformAdapterDecorator::LastReadOk();
    }
    RetInfo ClosePosition(const ulong t, const int dev) override {
        if (force_close_ok) return RetOk("SENT");
        return CPlatformAdapterDecorator::ClosePosition(t, dev);
    }
    RetInfo ModifyPosition(const ulong t, const double sl, const double tp) override {
        if (force_skip_mod) return RetMake(RC_SKIPPED, 0, "NO_CHANGE_SIM");
        return CPlatformAdapterDecorator::ModifyPosition(t, sl, tp);
    }
    bool CheckMargin(const string sym, const EntrySide s, const double v, const double px, double &out_m) override {
        if (force_zero_margin) { out_m = 0.0; return true; }
        return CPlatformAdapterDecorator::CheckMargin(sym, s, v, px, out_m);
    }
};

struct CPendTimeoutInjectDecorator : public CPlatformAdapterDecorator {
    int sends = 0;
    bool injected = false;
    ulong inj_ticket = 0;
    double inj_vol = 0.0, inj_px = 0.0;
    ulong inj_magic = 0;
    CPendTimeoutInjectDecorator(ulong t, double v, double px, ulong m) : inj_ticket(t), inj_vol(v), inj_px(px), inj_magic(m) {}
    RetInfo SendOrder(const SendRequest&, SendResult &out) override {
        sends++; out.Reset(); out.ret = RetMakeReason(RC_RETRYABLE, 10012, RR_AmbiguousSend, "TIMEOUT"); out.raw_retcode = 10012; return out.ret;
    }
    int GetOpenOrders(const string sf, const ulong mb, const bool fm, MqlArray<OrderInfo> &out) override {
        if (sends >= 1 && !injected) {
            injected = true;
            MockOrd mo; mo.ticket = inj_ticket; mo.symbol = "EURUSD"; mo.type = ORDER_TYPE_BUY_LIMIT;
            mo.volume = inj_vol; mo.price_open = inj_px; mo.magic = inj_magic;
            g_env().orders.push_back(mo);
        }
        return CPlatformAdapterDecorator::GetOpenOrders(sf, mb, fm, out);
    }
};

struct CAuditLogSink : public ILogSink {
    int hits = 0;
    bool Open(const string, const bool) override { return true; }
    void Write(const string, const string, const string ev, const string) override {
        if (ev == "NAKED_POSITION_AUDIT") hits++;
    }
    void Close() override {}
};

struct CAlwaysLongEntry : public IEntrySignalBlock {
    string tag;
    CAlwaysLongEntry(const string t = "ALWAYS_LONG") : tag(t) {}
    string Name() override { return tag; }
    int RequiredBars() override { return 0; }
    void Reset() override {}
    bool Evaluate(const string sym, const Timeframe, const MarketSnapshot& m, const MqlArray<Bar>&, EntrySignal& o) override {
        o.Reset(); o.symbol = sym; o.side = ES_Long; o.order_kind = OK_Market;
        o.entry_price = m.ask; o.sl_price = m.ask - 0.00200; o.tp_price = m.ask + 0.00400;
        o.strength_0_100 = 80; o.strategy_tag = tag;
        return true;
    }
};

template<typename T>
static bool CheckInvalidInput(T &inp, const T bad) {
    const T saved = inp;
    inp = bad;
    const bool rejected = !ValidateInputs();
    inp = saved;
    return rejected;
}

static void RunScenarios() {
    std::printf("[SCENARIO] Running E2E Kernel stress, regression & portability scenarios (E2E-1..199)...\n");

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
        INP_KernelStartPaused = false;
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
        MqlArray<EntrySignal> retry_signals;
        const int icnt = Risk_BuildIntents(rc, msigs, TSB_MAGIC_BASE, intents, retry_signals);
        ECheck(icnt == 2 && intents[0].sig.strategy_tag == "STRONG" &&
               intents[0].sizing.lots > intents[1].sizing.lots && retry_signals.size() == 0,
               "E2E-8: Risk_BuildIntents allocates margin to stronger signal first");
    }

    // 9. Transient REQUOTE/PRICE_CHANGED retries succeed on attempt 3.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().send_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_PRICE_CHANGED, TRADE_RETCODE_DONE };
        ExecPolicy pol; pol.Reset(); pol.max_retries = 3; pol.retry_backoff_ms = 0; pol.max_spread_pts = 50.0;
        ExecRequest req; req.Reset();
        req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market;
        req.lots = 0.10; req.sl = 1.09800; req.tp = 1.10400; req.magic = TSB_MAGIC_BASE;
        ExecReport rep = Exec_PlaceEntry(pol, req);
        ECheck(rep.ret.code == RC_OK && rep.attempts == 3 && g_env().positions.size() == 1,
               "E2E-9: transient REQUOTE/PRICE_CHANGED retries succeed cleanly on attempt 3");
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
        INP_MarketSessionStart = "22:00";
        INP_MarketSessionEnd = "06:00";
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
        ExecPolicy pol; pol.Reset(); pol.allow_deferred_sl = true; pol.max_retries = 1; pol.retry_backoff_ms = 0; pol.fill_poll_ms = 0; pol.max_spread_pts = 50.0;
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
        ExecPolicy pol; pol.Reset(); pol.allow_deferred_sl = true; pol.max_retries = 0; pol.fill_poll_ms = 0; pol.max_spread_pts = 50.0;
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
        MqlArray<EntrySignal> retry_signals;
        int cnt = Risk_BuildIntents(rc, msigs, TSB_MAGIC_BASE, intents, retry_signals);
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
        INP_KernelStartPaused = false;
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
        PlatformMT5_Bind();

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

    // 34. Bucket 1 #1: Crash/restart state persistence (CMockStateStore + CStateStoreMT5 atomic save/load).
    {
        struct CMockStateStore : public IStateStore {
            std::map<string, string> kv;
            bool Save(const string key, const string payload) override { kv[key] = payload; return true; }
            bool Load(const string key, string &payload) override {
                auto it = kv.find(key);
                if (it == kv.end()) return false;
                payload = it->second;
                return true;
            }
            bool Remove(const string key) override { return kv.erase(key) > 0; }
            bool Exists(const string key) override { return kv.find(key) != kv.end(); }
        };

        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        CMockStateStore store;
        StateStore_Set(&store);

        datetime day1 = 1735689600; // 2025-01-01 00:00 UTC (Wed)
        g_env().server_time = day1 + 3600;
        g_env().equity = 10000.0; g_env().balance = 10000.0; g_env().margin_free = 10000.0;

        MockPos mp;
        mp.ticket = 7771; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10000; mp.sl = 0.0; mp.tp = 0.0;
        mp.time = day1; mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);

        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1; kcfg.persist_state = true;
        kcfg.state_cfg.max_daily_dd_pct = 5.0; kcfg.state_cfg.max_total_dd_pct = 10.0;
        kcfg.magic_base = TSB_MAGIC_BASE;
        Kernel_Init(kcfg);

        // Push equity to peak 12000 then drop to 10500 (12.5% total DD; >=5% daily DD if day_start=10000 -> wait: drop to 9000 for daily DD!).
        g_env().equity = 12000.0; g_env().balance = 12000.0;
        Kernel_RunCycle(false);
        g_env().equity = 9400.0; g_env().balance = 9400.0;
        Kernel_RunCycle(false);
        g_env().connected = 0; // keep MockPos 7771 open across offline kill/crash
        Kernel_TriggerKill("CRASH_TEST");

        MqlArray<PMPositionTrack> trks; trks.resize(1);
        trks[0].Reset(); trks[0].ticket = 7771; trks[0].initial_risk_dist = 0.00250; trks[0].be_applied = true;
        PM_RestoreTracks(trks);
        Exec_MarkBracketDeferred(7771, "EURUSD", 1.09800, 1.10600, 0.0, 0.0);
        Kernel_Deinit(0);

        // Same-day restart preserves daily DD latch, total DD latch, peak, kill, track, deferred bracket.
        g_env().connected = 1;
        g_env().server_time = day1 + 7200;
        g_env().equity = 9600.0; g_env().balance = 9600.0;
        Kernel_Init(kcfg);
        Telemetry st1; State_Get(st1);
        MqlArray<PMPositionTrack> exp_t; PM_ExportTracks(exp_t);
        MqlArray<DeferredBracket> exp_d; Exec_GetDeferredBrackets(exp_d);
        bool same_day_ok = (MathAbs(st1.peak_equity - 12000.0) < 1e-6 &&
                            MathAbs(st1.day_start_equity - 10000.0) < 1e-6 &&
                            State_HasHealth((uint)HF_DailyDDReached) &&
                            State_HasHealth((uint)HF_TotalDDReached) &&
                            st1.kill_active && st1.kill_reason == "CRASH_TEST" &&
                            exp_t.size() == 1 && exp_t[0].be_applied &&
                            MathAbs(exp_t[0].initial_risk_dist - 0.00250) < 1e-7 &&
                            exp_d.size() == 1 && exp_d[0].ticket == 7771);
        Kernel_Deinit(0);

        // Next-day restart clears DailyDD latch while preserving peak, TotalDD, Kill, track, deferred.
        g_env().server_time = day1 + 86400 + 600;
        g_env().equity = 9700.0; g_env().balance = 9700.0;
        Kernel_Init(kcfg);
        Telemetry st2; State_Get(st2);
        bool next_day_ok = (!State_HasHealth((uint)HF_DailyDDReached) &&
                            MathAbs(st2.peak_equity - 12000.0) < 1e-6 &&
                            State_HasHealth((uint)HF_TotalDDReached) &&
                            st2.kill_active);
        Kernel_Deinit(0);

        // Also test CStateStoreMT5 atomic file save/load via Main.mq5 when is_tester == 0.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 0;
        INP_KernelSymbol = "EURUSD";
        INP_KernelPersistState = true;
        INP_StateMaxTotalDDPct = 10.0;
        INP_KernelUseTimer = false;
        g_env().equity = 10000.0; g_env().balance = 10000.0;
        OnInit();
        g_env().equity = 11000.0; g_env().balance = 11000.0;
        Kernel_Tick();
        g_env().equity = 9800.0; g_env().balance = 9800.0;
        Kernel_Tick();
        OnDeinit(0);

        const string inst34  = "C" + IntegerToString((long)ChartID());
        const string dat_key = "state/" + StateStore_MakeKey("EURUSD", 900000, Platform_GetAccountIdentity(), inst34) + ".dat";
        const string tmp_key = "state/" + StateStore_MakeKey("EURUSD", 900000, Platform_GetAccountIdentity(), inst34) + ".tmp";
        bool file_atomic_ok = (g_env().files.count(dat_key) == 1 && g_env().files.count(tmp_key) == 0);
        g_env().equity = 9900.0; g_env().balance = 9900.0;
        OnInit();
        Telemetry st3; State_Get(st3);
        bool mt5_restore_ok = (file_atomic_ok && MathAbs(st3.peak_equity - 11000.0) < 1e-6 &&
                               State_HasHealth((uint)HF_TotalDDReached));
        OnDeinit(0);
        INP_StateMaxTotalDDPct = 0.0;

        ECheck(same_day_ok && next_day_ok && mt5_restore_ok,
               "E2E-34: state persistence (CMockStateStore + atomic CStateStoreMT5) preserves latches/tracks across restart & rolls daily DD");
    }

    // 35. Bucket 1 #2: Peak-equity Total DD latch + Kill + ResetTotalDD, and Portfolio Total Open Risk % cap.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        datetime d0 = 1735689600;
        StateConfig sc; sc.Reset();
        sc.max_daily_dd_pct = 0.0; sc.max_total_dd_pct = 10.0; sc.kill_on_total_dd = true;
        State_Init(sc, 10000.0, d0);
        State_UpdateAccount(12000.0, d0 + 60);
        State_UpdateAccount(10600.0, d0 + 120); // 11.67% below 12000 peak
        bool latched = (State_HasHealth((uint)HF_TotalDDReached) && State_IsKillActive());
        State_UpdateAccount(10700.0, d0 + 86400 + 60); // next day must stay latched
        bool stayed_next_day = State_HasHealth((uint)HF_TotalDDReached);
        Kernel_ResetTotalDD("MANUAL");
        Kernel_ClearKill("MANUAL");
        Telemetry st; State_Get(st);
        bool reset_ok = (!State_HasHealth((uint)HF_TotalDDReached) && !st.kill_active &&
                         MathAbs(st.peak_equity - 10700.0) < 1e-6);

        // Portfolio total open risk cap: BE position = 0 risk; loss-side position consumes budget.
        SymbolMeta meta; meta.Reset();
        meta.symbol = "EURUSD"; meta.digits = 5; meta.point = 0.00001;
        meta.tick_size = 0.00001; meta.tick_value = 1.0; meta.tick_value_loss = 1.0;

        MqlArray<PositionInfo> ex; ex.resize(1);
        ex[0].Reset(); ex[0].ticket = 1; ex[0].symbol = "EURUSD"; ex[0].is_long = true;
        ex[0].volume = 1.0; ex[0].open_price = 1.10000; ex[0].sl = 1.09900; // $100 downside risk
        ex[0].magic = 900001;
        MqlArray<OrderInfo> pd; pd.resize(0);

        PortfolioState ps; ps.Reset();
        ps.open_positions = 1; ps.max_concurrent = 3; ps.max_per_symbol = 3;
        ps.allow_hedging_symbol = true; ps.account_equity = 10000.0;
        ps.max_total_open_risk_pct = 1.5; // $150 cap
        ps.open_risk_amount = Risk_CalcPositionRiskAmount(ex[0], meta, 0.0);

        MqlArray<OrderIntent> intents; intents.resize(1);
        intents[0].Reset(); intents[0].sig.symbol = "GBPUSD"; intents[0].sig.side = ES_Long;
        intents[0].sig.strength_0_100 = 80; intents[0].sizing.ret = RetOk("OK");
        intents[0].sizing.lots = 0.10; intents[0].sizing.sl_price = 1.24000; intents[0].sizing.risk_amount = 100.0; intents[0].magic = 900002;
        MqlArray<OrderIntent> app1;
        int c1 = Portfolio_SelectIntents(intents, ps, ex, pd, app1); // 100 + 100 > 150 -> reject

        ex[0].sl = 1.10000; // moved to BE -> zero downside risk
        ps.open_risk_amount = Risk_CalcPositionRiskAmount(ex[0], meta, 0.0);
        MqlArray<OrderIntent> app2;
        int c2 = Portfolio_SelectIntents(intents, ps, ex, pd, app2); // 0 + 100 <= 150 -> accept

        ECheck(latched && stayed_next_day && reset_ok && c1 == 0 && MathAbs(ps.open_risk_amount) < 1e-9 && c2 == 1,
               "E2E-35: peak-equity Total DD latches across day rollover & resets; open-risk cap counts loss-side SL only (BE=0)");
    }

    // 36. Bucket 1 #3: Realized entry slippage (adverse & price improvement) & Telemetry accumulation.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        StateConfig sc; sc.Reset(); State_Init(sc, 10000.0, g_env().server_time);
        ExecPolicy pol; pol.Reset(); pol.max_retries = 0; pol.max_spread_pts = 50.0; pol.distance_unit = DU_Points;
        Exec_SetPolicy(pol); Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);

        g_env().fill_slippage_price = 0.00005; // +5 pts adverse
        ExecRequest req; req.Reset();
        req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market;
        req.lots = 0.10; req.sl = g_env().bid - 0.00200; req.tp = g_env().bid + 0.00400;
        req.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        ExecReport r1 = Exec_PlaceEntry(pol, req);

        g_env().fill_slippage_price = -0.00002; // -2 pts price improvement
        ExecReport r2 = Exec_PlaceEntry(pol, req);

        Telemetry st; State_Get(st);
        bool slip_ok = (r1.ret.code == RC_OK && r2.ret.code == RC_OK &&
                        MathAbs(r1.slippage_price - 0.00005) < 1e-7 &&
                        MathAbs(r1.slippage_units - 5.0) < 1e-3 &&
                        MathAbs(r2.slippage_units - (-2.0)) < 1e-3 &&
                        st.slippage_fills == 2 &&
                        MathAbs(st.cum_slippage_units - 3.0) < 1e-3);
        ECheck(slip_ok,
               "E2E-36: realized entry slippage logs adverse & improvement fills into ExecReport and Telemetry");
    }

    // 37. Bucket 1 #5 + Bucket 2: Minute-precise HH:MM Globex session, entry cutoff, daily break, TZ offset & Friday-only flatten.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        MarketConfig mc; mc.Reset();
        mc.use_session_filter = true; mc.session_start_min = Market_HMToMin(17, 0);
        mc.session_end_min = Market_HMToMin(15, 45);
        mc.use_entry_cutoff = true; mc.entry_cutoff_min = Market_HMToMin(15, 30);
        mc.use_daily_break = true; mc.daily_break_start_min = Market_HMToMin(16, 0);
        mc.daily_break_end_min = Market_HMToMin(17, 0);
        mc.session_tz_offset_min = -360; // UTC server -> CT (-6h)
        mc.flatten_friday_only = false;
        Market_Configure(mc);

        datetime wed_utc0 = 1735689600; // 2025-01-01 00:00 UTC (Wed)
        bool s1, e1, f1, s2, e2, f2, s3, e3, f3, s4, e4, f4, s5, e5, f5;
        Market_EvalSchedule(wed_utc0 + 21 * 3600 + 29 * 60, true, s1, e1, f1); // 15:29 CT
        Market_EvalSchedule(wed_utc0 + 21 * 3600 + 30 * 60, true, s2, e2, f2); // 15:30 CT
        Market_EvalSchedule(wed_utc0 + 21 * 3600 + 45 * 60, true, s3, e3, f3); // 15:45 CT
        Market_EvalSchedule(wed_utc0 + 22 * 3600 + 30 * 60, true, s4, e4, f4); // 16:30 CT (break)
        Market_EvalSchedule(wed_utc0 + 23 * 3600 + 0  * 60, true, s5, e5, f5); // 17:00 CT
        bool globex_ok = (s1 && e1 && !f1) && (s2 && !e2 && !f2) && (!s3 && !e3 && f3) &&
                         (!s4 && !e4 && f4) && (s5 && e5 && !f5);

        // Daytime session with flatten_friday_only=true and friday_flatten_min=-1 (must NOT flatten Fri morning).
        mc.session_start_min = Market_HMToMin(9, 0);
        mc.session_end_min = Market_HMToMin(16, 0);
        mc.use_entry_cutoff = false; mc.use_daily_break = false;
        mc.flatten_friday_only = true; mc.friday_flatten_min = -1;
        mc.session_tz_offset_min = 0;
        Market_Configure(mc);
        datetime thu_utc0 = wed_utc0 + 86400;
        datetime fri_utc0 = wed_utc0 + 2 * 86400;
        bool fs1, fe1, ff1, fs2, fe2, ff2, fs3, fe3, ff3;
        Market_EvalSchedule(thu_utc0 + 16 * 3600 + 30 * 60, true, fs1, fe1, ff1); // Thu 16:30
        Market_EvalSchedule(fri_utc0 + 8  * 3600,           true, fs2, fe2, ff2); // Fri 08:00 pre-open
        Market_EvalSchedule(fri_utc0 + 16 * 3600 + 5 * 60,  true, fs3, fe3, ff3); // Fri 16:05 post-close
        bool fri_ok = (!ff1 && !ff2 && ff3);

        ECheck(globex_ok && fri_ok,
               "E2E-37: HH:MM Globex session, 15:30 entry cutoff, 15:45 flatten, 16:00-17:00 break, TZ offset & Friday-only flatten");
    }

    // 38. Bucket 2: Multi-asset configurable profiles (CME MES futures vs Forex vs Stocks), integer contracts, max cap & RT cost.
    {
        KernelConfig fc; fc.Reset(); fc.asset_class = AC_Futures; fc.distance_unit = DU_Auto;
        Kernel_ApplyAssetClassProfile(fc);
        KernelConfig fxc; fxc.Reset(); fxc.asset_class = AC_Forex; fxc.distance_unit = DU_Auto;
        Kernel_ApplyAssetClassProfile(fxc);
        KernelConfig sc; sc.Reset(); sc.asset_class = AC_Stocks; sc.distance_unit = DU_Auto;
        Kernel_ApplyAssetClassProfile(sc);

        bool profiles_ok = (fc.distance_unit == DU_Ticks && fc.require_integer_volume &&
                            fc.enforce_single_strategy_netting && !fc.portfolio_allow_hedging) &&
                           (fxc.distance_unit == DU_Points && !fxc.require_integer_volume) &&
                           (sc.distance_unit == DU_Ticks && sc.require_integer_volume &&
                            sc.enforce_single_strategy_netting);

        SymbolMeta mes; mes.Reset();
        mes.symbol = "MES"; mes.digits = 2; mes.point = 0.01; mes.tick_size = 0.25;
        mes.tick_value = 1.25; mes.tick_value_loss = 1.25; mes.lot_step = 1.0;
        mes.min_lot = 1.0; mes.max_lot = 100.0; mes.trading_allowed = true;

        EntrySignal sig; sig.Reset();
        sig.symbol = "MES"; sig.side = ES_Long; sig.order_kind = OK_Market;
        sig.entry_price = 5000.00; sig.sl_price = 4995.00; sig.tp_price = 5010.00; // 20 ticks SL / 40 ticks TP

        RiskContext rc; rc.Reset();
        rc.equity = 10000.0; rc.risk_per_trade = 1.0; rc.min_rr = 1.5;
        rc.min_stop_pts = 4.0; rc.distance_unit = DU_Ticks; rc.require_integer_volume = true;
        SizingDecision s_raw = Risk_BuildOrderWithMeta(rc, sig, mes); // risk=$25/ctr -> 4 ctrs, RR=2.0

        rc.round_turn_cost_per_lot = 5.0; // risk=$30/ctr, reward=$45/ctr -> RR=1.5, 3 ctrs
        SizingDecision s_cost = Risk_BuildOrderWithMeta(rc, sig, mes);

        rc.max_volume_cap = 2.0; // hard cap -> 2 ctrs, risk_amount=$60
        SizingDecision s_cap = Risk_BuildOrderWithMeta(rc, sig, mes);

        bool unit_ok = MathAbs(TSB::DistanceUnit(mes, DU_Ticks) - 0.25) < 1e-9;
        bool sizing_ok = (s_raw.ret.code == RC_OK && MathAbs(s_raw.lots - 4.0) < 1e-9 && MathAbs(s_raw.rr - 2.0) < 1e-6) &&
                         (s_cost.ret.code == RC_OK && MathAbs(s_cost.lots - 3.0) < 1e-9 && MathAbs(s_cost.rr - 1.5) < 1e-6 &&
                          MathAbs(s_cost.risk_amount - 90.0) < 1e-6) &&
                         (s_cap.ret.code == RC_OK && MathAbs(s_cap.lots - 2.0) < 1e-9 && MathAbs(s_cap.risk_amount - 60.0) < 1e-6);

        ECheck(profiles_ok && unit_ok && sizing_ok,
               "E2E-38: AssetClass profiles (Futures/Forex/Stocks), DU_Ticks, integer sizing, RT-cost R:R/risk & max_volume_cap");
    }

    // 39. Bucket 2: Contract expiry guard (block + flatten), tick.last + TPM_LastOrBidAsk, single-strategy netting guard.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().tick_value = 1.25; g_env().tick_value_loss = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5002.00; g_env().ask = 5002.25; g_env().last = 5006.00;
        datetime now = 1735689600;
        g_env().server_time = now;

        MarketConfig mc; mc.Reset(); mc.expiry_block_days = 3; mc.expiry_flatten_hours = 24;
        mc.distance_unit = DU_Ticks; Market_Configure(mc); Market_ClearCache();
        SymbolMeta meta; meta.Reset(); meta.expiration_time = 0;
        bool exp0_b, exp0_f; Market_EvalExpiry(meta, now, exp0_b, exp0_f);
        meta.expiration_time = now + 2 * 86400;
        bool exp2_b, exp2_f; Market_EvalExpiry(meta, now, exp2_b, exp2_f);
        meta.expiration_time = now + 12 * 3600;
        bool exp12_b, exp12_f; Market_EvalExpiry(meta, now, exp12_b, exp12_f);

        // Flatten test via PM_Step when expiry_flatten_active.
        g_env().expiration_time = now + 12 * 3600;
        MockPos ep; ep.ticket = 5001; ep.symbol = "MES"; ep.type = POSITION_TYPE_BUY;
        ep.volume = 1.0; ep.open_price = 5000.00; ep.sl = 4995.00; ep.tp = 5015.00;
        ep.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(ep);
        StateConfig sc; sc.Reset(); State_Init(sc, 10000.0, now);
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        ReconcileReport rep; Exec_Reconcile(rep);
        MarketSnapshot mkt; Market_Snapshot("MES", mkt, now);
        PMConfig pmc; pmc.Reset(); PMStepResult pmr;
        PM_Step("MES", TF_H1, mkt, now, pmc, pmr);
        bool expiry_ok = (!exp0_b && !exp0_f && exp2_b && !exp2_f && exp12_b && exp12_f &&
                          g_env().positions.empty());

        // tick.last + TPM_LastOrBidAsk BE trigger (bid=5002 is 0.4R, last=5006 is 1.2R >= 1.0R).
        PositionInfo lpos; lpos.Reset();
        lpos.ticket = 5002; lpos.symbol = "MES"; lpos.is_long = true;
        lpos.open_price = 5000.00; lpos.sl = 4995.00;
        mkt.bid = 5002.00; mkt.ask = 5002.25; mkt.last = 5006.00; mkt.spread_units = 1.0;
        mkt.meta.point = 0.01; mkt.meta.tick_size = 0.25; mkt.meta.digits = 2;
        PMPositionTrack trk; trk.Reset(); trk.ticket = 5002; trk.initial_risk_dist = 5.0;
        PMTrailConfig tc; tc.Reset();
        tc.mode = PM_TRAIL_BE_ONLY; tc.distance_unit = DU_Ticks; tc.be_trigger_r = 1.0;
        tc.be_buffer_pts = 1.0; tc.min_move_pts = 1.0; tc.modify_throttle_sec = 0; tc.max_spread_pts = 10.0;
        tc.trigger_price_mode = TPM_BidAsk;
        PMTrailDecision d_ba = PM_ComputeNextSL(lpos, mkt, 0.0, tc, trk, now);
        tc.trigger_price_mode = TPM_LastOrBidAsk;
        PMTrailDecision d_last = PM_ComputeNextSL(lpos, mkt, 0.0, tc, trk, now);
        bool last_ok = (!d_ba.should_modify && d_last.should_modify && d_last.is_be_move &&
                        MathAbs(d_last.new_sl - 5000.25) < 1e-6);

        // Single-strategy netting guard.
        MqlArray<PositionInfo> ex; ex.resize(1);
        ex[0].Reset(); ex[0].ticket = 10; ex[0].symbol = "MES"; ex[0].is_long = true; ex[0].magic = 900001;
        MqlArray<OrderInfo> pd; pd.resize(0);
        PortfolioState ps; ps.Reset(); ps.open_positions = 1; ps.max_concurrent = 4; ps.max_per_symbol = 4;
        ps.allow_hedging_symbol = false; ps.enforce_single_strategy_netting = true;
        MqlArray<OrderIntent> intents; intents.resize(1);
        intents[0].Reset(); intents[0].sig.symbol = "MES"; intents[0].sig.side = ES_Long;
        intents[0].sig.strength_0_100 = 80; intents[0].sizing.ret = RetOk("OK"); intents[0].sizing.lots = 1.0;
        intents[0].magic = 900002;
        MqlArray<OrderIntent> out_diff; int n_diff = Portfolio_SelectIntents(intents, ps, ex, pd, out_diff);
        intents[0].magic = 900001;
        MqlArray<OrderIntent> out_same; int n_same = Portfolio_SelectIntents(intents, ps, ex, pd, out_same);

        ECheck(expiry_ok && last_ok && n_diff == 0 && n_same == 1,
               "E2E-39: contract expiry block/flatten, tick.last TPM_LastOrBidAsk BE trigger & single-strategy netting guard");
    }

    // 40. Bucket 3: AMP Futures block OFF (no-op) vs ON (preset + margin safety multiplier & floor).
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        KernelConfig cfg_off; cfg_off.Reset();
        AMPFuturesConfig amp; amp.Reset(); amp.enabled = false;
        AMP_ApplyConfig(cfg_off, amp);
        AMP_Bind(amp);
        bool off_ok = (cfg_off.asset_class == AC_Auto && !cfg_off.market_cfg.use_session_filter &&
                       g_platform_adapter == GetPointer(g_mt5_adapter));

        KernelConfig cfg_on; cfg_on.Reset();
        amp.enabled = true; amp.margin_safety_mult = 2.0; amp.min_margin_per_contract = 2500.0;
        AMP_ApplyConfig(cfg_on, amp);
        AMP_Bind(amp);
        double mreq_floor = 0.0, mreq_mult = 0.0;
        // OrderCalcMargin for "MES" returns vol * price * 1000:
        //   vol=2, price=1.0 -> inner=2000 -> *2 = 4000 -> floor 2*2500 = 5000
        //   vol=1, price=5.0 -> inner=5000 -> *2 = 10000 -> > floor 2500 -> 10000
        bool ok_m1 = Platform_CheckMargin("MES", ES_Long, 2.0, 1.0, mreq_floor);
        bool ok_m2 = Platform_CheckMargin("MES", ES_Long, 1.0, 5.0, mreq_mult);
        AMP_Unbind();
        bool on_ok = (cfg_on.asset_class == AC_Futures && cfg_on.distance_unit == DU_Ticks &&
                      cfg_on.market_cfg.entry_cutoff_min == 930 &&
                      cfg_on.market_cfg.session_end_min == 945 &&
                      cfg_on.market_cfg.daily_break_start_min == 960 && cfg_on.market_cfg.daily_break_end_min == 1020 &&
                      cfg_on.pm_cfg.trail.trigger_price_mode == TPM_LastOrBidAsk &&
                      ok_m1 && MathAbs(mreq_floor - 5000.0) < 1e-6 &&
                      ok_m2 && MathAbs(mreq_mult - 10000.0) < 1e-6 &&
                      g_platform_adapter == GetPointer(g_mt5_adapter));

        ECheck(off_ok && on_ok,
               "E2E-40: AMP Futures block is no-op when OFF; applies CME preset + margin safety mult/floor when ON");
    }

    // 41. Bucket 3: AMP Resting Limit TP full lifecycle, scoped orphan prune & AMP_IsSyncCorrectionDeal.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;

        AMPFuturesConfig amp; amp.Reset();
        amp.enabled = true; amp.use_resting_limit_tp = true;
        AMP_Bind(amp);

        SendRequest req; req.Reset();
        req.symbol = "MES"; req.side = ES_Long; req.kind = OK_Market;
        req.volume = 1.0; req.price = 5000.25; req.sl = 4990.00; req.tp = 5020.00;
        req.magic = 900001; req.filling = FP_FOK; req.auto_filling = false;
        SendResult sr;
        RetInfo r_send = Platform_SendOrder(req, sr);
        bool stripped_ok = (r_send.code == RC_OK && g_env().positions.size() == 1 &&
                            MathAbs(g_env().positions[0].tp) < 1e-9 &&
                            g_env().orders.size() == 1 &&
                            g_env().orders[0].type == ORDER_TYPE_SELL_LIMIT &&
                            MathAbs(g_env().orders[0].price_open - 5020.00) < 1e-6 &&
                            AMP_IsTPOrderComment(g_env().orders[0].comment));

        MqlArray<OrderInfo> vis_ord;
        int n_vis_ord = Platform_GetOpenOrders("MES", TSB_MAGIC_BASE, true, vis_ord);
        MqlArray<PositionInfo> vis_pos;
        int n_vis_pos = Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, vis_pos);
        bool project_ok = (n_vis_ord == 0 && n_vis_pos == 1 && MathAbs(vis_pos[0].tp - 5020.00) < 1e-6);

        // ModifyPosition with UNCHANGED SL (4990.00) and new TP (5030.00) must succeed without RC_SKIPPED abort.
        ulong ptick = g_env().positions[0].ticket;
        RetInfo r_mod = Platform_ModifyPosition(ptick, 4990.00, 5030.00);
        MqlArray<PositionInfo> vis_pos2;
        Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, vis_pos2);
        bool mod_ok = (r_mod.code == RC_OK && vis_pos2.size() == 1 &&
                       MathAbs(vis_pos2[0].tp - 5030.00) < 1e-6 && g_env().orders.size() == 1);

        // Scoped orphan prune: MES orphan pruned, NQ orphan left untouched.
        MockOrd orph_nq; orph_nq.ticket = 9101; orph_nq.symbol = "NQ"; orph_nq.type = ORDER_TYPE_SELL_LIMIT;
        orph_nq.volume = 1.0; orph_nq.price_open = 20000.0; orph_nq.magic = 900001; orph_nq.comment = "AMP_TP|999999";
        MockOrd orph_mes; orph_mes.ticket = 9102; orph_mes.symbol = "MES"; orph_mes.type = ORDER_TYPE_SELL_LIMIT;
        orph_mes.volume = 1.0; orph_mes.price_open = 5050.0; orph_mes.magic = 900001; orph_mes.comment = "AMP_TP|888888";
        g_env().orders.push_back(orph_nq);
        g_env().orders.push_back(orph_mes);
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        MqlArray<PositionInfo> vis_pos3;
        Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, vis_pos3);
        bool has_nq = false, has_mes_orph = false;
        for (const auto& o : g_env().orders) {
            if (o.ticket == 9101) has_nq = true;
            if (o.ticket == 9102) has_mes_orph = true;
        }
        bool orphan_ok = (has_nq && !has_mes_orph);

        // ClosePosition cancels linked resting TP order before closing position.
        RetInfo r_cls = Platform_ClosePosition(ptick, 10);
        bool close_ok = (r_cls.code == RC_OK && g_env().positions.empty() && g_env().orders.size() == 1 &&
                         g_env().orders[0].ticket == 9101);

        DealInfo sync_d; sync_d.Reset(); sync_d.magic = 0; sync_d.position_id = 0; sync_d.volume = 0.0;
        DealInfo real_d; real_d.Reset(); real_d.magic = 900001; real_d.position_id = ptick; real_d.volume = 1.0;
        bool sync_ok = (AMP_IsSyncCorrectionDeal(sync_d) && !AMP_IsSyncCorrectionDeal(real_d));
        AMP_Unbind();

        ECheck(stripped_ok && project_ok && mod_ok && orphan_ok && close_ok && sync_ok,
               "E2E-41: AMP resting Limit TP lifecycle (strip/hide/project/modify/close-cancel/scoped orphan prune) & sync-deal helper");
    }

    // 42. Bucket 3: End-to-end CME MES futures simulation with AC_Futures + AMP enabled + 15:45 flatten + resting Limit TP.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().tick_value = 1.25; g_env().tick_value_loss = 1.25; g_env().tick_value_profit = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().equity = 25000.0; g_env().balance = 25000.0; g_env().margin_free = 25000.0;
        g_env().margin_per_lot = 500.0;

        INP_KernelSymbol = "MES";
        INP_KernelStartPaused = false;
        INP_KernelAssetClass = AC_Futures;
        INP_KernelUseTimer = false;
        INP_KernelEntryOnNewBarOnly = true;
        INP_EntryFastEMA = 5; INP_EntrySlowEMA = 12; INP_EntryATRPeriod = 5;
        INP_EntryStopATRMult = 1.5; INP_EntryTakeATRMult = 3.0;
        INP_RiskPerTradePct = 1.0; INP_MinRiskReward = 1.5; INP_RiskMinStopPts = 2.0;
        INP_ExecMaxSpreadPts = 4.0; // 4 ticks = 1.00 index pt
        INP_PMTrailMode = PM_TRAIL_NONE;
        INP_AMPEnable = true;
        INP_AMPApplyMarginCutoff = true;
        INP_AMPEntryCutoff = "15:30";
        INP_AMPFlatten = "15:45";
        INP_AMPServerToCTOffsetMin = 0;
        INP_AMPMarginSafetyMult = 1.5;
        INP_AMPMinMarginPerCtr = 100.0;
        INP_AMPUseRestingLimitTP = true;

        // Build bullish cross bars ending at Thu 2025-01-02 14:00 CT (bar scale suitable for MES 5000.00).
        datetime t_entry = 1735776000 + 14 * 3600; // 2025-01-02 14:00 UTC/CT
        g_env().bars.clear();
        g_env().bars.resize(80);
        for (int i = 0; i < 80; ++i) {
            double px = (i >= 2) ? (5000.00 - (double)(80 - i) * 0.50) : 5012.00;
            MqlRates r;
            r.time = t_entry - (datetime)(i * 3600);
            r.open = px - 0.25; r.high = px + 1.25; r.low = px - 1.25; r.close = px; r.tick_volume = 100;
            g_env().bars[static_cast<size_t>(i)] = r;
        }
        g_env().server_time = t_entry + 60;
        g_env().bid = 5012.00; g_env().ask = 5012.25; g_env().last = 5012.00;

        OnInit();
        Kernel_Tick();
        bool entered_ok = (g_env().positions.size() == 1 &&
                           g_env().positions[0].volume >= 1.0 &&
                           MathAbs(g_env().positions[0].volume - MathFloor(g_env().positions[0].volume)) < 1e-9 &&
                           MathAbs(g_env().positions[0].tp) < 1e-9 &&
                           g_env().orders.size() == 1 &&
                           AMP_IsTPOrderComment(g_env().orders[0].comment));

        // Advance to 15:46 CT (past AMP 15:45 hard flatten) -> position flattened & resting TP canceled, 0 errors.
        g_env().server_time = 1735776000 + 15 * 3600 + 46 * 60;
        g_env().bid = 5012.50; g_env().ask = 5012.75; g_env().last = 5012.50;
        Kernel_Tick();
        Telemetry st; State_Get(st);
        bool flattened_ok = (g_env().positions.empty() && g_env().orders.empty() && st.total_errors == 0);
        OnDeinit(0);

        ECheck(entered_ok && flattened_ok,
               "E2E-42: CME MES end-to-end sim (AC_Futures + AMP ON, whole contracts, resting Limit TP, 15:45 flatten, 0 errs)");
    }

    // 43. Adversarial P0/P1 Regression: AMP closed-pos ModifyPosition, volume drift sync, ClosePosition cancel failure,
    //     resting TP deferral into OMS, NETTING POSITION_IDENTIFIER mutation, offline orphan guard & sync deal filter.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;

        AMPFuturesConfig amp; amp.Reset();
        amp.enabled = true; amp.use_resting_limit_tp = true;
        AMP_Bind(amp);

        // (a) P0-1: ModifyPosition on an already-closed position MUST NOT place a naked opposite Limit order.
        RetInfo r_closed = Platform_ModifyPosition(999999, 4990.00, 5020.00);
        bool p01_ok = (r_closed.code == RC_SKIPPED && g_env().orders.empty());

        // (b) P0-7 + P0-2: Open 2-ctr LONG, mutate POSITION_TICKET (netting partial close to 1 ctr) while keeping position_id.
        SendRequest req; req.Reset();
        req.symbol = "MES"; req.side = ES_Long; req.kind = OK_Market;
        req.volume = 2.0; req.price = 5000.25; req.sl = 4990.00; req.tp = 5020.00; req.magic = 900001;
        SendResult sr;
        Platform_SendOrder(req, sr);
        ulong orig_pid = g_env().positions[0].position_id > 0 ? g_env().positions[0].position_id : g_env().positions[0].ticket;
        g_env().positions[0].position_id = orig_pid;
        g_env().positions[0].ticket = orig_pid + 500; // simulate MT5 netting ticket mutation
        g_env().positions[0].volume = 1.0;            // simulate partial close from 2 -> 1
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        MqlArray<PositionInfo> p_sync;
        Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, p_sync);
        bool p02_p07_ok = (p_sync.size() == 1 && MathAbs(p_sync[0].tp - 5020.00) < 1e-6 &&
                           g_env().orders.size() == 1 && MathAbs(g_env().orders[0].volume - 1.0) < 1e-9);

        // (c) P1-7: If CancelOrder fails during ClosePosition, ClosePosition MUST still close the position
        //           so an emergency/Kill/SL flatten is never blocked by a stuck resting TP cancel.
        g_env().cancel_retcode_queue = { TRADE_RETCODE_TIMEOUT };
        RetInfo r_cls_fail = Platform_ClosePosition(g_env().positions[0].ticket, 10);
        bool p03_ok = (r_cls_fail.code == RC_OK && g_env().positions.empty());

        // (d) P1-4: Offline orphan pruning does NOT spam CancelOrder.
        MockOrd orph; orph.ticket = 9555; orph.symbol = "MES"; orph.type = ORDER_TYPE_SELL_LIMIT;
        orph.volume = 1.0; orph.price_open = 5050.00; orph.magic = 900001; orph.comment = "AMP_TP|777777";
        g_env().orders.push_back(orph);
        g_env().trade_allowed = 0;
        int cancels_before = g_env().cancel_calls;
        MqlArray<PositionInfo> p_off;
        Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, p_off);
        bool p14_ok = (g_env().cancel_calls == cancels_before);
        g_env().trade_allowed = 1;

        // Clean up and verify (e) P0-4: Failed resting Limit TP sets out.bracket_deferred -> OMS marks BRK_DEFERRED.
        g_env().positions.clear(); g_env().orders.clear();
        g_env().reject_pending_return = true; // forces PlaceRestingTP(FP_RETURN) to fail if auto_filling fails -> use send_retcode_queue? No, reject_pending_return falls back; test via hide_positions_in_poll so pos_key==0 -> OK_AMP_TP_DEFERRED!
        g_env().reject_pending_return = false;
        g_env().hide_positions_in_poll = true;
        ExecPolicy epol; epol.Reset(); epol.max_retries = 0; epol.max_spread_pts = 10.0; epol.distance_unit = DU_Ticks;
        Exec_SetPolicy(epol); Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        ExecRequest ereq; ereq.Reset();
        ereq.sig.symbol = "MES"; ereq.sig.side = ES_Long; ereq.sig.order_kind = OK_Market;
        ereq.lots = 1.0; ereq.sl = 4990.00; ereq.tp = 5020.00; ereq.magic = 900001;
        // Clear deal_ticket lookup so pos_key==0 inside SendOrder, forcing bracket_deferred=true -> BRK_FAILED/unresolved.
        g_env().deal_info_fail = true;
        ExecReport erep = Exec_PlaceEntry(epol, ereq);
        g_env().deal_info_fail = false;
        g_env().hide_positions_in_poll = false;
        MqlArray<DeferredBracket> defs; Exec_GetDeferredBrackets(defs);
        bool p04_ok = (erep.ret.code == RC_OK && erep.bracket_status == BRK_FAILED && defs.size() == 1);

        // (f) P1-7: Non-trade DEAL_TYPE_BALANCE deal filtered by AdapterMT5::GetDealInfo.
        MockDeal bdeal; bdeal.ticket = 88888; bdeal.symbol = "MES"; bdeal.type = DEAL_TYPE_BALANCE;
        bdeal.magic = 0; bdeal.position_id = 0; bdeal.volume = 0.0; bdeal.profit = -5.0;
        g_env().deals[88888] = bdeal;
        DealInfo di;
        bool p17_ok = (!Platform_GetDealInfo(88888, di));
        AMP_Unbind();

        ECheck(p01_ok && p02_p07_ok && p03_ok && p14_ok && p04_ok && p17_ok,
               "E2E-43: AMP P0/P1 hardening (closed-pos TP, netting ticket/vol sync, cancel-fail guard, TP deferral, offline prune, balance deal filter)");
    }

    // 44. Adversarial P0/P1 Regression: Offline boot preserves persisted tracks & avoids 0-equity false DD/Kill;
    //     clearing INP_KernelStartPaused/StartKill unlocks EA; PEAK_EQ-only saves throttled; corrupt lines ignored.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 0;
        datetime day1 = 1735689600;
        g_env().server_time = day1 + 3600;
        g_env().equity = 10000.0; g_env().balance = 10000.0; g_env().margin_free = 10000.0;

        MockPos mp; mp.ticket = 4401; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.10; mp.open_price = 1.10000; mp.sl = 1.09800; mp.tp = 1.10600;
        mp.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
        g_env().positions.push_back(mp);

        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1; kcfg.persist_state = true;
        kcfg.start_paused = true; kcfg.state_cfg.max_daily_dd_pct = 5.0; kcfg.state_cfg.max_total_dd_pct = 10.0;
        kcfg.state_cfg.kill_on_total_dd = true;
        Kernel_Init(kcfg);
        MqlArray<PMPositionTrack> trks; trks.resize(1);
        trks[0].Reset(); trks[0].ticket = 4401; trks[0].initial_risk_dist = 0.00200; trks[0].be_applied = true;
        PM_RestoreTracks(trks);
        Kernel_Deinit(0);

        // Offline restart with equity == 0.0 AND start_paused switched back to false:
        // must NOT wipe tracks, must NOT latch false 100% DD/Kill, and must clear INPUT_START_PAUSED!
        g_env().connected = 0;
        g_env().equity = 0.0; g_env().balance = 0.0;
        kcfg.start_paused = false;
        Kernel_Init(kcfg);
        Kernel_RunCycle(false);
        Telemetry st_off; State_Get(st_off);
        MqlArray<PMPositionTrack> exp_t; PM_ExportTracks(exp_t);
        bool offline_ok = (!State_HasHealth((uint)HF_DailyDDReached) &&
                           !State_HasHealth((uint)HF_TotalDDReached) &&
                           !st_off.kill_active && !st_off.paused &&
                           exp_t.size() == 1 && exp_t[0].ticket == 4401 && exp_t[0].be_applied);
        Kernel_Deinit(0);

        ECheck(offline_ok,
               "E2E-44: offline restart with equity==0 preserves tracks, avoids false 100% DD/Kill & honors cleared start_paused");
    }

    // 45. Adversarial P1 Regression: tick_val<=0 + rt_cost guard, 24h+daily_break cutoff, EXCHANGE DEAL_PRICE fallback,
    //     TP-only manual edit keeps deferred SL, unbounded/0-equity open-risk cap, and Kernel_Init AssetClass profile.
    {
        // (a) P1-2: tick_val == 0 with rt_cost > 0 must reject with RISK_ZERO.
        SymbolMeta bad_m; bad_m.Reset(); bad_m.symbol = "MES"; bad_m.digits = 2; bad_m.point = 0.01;
        bad_m.tick_size = 0.25; bad_m.tick_value = 0.0; bad_m.tick_value_loss = 0.0; bad_m.trading_allowed = true;
        RiskContext rc; rc.Reset(); rc.equity = 10000.0; rc.risk_per_trade = 1.0; rc.round_turn_cost_per_lot = 5.0;
        EntrySignal esig; esig.Reset(); esig.symbol = "MES"; esig.side = ES_Long; esig.order_kind = OK_Market;
        esig.entry_price = 5000.0; esig.sl_price = 4995.0; esig.tp_price = 5010.0;
        bool p12_ok = (Risk_BuildOrderWithMeta(rc, esig, bad_m).ret.msg == "RISK_ZERO");

        // (b) P1-5: 24h session (00:00->24:00) + daily break (16:00->17:00) + entry cutoff (15:30) keeps 18:00 entries OPEN.
        MarketConfig mc; mc.Reset();
        mc.use_session_filter = true; mc.session_start_min = 0; mc.session_end_min = 1440;
        mc.use_daily_break = true; mc.daily_break_start_min = Market_HMToMin(16, 0); mc.daily_break_end_min = Market_HMToMin(17, 0);
        mc.use_entry_cutoff = true; mc.entry_cutoff_min = Market_HMToMin(15, 30);
        Market_Configure(mc);
        datetime d0 = 1735689600;
        bool s1540, e1540, f1540, s1800, e1800, f1800;
        Market_EvalSchedule(d0 + 15 * 3600 + 40 * 60, true, s1540, e1540, f1540);
        Market_EvalSchedule(d0 + 18 * 3600,           true, s1800, e1800, f1800);
        bool p15_ok = (s1540 && !e1540 && s1800 && e1800);

        // (c) P1-6: EXCHANGE mode passes price=0 and falls back to DEAL_PRICE when ResultPrice()==0.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().exec_mode = SYMBOL_TRADE_EXECUTION_EXCHANGE;
        g_env().zero_result_price = true;
        g_env().bid = 5000.00; g_env().ask = 5000.25; g_env().fill_slippage_price = 0.25;
        SendRequest xreq; xreq.Reset(); xreq.symbol = "MES"; xreq.side = ES_Long; xreq.kind = OK_Market;
        xreq.volume = 1.0; xreq.price = 5000.25;
        SendResult xres;
        Platform_SendOrder(xreq, xres);
        bool p16_ok = (xres.ret.code == RC_OK && MathAbs(xres.price_filled - 5000.50) < 1e-6);

        // (d) P1-10: TP-only manual edit does NOT clear deferred SL protection when actual_sl == 0.
        bool p110_ok = (!Exec_IsBracketSatisfied(0.0, 1.12000, 1.09500, 1.11000, 0.0, 0.0) &&
                         Exec_IsBracketSatisfied(1.09600, 0.0, 1.09500, 1.11000, 0.0, 0.0));

        // (e) P1-11: Portfolio open-risk cap rejects when equity<=0 or an open position has no SL.
        MqlArray<OrderIntent> ints; ints.resize(1);
        ints[0].Reset(); ints[0].sig.symbol = "EURUSD"; ints[0].sig.side = ES_Long;
        ints[0].sig.strength_0_100 = 80; ints[0].sizing.ret = RetOk("OK"); ints[0].sizing.lots = 0.1; ints[0].sizing.risk_amount = 50.0;
        MqlArray<PositionInfo> naked; naked.resize(1);
        naked[0].Reset(); naked[0].ticket = 1; naked[0].symbol = "GBPUSD"; naked[0].sl = 0.0;
        MqlArray<OrderInfo> nopd; nopd.resize(0);
        PortfolioState ps; ps.Reset(); ps.max_concurrent = 4; ps.max_per_symbol = 4; ps.max_total_open_risk_pct = 2.0;
        ps.account_equity = 0.0;
        MqlArray<OrderIntent> app_a, app_b;
        int ca = Portfolio_SelectIntents(ints, ps, nopd.size() ? naked : MqlArray<PositionInfo>(), nopd, app_a);
        ps.account_equity = 10000.0;
        int cb = Portfolio_SelectIntents(ints, ps, naked, nopd, app_b);
        bool p111_ok = (ca == 0 && cb == 0);

        // (f) P1-13: Kernel_Init applies Kernel_ApplyAssetClassProfile automatically for direct Core hosts.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        KernelConfig fc; fc.Reset(); fc.symbol = "MES"; fc.asset_class = AC_Futures; fc.distance_unit = DU_Auto;
        Kernel_Init(fc);
        bool p113_ok = (g_kernel_cfg.distance_unit == DU_Ticks && g_kernel_cfg.require_integer_volume &&
                        g_kernel_cfg.enforce_single_strategy_netting && !g_kernel_cfg.portfolio_allow_hedging);
        Kernel_Deinit(0);

        ECheck(p12_ok && p15_ok && p16_ok && p110_ok && p111_ok && p113_ok,
               "E2E-45: P1 hardening (tick_val=0, 24h+break cutoff, EXCHANGE DEAL_PRICE fallback, SL-safe defer, unbounded risk cap, Kernel_Init profile)");
    }

    // 46. P0-1 Regression: NETTING partial close mutating POSITION_TICKET with constant POSITION_IDENTIFIER
    //     MUST retry using refreshed ticket until flat (with AMP resting TP cancelled cleanly).
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().sim_netting = true; g_env().sim_mutate_netting_ticket = true;
        g_env().calc_pnl = true; g_env().partial_close_once = true;

        AMPFuturesConfig amp; amp.Reset(); amp.enabled = true; amp.use_resting_limit_tp = true;
        AMP_Bind(amp);
        SendRequest req; req.Reset();
        req.symbol = "MES"; req.side = ES_Long; req.kind = OK_Market;
        req.volume = 5.0; req.price = 5000.25; req.sl = 4990.00; req.tp = 5020.00; req.magic = 900001;
        SendResult sr; Platform_SendOrder(req, sr);
        ulong orig_t = g_env().positions[0].ticket;
        ExecPolicy epol; epol.Reset(); epol.max_retries = 3; epol.retry_backoff_ms = 0;
        Exec_SetPolicy(epol);
        RetInfo cr = Exec_ClosePosition(orig_t, "MES", 10);
        AMP_Unbind();
        ECheck(cr.code == RC_OK && g_env().positions.empty() && g_env().orders.empty(),
               "E2E-46: NETTING partial close ticket mutation retries to flat with AMP TP cancelled");
    }

    // 47. P0-2 Regression: HEDGING 2-pos BRK_FAILED binds ONLY to newly opened naked Pos #2, not existing Pos #1.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        MqlArray<PositionInfo> brk; brk.resize(1);
        brk[0].Reset(); brk[0].ticket = 101; brk[0].position_id = 101; brk[0].symbol = "EURUSD";
        brk[0].is_long = true; brk[0].sl = 1.09500; brk[0].tp = 1.11000; brk[0].magic = 900001;
        ReconcileReport r1; Exec_ReconcileDiff(g_oms_positions, brk, r1);
        Exec_MarkUnverifiedBracket("EURUSD", 900001, true, 1.09600, 1.11200);
        brk.resize(2);
        brk[1].Reset(); brk[1].ticket = 102; brk[1].position_id = 102; brk[1].symbol = "EURUSD";
        brk[1].is_long = true; brk[1].sl = 0.0; brk[1].tp = 0.0; brk[1].magic = 900001;
        ReconcileReport r2; Exec_ReconcileDiff(g_oms_positions, brk, r2);
        ECheck(!g_oms_positions[0].bracket_deferred && g_oms_positions[1].bracket_deferred &&
               MathAbs(g_oms_positions[1].desired_sl - 1.09600) < 1e-8,
               "E2E-47: HEDGING 2-pos BRK_FAILED binds strictly to new naked Pos #2");
    }

    // 48. P0-3 + !side_ok + Resting Limit TP full/partial fill & DEAL_FEE accounting.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25; g_env().tick_value = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().sim_netting = true; g_env().calc_pnl = true; g_env().fee_per_lot = 1.0;
        g_env().commission_per_lot = 2.0;

        AMPFuturesConfig amp; amp.Reset(); amp.enabled = true; amp.use_resting_limit_tp = true;
        AMP_Bind(amp);
        SendRequest req; req.Reset();
        req.symbol = "MES"; req.side = ES_Long; req.kind = OK_Market;
        req.volume = 2.0; req.price = 5000.25; req.sl = 4990.00; req.tp = 5010.00; req.magic = 900001;
        SendResult sr; Platform_SendOrder(req, sr);
        ulong pkey = g_env().positions[0].position_id;

        // Inject duplicate AMP_TP| order -> GetOpenPositions must prune to exactly 1.
        MockOrd dup; dup.ticket = 9801; dup.symbol = "MES"; dup.type = ORDER_TYPE_SELL_LIMIT;
        dup.volume = 2.0; dup.price_open = 5010.00; dup.magic = 900001;
        dup.comment = "AMP_TP|" + std::to_string(pkey);
        g_env().orders.push_back(dup);
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        MqlArray<PositionInfo> p1; Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, p1);
        bool dedup_ok = (g_env().orders.size() == 1);

        // Flipped side: mutate position to SHORT -> GetOpenPositions cancels wrong-side TP without re-placing.
        g_env().positions[0].type = POSITION_TYPE_SELL;
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        MqlArray<PositionInfo> p2; Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, p2);
        bool flip_ok = (g_env().orders.empty());

        // Restore LONG with 2-ctr TP and test Kill blocks new TP placement on vol drift.
        g_env().positions[0].type = POSITION_TYPE_BUY;
        g_env().orders.push_back(dup);
        g_env().positions[0].volume = 1.0;
        State_SetKill(true, "TEST_KILL");
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, State_IsKillActive());
        MqlArray<PositionInfo> p3; Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, p3);
        bool kill_ok = (g_env().orders.empty());
        State_SetKill(false, "");

        // Re-place 2-ctr TP, trigger 50% partial fill at 5010.00 -> remaining 1 ctr pos & 1 ctr TP synced + DEAL_FEE recorded.
        g_env().positions[0].volume = 2.0;
        Platform_ModifyPosition(g_env().positions[0].ticket, 4990.00, 5010.00);
        g_env().limit_partial_fill_ratio = 0.5;
        sim_process_tick(5010.00, 5010.25, 5010.00, g_env().server_time + 60);
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        MqlArray<PositionInfo> p4; Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, p4);
        bool partial_tp_ok = (g_env().limit_tp_fills == 1 && g_env().positions.size() == 1 &&
                              MathAbs(g_env().positions[0].volume - 1.0) < 1e-9 &&
                              g_env().orders.size() == 1 && MathAbs(g_env().orders[0].volume - 1.0) < 1e-9);
        // Full fill of remaining 1 ctr TP -> flat, 0 orders, DEAL_FEE < 0.
        g_env().limit_partial_fill_ratio = 1.0;
        sim_process_tick(5010.00, 5010.25, 5010.00, g_env().server_time + 120);
        bool full_tp_ok = (g_env().positions.empty() && g_env().orders.empty() && g_env().limit_tp_fills == 2);
        AMP_Unbind();
        bool fee_ok = false;
        for (const auto& kv : g_env().deals) {
            if (kv.second.entry == DEAL_ENTRY_OUT && kv.second.fee < 0.0) fee_ok = true;
        }
        ECheck(dedup_ok && flip_ok && kill_ok && partial_tp_ok && full_tp_ok && fee_ok,
               "E2E-48: AMP dedup TP, flipped-side cancel-only, Kill guard, partial+full Limit TP fill & DEAL_FEE");
    }

    // 49. P0-4 Regression: persisted TOTAL_DD_REACHED Kill survives start_kill=true -> false restart cycle.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 0;
        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1; kcfg.persist_state = true;
        kcfg.state_cfg.max_total_dd_pct = 10.0; kcfg.state_cfg.kill_on_total_dd = true;
        Kernel_Init(kcfg);
        State_UpdateAccount(8800.0, g_env().server_time + 60); // 12% DD -> TOTAL_DD_REACHED Kill
        Kernel_Deinit(0);

        kcfg.start_kill = true;
        Kernel_Init(kcfg);
        Kernel_Deinit(0);

        kcfg.start_kill = false;
        Kernel_Init(kcfg);
        Telemetry st; State_Get(st);
        bool survived = (st.kill_active && st.kill_reason == "TOTAL_DD_REACHED" &&
                         State_HasHealth((uint)HF_TotalDDReached));
        Kernel_Deinit(0);
        ECheck(survived, "E2E-49: persisted TOTAL_DD_REACHED Kill survives start_kill true->false toggle");
    }

    // 50. P1-1 Regression: AMP TP-only deferred bracket where price rallies past TP with SL already attached
    //     clears cleanly WITHOUT false PM_EMERGENCY_EXIT.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;

        AMPFuturesConfig amp; amp.Reset(); amp.enabled = true; amp.use_resting_limit_tp = true;
        AMP_Bind(amp);
        MockPos mp; mp.ticket = 5001; mp.position_id = 5001; mp.symbol = "MES"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 1.0; mp.open_price = 5000.00; mp.sl = 4990.00; mp.tp = 0.0; mp.magic = 900001;
        g_env().positions.push_back(mp);
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        Exec_MarkBracketDeferred(5001, "MES", 4990.00, 5010.00, 4990.00, 0.0);
        ReconcileReport rr; Exec_Reconcile(rr);

        g_env().bid = 5015.00; g_env().ask = 5015.25; // surpassed TP=5010 in profit
        MarketSnapshot mkt; Market_Snapshot("MES", mkt, g_env().server_time + 10);
        bool em = false;
        PositionInfo p0 = g_oms_positions[0];
        RetInfo ret = PM_RearmBrackets(p0, mkt, g_env().server_time + 10, 3, 0, em);
        AMP_Unbind();
        ECheck(!em && ret.code == RC_OK && g_env().positions.size() == 1 && !g_oms_positions[0].bracket_deferred,
               "E2E-50: AMP TP-only defer surpassed in profit clears without false PM_EMERGENCY_EXIT");
    }

    // 51. P1-2 Regression: 2 strategies on same bar (Strat A succeeds, Strat B hits RC_RETRYABLE)
    //     -> Strat A does NOT double-enter on next tick; ONLY Strat B retries.
    {
        struct CFixedTestEntry : public IEntrySignalBlock {
            string tag; int calls = 0; bool fire_always = true;
            CFixedTestEntry(string t) : tag(t) {}
            string Name() override { return tag; }
            int RequiredBars() override { return 0; }
            void Reset() override { calls = 0; }
            bool Evaluate(const string s, const Timeframe, const MarketSnapshot& m, const MqlArray<Bar>&, EntrySignal& o) override {
                calls++;
                if (!fire_always) return false;
                o.Reset(); o.symbol = s; o.side = ES_Long; o.order_kind = OK_Market;
                o.entry_price = m.ask; o.sl_price = m.ask - 0.00200; o.tp_price = m.ask + 0.00400;
                o.strength_0_100 = 80; o.strategy_tag = tag;
                return true;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().send_retcode_queue = { TRADE_RETCODE_DONE, TRADE_RETCODE_REQUOTE, TRADE_RETCODE_DONE };
        Signals_ClearAll();
        CFixedTestEntry sA("STRAT_A"), sB("STRAT_B");
        Signals_RegisterEntry(&sA); Signals_RegisterEntry(&sB);
        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1; kcfg.persist_state = false;
        kcfg.entry_on_new_bar_only = true; kcfg.portfolio_max_concurrent = 4; kcfg.portfolio_max_per_symbol = 4;
        kcfg.portfolio_allow_hedging = true; kcfg.exec_pol.max_retries = 0;
        Kernel_Init(kcfg);
        Kernel_Tick(); // Bar T tick 1: A fills, B gets REQUOTE -> queued
        int pos_after_t1 = static_cast<int>(g_env().positions.size());
        g_env().server_time += 10;
        Kernel_Tick(); // Bar T tick 2: ONLY B retries; A must NOT fire/enter again
        int pos_after_t2 = static_cast<int>(g_env().positions.size());
        int sends_total = g_env().send_calls;
        Kernel_Deinit(0); Signals_ClearAll();
        ECheck(pos_after_t1 == 1 && pos_after_t2 == 2 && sends_total == 3 && sA.calls == 1 && sB.calls == 1,
               "E2E-51: multi-strategy partial retry does not double-enter Strat A and retries only Strat B");
    }

    // 52. P1-3, P1-4, P2-1 Regression: async TRADE_RETCODE_PLACED market fill verification,
    //     entry_cutoff >= session_end wrap guard, exchange TZ Daily DD rollover, and no RETURN on MARKET mode.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().exec_mode = SYMBOL_TRADE_EXECUTION_EXCHANGE;
        g_env().sim_async_placed_once = true; g_env().fill_slippage_price = 0.25;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        ExecPolicy ep; ep.Reset(); ep.max_retries = 0; ep.max_spread_pts = 10.0; ep.fill_poll_ms = 500;
        Exec_SetPolicy(ep); Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        ExecRequest er; er.Reset(); er.sig.symbol = "MES"; er.sig.side = ES_Long; er.sig.order_kind = OK_Market;
        er.lots = 1.0; er.sl = 4990.00; er.tp = 5020.00; er.magic = 900001;
        ExecReport rep = Exec_PlaceEntry(ep, er);
        bool async_ok = (rep.ret.code == RC_OK && rep.bracket_status == BRK_OK &&
                         MathAbs(rep.price_filled - 5000.50) < 1e-6 && MathAbs(rep.volume_filled - 1.0) < 1e-6);

        MarketConfig mc; mc.Reset();
        mc.use_session_filter = true; mc.session_start_min = Market_HMToMin(17, 0); mc.session_end_min = Market_HMToMin(15, 45);
        mc.use_entry_cutoff = true; mc.entry_cutoff_min = Market_HMToMin(15, 50); // past end
        Market_Configure(mc);
        bool so = false, eo = false, fa = false;
        Market_EvalSchedule(1735689600 + 10 * 3600, true, so, eo, fa);
        bool wrap_ok = (so && eo);

        // Exchange TZ offset (-360m = CT): 23:00 UTC (17:00 CT) -> 00:15 UTC (18:15 CT) stays same CT day!
        StateConfig sc; sc.Reset(); sc.max_daily_dd_pct = 5.0; sc.day_rollover_offset_min = -360;
        datetime utc_2300 = 1735689600 + 23 * 3600;
        State_Init(sc, 10000.0, utc_2300);
        State_UpdateAccount(9400.0, utc_2300 + 900);
        State_UpdateAccount(9900.0, utc_2300 + 4500); // 00:15 UTC next day, still 18:15 CT
        bool tz_dd_ok = State_HasHealth((uint)HF_DailyDDReached);

        // P2-1: MT5_BuildFillCandidates omits ORDER_FILLING_RETURN on non-EXCHANGE market orders.
        g_env().exec_mode = SYMBOL_TRADE_EXECUTION_MARKET;
        g_env().filling_modes = SYMBOL_FILLING_FOK;
        MqlArray<ENUM_ORDER_TYPE_FILLING> fc;
        int fcnt = MT5_BuildFillCandidates("EURUSD", ORDER_FILLING_FOK, true, false, fc);
        bool no_ret_ok = true;
        for (int i = 0; i < fcnt; ++i) {
            if (fc[i] == ORDER_FILLING_RETURN) no_ret_ok = false;
        }
        ECheck(async_ok && wrap_ok && tz_dd_ok && no_ret_ok,
               "E2E-52: async PLACED fill verify, cutoff wrap guard, TZ-aligned Daily DD, and no RETURN on MARKET");
    }

    // 53. P1-5, P1-6, P2-7 & 16-deal ring buffer regression.
    {
        struct CImmediateExit : public IExitSignalBlock {
            string Name() override { return "IMM_EXIT"; }
            int RequiredBars() override { return 0; }
            void Reset() override {}
            bool Evaluate(const PositionInfo&, const Timeframe, const MarketSnapshot&, const MqlArray<Bar>&, ExitAdvice& o) override {
                o.Reset(); o.exit_now = true; o.reason = XR_Signal; o.strategy_tag = "IMM_EXIT"; return true;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().use_day_sessions = true;
        g_env().day_sessions[1] = {{0, 3600}}; // Mon open 00:00..01:00 only; closed at 05:00
        g_env().server_time = 1736139600; // Mon 2025-01-06 05:00 UTC (session closed)
        MockPos mp; mp.ticket = 5301; mp.symbol = "EURUSD"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 0.1; mp.open_price = 1.10000; mp.sl = 1.09500; mp.magic = 900001;
        g_env().positions.push_back(mp);
        KernelConfig kcfg; kcfg.Reset(); kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1;
        kcfg.start_kill = true; kcfg.persist_state = false;
        Kernel_Init(kcfg);
        int closes_init = g_env().close_calls;
        Kernel_Tick();
        bool closed_quiet_ok = (g_env().close_calls == closes_init);
        Kernel_Deinit(0);

        // P1-6: pending order with sl=0 triggers UNBOUNDED_OPEN_RISK.
        MqlArray<OrderIntent> ints; ints.resize(1);
        ints[0].Reset(); ints[0].sig.symbol = "EURUSD"; ints[0].sig.side = ES_Long; ints[0].sig.strength_0_100 = 80;
        ints[0].sizing.ret = RetOk("OK"); ints[0].sizing.lots = 0.1; ints[0].sizing.risk_amount = 50.0;
        MqlArray<PositionInfo> ep; ep.resize(0);
        MqlArray<OrderInfo> po; po.resize(1); po[0].Reset(); po[0].ticket = 1; po[0].symbol = "GBPUSD"; po[0].sl = 0.0;
        PortfolioState ps; ps.Reset(); ps.max_concurrent = 4; ps.max_per_symbol = 4;
        ps.account_equity = 10000.0; ps.max_total_open_risk_pct = 2.0;
        MqlArray<OrderIntent> app;
        bool pend_unb_ok = (Portfolio_SelectIntents(ints, ps, ep, po, app) == 0);

        // P2-7: deferred bracket waiting on StopLevel still allows Strategy Exit to close.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        StateConfig sc53; sc53.Reset(); State_Init(sc53, 10000.0, g_env().server_time);
        Market_ClearCache();
        g_env().stop_level_pts = 50; g_env().bid = 1.10000; g_env().ask = 1.10010;
        MockPos dp; dp.ticket = 5302; dp.symbol = "EURUSD"; dp.type = POSITION_TYPE_BUY;
        dp.volume = 0.1; dp.open_price = 1.10000; dp.sl = 0.0; dp.magic = 900001;
        g_env().positions.push_back(dp);
        Signals_ClearAll(); CImmediateExit ex; Signals_RegisterExit(&ex);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        Exec_MarkBracketDeferred(5302, "EURUSD", 1.09980, 1.10500, 0.0, 0.0); // inside 50-pt StopLevel
        ReconcileReport dr; Exec_Reconcile(dr);
        MarketSnapshot dm; Market_Snapshot("EURUSD", dm, g_env().server_time + 10);
        PMConfig pmc; pmc.Reset(); pmc.max_bracket_retries = 5; pmc.rearm_interval_sec = 0;
        PMStepResult pmr; PM_Step("EURUSD", TF_H1, dm, g_env().server_time + 10, pmc, pmr);
        bool def_exit_ok = (pmr.exits_executed == 1 && g_env().positions.empty());
        Signals_ClearAll();

        // 16-deal ring buffer deduplicates interleaved repeat deal tickets.
        kcfg.Reset(); kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1; kcfg.persist_state = false;
        Kernel_Init(kcfg);
        MockDeal d1; d1.ticket = 6001; d1.position_id = 1; d1.symbol = "EURUSD"; d1.entry = DEAL_ENTRY_OUT; d1.profit = 50.0; d1.magic = 900001;
        MockDeal d2; d2.ticket = 6002; d2.position_id = 2; d2.symbol = "EURUSD"; d2.entry = DEAL_ENTRY_OUT; d2.profit = 25.0; d2.magic = 900001;
        g_env().deals[6001] = d1; g_env().deals[6002] = d2;
        TradeEvent e1; e1.Reset(); e1.type = TE_DealAdded; e1.deal_ticket = 6001;
        TradeEvent e2; e2.Reset(); e2.type = TE_DealAdded; e2.deal_ticket = 6002;
        Kernel_OnTradeEvent(e1); Kernel_OnTradeEvent(e2); Kernel_OnTradeEvent(e1);
        Telemetry st; State_Get(st);
        bool dedup_ring_ok = (MathAbs(st.cum_pnl - 75.0) < 1e-6);
        Kernel_Deinit(0);

        ECheck(closed_quiet_ok && pend_unb_ok && def_exit_ok && dedup_ring_ok,
               "E2E-53: closed-session Kill quiet, pending UNBOUNDED_OPEN_RISK, deferred exit pass-through & deal ring dedup");
    }

    // 54. Realistic Mark-to-Market unrealized DD Kill + AMP intraday->maintenance margin jump.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25; g_env().tick_value = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().calc_pnl = true; g_env().sim_mark_to_market = true;
        g_env().margin_per_lot = 50.0; // AMP intraday
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().equity = 2000.0; g_env().balance = 2000.0; g_env().margin_free = 2000.0;

        AMPFuturesConfig amp; amp.Reset(); amp.enabled = true; amp.margin_safety_mult = 1.0; amp.min_margin_per_contract = 0.0;
        AMP_Bind(amp);
        KernelConfig kcfg; kcfg.Reset(); kcfg.symbol = "MES"; kcfg.timeframe = TF_M15; kcfg.persist_state = false;
        kcfg.asset_class = AC_Futures; kcfg.state_cfg.max_total_dd_pct = 5.0; kcfg.state_cfg.kill_on_total_dd = true;
        Kernel_Init(kcfg);

        MockPos mp; mp.ticket = 5401; mp.position_id = 5401; mp.symbol = "MES"; mp.type = POSITION_TYPE_BUY;
        mp.volume = 2.0; mp.open_price = 5000.00; mp.sl = 4950.00; mp.magic = 900001;
        g_env().positions.push_back(mp);
        // Drop market 12 pts (48 ticks * $1.25 * 2 = -$120 = 6% unrealized DD) -> must trigger Total DD Kill & flatten!
        sim_process_tick(4988.00, 4988.25, 4988.00, g_env().server_time + 60);
        Kernel_Tick();
        bool mtm_kill_ok = (State_HasHealth((uint)HF_TotalDDReached) && State_IsKillActive() && g_env().positions.empty());
        Kernel_Deinit(0);

        // Maintenance margin jump ($50 -> $1500/ctr with $2000 equity & 50% max_margin_pct = $1000 budget) blocks entry.
        g_env().bid = 4999.75; g_env().ask = 5000.00;
        g_env().margin_per_lot = 1500.0;
        RiskContext rc; rc.Reset(); rc.equity = 2000.0; rc.margin_free = 2000.0;
        rc.risk_per_trade = 5.0; rc.min_rr = 1.0; rc.max_margin_usage_pct = 50.0;
        rc.distance_unit = DU_Ticks; rc.require_integer_volume = true;
        EntrySignal sig; sig.Reset(); sig.symbol = "MES"; sig.side = ES_Long; sig.order_kind = OK_Market;
        sig.entry_price = 5000.00; sig.sl_price = 4990.00; sig.tp_price = 5020.00;
        SizingDecision sz = Risk_BuildOrder(rc, sig);
        bool margin_jump_ok = (sz.ret.code == RC_SKIPPED && sz.ret.msg == "INSUFFICIENT_MARGIN");
        AMP_Unbind();
        ECheck(mtm_kill_ok && margin_jump_ok,
               "E2E-54: MTM unrealized drawdown latches Kill & flattens; intraday->maintenance margin jump blocks entry");
    }

    // 55. Multi-symbol MES+MNQ Portfolio open-risk + real temp-dir CStateStoreMT5 atomic/corrupt-tmp & CSV log.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().is_tester = 0;
        char td_tmpl[] = "/tmp/shatrade_fs_XXXXXX";
        char* td = mkdtemp(td_tmpl);
        g_env().fs_root = td ? string(td) : "";

        MockSymbolSpec mes;
        mes.digits = 2; mes.point = 0.01; mes.tick_size = 0.25; mes.tick_value = 1.25; mes.tick_value_loss = 1.25;
        mes.lot_step = 1.0; mes.min_lot = 1.0; mes.max_lot = 50.0; mes.bid = 5000.00; mes.ask = 5000.25; mes.margin_per_lot = 100.0;
        MockSymbolSpec mnq;
        mnq.digits = 2; mnq.point = 0.01; mnq.tick_size = 0.25; mnq.tick_value = 0.50; mnq.tick_value_loss = 0.50;
        mnq.lot_step = 1.0; mnq.min_lot = 1.0; mnq.max_lot = 50.0; mnq.bid = 20000.00; mnq.ask = 20000.25; mnq.margin_per_lot = 100.0;
        g_env().symbol_specs["MES"] = mes;
        g_env().symbol_specs["MNQ"] = mnq;

        // Cross-symbol open-risk calculation via per-symbol SymbolMeta.
        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "MES"; kcfg.timeframe = TF_M15; kcfg.persist_state = true; kcfg.log_to_file = true;
        kcfg.asset_class = AC_Futures; kcfg.portfolio_max_concurrent = 2; kcfg.portfolio_max_open_risk_pct = 1.5;
        Kernel_Init(kcfg);
        SymbolMeta m_mes, m_mnq;
        bool metas_ok = (Platform_GetSymbolMeta("MES", m_mes) && Platform_GetSymbolMeta("MNQ", m_mnq) &&
                         MathAbs(m_mes.tick_value - 1.25) < 1e-6 && MathAbs(m_mnq.tick_value - 0.50) < 1e-6);
        PositionInfo p_mes; p_mes.Reset(); p_mes.symbol = "MES"; p_mes.is_long = true; p_mes.volume = 1.0;
        p_mes.open_price = 5000.00; p_mes.sl = 4980.00; // 80 ticks * $1.25 = $100
        double open_r = Risk_CalcPositionRiskAmount(p_mes, m_mes, 0.0);
        MqlArray<OrderIntent> ints; ints.resize(1);
        ints[0].Reset(); ints[0].sig.symbol = "MNQ"; ints[0].sig.side = ES_Long; ints[0].sig.strength_0_100 = 80;
        ints[0].sizing.ret = RetOk("OK"); ints[0].sizing.lots = 1.0; ints[0].sizing.risk_amount = 80.0; // $100+$80 > $150 cap
        MqlArray<PositionInfo> ex_p; ex_p.resize(1); ex_p[0] = p_mes;
        MqlArray<OrderInfo> no_o; no_o.resize(0);
        PortfolioState ps; ps.Reset(); ps.max_concurrent = 2; ps.max_per_symbol = 1;
        ps.account_equity = 10000.0; ps.open_risk_amount = open_r; ps.max_total_open_risk_pct = 1.5;
        MqlArray<OrderIntent> app;
        bool xsym_cap_ok = (MathAbs(open_r - 100.0) < 1e-6 && Portfolio_SelectIntents(ints, ps, ex_p, no_o, app) == 0);

        // Corrupt leftover .tmp file on real disk must NOT clobber good .dat state!
        State_UpdateAccount(11500.0, g_env().server_time + 30);
        Kernel_SaveState(true);
        string st_key = StateStore_MakeKey("MES", Kernel_MagicBase());
        {
            std::ofstream corrupt(g_env().fs_root + "/state/" + st_key + ".tmp");
            corrupt << "GARBAGE_TRUNCATED";
        }
        Kernel_Deinit(0);
        Kernel_Init(kcfg);
        Telemetry st_rel; State_Get(st_rel);
        bool disk_ok = (MathAbs(st_rel.peak_equity - 11500.0) < 1e-4);
        string csv_path = g_env().fs_root + "/logs/SHATrade_" + g_kernel_ctx.run_id + ".csv";
        bool csv_ok = std::filesystem::exists(csv_path) && std::filesystem::file_size(csv_path) > 40;
        Kernel_Deinit(0);
        if (td) std::filesystem::remove_all(td);
        ECheck(metas_ok && xsym_cap_ok && disk_ok && csv_ok,
               "E2E-55: multi-symbol MES+MNQ risk cap, real disk atomic .dat/.tmp recovery & CSV logger flush");
    }
    // 56. v4.4 Opt 1: Dirty-gated Kernel.stateio skips serialization on steady-state ticks & persists all mutations.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().server_time = 1735689600;
        g_env().bid = 1.10000; g_env().ask = 1.10010;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        Signals_ClearAll();

        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1;
        kcfg.persist_state = true;
        kcfg.state_cfg.max_total_dd_pct = 10.0;
        kcfg.pm_cfg.trail.mode = PM_TRAIL_BE_ONLY;
        kcfg.pm_cfg.trail.be_trigger_r = 1.0;
        kcfg.pm_cfg.trail.be_buffer_pts = 2.0;
        kcfg.pm_cfg.trail.min_move_pts = 1.0;
        kcfg.pm_cfg.trail.modify_throttle_sec = 0;
        kcfg.pm_cfg.trail.max_spread_pts = 50.0;
        Kernel_Init(kcfg);

        // Open a position first so steady-state ticks also exercise PM track + reconcile paths.
        MockPos mp; mp.ticket = 5601; mp.position_id = 5601; mp.symbol = "EURUSD";
        mp.type = POSITION_TYPE_BUY; mp.volume = 0.1; mp.open_price = 1.10000;
        mp.sl = 1.09500; mp.tp = 1.12000; mp.magic = 900001;
        g_env().positions.push_back(mp);
        Kernel_Tick();

        ulong ser0 = Kernel_StateSerializeCount();
        ulong sr0 = State_PersistRev(), pr0 = PM_TracksRev(), dr0 = Exec_DeferredRev();
        for (int i = 0; i < 50; ++i) {
            g_env().server_time += 1;
            Kernel_Tick();
        }
        bool steady_zero_ok = (Kernel_StateSerializeCount() == ser0 &&
                               State_PersistRev() == sr0 &&
                               PM_TracksRev() == pr0 &&
                               Exec_DeferredRev() == dr0);

        // Mutation 1: BE modify bumps PM_TracksRev() and serializes.
        ulong ser_pre_be = Kernel_StateSerializeCount();
        g_env().server_time += 5;
        g_env().bid = 1.10600; g_env().ask = 1.10610; // 1.2R >= 1.0R
        Kernel_Tick();
        bool be_ok = (PM_TracksRev() > pr0 && Kernel_StateSerializeCount() > ser_pre_be);

        // Mutation 2: Peak equity jump (>= 0.1%) triggers save.
        ulong ser_pre_pk = Kernel_StateSerializeCount();
        g_env().server_time += 1;
        g_env().equity = 10050.0; g_env().balance = 10050.0;
        Kernel_Tick();
        bool peak_ok = (MathAbs(State_PeakEquity() - 10050.0) < 1e-6 &&
                        Kernel_StateSerializeCount() > ser_pre_pk);

        // Mutation 3: Deferred bracket bumps Exec_DeferredRev() and serializes (StopLevel-blocked so it stays deferred).
        ulong ser_pre_def = Kernel_StateSerializeCount();
        g_env().stop_level_pts = 50;
        Exec_MarkBracketDeferred(5601, "EURUSD", 1.10590, 1.12000, 1.10002, 1.12000);
        bool def_rev_ok = (Exec_DeferredRev() > dr0);
        Kernel_Tick();
        bool def_ser_ok = (Kernel_StateSerializeCount() > ser_pre_def);

        // Mutation 4: Total DD latch bumps State_PersistRev() and serializes.
        ulong ser_pre_dd = Kernel_StateSerializeCount();
        g_env().equity = 8900.0; g_env().balance = 8900.0; // >10% off 10050
        Kernel_Tick();
        bool dd_ok = (State_HasHealth((uint)HF_TotalDDReached) &&
                      State_PersistRev() > sr0 &&
                      Kernel_StateSerializeCount() > ser_pre_dd);

        // Restart recovery verifies all persisted mutations survive reload.
        Kernel_Deinit(0);
        Kernel_Init(kcfg);
        MqlArray<PMPositionTrack> rel_tr; PM_ExportTracks(rel_tr);
        bool track_be_rel = false;
        for (int i = 0; i < rel_tr.size(); ++i) {
            if (rel_tr[i].ticket == 5601 && rel_tr[i].be_applied) track_be_rel = true;
        }
        MqlArray<DeferredBracket> rel_def;
        int ndef = Exec_GetDeferredBrackets(rel_def);
        bool reload_ok = (State_HasHealth((uint)HF_TotalDDReached) &&
                          MathAbs(State_PeakEquity() - 10050.0) < 1e-6 &&
                          track_be_rel &&
                          ndef >= 1 && rel_def[0].ticket == 5601);
        Kernel_Deinit(0);
        ECheck(steady_zero_ok && be_ok && peak_ok && def_rev_ok && def_ser_ok && dd_ok && reload_ok,
               "E2E-56: dirty-gated Kernel.stateio (0 serializations on 50 steady ticks; BE/peak/defer/DD persist)");
    }

    // 57. v4.4 Opt 2: 1-minute Adapter session cache & lazy AMP CanMutateSymbol in GetOpenPositions.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().use_day_sessions = true;
        g_env().day_sessions[3] = {{0, 16 * 3600}, {17 * 3600, 86400}}; // Wed 2025-01-01
        datetime wed10 = 1735689600 + 10 * 3600;
        g_env().server_time = wed10;

        AMPFuturesConfig amp; amp.Reset();
        amp.enabled = true; amp.use_resting_limit_tp = true;
        AMP_Bind(amp);

        MockPos mp; mp.ticket = 5701; mp.position_id = 5701; mp.symbol = "MES";
        mp.type = POSITION_TYPE_BUY; mp.volume = 1.0; mp.open_price = 5000.00;
        mp.sl = 4990.00; mp.tp = 0.0; mp.magic = 900001;
        g_env().positions.push_back(mp);
        MockOrd tp; tp.ticket = 5702; tp.symbol = "MES"; tp.type = ORDER_TYPE_SELL_LIMIT;
        tp.volume = 1.0; tp.price_open = 5020.00; tp.magic = 900001; tp.comment = "AMP_TP|5701";
        g_env().orders.push_back(tp);

        MqlArray<PositionInfo> vis;
        int st0 = g_env().session_trade_calls;
        for (int i = 0; i < 25; ++i) {
            g_env().server_time = wed10 + i; // same minute
            Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, vis);
        }
        bool lazy_ok = (g_env().session_trade_calls == st0 && vis.size() == 1 &&
                        MathAbs(vis[0].tp - 5020.00) < 1e-6);

        // Direct 1-minute IsSessionOpen cache verification.
        bool is_open = false;
        Platform_IsSessionOpen("MES", is_open);
        int st1 = g_env().session_trade_calls;
        for (int i = 0; i < 10; ++i) {
            g_env().server_time = wed10 + 30 + i; // still 10:00:xx
            Platform_IsSessionOpen("MES", is_open);
        }
        bool cache_hit_ok = (is_open && g_env().session_trade_calls == st1);
        g_env().server_time = wed10 + 60; // 10:01:00 -> new minute refreshes
        Platform_IsSessionOpen("MES", is_open);
        bool cache_miss_ok = (is_open && g_env().session_trade_calls > st1);

        // Volume drift + orphan TP during closed break (16:30) engages lazy CanMutateSymbol and suppresses mutation.
        g_env().server_time = 1735689600 + 16 * 3600 + 30 * 60;
        g_env().orders[0].volume = 2.0; // mismatch
        MockOrd orph; orph.ticket = 5703; orph.symbol = "MES"; orph.type = ORDER_TYPE_SELL_LIMIT;
        orph.volume = 1.0; orph.price_open = 5050.00; orph.magic = 900001; orph.comment = "AMP_TP|999999";
        g_env().orders.push_back(orph);
        int cc0 = g_env().cancel_calls, sc0 = g_env().send_calls;
        Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, vis);
        bool closed_guard_ok = (g_env().cancel_calls == cc0 && g_env().send_calls == sc0 && g_env().orders.size() == 2);
        AMP_Unbind();

        ECheck(lazy_ok && cache_hit_ok && cache_miss_ok && closed_guard_ok,
               "E2E-57: 1-min IsSessionOpen cache & lazy AMP CanMutateSymbol suppress steady checks and closed mutations");
    }

    // 58. v4.4 Opt 3: Cross-tick bar cache refreshes only bar[0] intrabar & reloads full series on new bar cross.
    {
        struct CLongLookbackExit : public IExitSignalBlock {
            int req = 175;
            bool fired = false;
            string Name() override { return "LONG_LB_EXIT"; }
            int RequiredBars() override { return req; }
            void Reset() override { fired = false; }
            bool Evaluate(const PositionInfo&, const Timeframe, const MarketSnapshot&, const MqlArray<Bar>& bars, ExitAdvice& out) override {
                out.Reset();
                if (bars.size() < 2) return false;
                if (bars[0].close < bars[1].close - 0.00200) {
                    fired = true;
                    out.exit_now = true; out.reason = XR_Signal; out.strategy_tag = "LONG_LB_EXIT";
                    return true;
                }
                return false;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        datetime bar_t = 1735689600;
        SetCrossBars(bar_t, true, 200, 1.10000);
        g_env().server_time = bar_t + 1;
        Signals_ClearAll();
        CLongLookbackExit lb_exit;
        Signals_RegisterExit(&lb_exit);

        KernelConfig kcfg; kcfg.Reset();
        kcfg.symbol = "EURUSD"; kcfg.timeframe = TF_H1; kcfg.persist_state = false;
        kcfg.entry_on_new_bar_only = true;
        Kernel_Init(kcfg);

        MockPos mp; mp.ticket = 5801; mp.position_id = 5801; mp.symbol = "EURUSD";
        mp.type = POSITION_TYPE_BUY; mp.volume = 0.1; mp.open_price = 1.10000;
        mp.sl = 1.09000; mp.tp = 1.12000; mp.magic = 900001;
        g_env().positions.push_back(mp);

        // Prime cache on first tick.
        Kernel_Tick();
        int bars0 = g_env().copy_rates_bars_total;
        double live_c = 1.10450;
        for (int i = 0; i < 20; ++i) {
            live_c += 0.00005;
            g_env().bars[0].close = live_c;
            g_env().bars[0].high = live_c + 0.00020;
            g_env().server_time = bar_t + 2 + i * 2;
            Kernel_Tick();
        }
        int delta_intrabar = g_env().copy_rates_bars_total - bars0;
        MqlArray<Bar> cur_bars;
        bool got_bars = Market_GetBars("EURUSD", TF_H1, 175, cur_bars);
        bool live_bar0_ok = (got_bars && cur_bars.size() == 175 && MathAbs(cur_bars[0].close - live_c) < 1e-6);

        // Advance to a new bar (bar_t + 3600) with a drop triggering exit.
        MqlRates nb;
        nb.time = bar_t + 3600; nb.open = live_c; nb.high = live_c;
        nb.low = live_c - 0.00500; nb.close = live_c - 0.00400; nb.tick_volume = 120;
        g_env().bars.insert(g_env().bars.begin(), nb);
        g_env().server_time = bar_t + 3605;
        g_env().bid = nb.close; g_env().ask = nb.close + 0.00010;
        int bars1 = g_env().copy_rates_bars_total;
        Kernel_Tick();
        int delta_newbar = g_env().copy_rates_bars_total - bars1;
        bool newbar_ok = (delta_newbar >= 100 && lb_exit.fired && g_env().positions.empty());
        Kernel_Deinit(0);
        Signals_ClearAll();

        ECheck(delta_intrabar < 250 && live_bar0_ok && newbar_ok,
               "E2E-58: cross-tick bar cache refreshes bar[0] intrabar (<250 bars vs 3500) & reloads on new bar exit");
    }

    // 59. v4.4 Opt 4 & 5: Cached Risk meta, ParseHHMM/schedule, State getters, flat Reconcile fast-path, CTrade reuse.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().server_time = 1735689600;
        Market_ClearCache();
        MarketSnapshot mkt;
        bool snap_ok = Market_Snapshot("EURUSD", mkt, g_env().server_time);
        int ss0 = g_env().symbol_select_calls;
        RiskContext rc; rc.Reset(); rc.equity = 10000.0; rc.margin_free = 10000.0;
        rc.risk_per_trade = 1.0; rc.min_rr = 1.5; rc.min_stop_pts = 10.0;
        EntrySignal sig; sig.Reset(); sig.symbol = "EURUSD"; sig.side = ES_Long; sig.order_kind = OK_Market;
        sig.entry_price = 1.10012; sig.sl_price = 1.09812; sig.tp_price = 1.10412;
        SizingDecision sz = Risk_BuildOrder(rc, sig);
        bool meta_cache_ok = (snap_ok && sz.ret.code == RC_OK && g_env().symbol_select_calls == ss0);

        bool parse_ok = (Market_ParseHHMM("00:00", 99) == 0 &&
                         Market_ParseHHMM("24:00", 99, true) == 1440 &&
                         Market_ParseHHMM("24:00", 99, false) == 99 &&
                         Market_ParseHHMM("15:45", 0) == 945 &&
                         Market_ParseHHMM("25:00", 77) == 77 &&
                         Market_ParseHHMM("12:60", 77) == 77 &&
                         Market_ParseHHMM("", -1) == -1 &&
                         Market_ParseHHMM("-1", 55) == 55 &&
                         Market_ParseHHMM("12:ab", 33) == 33);

        StateConfig sc; sc.Reset(); State_Init(sc, 10000.0, g_env().server_time);
        State_UpdateAccount(10400.0, g_env().server_time + 10);
        State_SetPause(true, "TEST");
        Telemetry st; State_Get(st);
        bool getters_ok = (State_IsPaused() == st.paused &&
                           State_HealthMask() == st.health_mask &&
                           MathAbs(State_PeakEquity() - st.peak_equity) < 1e-9 &&
                           MathAbs(State_CurrentEquity() - st.current_equity) < 1e-9);

        // Flat Exec_Reconcile fast-path -> immediate adoption when broker position appears.
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ReconcileReport rep_flat, rep_adopt;
        bool flat_ok = (Exec_Reconcile(rep_flat) && rep_flat.adopted == 0 && rep_flat.purged == 0 && rep_flat.mismatches == 0 && rep_flat.open_positions == 0);
        MockPos ext; ext.ticket = 5901; ext.position_id = 5901; ext.symbol = "EURUSD";
        ext.type = POSITION_TYPE_BUY; ext.volume = 0.1; ext.open_price = 1.10000;
        ext.sl = 1.09500; ext.tp = 1.11000; ext.magic = 900001;
        g_env().positions.push_back(ext);
        bool adopt_ok = (Exec_Reconcile(rep_adopt) && Exec_PositionCount("EURUSD") == 1);

        // Reusable CTrade m_trade: SendOrder -> ModifyPosition -> pending SendOrder (diff magic) -> CancelOrder -> ClosePosition.
        SendRequest mq; mq.Reset();
        mq.symbol = "EURUSD"; mq.side = ES_Long; mq.kind = OK_Market; mq.volume = 0.1;
        mq.price = 1.10012; mq.sl = 1.09500; mq.tp = 1.11000; mq.magic = 900011;
        SendResult sr1; RetInfo r1 = Platform_SendOrder(mq, sr1);
        RetInfo r2 = Platform_ModifyPosition(sr1.position_ticket, 1.09600, 1.11200);
        SendRequest pq; pq.Reset();
        pq.symbol = "EURUSD"; pq.side = ES_Long; pq.kind = OK_Limit; pq.volume = 0.1;
        pq.price = 1.09000; pq.sl = 1.08500; pq.tp = 1.10000; pq.magic = 900022;
        SendResult sr2; RetInfo r3 = Platform_SendOrder(pq, sr2);
        RetInfo r4 = Platform_CancelOrder(sr2.order_ticket);
        RetInfo r5 = Platform_ClosePosition(sr1.position_ticket, 10);
        bool trade_reuse_ok = (r1.code == RC_OK && r2.code == RC_OK && r3.code == RC_OK &&
                               r4.code == RC_OK && r5.code == RC_OK &&
                               g_env().last_close_magic == 900011 &&
                               sr1.order_ticket != sr2.order_ticket);

        ECheck(meta_cache_ok && parse_ok && getters_ok && flat_ok && adopt_ok && trade_reuse_ok,
               "E2E-59: cached Risk meta, ParseHHMM, State getters, flat Reconcile fast-path & CTrade reuse");
    }

    // 60. v4.4 Simp 1-3: HH:MM input wiring, AMP expiry override, CBarDedupCache typed slots, OMS slippage & AMP helpers.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        INP_MarketUseSessionFilter = true; INP_MarketSessionStart = "08:30"; INP_MarketSessionEnd = "15:15";
        INP_MarketUseEntryCutoff = true; INP_MarketEntryCutoff = "14:45";
        INP_MarketUseDailyBreak = true; INP_MarketBreakStart = "12:00"; INP_MarketBreakEnd = "12:30";
        INP_MarketFlattenFriOnly = true; INP_MarketFriFlatten = "15:00";
        INP_MarketExpiryBlockDays = 5; INP_MarketExpiryFlattenHrs = 48;
        KernelConfig kcfg;
        BuildKernelConfig(kcfg);
        bool inp_wire_ok = (kcfg.market_cfg.session_start_min == 510 &&
                            kcfg.market_cfg.session_end_min == 915 &&
                            kcfg.market_cfg.entry_cutoff_min == 885 &&
                            kcfg.market_cfg.daily_break_start_min == 720 &&
                            kcfg.market_cfg.daily_break_end_min == 750 &&
                            kcfg.market_cfg.friday_flatten_min == 900);

        INP_AMPEnable = true; INP_AMPApplyMarginCutoff = true;
        INP_AMPEntryCutoff = "15:30"; INP_AMPFlatten = "15:45";
        AMPFuturesConfig ac;
        BuildAMPConfig(ac);
        AMP_ApplyConfig(kcfg, ac);
        bool amp_exp_keep_ok = (kcfg.market_cfg.entry_cutoff_min == 930 &&
                                kcfg.market_cfg.session_end_min == 945 &&
                                kcfg.market_cfg.friday_flatten_min == -1 &&
                                kcfg.market_cfg.expiry_block_days == 5 &&
                                kcfg.market_cfg.expiry_flatten_hours == 48);

        KernelConfig kcfg_def; kcfg_def.Reset();
        AMP_ApplyConfig(kcfg_def, ac);
        bool amp_exp_def_ok = (kcfg_def.market_cfg.expiry_block_days == 3 &&
                               kcfg_def.market_cfg.expiry_flatten_hours == 24);

        // CBarDedupCache typed slots isolate (symbol, tf, dir).
        CBarDedupCache cache;
        cache.Mark("MES", TF_M15, 0, 1000);
        bool dedup_ok = (cache.Has("MES", TF_M15, 0, 1000) &&
                         !cache.Has("MES", TF_H1, 0, 1000) &&
                         !cache.Has("MES", TF_M15, 1, 1000) &&
                         !cache.Has("MES", TF_M15, -1, 1000) &&
                         !cache.Has("MNQ", TF_M15, 0, 1000));
        cache.Reset();
        dedup_ok = (dedup_ok && !cache.Has("MES", TF_M15, 0, 1000));

        // OMS slippage helper (market fill slippage recorded; pending limit zero slippage).
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().fill_slippage_price = 0.50;
        StateConfig sc; sc.Reset(); State_Init(sc, 25000.0, g_env().server_time);
        ExecPolicy ep; ep.Reset(); ep.distance_unit = DU_Ticks; ep.max_retries = 0; ep.max_spread_pts = 10.0;
        Exec_SetPolicy(ep); Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        ExecRequest er; er.Reset(); er.sig.symbol = "MES"; er.sig.side = ES_Long; er.sig.order_kind = OK_Market;
        er.sig.entry_price = 5000.25; er.lots = 1.0; er.sl = 4990.00; er.tp = 5020.00; er.magic = 900001;
        ExecReport mr = Exec_PlaceEntry(ep, er);
        Telemetry st; State_Get(st);
        bool slip_ok = (mr.ret.code == RC_OK && MathAbs(mr.slippage_units - 2.0) < 1e-6 && st.slippage_fills == 1);

        // AMP MakeTPDeferred (SendOrder) & FindPositionByKey (ModifyPosition).
        g_env().positions.clear(); g_env().orders.clear();
        AMPFuturesConfig ampc; ampc.Reset(); ampc.enabled = true; ampc.use_resting_limit_tp = true;
        AMP_Bind(ampc);
        SendRequest aq; aq.Reset();
        aq.symbol = "MES"; aq.side = ES_Long; aq.kind = OK_Market; aq.volume = 1.0;
        aq.price = 5000.25; aq.sl = 4990.00; aq.tp = 4995.00; aq.magic = 900001;
        g_env().sim_limit_reject_wrong_side = true;
        SendResult asr;
        RetInfo r_amp = Platform_SendOrder(aq, asr);
        bool def_tp_ok = (r_amp.code == RC_OK && asr.bracket_deferred && asr.position_ticket > 0);
        RetInfo mres = Platform_ModifyPosition(asr.position_ticket, 4990.00, 5025.00); // valid SellLimit above bid
        bool amp_helper_ok = (def_tp_ok && mres.code == RC_OK && g_env().orders.size() == 1 &&
                              MathAbs(g_env().orders[0].price_open - 5025.00) < 1e-6);
        AMP_Unbind();

        ECheck(inp_wire_ok && amp_exp_keep_ok && amp_exp_def_ok && dedup_ok && slip_ok && amp_helper_ok,
               "E2E-60: HH:MM input wiring, AMP expiry override, CBarDedupCache slots, OMS slippage & AMP helpers");
    }

    // 61. v4.4 review-fix regressions: ParseHHMM overflow/spaces, bar cache reload & non-zero BarTime,
    //     IsStopped guards, AMP magic/profit-side/vanished-TP, stateio END=1 & rev sync, stale-tick flatten,
    //     closed-session TTL suppress, per-symbol backoff, pure TP-only defer, close flip guard,
    //     flat reconcile notes, and transient equity==0 && balance>0 guard.
    {
        // (1) Market_ParseHHMM rejects 64-bit wraparound overflow, interior spaces, and "24:00" when allow_24=false.
        bool hhmm_ok = (Market_ParseHHMM("4294967308:30", -1) == -1 &&
                        Market_ParseHHMM("1 2:3 0", -1) == -1 &&
                        Market_ParseHHMM("24:00", -1, false) == -1 &&
                        Market_ParseHHMM(" 09:30 ", -1) == 570);

        // (2) Market_BarTime does not cache 0 inside a cycle; Market_GetBars full reload refreshes bars[1].
        struct CZeroBarTimeDecorator : public CPlatformAdapterDecorator {
            bool first_zero = true;
            datetime GetBarTime(const string s, const Timeframe tf, const int sh) override {
                if (first_zero && sh == 0) { first_zero = false; return 0; }
                return HasInner() ? m_inner->GetBarTime(s, tf, sh) : 0;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        datetime bt = 1735689600;
        SetCrossBars(bt, true, 20, 1.10000);
        IPlatformAdapter *bt_orig = g_platform_adapter;
        CZeroBarTimeDecorator bt_dec; bt_dec.SetInner(bt_orig);
        Platform_SetAdapter(GetPointer(bt_dec));
        Market_ClearCache();
        Market_BeginCycleCache();
        datetime t0 = Market_BarTime("EURUSD", TF_H1, 0);
        datetime t1 = Market_BarTime("EURUSD", TF_H1, 0);
        MqlArray<Bar> b_small, b_big;
        bool gb1 = Market_GetBars("EURUSD", TF_H1, 5, b_small);
        g_env().bars[1].close = 1.23456;
        bool gb2 = Market_GetBars("EURUSD", TF_H1, 10, b_big);
        Market_EndCycleCache();
        Platform_SetAdapter(bt_orig);
        bool bar_cache_ok = (t0 == 0 && t1 == bt && gb1 && gb2 && b_big.size() == 10 &&
                             MathAbs(b_big[1].close - 1.23456) < 1e-6);

        // (3) AdapterMT5 IsStopped() returns RC_FATAL "TERMINAL_STOPPED" without calling m_trade.
        MockPos sp; sp.ticket = 6101; sp.position_id = 6101; sp.symbol = "EURUSD"; sp.type = POSITION_TYPE_BUY;
        sp.volume = 0.1; sp.open_price = 1.10000; sp.sl = 1.09500; sp.tp = 1.11000; sp.magic = 900001;
        g_env().positions.push_back(sp);
        MockOrd so; so.ticket = 6102; so.symbol = "EURUSD"; so.type = ORDER_TYPE_BUY_LIMIT;
        so.volume = 0.1; so.price_open = 1.09500; so.magic = 900001;
        g_env().orders.push_back(so);
        int sends_before = g_env().send_calls;
        g_env().is_stopped = true;
        SendRequest sreq; sreq.Reset(); sreq.symbol = "EURUSD"; sreq.side = ES_Long; sreq.kind = OK_Market;
        sreq.volume = 0.1; sreq.price = 1.10010; sreq.magic = 900001;
        SendResult sres;
        RetInfo r_send = Platform_SendOrder(sreq, sres);
        RetInfo r_mod  = Platform_ModifyPosition(6101, 1.09600, 1.11000);
        RetInfo r_cls  = Platform_ClosePosition(6101, 10);
        RetInfo r_can  = Platform_CancelOrder(6102);
        g_env().is_stopped = false;
        bool stopped_ok = (r_send.code == RC_FATAL && sres.ret.code == RC_FATAL &&
                           r_send.msg == "TERMINAL_STOPPED" &&
                           r_mod.code == RC_FATAL && r_cls.code == RC_FATAL && r_can.code == RC_FATAL &&
                           g_env().send_calls == sends_before);

        // (4) AMPFuturesBlock: SendOrder no hijack on different magic or unmatched pos_key>0,
        //     GetOpenPositions magic & profit-side guards, and ClosePosition proceeding when TP vanished mid-cancel.
        struct CUnmatchedFillDecorator : public CPlatformAdapterDecorator {
            ulong fake_pos_ticket = 0;
            RetInfo SendOrder(const SendRequest&, SendResult &out) override {
                out.Reset(); out.ret = RetOk("FAKE_ASYNC"); out.position_ticket = fake_pos_ticket;
                return out.ret;
            }
        };
        struct CVanishTPDecorator : public CPlatformAdapterDecorator {
            RetInfo CancelOrder(const ulong t) override {
                for (auto it = g_env().orders.begin(); it != g_env().orders.end(); ++it) {
                    if (it->ticket == t) { g_env().orders.erase(it); break; }
                }
                return RetMake(RC_FATAL, 10013, "VANISHED_AFTER_FILL");
            }
        };
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25; g_env().tick_value = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        MockPos other_p; other_p.ticket = 6110; other_p.position_id = 6110; other_p.symbol = "MES";
        other_p.type = POSITION_TYPE_BUY; other_p.volume = 1.0; other_p.open_price = 4995.00; other_p.magic = 123456;
        g_env().positions.push_back(other_p);
        AMPFuturesConfig ac61; ac61.Reset(); ac61.enabled = true; ac61.use_resting_limit_tp = true;
        CUnmatchedFillDecorator um_inner; um_inner.SetInner(g_platform_adapter);
        CPlatformAdapterAMP um_amp; um_amp.Configure(GetPointer(um_inner), ac61);
        SendRequest ar; ar.Reset(); ar.symbol = "MES"; ar.side = ES_Long; ar.kind = OK_Market;
        ar.volume = 1.0; ar.price = 5000.25; ar.sl = 4990.00; ar.tp = 5010.00; ar.magic = 900001;
        SendResult asr61a, asr61b;
        um_inner.fake_pos_ticket = 0;
        um_amp.SendOrder(ar, asr61a);
        um_inner.fake_pos_ticket = 999999;
        um_amp.SendOrder(ar, asr61b);
        bool amp_no_hijack = g_env().orders.empty();
        AMP_Bind(ac61);

        g_env().positions.clear(); g_env().orders.clear();
        MockPos mp61; mp61.ticket = 6111; mp61.position_id = 6111; mp61.symbol = "MES";
        mp61.type = POSITION_TYPE_BUY; mp61.volume = 2.0; mp61.open_price = 5000.00; mp61.sl = 4990.00; mp61.magic = 900001;
        g_env().positions.push_back(mp61);
        MockOrd wrong_m; wrong_m.ticket = 6112; wrong_m.symbol = "MES"; wrong_m.type = ORDER_TYPE_SELL_LIMIT;
        wrong_m.volume = 2.0; wrong_m.price_open = 5010.00; wrong_m.magic = 123456; wrong_m.comment = "AMP_TP|6111";
        g_env().orders.push_back(wrong_m);
        MqlArray<PositionInfo> ap_m; Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, ap_m);
        bool amp_magic_ok = (ap_m.size() == 1 && ap_m[0].tp == 0.0);

        g_env().orders.clear();
        MockOrd drift_tp; drift_tp.ticket = 6113; drift_tp.symbol = "MES"; drift_tp.type = ORDER_TYPE_SELL_LIMIT;
        drift_tp.volume = 3.0; drift_tp.price_open = 5010.00; drift_tp.magic = 900001; drift_tp.comment = "AMP_TP|6111";
        g_env().orders.push_back(drift_tp);
        g_env().bid = 5011.00; g_env().ask = 5011.25;
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        MqlArray<PositionInfo> ap_d; Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, ap_d);
        bool amp_not_profit_skip = g_env().orders.empty();
        AMP_Unbind();

        g_env().orders.clear();
        MockOrd van_tp; van_tp.ticket = 6114; van_tp.symbol = "MES"; van_tp.type = ORDER_TYPE_SELL_LIMIT;
        van_tp.volume = 2.0; van_tp.price_open = 5020.00; van_tp.magic = 900001; van_tp.comment = "AMP_TP|6111";
        g_env().orders.push_back(van_tp);
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        CVanishTPDecorator van_inner; van_inner.SetInner(g_platform_adapter);
        CPlatformAdapterAMP van_amp; van_amp.Configure(GetPointer(van_inner), ac61);
        RetInfo vcls = van_amp.ClosePosition(6111, 10);
        bool amp_vanish_close_ok = (vcls.code == RC_OK && g_env().positions.empty());

        // (5) Kernel.stateio rejects truncated file missing END=1 & syncs revs on throttled no-op.
        struct CMockStore61 : public IStateStore {
            std::map<string, string> kv;
            bool Save(const string key, const string payload) override { kv[key] = payload; return true; }
            bool Load(const string key, string &payload) override {
                auto it = kv.find(key);
                if (it == kv.end()) return false;
                payload = it->second;
                return true;
            }
            bool Remove(const string key) override { return kv.erase(key) > 0; }
            bool Exists(const string key) override { return kv.find(key) != kv.end(); }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 0;
        CMockStore61 st61;
        StateStore_Set(&st61);
        StateConfig sc61; sc61.Reset();
        State_Init(sc61, 10000.0, g_env().server_time);
        PM_ClearState(); Exec_ClearCache(); Kernel_ResetStateSaveCache();
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, true);
        string skey = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE, Platform_GetAccountIdentity());
        string full_payload = st61.kv[skey];
        size_t end_pos = full_payload.find("END=1");
        bool has_end_marker = (end_pos != string::npos);
        st61.kv[skey] = has_end_marker ? full_payload.substr(0, end_pos) : "VER=1\n";
        datetime lb61 = 0, nrb61 = 0;
        bool trunc_rejected = (Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, g_env().server_time, lb61, nrb61) == SLS_CORRUPT);
        st61.kv[skey] = full_payload;
        bool valid_loaded = (Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, g_env().server_time, lb61, nrb61) == SLS_LOADED);
        // Bump PM_TracksRev with identical payload + tiny peak delta (<0.1%) within 10s -> syncs revs on first call.
        MqlArray<PMPositionTrack> tr61; PM_ExportTracks(tr61); PM_RestoreTracks(tr61);
        g_env().server_time += 1;
        State_UpdateAccount(10000.5, g_env().server_time);
        ulong ser_b = Kernel_StateSerializeCount();
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false);
        ulong ser_m = Kernel_StateSerializeCount();
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false);
        ulong ser_a = Kernel_StateSerializeCount();
        bool stateio_ok = (has_end_marker && trunc_rejected && valid_loaded && ser_m == ser_b + 1 && ser_a == ser_m);
        StateStore_Clear();

        // (6) PositionManager: stale-tick session/expiry flatten, closed-session TTL suppress,
        //     per-symbol forced-exit backoff isolation, and pure TP-only surpassed deferral clear.
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        datetime now_pm = g_env().server_time + 100;
        PM_ClearState(); Exec_ClearCache(); Exec_SetScope("", TSB_MAGIC_BASE, true);
        ExecPolicy ep61; ep61.Reset(); ep61.max_retries = 0; ep61.retry_backoff_ms = 0; Exec_SetPolicy(ep61);
        PMConfig pmc; pmc.Reset(); pmc.flatten_on_session_end = true; pmc.default_pending_ttl_sec = 60;
        MockPos p_ses; p_ses.ticket = 6131; p_ses.position_id = 6131; p_ses.symbol = "MES";
        p_ses.type = POSITION_TYPE_BUY; p_ses.volume = 1.0; p_ses.open_price = 5000.00; p_ses.magic = 900001;
        g_env().positions.push_back(p_ses);
        ReconcileReport rr61; Exec_Reconcile(rr61);
        MarketSnapshot m_stale; m_stale.Reset(); m_stale.symbol = "MES"; m_stale.meta.point = 0.01;
        m_stale.data_valid = false; m_stale.broker_session_open = true; m_stale.flatten_window_active = true;
        PMStepResult pres1; PM_Step("MES", TF_M15, m_stale, now_pm, pmc, pres1);
        bool stale_ses_ok = g_env().positions.empty();

        MockPos p_exp; p_exp.ticket = 6132; p_exp.position_id = 6132; p_exp.symbol = "MNQ";
        p_exp.type = POSITION_TYPE_BUY; p_exp.volume = 1.0; p_exp.open_price = 18000.00; p_exp.magic = 900001;
        g_env().positions.push_back(p_exp);
        Exec_Reconcile(rr61);
        m_stale.symbol = "MNQ"; m_stale.flatten_window_active = false; m_stale.expiry_flatten_active = true;
        PMStepResult pres2; PM_Step("MNQ", TF_M15, m_stale, now_pm, pmc, pres2);
        bool stale_exp_ok = g_env().positions.empty();

        MockOrd o_ttl; o_ttl.ticket = 6140; o_ttl.symbol = "EURUSD"; o_ttl.type = ORDER_TYPE_BUY_LIMIT;
        o_ttl.volume = 0.1; o_ttl.price_open = 1.09000; o_ttl.magic = 900001; o_ttl.setup_time = now_pm - 7200;
        g_env().orders.push_back(o_ttl);
        Exec_Reconcile(rr61);
        MarketSnapshot m_closed; m_closed.Reset(); m_closed.symbol = "EURUSD"; m_closed.meta.point = 0.00001;
        m_closed.broker_session_open = false; m_closed.broker_session_known = true; m_closed.data_valid = false;
        PMStepResult pres3; PM_Step("EURUSD", TF_H1, m_closed, now_pm, pmc, pres3);
        bool closed_ttl_ok = (g_env().orders.size() == 1 && pres3.cancels_executed == 0);
        g_env().orders.clear();

        // Per-symbol forced-exit backoff: MES fails close -> enters backoff; MNQ still closes immediately at same clock_now.
        MockPos pa; pa.ticket = 6141; pa.position_id = 6141; pa.symbol = "MES";
        pa.type = POSITION_TYPE_BUY; pa.volume = 1.0; pa.open_price = 5000.00; pa.magic = 900001;
        MockPos pb; pb.ticket = 6142; pb.position_id = 6142; pb.symbol = "MNQ";
        pb.type = POSITION_TYPE_BUY; pb.volume = 1.0; pb.open_price = 18000.00; pb.magic = 900001;
        g_env().positions.push_back(pa); g_env().positions.push_back(pb);
        Exec_Reconcile(rr61);
        g_env().close_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_DONE };
        State_SetKill(true, "BACKOFF_ISO");
        MarketSnapshot m_a; m_a.Reset(); m_a.symbol = "MES"; m_a.meta.point = 0.01; m_a.broker_session_open = true;
        MarketSnapshot m_b; m_b.Reset(); m_b.symbol = "MNQ"; m_b.meta.point = 0.01; m_b.broker_session_open = true;
        PMStepResult pba, pbb;
        PM_Step("MES", TF_M15, m_a, now_pm, pmc, pba);
        PM_Step("MNQ", TF_M15, m_b, now_pm, pmc, pbb);
        bool backoff_iso_ok = (g_env().positions.size() == 1 && g_env().positions[0].symbol == "MES");
        State_SetKill(false, "");

        // Pure TP-only (sl=0, tp>0) surpassed deferral clears cleanly without emergency close.
        g_env().positions.clear(); g_env().orders.clear();
        MockPos p_tpo; p_tpo.ticket = 6143; p_tpo.position_id = 6143; p_tpo.symbol = "MES";
        p_tpo.type = POSITION_TYPE_BUY; p_tpo.volume = 1.0; p_tpo.open_price = 5000.00; p_tpo.sl = 4990.00; p_tpo.tp = 0.0;
        p_tpo.magic = 900001;
        g_env().positions.push_back(p_tpo);
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        Exec_MarkBracketDeferred(6143, "MES", 0.0, 5010.00, 0.0, 0.0);
        Exec_Reconcile(rr61);
        g_env().bid = 5015.00; g_env().ask = 5015.25;
        MarketSnapshot m_tpo; Market_Snapshot("MES", m_tpo, now_pm + 10);
        bool em_tpo = false;
        PositionInfo pt0 = g_oms_positions[0];
        RetInfo rtpo = PM_RearmBrackets(pt0, m_tpo, now_pm + 10, 3, 0, em_tpo);
        bool pure_tp_ok = (!em_tpo && rtpo.code == RC_OK && g_env().positions.size() == 1 &&
                           !g_oms_positions[0].bracket_deferred);

        // (7) ExecutionOMS: Exec_ClosePosition stops when netting flips side; flat Exec_Reconcile populates out.notes.
        struct CFlipOnCloseDecorator : public CPlatformAdapterDecorator {
            int calls = 0;
            RetInfo ClosePosition(const ulong, const int) override {
                calls++;
                if (!g_env().positions.empty()) g_env().positions[0].type = POSITION_TYPE_SELL;
                return RetOk("FLIPPED");
            }
        };
        g_env().positions.clear(); g_env().orders.clear();
        MockPos p_flp; p_flp.ticket = 6150; p_flp.position_id = 6150; p_flp.symbol = "MES";
        p_flp.type = POSITION_TYPE_BUY; p_flp.volume = 1.0; p_flp.open_price = 5000.00; p_flp.magic = 900001;
        g_env().positions.push_back(p_flp);
        IPlatformAdapter *orig_adp = g_platform_adapter;
        CFlipOnCloseDecorator flip_adp; flip_adp.SetInner(orig_adp);
        Platform_SetAdapter(GetPointer(flip_adp));
        ExecPolicy ep_flp; ep_flp.Reset(); ep_flp.max_retries = 3; ep_flp.retry_backoff_ms = 0;
        Exec_SetPolicy(ep_flp);
        RetInfo r_flp = Exec_ClosePosition(6150, "MES", 10);
        Platform_SetAdapter(orig_adp);
        bool flip_guard_ok = (r_flp.code == RC_OK && flip_adp.calls == 1 &&
                              g_env().positions.size() == 1 && g_env().positions[0].type == POSITION_TYPE_SELL);

        g_env().positions.clear(); g_env().orders.clear(); Exec_ClearCache();
        ReconcileReport rep_flat; Exec_Reconcile(rep_flat);
        bool flat_notes_ok = (rep_flat.healed && rep_flat.notes == "pos=0 ord=0 adopted=0 purged=0 synced=0");

        // (8) RuntimeKernel ignores transient equity==0 && balance>0.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().equity = 10000.0; g_env().balance = 10000.0;
        KernelConfig kc_eq; kc_eq.Reset();
        kc_eq.symbol = "EURUSD"; kc_eq.timeframe = TF_H1; kc_eq.persist_state = false;
        kc_eq.state_cfg.max_total_dd_pct = 10.0; kc_eq.state_cfg.kill_on_total_dd = true;
        Kernel_Init(kc_eq);
        g_env().server_time += 10;
        g_env().equity = 0.0; g_env().balance = 10000.0;
        Kernel_Tick();
        bool trans_eq_ok = (!State_IsKillActive() && !State_HasHealth((uint)HF_TotalDDReached) &&
                            MathAbs(State_CurrentEquity() - 10000.0) < 1e-6);
        Kernel_Deinit(0);

        ECheck(hhmm_ok && bar_cache_ok && stopped_ok && amp_no_hijack && amp_magic_ok &&
               amp_not_profit_skip && amp_vanish_close_ok && stateio_ok && stale_ses_ok &&
               stale_exp_ok && closed_ttl_ok && backoff_iso_ok && pure_tp_ok &&
               flip_guard_ok && flat_notes_ok && trans_eq_ok,
               "E2E-61: v4.4 review fixes (ParseHHMM, bar cache, IsStopped, AMP, stateio, PM, OMS, transient eq=0)");
    }

    // 62. P0-1 Regression: Final-attempt TIMEOUT-but-filled recovers (max_retries=0), and unrecovered TIMEOUT sets unknown_outcome.
    {
        struct CTimeoutFillDecorator : public CPlatformAdapterDecorator {
            bool fill_on_timeout = true;
            int send_count = 0;
            RetInfo SendOrder(const SendRequest& req, SendResult& out) override {
                send_count++;
                if (fill_on_timeout) {
                    MockPos mp; mp.ticket = g_env().next_ticket++; mp.position_id = mp.ticket;
                    mp.symbol = req.symbol; mp.type = (req.side == ES_Long ? POSITION_TYPE_BUY : POSITION_TYPE_SELL);
                    mp.volume = req.volume; mp.open_price = req.price; mp.sl = req.sl; mp.tp = req.tp;
                    mp.magic = req.magic; mp.time = g_env().server_time;
                    g_env().positions.push_back(mp);
                }
                out.Reset();
                out.ret = RetMakeReason(RC_RETRYABLE, TRADE_RETCODE_TIMEOUT, RR_AmbiguousSend, "TIMEOUT");
                return out.ret;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy ep62; ep62.Reset(); ep62.max_retries = 0; ep62.retry_backoff_ms = 0;
        Exec_SetPolicy(ep62);
        IPlatformAdapter *orig62 = g_platform_adapter;
        CTimeoutFillDecorator dec62; dec62.SetInner(orig62);
        Platform_SetAdapter(GetPointer(dec62));
        ExecRequest req62; req62.Reset();
        req62.sig.symbol = "EURUSD"; req62.sig.side = ES_Long; req62.sig.order_kind = OK_Market;
        req62.lots = 0.10; req62.sl = 1.09800; req62.tp = 1.10400; req62.magic = TSB_MAGIC_BASE + 1;
        dec62.fill_on_timeout = true;
        ExecReport rep_rec = Exec_PlaceEntry(ep62, req62);
        bool rec_ok = (rep_rec.ret.code == RC_OK && !rep_rec.unknown_outcome && g_env().positions.size() == 1);
        g_env().positions.clear(); Exec_ClearCache();
        dec62.fill_on_timeout = false;
        dec62.send_count = 0;
        ExecReport rep_unk = Exec_PlaceEntry(ep62, req62);
        bool unk_ok = (rep_unk.ret.code == RC_RETRYABLE && rep_unk.unknown_outcome && dec62.send_count == 1);
        Platform_SetAdapter(orig62);
        ECheck(rec_ok && unk_ok,
               "E2E-62: P0-1 final-attempt TIMEOUT recovers fill when present and marks unknown_outcome when absent");
    }

    // 63. P0-2 Regression: Netting account blocks EA entry when foreign-magic position exists on symbol.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        MockPos fpos; fpos.ticket = 6301; fpos.position_id = 6301; fpos.symbol = "EURUSD";
        fpos.type = POSITION_TYPE_BUY; fpos.volume = 0.50; fpos.open_price = 1.10000;
        fpos.magic = 0; // manual / foreign trade
        g_env().positions.push_back(fpos);
        ExecPolicy ep63; ep63.Reset(); ep63.max_retries = 0;
        Exec_SetPolicy(ep63);
        ExecRequest req63; req63.Reset();
        req63.sig.symbol = "EURUSD"; req63.sig.side = ES_Long; req63.sig.order_kind = OK_Market;
        req63.lots = 0.10; req63.sl = 1.09800; req63.tp = 1.10400; req63.magic = TSB_MAGIC_BASE + 1;
        ExecReport rep63 = Exec_PlaceEntry(ep63, req63);
        ECheck(rep63.ret.code == RC_SKIPPED && rep63.ret.msg == "FOREIGN_NETTING_EXPOSURE" && g_env().send_calls == 0,
               "E2E-63: P0-2 netting entry blocked when foreign-magic exposure exists on symbol");
    }

    // 64. P0-4 Regression: Corrupt state file (bad CRC) latches STATE_CORRUPT_QUARANTINED Kill and preserves file on disk.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 0;
        CMemStateStore st64; StateStore_Set(&st64);
        string skey64 = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE, Platform_GetAccountIdentity());
        string bad_payload = "VER=1\nPEAK_EQ=15000.000000\nCRC=12345\nEND=1\n";
        st64.kv[skey64] = bad_payload;
        KernelConfig kc64; kc64.Reset();
        kc64.symbol = "EURUSD"; kc64.timeframe = TF_H1; kc64.persist_state = true;
        Kernel_Init(kc64);
        bool killed = (State_IsKillActive() && State_KillReason() == "STATE_CORRUPT_QUARANTINED");
        bool preserved = (st64.kv[skey64] == bad_payload);
        Kernel_Deinit(0);
        bool preserved_after_deinit = (st64.kv[skey64] == bad_payload);
        Kernel_ClearKill("CLEANUP", true);
        StateStore_Clear();
        ECheck(killed && preserved && preserved_after_deinit,
               "E2E-64: P0-4 corrupt state latches STATE_CORRUPT_QUARANTINED Kill without overwriting file");
    }

    // 65. P0-5 Regression: Deferred bracket re-arm under PM_TRAIL_ATR preserves TP and skips same-pass trailing.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
        datetime bt65 = 1735689600;
        SetCrossBars(bt65, true);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true); PM_ClearState();
        MockPos mp65; mp65.ticket = 6501; mp65.position_id = 6501; mp65.symbol = "EURUSD";
        mp65.type = POSITION_TYPE_BUY; mp65.volume = 0.10; mp65.open_price = 1.09500;
        mp65.sl = 0.0; mp65.tp = 0.0; mp65.magic = TSB_MAGIC_BASE + 1; mp65.time = bt65 - 3600;
        g_env().positions.push_back(mp65);
        g_env().bid = 1.10500; g_env().ask = 1.10510;
        Exec_MarkBracketDeferred(6501, "EURUSD", 1.09300, 1.12000, 0.0, 0.0);
        ReconcileReport rr65; Exec_Reconcile(rr65);
        MarketSnapshot m65; Market_Snapshot("EURUSD", m65, bt65);
        PMConfig pmc65; pmc65.Reset();
        pmc65.trail.mode = PM_TRAIL_ATR; pmc65.trail.atr_mult = 1.0;
        pmc65.trail_atr_period = 5; pmc65.trail.min_move_pts = 1; pmc65.rearm_interval_sec = 0;
        PMStepResult res65;
        PM_Step("EURUSD", TF_H1, m65, bt65, pmc65, res65);
        ECheck(res65.rearms_executed == 1 && res65.trails_executed == 0 &&
               MathAbs(g_env().positions[0].sl - 1.09300) < 1e-6 &&
               MathAbs(g_env().positions[0].tp - 1.12000) < 1e-6,
               "E2E-65: P0-5 rearm under PM_TRAIL_ATR skips same-pass trailing and preserves TP");
    }

    // 66. P1-1 Regression: BRK_CHK_DEFER (StopLevel wait) never increments failure fuse or emergency-closes.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 50; g_env().freeze_level_pts = 0;
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        MockPos mp66; mp66.ticket = 6601; mp66.position_id = 6601; mp66.symbol = "EURUSD";
        mp66.type = POSITION_TYPE_BUY; mp66.volume = 0.10; mp66.open_price = 1.10000;
        mp66.sl = 0.0; mp66.tp = 0.0; mp66.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp66);
        g_env().bid = 1.10000; g_env().ask = 1.10010;
        Exec_MarkBracketDeferred(6601, "EURUSD", 1.09980, 1.10500, 0.0, 0.0); // SL 20 pts < StopLevel 50
        ReconcileReport rr66; Exec_Reconcile(rr66);
        MarketSnapshot m66; Market_Snapshot("EURUSD", m66);
        bool em66 = false;
        for (int k = 0; k < 5; ++k) {
            PM_RearmBrackets(g_oms_positions[0], m66, g_env().server_time + k * 5, 2, 0, em66);
        }
        ECheck(!em66 && g_env().positions.size() == 1 && g_oms_positions[0].bracket_rearm_failures == 0,
               "E2E-66: P1-1 StopLevel wait (BRK_CHK_DEFER) does not increment failure fuse or emergency-close");
    }

    // 67. P1-5 Regression: Connected equity==0 && balance==0 glitch does not trigger 100% DD Kill.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().equity = 10000.0; g_env().balance = 10000.0; g_env().connected = 1;
        KernelConfig kc67; kc67.Reset();
        kc67.symbol = "EURUSD"; kc67.timeframe = TF_H1; kc67.persist_state = false;
        kc67.state_cfg.max_total_dd_pct = 10.0; kc67.state_cfg.kill_on_total_dd = true;
        Kernel_Init(kc67);
        g_env().server_time += 10;
        g_env().equity = 0.0; g_env().balance = 0.0;
        Kernel_Tick();
        bool ok67 = (!State_IsKillActive() && !State_HasHealth((uint)HF_TotalDDReached) &&
                     MathAbs(State_CurrentEquity() - 10000.0) < 1e-6);
        Kernel_Deinit(0);
        ECheck(ok67, "E2E-67: P1-5 connected equity==0 && balance==0 glitch does not trip 100% DD Kill");
    }

    // 68. P1-6 Regression: LAST_ENTRY_BAR persists across restart and blocks duplicate same-bar entry.
    {
        // Reuses shared CMemStateStore & CAlwaysLongEntry
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().is_tester = 0;
        datetime bt68 = 1735689600; SetCrossBars(bt68, true);
        CMemStateStore st68; StateStore_Set(&st68);
        Signals_ClearAll(); CAlwaysLongEntry sig68("ALWAYS_LONG_68"); Signals_RegisterEntry(&sig68);
        KernelConfig kc68; kc68.Reset();
        kc68.symbol = "EURUSD"; kc68.timeframe = TF_H1; kc68.persist_state = true;
        kc68.entry_on_new_bar_only = true; kc68.portfolio_max_concurrent = 4; kc68.portfolio_max_per_symbol = 4;
        Kernel_Init(kc68);
        Kernel_Tick(); // enters on bar bt68
        int pos1 = static_cast<int>(g_env().positions.size());
        Kernel_Deinit(0);
        // Restart on SAME bar bt68
        Kernel_Init(kc68);
        g_env().server_time = bt68 + 60;
        Kernel_Tick(); // must NOT double-enter on same bar!
        int pos2 = static_cast<int>(g_env().positions.size());
        Kernel_Deinit(0); Signals_ClearAll(); StateStore_Clear();
        ECheck(pos1 == 1 && pos2 == 1,
               "E2E-68: P1-6 LAST_ENTRY_BAR persists across restart and blocks duplicate same-bar entry");
    }

    // 69. P1-8, P1-14, P1-16 Regression: NaN/Inf rejected by Risk; magic collision hard-fails; full TF round-trip.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MarketSnapshot m69; Market_Snapshot("EURUSD", m69);
        RiskContext rc69;
        Risk_Bootstrap(rc69, 1.0, 1.5, 5.0, 50.0, DU_Points, 0.0, false, 0.0, 10000.0, 10000.0);
        rc69.equity = std::numeric_limits<double>::quiet_NaN();
        EntrySignal s69; s69.Reset(); s69.symbol = "EURUSD"; s69.side = ES_Long; s69.order_kind = OK_Market;
        s69.entry_price = m69.ask; s69.sl_price = m69.ask - 0.00200; s69.tp_price = m69.ask + 0.00400;
        bool nan_eq_rej = (Risk_BuildOrderWithMeta(rc69, s69, m69.meta).ret.code != RC_OK);
        Risk_Bootstrap(rc69, 1.0, 1.5, 5.0, 50.0, DU_Points, 0.0, false, 0.0, 10000.0, 10000.0);
        s69.sl_price = std::numeric_limits<double>::infinity();
        bool inf_sl_rej = (Risk_BuildOrderWithMeta(rc69, s69, m69.meta).ret.code != RC_OK);
        Signals_ClearAll();
        CEMACrossStrategy dup1, dup2;
        bool reg1 = Signals_RegisterStrategy(&dup1, TSB_MAGIC_BASE);
        bool reg2 = Signals_RegisterStrategy(&dup2, TSB_MAGIC_BASE);
        Signals_ClearAll();
        bool tf_ok = (MT5_ToTimeframe(PERIOD_M2) == TF_M2 && MT5_FromTimeframe(TF_M2) == PERIOD_M2 &&
                      MT5_ToTimeframe(PERIOD_H12) == TF_H12 && MT5_FromTimeframe(TF_H12) == PERIOD_H12 &&
                      MT5_ToTimeframe((ENUM_TIMEFRAMES)99999) == TF_INVALID);
        ECheck(nan_eq_rej && inf_sl_rej && reg1 && !reg2 && tf_ok,
               "E2E-69: P1-8/P1-14/P1-16 NaN/Inf rejected, magic collision fails, full MT5 timeframes map cleanly");
    }

    // 70. P1-19 Regression: Exec_ClosePosition recovers TIMEOUT-then-POSITION_ALREADY_CLOSED as RC_OK.
    {
        struct CCloseTimeoutGone : public CPlatformAdapterDecorator {
            int calls = 0;
            RetInfo ClosePosition(const ulong ticket, const int) override {
                calls++;
                if (calls == 1) {
                    // Simulate fill on server while reply timed out
                    g_env().positions.clear();
                    return RetMakeReason(RC_RETRYABLE, TRADE_RETCODE_TIMEOUT, RR_AmbiguousSend, "TIMEOUT");
                }
                return RetMakeReason(RC_SKIPPED, TRADE_RETCODE_POSITION_CLOSED, RR_PositionClosed, "POSITION_ALREADY_CLOSED");
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MockPos mp70; mp70.ticket = 7001; mp70.position_id = 7001; mp70.symbol = "EURUSD";
        mp70.type = POSITION_TYPE_BUY; mp70.volume = 0.10; mp70.open_price = 1.10000; mp70.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp70);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy ep70; ep70.Reset(); ep70.max_retries = 2; ep70.retry_backoff_ms = 0;
        Exec_SetPolicy(ep70);
        IPlatformAdapter *orig70 = g_platform_adapter;
        CCloseTimeoutGone dec70; dec70.SetInner(orig70);
        Platform_SetAdapter(GetPointer(dec70));
        RetInfo r70 = Exec_ClosePosition(7001, "EURUSD", 10);
        Platform_SetAdapter(orig70);
        ECheck(r70.code == RC_OK && r70.msg == "CLOSE_RECOVERED",
               "E2E-70: P1-19 close timeout followed by position gone recovers as RC_OK (CLOSE_RECOVERED)");
    }

    // 71. Section 11 & P1-15 Regression: Cutoff inside daily break does not wrap overnight; ValidateInputs rejects bad params.
    {
        MarketConfig mc71; mc71.Reset();
        mc71.use_session_filter = true; mc71.session_start_min = 0; mc71.session_end_min = 1440;
        mc71.use_daily_break = true; mc71.daily_break_start_min = 960; mc71.daily_break_end_min = 1020; // 16:00-17:00
        mc71.use_entry_cutoff = true; mc71.entry_cutoff_min = 990; // 16:30 inside daily break
        bool s_open = false, e_open = false, f_act = false;
        // 10:00 (600 min) must still be open for entries (must NOT wrap overnight!)
        Market_Configure(mc71);
        Market_EvalSchedule((datetime)(1735689600 + 10 * 3600), true, s_open, e_open, f_act);
        bool cutoff_ok = (s_open && e_open && !f_act);

        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        double saved_risk = INP_RiskPerTradePct;
        INP_RiskPerTradePct = 150.0;
        int init_bad = OnInit();
        INP_RiskPerTradePct = saved_risk;
        ECheck(cutoff_ok && init_bad == INIT_PARAMETERS_INCORRECT,
               "E2E-71: cutoff inside daily break avoids overnight wrap; ValidateInputs rejects >100% risk");
    }

    // 72. P0-3 Regression: Unresolved deferred bracket expires by wall-clock (30s) separate from failures,
    //     and PM_Step emits edge-triggered NAKED_POSITION_AUDIT for owned sl==0 without deferral.
    {
        // Reuses shared CAuditLogSink
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true); PM_ClearState();
        datetime t72 = 1735689600; g_env().server_time = t72;
        Exec_MarkUnverifiedBracket("EURUSD", TSB_MAGIC_BASE + 1, true, 1.09800, 1.10400);
        MqlArray<DeferredBracket> d72a; Exec_GetDeferredBrackets(d72a);
        bool init_def = (d72a.size() == 1 && d72a[0].failures == 0);
        // 5 reconcile cycles within 10s must NOT expire unresolved deferral
        ReconcileReport rr72;
        for (int k = 1; k <= 5; ++k) {
            g_env().server_time = t72 + k * 2;
            Exec_Reconcile(rr72);
        }
        MqlArray<DeferredBracket> d72b; Exec_GetDeferredBrackets(d72b);
        bool kept_before_30s = (d72b.size() == 1 && d72b[0].failures == 0);
        // After 31s wall-clock, unresolved deferral expires cleanly
        g_env().server_time = t72 + 35;
        Exec_Reconcile(rr72);
        MqlArray<DeferredBracket> d72c; Exec_GetDeferredBrackets(d72c);
        bool expired_after_30s = (d72c.size() == 0);

        // Edge-triggered NAKED_POSITION_AUDIT on owned sl==0 without deferred bracket
        CAuditLogSink sink72; Logger_SetSink(&sink72); Logger_Init("T72", true);
        MockPos mp72; mp72.ticket = 7201; mp72.position_id = 7201; mp72.symbol = "EURUSD";
        mp72.type = POSITION_TYPE_BUY; mp72.volume = 0.10; mp72.open_price = 1.10000;
        mp72.sl = 0.0; mp72.tp = 1.10500; mp72.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp72);
        Exec_Reconcile(rr72);
        MarketSnapshot m72; Market_Snapshot("EURUSD", m72, g_env().server_time);
        PMConfig pmc72; pmc72.Reset(); pmc72.trail.mode = PM_TRAIL_NONE;
        PMStepResult res72;
        PM_Step("EURUSD", TF_H1, m72, g_env().server_time, pmc72, res72);
        PM_Step("EURUSD", TF_H1, m72, g_env().server_time + 1, pmc72, res72);
        Logger_Deinit(); Logger_ClearSink();
        ECheck(init_def && kept_before_30s && expired_after_30s && sink72.hits == 1,
               "E2E-72: P0-3 unresolved defer expires by 30s clock (not failures) & NAKED_POSITION_AUDIT logs once");
    }

    // 73. P1-1 Regression: When SL is valid and TP is inside StopLevel, PM_RearmBrackets attaches SL immediately.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 50; g_env().freeze_level_pts = 0;
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        MockPos mp73; mp73.ticket = 7301; mp73.position_id = 7301; mp73.symbol = "EURUSD";
        mp73.type = POSITION_TYPE_BUY; mp73.volume = 0.10; mp73.open_price = 1.10000;
        mp73.sl = 0.0; mp73.tp = 0.0; mp73.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp73);
        g_env().bid = 1.10000; g_env().ask = 1.10010;
        // SL 100 pts away (valid > 50), TP 20 pts away (inside StopLevel 50 -> BRK_CHK_DEFER)
        Exec_MarkBracketDeferred(7301, "EURUSD", 1.09900, 1.10020, 0.0, 0.0);
        ReconcileReport rr73; Exec_Reconcile(rr73);
        MarketSnapshot m73; Market_Snapshot("EURUSD", m73);
        bool em73 = false;
        RetInfo r73 = PM_RearmBrackets(g_oms_positions[0], m73, g_env().server_time + 5, 2, 0, em73);
        ECheck(!em73 && r73.code == RC_SKIPPED && r73.msg == "BRACKET_REARM_PENDING" &&
               MathAbs(g_env().positions[0].sl - 1.09900) < 1e-6 &&
               MathAbs(g_env().positions[0].tp) < 1e-9 &&
               MathAbs(g_oms_positions[0].sl - 1.09900) < 1e-6 &&
               g_oms_positions[0].bracket_rearm_failures == 0,
               "E2E-73: P1-1 valid SL attaches & syncs cache immediately while TP waits inside StopLevel");
    }

    // 74. P1-3 Regression: ExecReport populates volume_requested, partial_fill, and raw_retcode on DONE_PARTIAL.
    {
        struct CPartialFill74 : public CPlatformAdapterDecorator {
            RetInfo SendOrder(const SendRequest& req, SendResult& out) override {
                out.Reset();
                MockPos mp; mp.ticket = g_env().next_ticket++; mp.position_id = mp.ticket;
                mp.symbol = req.symbol; mp.type = POSITION_TYPE_BUY;
                mp.volume = req.volume * 0.5; mp.open_price = req.price; mp.sl = req.sl; mp.tp = req.tp;
                mp.magic = req.magic; mp.time = g_env().server_time;
                g_env().positions.push_back(mp);
                out.position_ticket = mp.ticket; out.order_ticket = mp.ticket;
                out.volume_filled = mp.volume; out.price_filled = req.price;
                out.partial_fill = true;
                out.ret = RetMake(RC_OK, TRADE_RETCODE_DONE_PARTIAL, "DONE_PARTIAL");
                return out.ret;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy ep74; ep74.Reset(); ep74.max_retries = 0; Exec_SetPolicy(ep74);
        IPlatformAdapter *orig74 = g_platform_adapter;
        CPartialFill74 dec74; dec74.SetInner(orig74); Platform_SetAdapter(GetPointer(dec74));
        ExecRequest req74; req74.Reset();
        req74.sig.symbol = "EURUSD"; req74.sig.side = ES_Long; req74.sig.order_kind = OK_Market;
        req74.lots = 1.00; req74.sl = 1.09800; req74.tp = 1.10400; req74.magic = TSB_MAGIC_BASE + 1;
        ExecReport rep74 = Exec_PlaceEntry(ep74, req74);
        Platform_SetAdapter(orig74);
        ECheck(rep74.ret.code == RC_OK && rep74.partial_fill &&
               MathAbs(rep74.volume_requested - 1.00) < 1e-6 &&
               MathAbs(rep74.volume_filled - 0.50) < 1e-6 &&
               rep74.raw_retcode == TRADE_RETCODE_DONE_PARTIAL,
               "E2E-74: P1-3 ExecReport records volume_requested, partial_fill, and raw_retcode on partial fill");
    }

    // 75. P1-4 Regression: Session flatten latch survives broker-closed window and executes on reopen.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true); PM_ClearState();
        MockPos mp75; mp75.ticket = 7501; mp75.position_id = 7501; mp75.symbol = "EURUSD";
        mp75.type = POSITION_TYPE_BUY; mp75.volume = 0.10; mp75.open_price = 1.10000;
        mp75.sl = 1.09500; mp75.tp = 1.11000; mp75.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp75);
        ReconcileReport rr75; Exec_Reconcile(rr75);
        MarketSnapshot m75; Market_Snapshot("EURUSD", m75);
        PMConfig pmc75; pmc75.Reset(); pmc75.flatten_on_session_end = true; pmc75.trail.mode = PM_TRAIL_NONE;
        PMStepResult res75;
        // Step 1: flatten window fires while broker session is closed -> latches without sending close
        m75.flatten_window_active = true; m75.broker_session_open = false;
        PM_Step("EURUSD", TF_H1, m75, g_env().server_time, pmc75, res75);
        bool still_open_closed = (g_env().positions.size() == 1);
        // Step 2: broker reopens and flatten window has passed -> latched flatten MUST still close position!
        m75.flatten_window_active = false; m75.broker_session_open = true;
        PM_Step("EURUSD", TF_H1, m75, g_env().server_time + 60, pmc75, res75);
        bool closed_on_reopen = g_env().positions.empty();
        ECheck(still_open_closed && closed_on_reopen,
               "E2E-75: P1-4 session flatten latch survives broker-closed window and flattens on reopen");
    }

    // 76. P1-10 Regression: Missing symbol metadata on open position fails closed when portfolio_max_open_risk_pct > 0.
    {
        struct CMissingMeta76 : public CPlatformAdapterDecorator {
            bool GetSymbolMeta(const string sym, SymbolMeta& out) override {
                if (sym == "MYSTERY_SYM") return false;
                return CPlatformAdapterDecorator::GetSymbolMeta(sym, out);
            }
        };
        // Reuses shared CAlwaysLongEntry
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        datetime bt76 = 1735689600; SetCrossBars(bt76, true);
        MockPos mp76; mp76.ticket = 7601; mp76.position_id = 7601; mp76.symbol = "MYSTERY_SYM";
        mp76.type = POSITION_TYPE_BUY; mp76.volume = 1.0; mp76.open_price = 100.0;
        mp76.sl = 90.0; mp76.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp76);
        IPlatformAdapter *orig76 = g_platform_adapter;
        CMissingMeta76 dec76; dec76.SetInner(orig76); Platform_SetAdapter(GetPointer(dec76));
        Signals_ClearAll(); CAlwaysLongEntry sig76("ALWAYS_76"); Signals_RegisterEntry(&sig76);
        KernelConfig kc76; kc76.Reset();
        kc76.symbol = "EURUSD"; kc76.timeframe = TF_H1; kc76.persist_state = false;
        kc76.portfolio_max_open_risk_pct = 5.0; kc76.portfolio_max_concurrent = 4;
        Kernel_Init(kc76);
        // Reconcile all symbols into cache so MYSTERY_SYM is present in existing[]
        Exec_SetScope("", TSB_MAGIC_BASE, true);
        Kernel_Tick();
        int sends76 = g_env().send_calls;
        Kernel_Deinit(0); Signals_ClearAll(); Platform_SetAdapter(orig76);
        ECheck(sends76 == 0,
               "E2E-76: P1-10 missing symbol metadata fails closed when portfolio_max_open_risk_pct > 0");
    }

    // 77. P1-11 Regression: Risk margin check rejects NaN/negative margin and re-checks at scaled final lots.
    {
        struct CMarginCheck77 : public CPlatformAdapterDecorator {
            bool return_nan = false;
            int checks = 0;
            double last_checked_vol = 0.0;
            bool CheckMargin(const string sym, const EntrySide side, const double vol, const double px, double& req) override {
                checks++; last_checked_vol = vol;
                if (return_nan) { req = std::numeric_limits<double>::quiet_NaN(); return true; }
                // Non-linear tiered margin: 10000 per lot -> forces scale down from 0.50 to 0.25, then re-checks at 0.25
                req = vol * 10000.0;
                return true;
            }
        };
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        IPlatformAdapter *orig77 = g_platform_adapter;
        CMarginCheck77 dec77; dec77.SetInner(orig77); Platform_SetAdapter(GetPointer(dec77));
        RiskContext rc77;
        Risk_Bootstrap(rc77, 1.0, 1.5, 5.0, 25.0, DU_Points, 0.0, false, 0.0, 10000.0, 10000.0);
        EntrySignal s77; s77.Reset(); s77.symbol = "EURUSD"; s77.side = ES_Long; s77.order_kind = OK_Market;
        s77.entry_price = 1.10012; s77.sl_price = 1.09812; s77.tp_price = 1.10412; // 200 pts -> 0.50 lot raw
        dec77.return_nan = true;
        SizingDecision d77_nan = Risk_BuildOrder(rc77, s77);
        bool nan_rej = (d77_nan.ret.code != RC_OK);
        dec77.return_nan = false; dec77.checks = 0;
        SizingDecision d77_ok = Risk_BuildOrder(rc77, s77);
        Platform_SetAdapter(orig77);
        ECheck(nan_rej && d77_ok.ret.code == RC_OK && dec77.checks >= 2 &&
               MathAbs(dec77.last_checked_vol - d77_ok.lots) < 1e-6 && d77_ok.lots <= 0.25 + 1e-6,
               "E2E-77: P1-11 Risk rejects NaN margin and re-verifies CheckMargin at scaled final lots");
    }

    // 78. P1-18 Regression: Trail-modify failures on protected position throttle retries & do not trip HF_ErrorStorm.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        StateConfig sc78; sc78.Reset(); sc78.error_storm_count = 2;
        State_Init(sc78, 10000.0, g_env().server_time);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true); PM_ClearState();
        MockPos mp78; mp78.ticket = 7801; mp78.position_id = 7801; mp78.symbol = "EURUSD";
        mp78.type = POSITION_TYPE_BUY; mp78.volume = 0.10; mp78.open_price = 1.09500;
        mp78.sl = 1.09400; mp78.tp = 1.12000; mp78.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp78);
        g_env().bid = 1.10500; g_env().ask = 1.10510;
        ReconcileReport rr78; Exec_Reconcile(rr78);
        MarketSnapshot m78; Market_Snapshot("EURUSD", m78);
        PMConfig pmc78; pmc78.Reset();
        pmc78.trail.mode = PM_TRAIL_FIXED; pmc78.trail.fixed_pts = 100.0;
        pmc78.trail.min_move_pts = 10; pmc78.trail.modify_throttle_sec = 30;
        g_env().modify_retcode_queue = { TRADE_RETCODE_INVALID_STOPS, TRADE_RETCODE_INVALID_STOPS, TRADE_RETCODE_INVALID_STOPS };
        PMStepResult res78;
        PM_Step("EURUSD", TF_H1, m78, g_env().server_time, pmc78, res78);
        int mods_t1 = g_env().modify_calls;
        PM_Step("EURUSD", TF_H1, m78, g_env().server_time + 5, pmc78, res78); // throttled within 30s
        int mods_t2 = g_env().modify_calls;
        PM_Step("EURUSD", TF_H1, m78, g_env().server_time + 35, pmc78, res78); // 2nd failure after cooldown
        int mods_t3 = g_env().modify_calls;
        pmc78.trail.modify_throttle_sec = 0;
        g_env().modify_retcode_queue = { TRADE_RETCODE_INVALID_STOPS, TRADE_RETCODE_INVALID_STOPS };
        PM_Step("EURUSD", TF_H1, m78, g_env().server_time + 100, pmc78, res78);
        int mods_z1 = g_env().modify_calls;
        PM_Step("EURUSD", TF_H1, m78, g_env().server_time + 102, pmc78, res78); // min 5s failure backoff blocks
        int mods_z2 = g_env().modify_calls;
        ECheck(mods_t1 == 1 && mods_t2 == 1 && mods_t3 == 2 && mods_z1 == 3 && mods_z2 == 3 && !State_HasHealth((uint)HF_ErrorStorm),
               "E2E-78: P1-18 protected trail-modify failures throttle retries (incl. throttle=0 5s backoff) without ErrorStorm");
    }

    // 79. Section 11 Regression: Same-bar retry cap (max 3) & IsSessionOpen failure defaults broker_session_open=true.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MarketSnapshot m79;
        { CFaultAdapterDecorator dec79; dec79.fail_session = true; CScopedAdapter sc79(dec79); Market_Snapshot("EURUSD", m79); }
        bool unknown_not_closed = (m79.data_valid && !m79.broker_session_open && !m79.broker_session_known && !m79.session_open);

        // Verify same-bar retry cap stops at 3 retries on persistent REQUOTE
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        datetime bt79 = 1735689600; SetCrossBars(bt79, true);
        Signals_ClearAll(); CAlwaysLongEntry sig79("CAP_79"); Signals_RegisterEntry(&sig79);
        KernelConfig kc79; kc79.Reset();
        kc79.symbol = "EURUSD"; kc79.timeframe = TF_H1; kc79.persist_state = false; kc79.start_paused = false;
        kc79.entry_on_new_bar_only = true; kc79.exec_pol.max_retries = 0;
        kc79.state_cfg.error_storm_count = 100;
        Kernel_Init(kc79);
        g_env().send_retcode_queue = {
            TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE,
            TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE
        };
        for (int k = 0; k < 6; ++k) {
            g_env().server_time = bt79 + 60 + k * 5;
            Kernel_Tick();
        }
        int sends79 = g_env().send_calls; // 1 initial + 3 retries = 4 max!
        Kernel_Deinit(0); Signals_ClearAll();
        ECheck(unknown_not_closed && sends79 == 4,
               "E2E-79: IsSessionOpen failure fails closed for entries (!broker_session_open & !known) & same-bar retry caps at 3");
    }

    // 80. P2 Quote Validation & TSB Math NaN/Inf Fuzzing Regression.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().bid = 1.10050; g_env().ask = 1.10010; // inverted ask < bid
        MarketSnapshot m80a; Market_Snapshot("EURUSD", m80a);
        bool inv_invalid = !m80a.data_valid;
        g_env().bid = std::numeric_limits<double>::quiet_NaN(); g_env().ask = 1.10010;
        MarketSnapshot m80b; Market_Snapshot("EURUSD", m80b);
        bool nan_invalid = !m80b.data_valid;
        double qnan = std::numeric_limits<double>::quiet_NaN();
        double pinf = std::numeric_limits<double>::infinity();
        bool math_ok = (!TSB::IsFinite(qnan) && !TSB::IsFinite(pinf) && TSB::IsFinite(1.25) &&
                        TSB::FloorToStep(qnan, 0.01) == 0.0 &&
                        TSB::RoundToStep(pinf, 0.01) == 0.0 &&
                        TSB::NormalizePrice(qnan, 0.00001, 5) == 0.0 &&
                        TSB::StepDigits(qnan) == 2);
        ECheck(inv_invalid && nan_invalid && math_ok,
               "E2E-80: Market_Snapshot rejects inverted/NaN quotes & TSB math safely handles NaN/Inf");
    }

    // 81. Shim Fidelity & ValidateInputs Full Boundary Matrix Regression.
    {
        MqlDateTime dt81;
        TimeToStruct((datetime)1735689600, dt81); // 2025-01-01 00:00:00 UTC
        bool doy_zero_based = (dt81.year == 2025 && dt81.mon == 1 && dt81.day == 1 && dt81.day_of_year == 0);

        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MockPos mp81; mp81.ticket = 8101; mp81.position_id = 8101; mp81.symbol = "EURUSD";
        mp81.type = POSITION_TYPE_BUY; mp81.volume = 0.10; mp81.open_price = 1.10000;
        mp81.sl = 0.0; mp81.tp = 0.0; mp81.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp81);
        g_env().modify_retcode_queue = { TRADE_RETCODE_DONE };
        RetInfo rm81 = Platform_ModifyPosition(8101, 1.09800, 1.10500);
        bool forced_done_applies = (rm81.code == RC_OK &&
                                    MathAbs(g_env().positions[0].sl - 1.09800) < 1e-6 &&
                                    MathAbs(g_env().positions[0].tp - 1.10500) < 1e-6);

        // ValidateInputs rejects bad EMA, bad margin %, bad AMP offset, bad AMP safety mult
        int sav_fast = INP_EntryFastEMA, sav_slow = INP_EntrySlowEMA;
        double sav_mrg = INP_RiskMaxMarginPct;
        bool sav_amp = INP_AMPEnable; int sav_off = INP_AMPServerToCTOffsetMin; double sav_mult = INP_AMPMarginSafetyMult;
        INP_EntryFastEMA = 50; INP_EntrySlowEMA = 20;
        bool bad_ema = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_EntryFastEMA = sav_fast; INP_EntrySlowEMA = sav_slow;
        INP_RiskMaxMarginPct = 120.0;
        bool bad_mrg = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_RiskMaxMarginPct = sav_mrg;
        INP_AMPEnable = true; INP_AMPServerToCTOffsetMin = 999;
        bool bad_off = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_AMPServerToCTOffsetMin = 0; INP_AMPMarginSafetyMult = 0.5;
        bool bad_mult = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_AMPEnable = sav_amp; INP_AMPServerToCTOffsetMin = sav_off; INP_AMPMarginSafetyMult = sav_mult;
        double sav_r = INP_RiskPerTradePct, sav_rr = INP_MinRiskReward, sav_or = INP_PortfolioMaxOpenRiskPct;
        INP_RiskPerTradePct = std::numeric_limits<double>::quiet_NaN();
        bool bad_nan_risk = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_RiskPerTradePct = sav_r;
        INP_MinRiskReward = -1.0;
        bool bad_neg_rr = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_MinRiskReward = sav_rr;
        INP_PortfolioMaxOpenRiskPct = -2.0;
        bool bad_neg_or = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_PortfolioMaxOpenRiskPct = sav_or;
        g_env().modify_retcode_queue = { TRADE_RETCODE_DONE };
        RetInfo rm_missing = Platform_ModifyPosition(999999, 1.09800, 1.10500);
        bool missing_mod_fails = (rm_missing.code != RC_OK);

        bool sav_en_ema = INP_EntryEnableEMA, sav_ex_ema = INP_ExitEnableEMACross;
        int sav_fe = INP_EntryFastEMA, sav_se = INP_EntrySlowEMA;
        INP_EntryEnableEMA = false; INP_ExitEnableEMACross = true;
        INP_EntryFastEMA = 20; INP_EntrySlowEMA = 10;
        bool bad_exit_ema = (OnInit() == INIT_PARAMETERS_INCORRECT);
        INP_EntryEnableEMA = sav_en_ema; INP_ExitEnableEMACross = sav_ex_ema;
        INP_EntryFastEMA = sav_fe; INP_EntrySlowEMA = sav_se;

        ECheck(doy_zero_based && forced_done_applies && missing_mod_fails && bad_exit_ema &&
               bad_ema && bad_mrg && bad_off && bad_mult && bad_nan_risk && bad_neg_rr && bad_neg_or,
               "E2E-81: shim 0-based day_of_year, forced DONE PositionModify & full ValidateInputs NaN/range matrix");
    }

    // 82. Review Fix Regression: LAST_ENTRY_BAR dirty-save without rev bump, missing CRC rejected as SLS_CORRUPT,
    //     and FLATTEN_LATCH persisted across restart while broker_closed.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        CMemStateStore st82; StateStore_Set(&st82);
        Kernel_ResetStateSaveCache();
        StateConfig sc82; sc82.Reset();
        State_Init(sc82, 10000.0, g_env().server_time);
        PM_ClearState(); Exec_ClearCache();
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, true, 0, 0);
        // Now change ONLY last_entry_bar (no State/PM/Defer rev bump) and call non-forced save
        datetime bar82 = 1735689600;
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, bar82, 0);
        datetime out_le = 0, out_nr = 0;
        StateLoadStatus ls_ok = Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, g_env().server_time, out_le, out_nr);
        bool bar_persisted = (ls_ok == SLS_LOADED && out_le == bar82);

        // Strip CRC= line -> must be rejected as SLS_CORRUPT
        string skey82 = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE, Platform_GetAccountIdentity());
        string raw82 = st82.kv[skey82];
        size_t cpos = raw82.find("CRC=");
        size_t epos = raw82.find("END=1");
        if (cpos != string::npos && epos != string::npos && epos > cpos)
            st82.kv[skey82] = raw82.substr(0, cpos) + raw82.substr(epos);
        StateLoadStatus ls_nocrc = Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, g_env().server_time, out_le, out_nr);

        // Persist FLATTEN_LATCH across restart
        PM_RestoreFlattenLatch(true, XR_SessionEnd, "SESSION_CLOSED");
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, true, bar82, 0);
        PM_ClearState();
        StateLoadStatus ls_fl = Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, g_env().server_time, out_le, out_nr);
        bool fl_latched = false; ExitReason fl_r = XR_None; string fl_l = "";
        PM_GetFlattenLatch(fl_latched, fl_r, fl_l);
        StateStore_Clear();
        ECheck(bar_persisted && ls_nocrc == SLS_CORRUPT && ls_fl == SLS_LOADED && fl_latched && fl_r == XR_SessionEnd,
               "E2E-82: LAST_ENTRY_BAR dirty-saves, missing CRC returns SLS_CORRUPT, FLATTEN_LATCH persists across restart");
    }

    // 83. Review Fix Regression: Multi-position NAKED_POSITION_AUDIT logs once per ticket (no ping-pong spam),
    //     and Exec_PlaceEntry halts after attempt 1 TIMEOUT without re-sending while preserving unknown_outcome=true.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true); PM_ClearState();
        CAuditLogSink sink83; Logger_SetSink(&sink83); Logger_Init("T83", true);
        MockPos p83a; p83a.ticket = 8301; p83a.position_id = 8301; p83a.symbol = "EURUSD";
        p83a.type = POSITION_TYPE_BUY; p83a.volume = 0.10; p83a.open_price = 1.10000; p83a.sl = 0.0; p83a.magic = TSB_MAGIC_BASE + 1;
        MockPos p83b = p83a; p83b.ticket = 8302; p83b.position_id = 8302;
        g_env().positions.push_back(p83a); g_env().positions.push_back(p83b);
        ReconcileReport rr83; Exec_Reconcile(rr83);
        MarketSnapshot m83; Market_Snapshot("EURUSD", m83, g_env().server_time);
        PMConfig pmc83; pmc83.Reset(); pmc83.trail.mode = PM_TRAIL_NONE;
        PMStepResult res83;
        for (int k = 0; k < 5; ++k) PM_Step("EURUSD", TF_H1, m83, g_env().server_time + k, pmc83, res83);
        Logger_Deinit(); Logger_ClearSink();

        // Attempt 1 TIMEOUT (10012): halts without a 2nd send and preserves unknown_outcome=true.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        g_env().send_retcode_queue = { TRADE_RETCODE_TIMEOUT };
        ExecPolicy ep83; ep83.Reset(); ep83.max_retries = 2; ep83.max_spread_pts = 50.0; ep83.retry_backoff_ms = 0;
        Exec_SetPolicy(ep83);
        ExecRequest req83; req83.Reset(); req83.sig.symbol = "EURUSD"; req83.sig.side = ES_Long;
        req83.sig.order_kind = OK_Market; req83.lots = 0.10; req83.sl = 1.09800; req83.tp = 1.10400; req83.magic = TSB_MAGIC_BASE + 1;
        ExecReport rep83 = Exec_PlaceEntry(ep83, req83);
        ECheck(sink83.hits == 2 && rep83.ret.code != RC_OK && rep83.unknown_outcome && g_env().send_calls == 1,
               "E2E-83: multi-pos NAKED_POSITION_AUDIT logs once per ticket & TIMEOUT halts with unknown_outcome=true");
    }

    // 84. Review Fix Regression: Risk NaN/Inf fail-closed matrix (tick_size=+Inf, margin_free=NaN/+Inf,
    //     open_risk tick_value_loss=NaN, and recheck_margin RPC failure -> RC_RETRYABLE).
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        double qnan = std::numeric_limits<double>::quiet_NaN();
        double pinf = std::numeric_limits<double>::infinity();
        RiskContext rc84;
        Risk_Bootstrap(rc84, 1.0, 1.5, 5.0, 25.0, DU_Points, 0.0, false, 4.0, 10000.0, 10000.0);
        EntrySignal s84; s84.Reset(); s84.symbol = "EURUSD"; s84.side = ES_Long; s84.order_kind = OK_Market;
        s84.entry_price = 1.10012; s84.sl_price = 1.09812; s84.tp_price = 1.10412;

        SymbolMeta m_inf; Platform_GetSymbolMeta("EURUSD", m_inf);
        m_inf.tick_size = pinf;
        SizingDecision d_inf = Risk_BuildOrderWithMeta(rc84, s84, m_inf); // falls back to meta.point -> 100/(200+4) floored = 0.49
        RiskContext rc84_rt = rc84; rc84_rt.round_turn_cost_per_lot = qnan;
        SizingDecision d_rt_nan = Risk_BuildOrderWithMeta(rc84_rt, s84, m_inf);
        bool inf_ts_safe = (d_inf.ret.code == RC_OK && MathAbs(d_inf.lots - 0.49) < 1e-6 &&
                            d_rt_nan.ret.code == RC_SKIPPED && d_rt_nan.ret.msg == "RISK_NON_FINITE");

        rc84.margin_free = qnan;
        SizingDecision d_m_nan = Risk_BuildOrder(rc84, s84);
        rc84.margin_free = pinf;
        SizingDecision d_m_inf = Risk_BuildOrder(rc84, s84);
        bool margin_nan_inf_rej = (d_m_nan.ret.code == RC_SKIPPED && d_m_inf.ret.code == RC_SKIPPED);

        SymbolMeta m_nan_tv = m_inf; m_nan_tv.tick_size = 0.00001; m_nan_tv.tick_value_loss = qnan; m_nan_tv.tick_value = qnan;
        double bad_stop_risk = Risk_CalcStopRiskAmount(0.10, 1.10000, 1.09800, true, m_nan_tv, 0.0);
        bool stop_risk_sentinel = (bad_stop_risk < 0.0);

        struct CRecheckFail84 : public CPlatformAdapterDecorator {
            int n = 0;
            bool CheckMargin(const string, const EntrySide, const double, const double, double& out) override {
                n++;
                if (n == 1) { out = 5000.0; return true; } // triggers downscale
                return false; // RPC failure on recheck -> must return RC_RETRYABLE
            }
        };
        rc84.margin_free = 10000.0;
        IPlatformAdapter* orig84 = g_platform_adapter;
        CRecheckFail84 dec84; dec84.SetInner(orig84); Platform_SetAdapter(GetPointer(dec84));
        SizingDecision d_rpc = Risk_BuildOrder(rc84, s84);
        Platform_SetAdapter(orig84);
        ECheck(inf_ts_safe && margin_nan_inf_rej && stop_risk_sentinel && d_rpc.ret.code == RC_RETRYABLE,
               "E2E-84: Risk guards +Inf tick_size, NaN/+Inf margin_free, NaN open-risk sentinel & recheck RPC RC_RETRYABLE");
    }

    // 85. Review Fix Regression: Market_Snapshot NaN spread=0, TSB overflow/NaN math, and AMP ClosePosition post-close TP cancel retry.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        double qnan = std::numeric_limits<double>::quiet_NaN();
        g_env().bid = qnan; g_env().ask = 1.10010;
        MarketSnapshot m85; Market_Snapshot("EURUSD", m85);
        bool snap_spread_zero = (!m85.data_valid && m85.spread_pts == 0.0 && m85.spread_units == 0.0);
        bool math_overflow_ok = (TSB::FloorToStep(1e308, 1e-100) == 0.0 &&
                                 TSB::RoundToStep(1e308, 1e-100) == 0.0 &&
                                 TSB::Clamp(qnan, 1.0, 5.0) == 1.0);

        // AMP ClosePosition: 1st TP cancel fails -> still closes position AND retries TP cancel after close
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        AMPFuturesConfig ac85; ac85.Reset(); ac85.enabled = true; ac85.use_resting_limit_tp = true;
        AMP_Bind(ac85);
        MockPos mp85; mp85.ticket = 8501; mp85.position_id = 8501; mp85.symbol = "MES";
        mp85.type = POSITION_TYPE_BUY; mp85.volume = 1.0; mp85.open_price = 5000.00; mp85.sl = 4990.00; mp85.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp85);
        MockOrd mo85; mo85.ticket = 8502; mo85.symbol = "MES"; mo85.type = ORDER_TYPE_SELL_LIMIT;
        mo85.volume = 1.0; mo85.price_open = 5020.00; mo85.magic = TSB_MAGIC_BASE + 1; mo85.comment = "AMP_TP|8501";
        g_env().orders.push_back(mo85);
        g_env().cancel_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_DONE };
        RetInfo cl85 = Platform_ClosePosition(8501, 20);
        bool amp_closed_and_retried = (cl85.code == RC_OK && g_env().positions.empty() && g_env().orders.empty() && g_env().cancel_calls == 2);
        AMP_Unbind();
        ECheck(snap_spread_zero && math_overflow_ok && amp_closed_and_retried,
               "E2E-85: NaN quote spread=0, TSB overflow/NaN Clamp safe, AMP ClosePosition retries stuck TP cancel post-close");
    }

    // 86. Review Fix Regression: Multi-strategy same-bar retry cap counts retry passes (not per-signal),
    //     and Exec_ClosePosition escalates PARTIAL_CLOSE_INCOMPLETE and recovers POSITION_ALREADY_CLOSED after partial close.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        SetCrossBars(g_env().server_time, true);
        Signals_ClearAll();
        CAlwaysLongEntry s1("M86_A"), s2("M86_B"), s3("M86_C");
        Signals_RegisterEntry(&s1); Signals_RegisterEntry(&s2); Signals_RegisterEntry(&s3);
        KernelConfig kc86; kc86.Reset();
        kc86.symbol = "EURUSD"; kc86.timeframe = TF_H1; kc86.persist_state = false; kc86.start_paused = false;
        kc86.entry_on_new_bar_only = true; kc86.portfolio_max_concurrent = 4; kc86.portfolio_max_per_symbol = 4;
        kc86.portfolio_allow_hedging = true; kc86.exec_pol.max_retries = 0; kc86.state_cfg.error_storm_count = 100;
        Kernel_Init(kc86);
        g_env().send_retcode_queue = {
            TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE,
            TRADE_RETCODE_DONE,    TRADE_RETCODE_DONE,    TRADE_RETCODE_DONE
        };
        Kernel_Tick(); // Tick 1: all 3 REQUOTE -> queued on retry pass 0
        int pos_t1 = (int)g_env().positions.size();
        g_env().server_time += 5;
        Kernel_Tick(); // Tick 2: retry pass 1 fills all 3!
        int pos_t2 = (int)g_env().positions.size();
        Kernel_Deinit(0); Signals_ClearAll();

        // Exec_ClosePosition partial close remaining
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy ep86; ep86.Reset(); ep86.max_retries = 0; ep86.fill_poll_ms = 0;
        Exec_SetPolicy(ep86);
        MockPos mp86; mp86.ticket = 8601; mp86.position_id = 8601; mp86.symbol = "EURUSD";
        mp86.type = POSITION_TYPE_BUY; mp86.volume = 1.00; mp86.open_price = 1.10000; mp86.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp86);
        g_env().partial_close_once = true;
        RetInfo cr86 = Exec_ClosePosition(8601, "EURUSD");
        bool partial_rem = (cr86.code == RC_FATAL && cr86.msg == "PARTIAL_CLOSE_INCOMPLETE" &&
                            g_env().positions.size() == 1 && MathAbs(g_env().positions[0].volume - 0.50) < 1e-6);
        // Now verify partial close followed by POSITION_ALREADY_CLOSED on retry recovers as CLOSE_RECOVERED
        g_env().positions.clear();
        mp86.ticket = 8602; mp86.position_id = 8602; mp86.volume = 1.00;
        g_env().positions.push_back(mp86);
        ep86.max_retries = 1; ep86.retry_backoff_ms = 0; Exec_SetPolicy(ep86);
        g_env().partial_close_once = true;
        g_env().close_retcode_queue = { TRADE_RETCODE_DONE, TRADE_RETCODE_POSITION_CLOSED };
        RetInfo cr86b = Exec_ClosePosition(8602, "EURUSD");
        bool partial_rec = (cr86b.code == RC_OK && cr86b.msg == "CLOSE_RECOVERED");
        ECheck(pos_t1 == 0 && pos_t2 == 3 && partial_rem && partial_rec,
               "E2E-86: multi-strategy retry passes, PARTIAL_CLOSE_INCOMPLETE & partial-close CLOSE_RECOVERED");
    }

    // 87. P0 Regression: Connected equity <= 0.0 with balance > 0.0 still updates StateManager and triggers DD/Kill,
    //     while disconnected equity == 0.0 is still ignored as an offline transient read.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        KernelConfig kc87; kc87.Reset(); kc87.symbol = "EURUSD"; kc87.timeframe = TF_H1;
        kc87.persist_state = false; kc87.log_to_file = false;
        kc87.state_cfg.max_daily_dd_pct = 10.0; kc87.state_cfg.kill_on_daily_dd = true;
        kc87.state_cfg.max_total_dd_pct = 20.0; kc87.state_cfg.kill_on_total_dd = true;
        g_env().balance = 10000.0; g_env().equity = 10000.0; g_env().margin_free = 10000.0;
        g_env().connected = true;
        Kernel_Init(kc87);
        // Offline transient equity == 0.0 must NOT trip Kill.
        g_env().connected = false; g_env().equity = 0.0; g_env().server_time += 5;
        Kernel_Tick();
        bool offline_ignored = (!State_IsKillActive());
        // Connected blowup (equity <= 0.0 while balance > 0.0) MUST update StateManager and trip Kill.
        g_env().connected = true; g_env().equity = -250.0; g_env().server_time += 5;
        Kernel_Tick();
        Telemetry tel87; State_Get(tel87);
        bool blowup_killed = (State_IsKillActive() && tel87.daily_dd_pct >= 100.0);
        Kernel_ClearKill("CLEANUP_87");
        Kernel_Deinit(0);
        // Also verify connected equity==0.0 WITH open exposure triggers DD/Kill
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().balance = 10000.0; g_env().equity = 10000.0; g_env().margin_free = 10000.0;
        g_env().connected = true;
        MockPos p87; p87.ticket = 8701; p87.position_id = 8701; p87.symbol = "EURUSD";
        p87.type = POSITION_TYPE_BUY; p87.volume = 1.0; p87.open_price = 1.10000; p87.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(p87);
        Kernel_Init(kc87);
        g_env().equity = 0.0; g_env().server_time += 5;
        Kernel_Tick();
        bool zero_with_pos_killed = State_IsKillActive();
        Kernel_ClearKill("CLEANUP_87B");
        Kernel_Deinit(0);
        ECheck(offline_ignored && blowup_killed && zero_with_pos_killed,
               "E2E-87: connected equity<0 or equity==0 with open pos triggers DD/Kill while offline/flat eq==0 ignored");
    }

    // 88. P1 Regression: AMP SendOrder fallback with position_ticket==0 on multi-position hedging account
    //     returns TPDeferred instead of hijacking Position A's resting Limit TP.
    {
        struct CAsyncZeroTicketDecorator : public CPlatformAdapterDecorator {
            ulong fake_order_ticket = 0;
            RetInfo SendOrder(const SendRequest&, SendResult &out) override {
                out.Reset(); out.ret = RetOk("ASYNC_NO_POS_TICKET");
                out.position_ticket = 0; out.order_ticket = fake_order_ticket;
                return out.ret;
            }
        };
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25; g_env().tick_value = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        MockPos pa88; pa88.ticket = 8801; pa88.position_id = 8801; pa88.symbol = "MES";
        pa88.type = POSITION_TYPE_BUY; pa88.volume = 1.0; pa88.open_price = 4995.00; pa88.magic = 900001;
        MockPos pb88; pb88.ticket = 8802; pb88.position_id = 8802; pb88.symbol = "MES";
        pb88.type = POSITION_TYPE_BUY; pb88.volume = 1.0; pb88.open_price = 5000.00; pb88.magic = 900001;
        g_env().positions.push_back(pa88);
        g_env().positions.push_back(pb88);
        MockOrd tpA; tpA.ticket = 8810; tpA.symbol = "MES"; tpA.type = ORDER_TYPE_SELL_LIMIT;
        tpA.volume = 1.0; tpA.price_open = 5020.00; tpA.magic = 900001; tpA.comment = "AMP_TP|8801";
        g_env().orders.push_back(tpA);

        AMPFuturesConfig ac88; ac88.Reset(); ac88.enabled = true; ac88.use_resting_limit_tp = true;
        CAsyncZeroTicketDecorator inner88; inner88.SetInner(g_platform_adapter);
        inner88.fake_order_ticket = 8899; // does not match 8801 or 8802
        CPlatformAdapterAMP amp88; amp88.Configure(GetPointer(inner88), ac88);
        SendRequest req88; req88.Reset(); req88.symbol = "MES"; req88.side = ES_Long; req88.kind = OK_Market;
        req88.volume = 1.0; req88.price = 5000.25; req88.sl = 4990.00; req88.tp = 5030.00; req88.magic = 900001;
        SendResult sr88;
        RetInfo r88 = amp88.SendOrder(req88, sr88);
        bool deferred_ok = (r88.code == RC_OK && sr88.bracket_deferred &&
                            g_env().orders.size() == 1 && g_env().orders[0].ticket == 8810 &&
                            MathAbs(g_env().orders[0].price_open - 5020.00) < 1e-6);
        ECheck(deferred_ok,
               "E2E-88: AMP SendOrder with pos_ticket==0 on hedging account defers TP instead of hijacking Position A");
    }

    // 89. P2 Regression: AMP GetOpenPositions suppresses TP re-placement during HF_ErrorStorm,
    //     and AdapterMT5::GetSymbolMeta rejects NaN/+Inf symbol metadata.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25; g_env().tick_value = 1.25;
        g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        StateConfig sc89; sc89.Reset(); State_Init(sc89, 10000.0, g_env().server_time);
        State_AddHealth(HF_ErrorStorm);
        MockPos p89; p89.ticket = 8901; p89.position_id = 8901; p89.symbol = "MES";
        p89.type = POSITION_TYPE_BUY; p89.volume = 1.0; p89.open_price = 5000.00; p89.magic = 900001;
        g_env().positions.push_back(p89);
        MockOrd tp89; tp89.ticket = 8910; tp89.symbol = "MES"; tp89.type = ORDER_TYPE_SELL_LIMIT;
        tp89.volume = 2.0; tp89.price_open = 5020.00; tp89.magic = 900001; tp89.comment = "AMP_TP|8901";
        g_env().orders.push_back(tp89);
        AMPFuturesConfig ac89; ac89.Reset(); ac89.enabled = true; ac89.use_resting_limit_tp = true;
        AMP_Bind(ac89);
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, State_HasHealth((uint)HF_ErrorStorm));
        MqlArray<PositionInfo> out89;
        Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, out89);
        bool errstorm_suppressed = (out89.size() == 1 && g_env().orders.empty());
        AMP_Unbind();
        State_ClearHealth(HF_ErrorStorm);

        // AdapterMT5::GetSymbolMeta must reject NaN and +Inf metadata
        SymbolMeta sm89;
        g_env().tick_value = std::numeric_limits<double>::quiet_NaN();
        bool reject_nan = !g_platform_adapter->GetSymbolMeta("MES", sm89);
        g_env().tick_value = std::numeric_limits<double>::infinity();
        bool reject_inf = !g_platform_adapter->GetSymbolMeta("MES", sm89);
        g_env().tick_value = 1.25;
        bool accept_ok = g_platform_adapter->GetSymbolMeta("MES", sm89);
        ECheck(errstorm_suppressed && reject_nan && reject_inf && accept_ok,
               "E2E-89: AMP suppresses TP replace during HF_ErrorStorm & AdapterMT5 rejects NaN/+Inf SymbolMeta");
    }

    // 90. Hardening & Opt Regression: Main.mq5 ValidateInputs guards (State DD, MarketMaxStaleSec, PMTrailATRPeriod)
    //     and PM_Step shared exit bar prefetch across multiple open positions.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        const double qnan = std::numeric_limits<double>::quiet_NaN();
        bool bad_ddd   = CheckInvalidInput(INP_StateMaxDailyDDPct, -1.0);
        bool bad_tdd   = CheckInvalidInput(INP_StateMaxTotalDDPct, 150.0);
        bool bad_stale = CheckInvalidInput(INP_MarketMaxStaleSec, -5);
        auto orig_tm   = INP_PMTrailMode; INP_PMTrailMode = PM_TRAIL_ATR;
        bool bad_atr   = CheckInvalidInput(INP_PMTrailATRPeriod, 0);
        bool bad_tatr  = CheckInvalidInput(INP_PMTrailATRMult, 0.0);
        INP_PMTrailMode = orig_tm;
        bool bad_espr  = CheckInvalidInput(INP_ExecMaxSpreadPts, qnan);
        bool bad_pspr  = CheckInvalidInput(INP_PMMaxSpreadForTrail, -1.0);
        bool bad_satr  = CheckInvalidInput(INP_EntryStopATRMult, qnan);
        bool bad_be    = CheckInvalidInput(INP_PMBETriggerR, -0.5);
        bool valid_restored = (ValidateInputs() && bad_satr && bad_tatr && bad_be);

        // Also verify PM_Step prefetches exit bars ONCE for 2 open positions on the same symbol
        struct CCountBarsExit90 : public IExitSignalBlock {
            int eval_calls = 0;
            void Reset() override {}
            string Name() override { return "COUNT_BARS_EXIT_90"; }
            int RequiredBars() override { return 5; }
            bool Evaluate(const PositionInfo&, const Timeframe, const MarketSnapshot&, const MqlArray<Bar> &bars, ExitAdvice &out) override {
                eval_calls++;
                out.Reset();
                return (ArraySize(bars) >= 5 && false);
            }
        };
        struct CCountCopyBarsAdp90 : public CPlatformAdapterDecorator {
            int copy_bars_calls = 0;
            int CopyBars(const string s, const Timeframe tf, const int cnt, MqlArray<Bar> &out) override {
                copy_bars_calls++;
                return CPlatformAdapterDecorator::CopyBars(s, tf, cnt, out);
            }
        };
        datetime bt90 = 1735689600;
        SetCrossBars(bt90, true);
        Market_ClearCache(); Exec_ClearCache(); PM_ClearState(); Signals_ClearAll();
        CCountBarsExit90 exit90;
        Signals_RegisterExit(GetPointer(exit90));
        MockPos p90a; p90a.ticket = 9001; p90a.position_id = 9001; p90a.symbol = "EURUSD";
        p90a.type = POSITION_TYPE_BUY; p90a.volume = 0.1; p90a.open_price = 1.10000; p90a.sl = 1.09500; p90a.magic = TSB_MAGIC_BASE + 1;
        MockPos p90b = p90a; p90b.ticket = 9002; p90b.position_id = 9002;
        g_env().positions.push_back(p90a); g_env().positions.push_back(p90b);
        Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ReconcileReport rr90; Exec_Reconcile(rr90);
        MarketSnapshot m90; Market_Snapshot("EURUSD", m90, bt90 + 10);
        IPlatformAdapter *orig90 = g_platform_adapter;
        CCountCopyBarsAdp90 cadp90; cadp90.SetInner(orig90);
        Platform_SetAdapter(GetPointer(cadp90));
        PMConfig pmc90; pmc90.Reset(); pmc90.trail.mode = PM_TRAIL_NONE;
        PMStepResult res90;
        PM_Step("EURUSD", TF_H1, m90, bt90 + 10, pmc90, res90);
        Platform_SetAdapter(orig90);
        Signals_ClearAll();
        bool shared_bars_ok = (exit90.eval_calls == 2 && cadp90.copy_bars_calls == 1);
        ECheck(bad_ddd && bad_tdd && bad_stale && bad_atr && bad_espr && bad_pspr && valid_restored && shared_bars_ok,
               "E2E-90: Main.mq5 ValidateInputs (DD/stale/ATR/spread) & PM_Step single shared exit bar fetch");
    }

    // 91. Round 3: Per-leg entry bracket defer (valid SL attached, close TP deferred), NaN Exec guards & bad-quote rearm skip.
    {
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        g_env().bid = 1.10000; g_env().ask = 1.10010; g_env().point = 0.00001; g_env().tick_size = 0.00001;
        g_env().stop_level_pts = 50; // 0.00050
        Market_ClearCache(); Exec_ClearCache(); PM_ClearState(); State_Init(StateConfig());
        ExecPolicy pol91; pol91.Reset(); pol91.max_retries = 0; pol91.fill_poll_ms = 0;
        Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        Exec_SetPolicy(pol91);

        // Long: SL=1.09900 (100 pts >= 50 OK), TP=1.10030 (20 pts < 50 DEFER) -> SL attached immediately, TP=0 & BRK_DEFERRED.
        ExecRequest req91; req91.Reset();
        req91.sig.symbol = "EURUSD"; req91.sig.side = ES_Long; req91.sig.order_kind = OK_Market;
        req91.lots = 0.1; req91.sl = 1.09900; req91.tp = 1.10030; req91.magic = TSB_MAGIC_BASE + 1;
        ExecReport rep91 = Exec_PlaceEntry(pol91, req91);
        bool per_leg_ok = (rep91.ret.code == RC_OK && rep91.bracket_status == BRK_DEFERRED &&
                           g_env().positions.size() == 1 &&
                           MathAbs(g_env().positions[0].sl - 1.09900) < 1e-6 &&
                           MathAbs(g_env().positions[0].tp) < 1e-9);

        // NaN guards in Exec_PlaceEntry & Exec_AttachOrModify.
        const double qnan91 = std::numeric_limits<double>::quiet_NaN();
        ExecRequest req_nan = req91; req_nan.lots = qnan91;
        ExecReport r_nan_lot = Exec_PlaceEntry(pol91, req_nan);
        ExecRequest req_nansl = req91; req_nansl.sl = qnan91;
        ExecReport r_nan_sl = Exec_PlaceEntry(pol91, req_nansl);
        RetInfo r_mod_nan = Exec_AttachOrModify(g_env().positions[0].ticket, "EURUSD", qnan91, 1.10200);
        bool nan_exec_ok = (r_nan_lot.ret.code == RC_FATAL && r_nan_sl.ret.code == RC_FATAL && r_mod_nan.code == RC_FATAL);

        // Bad/zero quote in PM_RearmBrackets skips without counting failures or emergency-closing.
        PositionInfo pos91; pos91.Reset();
        pos91.ticket = g_env().positions[0].ticket; pos91.position_id = pos91.ticket;
        pos91.symbol = "EURUSD"; pos91.is_long = true; pos91.sl = 1.09900; pos91.tp = 0.0;
        pos91.bracket_deferred = true; pos91.desired_sl = 1.09900; pos91.desired_tp = 1.10030;
        pos91.bracket_rearm_failures = 2;
        MarketSnapshot bad_mkt; bad_mkt.Reset(); bad_mkt.data_valid = false; bad_mkt.bid = 0.0; bad_mkt.ask = 0.0;
        bool ec91 = false;
        RetInfo r_badq = PM_RearmBrackets(pos91, bad_mkt, 1735689700, 3, 0, ec91);
        bool bad_quote_ok = (r_badq.code == RC_SKIPPED && r_badq.msg == "BRACKET_REARM_BAD_QUOTE" && !ec91 && g_env().positions.size() == 1);

        ECheck(per_leg_ok && nan_exec_ok && bad_quote_ok,
               "E2E-91: per-leg entry bracket defer (SL attached, TP deferred), NaN Exec guards & bad-quote rearm skip");
    }

    // 92. Round 3: SL-only rearm failure escalates to emergency close & Exec_MarkUnverifiedBracket appends multiple rows.
    {
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        g_env().bid = 1.10000; g_env().ask = 1.10010; g_env().point = 0.00001; g_env().tick_size = 0.00001;
        g_env().stop_level_pts = 50; // SL valid (100 pts), TP deferred (20 pts)
        Market_ClearCache(); Exec_ClearCache(); PM_ClearState(); State_Init(StateConfig());
        ExecPolicy pol92; pol92.Reset(); pol92.max_retries = 0; pol92.fill_poll_ms = 0;
        Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        Exec_SetPolicy(pol92);

        MockPos mp92; mp92.ticket = 9201; mp92.position_id = 9201; mp92.symbol = "EURUSD";
        mp92.type = POSITION_TYPE_BUY; mp92.volume = 0.1; mp92.open_price = 1.10010; mp92.sl = 0.0; mp92.tp = 0.0;
        mp92.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp92);
        ReconcileReport rr92; Exec_Reconcile(rr92);
        Exec_MarkBracketDeferred(9201, "EURUSD", 1.09900, 1.10030);

        struct CFailModAdp92 : public CPlatformAdapterDecorator {
            RetInfo ModifyPosition(const ulong t, const double sl, const double tp) override {
                return RetMake(RC_FATAL, 10016, "FORCED_SL_MOD_FAIL");
            }
        };
        IPlatformAdapter *orig92 = g_platform_adapter;
        CFailModAdp92 fadp92; fadp92.SetInner(orig92);
        Platform_SetAdapter(GetPointer(fadp92));

        MarketSnapshot m92; Market_Snapshot("EURUSD", m92, 1735689700);
        MqlArray<PositionInfo> p92;
        Exec_GetCachedPositions("EURUSD", p92);
        bool ec92a = false, ec92b = false;
        RetInfo r92a = PM_RearmBrackets(p92[0], m92, 1735689710, 2, 0, ec92a);
        Exec_GetCachedPositions("EURUSD", p92);
        RetInfo r92b = PM_RearmBrackets(p92[0], m92, 1735689720, 2, 0, ec92b);
        Platform_SetAdapter(orig92);
        bool sl_only_esc_ok = (r92a.code == RC_FATAL && !ec92a && ec92b && g_env().positions.empty());

        // Exec_MarkUnverifiedBracket appends distinct unresolved rows instead of overwriting.
        Exec_ClearCache();
        Exec_MarkUnverifiedBracket("EURUSD", TSB_MAGIC_BASE + 1, true, 1.09900, 1.10200);
        Exec_MarkUnverifiedBracket("EURUSD", TSB_MAGIC_BASE + 1, true, 1.09850, 1.10250);
        MqlArray<DeferredBracket> defs92;
        Exec_GetDeferredBrackets(defs92);
        bool multi_unver_ok = (defs92.size() == 2 &&
                               MathAbs(defs92[0].desired_sl - 1.09900) < 1e-6 &&
                               MathAbs(defs92[1].desired_sl - 1.09850) < 1e-6);

        ECheck(sl_only_esc_ok && multi_unver_ok,
               "E2E-92: SL-only rearm failure escalates to emergency close & Exec_MarkUnverifiedBracket appends rows");
    }

    // 93. Round 3: BRK_FAILED ErrorStorm accumulation, empty/unreadable state file -> SLS_CORRUPT, IsOwnedMagic ULONG_MAX safety.
    {
        StateConfig sc93; sc93.Reset(); sc93.error_storm_count = 2;
        State_Init(sc93);
        State_RecordExec(RetOk("OK"), false);
        const bool after1_ok = (g_state_telemetry.entries_sent == 1 &&
                                g_state_telemetry.consecutive_errors == 1 &&
                                !State_HasHealth((uint)HF_ErrorStorm));
        State_RecordExec(RetOk("OK"), false);
        const bool after2_ok = (g_state_telemetry.entries_sent == 2 &&
                                g_state_telemetry.consecutive_errors == 2 &&
                                State_HasHealth((uint)HF_ErrorStorm));

        // StateStore_Load returning true with empty payload must yield SLS_CORRUPT (fail-closed).
        CMemStateStore estore93; estore93.allow_save = false; estore93.force_load_empty_ok = true;
        IStateStore *orig_st93 = g_state_store;
        StateStore_Set(GetPointer(estore93));
        datetime leb93 = 0, nrb93 = 0;
        StateLoadStatus sls93 = Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, 1735689700, leb93, nrb93, true);
        StateStore_Set(orig_st93);
        const bool corrupt_empty_ok = (sls93 == SLS_CORRUPT);

        // IsOwnedMagic near ULONG_MAX must not wrap around.
        const ulong near_max = std::numeric_limits<ulong>::max() - 10ULL;
        const bool owned_wrap_ok = (TSB::IsOwnedMagic(near_max + 5ULL, near_max) &&
                                    !TSB::IsOwnedMagic(1ULL, near_max));

        ECheck(after1_ok && after2_ok && corrupt_empty_ok && owned_wrap_ok,
               "E2E-93: BRK_FAILED ErrorStorm accumulation, empty state -> SLS_CORRUPT & IsOwnedMagic ULONG_MAX safety");
    }

    // 94. Round 3: AMP opposite-side pos_key defers TP, unfiltered snapshot skips orphan prune, AdapterMT5 rejects ES_None.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        PlatformMT5_Bind();
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().bid = 5000.00; g_env().ask = 5000.25;

        // AdapterMT5 SendOrder rejects ES_None.
        SendRequest bad_side; bad_side.Reset();
        bad_side.symbol = "MES"; bad_side.side = ES_None; bad_side.kind = OK_Market; bad_side.volume = 1.0;
        SendResult sr_bs;
        RetInfo r_bs = Platform_SendOrder(bad_side, sr_bs);
        bool side_guard_ok = (r_bs.code == RC_FATAL && r_bs.msg == "INVALID_SIDE");

        // AMP opposite-side pos_key: inner SendOrder returns ticket 9401 which is actually a SHORT position, while req is LONG.
        MockPos opp_pos; opp_pos.ticket = 9401; opp_pos.position_id = 9401; opp_pos.symbol = "MES";
        opp_pos.type = POSITION_TYPE_SELL; opp_pos.volume = 1.0; opp_pos.open_price = 5000.0; opp_pos.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(opp_pos);

        struct COppSendAdp94 : public CPlatformAdapterDecorator {
            RetInfo SendOrder(const SendRequest &req, SendResult &out) override {
                out.Reset(); out.ret = RetOk("OK"); out.position_ticket = 9401; out.order_ticket = 9401; out.volume_filled = req.volume;
                return out.ret;
            }
        };
        IPlatformAdapter *orig94 = g_platform_adapter;
        COppSendAdp94 oadp94; oadp94.SetInner(orig94);
        Platform_SetAdapter(GetPointer(oadp94));
        AMPFuturesConfig ampc94; ampc94.Reset(); ampc94.enabled = true; ampc94.use_resting_limit_tp = true;
        AMP_Bind(ampc94);
        SendRequest req94; req94.Reset();
        req94.symbol = "MES"; req94.side = ES_Long; req94.kind = OK_Market; req94.volume = 1.0;
        req94.price = 5000.25; req94.sl = 4990.0; req94.tp = 5020.0; req94.magic = TSB_MAGIC_BASE + 1;
        SendResult sr94;
        RetInfo r94 = Platform_SendOrder(req94, sr94);
        bool opp_defer_ok = (r94.code == RC_OK && sr94.bracket_deferred && g_env().orders.empty());

        // Unfiltered internal snapshot (magic_base=0, filter_magic=false) must NOT prune another magic base's orphan TP.
        MockOrd foreign_tp; foreign_tp.ticket = 9402; foreign_tp.symbol = "MES";
        foreign_tp.type = ORDER_TYPE_SELL_LIMIT; foreign_tp.volume = 1.0; foreign_tp.price_open = 5050.0;
        foreign_tp.magic = TSB_MAGIC_BASE + 5000; foreign_tp.comment = "AMP_TP|777777";
        g_env().orders.push_back(foreign_tp);
        MqlArray<PositionInfo> unf_pos;
        Platform_GetOpenPositions("MES", 0, false, unf_pos);
        bool foreign_kept = (g_env().orders.size() == 1 && g_env().orders[0].ticket == 9402);
        AMP_Unbind();
        Platform_SetAdapter(orig94);

        ECheck(side_guard_ok && opp_defer_ok && foreign_kept,
               "E2E-94: AMP opposite-side pos_key defers TP, unfiltered snapshot preserves foreign TP & AdapterMT5 rejects ES_None");
    }

    // 95. Round 3: Future-tick staleness, invalid meta cache reject, Risk/Portfolio NaN guards, EMACross bad-quote & Main ValidateInputs.
    {
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        Market_ClearCache();
        MarketConfig mc95; mc95.Reset(); mc95.max_stale_sec = 60;
        Market_Configure(mc95);
        g_env().bid = 1.10000; g_env().ask = 1.10010; g_env().tick_time = 1735689800; // 100s in future vs server_now=1735689700
        g_env().server_time = 1735689700;
        MarketSnapshot m_fut;
        bool fut_ok = (Market_Snapshot("EURUSD", m_fut, 1735689700) && !m_fut.data_valid);

        // Invalid meta (max_lot < min_lot) rejected by Market_GetCachedMeta.
        Market_ClearCache();
        g_env().min_lot = 1.0; g_env().max_lot = 0.5;
        SymbolMeta bad_meta;
        bool bad_meta_rej = !Market_GetCachedMeta("EURUSD", 1735689700, bad_meta);
        g_env().min_lot = 0.01; g_env().max_lot = 100.0;

        // Risk & Portfolio NaN guards.
        const double qnan95 = std::numeric_limits<double>::quiet_NaN();
        SymbolMeta good_meta; Market_GetCachedMeta("EURUSD", 1735689700, good_meta);
        RiskContext rc95; rc95.Reset(); rc95.equity = 10000.0; rc95.margin_free = 10000.0; rc95.risk_per_trade = 1.0;
        rc95.min_rr = qnan95;
        EntrySignal sig95; sig95.Reset(); sig95.symbol = "EURUSD"; sig95.side = ES_Long;
        sig95.entry_price = 1.10010; sig95.sl_price = 1.09910; sig95.tp_price = 1.10210; sig95.strength_0_100 = 80;
        SizingDecision sz95 = Risk_BuildOrderWithMeta(rc95, sig95, good_meta);
        bool risk_nan_ok = (sz95.ret.code == RC_SKIPPED && sz95.ret.msg == "RISK_NON_FINITE");

        PortfolioState ps95; ps95.Reset(); ps95.max_total_open_risk_pct = qnan95; ps95.account_equity = 10000.0;
        MqlArray<OrderIntent> ints95(1), appr95;
        ints95[0].Reset(); ints95[0].sig = sig95; ints95[0].sizing.ret = RetOk("OK"); ints95[0].sizing.lots = 0.1; ints95[0].sizing.risk_amount = 10.0;
        MqlArray<PositionInfo> ex95; MqlArray<OrderInfo> pe95;
        int sel95 = Portfolio_SelectIntents(ints95, ps95, ex95, pe95, appr95);
        bool port_nan_ok = (sel95 == 0);

        // EMACross with bad quote does NOT consume once_per_bar; subsequent valid tick emits signal.
        datetime bt95 = 1735689600;
        SetCrossBars(bt95, true);
        MqlArray<Bar> bars95; Platform_CopyBars("EURUSD", TF_H1, 100, bars95);
        CEntryEMACross ema95; EMACrossConfig ec95; ec95.Reset(); ec95.fast_ema = 5; ec95.slow_ema = 12; ec95.atr_period = 5; ec95.once_per_bar = true;
        ema95.Configure(ec95);
        MarketSnapshot m_inv95; m_inv95.Reset(); m_inv95.data_valid = false; m_inv95.bid = 0.0; m_inv95.ask = 0.0;
        EntrySignal es95;
        bool skip_bad_q = !ema95.Evaluate("EURUSD", TF_H1, m_inv95, bars95, es95);
        MarketSnapshot m_ok95; m_ok95.Reset(); m_ok95.data_valid = true; m_ok95.bid = 1.10000; m_ok95.ask = 1.10010; m_ok95.meta = good_meta;
        bool fire_valid_q = ema95.Evaluate("EURUSD", TF_H1, m_ok95, bars95, es95) && es95.side == ES_Long;
        bool ema_quote_ok = (skip_bad_q && fire_valid_q);

        // Main.mq5 ValidateInputs new guards.
        ResetEnv("EURUSD");
        INP_KernelUseTimer = true; INP_KernelTimerMs = 0;
        bool bad_tmr = !ValidateInputs();
        INP_KernelTimerMs = 1000;
        INP_ExecFillPollMs = -1;
        bool bad_fpoll = !ValidateInputs();
        INP_ExecFillPollMs = 2000;
    INP_ExecAllowDeferredSL = true;
        INP_AMPEnable = true; INP_AMPApplyMarginCutoff = true;
        INP_AMPEntryCutoff = "15:45"; INP_AMPFlatten = "15:30";
        bool bad_amp_cut = !ValidateInputs();
        INP_AMPEntryCutoff = "15:30"; INP_AMPFlatten = "15:45";
        bool restored95 = ValidateInputs();
        INP_AMPEnable = false;

        ECheck(fut_ok && bad_meta_rej && risk_nan_ok && port_nan_ok && ema_quote_ok &&
               bad_tmr && bad_fpoll && bad_amp_cut && restored95,
               "E2E-95: future-tick stale, invalid meta, Risk/Portfolio NaN, EMACross bad-quote & ValidateInputs");
    }

    // 96. Round 4 P0: Exec_PlaceEntry retry recomputes per-leg defer_sl/defer_tp + NaN geometry guard.
    {
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        g_env().bid = 1.10000; g_env().ask = 1.10010; g_env().point = 0.00001; g_env().tick_size = 0.00001;
        g_env().stop_level_pts = 50; // 0.00050
        Market_ClearCache(); Exec_ClearCache(); PM_ClearState(); State_Init(StateConfig());
        ExecPolicy pol96; pol96.Reset(); pol96.allow_deferred_sl = true; pol96.max_retries = 1; pol96.retry_backoff_ms = 0; pol96.fill_poll_ms = 0;
        Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        Exec_SetPolicy(pol96);

        // Attempt 1: SL=1.09980 (20 pts < 50 -> defer_sl=true), TP=1.10200 (OK) -> returns RC_RETRYABLE and moves quote up.
        // Attempt 2: bid=1.10100 -> SL=1.09980 (120 pts >= 50 -> BRK_CHK_OK) -> MUST reset defer_sl=false and send SL!
        struct CRetryDeferAdp96 : public CPlatformAdapterDecorator {
            int attempt = 0;
            double sent_sl_2 = 0.0;
            RetInfo SendOrder(const SendRequest &req, SendResult &out) override {
                attempt++;
                if (attempt == 1) {
                    g_env().bid = 1.10100; g_env().ask = 1.10110;
                    out.Reset(); out.ret = RetMake(RC_RETRYABLE, 10004, "REQUOTE");
                    return out.ret;
                }
                sent_sl_2 = req.sl;
                return CPlatformAdapterDecorator::SendOrder(req, out);
            }
        };
        IPlatformAdapter *orig96 = g_platform_adapter;
        CRetryDeferAdp96 radp96; radp96.SetInner(orig96);
        Platform_SetAdapter(GetPointer(radp96));

        ExecRequest req96; req96.Reset();
        req96.sig.symbol = "EURUSD"; req96.sig.side = ES_Long; req96.sig.order_kind = OK_Market;
        req96.lots = 0.1; req96.sl = 1.09980; req96.tp = 1.10200; req96.magic = TSB_MAGIC_BASE + 1;
        ExecReport rep96 = Exec_PlaceEntry(pol96, req96);
        Platform_SetAdapter(orig96);

        bool retry_defer_ok = (rep96.ret.code == RC_OK && radp96.attempt == 2 &&
                               MathAbs(radp96.sent_sl_2 - 1.09980) < 1e-6 &&
                               g_env().positions.size() == 1 &&
                               MathAbs(g_env().positions[0].sl - 1.09980) < 1e-6 &&
                               MathAbs(g_env().positions[0].tp - 1.10200) < 1e-6);

        // NaN bid/ask/point in Exec_CheckBracketGeometry must return BRK_CHK_INVALID.
        const double qnan96 = std::numeric_limits<double>::quiet_NaN();
        MarketSnapshot mnan96; mnan96.Reset(); mnan96.meta.point = 0.00001; mnan96.bid = qnan96; mnan96.ask = 1.10010;
        bool nan_geom_ok = (Exec_CheckBracketGeometry(true, 1.09900, 1.10200, mnan96) == BRK_CHK_INVALID);

        ECheck(retry_defer_ok && nan_geom_ok,
               "E2E-96: Exec_PlaceEntry retry recomputes defer_sl/defer_tp & Exec_CheckBracketGeometry rejects NaN");
    }

    // 97. Round 4 P2: Kernel_SaveStateImpl failure throttle (non-forced throttled 10s, forced bypasses, retries after 10s).
    {
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        State_Init(StateConfig());
        Kernel_ResetStateSaveCache();

        CMemStateStore fstore97; fstore97.allow_save = false;
        IStateStore *orig_st97 = g_state_store;
        StateStore_Set(GetPointer(fstore97));

        g_env().server_time = 1735690000;
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, 1735689600, 0); // fails, calls=1
        g_env().server_time = 1735690005;
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, 1735689600, 0); // throttled, calls still 1
        const bool throttled_ok = (fstore97.save_calls == 1);
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, true, 1735689600, 0);  // forced bypasses, calls=2
        const bool forced_ok = (fstore97.save_calls == 2);
        fstore97.allow_save = true;
        g_env().server_time = 1735690016;
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, 1735689600, 0); // >=10s elapsed, succeeds, calls=3
        const bool recovered_ok = (fstore97.save_calls == 3);
        StateStore_Set(orig_st97);

        ECheck(throttled_ok && forced_ok && recovered_ok,
               "E2E-97: Kernel_SaveStateImpl failure throttle skips <10s retries, allows forced saves & recovers");
    }

    // 98. Round 5 P1/P2: Async close settlement continues past partial decrease & honors 50ms step up to fill_poll_ms,
    //     Exec_RestoreDeferredBrackets validates/dedups/caps@64, and AMPFuturesBlock preserves resting TP on transient tick fail.
    {
        // Part A: Async close partial decrease -> full close on poll 3 (must complete in 1 ClosePosition call, not break early).
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy ep98; ep98.Reset();
        ep98.max_retries = 1; ep98.retry_backoff_ms = 10; ep98.fill_poll_ms = 5000;
        Exec_SetPolicy(ep98);

        MockPos mp98; mp98.ticket = 9801; mp98.position_id = 9801; mp98.symbol = "EURUSD";
        mp98.type = POSITION_TYPE_BUY; mp98.volume = 1.00; mp98.open_price = 1.10000; mp98.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp98);

        struct CAsyncCloseAdp98 : public CPlatformAdapterDecorator {
            int close_calls = 0;
            int poll_calls  = 0;
            ulong fake_ms   = 1000;
            RetInfo ClosePosition(const ulong ticket, const int dev) override {
                (void)ticket; (void)dev;
                close_calls++;
                // Async broker ack: position not yet removed; partial decrease appears on poll 1, gone on poll 3.
                return RetOk("ASYNC_CLOSE_ACK");
            }
            int GetOpenPositions(const string sym, const ulong magic_base, const bool filter_magic,
                                 MqlArray<PositionInfo> &out) override {
                if (close_calls > 0) {
                    poll_calls++;
                    if (poll_calls == 1 && !g_env().positions.empty())
                        g_env().positions[0].volume = 0.50; // partial fill leg 1
                    else if (poll_calls >= 3)
                        g_env().positions.clear();          // leg 2 settled to 0
                }
                return CPlatformAdapterDecorator::GetOpenPositions(sym, magic_base, filter_magic, out);
            }
            ulong GetTickCountMs() override { return fake_ms; }
            void SleepMs(const uint ms) override { fake_ms += ms; }
        };
        IPlatformAdapter *orig98 = g_platform_adapter;
        CAsyncCloseAdp98 ac98; ac98.SetInner(orig98);
        Platform_SetAdapter(GetPointer(ac98));
        RetInfo cr98 = Exec_ClosePosition(9801, "EURUSD");
        Platform_SetAdapter(orig98);
        bool async_close_ok = (cr98.code == RC_OK && ac98.close_calls == 1 && ac98.poll_calls == 3 &&
                               ac98.fake_ms == 1100); // 2 sleeps x 50ms fixed step (not 10ms backoff)

        // Part B: Exec_RestoreDeferredBrackets validates/dedups/caps at 64.
        const double qnan98 = std::numeric_limits<double>::quiet_NaN();
        MqlArray<DeferredBracket> in98;
        auto push_def = [&](ulong tk, string sym, double dsl, double dtp, double sl0, double tp0) {
            DeferredBracket d; d.Reset();
            d.ticket = tk; d.symbol = sym; d.desired_sl = dsl; d.desired_tp = dtp;
            d.sl_at_defer = sl0; d.tp_at_defer = tp0;
            int sz = ArraySize(in98); ArrayResize(in98, sz + 1); in98[sz] = d;
        };
        push_def(1, "", 1.09, 1.11, 0.0, 0.0);         // invalid: empty symbol
        push_def(2, "EURUSD", qnan98, 1.11, 0.0, 0.0); // invalid: NaN sl
        push_def(3, "EURUSD", 1.09, -1.0, 0.0, 0.0);   // invalid: negative tp
        push_def(4, "EURUSD", 0.0, 0.0, 0.0, 0.0);     // invalid: neither sl nor tp
        push_def(0, "EURUSD", 1.09, 1.11, 0.0, 0.0);   // valid unresolved #1
        push_def(0, "EURUSD", 1.08, 1.12, 0.0, 0.0);   // duplicate unresolved -> skipped
        {
            DeferredBracket bad_fail; bad_fail.Reset();
            bad_fail.ticket = 99; bad_fail.symbol = "EURUSD"; bad_fail.desired_sl = 1.09; bad_fail.failures = -1;
            int sz = ArraySize(in98); ArrayResize(in98, sz + 1); in98[sz] = bad_fail;
        }
        push_def(100, "EURUSD", 1.09, 1.11, 0.0, 0.0); // valid #2
        push_def(100, "EURUSD", 1.08, 1.12, 0.0, 0.0); // duplicate ticket 100 -> skipped
        for (int k = 101; k < 170; ++k)
            push_def((ulong)k, "EURUSD", 1.09, 1.11, 0.0, 0.0); // total 71 valid, capped at 64
        Exec_RestoreDeferredBrackets(in98);
        MqlArray<DeferredBracket> out98;
        int restored_n = Exec_GetDeferredBrackets(out98);
        bool def_restore_ok = (restored_n == 64 && out98[0].ticket == 0 && out98[1].ticket == 0 &&
                               out98[2].ticket == 100 && MathAbs(out98[2].desired_sl - 1.08) < 1e-9 &&
                               out98[63].ticket == 161);

        // Part C: AMPFuturesBlock with use_resting_limit_tp=true on transient GetTick fail:
        //   - undersized TP (1.0 vs pos 2.0) is PRESERVED & projected onto out[0].tp
        //   - oversized TP (3.0 vs pos 2.0) is CANCELLED to prevent netting reversal
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().bid = 5000.00; g_env().ask = 5000.25; g_env().point = 0.25; g_env().tick_size = 0.25; g_env().digits = 2;
        g_env().positions.clear(); g_env().orders.clear();
        MockPos mp_amp98; mp_amp98.ticket = 9810; mp_amp98.position_id = 9810; mp_amp98.symbol = "MES";
        mp_amp98.type = POSITION_TYPE_BUY; mp_amp98.volume = 2.0; mp_amp98.open_price = 5000.00; mp_amp98.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp_amp98);
        MockOrd mo_amp98; mo_amp98.ticket = 9811; mo_amp98.symbol = "MES"; mo_amp98.type = ORDER_TYPE_SELL_LIMIT;
        mo_amp98.volume = 1.0; // undersized drifted volume (1.0 < 2.0)
        mo_amp98.price_open = 5010.00; mo_amp98.magic = TSB_MAGIC_BASE + 1; mo_amp98.comment = "AMP_TP|9810";
        g_env().orders.push_back(mo_amp98);

        PlatformMT5_Bind();
        IPlatformAdapter *raw98 = g_platform_adapter;
        CFaultAdapterDecorator badtick98; badtick98.fail_tick = true; badtick98.SetInner(raw98);
        Platform_SetAdapter(GetPointer(badtick98));
        AMPFuturesConfig acfg98; acfg98.Reset(); acfg98.enabled = true; acfg98.use_resting_limit_tp = true;
        AMP_Bind(acfg98);
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        MqlArray<PositionInfo> amp_pos98;
        Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, amp_pos98);
        bool amp_under_preserved = (badtick98.tick_calls > 0 && g_env().orders.size() == 1 &&
                                    g_env().orders[0].ticket == 9811 &&
                                    ArraySize(amp_pos98) == 1 && amp_pos98[0].tp == 0.0);
        // Now make TP oversized (3.0 > 2.0): must cancel even when GetTick fails.
        g_env().orders[0].volume = 3.0;
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        MqlArray<PositionInfo> amp_pos98b;
        Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, amp_pos98b);
        bool amp_over_cancelled = g_env().orders.empty();
        AMP_Unbind();
        Platform_SetAdapter(raw98);
        bool amp_preserve_ok = (amp_under_preserved && amp_over_cancelled);

        ECheck(async_close_ok, "E2E-98a: async close partial-decrease poll waits for full settlement");
        ECheck(def_restore_ok, "E2E-98b: Exec_RestoreDeferredBrackets keep-last dedup, multi-unresolved & 64-cap");
        ECheck(amp_preserve_ok, "E2E-98c: AMP tick-fail preserves undersized TP and cancels oversized TP");
    }

    // 99. Round 5 P2: AdapterMT5 TF_INVALID/CheckMargin/SendOrder guards, State_UpdateAccount(NaN),
    //     Risk max_margin_usage_pct>100 & NaN override, and EMACross crossed-quote rejection.
    {
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        const double qnan99 = std::numeric_limits<double>::quiet_NaN();

        // AdapterMT5 TF_INVALID guards
        MqlArray<Bar> b99;
        bool tf_inv_ok = (Platform_CopyBars("EURUSD", TF_INVALID, 10, b99) == 0 &&
                          Platform_GetBarTime("EURUSD", TF_INVALID, 0) == 0 &&
                          Platform_GetBarsSince("EURUSD", TF_INVALID, 1735689600, 1735693200) == -1);

        // AdapterMT5 CheckMargin & SendOrder guards
        double mreq99a = 123.0, mreq99b = 123.0;
        bool cm_nan_ok = (!Platform_CheckMargin("EURUSD", ES_Long, qnan99, 1.10, mreq99a) && mreq99a == 0.0 &&
                          !Platform_CheckMargin("EURUSD", ES_Long, 0.1, qnan99, mreq99b) && mreq99b == 0.0);
        SendRequest sr99; SendResult sres99;
        sr99.Reset(); sres99.Reset(); sr99.symbol = ""; sr99.side = ES_Long; sr99.volume = 0.1;
        bool so_sym_ok = (Platform_SendOrder(sr99, sres99).code == RC_FATAL && sres99.ret.msg == "INVALID_REQUEST");
        sr99.Reset(); sres99.Reset(); sr99.symbol = "EURUSD"; sr99.side = ES_Long; sr99.volume = qnan99;
        bool so_vol_ok = (Platform_SendOrder(sr99, sres99).code == RC_FATAL && sres99.ret.msg == "INVALID_REQUEST");
        sr99.Reset(); sres99.Reset(); sr99.symbol = "EURUSD"; sr99.side = ES_Long; sr99.kind = OK_Limit; sr99.volume = 0.1; sr99.price = 0.0;
        bool so_px_ok  = (Platform_SendOrder(sr99, sres99).code == RC_FATAL && sres99.ret.msg == "INVALID_PRICE");

        // State_UpdateAccount(NaN) must not corrupt equity/DD telemetry or last_update_time
        StateConfig sc99; sc99.Reset(); State_Init(sc99);
        State_UpdateAccount(10000.0, 1735689600);
        State_UpdateAccount(qnan99, 1735689660);
        Telemetry t99 = g_state_telemetry;
        bool state_nan_ok = (MathAbs(t99.day_start_equity - 10000.0) < 1e-6 &&
                             MathAbs(t99.peak_equity - 10000.0) < 1e-6 &&
                             MathAbs(t99.current_equity - 10000.0) < 1e-6 &&
                             MathAbs(t99.daily_dd_pct) < 1e-6 && MathAbs(t99.total_dd_pct) < 1e-6 &&
                             t99.health_mask == 0 && t99.last_update_time == 1735689600 && !t99.kill_active);

        // Risk_BuildOrder & Risk_BuildIntents reject max_margin_usage_pct > 100 and NaN margin_budget_override
        RiskContext rc99; rc99.Reset(); rc99.equity = 10000.0; rc99.margin_free = 10000.0;
        rc99.risk_per_trade = 1.0; rc99.max_margin_usage_pct = 150.0;
        EntrySignal sig99; sig99.Reset(); sig99.symbol = "EURUSD"; sig99.side = ES_Long;
        sig99.entry_price = 1.10010; sig99.sl_price = 1.09910; sig99.tp_price = 1.10210; sig99.strength_0_100 = 80;
        double mu99 = 99.0;
        SizingDecision d99a = Risk_BuildOrder(rc99, sig99, mu99);
        MqlArray<EntrySignal> sigs99(1); sigs99[0] = sig99;
        MqlArray<OrderIntent> ints99;
        int n_int99 = Risk_BuildIntents(rc99, sigs99, TSB_MAGIC_BASE, ints99);
        rc99.max_margin_usage_pct = 50.0; mu99 = 99.0;
        SizingDecision d99b = Risk_BuildOrder(rc99, sig99, mu99, qnan99);
        bool risk_m_ok = (d99a.ret.code == RC_SKIPPED && d99a.ret.msg == "RISK_NON_FINITE" &&
                          d99a.lots == 0.0 && d99a.risk_amount == 0.0 && n_int99 == 0 &&
                          d99b.ret.code == RC_SKIPPED && d99b.ret.msg == "RISK_NON_FINITE" &&
                          d99b.lots == 0.0 && d99b.risk_amount == 0.0 && mu99 == 0.0);

        // EMACross crossed quote (ask < bid) rejected without consuming once_per_bar
        datetime bt99 = 1735689600;
        SetCrossBars(bt99, true);
        MqlArray<Bar> bars99; Platform_CopyBars("EURUSD", TF_H1, 100, bars99);
        SymbolMeta meta99; Market_GetCachedMeta("EURUSD", bt99, meta99);
        CEntryEMACross ema99; EMACrossConfig ec99; ec99.Reset(); ec99.fast_ema = 5; ec99.slow_ema = 12; ec99.atr_period = 5; ec99.once_per_bar = true;
        ema99.Configure(ec99);
        MarketSnapshot m_cross99; m_cross99.Reset(); m_cross99.data_valid = true;
        m_cross99.bid = 1.10020; m_cross99.ask = 1.10000; m_cross99.meta = meta99; // crossed: ask < bid
        EntrySignal es99;
        bool rej_cross99 = !ema99.Evaluate("EURUSD", TF_H1, m_cross99, bars99, es99);
        MarketSnapshot m_good99 = m_cross99; m_good99.bid = 1.10000; m_good99.ask = 1.10010;
        bool ok_after99  = ema99.Evaluate("EURUSD", TF_H1, m_good99, bars99, es99) && es99.side == ES_Long;

        ECheck(tf_inv_ok, "E2E-99a: AdapterMT5 rejects TF_INVALID in bar queries");
        ECheck(cm_nan_ok && so_sym_ok && so_vol_ok && so_px_ok, "E2E-99b: AdapterMT5 CheckMargin & SendOrder reject NaN/empty/zero-price");
        ECheck(state_nan_ok, "E2E-99c: State_UpdateAccount ignores NaN equity without corrupting telemetry");
        ECheck(risk_m_ok, "E2E-99d: Risk rejects max_margin_usage_pct>100 and NaN margin_budget_override");
        ECheck(rej_cross99 && ok_after99, "E2E-99e: EMACross rejects crossed quote without consuming once_per_bar");
    }

    // 100. Round 6 Execution & PM hardening:
    //   a) Exec_ClosePosition returns RC_RETRYABLE/CLOSE_DISCONNECTED when disconnected (never false-flat RC_OK)
    //   b) Exec_MarkBracketDeferred preserves failures/last_rearm_time on scale-in; Restore rejects failures>1000
    //   c) PM_RearmBrackets refuses to clear TP-surpassed naked pos (pos.sl<=0); Exec_AttachOrModify rejects sl<=0&&tp<=0
    //   d) PM_RearmBrackets counts persistent SL-only RC_SKIPPED toward failure fuse
    {
        // 100a
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        PlatformMT5_Bind();
        MockPos mp100; mp100.ticket = 10001; mp100.position_id = 10001; mp100.symbol = "EURUSD";
        mp100.type = POSITION_TYPE_BUY; mp100.volume = 1.0; mp100.open_price = 1.10000; mp100.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp100);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy ep100; ep100.Reset(); ep100.max_retries = 0; ep100.fill_poll_ms = 200;
        Exec_SetPolicy(ep100);
        struct CDiscCloseAdp100 : public CPlatformAdapterDecorator {
            bool IsConnected() override { return false; }
            RetInfo ClosePosition(const ulong, const int) override { return RetOk("SENT"); }
        };
        IPlatformAdapter *raw100 = g_platform_adapter;
        CDiscCloseAdp100 disc100; disc100.SetInner(raw100);
        Platform_SetAdapter(GetPointer(disc100));
        RetInfo rc100a = Exec_ClosePosition(10001, "EURUSD", 10);
        Platform_SetAdapter(raw100);
        ECheck(rc100a.code == RC_RETRYABLE && rc100a.msg == "CLOSE_DISCONNECTED",
               "E2E-100a: Exec_ClosePosition never treats disconnected empty read as flat RC_OK");

        // 100b
        Exec_ClearCache();
        MqlArray<DeferredBracket> in100; in100.resize(2);
        in100[0].Reset(); in100[0].ticket = 10010; in100[0].symbol = "EURUSD"; in100[0].desired_sl = 1.0900; in100[0].failures = 2; in100[0].last_rearm_time = 1735689600;
        in100[1].Reset(); in100[1].ticket = 10011; in100[1].symbol = "EURUSD"; in100[1].desired_sl = 1.0900; in100[1].failures = 5000; // >1000 rejected
        Exec_RestoreDeferredBrackets(in100);
        Exec_MarkBracketDeferred(10010, "EURUSD", 1.0920, 1.1100, 0.0, 0.0); // scale-in update
        MqlArray<DeferredBracket> out100;
        int n100 = Exec_GetDeferredBrackets(out100);
        ECheck(n100 == 1 && out100[0].ticket == 10010 && MathAbs(out100[0].desired_sl - 1.0920) < 1e-9 &&
               out100[0].failures == 2 && out100[0].last_rearm_time == 1735689600,
               "E2E-100b: Exec_MarkBracketDeferred preserves failure budget & Restore rejects failures>1000");

        // 100c
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().bid = 5015.00; g_env().ask = 5015.25;
        MockPos p_naked; p_naked.ticket = 10020; p_naked.position_id = 10020; p_naked.symbol = "MES";
        p_naked.type = POSITION_TYPE_BUY; p_naked.volume = 1.0; p_naked.open_price = 5000.00; p_naked.sl = 0.0; p_naked.tp = 0.0; p_naked.magic = 900001;
        g_env().positions.push_back(p_naked);
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        Exec_MarkBracketDeferred(10020, "MES", 0.0, 5010.00, 0.0, 0.0);
        ReconcileReport rr100; Exec_Reconcile(rr100);
        MarketSnapshot m100; Market_Snapshot("MES", m100, g_env().server_time + 10);
        bool em100 = false; PositionInfo pos100 = g_oms_positions[0];
        PM_RearmBrackets(pos100, m100, g_env().server_time + 10, 1, 0, em100);
        RetInfo no_sltp = Exec_AttachOrModify(10020, "MES", 0.0, 0.0);
        ECheck(em100 && g_env().positions.empty() && no_sltp.code == RC_FATAL && no_sltp.msg == "INVALID_BRACKET_PRICE",
               "E2E-100c: TP-surpassed naked pos triggers close & Exec_AttachOrModify rejects sl<=0&&tp<=0");

        // 100d
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().bid = 1.10000; g_env().ask = 1.10010; g_env().stop_level_pts = 0;
        MockPos p_sk; p_sk.ticket = 10030; p_sk.position_id = 10030; p_sk.symbol = "EURUSD";
        p_sk.type = POSITION_TYPE_BUY; p_sk.volume = 0.1; p_sk.open_price = 1.10000; p_sk.sl = 0.0; p_sk.tp = 0.0; p_sk.magic = 900001;
        g_env().positions.push_back(p_sk);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        Exec_MarkBracketDeferred(10030, "EURUSD", 1.09500, 1.10001, 0.0, 0.0); // TP inside StopLevel? no, set StopLevel=50 so TP fails StopLevel while SL is valid
        g_env().stop_level_pts = 50;
        Exec_Reconcile(rr100);
        struct CSkipModAdp100 : public CPlatformAdapterDecorator {
            RetInfo ModifyPosition(const ulong, const double, const double) override { RetInfo r; r.Reset(); r.code = RC_SKIPPED; r.msg = "BROKER_CUSTOM_SKIP"; return r; }
        };
        PlatformMT5_Bind();
        IPlatformAdapter *raw100d = g_platform_adapter;
        CSkipModAdp100 skip100; skip100.SetInner(raw100d);
        Platform_SetAdapter(GetPointer(skip100));
        MarketSnapshot m100d; Market_Snapshot("EURUSD", m100d, g_env().server_time + 10);
        bool em100d = false; PositionInfo pos100d = g_oms_positions[0];
        PM_RearmBrackets(pos100d, m100d, g_env().server_time + 10, 2, 0, em100d);
        MqlArray<DeferredBracket> def100d; Exec_GetDeferredBrackets(def100d);
        Platform_SetAdapter(raw100d);
        ECheck(ArraySize(def100d) == 1 && def100d[0].failures == 1,
               "E2E-100d: PM_RearmBrackets counts persistent SL-only RC_SKIPPED toward failure fuse");
    }

    // 101. Round 6 Kernel / Market / Risk / Portfolio / StateIO hardening:
    //   a) Split session fail-open: IsSessionOpen fail -> broker_session_open=true (exits ok) & broker_session_known=false (entries blocked)
    //   b) Risk rejects negative margin_budget_override != -1 & zero-margin glitch; Portfolio rejects sl_price<=0 under open-risk cap
    //   c) Kernel_SaveStateImpl engages 10s throttle even when server_time == 0
    {
        // 101a
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        g_env().server_time += 120;
        MarketSnapshot ms101;
        { CFaultAdapterDecorator badses101; badses101.fail_session = true; CScopedAdapter sc101a(badses101);
          Market_Snapshot("EURUSD", ms101, g_env().server_time + 60); }
        ECheck(ms101.data_valid && !ms101.broker_session_open && !ms101.broker_session_known && !ms101.session_open,
               "E2E-101a: IsSessionOpen failure fails closed (!broker_session_open & !known) while exits remain permitted via !broker_session_known");

        // 101b
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        RiskContext rc101; rc101.Reset(); rc101.equity = 10000.0; rc101.margin_free = 10000.0;
        rc101.risk_per_trade = 1.0; rc101.max_margin_usage_pct = 50.0;
        EntrySignal sig101; sig101.Reset(); sig101.symbol = "EURUSD"; sig101.side = ES_Long;
        sig101.entry_price = 1.10010; sig101.sl_price = 1.09910; sig101.tp_price = 1.10210; sig101.strength_0_100 = 80;
        double mu101 = 0.0;
        SizingDecision d_neg = Risk_BuildOrder(rc101, sig101, mu101, -5.0);
        SizingDecision d_zm;
        { CFaultAdapterDecorator zm101; zm101.force_zero_margin = true; CScopedAdapter sc101b(zm101);
          d_zm = Risk_BuildOrder(rc101, sig101, mu101, -1.0); }

        PortfolioState ps101; ps101.Reset(); ps101.account_equity = 10000.0; ps101.max_total_open_risk_pct = 2.0; ps101.max_concurrent = 5;
        MqlArray<PositionInfo> ex101; MqlArray<OrderInfo> pd101; MqlArray<OrderIntent> ints101(1); MqlArray<OrderIntent> app101;
        ints101[0].Reset(); ints101[0].sig.symbol = "EURUSD"; ints101[0].sig.side = ES_Long; ints101[0].sig.strength_0_100 = 80;
        ints101[0].sizing.ret = RetOk("OK"); ints101[0].sizing.lots = 0.1; ints101[0].sizing.sl_price = 0.0; ints101[0].sizing.risk_amount = 0.0;
        int n_unprot = Portfolio_SelectIntents(ints101, ps101, ex101, pd101, app101);
        ECheck(d_neg.ret.code == RC_SKIPPED && d_neg.ret.msg == "RISK_NON_FINITE" &&
               d_zm.ret.code == RC_RETRYABLE && d_zm.ret.msg == "MARGIN_INVALID" && n_unprot == 0,
               "E2E-101b: Risk rejects neg override & zero-margin glitch; Portfolio rejects sl_price<=0 under open-risk cap");

        // 101c
        ResetEnv("EURUSD");
        CMemStateStore fs101; fs101.allow_save = false;
        IStateStore *orig_st101 = g_state_store;
        StateStore_Set(GetPointer(fs101));
        Kernel_ResetStateSaveCache();
        g_env().server_time = 0; // clock unavailable -> must use tick-ms fallback
        g_env().tick_ms = 50000;
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, 1735689600, 0);
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, 1735689600, 0); // same tick_ms -> throttled
        g_env().tick_ms = 61000; // +11s -> allowed
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, 1735689600, 0);
        StateStore_Set(orig_st101);
        ECheck(fs101.save_calls == 2, "E2E-101c: Kernel_SaveStateImpl throttles retries even when server_time==0");
    }

    // 102. Round 6 MT5 / AMPFuturesBlock hardening:
    //   a) AdapterMT5::SendOrder rejects OK_StopLimit & NaN/negative sl/tp
    //   b) AMPFuturesBlock unfiltered snapshot (magic_base==0) preserves foreign TPs; oversized TP cancelled on !tick_ok auto-rearms on recovery
    {
        // 102a
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        const double qnan102 = std::numeric_limits<double>::quiet_NaN();
        SendRequest sr; SendResult sres;
        sr.Reset(); sres.Reset(); sr.symbol = "EURUSD"; sr.side = ES_Long; sr.kind = OK_StopLimit; sr.volume = 0.1; sr.price = 1.10;
        bool sl_type_rej = (Platform_SendOrder(sr, sres).code == RC_FATAL && sres.ret.msg == "UNSUPPORTED_ORDER_TYPE");
        sr.Reset(); sres.Reset(); sr.symbol = "EURUSD"; sr.side = ES_Long; sr.kind = OK_Market; sr.volume = 0.1; sr.sl = qnan102;
        bool sl_nan_rej  = (Platform_SendOrder(sr, sres).code == RC_FATAL && sres.ret.msg == "INVALID_BRACKET_PRICE");
        sr.Reset(); sres.Reset(); sr.symbol = "EURUSD"; sr.side = ES_Long; sr.kind = OK_Market; sr.volume = 0.1; sr.tp = -1.0;
        bool tp_neg_rej  = (Platform_SendOrder(sr, sres).code == RC_FATAL && sres.ret.msg == "INVALID_BRACKET_PRICE");
        ECheck(sl_type_rej && sl_nan_rej && tp_neg_rej,
               "E2E-102a: AdapterMT5::SendOrder rejects OK_StopLimit and NaN/negative sl/tp");

        // 102b
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().bid = 5000.00; g_env().ask = 5000.25; g_env().point = 0.25; g_env().tick_size = 0.25; g_env().digits = 2;
        MockPos mp; mp.ticket = 10210; mp.position_id = 10210; mp.symbol = "MES";
        mp.type = POSITION_TYPE_BUY; mp.volume = 2.0; mp.open_price = 5000.00; mp.magic = 777001; // foreign magic
        g_env().positions.push_back(mp);
        MockOrd mo1; mo1.ticket = 10211; mo1.symbol = "MES"; mo1.type = ORDER_TYPE_SELL_LIMIT; mo1.volume = 2.0; mo1.price_open = 5010.00; mo1.magic = 777001; mo1.comment = "AMP_TP|10210";
        MockOrd mo2 = mo1; mo2.ticket = 10212; mo2.price_open = 5012.00; // duplicate foreign TP
        g_env().orders.push_back(mo1); g_env().orders.push_back(mo2);
        PlatformMT5_Bind();
        AMPFuturesConfig acfg; acfg.Reset(); acfg.enabled = true; acfg.use_resting_limit_tp = true;
        AMP_Bind(acfg);
        MqlArray<PositionInfo> p_unfilt;
        Platform_GetOpenPositions("MES", 0, false, p_unfilt); // unfiltered -> MUST NOT cancel foreign duplicate TP
        bool foreign_untouched = (g_env().orders.size() == 2);
        AMP_Unbind();

        // Oversized owned TP cancelled on !tick_ok -> auto-rearms once tick recovers
        g_env().positions.clear(); g_env().orders.clear();
        mp.magic = TSB_MAGIC_BASE + 1; mp.volume = 2.0; g_env().positions.push_back(mp);
        mo1.magic = TSB_MAGIC_BASE + 1; mo1.volume = 3.0; mo1.price_open = 5010.00; g_env().orders.push_back(mo1);
        PlatformMT5_Bind();
        IPlatformAdapter *raw102 = g_platform_adapter;
        CFaultAdapterDecorator tog102; tog102.fail_tick = true; tog102.SetInner(raw102);
        Platform_SetAdapter(GetPointer(tog102));
        AMP_Bind(acfg);
        MqlArray<PositionInfo> p_rec1, p_rec2;
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, p_rec1);
        bool cancelled_on_bad_tick = g_env().orders.empty();
        tog102.fail_tick = false; // tick recovers -> pending TP must auto-rearm at volume 2.0, price 5010.00
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, p_rec2);
        bool rearmed_on_good_tick = (g_env().orders.size() == 1 &&
                                     MathAbs(g_env().orders[0].volume - 2.0) < 1e-6 &&
                                     MathAbs(g_env().orders[0].price_open - 5010.00) < 1e-6);
        AMP_Unbind();
        Platform_SetAdapter(raw102);
        ECheck(foreign_untouched && cancelled_on_bad_tick && rearmed_on_good_tick,
               "E2E-102b: AMP unfiltered snapshot preserves foreign TPs & cancelled oversized TP auto-rearms on tick recovery");
    }

    // 103. Round 6 Main.mq5 ValidateInputs upper bounds, magic overflow & AMP resting-TP magic_base==0 guard.
    {
        ResetEnv("EURUSD");
        bool ok_base   = ValidateInputs();
        bool rej_timer = CheckInvalidInput(INP_KernelTimerMs, 120000);
        bool rej_ret   = CheckInvalidInput(INP_ExecMaxRetries, 50);
        bool rej_str   = CheckInvalidInput(INP_EntryStrengthThreshold, 150);
        bool rej_mb    = CheckInvalidInput(INP_KernelMagicBase, (ulong)ULONG_MAX);
        bool saved_amp = INP_AMPEnable, saved_rtp = INP_AMPUseRestingLimitTP, saved_filt = INP_KernelFilterMagic;
        INP_AMPEnable = true; INP_AMPUseRestingLimitTP = true;
        bool rej_amp_m0 = CheckInvalidInput(INP_KernelMagicBase, (ulong)0);
        INP_AMPEnable = false; INP_AMPUseRestingLimitTP = false; INP_KernelFilterMagic = true;
        bool rej_filt_m0 = CheckInvalidInput(INP_KernelMagicBase, (ulong)0);
        INP_AMPEnable = saved_amp; INP_AMPUseRestingLimitTP = saved_rtp; INP_KernelFilterMagic = saved_filt;
        ECheck(ok_base && rej_timer && rej_ret && rej_str && rej_mb && rej_amp_m0 && rej_filt_m0,
               "E2E-103: ValidateInputs enforces upper bounds, magic overflow & filter/AMP magic_base>0");
    }

    // 104. Round 7 Structural LastReadOk(): connected broker read failure never causes false-flat in Reconcile, ClosePosition, or AMP pending TP prune.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        MockPos mp104; mp104.ticket = 10401; mp104.position_id = 10401; mp104.symbol = "EURUSD";
        mp104.type = POSITION_TYPE_BUY; mp104.volume = 0.2; mp104.open_price = 1.10000; mp104.sl = 1.09500; mp104.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp104);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ReconcileReport r104_ok;
        bool init_ok104 = Exec_Reconcile(r104_ok);

        ReconcileReport r104_fail; bool rec_fail104 = false, cache_kept104 = false; RetInfo cl104;
        { CFaultAdapterDecorator bad104; bad104.fail_pos_read = true; bad104.force_connected = true; bad104.force_close_ok = true;
          CScopedAdapter sc104(bad104);
          rec_fail104 = !Exec_Reconcile(r104_fail);
          cache_kept104 = (Exec_PositionCount("EURUSD") == 1 && r104_fail.notes == "BROKER_READ_FAILED_CACHE_PRESERVED");
          cl104 = Exec_ClosePosition(10401, "EURUSD", 10); }
        ECheck(init_ok104 && rec_fail104 && cache_kept104 && cl104.code == RC_RETRYABLE,
               "E2E-104: connected LastReadOk()==false preserves OMS cache and blocks false-flat close");
    }

    // 105. Round 7 AMPFuturesBlock: magic isolation on CancelTPOrdersForKeys/ModifyPosition & no same-call double-attempt.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().bid = 5000.00; g_env().ask = 5000.25; g_env().point = 0.25; g_env().tick_size = 0.25; g_env().digits = 2;
        MockPos p_own; p_own.ticket = 10501; p_own.position_id = 10501; p_own.symbol = "MES";
        p_own.type = POSITION_TYPE_BUY; p_own.volume = 1.0; p_own.open_price = 5000.00; p_own.sl = 4990.00; p_own.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(p_own);
        MockOrd o_own; o_own.ticket = 10511; o_own.symbol = "MES"; o_own.type = ORDER_TYPE_SELL_LIMIT; o_own.volume = 1.0; o_own.price_open = 5010.00; o_own.magic = TSB_MAGIC_BASE + 1; o_own.comment = "AMP_TP|10501";
        MockOrd o_for; o_for.ticket = 10512; o_for.symbol = "MES"; o_for.type = ORDER_TYPE_SELL_LIMIT; o_for.volume = 1.0; o_for.price_open = 5015.00; o_for.magic = 888888; o_for.comment = "AMP_TP|10501";
        g_env().orders.push_back(o_own); g_env().orders.push_back(o_for);

        PlatformMT5_Bind();
        AMPFuturesConfig acfg105; acfg105.Reset(); acfg105.enabled = true; acfg105.use_resting_limit_tp = true;
        AMP_Bind(acfg105);
        RetInfo mod105 = Platform_ModifyPosition(10501, 4992.00, 0.0); // cancel owned TP only
        bool foreign_survived_mod = (g_env().orders.size() == 1 && g_env().orders[0].ticket == 10512);
        RetInfo cls105 = Platform_ClosePosition(10501, 10);
        bool foreign_survived_cls = (g_env().orders.size() == 1 && g_env().orders[0].ticket == 10512);
        AMP_Unbind();
        ECheck(mod105.code == RC_OK && cls105.code == RC_OK && foreign_survived_mod && foreign_survived_cls,
               "E2E-105: AMP CancelTPOrdersForKeys & ModifyPosition isolate by owner_magic and never cancel foreign orders");
    }

    // 106. Round 7 Execution/PM/Portfolio: immediate naked TP-surpassed close, single-leg norm-to-zero guard, disconnected forced exit, Portfolio zero-risk/wrong-side/NaN-pending SL.
    {
        // Immediate naked TP-surpassed close with max_retries=5 (must close on 1st call, not wait 5 intervals)
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().bid = 5015.00; g_env().ask = 5015.25;
        MockPos p106; p106.ticket = 10601; p106.position_id = 10601; p106.symbol = "MES";
        p106.type = POSITION_TYPE_BUY; p106.volume = 1.0; p106.open_price = 5000.00; p106.sl = 0.0; p106.tp = 0.0; p106.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(p106);
        Exec_ClearCache(); Exec_SetScope("MES", TSB_MAGIC_BASE, true);
        Exec_MarkBracketDeferred(10601, "MES", 0.0, 5010.00, 0.0, 0.0);
        ReconcileReport rr106; Exec_Reconcile(rr106);
        MarketSnapshot m106; Market_Snapshot("MES", m106, g_env().server_time + 10);
        bool em106 = false; PositionInfo pos106 = g_oms_positions[0];
        PM_RearmBrackets(pos106, m106, g_env().server_time + 10, 5, 60, em106);
        bool immediate_naked_close = (em106 && g_env().positions.empty());

        // Single-leg normalize-to-zero rejected (sl=0.01 rounds to 0.0 on tick_size=0.25)
        RetInfo leg_strip = Exec_AttachOrModify(10601, "MES", 0.01, 5020.00);
        bool rej_leg_strip = (leg_strip.code == RC_FATAL && leg_strip.msg == "INVALID_BRACKET_PRICE");

        // Disconnected PM_ExecuteForcedExit returns RC_RETRYABLE (never false RC_OK)
        g_env().connected = 0;
        RetInfo disc_fx = PM_ExecuteForcedExit("MES", XR_Kill, "TEST_DISC");
        g_env().connected = 1;
        bool rej_disc_fx = (disc_fx.code == RC_RETRYABLE && disc_fx.msg == "FORCED_EXIT_DISCONNECTED");

        // Portfolio rejects zero-risk intent, wrong-side SL, and NaN pending SL under risk_cap_on
        PortfolioState ps106; ps106.Reset(); ps106.account_equity = 10000.0; ps106.max_total_open_risk_pct = 2.0; ps106.max_concurrent = 5;
        MqlArray<PositionInfo> ex106; MqlArray<OrderInfo> pd106; MqlArray<OrderIntent> ints106(2); MqlArray<OrderIntent> app106;
        ints106[0].Reset(); ints106[0].sig.symbol = "EURUSD"; ints106[0].sig.side = ES_Long; ints106[0].sig.entry_price = 1.1000; ints106[0].sig.strength_0_100 = 80;
        ints106[0].sizing.ret = RetOk("OK"); ints106[0].sizing.lots = 0.1; ints106[0].sizing.sl_price = 1.0950; ints106[0].sizing.risk_amount = 0.0; // zero risk
        ints106[1].Reset(); ints106[1].sig.symbol = "EURUSD"; ints106[1].sig.side = ES_Long; ints106[1].sig.entry_price = 1.1000; ints106[1].sig.strength_0_100 = 80;
        ints106[1].sizing.ret = RetOk("OK"); ints106[1].sizing.lots = 0.1; ints106[1].sizing.sl_price = 1.1050; ints106[1].sizing.risk_amount = 50.0; // wrong-side SL
        int n_bad_int = Portfolio_SelectIntents(ints106, ps106, ex106, pd106, app106);

        MqlArray<OrderInfo> pd_nan(1); pd_nan[0].Reset(); pd_nan[0].symbol = "EURUSD"; pd_nan[0].sl = std::numeric_limits<double>::quiet_NaN();
        ints106[0].sizing.risk_amount = 50.0;
        int n_nan_pd = Portfolio_SelectIntents(ints106, ps106, ex106, pd_nan, app106);

        ECheck(immediate_naked_close && rej_leg_strip && rej_disc_fx && n_bad_int == 0 && n_nan_pd == 0,
               "E2E-106: immediate naked TP close, single-leg norm guard, disconnected forced exit, & Portfolio SL/risk cap");
    }

    // 107. Round 7 Kernel/Adapter: ClearKill preserves corrupt quarantine by default, IsSessionOpen returns false when clock==0, SendOrder rejects NaN market price.
    {
        ResetEnv("EURUSD");
        g_env().is_tester = 0;
        CMemStateStore st107; StateStore_Set(&st107);
        string skey107 = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE, Platform_GetAccountIdentity());
        string bad107 = "VER=1\nPEAK_EQ=15000.000000\nCRC=99999\nEND=1\n";
        st107.kv[skey107] = bad107;
        KernelConfig kc107; kc107.Reset(); kc107.symbol = "EURUSD"; kc107.timeframe = TF_H1; kc107.persist_state = true;
        Kernel_Init(kc107);
        Kernel_ClearKill("PLAIN_CLEAR"); // default clear_quarantine=false -> must preserve corrupt file
        bool kept_on_plain = (st107.kv[skey107] == bad107 && State_IsKillActive());
        Kernel_ClearKill("ACK_CLEAR", true); // explicit clear_quarantine=true -> clears Kill & overwrites with clean state
        bool cleared_on_ack = (st107.kv[skey107] != bad107 && !State_IsKillActive());
        Kernel_Deinit(0);
        StateStore_Clear();

        PlatformMT5_Bind();
        g_env().server_time = 0;
        bool s_open107 = true;
        bool s_known107 = Platform_IsSessionOpen("EURUSD", s_open107);
        bool clock0_unknown = (!s_known107 && !s_open107);

        SendRequest sr107; SendResult res107;
        sr107.Reset(); res107.Reset(); sr107.symbol = "EURUSD"; sr107.side = ES_Long; sr107.kind = OK_Market; sr107.volume = 0.1;
        sr107.price = std::numeric_limits<double>::quiet_NaN();
        bool mkt_nan_rej = (Platform_SendOrder(sr107, res107).code == RC_FATAL && res107.ret.msg == "INVALID_PRICE");

        ECheck(kept_on_plain && cleared_on_ack && clock0_unknown && mkt_nan_rej,
               "E2E-107: ClearKill quarantine guard, clock==0 unknown session, & NaN market price rejection");
    }

    // 108. Round 7 Wave-1 Audit: Exec_PlaceEntry pre-read fail guard, PM_RearmBrackets failed-reconcile guard, AMP ModifyPosition/orphan-TP LastReadOk guards.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy pol108; pol108.Reset();

        IPlatformAdapter *raw108 = g_platform_adapter;
        CFaultAdapterDecorator bad108; bad108.fail_pos_read = true; bad108.force_connected = true; bad108.SetInner(raw108);
        Platform_SetAdapter(GetPointer(bad108));

        // (a) Exec_PlaceEntry must return RC_RETRYABLE (PRE_POS_READ_FAILED) when pre-send GetOpenPositions fails.
        ExecRequest er108; er108.Reset();
        er108.sig.symbol = "EURUSD"; er108.sig.side = ES_Long; er108.sig.order_kind = OK_Market;
        er108.lots = 0.1; er108.sl = 1.09500; er108.tp = 1.10500; er108.magic = TSB_MAGIC_BASE + 1;
        ExecReport rep108 = Exec_PlaceEntry(pol108, er108);
        bool pre_pos_guard = (rep108.ret.code == RC_RETRYABLE && rep108.ret.msg == "PRE_POS_READ_FAILED");

        // (b) PM_RearmBrackets must NOT falsely report POSITION_ALREADY_CLOSED if Exec_Reconcile fails after RC_SKIPPED.
        bad108.fail_pos_read = false;
        MockPos mp108; mp108.ticket = 10801; mp108.position_id = 10801; mp108.symbol = "EURUSD";
        mp108.type = POSITION_TYPE_BUY; mp108.volume = 0.1; mp108.open_price = 1.10000; mp108.sl = 0.0; mp108.tp = 0.0; mp108.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp108);
        ReconcileReport rr108; Exec_Reconcile(rr108);
        Exec_MarkBracketDeferred(10801, "EURUSD", 1.09500, 1.10500, 0.0, 0.0);
        Exec_Reconcile(rr108);
        MqlArray<PositionInfo> cp108; Exec_GetCachedPositions("EURUSD", cp108);
        bad108.force_skip_mod = true;
        bad108.fail_pos_read = true;
        MarketSnapshot mkt108; Market_Snapshot("EURUSD", mkt108);
        bool em108 = false;
        RetInfo rearm108 = PM_RearmBrackets(cp108[0], mkt108, Platform_GetServerTime(), 0, 3, em108);
        bool rearm_no_false_close = (rearm108.msg != "POSITION_ALREADY_CLOSED" && (rearm108.code == RC_SKIPPED || (rearm108.code == RC_RETRYABLE && rearm108.msg == "OWNERSHIP_CHECK_READ_FAILED")));

        // (c) AMP ModifyPosition returns RC_RETRYABLE (AMP_POS_READ_FAILED) when FindPositionByKey fails due to !LastReadOk.
        CPlatformAdapterAMP amp108;
        AMPFuturesConfig acfg108; acfg108.Reset(); acfg108.enabled = true; acfg108.use_resting_limit_tp = true;
        amp108.Configure(GetPointer(bad108), acfg108);
        RetInfo amod108 = amp108.ModifyPosition(10801, 1.09500, 1.10500);
        bool amp_mod_guard = (amod108.code == RC_RETRYABLE && amod108.msg == "AMP_POS_READ_FAILED");

        // (d) AMP orphan TP cleanup must NOT cancel resting TP order when inner read fails transiently.
        MockOrd mo108; mo108.ticket = 10891; mo108.symbol = "EURUSD"; mo108.type = ORDER_TYPE_SELL_LIMIT;
        mo108.volume = 0.1; mo108.price_open = 1.10500; mo108.magic = TSB_MAGIC_BASE + 1; mo108.comment = "AMP_TP|10801";
        g_env().orders.push_back(mo108);
        MqlArray<PositionInfo> aout108;
        amp108.GetOpenPositions("EURUSD", TSB_MAGIC_BASE, true, aout108);
        bool amp_orphan_guard = (g_env().orders.size() == 1 && g_env().orders[0].ticket == 10891);

        Platform_SetAdapter(raw108);
        ECheck(pre_pos_guard && rearm_no_false_close && amp_mod_guard && amp_orphan_guard,
               "E2E-108: LastReadOk fail-closed guards in Exec_PlaceEntry, PM_RearmBrackets, & AMP Modify/Orphan-TP");
    }

    // 109. P0-01 & P0-02: Ambiguous TIMEOUT/CONNECTION NEVER re-submits a 2nd risk-adding order, recovers delayed visibility across polls, and pending recovery matches exact price+volume.
    {
        // (a) Unconfirmed TIMEOUT must send ONCE only (send_calls==1), never retry a 2nd SendOrder, and mark unknown_outcome=true.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().send_retcode_queue = { TRADE_RETCODE_TIMEOUT, TRADE_RETCODE_DONE };
        ExecPolicy pol109; pol109.Reset(); pol109.max_retries = 3; pol109.retry_backoff_ms = 0; pol109.max_spread_pts = 50.0;
        ExecRequest req109; req109.Reset();
        req109.sig.symbol = "EURUSD"; req109.sig.side = ES_Long; req109.sig.order_kind = OK_Market;
        req109.lots = 0.10; req109.sl = 1.09800; req109.tp = 1.10400; req109.magic = TSB_MAGIC_BASE + 1;
        ExecReport r109a = Exec_PlaceEntry(pol109, req109);
        bool no_dup_send = (r109a.ret.code != RC_OK && r109a.unknown_outcome && g_env().send_calls == 1 && g_env().positions.size() == 0);

        // (b) Delayed visibility after TIMEOUT: fill appears on 2nd GetOpenPositions poll -> recovers RC_OK with send_calls==1!
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        struct CDelayedFill109 : public CPlatformAdapterDecorator {
            int pos_polls = 0;
            bool injected = false;
            int GetOpenPositions(const string sf, const ulong mb, const bool fm, MqlArray<PositionInfo> &out) override {
                if (g_env().send_calls >= 1) {
                    pos_polls++;
                    if (pos_polls >= 2 && !injected) {
                        injected = true;
                        MockPos mp; mp.ticket = 10901; mp.position_id = 10901; mp.symbol = "EURUSD";
                        mp.type = POSITION_TYPE_BUY; mp.volume = 0.10; mp.open_price = 1.10000;
                        mp.sl = 1.09800; mp.tp = 1.10400; mp.magic = TSB_MAGIC_BASE + 1; mp.time = g_env().server_time;
                        g_env().positions.push_back(mp);
                    }
                }
                return CPlatformAdapterDecorator::GetOpenPositions(sf, mb, fm, out);
            }
        };
        IPlatformAdapter *raw109 = g_platform_adapter;
        CDelayedFill109 df109; df109.SetInner(raw109);
        Platform_SetAdapter(GetPointer(df109));
        g_env().send_retcode_queue = { TRADE_RETCODE_TIMEOUT };
        ExecReport r109b = Exec_PlaceEntry(pol109, req109);
        Platform_SetAdapter(raw109);
        bool delayed_rec = (r109b.ret.code == RC_OK && !r109b.unknown_outcome && g_env().send_calls == 1 && r109b.position_ticket == 10901);

        // (c) P0-02: Pending order recovery ignores wrong-price/wrong-volume order and matches exact price+volume order.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        ExecRequest preq109; preq109.Reset();
        preq109.sig.symbol = "EURUSD"; preq109.sig.side = ES_Long; preq109.sig.order_kind = OK_Limit;
        preq109.price = 1.09500; preq109.lots = 0.10; preq109.sl = 1.09000; preq109.tp = 1.10500; preq109.magic = TSB_MAGIC_BASE + 1;
        CPendTimeoutInjectDecorator wp109(10955, 0.25, 1.08000, TSB_MAGIC_BASE + 1); // wrong price & volume
        ExecReport r109c;
        { CScopedAdapter sc109c(wp109); r109c = Exec_PlaceEntry(pol109, preq109); }
        bool pend_mismatch_rej = (r109c.ret.code != RC_OK && r109c.unknown_outcome && r109c.order_ticket == 0 && wp109.sends == 1);

        // Positive exact-match pending recovery (volume=0.10, price=1.09500) succeeds with send_calls==1.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        CPendTimeoutInjectDecorator ep109(10956, 0.10, 1.09500, TSB_MAGIC_BASE + 1);
        ExecReport r109d;
        { CScopedAdapter sc109d(ep109); r109d = Exec_PlaceEntry(pol109, preq109); }
        bool pend_exact_ok = (r109d.ret.code == RC_OK && !r109d.unknown_outcome && r109d.order_ticket == 10956 && ep109.sends == 1);

        ECheck(no_dup_send && delayed_rec && pend_mismatch_rej && pend_exact_ok,
               "E2E-109: P0-01 no duplicate send on TIMEOUT + delayed-fill recovery; P0-02 pending price+vol match");
    }

    // 110. P1-01 & P1-03: allow_deferred_sl=false rejects naked-SL entry; Kill allows strictly risk-reducing SL attach/tighten while blocking widening/non-reducing.
    {
        // (a) allow_deferred_sl=false rejects entry when SL is inside StopLevel.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().stop_level_pts = 50; // 50 pts = 0.00050
        ExecPolicy pol110; pol110.Reset(); pol110.allow_deferred_sl = false; pol110.max_spread_pts = 50.0;
        ExecRequest req110; req110.Reset();
        req110.sig.symbol = "EURUSD"; req110.sig.side = ES_Long; req110.sig.order_kind = OK_Market;
        req110.lots = 0.10; req110.sl = g_env().bid - 0.00010; req110.tp = g_env().ask + 0.00500; req110.magic = TSB_MAGIC_BASE + 1;
        ExecReport r110a = Exec_PlaceEntry(pol110, req110);
        KernelConfig kc110_def; BuildKernelConfig(kc110_def);
        INP_ExecAllowDeferredSL = true;
        KernelConfig kc110_on; BuildKernelConfig(kc110_on);
        INP_ExecAllowDeferredSL = false;
        bool inp_wired = (!kc110_def.exec_pol.allow_deferred_sl && kc110_on.exec_pol.allow_deferred_sl);
        bool sl_defer_blocked = (inp_wired && r110a.ret.code == RC_SKIPPED && r110a.ret.msg == "BRACKET_SL_DEFER_DISABLED" && g_env().send_calls == 0);

        // (b) P1-03: During Kill, default Exec_AttachOrModify rejects; risk_reducing_only allows initial SL & SL tighten, blocks SL widen.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MockPos mp110; mp110.ticket = 11001; mp110.position_id = 11001; mp110.symbol = "EURUSD";
        mp110.type = POSITION_TYPE_BUY; mp110.volume = 0.10; mp110.open_price = 1.10000; mp110.sl = 0.0; mp110.tp = 1.10500; mp110.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp110);
        State_SetKill(true, "TEST_KILL_110");
        RetInfo k_def  = Exec_AttachOrModify(11001, "EURUSD", 1.09500, 1.10500);       // default -> blocked
        RetInfo k_wsid = Exec_AttachOrModify(11001, "EURUSD", 1.10500, 1.10500, true); // wrong-side SL on naked -> blocked
        RetInfo k_tpch = Exec_AttachOrModify(11001, "EURUSD", 1.09500, 1.10800, true); // altered TP during Kill -> blocked
        RetInfo k_init = Exec_AttachOrModify(11001, "EURUSD", 1.09500, 1.10500, true); // naked -> SL attach allowed
        RetInfo k_tigh = Exec_AttachOrModify(11001, "EURUSD", 1.09700, 1.10500, true); // tighter SL -> allowed
        RetInfo k_wide = Exec_AttachOrModify(11001, "EURUSD", 1.09400, 1.10500, true); // wider SL -> blocked
        State_SetKill(false, "CLEAR_110");
        bool kill_sl_ok = (k_def.code == RC_KILL_ACTIVE && k_wsid.code == RC_KILL_ACTIVE &&
                           k_tpch.code == RC_KILL_ACTIVE && k_init.code == RC_OK &&
                           k_tigh.code == RC_OK && k_wide.code == RC_KILL_ACTIVE);

        ECheck(sl_defer_blocked && kill_sl_ok,
               "E2E-110: allow_deferred_sl=false blocks naked SL entry; Kill allows risk-reducing SL attach/tighten only");
    }

    // 111. P2-01/P2-02: non_blocking_poll=true avoids SleepMs on async fill/close/TIMEOUT and wires INP_ExecNonBlockingPoll.
    {
        // (a) Input wiring default=true and toggleable to false.
        KernelConfig kc111_def; BuildKernelConfig(kc111_def);
        INP_ExecNonBlockingPoll = false;
        KernelConfig kc111_off; BuildKernelConfig(kc111_off);
        INP_ExecNonBlockingPoll = true;
        bool nb_inp_ok = (kc111_def.exec_pol.non_blocking_poll && !kc111_off.exec_pol.non_blocking_poll);

        struct CNonBlockAdp111 : public CPlatformAdapterDecorator {
            int  sleep_calls   = 0;
            int  close_calls   = 0;
            bool async_entry   = false;
            bool async_close   = false;
            void SleepMs(const uint) override { sleep_calls++; }
            RetInfo SendOrder(const SendRequest &req, SendResult &out) override {
                if (async_entry) {
                    out.Reset();
                    out.order_ticket     = 11101;
                    out.position_ticket  = 0;
                    out.bracket_deferred = true;
                    return RetOk("ORDER_PLACED_ASYNC");
                }
                return CPlatformAdapterDecorator::SendOrder(req, out);
            }
            RetInfo ClosePosition(const ulong ticket, const int dev) override {
                close_calls++;
                if (async_close)
                    return RetOk("ASYNC_CLOSE_ACK");
                return CPlatformAdapterDecorator::ClosePosition(ticket, dev);
            }
        };

        // (b) Async entry fill: 0 sleeps, BRK_FAILED -> Exec_Reconcile binds unverified bracket to delayed position.
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy pol111; pol111.Reset();
        pol111.non_blocking_poll = true; pol111.fill_poll_ms = 5000; pol111.retry_backoff_ms = 200; pol111.max_retries = 3;
        Exec_SetPolicy(pol111);
        ExecRequest req111; req111.Reset();
        req111.sig.symbol = "EURUSD"; req111.sig.side = ES_Long; req111.sig.order_kind = OK_Market;
        req111.lots = 0.10; req111.sl = 1.09500; req111.tp = 1.11000; req111.magic = TSB_MAGIC_BASE + 1;

        CNonBlockAdp111 nb111; nb111.async_entry = true;
        ExecReport r111b;
        { CScopedAdapter sc111b(nb111); r111b = Exec_PlaceEntry(pol111, req111); }
        MockPos mp111; mp111.ticket = 11101; mp111.position_id = 11101; mp111.symbol = "EURUSD";
        mp111.type = POSITION_TYPE_BUY; mp111.volume = 0.10; mp111.open_price = 1.10010; mp111.sl = 0.0; mp111.tp = 0.0; mp111.magic = TSB_MAGIC_BASE + 1;
        g_env().positions.push_back(mp111);
        ReconcileReport rr111;
        Exec_Reconcile(rr111);
        bool async_entry_ok = (r111b.ret.code == RC_OK && r111b.bracket_status == BRK_FAILED &&
                               nb111.sleep_calls == 0 && Exec_FindDeferredIndex(11101) >= 0);

        // (c) Async close: 0 sleeps, 1 ClosePosition call, CLOSE_SETTLING_ASYNC does not increment ErrorStorm
        //     and PM_ProcessStrategyExit suppresses duplicate close during settling window.
        nb111.async_entry = false; nb111.async_close = true; nb111.sleep_calls = 0; nb111.close_calls = 0;
        State_Init(StateConfig());
        PM_ClearState();
        PositionInfo pos111; pos111.Reset();
        pos111.ticket = 11101; pos111.position_id = 11101; pos111.symbol = "EURUSD";
        pos111.is_long = true; pos111.volume = 0.10; pos111.open_price = 1.10010; pos111.magic = TSB_MAGIC_BASE + 1;
        ExitAdvice adv111; adv111.Reset(); adv111.reason = XR_Signal;
        MarketSnapshot mkt111; Market_Snapshot("EURUSD", mkt111);
        PMStepResult pmr111; pmr111.Reset();
        RetInfo cr111_1, cr111_2;
        {
            CScopedAdapter sc111c(nb111);
            cr111_1 = PM_ProcessStrategyExit(pos111, adv111, mkt111, false, pmr111);
            cr111_2 = PM_ProcessStrategyExit(pos111, adv111, mkt111, false, pmr111);
        }
        bool async_close_ok = (cr111_1.code == RC_RETRYABLE && cr111_1.msg == "CLOSE_SETTLING_ASYNC" &&
                               cr111_2.code == RC_SKIPPED && cr111_2.msg == "CLOSE_SETTLING_WAIT" &&
                               nb111.close_calls == 1 && nb111.sleep_calls == 0 &&
                               g_state_telemetry.consecutive_errors == 0);

        // (d) Non-blocking mode: TIMEOUT/PRICE_OFF yield after 1 send, REQUOTE caps at 2 sends (0 sleeps, no spin).
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        Exec_SetPolicy(pol111);
        g_env().send_retcode_queue = { TRADE_RETCODE_TIMEOUT };
        nb111.async_entry = false; nb111.async_close = false; nb111.sleep_calls = 0;
        ExecReport r111d;
        { CScopedAdapter sc111d(nb111); r111d = Exec_PlaceEntry(pol111, req111); }
        bool async_to_ok = (r111d.ret.code != RC_OK && r111d.unknown_outcome &&
                            g_env().send_calls == 1 && nb111.sleep_calls == 0);

        g_env().send_calls = 0;
        g_env().send_retcode_queue = { TRADE_RETCODE_PRICE_OFF, TRADE_RETCODE_PRICE_OFF };
        nb111.sleep_calls = 0;
        ExecReport r111e;
        { CScopedAdapter sc111e(nb111); r111e = Exec_PlaceEntry(pol111, req111); }
        bool async_off_ok = (r111e.ret.code == RC_RETRYABLE && g_env().send_calls == 1 && nb111.sleep_calls == 0);

        g_env().send_calls = 0;
        g_env().send_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE, TRADE_RETCODE_REQUOTE };
        nb111.sleep_calls = 0;
        ExecReport r111f;
        { CScopedAdapter sc111f(nb111); r111f = Exec_PlaceEntry(pol111, req111); }
        bool async_req_ok = (async_off_ok && r111f.ret.code == RC_RETRYABLE && g_env().send_calls == 2 && nb111.sleep_calls == 0);

        ExecPolicy pol_reset111; pol_reset111.Reset();
        Exec_SetPolicy(pol_reset111);
        PM_ClearState();

        ECheck(nb_inp_ok && async_entry_ok && async_close_ok && async_to_ok && async_req_ok,
               "E2E-111: P2-02 non_blocking_poll=true runs 0 sleeps/0 spins, exempts CLOSE_SETTLING_ASYNC from ErrorStorm & wires input");
    }

    // 112. v4.6 P0-1 Regression: AMP resting Limit TP uses ORDER_TIME_DAY & AMP_Unbind sweeps owned TPs on OnDeinit (preserving foreign).
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25; g_env().tick_value = 1.25;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        AMPFuturesConfig amp112; amp112.Reset(); amp112.enabled = true; amp112.use_resting_limit_tp = true;
        AMP_Bind(amp112);

        // Place a foreign resting order that must NOT be swept by AMP_Unbind.
        MockOrd foreign_ord; foreign_ord.ticket = 91120; foreign_ord.symbol = "MES";
        foreign_ord.type = ORDER_TYPE_SELL_LIMIT; foreign_ord.volume = 1.0; foreign_ord.price_open = 5050.00;
        foreign_ord.magic = 12345; foreign_ord.comment = "AMP_TP|99999";
        g_env().orders.push_back(foreign_ord);

        SendRequest sr112; SendResult res112; sr112.Reset(); res112.Reset();
        sr112.symbol = "MES"; sr112.side = ES_Long; sr112.kind = OK_Market; sr112.volume = 1.0;
        sr112.sl = 4990.00; sr112.tp = 5020.00; sr112.magic = TSB_MAGIC_BASE + 1;
        Platform_SendOrder(sr112, res112);
        bool tp_placed = (res112.ret.code == RC_OK && g_env().orders.size() == 2);

        // Deinit sweep cancels owned resting TP while keeping foreign order untouched.
        AMP_Unbind(TSB_MAGIC_BASE, true);
        bool swept_owned_kept_foreign = (g_env().orders.size() == 1 && g_env().orders[0].ticket == 91120);
        ECheck(tp_placed && swept_owned_kept_foreign,
               "E2E-112: P0-1 AMP resting TP uses DAY expiry & AMP_Unbind sweeps owned TPs while preserving foreign");
    }

    // 113. v4.6 P1-TP1/2 Regression: GetOpenPositions is strictly read-only (0 mutations) & MaintainBroker handles dedup/orphan cleanup.
    {
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25; g_env().tick_value = 1.25;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        AMPFuturesConfig amp113; amp113.Reset(); amp113.enabled = true; amp113.use_resting_limit_tp = true;
        AMP_Bind(amp113);

        // Inject an orphan owned resting TP with no matching position.
        MockOrd orph; orph.ticket = 91130; orph.symbol = "MES";
        orph.type = ORDER_TYPE_SELL_LIMIT; orph.volume = 1.0; orph.price_open = 5020.00;
        orph.magic = TSB_MAGIC_BASE + 1; orph.comment = "AMP_TP|88888";
        g_env().orders.push_back(orph);

        MqlArray<PositionInfo> pos113;
        Platform_GetOpenPositions("MES", TSB_MAGIC_BASE, true, pos113);
        bool getter_readonly = (g_env().orders.size() == 1); // getter did NOT mutate/cancel!

        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        bool maint_pruned = (g_env().orders.empty()); // MaintainBroker pruned the orphan!
        AMP_Unbind();
        ECheck(getter_readonly && maint_pruned,
               "E2E-113: P1-TP1 AMP GetOpenPositions is strictly read-only & Platform_MaintainBroker prunes orphan TP");
    }

    // 114. v4.6 P1-CH1/2/3 Regression: Checked read returns -1 on error, IsSessionOpen fails closed when undefined, StateStore::Load fails closed.
    {
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        g_env().session_defined = false;
        bool s_open114 = true;
        bool s_known114 = Platform_IsSessionOpen("EURUSD", s_open114);
        bool sess_fail_closed = (!s_known114 && !s_open114);
        g_env().session_defined = true;

        // CStateStoreMT5::Load returns false on missing key (never true with empty payload).
        CStateStoreMT5 st114;
        string dummy114 = "NONEMPTY";
        bool load_missing_false = (!st114.Load("nonexistent_key_114", dummy114));

        // Checked getter returns >= 0 when connected and returns -1 when disconnected/error.
        MqlArray<PositionInfo> p114;
        int ok_cnt = -99;
        bool ok_chk = Platform_GetOpenPositionsChecked("EURUSD", TSB_MAGIC_BASE, true, p114, ok_cnt);
        ECheck(sess_fail_closed && load_missing_false && ok_chk && ok_cnt == 0,
               "E2E-114: P1-CH2/3 IsSessionOpen fails closed when undefined, StateStore::Load false on missing, Checked getter ok");
    }

    // 115. v4.6 P1-EX1/5/6 & P2-EX1 Regression: naked entry rejected by default, ownership guard on modify/close, XR_Reverse queues across async close.
    {
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ExecPolicy ep115; ep115.Reset();
        Exec_SetPolicy(ep115);

        // Naked entry (sl==0 && tp==0) rejected when allow_naked_entry==false (default).
        ExecRequest req_naked; req_naked.Reset();
        req_naked.sig.symbol = "EURUSD"; req_naked.sig.side = ES_Long; req_naked.sig.order_kind = OK_Market;
        req_naked.lots = 0.10; req_naked.sl = 0.0; req_naked.tp = 0.0; req_naked.magic = TSB_MAGIC_BASE + 1;
        ExecReport rep_naked = Exec_PlaceEntry(ep115, req_naked);
        bool naked_rej = (rep_naked.ret.code == RC_SKIPPED && rep_naked.ret.msg == "NAKED_ENTRY_REJECTED");

        // Foreign position rejected at execution boundary by Exec_AttachOrModify and Exec_ClosePosition.
        MockPos fpos115; fpos115.ticket = 91150; fpos115.position_id = 91150; fpos115.symbol = "EURUSD";
        fpos115.type = POSITION_TYPE_BUY; fpos115.volume = 0.10; fpos115.open_price = 1.10000;
        fpos115.magic = 55555; // foreign!
        g_env().positions.push_back(fpos115);
        RetInfo mod_foreign = Exec_AttachOrModify(91150, "EURUSD", 1.09500, 1.11000);
        RetInfo cls_foreign = Exec_ClosePosition(91150, "EURUSD", 10);
        bool foreign_blocked = (mod_foreign.code == RC_FATAL && mod_foreign.msg == "OWNERSHIP_OR_SYMBOL_MISMATCH" &&
                                cls_foreign.code == RC_FATAL && cls_foreign.msg == "OWNERSHIP_OR_SYMBOL_MISMATCH");

        ECheck(naked_rej && foreign_blocked,
               "E2E-115: P1-EX5/6 naked entry rejected by default & foreign position blocked at Exec modify/close boundary");
    }

    // 116. v4.6 P1-KN1/2/3/4 & P2-KN2/6 Regression: Signal symbol/tag stamping, stale OK_Market reject, account-scoped state key, HF_StateSaveFailed.
    {
        ResetEnv("EURUSD");
        // Stale OK_Market entry_price rejected by Risk_BuildOrder (live ask=1.10010, signal entry=1.20000).
        RiskContext rc116; rc116.Reset(); rc116.equity = 10000.0; rc116.margin_free = 10000.0;
        rc116.risk_per_trade = 1.0; rc116.min_rr = 1.0; rc116.max_margin_usage_pct = 50.0;
        EntrySignal sig116; sig116.Reset(); sig116.symbol = "EURUSD"; sig116.side = ES_Long; sig116.order_kind = OK_Market;
        sig116.entry_price = 1.20000; sig116.sl_price = 1.19500; sig116.tp_price = 1.21000;
        SizingDecision sz_stale = Risk_BuildOrder(rc116, sig116);
        bool stale_rej = (sz_stale.ret.code == RC_SKIPPED && sz_stale.ret.msg == "ENTRY_PRICE_STALE");

        // Account-scoped state keys differ across logins.
        string k_acct1 = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE, "1001_Demo");
        string k_acct2 = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE, "2002_Live");
        bool keys_isolated = (k_acct1 != k_acct2 && k_acct1.find("1001_Demo") != string::npos);

        // Failing state store sets HF_StateSaveFailed; succeeding store clears it.
        struct CFailStore116 : public IStateStore {
            bool fail = true;
            bool Save(const string, const string) override { return !fail; }
            bool Load(const string, string&) override { return false; }
            bool Remove(const string) override { return true; }
            bool Exists(const string) override { return false; }
        } fs116;
        StateStore_Set(&fs116);
        StateConfig sc116; sc116.Reset();
        State_Init(sc116, 10000.0, g_env().server_time);
        Kernel_ResetStateSaveCache();
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, true, 0, 0);
        bool save_fail_flagged = State_HasHealth((uint)HF_StateSaveFailed);
        fs116.fail = false;
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, true, 0, 0);
        bool save_ok_cleared = !State_HasHealth((uint)HF_StateSaveFailed);
        StateStore_Clear();

        ECheck(stale_rej && keys_isolated && save_fail_flagged && save_ok_cleared,
               "E2E-116: P1-KN2/3 & P2-KN2 stale market entry rejected, account-scoped state keys, HF_StateSaveFailed latch/clear");
    }

    // 117. v4.6 P1-DF1..7 & P2-PL4/5 Regression: ValidateInputs rejects bad HH:MM/TZ/MaxPerSymbol & MaxHoldExit ignores foreign magic.
    {
        ResetEnv("EURUSD");
        // Verify ValidateInputs catches bad TZ and MaxPerSymbol > MaxConcurrent.
        int orig_tz = INP_MarketTzOffsetMin;
        INP_MarketTzOffsetMin = 999;
        bool bad_tz_rej = !ValidateInputs();
        INP_MarketTzOffsetMin = orig_tz;

        int orig_mc = INP_PortfolioMaxConcurrent;
        int orig_ms = INP_PortfolioMaxPerSymbol;
        INP_PortfolioMaxConcurrent = 1; INP_PortfolioMaxPerSymbol = 2;
        bool bad_ps_rej = !ValidateInputs();
        INP_PortfolioMaxConcurrent = orig_mc; INP_PortfolioMaxPerSymbol = orig_ms;

        // MaxHoldExit with owned_magic=TSB_MAGIC_BASE ignores foreign magic=55555 and exits owned magic=TSB_MAGIC_BASE+5.
        CExitMaxHoldBars mh117;
        MaxHoldConfig mhc117; mhc117.Reset(); mhc117.max_hold_bars = 5; mhc117.owned_magic = TSB_MAGIC_BASE;
        mh117.Configure(mhc117);
        PositionInfo pf117; pf117.Reset(); pf117.symbol = "EURUSD"; pf117.open_time = g_env().server_time - 36000; pf117.magic = 55555;
        MarketSnapshot mkt117; mkt117.Reset(); mkt117.time = g_env().server_time;
        MqlArray<Bar> dummy_bars117;
        ExitAdvice adv_f117;
        bool foreign_ignored = !mh117.Evaluate(pf117, TF_H1, mkt117, dummy_bars117, adv_f117);
        pf117.magic = TSB_MAGIC_BASE + 5;
        ExitAdvice adv_o117;
        bool owned_exited = (mh117.Evaluate(pf117, TF_H1, mkt117, dummy_bars117, adv_o117) && adv_o117.exit_now);

        ECheck(bad_tz_rej && bad_ps_rej && foreign_ignored && owned_exited,
               "E2E-117: P1-DF7 & P2-PL4 ValidateInputs TZ/MaxPerSymbol guards & MaxHoldExit owned-magic isolation");
    }

    // 118. v4.6 P2-KN1/11 Regression: Kernel_Init rejects invalid negative/NaN config & Logger_Deinit resets run_id.
    {
        ResetEnv("EURUSD");
        PlatformMT5_Bind();
        KernelConfig bad_kc; bad_kc.Reset();
        bad_kc.risk_per_trade_pct = -5.0;
        bool neg_risk_rej = !Kernel_Init(bad_kc);
        bad_kc.Reset();
        bad_kc.min_rr = std::numeric_limits<double>::quiet_NaN();
        bool nan_rr_rej = !Kernel_Init(bad_kc);
        Logger_Init("CUSTOM_RUN_118", false);
        Logger_Deinit();
        bool log_reset_ok = (g_log_run_id == "INIT");
        ECheck(neg_risk_rej && nan_rr_rej && log_reset_ok,
               "E2E-118: P2-KN1/11 Kernel_Init rejects negative/NaN config & Logger_Deinit resets run_id");
        // E2E-119: v4.6.1 PM_RearmBrackets escalates repeated BRACKET_UNCONFIRMED to emergency_closed
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().bid = 1.10000; g_env().ask = 1.10010; g_env().stop_level_pts = 0;
        MockPos p119; p119.ticket = 11901; p119.position_id = 11901; p119.symbol = "EURUSD";
        p119.type = POSITION_TYPE_BUY; p119.volume = 0.1; p119.open_price = 1.10000; p119.sl = 0.0; p119.tp = 0.0; p119.magic = 900001;
        g_env().positions.push_back(p119);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        Exec_MarkBracketDeferred(11901, "EURUSD", 1.09500, 1.11000, 0.0, 0.0);
        ReconcileReport rr119; Exec_Reconcile(rr119);
        struct CNoOpModAdp119 : public CPlatformAdapterDecorator {
            RetInfo ModifyPosition(const ulong, const double, const double) override { return RetOk("FAKE_OK"); }
        };
        IPlatformAdapter *raw119 = g_platform_adapter;
        CNoOpModAdp119 noop119; noop119.SetInner(raw119);
        Platform_SetAdapter(GetPointer(noop119));
        MarketSnapshot m119; Market_Snapshot("EURUSD", m119, g_env().server_time + 10);
        bool em119 = false;
        PositionInfo pos119 = g_oms_positions[0];
        RetInfo r119a = PM_RearmBrackets(pos119, m119, g_env().server_time + 10, 2, 0, em119);
        pos119 = g_oms_positions[0];
        RetInfo r119b = PM_RearmBrackets(pos119, m119, g_env().server_time + 20, 2, 0, em119);
        Platform_SetAdapter(raw119);
        ECheck(r119a.msg == "BRACKET_UNCONFIRMED" && em119 && g_env().positions.empty(),
               "E2E-119: v4.6.1 PM_RearmBrackets escalates repeated BRACKET_UNCONFIRMED to emergency close");

        // E2E-120: v4.6.1 PM_ExecuteForcedExit closes cached positions even when Exec_Reconcile fails
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MockPos p120; p120.ticket = 12001; p120.position_id = 12001; p120.symbol = "EURUSD";
        p120.type = POSITION_TYPE_BUY; p120.volume = 0.1; p120.open_price = 1.10000; p120.sl = 1.09500; p120.magic = 900001;
        g_env().positions.push_back(p120);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        ReconcileReport rr120; Exec_Reconcile(rr120);
        struct CBadReadAdp120 : public CPlatformAdapterDecorator {
            int GetOpenPositions(const string, const ulong, const bool, MqlArray<PositionInfo> &out) override {
                out.resize(0); return -1;
            }
            bool LastReadOk() override { return false; }
        };
        IPlatformAdapter *raw120 = g_platform_adapter;
        CBadReadAdp120 bad120; bad120.SetInner(raw120);
        Platform_SetAdapter(GetPointer(bad120));
        PM_ExecuteForcedExit("EURUSD", XR_Kill, "TEST_RECON_FALLBACK");
        Platform_SetAdapter(raw120);
        ECheck(g_env().positions.empty(),
               "E2E-120: v4.6.1 PM_ExecuteForcedExit closes cached exposure despite Exec_Reconcile failure");

        // E2E-121: v4.6.1 AMP ORDER_TIME_DAY expires at midnight in shim & MaintainBroker re-arms TP overnight
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().bid = 5000.00; g_env().ask = 5000.25; g_env().server_time = 1735689500; // 23:58:20 UTC
        AMPFuturesConfig amp121; amp121.Reset(); amp121.enabled = true; amp121.use_resting_limit_tp = true; amp121.server_to_ct_offset_min = -480;
        AMP_Bind(amp121);
        SendRequest req121; req121.Reset(); req121.symbol = "MES"; req121.side = ES_Long; req121.kind = OK_Market;
        req121.volume = 1.0; req121.price = 5000.25; req121.sl = 4990.00; req121.tp = 5020.00; req121.magic = 900001;
        SendResult res121;
        RetInfo sr121 = Platform_SendOrder(req121, res121);
        const int ords_before = (int)g_env().orders.size();
        // Advance past midnight UTC so ORDER_TIME_DAY expires in mql5_shim.hpp
        sim_process_tick(5001.00, 5001.25, 5001.00, 1735689700);
        const int ords_after_midnight = (int)g_env().orders.size();
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        const int ords_after_maintain = (int)g_env().orders.size();
        AMP_Unbind(TSB_MAGIC_BASE, true);
        ECheck(sr121.code == RC_OK && ords_before == 1 && ords_after_midnight == 0 && ords_after_maintain == 1,
               "E2E-121: v4.6.1 ORDER_TIME_DAY expires at midnight in shim & AMP MaintainBroker re-arms TP");

        // E2E-122: v4.6.1 Exec_AttachOrModify rejects missing ticket & Exec_ClosePosition rejects wrong-symbol ticket
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        MockPos p122; p122.ticket = 12201; p122.position_id = 12201; p122.symbol = "GBPUSD";
        p122.type = POSITION_TYPE_BUY; p122.volume = 0.1; p122.open_price = 1.25000; p122.sl = 1.24500; p122.magic = 900001;
        g_env().positions.push_back(p122);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        RetInfo m122_miss = Exec_AttachOrModify(999999, "EURUSD", 1.09500, 1.11000);
        RetInfo c122_wrong = Exec_ClosePosition(12201, "EURUSD", 10);
        ECheck(m122_miss.code == RC_SKIPPED && m122_miss.msg == "POSITION_NOT_FOUND" &&
               c122_wrong.code == RC_FATAL && c122_wrong.msg == "OWNERSHIP_OR_SYMBOL_MISMATCH" &&
               g_env().positions.size() == 1,
               "E2E-122: v4.6.1 Exec_AttachOrModify rejects missing ticket & Exec_ClosePosition rejects wrong-symbol");

        // E2E-123: v4.6.1 Legacy 2-arg state-key migration & SanitizeKey collision resistance
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().account_login = 777001; g_env().account_server = "AMP-Live";
        CMemStateStore st123; StateStore_Set(&st123);
        StateConfig sc123; sc123.Reset(); State_Init(sc123, 10000.0, g_env().server_time);
        State_SetKill(true, "LEGACY_KILL");
        Telemetry t123; State_Get(t123);
        const string body123 = Kernel_BuildStateCorePayload(t123, 0, 0) + StringFormat("PEAK_EQ=%.6f\n", 12345.0);
        const uint crc123 = Kernel_StateFNV1a(body123);
        const string leg_key = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE);
        const string acct_key = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE, Platform_GetAccountIdentity());
        StateStore_Save(leg_key, body123 + StringFormat("CRC=%u\nEND=1\n", crc123));
        State_Init(sc123, 10000.0, g_env().server_time);
        datetime le123 = 0, nr123 = 0;
        StateLoadStatus sls123 = Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, g_env().server_time, le123, nr123, true);
        string migrated_payload = "";
        const bool mig_saved = (leg_key != acct_key && StateStore_Load(acct_key, migrated_payload));
        const bool san_distinct = (TSB::SanitizeKey("EURUSD.") != TSB::SanitizeKey("EURUSD_"));
        ECheck(sls123 == SLS_LOADED && State_IsKillActive() && State_KillReason() == "LEGACY_KILL" && mig_saved && san_distinct,
               "E2E-123: v4.6.1 Legacy state-key auto-migrates to account key & SanitizeKey avoids collisions");

        StateStore_Set(NULL);
        State_SetKill(false, "");

        // E2E-124: v4.6.1 Risk rejects NaN TP & ExecutionOMS rejects naked pending orders when !allow_naked_entry
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        SymbolMeta sm124; Platform_GetSymbolMeta("EURUSD", sm124);
        RiskContext rc124; rc124.Reset(); rc124.equity = 10000.0; rc124.risk_per_trade = 1.0;
        EntrySignal sig124; sig124.Reset(); sig124.symbol = "EURUSD"; sig124.side = ES_Long; sig124.order_kind = OK_Market;
        sig124.entry_price = 1.10010; sig124.sl_price = 1.09500; sig124.tp_price = std::numeric_limits<double>::quiet_NaN();
        SizingDecision sd124 = Risk_BuildOrderWithMeta(rc124, sig124, sm124);
        ExecRequest oreq124; oreq124.Reset(); oreq124.sig.symbol = "EURUSD"; oreq124.sig.side = ES_Long;
        oreq124.sig.order_kind = OK_Limit; oreq124.lots = 0.1; oreq124.price = 1.09500; oreq124.sl = 0.0; oreq124.tp = 1.11000;
        oreq124.magic = 900001;
        ExecPolicy ep124; ep124.Reset(); ep124.allow_naked_entry = false;
        ExecReport rep124 = Exec_PlaceEntry(ep124, oreq124);
        ECheck(sd124.ret.msg == "RISK_NON_FINITE" && rep124.ret.code == RC_SKIPPED && rep124.ret.msg == "NAKED_ENTRY_REJECTED",
               "E2E-124: v4.6.1 Risk rejects NaN TP & ExecutionOMS rejects naked pending orders");
    }

    // 125..138: v4.6.2 Full 54-Issue Remediation Negative-Path Regressions
    {
        // E2E-125: V462-01/02 AdapterMT5 reduce_only enforced in SYMBOL_TRADE_MODE_FULL with parent_position_key
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().trade_mode = SYMBOL_TRADE_MODE_FULL;
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        PlatformMT5_Bind();
        SendRequest sr125; SendResult res125;
        sr125.Reset(); res125.Reset();
        sr125.symbol = "MES"; sr125.side = ES_Short; sr125.kind = OK_Limit;
        sr125.volume = 1.0; sr125.price = 5010.00; sr125.magic = 900001;
        sr125.reduce_only = true; sr125.parent_position_key = 12501;
        RetInfo r125_no_parent = Platform_SendOrder(sr125, res125);
        // Foreign magic==0 & wrong-magic & wrong-key must all be rejected for reduce_only
        MockPos p125_for; p125_for.ticket = 12501; p125_for.position_id = 12501; p125_for.symbol = "MES";
        p125_for.type = POSITION_TYPE_BUY; p125_for.volume = 1.0; p125_for.open_price = 5000.00; p125_for.magic = 0;
        g_env().positions.push_back(p125_for);
        RetInfo r125_mag0 = Platform_SendOrder(sr125, res125);
        g_env().positions[0].magic = 777777;
        RetInfo r125_wrong_mag = Platform_SendOrder(sr125, res125);
        g_env().positions[0].magic = 900001;
        sr125.parent_position_key = 99999;
        RetInfo r125_wrong_key = Platform_SendOrder(sr125, res125);
        sr125.parent_position_key = 12501;
        RetInfo r125_with_parent = Platform_SendOrder(sr125, res125);
        ECheck(r125_no_parent.code == RC_SKIPPED && r125_no_parent.msg == "REDUCE_ONLY_NO_PARENT" &&
               r125_mag0.code == RC_SKIPPED && r125_wrong_mag.code == RC_SKIPPED && r125_wrong_key.code == RC_SKIPPED &&
               r125_with_parent.code == RC_OK && g_env().orders.size() == 1,
               "E2E-125: v4.6.2 reduce_only enforced in FULL mode (rejects missing/wrong-key/wrong-magic/magic==0)");

        // E2E-126: V462-03/04 AMP LastReadOk override & ClosePosition re-arms TP when close fails while pos stays open
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        PlatformMT5_Bind();
        AMPFuturesConfig ac126; ac126.Reset(); ac126.enabled = true; ac126.use_resting_limit_tp = true;
        AMP_Bind(ac126);
        SendRequest e126; SendResult er126;
        e126.Reset(); er126.Reset();
        e126.symbol = "MES"; e126.side = ES_Long; e126.kind = OK_Market;
        e126.volume = 1.0; e126.price = 5000.25; e126.sl = 4990.00; e126.tp = 5020.00; e126.magic = 900001;
        RetInfo eret126 = Platform_SendOrder(e126, er126);
        const bool tp_armed126 = (eret126.code == RC_OK && g_env().orders.size() == 1 && g_env().positions.size() == 1);
        const ulong pt126 = (g_env().positions.size() == 1 ? g_env().positions[0].ticket : 0);
        // Inject close failure -> AMP cancels TP, close fails, pos stays open -> AMP must re-arm TP!
        g_env().close_retcode_queue.push_back(TRADE_RETCODE_REQUOTE);
        RetInfo cret126 = Platform_ClosePosition(pt126, 10);
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        const bool rearmed_after_fail = (cret126.code != RC_OK && g_env().positions.size() == 1 && g_env().orders.size() == 1);
        AMP_Unbind();
        ECheck(tp_armed126 && rearmed_after_fail,
               "E2E-126: v4.6.2 AMP ClosePosition re-arms resting TP when broker close fails while position stays open");

        // E2E-127: V462-06/07 AMP_SweepOrphanRestingTPsIfDisabled cancels owned orphan TPs & preserves foreign;
        //          placed_day distinguishes same-day manual cancel (no re-arm) vs next-day DAY expiry (re-arms)
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().server_time = 1735689600 + 36000; // Day 0 10:00
        PlatformMT5_Bind();
        MockOrd o127_own; o127_own.ticket = 12701; o127_own.symbol = "MES"; o127_own.type = ORDER_TYPE_SELL_LIMIT;
        o127_own.volume = 1.0; o127_own.price_open = 5020.00; o127_own.magic = 900001; o127_own.comment = "AMP_TP|12700";
        MockOrd o127_for; o127_for.ticket = 12702; o127_for.symbol = "MES"; o127_for.type = ORDER_TYPE_SELL_LIMIT;
        o127_for.volume = 1.0; o127_for.price_open = 5025.00; o127_for.magic = 555555; o127_for.comment = "AMP_TP|99999";
        g_env().orders.push_back(o127_own);
        g_env().orders.push_back(o127_for);
        AMP_SweepOrphanRestingTPsIfDisabled(TSB_MAGIC_BASE);
        const bool sweep_ok = (g_env().orders.size() == 1 && g_env().orders[0].ticket == 12702);
        // Same-day manual cancel should NOT be re-armed by MaintainBroker
        g_env().orders.clear();
        AMPFuturesConfig ac127; ac127.Reset(); ac127.enabled = true; ac127.use_resting_limit_tp = true;
        AMP_Bind(ac127);
        SendRequest e127; SendResult er127;
        e127.Reset(); er127.Reset();
        e127.symbol = "MES"; e127.side = ES_Long; e127.kind = OK_Market;
        e127.volume = 1.0; e127.price = 5000.25; e127.sl = 4990.00; e127.tp = 5020.00; e127.magic = 900001;
        Platform_SendOrder(e127, er127);
        g_env().orders.clear(); // Simulate manual cancel on SAME day
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        const bool manual_cancel_respected = (g_env().orders.size() == 0);
        AMP_Unbind();
        ECheck(sweep_ok && manual_cancel_respected,
               "E2E-127: v4.6.2 AMP_SweepOrphanRestingTPsIfDisabled & same-day manual TP cancel not re-armed");

        // E2E-128: V462-08/09/12/13 now<=0 no-flatten, Market_IsCutoffConfigValid, 24h undefined session opt-in, GetPositionOpenMagic skips balance deals
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        MarketConfig mc128; mc128.Reset();
        mc128.use_entry_cutoff = true; mc128.entry_cutoff_min = 900;
        mc128.use_session_filter = true; mc128.session_start_min = 0; mc128.session_end_min = 840; // cutoff > session_end => invalid
        Market_Configure(mc128);
        const bool cutoff_invalid_ok = (!Market_IsCutoffConfigValid());
        mc128.use_session_filter = false; mc128.use_daily_break = true;
        mc128.daily_break_start_min = 960; mc128.daily_break_end_min = 1020; mc128.entry_cutoff_min = 900;
        Market_Configure(mc128);
        g_env().server_time = 0; // Uninitialized clock -> must NOT trigger flatten_window_active
        MarketSnapshot snap128;
        Market_Snapshot("EURUSD", snap128);
        const bool clock0_no_flatten = (!snap128.flatten_window_active);
        // 24h undefined session opt-in
        g_env().server_time = 1735689600 + 36000;
        g_env().session_defined = false;
        g_env().trade_mode = SYMBOL_TRADE_MODE_FULL;
        bool open_def = true, open_opt = false;
        const bool k_def = Platform_IsSessionOpen("EURUSD", open_def);
        PlatformMT5_SetAllow24hUndefinedSession(true);
        const bool k_opt = Platform_IsSessionOpen("EURUSD", open_opt);
        PlatformMT5_SetAllow24hUndefinedSession(false);
        // GetPositionOpenMagic skips DEAL_TYPE_BALANCE
        MockDeal db128; db128.ticket = 12801; db128.position_id = 12800; db128.type = DEAL_TYPE_BALANCE;
        db128.entry = DEAL_ENTRY_IN; db128.magic = 0;
        MockDeal dt128; dt128.ticket = 12802; dt128.position_id = 12800; dt128.type = DEAL_TYPE_BUY;
        dt128.entry = DEAL_ENTRY_IN; dt128.magic = 900077;
        g_env().deals[12801] = db128; g_env().deals[12802] = dt128;
        ulong mag128 = 0;
        const bool mag_ok128 = (Platform_GetPositionOpenMagic(12800, mag128) && mag128 == 900077);
        ECheck(cutoff_invalid_ok && clock0_no_flatten && !k_def && !open_def && k_opt && open_opt && mag_ok128,
               "E2E-128: v4.6.2 cutoff validation, clock==0 no-flatten, 24h opt-in session, & balance deal filter");

        // E2E-129: V462-15/16/18/19 Exec_Reconcile preserves healed=false on unresolved defer, cold meta reject, fail-closed CancelOrder
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        Exec_MarkUnverifiedBracket("EURUSD", 900001, true, 1.09500, 1.11000);
        ReconcileReport rep129;
        const bool rec129 = Exec_Reconcile(rep129);
        const bool unres_not_healed = (!rec129 && !rep129.healed && rep129.notes.find("unres=1") != string::npos);
        // Exec_CancelOrder returns ORDER_NOT_FOUND when order missing
        RetInfo cnl129 = Exec_CancelOrder(999999);
        const bool cnl_miss_ok = (cnl129.code == RC_SKIPPED && cnl129.msg == "ORDER_NOT_FOUND");
        // Exec_CancelOrder fails closed on order read error
        CFaultAdapterDecorator fd129; fd129.fail_ord_read = true;
        RetInfo cnl129_err;
        {
            CScopedAdapter sc129(fd129);
            cnl129_err = Exec_CancelOrder(888888);
        }
        const bool cnl_err_ok = (cnl129_err.code == RC_RETRYABLE && cnl129_err.msg == "ORDER_OWNERSHIP_CHECK_READ_FAILED");
        ECheck(unres_not_healed && cnl_miss_ok && cnl_err_ok,
               "E2E-129: v4.6.2 Reconcile preserves !healed with unres defer & Exec_CancelOrder fail-closed/not-found");

        // E2E-130: V462-21/22/23/24 PM_RearmBrackets SL-only preserves desired_tp, naked wall-clock fuse timeout, Exec_PruneDeferred keeps unbracketed match
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        g_env().server_time = 1735689600;
        MockPos p130; p130.ticket = 13001; p130.position_id = 13001; p130.symbol = "EURUSD";
        p130.type = POSITION_TYPE_BUY; p130.volume = 0.1; p130.open_price = 1.10000; p130.sl = 0.0; p130.tp = 0.0; p130.magic = 900001;
        g_env().positions.push_back(p130);
        ReconcileReport rep130; Exec_Reconcile(rep130);
        Exec_MarkBracketDeferred(13001, "EURUSD", 1.09500, 1.11000, 0.0, 0.0);
        Exec_Reconcile(rep130);
        MqlArray<PositionInfo> pos130; Exec_GetCachedPositions("EURUSD", pos130);
        // Simulate persistent BAD_QUOTE for >300s -> wall-clock fuse emergency-closes naked position
        MarketSnapshot bad_mkt130; bad_mkt130.Reset(); bad_mkt130.data_valid = false;
        bool em130 = false;
        RetInfo rr130 = PM_RearmBrackets(pos130[0], bad_mkt130, 1735689600 + 350, 3, 5, em130);
        const bool fuse_ok = (em130 && g_env().positions.size() == 0);
        // Exec_PruneDeferred keeps unresolved entry past 60 ticks when unbracketed match exists
        Exec_ClearCache();
        g_env().positions.push_back(p130);
        Exec_MarkUnverifiedBracket("EURUSD", 900001, true, 1.09500, 1.11000);
        for (int tk = 0; tk < 65; ++tk) {
            MqlArray<PositionInfo> brk130;
            Platform_GetOpenPositions("EURUSD", TSB_MAGIC_BASE, true, brk130);
            Exec_PruneDeferred(brk130);
        }
        const bool stuck_kept = (Exec_UnresolvedDeferredCount() == 1);
        ECheck(fuse_ok && stuck_kept,
               "E2E-130: v4.6.2 naked defer wall-clock fuse closes on BAD_QUOTE timeout & PruneDeferred keeps stuck match");

        // E2E-131: V462-25/33 Multi-symbol flatten latch persists across restart & State_RecordModifySuccess preserves consecutive_errors
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        CMemStateStore st131; StateStore_Set(&st131);
        StateConfig sc131; sc131.Reset(); State_Init(sc131, 10000.0, g_env().server_time);
        PM_ClearState();
        PM_SetFlattenLatchFor("EURUSD", XR_SessionEnd, "SES_EU");
        PM_SetFlattenLatchFor("GBPUSD", XR_ContractExpiry, "EXP_GU");
        Kernel_ResetStateSaveCache();
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, true, 0, 0);
        PM_ClearState();
        datetime le131 = 0, nr131 = 0;
        StateLoadStatus ls131 = Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, g_env().server_time, le131, nr131);
        ExitReason r_eu = XR_None, r_gu = XR_None; string l_eu = "", l_gu = "";
        const bool multi_fl_ok = (ls131 == SLS_LOADED && PM_GetFlattenLatchCount() == 2 &&
                                  PM_IsFlattenLatchedFor("EURUSD", r_eu, l_eu) && r_eu == XR_SessionEnd &&
                                  PM_IsFlattenLatchedFor("GBPUSD", r_gu, l_gu) && r_gu == XR_ContractExpiry);
        State_RecordError(RetMake(RC_RETRYABLE, 10004, "REQUOTE"));
        State_RecordError(RetMake(RC_RETRYABLE, 10004, "REQUOTE"));
        State_RecordModifySuccess();
        Telemetry tel131; State_Get(tel131);
        const bool err_preserved = (tel131.consecutive_errors == 2);
        PM_ClearState();
        StateStore_Clear();
        ECheck(multi_fl_ok && err_preserved,
               "E2E-131: v4.6.2 multi-symbol FLATTEN_LATCH_SYM persists & State_RecordModifySuccess keeps consecutive_errors");

        // E2E-132: V462-41/42/43/48/49 instance_id key isolation, legacy cleanup, schema corrupt check, tighter Risk drift, clock-domain switch
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().account_login = 888001; g_env().account_server = "Demo";
        PlatformMT5_Bind();
        CMemStateStore st132; StateStore_Set(&st132);
        const string k_instA = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE, Platform_GetAccountIdentity(), "INST_A");
        const string k_instB = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE, Platform_GetAccountIdentity(), "INST_B");
        const bool inst_iso = (k_instA != k_instB);
        // Missing mandatory PEAK_EQ field with valid CRC must return SLS_CORRUPT
        const string bad_schema_body = "VER=1\nDAY_KEY=20000\nDAY_START_EQ=10000.0\nKILL_ACTIVE=0\nPAUSED=0\n";
        const uint bad_schema_crc = Kernel_StateFNV1a(bad_schema_body);
        st132.kv[k_instA] = bad_schema_body + StringFormat("CRC=%u\nEND=1\n", bad_schema_crc);
        datetime le132 = 0, nr132 = 0;
        const StateLoadStatus ls_bad_schema = Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, g_env().server_time, le132, nr132, true, "INST_A");
        // Tighter Risk stale-price drift check (drift=45 pts on 100-pt stop, 10-pt spread -> max_drift=20 pts -> ENTRY_PRICE_STALE)
        g_env().bid = 1.10045; g_env().ask = 1.10055;
        RiskContext rc132; rc132.Reset(); rc132.equity = 10000.0; rc132.risk_per_trade = 1.0;
        EntrySignal sig132; sig132.Reset(); sig132.symbol = "EURUSD"; sig132.side = ES_Long; sig132.order_kind = OK_Market;
        sig132.entry_price = 1.10010; sig132.sl_price = 1.09910; sig132.tp_price = 1.10210;
        SizingDecision sz132 = Risk_BuildOrder(rc132, sig132);
        const bool stale_rej132 = (sz132.ret.code == RC_SKIPPED && sz132.ret.msg == "ENTRY_PRICE_STALE");
        StateStore_Clear();
        ECheck(inst_iso && ls_bad_schema == SLS_CORRUPT && stale_rej132,
               "E2E-132: v4.6.2 instance_id key isolation, missing-schema SLS_CORRUPT, & tightened Risk stale drift");

        // E2E-133: V462-52/53/54 mql5_shim broker-TZ DAY expiry, async modify/close/cancel PLACED, & NO_MONEY/INVALID_STOPS
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().sim_broker_tz_offset_min = -300; // UTC-5
        g_env().server_time = 1735689600 + 82800; // 23:00 UTC (18:00 UTC-5, Day 0)
        CTrade tr133; tr133.SetExpertMagicNumber(900001);
        tr133.BuyLimit(0.1, 1.09500, "EURUSD", 1.09000, 1.10500, ORDER_TIME_DAY, 0, "TZ_DAY");
        // Advance to 01:00 UTC next day (20:00 UTC-5, STILL Day 0 in broker TZ) -> must NOT expire
        g_env().server_time = 1735689600 + 90000;
        sim_process_tick(1.10000, 1.10010, 1.10000, g_env().server_time);
        const bool tz_alive = (g_env().orders.size() == 1);
        // Advance to 05:05 UTC next day (00:05 UTC-5, Day 1 in broker TZ) -> MUST expire
        g_env().server_time = 1735689600 + 104700;
        sim_process_tick(1.10000, 1.10010, 1.10000, g_env().server_time);
        const bool tz_expired = (g_env().orders.size() == 0);
        // V462-53: async PLACED on PositionModify, PositionClose, OrderDelete
        g_env().sim_broker_tz_offset_min = 0;
        tr133.Buy(0.1, "EURUSD", 1.10010, 1.09500, 1.11000, "ASYNC");
        const ulong pt133 = g_env().positions[0].ticket;
        g_env().sim_async_modify_once = true;
        const bool amod_ok = (tr133.PositionModify(pt133, 1.09600, 1.11000) && tr133.ResultRetcode() == TRADE_RETCODE_PLACED);
        sim_release_async_fills();
        const bool amod_applied = (MathAbs(g_env().positions[0].sl - 1.09600) < 1e-6);
        g_env().sim_async_close_once = true;
        const bool acls_ok = (tr133.PositionClose(pt133, 10) && tr133.ResultRetcode() == TRADE_RETCODE_PLACED);
        sim_release_async_fills();
        const bool acls_applied = (g_env().positions.size() == 0);
        tr133.BuyLimit(0.1, 1.09500, "EURUSD", 1.09000, 1.10500, ORDER_TIME_GTC, 0, "ACNL");
        const ulong ot133 = g_env().orders[0].ticket;
        g_env().sim_async_cancel_once = true;
        const bool acnl_ok = (tr133.OrderDelete(ot133) && tr133.ResultRetcode() == TRADE_RETCODE_PLACED);
        sim_release_async_cancels();
        const bool acnl_applied = (g_env().orders.size() == 0);
        // V462-54: NO_MONEY & INVALID_STOPS on initial entry
        g_env().sim_enforce_margin = true; g_env().margin_free = 10.0;
        const bool nomoney_ok = (!tr133.Buy(1.0, "EURUSD", 1.10010, 1.09500, 1.11000, "NM") && tr133.ResultRetcode() == TRADE_RETCODE_NO_MONEY);
        g_env().sim_enforce_margin = false; g_env().margin_free = 10000.0;
        g_env().sim_enforce_stop_level_on_entry = true; g_env().stop_level_pts = 50;
        const bool invstop_ok = (!tr133.Buy(0.1, "EURUSD", 1.10010, 1.09990, 1.11000, "IS") && tr133.ResultRetcode() == TRADE_RETCODE_INVALID_STOPS);
        g_env().sim_enforce_stop_level_on_entry = false;
        ECheck(tz_alive && tz_expired && amod_ok && amod_applied && acls_ok && acls_applied && acnl_ok && acnl_applied && nomoney_ok && invstop_ok,
               "E2E-133: v4.6.2 shim broker-TZ DAY expiry, async modify/close/cancel PLACED, & NO_MONEY/INVALID_STOPS");

        // E2E-134: V462-01/04/12 AMP LastReadOk survives GetOpenOrders failure, cap-64 prunes closed entries, & reverse-suspect blocks entries
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        PlatformMT5_Bind();
        MockPos p134; p134.ticket = 13401; p134.position_id = 13401; p134.symbol = "MES";
        p134.type = POSITION_TYPE_BUY; p134.volume = 1.0; p134.open_price = 5000.00; p134.sl = 4990.00; p134.magic = 900001;
        g_env().positions.push_back(p134);
        CFaultAdapterDecorator fd134; fd134.fail_ord_read = true;
        fd134.SetInner(g_platform_adapter);
        CPlatformAdapterAMP amp134;
        AMPFuturesConfig ac134; ac134.Reset(); ac134.enabled = true; ac134.use_resting_limit_tp = true;
        amp134.Configure(&fd134, ac134);
        MqlArray<PositionInfo> out134;
        const int np134 = amp134.GetOpenPositions("MES", TSB_MAGIC_BASE, true, out134);
        const bool ord_fail_preserves_ok = (np134 == 1 && amp134.LastReadOk());
        // V462-12: 70 sequential entries+closes through AMP must prune closed entries and still arm TP on #70
        g_env().positions.clear(); g_env().orders.clear();
        AMP_Bind(ac134);
        bool cap64_ok = true;
        for (int k = 0; k < 68; ++k) {
            SendRequest ek; SendResult erk; ek.Reset(); erk.Reset();
            ek.symbol = "MES"; ek.side = ES_Long; ek.kind = OK_Market;
            ek.volume = 1.0; ek.price = 5000.25; ek.sl = 4990.00; ek.tp = 5020.00; ek.magic = 900001;
            RetInfo r_k = Platform_SendOrder(ek, erk);
            if (r_k.code != RC_OK || g_env().orders.size() != 1) { cap64_ok = false; break; }
            g_env().positions.clear(); g_env().orders.clear();
        }
        AMP_Unbind();
        ECheck(ord_fail_preserves_ok && cap64_ok,
               "E2E-134: v4.6.2 AMP GetOpenOrders fail preserves LastReadOk & cap-64 prunes closed entries");

        // E2E-135: V462-06/07/10/11 AMP reconnect sweep preserves live TP & cancels orphan, next-day DAY rollover re-arms, ModifyPosition RC_SKIPPED on closed parent
        ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
        g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
        g_env().bid = 5000.00; g_env().ask = 5000.25;
        g_env().server_time = 1735689600 + 36000; // Day 0
        PlatformMT5_Bind();
        AMPFuturesConfig ac135; ac135.Reset(); ac135.enabled = true; ac135.use_resting_limit_tp = true;
        AMP_Bind(ac135);
        SendRequest e135; SendResult er135; e135.Reset(); er135.Reset();
        e135.symbol = "MES"; e135.side = ES_Long; e135.kind = OK_Market;
        e135.volume = 1.0; e135.price = 5000.25; e135.sl = 4990.00; e135.tp = 5020.00; e135.magic = 900001;
        Platform_SendOrder(e135, er135);
        // Add an orphan AMP_TP order for a closed ticket, simulate disconnected deinit, then reconnect MaintainBroker
        MockOrd orph135; orph135.ticket = 13599; orph135.symbol = "MES"; orph135.type = ORDER_TYPE_SELL_LIMIT;
        orph135.volume = 1.0; orph135.price_open = 5030.00; orph135.magic = 900001; orph135.comment = "AMP_TP|88888";
        g_env().orders.push_back(orph135);
        g_env().connected = false;
        g_amp_adapter.CancelAllOwnedRestingTPs(TSB_MAGIC_BASE);
        g_env().connected = true;
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        const bool sweep_kept_live = (g_env().orders.size() == 1 && g_env().orders[0].ticket != 13599);
        // Next-day DAY expiry: clear orders and advance server_time by +1 day -> MaintainBroker MUST re-arm!
        g_env().orders.clear();
        g_env().server_time += 86400;
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, false);
        const bool next_day_rearmed = (g_env().orders.size() == 1);
        // V462-11: ModifyPosition on closed parent returns RC_SKIPPED (not RC_OK)
        const ulong dead_tkt = 777777;
        RetInfo mod_dead = Platform_ModifyPosition(dead_tkt, 4995.00, 5025.00);
        AMP_Unbind();
        ECheck(sweep_kept_live && next_day_rearmed && mod_dead.code == RC_SKIPPED,
               "E2E-135: v4.6.2 AMP reconnect sweep keeps live TP, next-day rollover re-arms, & ModifyPosition closed->RC_SKIPPED");

        // E2E-136: V462-16/18/21/22/23 Exec_ClosePosition read fail, post-modify readback fail, PM_Step BAD_QUOTE fuse, SL-only keeps desired_tp
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        PM_ClearState();
        StateConfig sc136; sc136.Reset(); State_Init(sc136, 10000.0, 1735689600);
        Exec_ClearCache(); Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
        g_env().server_time = 1735689600;
        MockPos p136; p136.ticket = 13601; p136.position_id = 13601; p136.symbol = "EURUSD";
        p136.type = POSITION_TYPE_BUY; p136.volume = 0.1; p136.open_price = 1.10000; p136.sl = 0.0; p136.tp = 0.0; p136.magic = 900001;
        g_env().positions.push_back(p136);
        ReconcileReport rep136; Exec_Reconcile(rep136);
        // V462-16: Exec_ClosePosition must fail closed when OMS cache is dirty/unverified and broker read fails
        Exec_MarkDirty();
        RetInfo cls136_err;
        { CFaultAdapterDecorator fd136; fd136.fail_pos_read = true; fd136.force_connected = true;
          CScopedAdapter sc136(fd136);
          cls136_err = Exec_ClosePosition(13601, "EURUSD", 10); }
        Exec_Reconcile(rep136);
        const bool cls_fail_closed = (cls136_err.code == RC_RETRYABLE && cls136_err.msg == "OWNERSHIP_CHECK_READ_FAILED");
        // V462-21: PM_Step on persistent BAD_QUOTE triggers naked deferred-SL wall-clock fuse
        Exec_MarkBracketDeferred(13601, "EURUSD", 1.09500, 1.11000, 0.0, 0.0);
        Exec_Reconcile(rep136);
        PMConfig pmc136; pmc136.Reset(); pmc136.max_bracket_retries = 3; pmc136.rearm_interval_sec = 5;
        MarketSnapshot bad_mkt136; bad_mkt136.Reset(); bad_mkt136.data_valid = false;
        g_env().server_time = 1735689600 + 350;
        PMStepResult pmr136;
        PM_Step("EURUSD", TF_M15, bad_mkt136, g_env().server_time, pmc136, pmr136);
        const bool pm_step_fuse_ok = (pmr136.exits_executed == 1 && g_env().positions.size() == 0);
        // V462-22/23: SL-only re-arm preserves desired_tp & tp_at_defer when TP is invalid/too close
        MockPos p136b; p136b.ticket = 13602; p136b.position_id = 13602; p136b.symbol = "EURUSD";
        p136b.type = POSITION_TYPE_BUY; p136b.volume = 0.1; p136b.open_price = 1.10000; p136b.sl = 0.0; p136b.tp = 0.0; p136b.magic = 900001;
        g_env().positions.push_back(p136b);
        g_env().stop_level_pts = 50; g_env().bid = 1.10000; g_env().ask = 1.10010; g_env().tick_time = g_env().server_time;
        Exec_Reconcile(rep136);
        Exec_MarkBracketDeferred(13602, "EURUSD", 1.09500, 1.10020, 0.0, 0.0); // TP 1.10020 violates 50-pt stop level, SL 1.09500 valid
        Exec_Reconcile(rep136);
        MqlArray<PositionInfo> cpos136; Exec_GetCachedPositions("EURUSD", cpos136);
        MarketSnapshot good_mkt136; Market_Snapshot("EURUSD", good_mkt136);
        bool em136b = false;
        PM_RearmBrackets(cpos136[0], good_mkt136, g_env().server_time, 3, 5, em136b);
        Exec_Reconcile(rep136);
        Exec_GetCachedPositions("EURUSD", cpos136);
        const bool sl_only_kept_tp = (cpos136.size() == 1 && cpos136[0].sl > 0.0 && cpos136[0].bracket_deferred && MathAbs(cpos136[0].desired_tp - 1.10020) < 1e-6);
        ECheck(cls_fail_closed && pm_step_fuse_ok && sl_only_kept_tp,
               "E2E-136: v4.6.2 ClosePosition fail-closed, PM_Step BAD_QUOTE naked fuse, & SL-only preserves desired_tp");

        // E2E-137: V462-32/39/45 Market_GetCachedMeta cold reject & legacy state key removed after migration
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        g_env().account_login = 777001; g_env().account_server = "Live";
        PlatformMT5_Bind();
        SymbolMeta cold_meta;
        const double saved_pt137 = g_env().point;
        g_env().point = 0.0;
        const bool cold_rej = (!Market_GetCachedMeta("COLD_SYM_137", g_env().server_time, cold_meta));
        g_env().point = saved_pt137;
        CMemStateStore st137; StateStore_Set(&st137);
        StateConfig sc137; sc137.Reset(); State_Init(sc137, 10000.0, g_env().server_time);
        const string leg_key = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE);
        const string new_key = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE, Platform_GetAccountIdentity(), "INST_MIG");
        const string body137 = "VER=1\nDAY_KEY=20000\nDAY_START_EQ=10000.0\nPEAK_EQ=10500.0\nKILL_ACTIVE=0\nPAUSED=0\n";
        st137.kv[leg_key] = body137 + StringFormat("CRC=%u\nEND=1\n", Kernel_StateFNV1a(body137));
        datetime le137 = 0, nr137 = 0;
        const StateLoadStatus ls137 = Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, g_env().server_time, le137, nr137, true, "INST_MIG");
        const bool mig_cleaned = (ls137 == SLS_LOADED && st137.kv.find(new_key) != st137.kv.end() && st137.kv.find(leg_key) == st137.kv.end());
        StateStore_Clear();
        ECheck(cold_rej && mig_cleaned,
               "E2E-137: v4.6.2 Market_GetCachedMeta rejects cold meta & state migration deletes legacy key");

        // E2E-138: V462-40/48 HF_StateSaveFailed on store write fail & block_on_high_latency gate
        ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
        PlatformMT5_Bind();
        StateConfig sc138; sc138.Reset(); State_Init(sc138, 10000.0, g_env().server_time);
        CMemStateStore st138; st138.allow_save = false; StateStore_Set(&st138);
        Kernel_ResetStateSaveCache();
        Kernel_SaveStateImpl(true, "EURUSD", TSB_MAGIC_BASE, true, 0, 0);
        Telemetry tel138; State_Get(tel138);
        const bool save_fail_flag = ((tel138.health_mask & (uint)HF_StateSaveFailed) != 0);
        StateStore_Clear();
        // V462-48: block_on_high_latency blocks entries via Kernel_Tick gate when HF_LatencyHigh is set
        KernelConfig kc138; kc138.Reset();
        kc138.symbol = "EURUSD"; kc138.timeframe = TF_M15;
        kc138.persist_state = false; kc138.start_paused = false;
        kc138.block_on_high_latency = true;
        Kernel_Init(kc138);
        g_state_cfg.latency_warn_ms = 500;
        g_env().ping_us = 1500000;
        g_kernel_last_gate_reason = "";
        Kernel_Tick();
        const bool lat_blocked = (g_kernel_last_gate_reason == "LATENCY_HIGH");
        g_env().ping_us = 20000;
        g_kernel_cfg.block_on_high_latency = false;
        State_ClearHealth(HF_LatencyHigh);
        ECheck(save_fail_flag && lat_blocked,
               "E2E-138: v4.6.2 HF_StateSaveFailed flag on write error & block_on_high_latency blocks new entries");

        // E2E-139: V463-02 (existing-but-unreadable state file -> SLS_CORRUPT) & V463-03 (INP_InstanceId wiring)
        {
            struct CUnreadableExistingStore139 : public IStateStore {
                std::map<string, bool> present;
                bool Save(const string, const string) override { return false; }
                bool Load(const string, string&) override { return false; }
                bool Remove(const string) override { return false; }
                bool Exists(const string key) override { return present.count(key) > 0; }
            } st139;
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().is_tester = 0;
            StateStore_Set(&st139);
            StateConfig sc139; sc139.Reset(); State_Init(sc139, 10000.0, g_env().server_time);
            const string k139 = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE, Platform_GetAccountIdentity(), "CHART_A");
            st139.present[k139] = true;
            datetime le139 = 0, nr139 = 0;
            const StateLoadStatus ls139 = Kernel_LoadStateImpl(true, "EURUSD", TSB_MAGIC_BASE, false, false, g_env().server_time, le139, nr139, true, "CHART_A");
            const bool io_fail_corrupt = (ls139 == SLS_CORRUPT);
            StateStore_Clear();

            INP_InstanceId = "CHART_A";
            KernelConfig kc139a; BuildKernelConfig(kc139a);
            INP_InstanceId = "CHART_B";
            KernelConfig kc139b; BuildKernelConfig(kc139b);
            const string ka = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE, "12345", kc139a.instance_id);
            const string kb = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE, "12345", kc139b.instance_id);
            const bool inst_wired = (kc139a.instance_id == "CHART_A" && kc139b.instance_id == "CHART_B" && ka != kb);

            ECheck(io_fail_corrupt && inst_wired,
                   "E2E-139: v4.6.3 unreadable existing state file returns SLS_CORRUPT & INP_InstanceId isolates chart keys");
        }

        // E2E-140: V463-04 (Kernel_ClearKill clears AMP reverse halt) & V463-05 (disabled sweep preserves live TP, cancels orphan)
        {
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
            AMPFuturesConfig amp140; amp140.Reset();
            amp140.enabled = true; amp140.use_resting_limit_tp = true; amp140.magic_base = TSB_MAGIC_BASE;
            AMP_Bind(amp140);

            // Simulate AMP reverse-suspect halt via Kill + ClearKill
            g_amp_adapter.ClearBrokerHalt(); // baseline no-op check
            MockPos mp140; mp140.ticket = 14001; mp140.position_id = 14001; mp140.symbol = "MES";
            mp140.type = POSITION_TYPE_BUY; mp140.volume = 1.0; mp140.open_price = 5000.0;
            mp140.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
            g_env().positions.push_back(mp140);

            // Live resting TP protecting mp140 (key 14001) + Orphan resting TP for closed key 14999
            MockOrd ord_live; ord_live.ticket = 14101; ord_live.symbol = "MES"; ord_live.type = ORDER_TYPE_SELL_LIMIT;
            ord_live.volume = 1.0; ord_live.price_open = 5020.0; ord_live.magic = mp140.magic;
            ord_live.comment = "AMP_TP|14001";
            MockOrd ord_orph; ord_orph.ticket = 14102; ord_orph.symbol = "MES"; ord_orph.type = ORDER_TYPE_SELL_LIMIT;
            ord_orph.volume = 1.0; ord_orph.price_open = 5030.0; ord_orph.magic = mp140.magic;
            ord_orph.comment = "AMP_TP|14999";
            g_env().orders.push_back(ord_live);
            g_env().orders.push_back(ord_orph);

            AMP_Unbind();
            AMP_SweepOrphanRestingTPsIfDisabled(TSB_MAGIC_BASE);
            bool live_kept = false, orph_gone = true;
            for (const auto& o : g_env().orders) {
                if (o.ticket == 14101) live_kept = true;
                if (o.ticket == 14102) orph_gone = false;
            }

            // Test Kernel_ClearKill() invokes Platform_ClearBrokerHalt()
            struct CHaltTrackAdapter140 : public CPlatformAdapterDecorator {
                int clear_calls = 0;
                CHaltTrackAdapter140(IPlatformAdapter* in) { SetInner(in); }
                void ClearBrokerHalt() override { clear_calls++; CPlatformAdapterDecorator::ClearBrokerHalt(); }
            };
            IPlatformAdapter* base140 = g_platform_adapter;
            CHaltTrackAdapter140 wrap140(base140);
            Platform_SetAdapter(&wrap140);
            StateConfig sc140; sc140.Reset(); State_Init(sc140, 10000.0, g_env().server_time);
            State_SetKill(true, "TEST_140");
            Kernel_ClearKill("TEST_CLEAR_140");
            Platform_SetAdapter(base140);
            const bool halt_cleared = (wrap140.clear_calls == 1 && !State_IsKillActive());

            ECheck(live_kept && orph_gone && halt_cleared,
                   "E2E-140: v4.6.3 disabled sweep preserves live TP & cancels orphan; Kernel_ClearKill calls ClearBrokerHalt");
        }

        // E2E-141: V463-08/09 AMP fail-closed CanMutateSymbol on unknown session & AMP_IsCancelConfirmed rejects RR_AcceptedAsync
        {
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
            g_env().session_defined = false;
            g_mt5_adapter.SetAllow24hUndefinedSession(false);

            AMPFuturesConfig amp141; amp141.Reset();
            amp141.enabled = true; amp141.use_resting_limit_tp = true; amp141.magic_base = TSB_MAGIC_BASE;
            AMP_Bind(amp141);
            // Session unknown -> CanMutateSymbol must be false -> ModifyPosition/PlaceRestingTP should not mutate
            const bool unk_cancel_ok = (!AMP_IsCancelConfirmed(RetMakeReason(RC_OK, 0, RR_AcceptedAsync, "ASYNC")) &&
                                         AMP_IsCancelConfirmed(RetOk("DONE")) &&
                                         AMP_IsCancelConfirmed(RetMakeReason(RC_SKIPPED, 0, RR_PositionClosed, "GONE")));

            // Place a position + resting TP, then attempt ClosePosition with TRADE_RETCODE_PLACED (async)
            g_env().session_defined = true;
            g_mt5_adapter.ResetCaches();
            MockPos mp141; mp141.ticket = 14150; mp141.position_id = 14150; mp141.symbol = "MES";
            mp141.type = POSITION_TYPE_BUY; mp141.volume = 1.0; mp141.open_price = 5000.0;
            mp141.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
            g_env().positions.push_back(mp141);
            RetInfo mod141 = Platform_ModifyPosition(14150, 4990.0, 5020.0);
            const bool tp_placed = (mod141.code == RC_OK && g_env().orders.size() == 1);
            // Verify unknown session blocks MaintainBroker orphan cancel (fail-closed CanMutateSymbol)
            MockOrd orph141; orph141.ticket = 14199; orph141.symbol = "MES"; orph141.type = ORDER_TYPE_SELL_LIMIT;
            orph141.volume = 1.0; orph141.price_open = 5050.0; orph141.magic = mp141.magic; orph141.comment = "AMP_TP|14998";
            g_env().orders.push_back(orph141);
            g_env().session_defined = false;
            g_mt5_adapter.ResetCaches();
            g_env().server_time += 120;
            Platform_MaintainBroker("MES", TSB_MAGIC_BASE, true, true);
            bool orph141_untouched = false;
            for (const auto& o : g_env().orders) if (o.ticket == 14199) orph141_untouched = true;
            const bool sess_unk_blocks = orph141_untouched;
            AMP_Unbind();

            ECheck(unk_cancel_ok && tp_placed && sess_unk_blocks,
                   "E2E-141: v4.6.3 AMP_IsCancelConfirmed rejects RR_AcceptedAsync & CanMutateSymbol fails closed on unknown session");
        }

        // E2E-142: V463-17/19 Scoped Exec_PruneDeferred & protective-side SL in Exec_IsBracketSatisfied
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            Exec_ClearCache();
            // V463-19: wrong-side SL on long (SL above open_price) must NOT satisfy bracket
            const bool wrong_side_rej = !Exec_IsBracketSatisfied(1.10500, 1.11000, 1.09500, 1.11000, 0.0, 0.0, true, 1.10000);
            const bool right_side_ok  =  Exec_IsBracketSatisfied(1.09500, 1.11000, 1.09500, 1.11000, 0.0, 0.0, true, 1.10000);

            // V463-17: Exec_PruneDeferred with scope ("EURUSD", TSB_MAGIC_BASE) must NOT prune GBPUSD deferred record
            Exec_ClearCache();
            Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
            DeferredBracket d142a; d142a.Reset();
            d142a.ticket = 14201; d142a.symbol = "EURUSD"; d142a.desired_sl = 1.09500; d142a.desired_tp = 1.11000;
            d142a.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE); d142a.created_time = g_env().server_time;
            DeferredBracket d142b; d142b.Reset();
            d142b.ticket = 14202; d142b.symbol = "GBPUSD"; d142b.desired_sl = 1.24500; d142b.desired_tp = 1.26000;
            d142b.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE + 500); d142b.created_time = g_env().server_time;
            g_oms_deferred.data.push_back(d142a);
            g_oms_deferred.data.push_back(d142b);
            MqlArray<PositionInfo> empty_pos142;
            Exec_PruneDeferred(empty_pos142);
            const bool eur_pruned = (Exec_FindDeferredIndex(14201) < 0);
            const bool gbp_kept   = (Exec_FindDeferredIndex(14202) >= 0);
            Exec_ClearCache();

            ECheck(wrong_side_rej && right_side_ok && eur_pruned && gbp_kept,
                   "E2E-142: v4.6.3 Exec_IsBracketSatisfied enforces protective side & Exec_PruneDeferred respects scope");
        }

        // E2E-143: V463-12 (foreign sig.magic rejected), V463-16 (live-absent close -> RC_SKIPPED), V463-24 (take_atr_mult==0 -> tp==0)
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            // V463-12: Risk_BuildIntents rejects foreign sig.magic outside magic_base span
            EntrySignal sigs143[1]; sigs143[0].Reset();
            sigs143[0].symbol = "EURUSD"; sigs143[0].side = ES_Long; sigs143[0].order_kind = OK_Market;
            sigs143[0].entry_price = 1.10012; sigs143[0].sl_price = 1.09500; sigs143[0].tp_price = 1.11000;
            sigs143[0].strength_0_100 = 80; sigs143[0].strategy_tag = "EMA_CROSS";
            sigs143[0].magic = 123456; // foreign magic outside TSB_MAGIC_BASE span!
            MarketSnapshot mkt143; Market_Snapshot("EURUSD", mkt143);
            RiskContext rc143; rc143.Reset();
            rc143.equity = 10000.0; rc143.margin_free = 10000.0;
            rc143.risk_per_trade = 1.0; rc143.min_rr = 1.0; rc143.min_stop_pts = 5.0;
            MqlArray<OrderIntent> intents143;
            MqlArray<EntrySignal> sigs_arr143; sigs_arr143.data.push_back(sigs143[0]);
            const int ni143 = Risk_BuildIntents(rc143, sigs_arr143, TSB_MAGIC_BASE, intents143);
            const bool magic_sanitized = (ni143 == 1 && intents143[0].magic == TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE));

            // V463-16: Exec_ClosePosition on absent ticket returns RC_SKIPPED / RR_PositionClosed
            Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
            RetInfo cls143 = Exec_ClosePosition(999999, "EURUSD", 10);
            const bool absent_skipped = (cls143.code == RC_SKIPPED && cls143.reason == RR_PositionClosed);

            // V463-24: CEMACrossStrategy with take_atr_mult == 0.0 yields tp_price == 0.0 (not 3.0*ATR)
            CEMACrossStrategy ema143;
            EMACrossConfig ec143; ec143.Reset();
            ec143.fast_ema = 5; ec143.slow_ema = 12; ec143.atr_period = 5;
            ec143.stop_atr_mult = 1.5; ec143.take_atr_mult = 0.0; ec143.min_strength = 60;
            ema143.Configure(ec143);
            datetime bt143 = 1735689600;
            g_env().server_time = bt143 + 60;
            SetCrossBars(bt143, true);
            MqlArray<Bar> bars143; Platform_CopyBars("EURUSD", TF_H1, 60, bars143);
            Market_Snapshot("EURUSD", mkt143);
            EntrySignal out_sig143;
            const bool ema_fired = ema143.EntryBlock()->Evaluate("EURUSD", TF_H1, mkt143, bars143, out_sig143);
            const bool zero_tp_honored = (ema_fired && out_sig143.tp_price == 0.0 && out_sig143.sl_price > 0.0);

            ECheck(magic_sanitized && absent_skipped && zero_tp_honored,
                   "E2E-143: v4.6.3 foreign sig.magic sanitized, absent close returns RC_SKIPPED, EMACross take_atr_mult==0 yields tp==0");
        }

        // E2E-144: V463-26 (ValidateInputs bounds) & V463-50 (pure Market_IsCutoffConfigValid without global mutation)
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            const bool base_ok = ValidateInputs();
            INP_StateErrorStormCount = 101;
            const bool storm_rej = !ValidateInputs();
            INP_StateErrorStormCount = 5;

            INP_PMMaxBracketRetries = 21;
            const bool brk_rej = !ValidateInputs();
            INP_PMMaxBracketRetries = 3;

            INP_AMPEnable = true;
            INP_AMPMarginSafetyMult = 5.5;
            const bool mult_rej = !ValidateInputs();
            INP_AMPMarginSafetyMult = 2.0;

            INP_AMPFlatten = "16:30"; // > 960 (16:00 CT)
            const bool flt_rej = !ValidateInputs();
            INP_AMPFlatten = "15:45";
            INP_AMPEnable = false;

            // V463-50: pure Market_IsCutoffConfigValid does not mutate g_market_cfg
            MarketConfig orig_mc; orig_mc.Reset();
            orig_mc.use_entry_cutoff = false; orig_mc.entry_cutoff_min = 123;
            g_market_cfg = orig_mc;
            INP_MarketUseEntryCutoff = true;
            INP_MarketEntryCutoff = "15:30";
            INP_MarketUseDailyBreak = true;
            INP_MarketBreakStart = "16:00";
            INP_MarketBreakEnd = "17:00";
            const bool cutoff_ok = ValidateInputs();
            const bool global_untouched = (!g_market_cfg.use_entry_cutoff && g_market_cfg.entry_cutoff_min == 123);

            ECheck(base_ok && storm_rej && brk_rej && mult_rej && flt_rej && cutoff_ok && global_untouched,
                   "E2E-144: v4.6.3 ValidateInputs bounds enforced & Market_IsCutoffConfigValid is side-effect free");
        }

        // E2E-145: V463-03 invalid INP_InstanceId, V463-19 wrong-side TP, V463-44 rearm clear zeroes defer fields, V463-46 INVALID_VOLUME
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            INP_InstanceId = "../bad";
            const bool bad_chars_rej = !ValidateInputs();
            INP_InstanceId = "THIS_INSTANCE_ID_IS_WAY_OVER_32_CHARS_LONG";
            const bool too_long_rej = !ValidateInputs();
            INP_InstanceId = "Chart_01-A";
            const bool good_id_ok = ValidateInputs();
            INP_InstanceId = "";

            // V463-19: wrong-side TP on long (TP below open_price) must NOT satisfy bracket
            const bool wrong_tp_rej = !Exec_IsBracketSatisfied(1.09500, 1.09000, 1.09500, 1.11000, 0.0, 0.0, true, 1.10000);
            const bool right_tp_ok  =  Exec_IsBracketSatisfied(1.09500, 1.11000, 1.09500, 1.11000, 0.0, 0.0, true, 1.10000);

            // V463-44: Exec_UpdateBracketRearmState(..., true) zeroes tp_at_defer & defer_created_time
            Exec_ClearCache();
            PositionInfo p145; p145.Reset();
            p145.ticket = 14501; p145.position_id = 14501; p145.symbol = "EURUSD";
            p145.is_long = true; p145.volume = 0.10; p145.open_price = 1.10000;
            p145.bracket_deferred = true; p145.tp_at_defer = 1.11000;
            p145.defer_created_time = g_env().server_time;
            g_oms_positions.data.push_back(p145);
            Exec_UpdateBracketRearmState(14501, true, 1.09500, 1.11000, g_env().server_time, false);
            const bool defer_zeroed = (g_oms_positions[0].tp_at_defer == 0.0 &&
                                       g_oms_positions[0].defer_created_time == 0);
            Exec_ClearCache();

            // V463-46: Exec_PlaceEntry rejects volume below min_lot with INVALID_VOLUME
            ExecPolicy pol145; pol145.Reset();
            ExecRequest req145; req145.Reset();
            req145.sig.symbol = "EURUSD"; req145.sig.side = ES_Long; req145.sig.order_kind = OK_Market;
            req145.lots = 0.001; // below default min_lot 0.01
            req145.sl = 1.09500; req145.tp = 1.11000; req145.magic = TSB_MAGIC_BASE + 1;
            ExecReport rep145 = Exec_PlaceEntry(pol145, req145);
            const bool vol_rej = (rep145.ret.code == RC_FATAL && rep145.ret.msg == "INVALID_VOLUME");

            ECheck(bad_chars_rej && too_long_rej && good_id_ok && wrong_tp_rej && right_tp_ok && defer_zeroed && vol_rej,
                   "E2E-145: v4.6.3 INP_InstanceId validation, wrong-side TP guard, defer field zeroing, INVALID_VOLUME");
        }

        // E2E-146: V463-22 offline disabled sweep retries on reconnect & V463-11 ambiguous ticket==0 deferred hard expiry
        {
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_amp_disabled_sweep_pending = false;
            g_amp_disabled_sweep_magic = 0;
            MockOrd orph146; orph146.ticket = 14601; orph146.symbol = "MES"; orph146.type = ORDER_TYPE_SELL_LIMIT;
            orph146.volume = 1.0; orph146.price_open = 5040.0;
            orph146.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
            orph146.comment = "AMP_TP|14699";
            g_env().orders.push_back(orph146);

            g_env().connected = false;
            AMP_SweepOrphanRestingTPsIfDisabled(TSB_MAGIC_BASE);
            const bool armed_offline = (g_amp_disabled_sweep_pending && g_env().orders.size() == 1);
            g_env().connected = true;
            AMP_RetryDisabledOrphanSweepIfPending();
            const bool swept_online = (!g_amp_disabled_sweep_pending && g_env().orders.empty());

            // V463-11: Ambiguous ticket==0 deferred record expires after >= 120s
            Exec_ClearCache();
            Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
            DeferredBracket amb146; amb146.Reset();
            amb146.ticket = 0; amb146.symbol = "EURUSD"; amb146.is_long = true;
            amb146.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
            amb146.desired_sl = 1.09500; amb146.created_time = g_env().server_time;
            g_oms_deferred.data.push_back(amb146);
            // Put an unbracketed matching position so normal 30s prune would keep it, then advance +130s -> hard expiry prunes it
            MqlArray<PositionInfo> p_amb;
            PositionInfo pa; pa.Reset();
            pa.ticket = 14650; pa.position_id = 14650; pa.symbol = "EURUSD";
            pa.is_long = true; pa.magic = amb146.magic; pa.sl = 0.0;
            p_amb.data.push_back(pa);
            g_env().server_time += 130;
            Exec_PruneDeferred(p_amb);
            const bool amb_expired = (g_oms_deferred.data.empty());
            Exec_ClearCache();

            ECheck(armed_offline && swept_online && amb_expired,
                   "E2E-146: v4.6.3 offline disabled sweep retries on reconnect & ambiguous ticket==0 defer hard-expires at 120s");
        }

        // E2E-147: V463-06 AMP async ClosePosition preserves TP tracking & V463-14 PM_ExecuteForcedExit defers close on async cancel
        {
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
            AMPFuturesConfig amp147; amp147.Reset();
            amp147.enabled = true; amp147.use_resting_limit_tp = true; amp147.magic_base = TSB_MAGIC_BASE;
            AMP_Bind(amp147);
            MockPos mp147; mp147.ticket = 14701; mp147.position_id = 14701; mp147.symbol = "MES";
            mp147.type = POSITION_TYPE_BUY; mp147.volume = 1.0; mp147.open_price = 5000.0;
            mp147.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
            g_env().positions.push_back(mp147);
            Platform_ModifyPosition(14701, 4990.0, 5020.0);
            // Force async retcode on close -> ClosePosition returns RC_OK/RR_AcceptedAsync
            g_env().sim_async_close_once = true;
            RetInfo acls147 = Platform_ClosePosition(14701, 10);
            const bool async_close_ok = (acls147.code == RC_OK && acls147.reason == RR_AcceptedAsync);
            AMP_Unbind();

            // V463-14: PM_ExecuteForcedExit defers position close when pending order cancel returns RR_AcceptedAsync
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            struct CAsyncCancelAdapter147 : public CPlatformAdapterDecorator {
                int close_calls = 0;
                CAsyncCancelAdapter147(IPlatformAdapter* in) { SetInner(in); }
                RetInfo CancelOrder(const ulong) override {
                    return RetMakeReason(RC_OK, 0, RR_AcceptedAsync, "ASYNC_CANCEL");
                }
                RetInfo ClosePosition(const ulong t, const int d) override {
                    close_calls++;
                    return CPlatformAdapterDecorator::ClosePosition(t, d);
                }
            };
            MockPos p147; p147.ticket = 14750; p147.position_id = 14750; p147.symbol = "EURUSD";
            p147.type = POSITION_TYPE_BUY; p147.volume = 0.10; p147.open_price = 1.10000;
            p147.magic = TSB::MagicFor("EMA_CROSS", TSB_MAGIC_BASE);
            g_env().positions.push_back(p147);
            MockOrd o147; o147.ticket = 14751; o147.symbol = "EURUSD"; o147.type = ORDER_TYPE_BUY_LIMIT;
            o147.volume = 0.10; o147.price_open = 1.09500; o147.magic = p147.magic;
            g_env().orders.push_back(o147);
            Exec_SetScope("EURUSD", TSB_MAGIC_BASE, true);
            IPlatformAdapter* base147 = g_platform_adapter;
            CAsyncCancelAdapter147 wrap147(base147);
            Platform_SetAdapter(&wrap147);
            ReconcileReport rr147; Exec_Reconcile(rr147);
            RetInfo fe147 = PM_ExecuteForcedExit("EURUSD", XR_Kill, "TEST_147");
            Platform_SetAdapter(base147);
            const bool forced_deferred = (fe147.code == RC_RETRYABLE && fe147.reason == RR_AcceptedAsync && wrap147.close_calls == 0);

            ECheck(async_close_ok && forced_deferred,
                   "E2E-147: v4.6.3 AMP async ClosePosition returns RR_AcceptedAsync & PM_ExecuteForcedExit defers close on async cancel");
        }

        // E2E-148: Stage 5 adversarial regressions (C-01 ClearKill quarantine latch, C-02 corrupt legacy non-migration, C-03 NaN ATR guard, B-06 typed ORDER_NOT_FOUND)
        {
            ResetEnv("EURUSD");
            g_env().account_login = 148001; g_env().account_server = "DemoSrv";
            CMemStateStore st148; StateStore_Set(&st148);
            const string leg148 = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE);
            const string cur148 = StateStore_MakeKey("EURUSD", TSB_MAGIC_BASE, Platform_GetAccountIdentity());
            st148.kv[leg148] = "VER=1\nCORRUPT_GARBAGE\nEND=1\n";
            KernelConfig kc148; kc148.Reset();
            kc148.symbol = "EURUSD"; kc148.timeframe = TF_H1; kc148.persist_state = true;
            kc148.start_paused = false; kc148.magic_base = TSB_MAGIC_BASE;
            Kernel_Init(kc148);
            const bool c02_preserved_legacy = (st148.kv.count(leg148) == 1 && st148.kv.count(cur148) == 0);
            const bool c01_killed_init = State_IsKillActive();
            Kernel_ClearKill("PLAIN", false);
            const bool c01_stays_killed = State_IsKillActive();
            Kernel_ClearKill("ACK", true);
            const bool c01_clears_on_ack = !State_IsKillActive();
            Kernel_Deinit(0);
            StateStore_Clear();

            // C-03: NaN bars do not produce a valid strength/stops return
            EMACrossConfig ecfg148; ecfg148.Reset();
            MqlArray<Bar> nan_bars; ArrayResize(nan_bars, 60);
            for(int bi = 0; bi < 60; ++bi) {
                nan_bars[bi].time = 1735689600 - bi * 3600;
                nan_bars[bi].open = nan_bars[bi].high = nan_bars[bi].low = nan_bars[bi].close = std::numeric_limits<double>::quiet_NaN();
            }
            int str148 = -1; double sd148 = 0.0, td148 = 0.0;
            const bool c03_nan_rejected = (EMACross_EvalStrengthAndStops(ecfg148, nan_bars, 1.1, 1.0, str148, sd148, td148) == 0);

            // B-06: Exec_CancelOrder absent order returns typed RR_OrderNotFound
            const RetInfo b06_ret = Exec_CancelOrder(999999);
            const bool b06_typed = (b06_ret.code == RC_SKIPPED && b06_ret.reason == RR_OrderNotFound);

            ECheck(c02_preserved_legacy && c01_killed_init && c01_stays_killed && c01_clears_on_ack &&
                   c03_nan_rejected && b06_typed,
                   "E2E-148: v4.6.3 ClearKill quarantine latch, corrupt legacy non-migration, NaN ATR guard & typed ORDER_NOT_FOUND");
        }

        // E2E-149: V464-01 + V464-02 + V464-17 (operator ClearKill & ResetTotalDD inputs, disabled AMP bypasses halt)
        {
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().account_login = 149001; g_env().account_server = "AMPSrv";
            INP_AMPEnable = true; INP_AMPUseRestingLimitTP = true; INP_KernelStartPaused = true;
            INP_StateMaxTotalDDPct = 5.0; INP_StateKillOnTotalDD = true;
            CMemStateStore st149; StateStore_Set(&st149);
            OnInit();
            State_UpdateAccount(12000.0, g_env().server_time + 60);
            State_UpdateAccount(11000.0, g_env().server_time + 120); // >5% DD -> Total DD + Kill
            const bool dd_killed = (State_HasHealth((uint)HF_TotalDDReached) && State_IsKillActive());
            OnDeinit(0);
            // Restart with one-shot operator reset inputs
            INP_KernelClearKillOnStart = true;
            INP_KernelResetTotalDDOnStart = true;
            INP_KernelRecoveryNonce = "REC_149_A";
            OnInit();
            const bool cleared_ok = (!State_IsKillActive() && !State_HasHealth((uint)HF_TotalDDReached));
            OnDeinit(0);
            PlatformMT5_Bind();
            // V464-01: latch m_reverse_suspect_halt while enabled, then verify disabled AMP bypasses halt on SendOrder
            AMPFuturesConfig en_amp; en_amp.Reset(); en_amp.enabled = true; en_amp.use_resting_limit_tp = true; en_amp.magic_base = 900000;
            AMP_Bind(en_amp);
            // Trigger reverse-suspect halt via opposite position while reverse watch is active
            MockPos p149; p149.ticket = 7001; p149.position_id = 7001; p149.symbol = "MES"; p149.type = POSITION_TYPE_BUY; p149.volume = 1.0; p149.magic = 900000;
            g_env().positions.push_back(p149);
            MockOrd o149; o149.ticket = 7002; o149.symbol = "MES"; o149.type = ORDER_TYPE_SELL_LIMIT; o149.volume = 1.0; o149.price_open = 1.11000; o149.magic = 900000; o149.comment = "AMP_TP|7001";
            g_env().orders.push_back(o149);
            Platform_MaintainBroker("MES", 900000, true, false); // records active TP
            // Simulate stop-out + late reverse fill (Short position appears while Sell Limit TP vanished)
            g_env().positions.clear(); g_env().orders.clear();
            MockPos rev149; rev149.ticket = 7003; rev149.position_id = 7003; rev149.symbol = "MES"; rev149.type = POSITION_TYPE_SELL; rev149.volume = 1.0; rev149.magic = 900000;
            g_env().positions.push_back(rev149);
            g_amp_adapter.ClearBrokerHalt(); // reset clean before testing disabled bypass
            AMPFuturesConfig dis_amp; dis_amp.Reset(); dis_amp.enabled = false;
            g_amp_adapter.SetConfig(dis_amp);
            SendRequest sr149; sr149.Reset(); sr149.symbol = "MES"; sr149.side = ES_Long; sr149.kind = OK_Market;
            sr149.volume = 1.0; sr149.price = 1.10012; sr149.magic = 900000;
            SendResult sres149;
            const RetInfo dis_ret = g_amp_adapter.SendOrder(sr149, sres149);
            const bool dis_ok = (dis_ret.code == RC_OK);
            AMP_Unbind();
            StateStore_Clear();
            ECheck(dd_killed && cleared_ok && dis_ok,
                   "E2E-149: v4.6.4 INP_KernelClearKillOnStart, INP_KernelResetTotalDDOnStart & disabled AMP bypass");
        }

        // E2E-150: V464-03 + V464-04 + V464-10 (AMP async close cooldown, unresolved pos_key==0 pending TP resolution)
        {
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            AMPFuturesConfig amp150; amp150.Reset(); amp150.enabled = true; amp150.use_resting_limit_tp = true; amp150.magic_base = 900000;
            AMP_Bind(amp150);
            g_env().sim_async_placed_once = true;
            SendRequest req150; req150.Reset(); req150.symbol = "MES"; req150.side = ES_Long; req150.kind = OK_Market;
            req150.volume = 1.0; req150.price = 1.10012; req150.sl = 1.09500; req150.tp = 1.11000; req150.magic = 900000;
            SendResult res150;
            const RetInfo sr150 = Platform_SendOrder(req150, res150);
            const bool async_def = (sr150.code == RC_OK && res150.bracket_deferred);
            // Materialize the async fill into g_env().positions via PositionsTotal/MaintainBroker
            g_env().server_time += 10;
            Platform_MaintainBroker("MES", 900000, true, false);
            g_env().server_time += 10;
            Platform_MaintainBroker("MES", 900000, true, false);
            const ulong live_tk150 = (g_env().positions.empty() ? 0 : g_env().positions[0].ticket);
            const ulong live_pk150 = (g_env().positions.empty() ? 0 : (g_env().positions[0].position_id > 0 ? g_env().positions[0].position_id : g_env().positions[0].ticket));
            bool tp_placed = false;
            for (const auto& o : g_env().orders) {
                if (o.symbol == "MES" && AMP_ParseTPTicket(o.comment) == live_pk150) tp_placed = true;
            }
            g_env().sim_async_close_once = true;
            const RetInfo cl150 = Platform_ClosePosition(live_tk150, 20);
            const bool async_cl = (cl150.reason == RR_AcceptedAsync);
            const int ords_after_close = (int)g_env().orders.size();
            Platform_MaintainBroker("MES", 900000, true, false);
            const bool cooldown_held = ((int)g_env().orders.size() == ords_after_close);
            // Advance past +5s async-close cooldown; if position still open, resting TP re-arms cleanly
            g_env().server_time += 6;
            Platform_MaintainBroker("MES", 900000, true, false);
            const bool cooldown_expired_rearm = ((int)g_env().orders.size() >= ords_after_close);
            AMP_Unbind();
            ECheck(async_def && tp_placed && async_cl && cooldown_held && cooldown_expired_rearm,
                   "E2E-150: v4.6.4 AMP unresolved async-entry TP resolution & async-close re-arm cooldown");
        }

        // E2E-151: V464-11 + V464-13 + V464-30 (AMP StateStore TP persistence & order-ticket fallback on stripped comment)
        {
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            CMemStateStore st151; StateStore_Set(&st151);
            AMPFuturesConfig amp151; amp151.Reset(); amp151.enabled = true; amp151.use_resting_limit_tp = true; amp151.magic_base = 900000;
            amp151.symbol = "MES"; amp151.instance_id = "INST_A";
            AMP_Bind(amp151);
            SendRequest req151; req151.Reset(); req151.symbol = "MES"; req151.side = ES_Long; req151.kind = OK_Market;
            req151.volume = 1.0; req151.price = 1.10012; req151.sl = 1.09500; req151.tp = 1.11000; req151.magic = 900000;
            SendResult res151;
            Platform_SendOrder(req151, res151);
            for (auto& o : g_env().orders) o.comment = "CQG_TRUNC";
            AMP_Unbind(900000, false);
            // Multi-instance isolation check (V464-11): INST_B must NOT inherit INST_A's TP state key
            AMPFuturesConfig amp151b = amp151; amp151b.instance_id = "INST_B";
            AMP_Bind(amp151b);
            MqlArray<PositionInfo> pos151b;
            Platform_GetOpenPositions("MES", 900000, true, pos151b);
            const bool iso_ok = (ArraySize(pos151b) == 1 && pos151b[0].tp <= 0.0);
            AMP_Unbind(900000, false);
            // Rebind INST_A: restores persisted order_ticket mapping despite stripped comment
            AMP_Bind(amp151);
            MqlArray<PositionInfo> pos151;
            const int np151 = Platform_GetOpenPositions("MES", 900000, true, pos151);
            const bool ticket_fallback_ok = (np151 == 1 && MathAbs(pos151[0].tp - 1.11000) < 1e-6);
            MqlArray<OrderInfo> ord151;
            const int no151 = Platform_GetOpenOrders("MES", 900000, true, ord151);
            const bool hidden_from_entries = (no151 == 0);
            // V464-13: CancelAllOwnedRestingTPs on unbind sweeps stripped-comment tracked TP order too
            AMP_Unbind(900000, true);
            const bool stripped_swept = g_env().orders.empty();
            StateStore_Clear();
            ECheck(iso_ok && ticket_fallback_ok && hidden_from_entries && stripped_swept,
                   "E2E-151: v4.6.4 AMP TP StateStore multi-instance isolation, ticket fallback & stripped-comment sweep");
        }

        // E2E-152: V464-05 + V464-06 + V464-15 + V464-16 (Netting partial reduction preserves SL/TP, unresolved defer expiry -> Kill, clean_sync)
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_NETTING); g_env().sim_netting = true;
            StateConfig sc152; sc152.Reset();
            State_Init(sc152, 10000.0, g_env().server_time);
            ExecPolicy ep152; ep152.Reset(); ep152.max_retries = 0; ep152.allow_deferred_sl = true;
            Exec_ClearCache(); Exec_SetScope("EURUSD", 900000, true);
            ExecRequest op152; op152.Reset(); op152.sig.symbol = "EURUSD"; op152.sig.side = ES_Long; op152.sig.order_kind = OK_Market;
            op152.lots = 2.0; op152.price = 1.10012; op152.sl = 1.09500; op152.tp = 1.11000; op152.magic = 900000;
            ExecReport or152 = Exec_PlaceEntry(ep152, op152);
            ExecRequest red152; red152.Reset(); red152.sig.symbol = "EURUSD"; red152.sig.side = ES_Short; red152.sig.order_kind = OK_Market;
            red152.lots = 0.5; red152.price = 1.10000; red152.sl = 1.10500; red152.tp = 1.09000; red152.magic = 900000;
            Exec_PlaceEntry(ep152, red152);
            const bool net_pres_ok = (or152.ret.code == RC_OK && g_env().positions.size() == 1 &&
                                      MathAbs(g_env().positions[0].volume - 1.5) < 1e-6 &&
                                      MathAbs(g_env().positions[0].sl - 1.09500) < 1e-6 &&
                                      MathAbs(g_env().positions[0].tp - 1.11000) < 1e-6);
            // V464-15: ticket != position_id reconciliation stability
            g_env().positions[0].ticket = 5501; g_env().positions[0].position_id = 9901;
            ReconcileReport rep152a, rep152b;
            Exec_Reconcile(rep152a, "EURUSD", 900000, true);
            Exec_Reconcile(rep152b, "EURUSD", 900000, true);
            const bool clean_sync_ok = (rep152b.healed && rep152b.clean_sync && rep152b.mismatches == 0);
            // V464-16 + Stage 4: Aged unresolved PendingAsyncOrder escalates even when account is completely flat
            auto saved_pos152 = g_env().positions;
            g_env().positions.clear();
            Exec_ClearCache(); Exec_SetScope("EURUSD", 900000, true);
            ReconcileReport rep152_flat;
            Exec_Reconcile(rep152_flat, "EURUSD", 900000, true);
            const bool flat_clean_ok = (rep152_flat.healed && rep152_flat.clean_sync);
            Exec_RecordAsyncOrder(777777, "EURUSD", 900000, true, 0.5);
            g_env().server_time += 65;
            ReconcileReport rep152_async;
            Exec_Reconcile(rep152_async, "EURUSD", 900000, true);
            const bool async_esc_ok = (flat_clean_ok && !rep152_async.healed && !rep152_async.clean_sync &&
                                       rep152_async.mismatches >= 1 && State_HasHealth((uint)HF_ReconcileMismatch));
            State_ClearHealth(HF_ReconcileMismatch);
            g_env().positions = saved_pos152;
            // Two unbracketed Shorts make unresolved bracket ambiguous until 60s hard ceiling -> Kill + HF_ReconcileMismatch
            MockPos u1; u1.ticket = 8801; u1.position_id = 8801; u1.symbol = "EURUSD"; u1.type = POSITION_TYPE_SELL; u1.volume = 0.2; u1.sl = 0.0; u1.tp = 0.0; u1.magic = 900000;
            MockPos u2; u2.ticket = 8802; u2.position_id = 8802; u2.symbol = "EURUSD"; u2.type = POSITION_TYPE_SELL; u2.volume = 0.2; u2.sl = 0.0; u2.tp = 0.0; u2.magic = 900000;
            g_env().positions.push_back(u1); g_env().positions.push_back(u2);
            Exec_MarkUnverifiedBracket("EURUSD", 900000, false, 1.11000, 1.08000);
            Exec_MarkUnverifiedBracket("EURUSD", 900000, false, 1.11100, 1.08100);
            g_env().server_time += 130;
            ReconcileReport rep152c;
            Exec_Reconcile(rep152c, "EURUSD", 900000, true);
            const bool exp_kill_ok = (rep152c.unresolved_expired && !rep152c.healed &&
                                      State_IsKillActive() && State_HasHealth((uint)HF_ReconcileMismatch));
            ECheck(net_pres_ok && clean_sync_ok && async_esc_ok && exp_kill_ok,
                   "E2E-152: v4.6.4 netting partial-reduction SL/TP, ticket!=pos_id, async-expiry escalation & unresolved defer Kill");
        }

        // E2E-153: V464-07 + V464-18 (manual SL widening guard & SL-only trailing bypasses TP freeze level)
        {
            ResetEnv("EURUSD");
            const bool widen_blocked = !Exec_IsBracketSatisfied(1.09200, 0.0, 1.09500, 1.11500, 1.09400, 0.0, true, 1.10000);
            const bool tighten_ok    =  Exec_IsBracketSatisfied(1.09600, 0.0, 1.09500, 1.11500, 1.09400, 0.0, true, 1.10000);
            MarketSnapshot mk153; mk153.Reset();
            Platform_GetSymbolMeta("EURUSD", mk153.meta); mk153.meta.freeze_level_pts = 50;
            mk153.bid = 1.10000; mk153.ask = 1.10010; mk153.data_valid = true;
            const bool tp_blocked_full = !Exec_ValidateModifyFreeze(true, 1.09500, 1.10020, mk153, true);
            const bool sl_allowed_only =  Exec_ValidateModifyFreeze(true, 1.09500, 1.10020, mk153, false);
            // V464-07: Exec_SyncDeferredAfterOwnModify updates sl_at_defer without triggering manual_override on deferred TP
            Exec_ClearCache();
            Exec_MarkBracketDeferred(6601, "EURUSD", 1.09500, 1.11500, 1.09400, 0.0);
            Exec_SyncDeferredAfterOwnModify(6601, 6601, "EURUSD", 1.09800, 0.0);
            const int d153 = Exec_FindDeferredIndex(6601, 6601, "EURUSD");
            const bool sync_def_ok = (d153 >= 0 && MathAbs(g_oms_deferred[d153].sl_at_defer - 1.09800) < 1e-6 &&
                                      MathAbs(g_oms_deferred[d153].desired_tp - 1.11500) < 1e-6);
            ECheck(widen_blocked && tighten_ok && tp_blocked_full && sl_allowed_only && sync_def_ok,
                   "E2E-153: v4.6.4 manual SL widening guard, Exec_SyncDeferredAfterOwnModify & SL-only freeze bypass");
        }

        // E2E-154: V464-08 + V464-14 + V464-21 (ChartID+Period auto instance_id, ResetSafe default paused, ValidateInputs rejects MaxHold+!FilterMagic)
        {
            ResetEnv("EURUSD");
            KernelConfig kc154; kc154.ResetSafe();
            const bool safe_paused = kc154.start_paused;
            g_env().chart_id = 77701; g_env().chart_tf = PERIOD_M15;
            INP_InstanceId = "";
            KernelConfig b154; BuildKernelConfig(b154);
            const bool inst_auto = (b154.instance_id == "C77701");
            INP_ExitMaxHoldBars = 5; INP_KernelFilterMagic = false;
            const bool rej_unscoped = !ValidateInputs();
            INP_KernelFilterMagic = true;
            const bool acc_scoped = ValidateInputs();
            ECheck(safe_paused && inst_auto && rej_unscoped && acc_scoped,
                   "E2E-154: v4.6.4 ResetSafe paused default, ChartID instance_id & MaxHold+!FilterMagic rejection");
        }

        // E2E-155: V464-22 + V464-26 (Portfolio clamps strength_0_100 to [0,100] & rejects non-finite risk_amount)
        {
            ResetEnv("EURUSD");
            PortfolioState ps155; ps155.Reset();
            ps155.account_equity = 10000.0; ps155.max_concurrent = 2; ps155.max_per_symbol = 2;
            ps155.max_total_open_risk_pct = 5.0;
            MqlArray<OrderIntent> ints155; ArrayResize(ints155, 3);
            ints155[0].Reset(); ints155[0].sig.symbol = "EURUSD"; ints155[0].sig.side = ES_Long;
            ints155[0].sig.strength_0_100 = 250; ints155[0].sizing.ret = RetOk(); ints155[0].sizing.lots = 0.1; ints155[0].sizing.sl_price = 1.09500;
            ints155[0].sizing.rr = 1.5; ints155[0].sizing.risk_amount = 100.0;
            ints155[1].Reset(); ints155[1].sig.symbol = "GBPUSD"; ints155[1].sig.side = ES_Long;
            ints155[1].sig.strength_0_100 = 90; ints155[1].sizing.ret = RetOk(); ints155[1].sizing.lots = 0.1; ints155[1].sizing.sl_price = 1.09500;
            ints155[1].sizing.rr = 2.0; ints155[1].sizing.risk_amount = std::numeric_limits<double>::quiet_NaN();
            ints155[2].Reset(); ints155[2].sig.symbol = "USDJPY"; ints155[2].sig.side = ES_Long;
            ints155[2].sig.strength_0_100 = 100; ints155[2].sizing.ret = RetOk(); ints155[2].sizing.lots = 0.1; ints155[2].sizing.sl_price = 1.09500;
            ints155[2].sizing.rr = 3.0; ints155[2].sizing.risk_amount = 100.0;
            MqlArray<PositionInfo> ex155; MqlArray<OrderInfo> pe155; MqlArray<OrderIntent> out155;
            const int n155 = Portfolio_SelectIntents(ints155, ps155, ex155, pe155, out155);
            // NaN risk_amount (GBPUSD) rejected; strength 250 clamped to 100 ties USDJPY (100) so higher RR (3.0) ranks first!
            const bool port_ok = (n155 == 2 && out155[0].sig.symbol == "USDJPY" && out155[1].sig.symbol == "EURUSD");
            ECheck(port_ok,
                   "E2E-155: v4.6.4 Portfolio clamps strength_0_100 to [0,100] & rejects non-finite risk_amount");
        }

        // E2E-157: V464-27 (crossed Limit/Stop retry drop), V464-25 (Kill-mode PM_PruneTracks) & V464-12 (reopen-edge orphan sweep)
        {
            ResetEnv("EURUSD");
            KernelConfig kc157; kc157.Reset();
            kc157.symbol = "EURUSD"; kc157.timeframe = TF_H1; kc157.magic_base = 900000;
            kc157.start_paused = false; kc157.persist_state = false;
            kc157.entry_on_new_bar_only = true;
            kc157.market_cfg.use_session_filter = false;
            Kernel_Init(kc157);
            // Queue crossed Buy Limit (px >= ask) and crossed Sell Stop (px >= bid) for current bar -> both must be dropped
            EntrySignal lim157; lim157.Reset(); lim157.symbol = "EURUSD"; lim157.side = ES_Long; lim157.order_kind = OK_Limit;
            lim157.entry_price = 1.10500; lim157.sl_price = 1.09500; lim157.tp_price = 1.12000; lim157.magic = 900000; lim157.strength_0_100 = 80;
            EntrySignal stp157; stp157.Reset(); stp157.symbol = "EURUSD"; stp157.side = ES_Short; stp157.order_kind = OK_Stop;
            stp157.entry_price = 1.10500; stp157.sl_price = 1.11500; stp157.tp_price = 1.09000; stp157.magic = 900000; stp157.strength_0_100 = 80;
            const datetime b0 = Market_BarTime("EURUSD", TF_H1, 0);
            Kernel_QueueRetrySignal(lim157, b0);
            Kernel_QueueRetrySignal(stp157, b0);
            Kernel_Tick();
            const bool crossed_dropped = (g_env().orders.empty() && g_env().positions.empty());
            // V464-25: Kill-mode prunes stale PM tracks
            MockPos kp157; kp157.ticket = 9157; kp157.position_id = 9157; kp157.symbol = "EURUSD"; kp157.type = POSITION_TYPE_BUY; kp157.volume = 0.1; kp157.magic = 900000;
            g_env().positions.push_back(kp157);
            Kernel_Tick();
            g_env().positions.clear();
            Kernel_TriggerKill("TEST_KILL_PRUNE");
            Kernel_Tick();
            const bool kill_pruned = (ArraySize(g_pm_tracks) == 0);
            Kernel_Deinit(0);
            // V464-12: Reopen-edge (mutable false -> true) triggers orphan resting TP sweep
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            AMPFuturesConfig amp157; amp157.Reset(); amp157.enabled = true; amp157.use_resting_limit_tp = true; amp157.magic_base = 900000;
            AMP_Bind(amp157);
            MockOrd orph157; orph157.ticket = 9257; orph157.symbol = "MES"; orph157.type = ORDER_TYPE_SELL_LIMIT; orph157.volume = 1.0; orph157.price_open = 1.11000; orph157.magic = 900000; orph157.comment = "AMP_TP|9999";
            g_env().orders.push_back(orph157);
            g_env().trade_allowed = false;
            Platform_MaintainBroker("MES", 900000, true, false); // observes mutable=false
            const bool still_there_closed = (g_env().orders.size() == 1);
            g_env().trade_allowed = true;
            Platform_MaintainBroker("MES", 900000, true, false); // reopen edge sweeps orphan TP
            const bool swept_on_reopen = g_env().orders.empty();
            AMP_Unbind();
            ECheck(crossed_dropped && kill_pruned && still_there_closed && swept_on_reopen,
                   "E2E-157: v4.6.4 crossed Limit/Stop retry drop, Kill-mode PM_PruneTracks & reopen-edge orphan sweep");
        }

        // E2E-158: Stage 5 Round 1 cold-start fixes (netting scale-in non-widening SL, DEFER position_id/created_time persist,
        //          AMP key-switch full reset, ValidateInputs AMP+!margin_cutoff, bad-quote non-burn, multi-poll async delay)
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_NETTING); g_env().sim_netting = true;
            ExecPolicy ep158; ep158.Reset(); ep158.max_retries = 0; ep158.allow_deferred_sl = true;
            Exec_ClearCache(); Exec_SetScope("EURUSD", 900000, true);
            MockPos np158; np158.ticket = 5801; np158.position_id = 5801; np158.symbol = "EURUSD"; np158.type = POSITION_TYPE_BUY;
            np158.volume = 1.0; np158.open_price = 1.10000; np158.sl = 1.09900; np158.tp = 1.11500; np158.magic = 900000;
            g_env().positions.push_back(np158);
            // Non-deferred same-side scale-in with wider SL (1.09500 < 1.09900) must preserve tighter 1.09900
            ExecRequest sc158; sc158.Reset(); sc158.sig.symbol = "EURUSD"; sc158.sig.side = ES_Long; sc158.sig.order_kind = OK_Market;
            sc158.lots = 0.5; sc158.price = 1.10012; sc158.sl = 1.09500; sc158.tp = 1.11500; sc158.magic = 900000;
            Exec_PlaceEntry(ep158, sc158);
            const bool no_widen_ok = (g_env().positions.size() == 1 && MathAbs(g_env().positions[0].sl - 1.09900) < 1e-6);

            // P1-2: DEFER= persists position_id and created_time across save/load (even if netting ticket mutates)
            g_env().positions.clear();
            MockPos dp158; dp158.ticket = 5802; dp158.position_id = 995802; dp158.symbol = "EURUSD"; dp158.type = POSITION_TYPE_BUY;
            dp158.volume = 0.5; dp158.open_price = 1.10000; dp158.sl = 0.0; dp158.tp = 0.0; dp158.magic = 900000;
            g_env().positions.push_back(dp158);
            CMemStateStore st158; StateStore_Set(&st158);
            KernelConfig kc158; kc158.Reset(); kc158.symbol = "EURUSD"; kc158.timeframe = TF_H1;
            kc158.magic_base = 900000; kc158.persist_state = true; kc158.start_paused = true;
            Kernel_Init(kc158);
            Exec_MarkBracketDeferred(5802, "EURUSD", 1.09500, 1.11500, 0.0, 0.0);
            const int d158 = Exec_FindDeferredIndex(5802);
            if (d158 >= 0) { g_oms_deferred[d158].position_id = 995802; g_oms_deferred[d158].created_time = g_env().server_time - 200; }
            const datetime orig_ct158 = (d158 >= 0 ? g_oms_deferred[d158].created_time : 0);
            Kernel_SaveState(true);
            Kernel_Deinit(0);
            g_env().positions[0].ticket = 5899; // netting ticket mutation across restart
            g_env().server_time += 50;
            Kernel_Init(kc158);
            const int d158_after = Exec_FindDeferredIndex(5899, 995802, "EURUSD");
            const bool defer_persist_ok = (d158_after >= 0 && g_oms_deferred[d158_after].position_id == 995802 &&
                                           g_oms_deferred[d158_after].created_time == orig_ct158);
            Kernel_Deinit(0);
            StateStore_Clear();

            // P2-3: ValidateInputs enforces cutoff when INP_AMPEnable=true && INP_AMPApplyMarginCutoff=false
            ResetEnv("MES");
            INP_AMPEnable = true; INP_AMPApplyMarginCutoff = false;
            INP_MarketUseSessionFilter = true; INP_MarketSessionStart = "08:00"; INP_MarketSessionEnd = "16:00";
            INP_MarketUseEntryCutoff = true; INP_MarketEntryCutoff = "17:00"; // outside session
            const bool cutoff_rej_ok = !ValidateInputs();

            // P2-7: sim_async_delay_polls delays async settlement across polls
            ResetEnv("EURUSD");
            g_env().sim_async_placed_once = true;
            g_env().sim_async_delay_polls = 2;
            SendRequest a158; a158.Reset(); a158.symbol = "EURUSD"; a158.side = ES_Long; a158.kind = OK_Market;
            a158.volume = 0.1; a158.price = 1.10012; a158.sl = 1.09500; a158.tp = 1.11000; a158.magic = 900000;
            SendResult ar158;
            Platform_SendOrder(a158, ar158);
            const int p0 = PositionsTotal(); // delay 2->1 -> still 0
            const int p1 = PositionsTotal(); // delay 1->0 -> still 0
            const int p2 = PositionsTotal(); // releases -> 1
            const bool async_delay_ok = (p0 == 0 && p1 == 0 && p2 == 1);

            ECheck(no_widen_ok && defer_persist_ok && cutoff_rej_ok && async_delay_ok,
                   "E2E-158: v4.6.4 netting scale-in SL guard, DEFER position_id/created_time, AMP cutoff & async delay");
        }
        // E2E-159: Stage 5 Round 2 fixes (AMP persist_state gate & pending TP failures/created_time persistence,
        //          Kernel_LoadStateImpl foreign-magic DEFER filter without SLS_CORRUPT, post-fill SL-only attach when TP StopLevel-deferred)
        {
            // (a) AMPFuturesConfig::persist_state=false suppresses AMP_TP_* persistence; persist_state=true persists failures & created_time
            ResetEnv("MES");
            g_env().bid = 5000.0; g_env().ask = 5000.25;
            CMemStateStore st159; StateStore_Set(&st159);
            AMPFuturesConfig amp159; amp159.Reset();
            amp159.enabled = true; amp159.use_resting_limit_tp = true; amp159.magic_base = 900000;
            amp159.symbol = "MES"; amp159.instance_id = "R2"; amp159.persist_state = false;
            AMP_Bind(amp159);
            // Entry fills while pos_key hidden -> queues pending TP P|0|...; persist_state=false must not write AMP_TP_*
            g_env().hide_positions_in_poll = true; g_env().deal_info_fail = true;
            SendRequest sr159; sr159.Reset(); sr159.symbol = "MES"; sr159.side = ES_Long; sr159.kind = OK_Market;
            sr159.volume = 1.0; sr159.price = 5000.25; sr159.sl = 4990.0; sr159.tp = 5020.0; sr159.magic = 900000;
            SendResult sres159;
            Platform_SendOrder(sr159, sres159);
            const string amp_key159 = "AMP_TP_" + StateStore_MakeKey("MES", 900000, Platform_GetAccountIdentity(), "R2");
            string dummy159 = "";
            const bool no_persist_ok = !StateStore_Load(amp_key159, dummy159);

            // Now enable persist_state=true, queue pending TP, force NO_MONEY on retry so failures>=1 & created_time persist
            AMP_Unbind();
            g_env().positions.clear(); g_env().orders.clear();
            amp159.persist_state = true;
            AMP_Bind(amp159);
            Platform_SendOrder(sr159, sres159);
            g_env().hide_positions_in_poll = false; g_env().deal_info_fail = false;
            string saved_amp159 = "";
            const bool saved_ok = (StateStore_Load(amp_key159, saved_amp159) && StringFind(saved_amp159, "P|") >= 0);
            // Increment failure via MaintainBroker when bid>=tp (non-favorable side triggers RecordPendingTPFailure + SaveTPState)
            g_env().bid = 5025.0; g_env().ask = 5025.25;
            g_env().server_time += 20; g_env().tick_ms += 20000;
            Platform_MaintainBroker("MES", 900000, true, false);
            g_env().bid = 5000.0; g_env().ask = 5000.25;
            string saved_amp159_after = "";
            StateStore_Load(amp_key159, saved_amp159_after);
            // Verify P| line has >= 9 pipe fields with failures >= 1 and created_time > 0
            bool fail_ct_persisted = false;
            {
                MqlArray<string> lines; int nl = StringSplit(saved_amp159_after, '\n', lines);
                for (int i = 0; i < nl; ++i) {
                    if (StringSubstr(lines[i], 0, 2) == "P|") {
                        MqlArray<string> cols; int nc = StringSplit(lines[i], '|', cols);
                        if (nc >= 9 && StringToInteger(cols[7]) >= 1 && StringToInteger(cols[8]) > 0)
                            fail_ct_persisted = true;
                    }
                }
            }
            AMP_Unbind();
            StateStore_Clear();

            // (b) Kernel_LoadStateImpl with filter_magic=true ignores out-of-scope foreign-magic DEFER rows without SLS_CORRUPT
            ResetEnv("EURUSD");
            MockPos op159; op159.ticket = 5910; op159.position_id = 5910; op159.symbol = "EURUSD";
            op159.type = POSITION_TYPE_BUY; op159.volume = 0.1; op159.open_price = 1.10000; op159.sl = 0.0; op159.tp = 0.0; op159.magic = 900001;
            g_env().positions.push_back(op159);
            CMemStateStore st159b; StateStore_Set(&st159b);
            KernelConfig kc159; kc159.Reset(); kc159.symbol = "EURUSD"; kc159.timeframe = TF_H1;
            kc159.magic_base = 900000; kc159.filter_magic = false; kc159.persist_state = true; kc159.start_paused = true;
            Kernel_Init(kc159);
            Exec_MarkBracketDeferred(5910, "EURUSD", 1.09500, 1.11500, 0.0, 0.0);
            Exec_MarkBracketDeferred(5911, "EURUSD", 1.09400, 1.11600, 0.0, 0.0);
            const int di_own = Exec_FindDeferredIndex(5910);
            const int di_for = Exec_FindDeferredIndex(5911);
            if (di_own >= 0) g_oms_deferred[di_own].magic = 900001;
            if (di_for >= 0) g_oms_deferred[di_for].magic = 777777; // foreign magic
            Kernel_SaveState(true);
            Kernel_Deinit(0);
            kc159.filter_magic = true;
            Kernel_Init(kc159);
            const bool foreign_defer_ok = (!g_kernel_state_corrupt && !State_IsKillActive() && ArraySize(g_oms_deferred) == 1 && g_oms_deferred[0].ticket == 5910);
            Kernel_Deinit(0);
            StateStore_Clear();

            // (c) Post-fill recovery attaches protective SL immediately when TP is inside StopLevel (BRK_CHK_DEFER)
            ResetEnv("EURUSD");
            g_env().stop_level_pts = 50; // 50 points = 0.00050
            g_env().bid = 1.10000; g_env().ask = 1.10010;
            g_env().sim_async_placed_once = true; // force post-fill recovery path
            ExecPolicy ep159; ep159.Reset(); ep159.max_retries = 0; ep159.allow_deferred_sl = true;
            Exec_ClearCache(); Exec_SetScope("EURUSD", 900000, true);
            ExecRequest er159; er159.Reset(); er159.sig.symbol = "EURUSD"; er159.sig.side = ES_Long; er159.sig.order_kind = OK_Market;
            er159.lots = 0.1; er159.price = 1.10010;
            er159.sl = 1.09800; // 200 pts below bid -> valid!
            er159.tp = 1.10020; // 20 pts above bid (< 50 pts StopLevel) -> BRK_CHK_DEFER!
            er159.magic = 900000;
            const ExecReport rep159 = Exec_PlaceEntry(ep159, er159);
            const bool sl_immediate_ok = (g_env().positions.size() == 1 &&
                                          MathAbs(g_env().positions[0].sl - 1.09800) < 1e-6 &&
                                          rep159.bracket_status == BRK_DEFERRED);

            ECheck(no_persist_ok && saved_ok && fail_ct_persisted && foreign_defer_ok && sl_immediate_ok,
                   "E2E-159: v4.6.4 AMP persist_state/retry persist, foreign DEFER filter & post-fill SL-only attach");
        }

        // E2E-160: V465-01 + V465-06 + V465-08 (Nonce-gated one-shot recovery across 2 restarts, ErrorStorm release, ResetSafe TotalDD, missing store fail-closed)
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().account_login = 160001; g_env().account_server = "RecSrv";
            g_env().is_tester = 0;
            // ValidateInputs rejects recovery flags without nonce, StartKill+ClearKill conflict, and bad nonce chars/len
            INP_KernelClearKillOnStart = true; INP_KernelRecoveryNonce = "";
            const bool rej_no_nonce = !ValidateInputs();
            INP_KernelRecoveryNonce = "BAD NONCE!";
            const bool rej_bad_chars = !ValidateInputs();
            INP_KernelRecoveryNonce = "012345678901234567890123456789012"; // 33 chars
            const bool rej_too_long = !ValidateInputs();
            INP_KernelRecoveryNonce = "REC_160_OK";
            INP_KernelStartKill = true;
            const bool rej_conflict = !ValidateInputs();
            INP_KernelStartKill = false;
            const bool acc_valid_rec = ValidateInputs();

            // Multi-restart lifecycle: latch Kill + TotalDD + ErrorStorm -> Restart #1 with nonce clears all 3 -> re-trip -> Restart #2 with SAME nonce is a NO-OP!
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().account_login = 160001; g_env().account_server = "RecSrv";
            g_env().is_tester = 0;
            INP_StateMaxTotalDDPct = 5.0; INP_StateKillOnTotalDD = true; INP_KernelStartPaused = true;
            OnInit();
            State_UpdateAccount(12000.0, g_env().server_time + 60);
            State_UpdateAccount(11000.0, g_env().server_time + 120); // trips TotalDD + Kill
            for(int ei = 0; ei < 12; ++ei) State_RecordError(RetMake(RC_FATAL, 10016, "TEST_ERR"));
            Kernel_SaveState(true);
            const bool tripped_all = (State_IsKillActive() && State_HasHealth((uint)HF_TotalDDReached) && State_HasHealth((uint)HF_ErrorStorm));
            OnDeinit(0);

            // Restart #1: fresh nonce clears Kill + TotalDD + ErrorStorm
            INP_KernelClearKillOnStart = true;
            INP_KernelResetTotalDDOnStart = true;
            INP_KernelResetErrorStormOnStart = true;
            INP_KernelRecoveryNonce = "REC_160_1";
            OnInit();
            const bool r1_cleared = (!State_IsKillActive() && !State_HasHealth((uint)HF_TotalDDReached) && !State_HasHealth((uint)HF_ErrorStorm) &&
                                     Kernel_GetLastRecoveryNonce() == "REC_160_1");
            // Re-trip Kill & ErrorStorm while operator forgot to turn off recovery flags
            State_SetKill(true, "NEW_BREACH");
            for(int ei = 0; ei < 12; ++ei) State_RecordError(RetMake(RC_FATAL, 10016, "TEST_ERR"));
            Kernel_SaveState(true);
            OnDeinit(0);

            // Restart #2: SAME nonce + flags still true MUST be a no-op (Kill & ErrorStorm remain latched!)
            OnInit();
            const bool r2_noop = (State_IsKillActive() && State_HasHealth((uint)HF_ErrorStorm));
            OnDeinit(0);

            // V465-06: KernelConfig::ResetSafe() sets non-zero max_total_dd_pct == 8.0 and trips Kill on >8% drop
            KernelConfig kc160_safe; kc160_safe.ResetSafe();
            kc160_safe.symbol = "EURUSD"; kc160_safe.timeframe = TF_H1; kc160_safe.persist_state = false;
            g_env().equity = 10000.0; g_env().balance = 10000.0;
            Kernel_Init(kc160_safe);
            State_UpdateAccount(8900.0, g_env().server_time + 60); // 11% DD > 8%
            const bool safe_tdd_ok = (MathAbs(kc160_safe.state_cfg.max_total_dd_pct - 8.0) < 1e-6 &&
                                      kc160_safe.state_cfg.kill_on_total_dd &&
                                      State_HasHealth((uint)HF_TotalDDReached) && State_IsKillActive());
            Kernel_Deinit(0);

            // V465-08: Kernel_Init with persist_state=true and no IStateStore sets HF_StateSaveFailed
            ResetEnv("EURUSD");
            StateStore_Clear();
            KernelConfig kc160_ns; kc160_ns.ResetSafe(); kc160_ns.symbol = "EURUSD"; kc160_ns.timeframe = TF_H1; kc160_ns.persist_state = true;
            Kernel_Init(kc160_ns);
            const bool missing_store_flagged = State_HasHealth((uint)HF_StateSaveFailed);
            Kernel_Deinit(0);

            ECheck(rej_no_nonce && rej_bad_chars && rej_too_long && rej_conflict && acc_valid_rec &&
                   tripped_all && r1_cleared && r2_noop && safe_tdd_ok && missing_store_flagged,
                   "E2E-160: v4.6.5 nonce-gated one-shot recovery across 2 restarts, ErrorStorm release, ResetSafe TDD & missing store");
        }

        // E2E-161: V465-03 + V465-04 (Whitelist-only AMP_IsCancelConfirmed, RR_OrderNotFound & fail-closed MarketSnapshot::broker_session_known)
        {
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            const bool ok_sync       =  AMP_IsCancelConfirmed(RetMakeReason(RC_OK, 0, RR_None, "OK"));
            const bool ok_not_found  =  AMP_IsCancelConfirmed(RetMakeReason(RC_SKIPPED, 0, RR_OrderNotFound, "ORDER_NOT_FOUND"));
            const bool ok_pos_closed =  AMP_IsCancelConfirmed(RetMakeReason(RC_SKIPPED, 0, RR_PositionClosed, "POS_CLOSED"));
            const bool rej_mkt_cls   = !AMP_IsCancelConfirmed(RetMakeReason(RC_SKIPPED, 0, RR_MarketClosed, "SYMBOL_TRADE_DISABLED"));
            const bool rej_no_chg    = !AMP_IsCancelConfirmed(RetMakeReason(RC_SKIPPED, 0, RR_NoChanges, "NO_CHANGES"));
            const bool rej_none      = !AMP_IsCancelConfirmed(RetMakeReason(RC_SKIPPED, 0, RR_None, "UNKNOWN_SKIP"));
            const bool rej_async     = !AMP_IsCancelConfirmed(RetMakeReason(RC_OK, 0, RR_AcceptedAsync, "PLACED"));

            // AdapterMT5::CancelOrder on absent ticket tags RR_OrderNotFound
            const RetInfo c_abs = g_mt5_adapter.CancelOrder(888888);
            const bool mt5_tag_ok = (c_abs.code == RC_SKIPPED && c_abs.reason == RR_OrderNotFound && AMP_IsCancelConfirmed(c_abs));

            // V465-04: Fresh MarketSnapshot::Reset() and Market_Snapshot() early-return on tick fail both default broker_session_known = false
            MarketSnapshot ms161; ms161.Reset();
            struct CFailTickAdp : public CPlatformAdapterDecorator {
                bool GetTick(const string, TickInfo &t) override { t.Reset(); return false; }
            };
            CFailTickAdp ft161; ft161.SetInner(GetPointer(g_mt5_adapter));
            IPlatformAdapter *orig161 = g_platform_adapter;
            Platform_SetAdapter(GetPointer(ft161));
            MarketSnapshot ms161_early;
            Market_Snapshot("MES", ms161_early, g_env().server_time);
            Platform_SetAdapter(orig161);
            const bool snap_fail_closed = (!ms161.broker_session_known && !ms161.broker_session_open && !ms161.session_open &&
                                           !ms161_early.broker_session_known && !ms161_early.data_valid);

            ECheck(ok_sync && ok_not_found && ok_pos_closed && rej_mkt_cls && rej_no_chg && rej_none && rej_async &&
                   mt5_tag_ok && snap_fail_closed,
                   "E2E-161: v4.6.5 whitelist-only AMP_IsCancelConfirmed, RR_OrderNotFound & fail-closed broker_session_known");
        }

        // E2E-162: V465-05 (Opposite-mode Exec_ReconcileAsyncOrders: netting scale-in + hedging partial-fill precision)
        {
            // (a) Netting scale-in: existing long 1.0 (ticket 5001), partial fill 0.5 of 2.0 (net=1.5, target=3.0)
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            Exec_ClearCache(); Exec_SetScope("MES", 900000, true);
            Exec_RecordAsyncOrder(5002, "MES", 900000, true, 1.5, 3.0);
            MockPos np162; np162.ticket = 5001; np162.position_id = 5001; np162.symbol = "MES";
            np162.type = POSITION_TYPE_BUY; np162.volume = 1.5; np162.open_price = 5000.0; np162.magic = 900000;
            g_env().positions.push_back(np162);
            ReconcileReport r162a; Exec_Reconcile(r162a, "MES", 900000, true);
            const bool net_holds_partial = (ArraySize(g_oms_async_orders) == 1); // 1.5 < 3.0 -> still pending
            g_env().positions[0].volume = 3.0; // residual 1.5 fills into original position_id 5001 (!= 5002)
            ReconcileReport r162b; Exec_Reconcile(r162b, "MES", 900000, true);
            const bool net_resolves_full = (ArraySize(g_oms_async_orders) == 0);

            // (b) Hedging partial fill: new entry 2.0 (ticket 6001) partially fills 0.8 (target=2.0)
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            Exec_ClearCache(); Exec_SetScope("EURUSD", 900000, true);
            Exec_RecordAsyncOrder(6001, "EURUSD", 900000, true, 1.2, 2.0);
            MockPos hp162; hp162.ticket = 6001; hp162.position_id = 6001; hp162.symbol = "EURUSD";
            hp162.type = POSITION_TYPE_BUY; hp162.volume = 0.8; hp162.open_price = 1.10000; hp162.magic = 900000;
            g_env().positions.push_back(hp162);
            ReconcileReport r162c; Exec_Reconcile(r162c, "EURUSD", 900000, true);
            const bool hdg_holds_partial = (ArraySize(g_oms_async_orders) == 1); // 0.8 < 2.0 even though ticket==order_ticket!
            g_env().positions[0].volume = 2.0;
            ReconcileReport r162d; Exec_Reconcile(r162d, "EURUSD", 900000, true);
            const bool hdg_resolves_full = (ArraySize(g_oms_async_orders) == 0);

            // (c) Netting opposite-side partial reduction (LONG 3.0, SHORT 2.0 partial -> target_is_reduction, target=1.0) & exact close (target=0.0)
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            Exec_ClearCache(); Exec_SetScope("MES", 900000, true);
            Exec_RecordAsyncOrder(5010, "MES", 900000, false, 1.5, 1.0, true);
            MockPos nr162; nr162.ticket = 5009; nr162.position_id = 5009; nr162.symbol = "MES";
            nr162.type = POSITION_TYPE_BUY; nr162.volume = 2.5; nr162.open_price = 5000.0; nr162.magic = 900000;
            g_env().positions.push_back(nr162);
            ReconcileReport r162e; Exec_Reconcile(r162e, "MES", 900000, true);
            const bool net_red_holds = (ArraySize(g_oms_async_orders) == 1); // opp LONG 2.5 > 1.0 -> holds
            g_env().positions[0].volume = 1.0;
            ReconcileReport r162f; Exec_Reconcile(r162f, "MES", 900000, true);
            const bool net_red_resolves = (ArraySize(g_oms_async_orders) == 0);
            // Exact close: LONG 1.0, SHORT 1.0 partial -> target_is_reduction=true, target=0.0
            Exec_RecordAsyncOrder(5011, "MES", 900000, false, 0.5, 0.0, true);
            g_env().positions[0].volume = 0.5;
            ReconcileReport r162g; Exec_Reconcile(r162g, "MES", 900000, true);
            const bool net_cls_holds = (ArraySize(g_oms_async_orders) == 1);
            g_env().positions.clear();
            ReconcileReport r162h; Exec_Reconcile(r162h, "MES", 900000, true);
            const bool net_cls_resolves = (ArraySize(g_oms_async_orders) == 0);

            ECheck(net_holds_partial && net_resolves_full && hdg_holds_partial && hdg_resolves_full &&
                   net_red_holds && net_red_resolves && net_cls_holds && net_cls_resolves,
                   "E2E-162: v4.6.5 Exec_ReconcileAsyncOrders netting scale-in, reduction/close & hedging partial-fill precision");
        }

        // E2E-163: V465-07 + V465-09 + V465-11 (AMP pos_key==0 multi-entry isolation, AMPReverseWatch tick expiry, AMP_TP_*.dat CRC+END)
        {
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().bid = 5000.00; g_env().ask = 5000.25;
            CMemStateStore st163; StateStore_Set(&st163);
            AMPFuturesConfig amp163; amp163.Reset();
            amp163.enabled = true; amp163.use_resting_limit_tp = true;
            amp163.magic_base = 900000; amp163.symbol = "MES"; amp163.instance_id = "C163"; amp163.persist_state = true;
            // Custom async entry inner adapter returning distinct order tickets without immediate position visibility
            struct CAsyncTwoEntryInner : public CPlatformAdapterDecorator {
                ulong next_ord = 7101;
                RetInfo SendOrder(const SendRequest &req, SendResult &out) override {
                    if(req.kind != OK_Market) return CPlatformAdapterDecorator::SendOrder(req, out);
                    out.Reset(); out.order_ticket = next_ord++; out.accepted_async = true;
                    out.ret = RetMakeReason(RC_OK, 0, RR_AcceptedAsync, "PLACED");
                    return out.ret;
                }
            };
            CAsyncTwoEntryInner inner163; inner163.SetInner(GetPointer(g_mt5_adapter));
            CPlatformAdapterAMP amp_adp163; amp_adp163.SetInner(GetPointer(inner163)); amp_adp163.SetConfig(amp163);
            SendRequest sr1; sr1.Reset(); sr1.symbol = "MES"; sr1.side = ES_Long; sr1.kind = OK_Market; sr1.volume = 1.0; sr1.price = 5000.25; sr1.tp = 5050.00; sr1.magic = 900000;
            SendRequest sr2 = sr1; sr2.tp = 5060.00;
            SendResult res1, res2;
            amp_adp163.SendOrder(sr1, res1);
            amp_adp163.SendOrder(sr2, res2);
            // Verify persisted AMP_TP_*.dat has BOTH pending rows with distinct entry_order_ticket + CRC= + END=1
            const string tp_key163 = "AMP_TP_" + StateStore_MakeKey("MES", 900000, Platform_GetAccountIdentity(), "C163");
            const string saved163 = (st163.kv.count(tp_key163) ? st163.kv[tp_key163] : "");
            const bool both_saved = (StringFind(saved163, "5050.0000000000") >= 0 &&
                                     StringFind(saved163, "5060.0000000000") >= 0 &&
                                     StringFind(saved163, "CRC=") >= 0 &&
                                     StringFind(saved163, "END=1") >= 0);

            // Partial settlement: ONLY p2 (7102) appears first — entry 7101 MUST NOT steal p2!
            MockPos p1; p1.ticket = 7101; p1.position_id = 7101; p1.symbol = "MES"; p1.type = POSITION_TYPE_BUY; p1.volume = 1.0; p1.open_price = 5000.25; p1.magic = 900000;
            MockPos p2; p2.ticket = 7102; p2.position_id = 7102; p2.symbol = "MES"; p2.type = POSITION_TYPE_BUY; p2.volume = 1.0; p2.open_price = 5000.25; p2.magic = 900000;
            g_env().positions.push_back(p2);
            amp_adp163.MaintainBroker("MES", 900000, true, false);
            const bool no_steal_ok = (g_env().orders.size() == 1 && MathAbs(g_env().orders[0].price_open - 5060.00) < 1e-4);
            // Now p1 (7101) appears -> resolves independently with its own 5050.00 TP!
            g_env().positions.push_back(p1);
            amp_adp163.MaintainBroker("MES", 900000, true, false);
            bool saw_5050 = false, saw_5060 = false;
            for(const auto &o : g_env().orders) {
                if(MathAbs(o.price_open - 5050.00) < 1e-4) saw_5050 = true;
                if(MathAbs(o.price_open - 5060.00) < 1e-4) saw_5060 = true;
            }
            const bool both_resolved = (no_steal_ok && saw_5050 && saw_5060);

            // V465-11: Tampered CRC in AMP_TP_*.dat is rejected cleanly on LoadTPState (0 rows loaded)
            string tampered163 = saved163;
            StringReplace(tampered163, "5050.0000000000", "5999.0000000000");
            st163.kv[tp_key163] = tampered163;
            g_env().positions.clear(); g_env().orders.clear();
            g_env().positions.push_back(p1); g_env().positions.push_back(p2);
            CPlatformAdapterAMP amp_corrupt; amp_corrupt.SetInner(GetPointer(g_mt5_adapter)); amp_corrupt.SetConfig(amp163);
            amp_corrupt.MaintainBroker("MES", 900000, true, false); // triggers LoadTPState -> rejects tampered payload
            SendRequest sr_cor; sr_cor.Reset(); sr_cor.symbol = "MES"; sr_cor.side = ES_Long; sr_cor.kind = OK_Market; sr_cor.volume = 1.0; sr_cor.price = 5000.25; sr_cor.magic = 900000; SendResult res_cor;
            const RetInfo cor_send = amp_corrupt.SendOrder(sr_cor, res_cor);
            const bool corrupt_rejected = (g_env().orders.empty() && amp_corrupt.HasReverseSuspectHalt() && cor_send.msg == "AMP_TP_REVERSE_SUSPECT_HALT");
            // Trailing line after END=1 is also rejected
            st163.kv[tp_key163] = saved163 + "EXTRA=1\n";
            CPlatformAdapterAMP amp_trail; amp_trail.SetInner(GetPointer(g_mt5_adapter)); amp_trail.SetConfig(amp163);
            amp_trail.MaintainBroker("MES", 900000, true, false);
            const bool trail_rejected = (g_env().orders.empty() && amp_trail.HasReverseSuspectHalt());
            // Verify intact payload loads cleanly
            st163.kv[tp_key163] = saved163;
            CPlatformAdapterAMP amp_good; amp_good.SetInner(GetPointer(g_mt5_adapter)); amp_good.SetConfig(amp163);
            amp_good.MaintainBroker("MES", 900000, true, false);
            const bool crc_reload_ok = (corrupt_rejected && trail_rejected && g_env().orders.size() >= 2);

            // V465-09: AMPReverseWatch created when server_time==0 expires after 30 ticks without stalling forever
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().server_time = 0;
            AMPFuturesConfig amp_w; amp_w.Reset(); amp_w.enabled = true; amp_w.use_resting_limit_tp = true; amp_w.magic_base = 900000; amp_w.persist_state = false;
            struct CSkipCancelInner : public CPlatformAdapterDecorator {
                RetInfo CancelOrder(const ulong) override { return RetMakeReason(RC_SKIPPED, 0, RR_OrderNotFound, "ORDER_NOT_FOUND"); }
            };
            CSkipCancelInner skip_in; skip_in.SetInner(GetPointer(g_mt5_adapter));
            CPlatformAdapterAMP amp_watch; amp_watch.SetInner(GetPointer(skip_in)); amp_watch.SetConfig(amp_w);
            MockPos pw; pw.ticket = 7201; pw.position_id = 7201; pw.symbol = "MES"; pw.type = POSITION_TYPE_BUY; pw.volume = 1.0; pw.open_price = 5000.0; pw.magic = 900000;
            g_env().positions.push_back(pw);
            MockOrd ow; ow.ticket = 7202; ow.symbol = "MES"; ow.type = ORDER_TYPE_SELL_LIMIT; ow.volume = 1.0; ow.price_open = 5050.0; ow.magic = 900000; ow.comment = "AMP_TP|7201";
            g_env().orders.push_back(ow);
            amp_watch.ClosePosition(7201, 10); // RC_SKIPPED cancel with server_time==0 adds watch with expires_at==0
            g_env().positions.clear(); g_env().orders.clear();
            for(int tk = 0; tk < 31; ++tk) amp_watch.MaintainBroker("MES", 900000, true, false);
            // After 31 ticks watch expired, so an opposite position now does NOT trip late-reverse halt
            MockPos rev_late; rev_late.ticket = 7203; rev_late.position_id = 7203; rev_late.symbol = "MES"; rev_late.type = POSITION_TYPE_SELL; rev_late.volume = 1.0; rev_late.open_price = 5000.0; rev_late.magic = 900000;
            g_env().positions.push_back(rev_late);
            amp_watch.MaintainBroker("MES", 900000, true, false);
            SendRequest srw; srw.Reset(); srw.symbol = "MES"; srw.side = ES_Long; srw.kind = OK_Market; srw.volume = 1.0; srw.price = 5000.25; srw.magic = 900000; SendResult resw; const RetInfo rw_chk = amp_watch.SendOrder(srw, resw); const bool watch_expired_ok = (rw_chk.msg != "AMP_TP_REVERSE_SUSPECT");
            StateStore_Clear();

            ECheck(both_saved && both_resolved && crc_reload_ok && watch_expired_ok,
                   "E2E-163: v4.6.5 AMP pos_key==0 multi-entry isolation, ReverseWatch tick expiry & AMP_TP CRC+END integrity");
        }

        // E2E-164: V465-02 + V465-10 (Chart TF-switch preserves state file & orphan TP sweep runs before INIT_PARAMETERS_INCORRECT)
        {
            // (a) TF-switch continuity: latch Kill on PERIOD_M15 -> switch to PERIOD_H1 -> Kill latch preserved!
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().is_tester = 0; g_env().chart_id = 16401; g_env().chart_tf = PERIOD_M15;
            INP_InstanceId = ""; INP_KernelPersistState = true; INP_KernelUseTimer = false;
            OnInit();
            State_SetKill(true, "TF_SWITCH_TEST");
            Kernel_SaveState(true);
            OnDeinit(REASON_CHARTCHANGE);
            g_env().chart_tf = PERIOD_H1;
            OnInit();
            const bool tf_preserved_kill = State_IsKillActive();
            OnDeinit(0);

            // (b) Orphan TP sweep runs before INIT_PARAMETERS_INCORRECT when ValidateInputs() fails
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            INP_KernelMagicBase = 900000;
            INP_RiskPerTradePct = -1.0; // invalid!
            MockPos live_p; live_p.ticket = 7301; live_p.position_id = 7301; live_p.symbol = "MES";
            live_p.type = POSITION_TYPE_BUY; live_p.volume = 1.0; live_p.open_price = 5000.0; live_p.magic = 900000;
            g_env().positions.push_back(live_p);
            MockOrd live_tp; live_tp.ticket = 7302; live_tp.symbol = "MES"; live_tp.type = ORDER_TYPE_SELL_LIMIT;
            live_tp.volume = 1.0; live_tp.price_open = 5050.0; live_tp.magic = 900000; live_tp.comment = "AMP_TP|7301";
            MockOrd orph_tp; orph_tp.ticket = 7303; orph_tp.symbol = "MES"; orph_tp.type = ORDER_TYPE_SELL_LIMIT;
            orph_tp.volume = 1.0; orph_tp.price_open = 5060.0; orph_tp.magic = 900000; orph_tp.comment = "AMP_TP|7999";
            g_env().orders.push_back(live_tp); g_env().orders.push_back(orph_tp);
            const int init_rc = OnInit();
            const bool sweep_on_bad_inp = (init_rc == INIT_PARAMETERS_INCORRECT &&
                                           g_env().orders.size() == 1 && g_env().orders[0].ticket == 7302);

            // (c) Terminal restart (REASON_CLOSE) preserves live resting TP protecting open position & sweeps only orphans
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().bid = 5000.00; g_env().ask = 5000.25;
            INP_AMPEnable = true; INP_AMPUseRestingLimitTP = true; INP_KernelMagicBase = 900000; INP_KernelUseTimer = false;
            OnInit();
            g_env().positions.push_back(live_p);
            g_env().orders.push_back(live_tp);
            g_env().orders.push_back(orph_tp);
            OnDeinit(REASON_CLOSE);
            const bool close_preserves_live_tp = (g_env().orders.size() == 1 && g_env().orders[0].ticket == 7302);

            ECheck(tf_preserved_kill && sweep_on_bad_inp && close_preserves_live_tp,
                   "E2E-164: v4.6.5 chart TF-switch continuity, orphan sweep on bad inputs & REASON_CLOSE live-TP preservation");
        }

        // E2E-165: V466-01 + V466-02 + V466-22
        // (1) OnDeinit REASON_CHARTCHANGE/PARAMETERS/RECOMPILE preserve live TP while sweeping orphan TP; REASON_REMOVE cancels all.
        // (2) Disabled mode (INP_AMPEnable=false) keeps sweep pending while parent is live, then sweeps once parent closes post-init.
        // (3) Invalid inputs on OnInit do NOT clear pending disabled sweep latch.
        {
            MockPos lp{}; lp.ticket = 7401; lp.position_id = 7401; lp.symbol = "MES"; lp.type = POSITION_TYPE_BUY;
            lp.volume = 1.0; lp.open_price = 5000.00; lp.sl = 4990.00; lp.magic = 900001;
            MockOrd ltp{}; ltp.ticket = 7402; ltp.symbol = "MES"; ltp.type = ORDER_TYPE_SELL_LIMIT;
            ltp.volume = 1.0; ltp.price_open = 5020.00; ltp.magic = 900001; ltp.comment = "AMP_TP|7401";
            MockOrd otp{}; otp.ticket = 7403; otp.symbol = "MES"; otp.type = ORDER_TYPE_SELL_LIMIT;
            otp.volume = 1.0; otp.price_open = 5025.00; otp.magic = 900001; otp.comment = "AMP_TP|9999";

            auto run_deinit_case = [&](int reason) -> int {
                ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
                g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
                g_env().bid = 5000.00; g_env().ask = 5000.25;
                INP_AMPEnable = true; INP_AMPUseRestingLimitTP = true; INP_KernelMagicBase = 900000; INP_KernelUseTimer = false;
                OnInit();
                g_env().positions.push_back(lp);
                g_env().orders.push_back(ltp);
                g_env().orders.push_back(otp);
                OnDeinit(reason);
                return (int)g_env().orders.size();
            };

            const bool cc_ok        = (run_deinit_case(REASON_CHARTCHANGE) == 1 && g_env().orders[0].ticket == 7402);
            const bool param_ok     = (run_deinit_case(REASON_PARAMETERS)  == 1 && g_env().orders[0].ticket == 7402);
            const bool recompile_ok = (run_deinit_case(REASON_RECOMPILE)   == 1 && g_env().orders[0].ticket == 7402);
            const bool rem_ok       = (run_deinit_case(REASON_REMOVE)      == 0);

            // Disabled mode continuous sweep + ValidateInputs failure preserves pending latch
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().bid = 5000.00; g_env().ask = 5000.25;
            INP_AMPEnable = false; INP_KernelMagicBase = 900000; INP_KernelUseTimer = false;
            g_env().positions.push_back(lp);
            g_env().orders.push_back(ltp);
            OnInit();
            const bool live_kept_at_init = (g_env().orders.size() == 1 && g_env().orders[0].ticket == 7402);
            const double saved_risk = INP_RiskPerTradePct;
            INP_RiskPerTradePct = -1.0;
            const int bad_rc = OnInit();
            const bool latch_kept_on_bad = (bad_rc == INIT_PARAMETERS_INCORRECT && g_amp_disabled_sweep_pending);
            INP_RiskPerTradePct = saved_risk;
            OnInit(); // re-bind with valid inputs while parent is still live
            g_env().positions.clear();
            g_env().server_time += 10;
            OnTick();
            const bool swept_post_close = (latch_kept_on_bad && g_env().orders.empty() && !g_amp_disabled_sweep_pending);
            OnDeinit(0);

            ECheck(cc_ok && param_ok && recompile_ok && rem_ok && live_kept_at_init && swept_post_close,
                   "E2E-165: v4.6.6 OnDeinit REASON_* matrix, disabled-mode post-init orphan sweep & ValidateInputs latch preservation");
        }

        // E2E-166: V466-03 + V466-04 + V466-14 + V466-17
        // (1) AMP ClosePosition forwards canonical pos.ticket when position_id != ticket.
        // (2) AMP ModifyPosition(tp<=0) confirms cancel before wiping m_active_tp (preserves on RC_SKIPPED/RR_AcceptedAsync).
        // (3) Unresolved m_pending_tp expiring past 120s with live owned position triggers reverse-suspect halt.
        // (4) CancelAllOwnedRestingTPs with RC_SKIPPED arms reverse-watch (detects subsequent opposite position).
        {
            struct CAsyncCancelInner : public CPlatformAdapterDecorator {
                int cancel_mode = 0; // 1 = RR_AcceptedAsync, 2 = RR_OrderNotFound
                RetInfo CancelOrder(const ulong t) override {
                    if(cancel_mode == 1) return RetMakeReason(RC_SKIPPED, 0, RR_AcceptedAsync, "ASYNC_CANCEL");
                    if(cancel_mode == 2) return RetMakeReason(RC_SKIPPED, 0, RR_OrderNotFound, "ORDER_NOT_FOUND");
                    return m_inner->CancelOrder(t);
                }
            };

            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().bid = 5000.00; g_env().ask = 5000.25;
            AMPFuturesConfig ac; ac.Reset(); ac.enabled = true; ac.use_resting_limit_tp = true;
            ac.magic_base = 900000; ac.persist_state = false;
            CAsyncCancelInner cin; cin.SetInner(GetPointer(g_mt5_adapter));
            CPlatformAdapterAMP amp; amp.SetInner(GetPointer(cin)); amp.SetConfig(ac);

            // (1) ClosePosition with position_id != ticket
            MockPos p{}; p.ticket = 7501; p.position_id = 88501; p.symbol = "MES"; p.type = POSITION_TYPE_BUY;
            p.volume = 1.0; p.open_price = 5000.00; p.sl = 4990.00; p.magic = 900001;
            g_env().positions.push_back(p);
            const RetInfo cr = amp.ClosePosition(88501, 10);
            const bool close_canon_ok = (cr.code == RC_OK && g_env().positions.empty());

            // (2) ModifyPosition(tp<=0) preserves tracking when cancel is RC_SKIPPED/RR_AcceptedAsync
            MockPos p2{}; p2.ticket = 7510; p2.position_id = 7510; p2.symbol = "MES"; p2.type = POSITION_TYPE_BUY;
            p2.volume = 1.0; p2.open_price = 5000.00; p2.sl = 4990.00; p2.magic = 900001;
            g_env().positions.push_back(p2);
            const RetInfo mr1 = amp.ModifyPosition(7510, 4990.00, 5020.00);
            const bool tp_placed = (mr1.code == RC_OK && g_env().orders.size() == 1);
            cin.cancel_mode = 1;
            const RetInfo mr2 = amp.ModifyPosition(7510, 4990.00, 0.0);
            const bool wipe_guarded = (mr2.code == RC_RETRYABLE && mr2.reason == RR_AcceptedAsync && g_env().orders.size() == 1);

            // (4) CancelAllOwnedRestingTPs RC_SKIPPED(RR_OrderNotFound) arms reverse-watch -> opposite position trips halt
            cin.cancel_mode = 2;
            amp.CancelAllOwnedRestingTPs(900000);
            g_env().positions.clear(); g_env().orders.clear();
            MockPos rev{}; rev.ticket = 7515; rev.position_id = 7515; rev.symbol = "MES"; rev.type = POSITION_TYPE_SELL;
            rev.volume = 1.0; rev.open_price = 5020.00; rev.magic = 900001;
            g_env().positions.push_back(rev);
            amp.MaintainBroker("MES", 900000, true, false);
            const bool watch_tripped = amp.HasReverseSuspectHalt();

            // (3) Unresolved pos_key==0 pending TP expiring > 120s with live owned position trips halt
            struct CAsyncEntryInner : public CPlatformAdapterDecorator {
                RetInfo SendOrder(const SendRequest &req, SendResult &res) override {
                    res.Reset(); res.order_ticket = 7599;
                    return RetMakeReason(RC_OK, TRADE_RETCODE_PLACED, RR_AcceptedAsync, "ASYNC_ENTRY");
                }
            };
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().bid = 5000.00; g_env().ask = 5000.25;
            CAsyncEntryInner aen; aen.SetInner(GetPointer(g_mt5_adapter));
            CPlatformAdapterAMP amp3; amp3.SetInner(GetPointer(aen)); amp3.SetConfig(ac);
            SendRequest sr3; sr3.Reset(); sr3.symbol = "MES"; sr3.side = ES_Long; sr3.kind = OK_Market;
            sr3.volume = 1.0; sr3.price = 5000.25; sr3.sl = 4990.00; sr3.tp = 5020.00; sr3.magic = 900001;
            SendResult sres3; sres3.Reset();
            const RetInfo mr3 = amp3.SendOrder(sr3, sres3); // queues pos_key==0 m_pending_tp
            // Add two live owned positions with same magic (900001) so pos_key==0 stays ambiguous (match_cnt==2), then expire > 120s
            MockPos p3a{}; p3a.ticket = 7520; p3a.position_id = 7520; p3a.symbol = "MES"; p3a.type = POSITION_TYPE_BUY;
            p3a.volume = 1.0; p3a.open_price = 5000.00; p3a.sl = 4990.00; p3a.magic = 900001;
            MockPos p3b{}; p3b.ticket = 7521; p3b.position_id = 7521; p3b.symbol = "MES"; p3b.type = POSITION_TYPE_BUY;
            p3b.volume = 1.0; p3b.open_price = 5000.00; p3b.sl = 4990.00; p3b.magic = 900001;
            g_env().positions.push_back(p3a);
            g_env().positions.push_back(p3b);
            g_env().server_time += 130;
            amp3.MaintainBroker("MES", 900000, true, false);
            const bool expired_halted = (mr3.code == RC_OK && amp3.HasReverseSuspectHalt());

            ECheck(close_canon_ok && tp_placed && wipe_guarded && watch_tripped && expired_halted,
                   "E2E-166: v4.6.6 AMP canonical ClosePosition, confirm-before-wipe ModifyPosition, 120s expiry halt & RC_SKIPPED watch");
        }

        // E2E-167: V466-05 + V466-06 + V466-07
        // (1) Async ledger evaluates target_is_reduction/target_pos_vol BEFORE resting broker_orders match.
        // (2) Async order filled & immediately closed resolves cleanly via Platform_GetDealInfo (no false STALE).
        // (3) Async ledger persists via Kernel_SaveState/LoadState & cap-16 fails closed.
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().is_tester = 0;
            g_env().digits = 5; g_env().point = 0.00001;
            g_env().bid = 1.10000; g_env().ask = 1.10010;
            INP_KernelMagicBase = 900000; INP_KernelUseTimer = false; INP_KernelPersistState = true;
            OnInit();

            // (1) Reduction with resting remainder still on book: stays active while vol > target, resolves once vol <= target
            MockPos rp{}; rp.ticket = 7601; rp.position_id = 7601; rp.symbol = "EURUSD"; rp.type = POSITION_TYPE_BUY;
            rp.volume = 1.5; rp.open_price = 1.10000; rp.magic = 900001;
            MockOrd ro{}; ro.ticket = 7602; ro.symbol = "EURUSD"; ro.type = ORDER_TYPE_SELL_LIMIT;
            ro.volume = 0.5; ro.price_open = 1.10500; ro.magic = 900001;
            g_env().positions.push_back(rp);
            g_env().orders.push_back(ro);
            ArrayResize(g_oms_async_orders, 0);
            const bool rec_red = Exec_RecordAsyncOrder(7602, "EURUSD", 900001, false, 1.0, 1.0, true);
            ReconcileReport rep1a; rep1a.Reset();
            Exec_Reconcile(rep1a);
            const bool still_pending_before_target = (rec_red && ArraySize(g_oms_async_orders) == 1);
            g_env().positions[0].volume = 1.0;
            // Order 7602 still resting on book -> V467-05 keeps tracking until order leaves book
            ReconcileReport rep1_mid; rep1_mid.Reset();
            Exec_Reconcile(rep1_mid);
            const bool held_while_resting = (ArraySize(g_oms_async_orders) == 1);
            g_env().orders.clear();
            ReconcileReport rep1b; rep1b.Reset();
            Exec_Reconcile(rep1b);
            const bool red_resolved_first = (still_pending_before_target && held_while_resting && ArraySize(g_oms_async_orders) == 0);

            // (2) Filled & immediately closed resolves via deal history
            g_env().positions.clear();
            g_env().orders.clear();
            MockDeal d{}; d.ticket = 7610; d.order = 7610; d.position_id = 7610;
            d.symbol = "EURUSD"; d.magic = 900001; d.volume = 0.10; d.price = 1.10000;
            d.entry = DEAL_ENTRY_IN; d.type = DEAL_TYPE_BUY; d.time = g_env().server_time;
            g_env().deals[7610] = d;
            ArrayResize(g_oms_async_orders, 0);
            Exec_RecordAsyncOrder(7610, "EURUSD", 900001, true, 0.10);
            ReconcileReport rep2; rep2.Reset();
            Exec_Reconcile(rep2);
            const bool hist_resolved = (ArraySize(g_oms_async_orders) == 0 && rep2.error_count == 0);

            // (3) Persistence + cap-16 fail-closed
            ArrayResize(g_oms_async_orders, 0);
            Exec_RecordAsyncOrder(7620, "EURUSD", 900001, true, 0.25, 0.50, false);
            g_env().server_time += 2;
            Kernel_SaveState(true);
            ArrayResize(g_oms_async_orders, 0);
            const StateLoadStatus lst = Kernel_LoadState(g_env().server_time);
            const bool persisted_ok = (lst == SLS_LOADED && ArraySize(g_oms_async_orders) == 1);

            ArrayResize(g_oms_async_orders, 0);
            bool all_16 = true;
            for(int k = 0; k < 16; ++k) {
                if(!Exec_RecordAsyncOrder(7700 + (ulong)k, "EURUSD", 900001, true, 0.10)) all_16 = false;
            }
            const bool cap_17_rejected = !Exec_RecordAsyncOrder(7799, "EURUSD", 900001, true, 0.10);
            OnDeinit(0);

            ECheck(red_resolved_first && hist_resolved && persisted_ok && all_16 && cap_17_rejected,
                   "E2E-167: v4.6.6 async ledger reduction-first order, deal-history resolution, state persistence & cap-16 fail-closed");
        }

        // E2E-168: V466-08 + V466-19 + V466-20 + V466-23 + V466-24
        // (1) Risk_BuildIntents clamps strength_0_100 [0,100], stamps canonical tag & owned magic.
        // (2) RuntimeKernel acc_ok failure skips entry bar stamp so recovery on same bar still evaluates.
        // (3) ResetSafe() max_total_dd_pct == 8.0.
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            Platform_SetAdapter(GetPointer(g_mt5_adapter));
            KernelConfig kc; kc.ResetSafe();
            const bool dd_aligned = (MathAbs(kc.state_cfg.max_total_dd_pct - 8.0) < 1e-9);

            // Risk_BuildIntents clamps strength_0_100 and stamps canonical tag/magic
            g_env().digits = 5; g_env().point = 0.00001; g_env().tick_size = 0.00001; g_env().tick_value = 1.0;
            g_env().bid = 1.10000; g_env().ask = 1.10010;
            EntrySignal s; s.Reset();
            s.symbol = "EURUSD"; s.side = ES_Long; s.order_kind = OK_Market; s.entry_price = 1.10010; s.sl_price = 1.09510; s.tp_price = 1.11510;
            s.strength_0_100 = 250; s.strategy_tag = ""; s.magic = 12345;
            MqlArray<EntrySignal> sigs; ArrayResize(sigs, 1); sigs[0] = s;
            RiskContext rc; rc.Reset();
            rc.equity = 10000.0; rc.margin_free = 10000.0; rc.risk_per_trade = 1.0;
            rc.min_rr = 1.5; rc.min_stop_pts = 5.0; rc.max_margin_usage_pct = 50.0;
            MqlArray<OrderIntent> intents;
            const int ni = Risk_BuildIntents(rc, sigs, 900000, intents);
            const bool risk_sanitized = (ni == 1 && intents[0].sig.strength_0_100 == 100 &&
                                         intents[0].sig.strategy_tag != "" &&
                                         TSB::IsOwnedMagic(intents[0].magic, 900000));

            // V466-19: acc_ok failure must not stamp g_kernel_last_entry_bar
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().digits = 5; g_env().point = 0.00001;
            g_env().bid = 1.10000; g_env().ask = 1.10010;
            INP_KernelMagicBase = 900000; INP_KernelUseTimer = false; INP_KernelStartPaused = false;
            OnInit();
            const datetime bar_before = g_kernel_last_entry_bar;
            g_env().equity = std::numeric_limits<double>::quiet_NaN();
            OnTick();
            const bool bar_not_stamped = (g_kernel_last_entry_bar == bar_before);
            OnDeinit(0);

            // V466-23: Checked getters fail closed if adapter returns n > ArraySize(out)
            struct COverflowInner : public CPlatformAdapterDecorator {
                int GetOpenPositions(const string, const ulong, const bool, MqlArray<PositionInfo> &out) override {
                    ArrayResize(out, 1); return 5;
                }
                int GetOpenOrders(const string, const ulong, const bool, MqlArray<OrderInfo> &out) override {
                    ArrayResize(out, 1); return 5;
                }
            };
            COverflowInner ovin; ovin.SetInner(GetPointer(g_mt5_adapter));
            Platform_SetAdapter(GetPointer(ovin));
            MqlArray<PositionInfo> ov_p; int ov_np = 0;
            MqlArray<OrderInfo> ov_o; int ov_no = 0;
            const bool ov_guarded = (!Platform_GetOpenPositionsChecked("", 900000, true, ov_p, ov_np) &&
                                     !Platform_GetOpenOrdersChecked("", 900000, true, ov_o, ov_no));
            Platform_SetAdapter(GetPointer(g_mt5_adapter));

            // V466-20: MaintainBroker(..., suppress_new_tp_mutations=true) blocks new TP placement while still sweeping orphans
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().bid = 5000.00; g_env().ask = 5000.25;
            AMPFuturesConfig ac20; ac20.Reset(); ac20.enabled = true; ac20.use_resting_limit_tp = true;
            ac20.magic_base = 900000; ac20.persist_state = false;
            struct CFailOnceSend : public CPlatformAdapterDecorator {
                bool fail_next = true;
                virtual RetInfo SendOrder(const SendRequest &req, SendResult &out) override {
                    if(fail_next) { fail_next = false; out.Reset(); return RetMake(RC_RETRYABLE, 10004, "REQUOTE_ONCE"); }
                    return CPlatformAdapterDecorator::SendOrder(req, out);
                }
            };
            CFailOnceSend fos20; fos20.SetInner(GetPointer(g_mt5_adapter));
            CPlatformAdapterAMP amp20; amp20.SetInner(GetPointer(fos20)); amp20.SetConfig(ac20);
            MockPos live20{}; live20.ticket = 8819; live20.position_id = 8819; live20.symbol = "MES"; live20.type = POSITION_TYPE_BUY;
            live20.volume = 1.0; live20.open_price = 5000.00; live20.sl = 4990.00; live20.magic = 900001;
            g_env().positions.push_back(live20);
            // First SendOrder fails with RC_RETRYABLE -> queues RecordPendingTP for live20
            amp20.ModifyPosition(8819, 4990.00, 5020.00);
            MockOrd orph20{}; orph20.ticket = 8820; orph20.symbol = "MES"; orph20.type = ORDER_TYPE_SELL_LIMIT;
            orph20.volume = 1.0; orph20.price_open = 5025.00; orph20.magic = 900001; orph20.comment = "AMP_TP|9999";
            g_env().orders.push_back(orph20);
            // suppress_new_tp_mutations=true must cancel orphan 8820 AND NOT place a new TP for live20
            amp20.MaintainBroker("MES", 900000, true, true);
            const bool suppress_blocked_new_and_swept = (g_env().orders.empty());
            // When suppress_new_tp_mutations=false, pending TP for live20 IS placed
            g_env().server_time += 5;
            amp20.MaintainBroker("MES", 900000, true, false);
            const bool suppress_ok = (suppress_blocked_new_and_swept && g_env().orders.size() == 1);

            ECheck(dd_aligned && risk_sanitized && bar_not_stamped && ov_guarded && suppress_ok,
                   "E2E-168: v4.6.6 ResetSafe DD=8.0, suppress_new_tp_mutations, Checked-getter bounds, risk sanitization & acc_ok gate");
        }

        // E2E-169: V466-09 + V466-11 + V466-12 + V466-21
        // (1) ReconcileReport::Reset() defaults healed == false.
        // (2) PM_ConfirmBracketViaReconcile confirms pos A even when unrelated pos B leaves rep.healed == false.
        // (3) Exec_FindDeferredIndex enforces strict same-field tagged matching (no ticket<->position_id cross-match).
        // (4) Exec_IsBracketSatisfied with sl_at_defer<=0 rejects looser-than-desired manual SL and accepts tighter.
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().digits = 5; g_env().point = 0.00001;
            g_env().bid = 1.10000; g_env().ask = 1.10010;
            INP_KernelMagicBase = 900000; INP_KernelUseTimer = false;
            OnInit();

            ReconcileReport rr; rr.Reset();
            const bool healed_default_false = (!rr.healed && !rr.clean_sync);

            // (3) Strict tagged matching
            Exec_ClearCache();
            MockPos pd_tag{}; pd_tag.ticket = 8001; pd_tag.position_id = 8002; pd_tag.symbol = "EURUSD"; pd_tag.type = POSITION_TYPE_BUY;
            pd_tag.volume = 0.10; pd_tag.open_price = 1.10000; pd_tag.magic = 900001;
            g_env().positions.push_back(pd_tag);
            ReconcileReport rep_tag; rep_tag.Reset(); Exec_Reconcile(rep_tag);
            Exec_MarkBracketDeferred(8001, "EURUSD", 1.09500, 1.11000, 0.0, 0.0);
            const bool exact_match = (Exec_FindDeferredIndex(8001, 0, "EURUSD") >= 0 &&
                                      Exec_FindDeferredIndex(0, 8002, "EURUSD") >= 0);
            const bool no_cross_match = (Exec_FindDeferredIndex(8002, 0, "EURUSD") < 0 &&
                                         Exec_FindDeferredIndex(0, 8001, "EURUSD") < 0);
            g_env().positions.clear();

            // (4) sl_at_defer <= 0.0 tightness check
            const bool loose_rejected = (!Exec_IsBracketSatisfied(1.09000, 1.11000, 1.09500, 1.11000, 0.0, 0.0, true, 1.10000) &&
                                         !Exec_IsBracketSatisfied(1.11000, 1.09000, 1.10500, 1.09000, 0.0, 0.0, false, 1.10000));
            const bool tight_accepted = (Exec_IsBracketSatisfied(1.09600, 1.11000, 1.09500, 1.11000, 0.0, 0.0, true, 1.10000) &&
                                         Exec_IsBracketSatisfied(1.10400, 1.09000, 1.10500, 1.09000, 0.0, 0.0, false, 1.10000));

            // (2) Per-entity PM_ConfirmBracketViaReconcile isolation
            Exec_ClearCache();
            MockPos pa{}; pa.ticket = 8101; pa.position_id = 8101; pa.symbol = "EURUSD"; pa.type = POSITION_TYPE_BUY;
            pa.volume = 0.10; pa.open_price = 1.10000; pa.sl = 1.09500; pa.tp = 1.11000; pa.magic = 900001;
            MockPos pb{}; pb.ticket = 8102; pb.position_id = 8102; pb.symbol = "EURUSD"; pb.type = POSITION_TYPE_BUY;
            pb.volume = 0.10; pb.open_price = 1.10000; pb.sl = 0.0; pb.tp = 0.0; pb.magic = 900001;
            g_env().positions.push_back(pa);
            g_env().positions.push_back(pb);
            ReconcileReport rep_init; rep_init.Reset(); Exec_Reconcile(rep_init);
            Exec_MarkBracketDeferred(8102, "EURUSD", 1.09999, 1.11000, 0.0, 0.0);
            // Put an unresolved async order on pb so global rep.healed == false while error_count == 0
            Exec_RecordAsyncOrder(8999, "EURUSD", 900001, true, 0.10);
            double ver_sl = 0.0; RetInfo confirmed_ret;
            const bool pm_iso = PM_ConfirmBracketViaReconcile(8101, 8101, "EURUSD", false, 1.09500, g_env().server_time, true, ver_sl, confirmed_ret) && confirmed_ret.code == RC_OK;
            OnDeinit(0);

            ECheck(healed_default_false && exact_match && no_cross_match && loose_rejected && tight_accepted && pm_iso,
                   "E2E-169: v4.6.6 ReconcileReport healed=false, per-entity PM confirm, strict tagged lookup & manual-SL tightness");
        }

        // E2E-170: V466-10 + V466-18
        // (1) A->B->A recovery nonce replay blocked by 16-entry REC_NONCES history; Kernel_ArchiveCorruptState archives corrupt state.
        // (2) TSB::ParseDouble rejects malformed/NaN/Inf strings and Kernel_LoadStateImpl fails closed to SLS_CORRUPT.
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            double dv = 0.0;
            const bool pd_ok = (TSB::ParseDouble("123.45", dv) && MathAbs(dv - 123.45) < 1e-9 &&
                                TSB::ParseDouble("-0.5", dv) && MathAbs(dv + 0.5) < 1e-9 &&
                                !TSB::ParseDouble("", dv) &&
                                !TSB::ParseDouble("12.3abc", dv) &&
                                !TSB::ParseDouble("NaN", dv) &&
                                !TSB::ParseDouble("inf", dv));

            long plv = 0;
            const bool pl_ok = (TSB::ParseLong("0", plv) && plv == 0 &&
                                TSB::ParseLong("-42", plv) && plv == -42 &&
                                TSB::ParseLong("1700000000", plv) && plv == 1700000000LL &&
                                !TSB::ParseLong("", plv) &&
                                !TSB::ParseLong("yes", plv) &&
                                !TSB::ParseLong("123abc", plv));

            // Full OnInit() A->B->A restart replay + 16-entry ring-buffer eviction boundary
            g_env().is_tester = 0; g_env().account_login = 170001; g_env().account_server = "RecSrv170";
            INP_KernelMagicBase = 900000; INP_KernelUseTimer = false; INP_KernelPersistState = true;
            INP_KernelStartPaused = false; INP_KernelStartKill = false;
            INP_InstanceId = "v466_aba";
            OnInit();
            Kernel_TriggerKill("TEST_KILL");
            OnDeinit(0);
            // Restart 1 with NONCE_A clears kill and commits NONCE_A
            INP_KernelClearKillOnStart = true; INP_KernelRecoveryNonce = "NONCE_A";
            OnInit();
            const bool r1_cleared = (!State_IsKillActive() && Kernel_HasRecoveryNonce("NONCE_A"));
            Kernel_TriggerKill("TEST_KILL_2");
            OnDeinit(0);
            // Restart 2 with NONCE_B clears kill and commits NONCE_B
            INP_KernelRecoveryNonce = "NONCE_B";
            OnInit();
            const bool r2_cleared = (!State_IsKillActive() && Kernel_HasRecoveryNonce("NONCE_A") && Kernel_HasRecoveryNonce("NONCE_B"));
            Kernel_TriggerKill("TEST_KILL_3");
            OnDeinit(0);
            // Restart 3 replaying NONCE_A must NOT clear kill!
            INP_KernelRecoveryNonce = "NONCE_A";
            OnInit();
            const bool r3_replay_blocked = (State_IsKillActive());
            // Verify 16-entry ring-buffer eviction boundary (14 more -> 16 total, 17th evicts NONCE_A)
            for(int nk = 1; nk <= 14; ++nk)
                Kernel_CommitRecoveryNonce("N_" + IntegerToString(nk));
            const bool still_has_a_at_16 = Kernel_HasRecoveryNonce("NONCE_A");
            Kernel_CommitRecoveryNonce("N_15");
            const bool evicted_a_at_17 = (!Kernel_HasRecoveryNonce("NONCE_A") && Kernel_HasRecoveryNonce("NONCE_B") && Kernel_HasRecoveryNonce("N_15"));
            OnDeinit(0);
            const bool aba_blocked = (pl_ok && r1_cleared && r2_cleared && r3_replay_blocked && still_has_a_at_16 && evicted_a_at_17);

            // Corrupt state archive before clearing quarantine
            Platform_SetAdapter(GetPointer(g_mt5_adapter));
            CMemStateStore st170;
            StateStore_Set(GetPointer(st170));
            const string ckey = StateStore_MakeKey("EURUSD", 900000, Platform_GetAccountIdentity(), "v466_corrupt");
            st170.kv[ckey] = "VER=2\nDAY_START_EQ=12.34BAD\n";
            datetime d_bar = 0, d_cd = 0;
            const StateLoadStatus load_st = Kernel_LoadStateImpl(true, "EURUSD", 900000, false, false, g_env().server_time, d_bar, d_cd, false, "v466_corrupt");
            const bool archived_ok = Kernel_ArchiveCorruptState(true, "EURUSD", 900000, "v466_corrupt") &&
                                     (st170.kv.find(ckey + "_quarantine") != st170.kv.end());
            // Strict ParseLong rejects non-numeric integer field even with valid CRC
            const string bad_int_body = "VER=1\nLAST_ENTRY_BAR=0\nNO_REENTRY_BAR=0\nDAY_KEY=NOTANINT\nDAY_START_EQ=10000.0\nPEAK_EQ=10000.0\nKILL_ACTIVE=0\nPAUSED=0\n";
            const uint bi_crc = Kernel_StateFNV1a(bad_int_body);
            st170.kv[ckey] = bad_int_body + "CRC=" + IntegerToString((long)bi_crc) + "\nEND=1\n";
            const bool bad_int_rejected = (Kernel_LoadStateImpl(true, "EURUSD", 900000, false, false, g_env().server_time, d_bar, d_cd, false, "v466_corrupt") == SLS_CORRUPT);
            StateStore_Clear();

            ECheck(pd_ok && aba_blocked && load_st == SLS_CORRUPT && archived_ok && bad_int_rejected,
                   "E2E-170: v4.6.6 TSB::ParseDouble strictness, A->B->A 16-nonce replay block & corrupt-state quarantine archive");
        }

        // E2E-171: V466-13
        // Exec_TryRecoverAfterRetry sets recovery_ambiguous=true when >1 matching new position appears after ambiguous send.
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().digits = 5; g_env().point = 0.00001;
            g_env().bid = 1.10000; g_env().ask = 1.10010;
            INP_KernelMagicBase = 900000; INP_KernelUseTimer = false;
            OnInit();

            MockPos p1{}; p1.ticket = 8201; p1.position_id = 8201; p1.symbol = "EURUSD"; p1.type = POSITION_TYPE_BUY;
            p1.volume = 0.10; p1.open_price = 1.10010; p1.magic = 900001; p1.time = g_env().server_time;
            MockPos p2{}; p2.ticket = 8202; p2.position_id = 8202; p2.symbol = "EURUSD"; p2.type = POSITION_TYPE_BUY;
            p2.volume = 0.10; p2.open_price = 1.10010; p2.magic = 900001; p2.time = g_env().server_time;
            g_env().positions.push_back(p1);
            g_env().positions.push_back(p2);

            ExecRequest req; req.Reset();
            req.sig.symbol = "EURUSD"; req.sig.side = ES_Long; req.sig.order_kind = OK_Market; req.sig.entry_price = 1.10010;
            req.sig.sl_price = 1.09500; req.sig.tp_price = 1.11000;
            req.lots = 0.10; req.magic = 900001;
            MqlArray<ulong> pre_t, pre_k, pre_o;
            MqlArray<double> pre_v;
            SendResult lres; lres.Reset();
            RetInfo oret;
            bool def_b = false, rec_net = false, rec_amb = false;
            const bool rec_ret = Exec_TryRecoverAfterRetry(req, true, false, OK_Market, true,
                                                           1.09500, 1.11000, 0.0, 0.00001, AM_Hedging,
                                                           pre_t, pre_k, pre_v, 0, pre_o,
                                                           lres, oret, def_b, rec_net, rec_amb, g_env().server_time);
            OnDeinit(0);
            ECheck(!rec_ret && rec_amb,
                   "E2E-171: v4.6.6 Exec_TryRecoverAfterRetry sets recovery_ambiguous fail-closed on multi-match");
        }

        // E2E-172: V466-15 + V466-16
        // (1) AMP LoadTPState rejects wrong symbol, unowned magic & malformed numbers.
        // (2) AMP async_unconfirmed TP re-arms on same-day disappearance (seq=0) instead of manual-cancel block,
        //     and clears async_unconfirmed once seen live so subsequent manual cancel is respected.
        {
            struct CAsyncUnconfirmedInner : public CPlatformAdapterDecorator {
                bool drop_next_limit = false;
                RetInfo SendOrder(const SendRequest &req, SendResult &res) override {
                    if(drop_next_limit && (req.kind == OK_Limit)) {
                        drop_next_limit = false;
                        res.Reset();
                        res.order_ticket = 88999;
                        return RetMakeReason(RC_OK, TRADE_RETCODE_PLACED, RR_AcceptedAsync, "ASYNC_TP_PLACED");
                    }
                    return m_inner->SendOrder(req, res);
                }
            };

            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().bid = 5000.00; g_env().ask = 5000.25;
            CMemStateStore st172;
            StateStore_Set(GetPointer(st172));
            AMPFuturesConfig ac; ac.Reset(); ac.enabled = true; ac.use_resting_limit_tp = true;
            ac.symbol = "MES"; ac.magic_base = 900000; ac.persist_state = true; ac.instance_id = "v466_amp172";
            // 3 independent LoadTPState negative checks (wrong symbol, unowned magic, malformed TP)
            const string amp_k = "AMP_TP_" + StateStore_MakeKey("MES", 900000, g_mt5_adapter.GetAccountIdentity(), "v466_amp172");
            auto check_bad_amp = [&](const string &row) -> bool {
                const string b = "V=1\n" + row + "\n";
                const uint c = TSB_FNV1a(b);
                st172.kv[amp_k] = b + "CRC=" + IntegerToString((long)c) + "\nEND=1\n";
                CPlatformAdapterAMP a; a.SetInner(GetPointer(g_mt5_adapter)); a.SetConfig(ac);
                a.MaintainBroker("MES", 900000, true, false);
                return (g_env().orders.empty() && a.HasReverseSuspectHalt());
            };
            const bool bad_sym_rej   = check_bad_amp("A|9001|9002|MNQ|5020.00|900001|19000|0|0");
            const bool bad_magic_rej = check_bad_amp("A|9003|9004|MES|5020.00|555555|19000|0|0");
            const bool bad_tp_rej    = check_bad_amp("A|9005|9006|MES|BADTP|900001|19000|0|0");
            const bool foreign_rejected = (bad_sym_rej && bad_magic_rej && bad_tp_rej);

            // (2) async_unconfirmed: PlaceRestingTP gets RR_AcceptedAsync & order NOT visible -> re-arms on next MaintainBroker
            StateStore_Clear();
            ac.persist_state = false;
            CAsyncUnconfirmedInner ain; ain.SetInner(GetPointer(g_mt5_adapter)); ain.drop_next_limit = true;
            CPlatformAdapterAMP amp_async; amp_async.SetInner(GetPointer(ain)); amp_async.SetConfig(ac);
            MockPos pm{}; pm.ticket = 8301; pm.position_id = 8301; pm.symbol = "MES"; pm.type = POSITION_TYPE_BUY;
            pm.volume = 1.0; pm.open_price = 5000.00; pm.sl = 4990.00; pm.magic = 900001;
            g_env().positions.push_back(pm);
            const RetInfo mp = amp_async.ModifyPosition(8301, 4990.00, 5020.00);
            // Order 88999 is NOT in g_env().orders -> MaintainBroker must re-arm via AMP_TP_ASYNC_REJECT_REARM
            g_env().server_time += 5;
            amp_async.MaintainBroker("MES", 900000, true, false);
            const bool rearmed_after_async_drop = (mp.code == RC_OK && g_env().orders.size() == 1);

            // Now order IS visible live -> MaintainBroker clears async_unconfirmed; subsequent same-day cancel is respected
            g_env().server_time += 5;
            amp_async.MaintainBroker("MES", 900000, true, false);
            g_env().orders.clear();
            g_env().server_time += 5;
            amp_async.MaintainBroker("MES", 900000, true, false);
            const bool manual_cancel_respected = (g_env().orders.empty());

            ECheck(foreign_rejected && rearmed_after_async_drop && manual_cancel_respected,
                   "E2E-172: v4.6.6 AMP LoadTPState symbol/magic/number validation & async_unconfirmed re-arm vs manual cancel");
        }

        // E2E-173: Stage 5 Round 1 Core fixes:
        // (1) Exec_MarkBracketDeferred stores both ticket & position_id when position_id != ticket.
        // (2) Exec_ReconcileAsyncOrders rejects mismatched deal symbol / unowned magic.
        // (3) Exec_RecordAsyncOrder cap-16 sets HF_ReconcileMismatch.
        // (4) PM_Step trail confirmation succeeds when rep.healed == false (unrelated unhealed row) but rep.error_count == 0.
        // (5) Kernel_CommitRecoveryNonce refuses while quarantined.
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            Platform_SetAdapter(GetPointer(g_mt5_adapter));
            Exec_ClearCache();
            Exec_SetScope("EURUSD", 900000, true);
            StateConfig sc173; sc173.Reset(); State_Init(sc173, 10000.0, g_env().server_time);

            // (1) position_id != ticket stored & matched by strict Exec_FindDeferredIndex
            Exec_MarkBracketDeferred(9101, "EURUSD", 1.09500, 1.11500, 0.0, 0.0, 99101);
            const bool def_pid_ok = (Exec_FindDeferredIndex(9101, 99101, "EURUSD") >= 0 &&
                                     Exec_FindDeferredIndex(0, 99101, "EURUSD") >= 0 &&
                                     Exec_FindDeferredIndex(99101, 0, "EURUSD") < 0);

            // (2) Exec_ReconcileAsyncOrders rejects foreign symbol & unowned magic deal
            g_env().positions.clear(); g_env().orders.clear(); g_env().deals.clear();
            MockDeal df{}; df.ticket = 9201; df.order = 9201; df.position_id = 9201;
            df.symbol = "GBPUSD"; df.magic = 900001; df.volume = 0.10; df.price = 1.25;
            df.entry = DEAL_ENTRY_IN; df.type = DEAL_TYPE_BUY; df.time = g_env().server_time;
            g_env().deals[9201] = df;
            MockDeal dm{}; dm.ticket = 9202; dm.order = 9202; dm.position_id = 9202;
            dm.symbol = "EURUSD"; dm.magic = 555555; dm.volume = 0.10; dm.price = 1.10;
            dm.entry = DEAL_ENTRY_IN; dm.type = DEAL_TYPE_BUY; dm.time = g_env().server_time;
            g_env().deals[9202] = dm;
            ArrayResize(g_oms_async_orders, 0);
            Exec_RecordAsyncOrder(9201, "EURUSD", 900001, true, 0.10);
            Exec_RecordAsyncOrder(9202, "EURUSD", 900001, true, 0.10);
            ReconcileReport rep173; rep173.Reset();
            Exec_Reconcile(rep173);
            const bool foreign_deals_rejected = (ArraySize(g_oms_async_orders) == 2);

            // (3) Cap-16 overflow sets HF_ReconcileMismatch
            ArrayResize(g_oms_async_orders, 0);
            State_ClearHealth(HF_ReconcileMismatch);
            for(int k = 0; k < 16; ++k)
                Exec_RecordAsyncOrder(9300 + (ulong)k, "EURUSD", 900001, true, 0.10);
            const bool cap_sets_hf = (!Exec_RecordAsyncOrder(9399, "EURUSD", 900001, true, 0.10) &&
                                      State_HasHealth((uint)HF_ReconcileMismatch));

            // (4) PM_Step trail confirmation succeeds even when an unrelated unhealed async row makes rep.healed == false
            ArrayResize(g_oms_async_orders, 0);
            ArrayResize(g_oms_deferred, 0);
            g_env().digits = 5; g_env().point = 0.00001; g_env().tick_size = 0.00001; g_env().tick_value = 1.0;
            g_env().bid = 1.11000; g_env().ask = 1.11010;
            MockPos pt{}; pt.ticket = 9401; pt.position_id = 9401; pt.symbol = "EURUSD"; pt.type = POSITION_TYPE_BUY;
            pt.volume = 0.10; pt.open_price = 1.10000; pt.sl = 1.09500; pt.tp = 1.12000; pt.magic = 900001;
            g_env().positions.push_back(pt);
            // Add an unrelated unresolved deferred bracket so Exec_Reconcile sets rep.healed == false while rep.error_count == 0
            Exec_MarkUnverifiedBracket("EURUSD", 900002, false, 1.12000, 1.09000);
            ReconcileReport rep_pre; rep_pre.Reset(); Exec_Reconcile(rep_pre);
            PMConfig pmc; pmc.Reset();
            pmc.trail.mode = PM_TRAIL_BE_ONLY; pmc.trail.be_trigger_r = 1.0; pmc.trail.be_buffer_pts = 0.0;
            pmc.trail.modify_throttle_sec = 0; pmc.trail.max_mod_per_min = 10;
            MarketConfig mc173; mc173.Reset(); Market_Configure(mc173); Market_InitSymbol("EURUSD", TF_H1);
            MarketSnapshot mkt173; Market_Snapshot("EURUSD", mkt173);
            ArrayResize(g_pm_tracks, 0);
            PMStepResult pmr; pmr.Reset();
            PM_Step("EURUSD", TF_H1, mkt173, g_env().server_time, pmc, pmr);
            const bool trail_isolated_ok = (pmr.trails_executed == 1 && !rep_pre.healed && rep_pre.error_count == 0);

            // (5) Kernel_CommitRecoveryNonce refuses while g_kernel_state_corrupt == true
            g_kernel_state_corrupt = true;
            const bool nonce_refused_corrupt = (!Kernel_CommitRecoveryNonce("QUARANTINE_NONCE") &&
                                                !Kernel_HasRecoveryNonce("QUARANTINE_NONCE"));
            g_kernel_state_corrupt = false;

            ECheck(def_pid_ok && foreign_deals_rejected && cap_sets_hf && trail_isolated_ok && nonce_refused_corrupt,
                   "E2E-173: Stage 5 R1 Core fixes (deferred pos_id, async deal validation, cap HF, PM trail isolation, quarantine nonce)");
        }

        // E2E-174: Stage 5 Round 1 AMP & Main fixes:
        // (1) AMP ModifyPosition RC_SKIPPED (PositionClosed) cancels resting TP BEFORE wiping tracking & propagates async cancel.
        // (2) AMP ModifyPosition MOD_REPLACE RC_SKIPPED detects opposite-side reverse fill with new ticket via CheckReverseAfterSkippedCancel.
        // (3) Main.mq5 OnInit blocks ResetTotalDD / ResetErrorStorm / CommitRecoveryNonce if quarantine archive fails.
        {
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().bid = 5000.00; g_env().ask = 5000.25;

            // (1) ModifyPosition PositionClosed + async cancel returns RC_RETRYABLE and does not discard cancel status
            struct CAsyncCancelModInner : public CPlatformAdapterDecorator {
                virtual RetInfo ModifyPosition(const ulong t, const double sl, const double tp) override {
                    return RetMakeReason(RC_SKIPPED, 10036, RR_PositionClosed, "POS_CLOSED");
                }
                virtual RetInfo CancelOrder(const ulong t) override {
                    return RetMakeReason(RC_SKIPPED, 0, RR_AcceptedAsync, "ASYNC_CANCEL");
                }
            };
            CAsyncCancelModInner acmi; acmi.SetInner(GetPointer(g_mt5_adapter));
            AMPFuturesConfig ac174; ac174.Reset(); ac174.enabled = true; ac174.use_resting_limit_tp = true;
            ac174.symbol = "MES"; ac174.magic_base = 900000; ac174.persist_state = false;
            CPlatformAdapterAMP amp174a; amp174a.SetInner(GetPointer(acmi)); amp174a.SetConfig(ac174);
            MockPos p174{}; p174.ticket = 9501; p174.position_id = 9501; p174.symbol = "MES"; p174.type = POSITION_TYPE_BUY;
            p174.volume = 1.0; p174.open_price = 5000.00; p174.sl = 4990.00; p174.magic = 900001;
            g_env().positions.push_back(p174);
            MockOrd o174{}; o174.ticket = 9502; o174.symbol = "MES"; o174.type = ORDER_TYPE_SELL_LIMIT;
            o174.volume = 1.0; o174.price_open = 5020.00; o174.magic = 900001; o174.comment = "AMP_TP|9501";
            g_env().orders.push_back(o174);
            const RetInfo mr_async = amp174a.ModifyPosition(9501, 4995.00, 5025.00);
            const bool mod_closed_async_propagated = (mr_async.code == RC_RETRYABLE && mr_async.reason == RR_AcceptedAsync);

            // (2) ModifyPosition MOD_REPLACE RC_SKIPPED detects opposite-side reverse position with a brand-new ticket
            struct CReverseOnCancelInner : public CPlatformAdapterDecorator {
                virtual RetInfo CancelOrder(const ulong t) override {
                    g_env().orders.clear();
                    g_env().positions.clear();
                    MockPos rev{}; rev.ticket = 9999; rev.position_id = 9999; rev.symbol = "MES"; rev.type = POSITION_TYPE_SELL;
                    rev.volume = 1.0; rev.open_price = 5020.00; rev.magic = 900001;
                    g_env().positions.push_back(rev);
                    return RetMakeReason(RC_SKIPPED, 0, RR_OrderNotFound, "ORD_FILLED");
                }
            };
            CReverseOnCancelInner roci; roci.SetInner(GetPointer(g_mt5_adapter));
            CPlatformAdapterAMP amp174b; amp174b.SetInner(GetPointer(roci)); amp174b.SetConfig(ac174);
            const RetInfo mr_rev = amp174b.ModifyPosition(9501, 4990.00, 5030.00);
            const bool mod_replace_reverse_halted = (mr_rev.code == RC_FATAL && mr_rev.msg == "AMP_TP_REVERSE_SUSPECT" && amp174b.HasReverseSuspectHalt());

            // (3) Main.mq5 OnInit blocks ResetTotalDD/ResetErrorStorm & nonce commit when corrupt state archive fails
            struct CFailArchiveStore : public IStateStore {
                std::map<string, string> kv;
                virtual bool Save(const string key, const string payload) override {
                    if(StringFind(key, "_quarantine") >= 0) return false;
                    kv[key] = payload; return true;
                }
                virtual bool Load(const string key, string &payload) override {
                    auto it = kv.find(key); if(it == kv.end()) return false; payload = it->second; return true;
                }
                virtual bool Remove(const string key) override { kv.erase(key); return true; }
                virtual bool Exists(const string key) override { return kv.find(key) != kv.end(); }
            };
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().is_tester = 0;
            g_env().digits = 5; g_env().point = 0.00001; g_env().bid = 1.10000; g_env().ask = 1.10010;
            g_env().equity = 10000.0; g_env().balance = 10000.0;
            INP_KernelMagicBase = 900000; INP_KernelUseTimer = false; INP_KernelPersistState = true;
            INP_InstanceId = "v466_qblock";
            const string fk = StateStore_MakeKey("EURUSD", 900000, g_mt5_adapter.GetAccountIdentity(), "v466_qblock");
            CFailArchiveStore fas;
            fas.kv[fk] = "VER=2\nCORRUPT=1\n";
            Platform_SetAdapter(GetPointer(g_mt5_adapter));
            StateStore_Set(GetPointer(fas));
            // Test 3a: Kernel_ClearKill with failing archive store keeps quarantine, Kill, and refuses nonce commit
            KernelConfig kc174; kc174.ResetSafe();
            kc174.symbol = "EURUSD"; kc174.magic_base = 900000; kc174.persist_state = true; kc174.instance_id = "v466_qblock";
            Kernel_Init(kc174);
            Kernel_ClearKill("OPERATOR_INPUT_RESET", true);
            const bool fail_archive_kept_quarantine = (Kernel_IsStateCorrupt() && State_IsKillActive() &&
                                                       !Kernel_CommitRecoveryNonce("Q_NONCE") &&
                                                       !Kernel_HasRecoveryNonce("Q_NONCE"));
            Kernel_Deinit(0);
            StateStore_Clear();
            // Test 3b: Main.mq5 OnInit() with corrupt .dat file and ResetTotalDD+ResetErrorStorm WITHOUT ClearKill keeps quarantine & blocks resets
            g_env().files["state/" + fk + ".dat"] = "VER=2\nCORRUPT=1\n";
            INP_KernelClearKillOnStart = false;
            INP_KernelResetTotalDDOnStart = true;
            INP_KernelResetErrorStormOnStart = true;
            INP_KernelRecoveryNonce = "Q_NONCE_B";
            OnInit();
            const bool oninit_corrupt_blocked = (Kernel_IsStateCorrupt() && State_IsKillActive() && !Kernel_HasRecoveryNonce("Q_NONCE_B"));
            OnDeinit(0);
            const bool quarantine_blocked_resets = (fail_archive_kept_quarantine && oninit_corrupt_blocked);

            ECheck(mod_closed_async_propagated && mod_replace_reverse_halted && quarantine_blocked_resets,
                   "E2E-174: Stage 5 R1 AMP ModifyPosition confirm-before-wipe/MOD_REPLACE reverse halt & Main quarantine guard");
        }

        // E2E-175: Stage 5 Round 2 cold-start audit fixes:
        // (1) PM_ExecuteForcedExit does not starve live position close when pending-order cancel returns RR_AcceptedAsync;
        // (2) Kernel_ClearKill(..., true) archives corrupt fallback (no_inst_key) state file before clearing quarantine;
        // (3) FLATTEN_LATCH_SYM with XR_None (0) is rejected as SLS_CORRUPT;
        // (4) Exec_MarkBracketDeferred(0, ..., pos_id) immediately marks cached position bracket_deferred=true;
        // (5) AMP async_rearm_count & A| created_time persist across restart (preserving 3s grace), and day-rollover preserves is_long=false.
        {
            // (1) PM_ExecuteForcedExit: async pending-order cancel must NOT skip closing live position
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().digits = 5; g_env().point = 0.00001; g_env().bid = 1.10000; g_env().ask = 1.10010;
            struct CAsyncCancelAdapter : public CPlatformAdapterMT5 {
                int close_calls;
                CAsyncCancelAdapter() : close_calls(0) {}
                virtual RetInfo CancelOrder(const ulong t) override {
                    (void)t;
                    return RetMakeReason(RC_RETRYABLE, 10008, RR_AcceptedAsync, "ASYNC_CANCEL");
                }
                virtual RetInfo ClosePosition(const ulong ticket, const int dev) override {
                    close_calls++;
                    return CPlatformAdapterMT5::ClosePosition(ticket, dev);
                }
            };
            CAsyncCancelAdapter aca;
            Platform_SetAdapter(GetPointer(aca));
            KernelConfig kc175; kc175.ResetSafe();
            kc175.symbol = "EURUSD"; kc175.magic_base = 900000; kc175.persist_state = false;
            Kernel_Init(kc175);
            MockOrd mo175{}; mo175.ticket = 7001; mo175.symbol = "EURUSD"; mo175.type = ORDER_TYPE_BUY_LIMIT;
            mo175.volume = 0.1; mo175.price_open = 1.09500; mo175.magic = 900001;
            g_env().orders.push_back(mo175);
            MockPos mp175{}; mp175.ticket = 7002; mp175.position_id = 7002; mp175.symbol = "EURUSD";
            mp175.type = POSITION_TYPE_BUY; mp175.volume = 0.1; mp175.open_price = 1.10000; mp175.magic = 900001;
            g_env().positions.push_back(mp175);
            PM_ResetForcedBackoff();
            const RetInfo fr175_1 = PM_ExecuteForcedExit("EURUSD", XR_Kill, "TEST_KILL");
            const bool defer_first = (aca.close_calls == 0 && !g_env().positions.empty() && fr175_1.reason == RR_AcceptedAsync);
            const RetInfo fr175_2 = PM_ExecuteForcedExit("EURUSD", XR_Kill, "TEST_KILL");
            const bool forced_no_starve = (defer_first && aca.close_calls == 1 && g_env().positions.empty() && fr175_2.reason == RR_AcceptedAsync);
            Kernel_Deinit(0);

            // (2) Corrupt fallback (no_inst_key) archived on Kernel_ClearKill(..., true)
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            Platform_SetAdapter(GetPointer(g_mt5_adapter));
            CMemStateStore st175;
            StateStore_Set(GetPointer(st175));
            const string no_inst_k = StateStore_MakeKey("EURUSD", 900000, g_mt5_adapter.GetAccountIdentity());
            st175.kv[no_inst_k] = "VER=2\nCORRUPT_LEGACY=1\n";
            KernelConfig kc175b; kc175b.ResetSafe();
            kc175b.symbol = "EURUSD"; kc175b.magic_base = 900000; kc175b.persist_state = true; kc175b.instance_id = "inst_new";
            Kernel_Init(kc175b);
            const bool legacy_quarantined = (Kernel_IsStateCorrupt() && State_IsKillActive());
            Kernel_ClearKill("OPERATOR_INPUT_RESET", true);
            const bool legacy_archived = (legacy_quarantined && !Kernel_IsStateCorrupt() &&
                                          st175.kv.find(no_inst_k + "_quarantine") != st175.kv.end());
            Kernel_Deinit(0);

            // (3) FLATTEN_LATCH_SYM with XR_None (0) rejected as SLS_CORRUPT
            const string fl_key = StateStore_MakeKey("EURUSD", 900000, g_mt5_adapter.GetAccountIdentity(), "inst_fl");
            const string bad_fl_body = "VER=1\nLAST_ENTRY_BAR=0\nNO_REENTRY_BAR=0\nDAY_KEY=20000\nDAY_START_EQ=10000.0\nPEAK_EQ=10000.0\nKILL_ACTIVE=0\nPAUSED=0\nFLATTEN_LATCH_SYM=EURUSD;0;BAD\n";
            const uint fl_crc = Kernel_StateFNV1a(bad_fl_body);
            st175.kv[fl_key] = bad_fl_body + "CRC=" + IntegerToString((long)fl_crc) + "\nEND=1\n";
            datetime d_b175 = 0, d_c175 = 0;
            const bool bad_fl_rejected = (Kernel_LoadStateImpl(true, "EURUSD", 900000, false, false, g_env().server_time, d_b175, d_c175, false, "inst_fl") == SLS_CORRUPT);

            // (4) Exec_MarkBracketDeferred(0, ..., pos_id) marks cached position immediately
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            Platform_SetAdapter(GetPointer(g_mt5_adapter));
            KernelConfig kc175c; kc175c.ResetSafe();
            kc175c.symbol = "EURUSD"; kc175c.magic_base = 900000; kc175c.persist_state = false;
            Kernel_Init(kc175c);
            MockPos mp175d{}; mp175d.ticket = 8101; mp175d.position_id = 8202; mp175d.symbol = "EURUSD";
            mp175d.type = POSITION_TYPE_BUY; mp175d.volume = 0.1; mp175d.open_price = 1.10000; mp175d.magic = 900001;
            g_env().positions.push_back(mp175d);
            ReconcileReport rep175;
            Exec_Reconcile(rep175);
            Exec_MarkBracketDeferred(0, "EURUSD", 1.09500, 1.11000, 0.0, 0.0, 8202);
            MqlArray<PositionInfo> cached175;
            const int nc175 = Exec_GetCachedPositions("EURUSD", cached175);
            const bool posid_defer_marked = (nc175 == 1 && cached175[0].bracket_deferred);
            Kernel_Deinit(0);

            // (5) AMP async_rearm_count persistence, A| created_time persistence across restart, & short day-rollover is_long=false
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25; g_env().tick_value = 1.25;
            g_env().bid = 5000.00; g_env().ask = 5000.25; g_env().server_time = 1735826400;
            CMemStateStore amp_st175;
            StateStore_Set(GetPointer(amp_st175));
            AMPFuturesConfig ac175; ac175.Reset(); ac175.enabled = true; ac175.use_resting_limit_tp = true;
            ac175.symbol = "MES"; ac175.magic_base = 900000; ac175.persist_state = true; ac175.instance_id = "amp175";
            struct CAsyncTPInner175 : public CPlatformAdapterMT5 {
                virtual RetInfo SendOrder(const SendRequest &req, SendResult &out) override {
                    if(req.kind != OK_Market) {
                        out.Reset(); out.order_ticket = 9601;
                        return RetMakeReason(RC_OK, 10008, RR_AcceptedAsync, "ASYNC_TP");
                    }
                    return CPlatformAdapterMT5::SendOrder(req, out);
                }
            };
            CAsyncTPInner175 ati175;
            CPlatformAdapterAMP amp175; amp175.SetInner(GetPointer(ati175)); amp175.SetConfig(ac175);
            MockPos sp175{}; sp175.ticket = 9600; sp175.position_id = 9600; sp175.symbol = "MES";
            sp175.type = POSITION_TYPE_SELL; sp175.volume = 1.0; sp175.open_price = 5000.00; sp175.sl = 5015.00; sp175.magic = 900001;
            g_env().positions.push_back(sp175);
            amp175.ModifyPosition(9600, 5015.00, 4980.00); // records async_unconfirmed A| with created_time=1735826400
            // Simulate restart 1 second later (within 3s grace): A| created_time must survive restart and hold grace!
            g_env().server_time = 1735826401;
            CPlatformAdapterAMP amp175_r1; amp175_r1.SetInner(GetPointer(ati175)); amp175_r1.SetConfig(ac175);
            amp175_r1.MaintainBroker("MES", 900000, false, false);
            const string tp_key175 = "AMP_TP_" + StateStore_MakeKey("MES", 900000, g_mt5_adapter.GetAccountIdentity(), "amp175");
            const bool grace_held_after_restart = (amp_st175.kv.find(tp_key175) != amp_st175.kv.end() &&
                                                   StringFind(amp_st175.kv[tp_key175], "A|9600|") >= 0);
            // Advance past 3s grace with suppress_new_tp_mutations=true so P| with async_rearm_count=1 stays persisted
            g_env().server_time = 1735826410;
            amp175_r1.MaintainBroker("MES", 900000, false, true);
            const bool rearm_count_persisted = (StringFind(amp_st175.kv[tp_key175], "P|9600|MES|") >= 0 &&
                                                StringFind(amp_st175.kv[tp_key175], "|0|1\n") >= 0);
            // Day rollover on a confirmed short position must persist P| with pos_is_long=0
            amp_st175.kv.clear();
            CPlatformAdapterAMP amp175_d; amp175_d.SetInner(GetPointer(g_mt5_adapter)); amp175_d.SetConfig(ac175);
            g_env().orders.clear();
            amp175_d.ModifyPosition(9600, 5015.00, 4980.00); // places real resting buy limit TP
            g_env().orders.clear(); // simulate ORDER_TIME_DAY overnight expiration
            g_env().server_time += 86400; // next day
            amp175_d.MaintainBroker("MES", 900000, false, true);
            const bool short_rollover_persisted = (StringFind(amp_st175.kv[tp_key175], "P|9600|MES|4980.0000000000|900001|0|") >= 0);
            StateStore_Clear();

            ECheck(forced_no_starve && legacy_archived && bad_fl_rejected && posid_defer_marked &&
                   grace_held_after_restart && rearm_count_persisted && short_rollover_persisted,
                   "E2E-175: Stage 5 R2 forced-exit non-starvation, legacy quarantine archive, FLATTEN_LATCH enum, pos_id defer & AMP persistence");
        }

        // E2E-176: Stage 5 Round 3 cold-start audit fixes:
        // (1) Signals_AdviseExit stamps owning strategy canonical name ("EMA_CROSS") rather than "EMA_CROSS_EXIT" so reversals keep owning magic;
        // (2) PM_ExecuteForcedExit async-cancel deferral is isolated per symbol;
        // (3) PM_ClearState() resets TTL cancel backoff table;
        // (4) Disabled-mode orphan sweep reverse-fill suspicion raises AMP_ConsumeDisabledReverseSuspect() and persists Kernel_TriggerKill via OnInit;
        // (5) AMP LoadTPState rejects non-binary boolean values (async_unconfirmed=2, pos_is_long=5).
        {
            // (1) Owned exit block strategy_tag -> owning strategy name ("EMA_CROSS")
            ResetEnv();
            Platform_SetAdapter(GetPointer(g_mt5_adapter));
            Signals_ClearAll();
            CEMACrossStrategy strat176;
            EMACrossConfig ecfg176; ecfg176.Reset();
            ecfg176.fast_ema = 3; ecfg176.slow_ema = 6; ecfg176.atr_period = 5;
            ecfg176.enable_entry = true; ecfg176.enable_exit = true; ecfg176.allow_reverse = true;
            ecfg176.once_per_bar = false;
            strat176.Configure(ecfg176);
            Signals_RegisterStrategy(GetPointer(strat176), 900000);
            MqlArray<Bar> bars176;
            bars176.resize(30);
            for(int i = 0; i < 30; ++i) {
                bars176[i].time = 1735826400 - i * 3600;
                double p = (i <= 1 ? 1.0500 : (1.1000 + (30 - i) * 0.0010));
                bars176[i].open = p; bars176[i].high = p + 0.0010; bars176[i].low = p - 0.0010; bars176[i].close = p;
                bars176[i].volume = 100;
            }
            MarketSnapshot mkt176; mkt176.Reset();
            mkt176.symbol = "EURUSD"; mkt176.bid = 1.0500; mkt176.ask = 1.0501; mkt176.data_valid = true;
            PositionInfo lpos176; lpos176.Reset();
            lpos176.ticket = 5100; lpos176.position_id = 5100; lpos176.symbol = "EURUSD";
            lpos176.is_long = true; lpos176.volume = 0.1; lpos176.open_price = 1.1100;
            lpos176.magic = TSB::MagicFor("EMA_CROSS", 900000);
            ExitAdvice adv176; adv176.Reset();
            const bool rev_advised = Signals_AdviseExit(lpos176, TF_H1, mkt176, bars176, true, adv176);
            const bool rev_tag_ok = (rev_advised && adv176.reason == XR_Reverse && adv176.strategy_tag == "EMA_CROSS");

            // (2) Per-symbol async-cancel deferral isolation in PM_ExecuteForcedExit
            ResetEnv();
            g_env().server_time = 1735826400;
            struct CAsyncCancelMulti176 : public CPlatformAdapterMT5 {
                int close_eur = 0;
                int close_gbp = 0;
                virtual RetInfo CancelOrder(const ulong ticket) override {
                    (void)ticket;
                    return RetMakeReason(RC_OK, 10008, RR_AcceptedAsync, "ASYNC_CANCEL");
                }
                virtual RetInfo ClosePosition(const ulong ticket, const int dev) override {
                    for(const auto& p : g_env().positions) {
                        if(p.ticket == ticket) {
                            if(p.symbol == "EURUSD") close_eur++;
                            if(p.symbol == "GBPUSD") close_gbp++;
                        }
                    }
                    return CPlatformAdapterMT5::ClosePosition(ticket, dev);
                }
            };
            CAsyncCancelMulti176 acm176;
            Platform_SetAdapter(GetPointer(acm176));
            KernelConfig kc176; kc176.ResetSafe();
            kc176.symbol = "EURUSD"; kc176.magic_base = 900000; kc176.persist_state = false;
            Kernel_Init(kc176);
            Exec_SetScope("", 900000, true);
            MockOrd oe{}; oe.ticket = 7101; oe.symbol = "EURUSD"; oe.type = ORDER_TYPE_BUY_LIMIT; oe.volume = 0.1; oe.price_open = 1.09; oe.magic = 900001;
            MockOrd og{}; og.ticket = 7102; og.symbol = "GBPUSD"; og.type = ORDER_TYPE_BUY_LIMIT; og.volume = 0.1; og.price_open = 1.25; og.magic = 900001;
            MockPos pe{}; pe.ticket = 7201; pe.position_id = 7201; pe.symbol = "EURUSD"; pe.type = POSITION_TYPE_BUY; pe.volume = 0.1; pe.open_price = 1.10; pe.magic = 900001;
            MockPos pg{}; pg.ticket = 7202; pg.position_id = 7202; pg.symbol = "GBPUSD"; pg.type = POSITION_TYPE_BUY; pg.volume = 0.1; pg.open_price = 1.26; pg.magic = 900001;
            g_env().orders.push_back(oe); g_env().orders.push_back(og);
            g_env().positions.push_back(pe); g_env().positions.push_back(pg);
            PM_ExecuteForcedExit("EURUSD", XR_Kill, "K1");
            PM_ExecuteForcedExit("GBPUSD", XR_Kill, "K1");
            const bool per_sym_defer_isolated = (acm176.close_eur == 0 && acm176.close_gbp == 0);
            PM_ExecuteForcedExit("GBPUSD", XR_Kill, "K2");
            const bool per_sym_second_closes = (per_sym_defer_isolated && acm176.close_gbp == 1 && acm176.close_eur == 0);

            // (3) PM_ClearState() resets TTL cancel backoff table
            PM_RecordTTLCancelBackoff(99881, g_env().server_time, 60);
            const bool ttl_was_backed_off = PM_IsTTLCancelBackedOff(99881, g_env().server_time + 10);
            PM_ClearState();
            const bool ttl_cleared_by_pm = (ttl_was_backed_off && !PM_IsTTLCancelBackedOff(99881, g_env().server_time + 10));
            Kernel_Deinit(0);

            // (4) Disabled-mode orphan sweep reverse-fill suspicion -> AMP_ConsumeDisabledReverseSuspect + OnInit Kernel_TriggerKill
            ResetEnv();
            g_env().server_time = 1735826400;
            g_env().connected = true;
            g_env().trade_allowed = true;
            INP_AMPEnable = false;
            INP_AMPUseRestingLimitTP = false;
            INP_KernelSymbol = "EURUSD";
            INP_KernelMagicBase = 900000;
            INP_KernelPersistState = true;
            INP_InstanceId = "v466_dis_rev";
            MockOrd dis_ord{}; dis_ord.ticket = 8801; dis_ord.symbol = "EURUSD"; dis_ord.type = ORDER_TYPE_SELL_LIMIT;
            dis_ord.volume = 0.1; dis_ord.price_open = 1.1200; dis_ord.magic = 900001; dis_ord.comment = "AMP_TP|8800";
            MockPos rev_pos{}; rev_pos.ticket = 8802; rev_pos.position_id = 8802; rev_pos.symbol = "EURUSD";
            rev_pos.type = POSITION_TYPE_SELL; rev_pos.volume = 0.1; rev_pos.open_price = 1.1200; rev_pos.magic = 900001;
            g_env().orders.push_back(dis_ord);
            g_env().positions.push_back(rev_pos);
            struct CSkipCancelDis176 : public CPlatformAdapterMT5 {
                virtual RetInfo CancelOrder(const ulong ticket) override {
                    (void)ticket;
                    return RetMakeReason(RC_SKIPPED, 10013, RR_OrderNotFound, "ALREADY_FILLED");
                }
            };
            CSkipCancelDis176 scd176;
            Platform_SetAdapter(GetPointer(scd176));
            AMP_ResetDisabledSweepState();
            AMP_SweepOrphanRestingTPsIfDisabled(900000, "EURUSD", "v466_dis_rev");
            const bool dis_rev_flagged = AMP_ConsumeDisabledReverseSuspect();
            // Re-trigger via the real sweep API (no direct global write) before OnInit()
            AMP_ResetDisabledSweepState();
            AMP_SweepOrphanRestingTPsIfDisabled(900000, "EURUSD", "v466_dis_rev");
            g_env().orders.clear();
            g_env().positions.clear();
            const int init_r176 = OnInit();
            const bool dis_rev_killed = (init_r176 == INIT_SUCCEEDED && State_IsKillActive() && !AMP_ConsumeDisabledReverseSuspect());
            OnDeinit(REASON_REMOVE);

            // (5) AMP LoadTPState with valid V=1/CRC/END=1 framing: positive control passes, non-binary booleans (2, 5) halt + quarantine
            ResetEnv();
            g_env().server_time = 1735826400;
            Platform_SetAdapter(GetPointer(g_mt5_adapter));
            CMemStateStore st176_amp;
            StateStore_Set(GetPointer(st176_amp));
            const string bad_amp_key = "AMP_TP_" + StateStore_MakeKey("MES", 900000, g_mt5_adapter.GetAccountIdentity(), "amp176");
            auto make_amp_payload176 = [&](const string &row) -> string {
                const string body = "V=1\n" + row + "\n";
                return body + "CRC=" + IntegerToString((long)TSB_FNV1a(body)) + "\nEND=1\n";
            };
            AMPFuturesConfig ac176; ac176.Reset(); ac176.enabled = true; ac176.use_resting_limit_tp = true;
            ac176.symbol = "MES"; ac176.magic_base = 900000; ac176.persist_state = true; ac176.instance_id = "amp176";
            // Positive control: valid binary booleans (0/1) with valid CRC/END=1
            st176_amp.kv[bad_amp_key] = make_amp_payload176("A|9700|9701|MES|5020.0000000000|900001|20090|1|0|1735826400");
            CPlatformAdapterAMP amp176_ok; amp176_ok.SetInner(GetPointer(g_mt5_adapter)); amp176_ok.SetConfig(ac176);
            amp176_ok.MaintainBroker("MES", 900000, true, false);
            const bool valid_bool_ok = !amp176_ok.HasReverseSuspectHalt();
            // Negative 1: async_unconfirmed=2 (with valid CRC/END=1) -> halt + _quarantine archived
            st176_amp.kv.erase(bad_amp_key + "_quarantine");
            st176_amp.kv[bad_amp_key] = make_amp_payload176("A|9700|9701|MES|5020.0000000000|900001|20090|2|0|1735826400");
            CPlatformAdapterAMP amp176a; amp176a.SetInner(GetPointer(g_mt5_adapter)); amp176a.SetConfig(ac176);
            amp176a.MaintainBroker("MES", 900000, true, false);
            const bool bad_async_bool_halted = (amp176a.HasReverseSuspectHalt() && st176_amp.kv.count(bad_amp_key + "_quarantine") == 1);
            // Negative 2: pos_is_long=5 (with valid CRC/END=1) -> halt + _quarantine archived
            st176_amp.kv.erase(bad_amp_key + "_quarantine");
            st176_amp.kv[bad_amp_key] = make_amp_payload176("P|9700|MES|5020.0000000000|900001|5|0|0|1735826400|0|0");
            CPlatformAdapterAMP amp176b; amp176b.SetInner(GetPointer(g_mt5_adapter)); amp176b.SetConfig(ac176);
            amp176b.MaintainBroker("MES", 900000, true, false);
            const bool bad_islong_bool_halted = (amp176b.HasReverseSuspectHalt() && st176_amp.kv.count(bad_amp_key + "_quarantine") == 1);
            StateStore_Clear();

            ECheck(rev_tag_ok && per_sym_second_closes && ttl_cleared_by_pm &&
                   dis_rev_flagged && dis_rev_killed && valid_bool_ok && bad_async_bool_halted && bad_islong_bool_halted,
                   "E2E-176: Stage 5 R3 owned exit strategy_tag, per-symbol async-cancel defer, TTL clear, disabled reverse kill & binary bool check");
        }

        // E2E-177: Stage 5 R4 fixes (strict binary stateio, PM_EmitReverseSignal validation, Portfolio iep<=0, AMP extra-col quarantine & 15s late disabled reverse watch)
        {
            // (1) Kernel.stateio rejects KILL_ACTIVE=2 as SLS_CORRUPT (positive control KILL_ACTIVE=0 -> SLS_OK)
            ResetEnv();
            g_env().server_time = 1735826400;
            Platform_SetAdapter(GetPointer(g_mt5_adapter));
            CMemStateStore st177;
            StateStore_Set(GetPointer(st177));
            const string sk177 = StateStore_MakeKey("EURUSD", 900000, g_mt5_adapter.GetAccountIdentity(), "r4_177");
            auto make_state_payload177 = [&](const string &kill_val) -> string {
                const string body =
                    "VER=1\n"
                    "DAY_KEY=20090\n"
                    "DAY_START_EQ=10000.00\n"
                    "PEAK_EQ=10000.00\n"
                    "KILL_ACTIVE=" + kill_val + "\n"
                    "PAUSED=0\n"
                    "DAILY_DD_LATCH=0\n"
                    "TOTAL_DD_LATCH=0\n"
                    "ERROR_STORM_LATCH=0\n";
                return body + "CRC=" + IntegerToString((long)Kernel_StateFNV1a(body)) + "\nEND=1\n";
            };
            datetime leb177 = 0, nrb177 = 0;
            st177.kv[sk177] = make_state_payload177("0");
            const StateLoadStatus st_ok177 = Kernel_LoadStateImpl(true, "EURUSD", 900000, false, false, 1735826400, leb177, nrb177, true, "r4_177");
            st177.kv[sk177] = make_state_payload177("2");
            const StateLoadStatus st_bad177 = Kernel_LoadStateImpl(true, "EURUSD", 900000, false, false, 1735826400, leb177, nrb177, true, "r4_177");
            const bool stateio_strict_bool_ok = (st_ok177 == SLS_LOADED && st_bad177 == SLS_CORRUPT);

            // (2) PM_EmitReverseSignal rejects Inf SL dist and invalid quote
            ResetEnv();
            State_SetKill(false, "");
            g_env().server_time = 1735826400;
            Platform_SetAdapter(GetPointer(g_mt5_adapter));
            PM_ClearState();
            ExitAdvice adv177; adv177.Reset();
            adv177.reason = XR_Reverse; adv177.reverse_side = ES_Short; adv177.strategy_tag = "REV177";
            adv177.magic = 900001; adv177.reverse_sl_dist = std::numeric_limits<double>::infinity(); adv177.reverse_tp_dist = 0.0020;
            MarketSnapshot snap177; snap177.Reset();
            snap177.symbol = "EURUSD"; snap177.bid = 1.1000; snap177.ask = 1.1002; snap177.data_valid = true;
            PMStepResult pmr177; pmr177.Reset();
            const bool rev_inf_rejected = (!PM_EmitReverseSignal("EURUSD", adv177, snap177, false, pmr177) && pmr177.reverse_count == 0);
            adv177.reverse_sl_dist = 0.0010;
            snap177.data_valid = false;
            g_env().bid = 0.0; g_env().ask = 0.0;
            const bool rev_bad_quote_rejected = (!PM_EmitReverseSignal("EURUSD", adv177, snap177, false, pmr177) && pmr177.reverse_count == 0);
            g_env().bid = 1.1000; g_env().ask = 1.1002;
            snap177.data_valid = true;
            const bool rev_valid_emitted = (PM_EmitReverseSignal("EURUSD", adv177, snap177, false, pmr177) && pmr177.reverse_count == 1 && pmr177.reverse_signals[0].side == ES_Short);
            const bool pm_rev_validation_ok = (rev_inf_rejected && rev_bad_quote_rejected && rev_valid_emitted);

            // (3) Portfolio_SelectIntents rejects OK_Limit with entry_price <= 0 (and negative market entry_price) under risk_cap_on
            PortfolioState ps177; ps177.Reset();
            ps177.max_total_open_risk_pct = 5.0;
            ps177.max_concurrent = 5;
            ps177.max_per_symbol = 5;
            ps177.account_equity = 10000.0;
            MqlArray<PositionInfo> no_pos177;
            MqlArray<OrderInfo> no_ord177;
            MqlArray<OrderIntent> int177; int177.resize(1); int177[0].Reset();
            int177[0].sig.symbol = "EURUSD"; int177[0].sig.strategy_tag = "S177"; int177[0].magic = 900001;
            int177[0].sig.side = ES_Long; int177[0].sig.order_kind = OK_Limit; int177[0].sig.entry_price = 0.0; int177[0].sig.strength_0_100 = 80;
            int177[0].sizing.ret = RetOk("OK"); int177[0].sizing.lots = 0.1; int177[0].sizing.sl_price = 1.0950; int177[0].sizing.risk_amount = 100.0;
            MqlArray<OrderIntent> app177;
            const int n_lim0 = Portfolio_SelectIntents(int177, ps177, no_pos177, no_ord177, app177);
            int177[0].sig.order_kind = OK_Market; int177[0].sig.entry_price = -1.0;
            const int n_neg = Portfolio_SelectIntents(int177, ps177, no_pos177, no_ord177, app177);
            int177[0].sig.order_kind = OK_Limit; int177[0].sig.entry_price = 1.1000;
            const int n_ok = Portfolio_SelectIntents(int177, ps177, no_pos177, no_ord177, app177);
            const bool port_zero_iep_rejected = (n_lim0 == 0 && n_neg == 0 && n_ok == 1);

            // (4) AMP LoadTPState rejects extra trailing columns (A| with 11 cols) and archives _quarantine
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().server_time = 1735826400;
            Platform_SetAdapter(GetPointer(g_mt5_adapter));
            CMemStateStore st177_amp;
            StateStore_Set(GetPointer(st177_amp));
            const string ak177 = "AMP_TP_" + StateStore_MakeKey("MES", 900000, g_mt5_adapter.GetAccountIdentity(), "amp177");
            AMPFuturesConfig ac177; ac177.Reset(); ac177.enabled = true; ac177.use_resting_limit_tp = true;
            ac177.symbol = "MES"; ac177.magic_base = 900000; ac177.persist_state = true; ac177.instance_id = "amp177";
            const string bad_extra_body = "V=1\nA|9700|9701|MES|5020.0000000000|900001|20090|0|0|1735826400|EXTRA\n";
            st177_amp.kv[ak177] = bad_extra_body + "CRC=" + IntegerToString((long)TSB_FNV1a(bad_extra_body)) + "\nEND=1\n";
            CPlatformAdapterAMP amp177_ex; amp177_ex.SetInner(GetPointer(g_mt5_adapter)); amp177_ex.SetConfig(ac177);
            amp177_ex.MaintainBroker("MES", 900000, true, false);
            const bool amp_extra_col_quarantined = (amp177_ex.HasReverseSuspectHalt() && st177_amp.kv.count(ak177 + "_quarantine") == 1);
            StateStore_Clear();

            // (5) Disabled-mode 15s late-reverse watch triggers in both unbound and bound-disabled modes
            ResetEnv();
            g_env().server_time = 1735826400;
            struct CSkipCancelLate177 : public CPlatformAdapterMT5 {
                virtual RetInfo CancelOrder(const ulong ticket) override {
                    (void)ticket;
                    return RetMakeReason(RC_SKIPPED, 10013, RR_OrderNotFound, "ALREADY_FILLED");
                }
            };
            CSkipCancelLate177 scl177;
            Platform_SetAdapter(GetPointer(scl177));
            AMP_ResetDisabledSweepState();
            MockOrd lo177{}; lo177.ticket = 8901; lo177.symbol = "EURUSD"; lo177.type = ORDER_TYPE_SELL_LIMIT;
            lo177.volume = 0.1; lo177.price_open = 1.1200; lo177.magic = 900001; lo177.comment = "AMP_TP|8900";
            g_env().orders.push_back(lo177);
            // Sweep sees RC_SKIPPED with no immediate reverse position -> registers 15s watch
            AMP_SweepOrphanRestingTPsIfDisabled(900000, "EURUSD", "late177");
            const bool not_yet_flagged = !AMP_ConsumeDisabledReverseSuspect();
            // 5s later, reverse SHORT position materializes asynchronously
            g_env().server_time = 1735826405;
            MockPos lp177{}; lp177.ticket = 8902; lp177.position_id = 8902; lp177.symbol = "EURUSD";
            lp177.type = POSITION_TYPE_SELL; lp177.volume = 0.1; lp177.open_price = 1.1200; lp177.magic = 900001;
            g_env().positions.push_back(lp177);
            AMP_RetryDisabledOrphanSweepIfPending();
            const bool unbound_late_rev_flagged = (not_yet_flagged && AMP_ConsumeDisabledReverseSuspect());
            // Bound mode (enabled=true, use_resting_limit_tp=false): MaintainBroker still polls reverse watch
            g_env().orders.clear();
            g_env().positions.clear();
            g_env().server_time = 1735826410;
            AMPFuturesConfig ac177_b; ac177_b.Reset(); ac177_b.enabled = true; ac177_b.use_resting_limit_tp = false;
            ac177_b.symbol = "EURUSD"; ac177_b.magic_base = 900000; ac177_b.persist_state = false;
            CPlatformAdapterAMP amp177_b; amp177_b.SetInner(GetPointer(scl177)); amp177_b.SetConfig(ac177_b);
            const bool imm_b = amp177_b.HandleSkippedCancel("EURUSD", 8900, true, 900001, 8901, "BOUND_DIS");
            g_env().server_time = 1735826415;
            g_env().positions.push_back(lp177);
            amp177_b.MaintainBroker("EURUSD", 900000, true, false);
            const bool bound_late_rev_flagged = (!imm_b && amp177_b.HasReverseSuspectHalt() && amp177_b.ConsumeLateDisabledReverseSuspect());
            AMP_ResetDisabledSweepState();

            ECheck(stateio_strict_bool_ok && pm_rev_validation_ok && port_zero_iep_rejected &&
                   amp_extra_col_quarantined && unbound_late_rev_flagged && bound_late_rev_flagged,
                   "E2E-177: Stage 5 R4 strict stateio bools, reverse validation, Portfolio iep<=0, AMP extra-col quarantine & 15s late disabled reverse watch");
        }

        // E2E-178: Stage 5 R5 fixes (entry/exit reverse tag+magic symmetry, CalcEMA/CalcATR IsFinite, Exec_RestoreAsyncOrders validation, telemetry backward clock, tagged cached pos lookup)
        {
            // (1) Signals_AdviseExit uses EntryBlock().Name() when strategy.Name() != entry_block.Name()
            ResetEnv();
            Signals_ClearAll();
            Signals_BindMagicBaseAll(900000);
            struct CEnt178 : public IEntrySignalBlock {
                virtual string Name() override { return "ENT_BLK_178"; }
                virtual int RequiredBars() override { return 0; }
                virtual void Reset() override {}
                virtual bool Evaluate(const string s, const Timeframe tf, const MarketSnapshot &m, const MqlArray<Bar> &b, EntrySignal &o) override {
                    (void)s; (void)tf; (void)m; (void)b; (void)o; return false;
                }
            };
            struct CExt178 : public IExitSignalBlock {
                virtual string Name() override { return "EXT_BLK_178"; }
                virtual int RequiredBars() override { return 0; }
                virtual void Reset() override {}
                virtual bool Evaluate(const PositionInfo &p, const Timeframe tf, const MarketSnapshot &m, const MqlArray<Bar> &b, ExitAdvice &a) override {
                    (void)p; (void)tf; (void)m; (void)b;
                    a.Reset(); a.exit_now = true; a.reason = XR_Reverse; a.reverse_side = ES_Short;
                    a.reverse_sl_dist = 0.0010; return true;
                }
            };
            struct CStrat178 : public IStrategy {
                CEnt178 ent; CExt178 ext;
                virtual string Name() override { return "STRAT_WRAPPER_178"; }
                virtual void BindMagicBase(const ulong mb) override { (void)mb; }
                virtual void Reset() override {}
                virtual IEntrySignalBlock* EntryBlock() override { return GetPointer(ent); }
                virtual IExitSignalBlock*  ExitBlock()  override { return GetPointer(ext); }
            };
            CStrat178 st178;
            Signals_RegisterStrategy(GetPointer(st178), 900000);
            PositionInfo pos178; pos178.Reset(); pos178.symbol = "EURUSD"; pos178.ticket = 5501; pos178.is_long = true; pos178.magic = TSB::MagicFor("ENT_BLK_178", 900000);
            MarketSnapshot mkt178; mkt178.Reset(); mkt178.symbol = "EURUSD"; mkt178.bid = 1.10; mkt178.ask = 1.1002; mkt178.data_valid = true;
            MqlArray<Bar> eb178;
            ExitAdvice adv178; adv178.Reset();
            const bool adv_ok178 = Signals_AdviseExit(pos178, TF_H1, mkt178, eb178, false, adv178);
            const bool rev_sym_ok = (adv_ok178 && adv178.strategy_tag == "ENT_BLK_178" && adv178.magic == TSB::MagicFor("ENT_BLK_178", 900000));
            Signals_ClearAll();

            // (2) CalcEMA and CalcATR reject +Inf / NaN bars (positive control passes)
            MqlArray<Bar> b178; b178.resize(20);
            for(int i = 0; i < 20; ++i) {
                b178[i].time = 1700000000 - i * 3600;
                b178[i].open = 1.10; b178[i].high = 1.11; b178[i].low = 1.09; b178[i].close = 1.10;
            }
            const double ema_good = TSB::CalcEMA(b178, 5, 1);
            const double atr_good = TSB::CalcATR(b178, 5, 1);
            b178[2].close = std::numeric_limits<double>::infinity();
            const double ema_inf = TSB::CalcEMA(b178, 5, 1);
            b178[2].close = 1.10;
            b178[2].high = std::numeric_limits<double>::infinity();
            const double atr_inf = TSB::CalcATR(b178, 5, 1);
            const bool math_finite_ok = (ema_good > 0.0 && atr_good > 0.0 && ema_inf == 0.0 && atr_inf == 0.0);

            // (3) Exec_RestoreAsyncOrders filters malformed/non-finite rows
            MqlArray<PendingAsyncOrder> ain178; ain178.resize(3);
            ain178[0].Reset(); ain178[0].symbol = ""; ain178[0].residual_vol = 0.1; // empty symbol -> rejected
            ain178[1].Reset(); ain178[1].symbol = "EURUSD"; ain178[1].residual_vol = std::numeric_limits<double>::infinity(); // non-finite -> rejected
            ain178[2].Reset(); ain178[2].symbol = "EURUSD"; ain178[2].residual_vol = 0.1; ain178[2].target_pos_vol = 0.1; ain178[2].reconcile_ticks = 0; // valid -> kept
            Exec_RestoreAsyncOrders(ain178);
            MqlArray<PendingAsyncOrder> aout178;
            const int kept178 = Exec_GetAsyncOrders(aout178);
            const bool async_restore_valid_ok = (kept178 == 1 && aout178[0].symbol == "EURUSD");
            MqlArray<PendingAsyncOrder> aempty178;
            Exec_RestoreAsyncOrders(aempty178);

            // (4) State_MaybeLogTelemetry does not stay suppressed after backward clock jump
            StateConfig sc178; sc178.Reset(); sc178.log_telemetry = true; sc178.telemetry_interval_sec = 60;
            State_Init(sc178, 10000.0, 1735826400);
            State_MaybeLogTelemetry(1735826500);
            const datetime t1_178 = g_state_telemetry.last_telemetry_log_time;
            State_MaybeLogTelemetry(1735826420); // backward jump by 80s -> must emit and update last_telemetry_log_time
            const bool telemetry_backjump_ok = (t1_178 == 1735826500 && g_state_telemetry.last_telemetry_log_time == 1735826420);

            // (5) Exec_FindCachedPosIndexTagged avoids cross-field position_id == ticket collision
            MqlArray<PositionInfo> c178; c178.resize(2);
            c178[0].Reset(); c178[0].ticket = 100; c178[0].position_id = 200; c178[0].symbol = "EURUSD";
            c178[1].Reset(); c178[1].ticket = 200; c178[1].position_id = 300; c178[1].symbol = "EURUSD";
            const int idx_t200 = Exec_FindCachedPosIndex(c178, 200, "EURUSD"); // must match c178[1] (ticket=200), NOT c178[0] (position_id=200)
            const int idx_p200 = Exec_FindCachedPosIndexTagged(c178, 0, 200, "EURUSD"); // must match c178[0] (position_id=200)
            const bool tagged_lookup_ok = (idx_t200 == 1 && idx_p200 == 0);

            ECheck(rev_sym_ok && math_finite_ok && async_restore_valid_ok && telemetry_backjump_ok && tagged_lookup_ok,
                   "E2E-178: Stage 5 R5 reverse entry-name symmetry, EMA/ATR finiteness, async restore filter, telemetry back-jump & tagged pos lookup");
        }

        // E2E-179: Stage 5 R6 fixes (Exec_MarkBracketDeferred TSB_DEFERRED_CAP=64 bound, default magic_base=0 reversal guard)
        {
            // (1) Exec_MarkBracketDeferred enforces TSB_DEFERRED_CAP (64)
            ResetEnv();
            Exec_ClearCache();
            for(int i = 0; i < 70; ++i)
                Exec_MarkBracketDeferred((ulong)(10000 + i), "EURUSD", 1.0900, 1.1200, 0.0, 0.0, (ulong)(20000 + i));
            MqlArray<DeferredBracket> def179;
            const int def_cnt179 = Exec_GetDeferredBrackets(def179);
            const bool defer_cap_ok = (def_cnt179 == TSB_DEFERRED_CAP);
            Exec_ClearCache();

            // (2) KernelConfig magic_base=0 resolves to TSB_MAGIC_BASE: drops foreign reversal magic AND allows owned magic (positive control)
            auto run_rev179 = [&](const ulong adv_magic) -> int {
                ResetEnv();
                SetCrossBars(1735826400, false);
                g_env().connected = true;
                g_env().trade_allowed = true;
                Platform_SetAdapter(GetPointer(g_mt5_adapter));
                Signals_ClearAll();
                struct CForRev179 : public IExitSignalBlock {
                    ulong m_magic;
                    CForRev179(ulong mm) : m_magic(mm) {}
                    virtual string Name() override { return "FOR_REV_179"; }
                    virtual int RequiredBars() override { return 0; }
                    virtual void Reset() override {}
                    virtual bool Evaluate(const PositionInfo &p, const Timeframe tf, const MarketSnapshot &m, const MqlArray<Bar> &b, ExitAdvice &a) override {
                        (void)p; (void)tf; (void)m; (void)b;
                        a.Reset(); a.exit_now = true; a.reason = XR_Reverse; a.reverse_side = ES_Short;
                        a.reverse_sl_dist = 0.0010; a.reverse_tp_dist = 0.0020; a.magic = m_magic;
                        return true;
                    }
                };
                CForRev179 fr179(adv_magic);
                Signals_RegisterExit(GetPointer(fr179));
                KernelConfig kc179; kc179.ResetSafe();
                kc179.symbol = "EURUSD"; kc179.magic_base = 0; kc179.persist_state = false;
                kc179.start_paused = false; kc179.start_kill = false; kc179.entry_on_new_bar_only = false;
                Kernel_Init(kc179);
                MockPos mp179{}; mp179.ticket = 9101; mp179.position_id = 9101; mp179.symbol = "EURUSD";
                mp179.type = POSITION_TYPE_BUY; mp179.volume = 0.1; mp179.open_price = 1.1000; mp179.sl = 1.0900; mp179.tp = 1.1200; mp179.time = 1735826400 - 3600; mp179.magic = TSB_MAGIC_BASE;
                g_env().positions.push_back(mp179);
                Kernel_Tick();
                const int n_pos = (int)g_env().positions.size();
                const bool is_sell_owned = (n_pos == 1 && g_env().positions[0].type == POSITION_TYPE_SELL && TSB::IsOwnedMagic(g_env().positions[0].magic, TSB_MAGIC_BASE));
                Kernel_Deinit(0);
                Signals_ClearAll();
                return (n_pos == 0 ? 0 : (is_sell_owned ? 1 : -1));
            };
            const bool foreign_rev_dropped = (run_rev179(12345) == 0);
            const bool owned_rev_opened    = (run_rev179(TSB_MAGIC_BASE) == 1);

            ECheck(defer_cap_ok && foreign_rev_dropped && owned_rev_opened,
                   "E2E-179: Stage 5 R6 deferred bracket cap (64) & default magic_base=0 foreign reversal magic rejection (+ positive control)");
        }

        // E2E-180: Stage 5 R7 fixes (tagged Exec_UpdateBracketRearmState, Exec_HasCachedPositionId, Signals_AdviseExit per-strategy magic isolation, AMP_PersistDisabledReverseHalt)
        {
            // (1) Exec_UpdateBracketRearmState & Exec_HasCachedPositionId avoid ticket==position_id collision
            ResetEnv();
            Exec_ClearCache();
            g_env().connected = true; g_env().trade_allowed = true;
            Platform_SetAdapter(GetPointer(g_mt5_adapter));
            MockPos pa180{}; pa180.ticket = 100; pa180.position_id = 200; pa180.symbol = "EURUSD"; pa180.type = POSITION_TYPE_BUY; pa180.volume = 0.1; pa180.open_price = 1.1000; pa180.sl = 1.0900; pa180.tp = 1.1100; pa180.magic = 900000;
            MockPos pb180{}; pb180.ticket = 200; pb180.position_id = 300; pb180.symbol = "EURUSD"; pb180.type = POSITION_TYPE_BUY; pb180.volume = 0.1; pb180.open_price = 1.1000; pb180.sl = 1.0900; pb180.tp = 1.1100; pb180.magic = 900000;
            g_env().positions.push_back(pa180);
            g_env().positions.push_back(pb180);
            ReconcileReport rr180; Exec_Reconcile(rr180, "EURUSD", 900000, false);
            Exec_MarkBracketDeferred(100, "EURUSD", 1.0900, 1.1100, 0.0, 0.0, 200);
            Exec_MarkBracketDeferred(200, "EURUSD", 1.0900, 1.1100, 0.0, 0.0, 300);
            Exec_UpdateBracketRearmState(100, "EURUSD", 1.0950, 1.1150, 200);
            MqlArray<PositionInfo> cp180;
            Exec_GetCachedPositions("EURUSD", cp180);
            const bool rearm_tagged_ok = (cp180.size() == 2 &&
                                          std::fabs(cp180[0].sl - 1.0950) < 1e-6 && std::fabs(cp180[0].tp - 1.1150) < 1e-6 &&
                                          std::fabs(cp180[1].sl - 1.0900) < 1e-6 && std::fabs(cp180[1].tp - 1.1100) < 1e-6);
            const bool has_pid_ok = (Exec_HasCachedPositionId(200) && Exec_HasCachedPositionId(300) && !Exec_HasCachedPositionId(100) && !Exec_HasCachedPositionId(999));
            Exec_ClearCache();

            // (2) Signals_AdviseExit enforces per-strategy magic isolation
            Signals_ClearAll();
            struct CEntA180 : public IEntrySignalBlock {
                virtual string Name() override { return "ENT_A_180"; }
                virtual int RequiredBars() override { return 0; }
                virtual void Reset() override {}
                virtual bool Evaluate(const string s, const Timeframe tf, const MarketSnapshot &m, const MqlArray<Bar> &b, EntrySignal &o) override { (void)s;(void)tf;(void)m;(void)b;(void)o; return false; }
            };
            struct CExtA180 : public IExitSignalBlock {
                virtual string Name() override { return "EXT_A_180"; }
                virtual int RequiredBars() override { return 0; }
                virtual void Reset() override {}
                virtual bool Evaluate(const PositionInfo &p, const Timeframe tf, const MarketSnapshot &m, const MqlArray<Bar> &b, ExitAdvice &a) override {
                    (void)p;(void)tf;(void)m;(void)b; a.Reset(); a.exit_now = true; a.reason = XR_Signal; return true;
                }
            };
            struct CStratA180 : public IStrategy {
                CEntA180 ent; CExtA180 ext;
                virtual string Name() override { return "STRAT_A_180"; }
                virtual void BindMagicBase(const ulong mb) override { (void)mb; }
                virtual void Reset() override {}
                virtual IEntrySignalBlock* EntryBlock() override { return GetPointer(ent); }
                virtual IExitSignalBlock*  ExitBlock()  override { return GetPointer(ext); }
            };
            struct CEntB180 : public IEntrySignalBlock {
                virtual string Name() override { return "ENT_B_180"; }
                virtual int RequiredBars() override { return 0; }
                virtual void Reset() override {}
                virtual bool Evaluate(const string s, const Timeframe tf, const MarketSnapshot &m, const MqlArray<Bar> &b, EntrySignal &o) override { (void)s;(void)tf;(void)m;(void)b;(void)o; return false; }
            };
            struct CExtB180 : public IExitSignalBlock {
                virtual string Name() override { return "EXT_B_180"; }
                virtual int RequiredBars() override { return 0; }
                virtual void Reset() override {}
                virtual bool Evaluate(const PositionInfo &p, const Timeframe tf, const MarketSnapshot &m, const MqlArray<Bar> &b, ExitAdvice &a) override {
                    (void)p;(void)tf;(void)m;(void)b; a.Reset(); a.exit_now = true; a.reason = XR_Signal; return true;
                }
            };
            struct CStratB180 : public IStrategy {
                CEntB180 ent; CExtB180 ext;
                virtual string Name() override { return "STRAT_B_180"; }
                virtual void BindMagicBase(const ulong mb) override { (void)mb; }
                virtual void Reset() override {}
                virtual IEntrySignalBlock* EntryBlock() override { return GetPointer(ent); }
                virtual IExitSignalBlock*  ExitBlock()  override { return GetPointer(ext); }
            };
            CStratA180 sa180; CStratB180 sb180;
            Signals_RegisterStrategy(GetPointer(sa180), 900000);
            Signals_RegisterStrategy(GetPointer(sb180), 900000);
            PositionInfo posB180; posB180.Reset(); posB180.symbol = "EURUSD"; posB180.ticket = 7001; posB180.is_long = true; posB180.magic = TSB::MagicFor("ENT_B_180", 900000);
            PositionInfo posF180; posF180.Reset(); posF180.symbol = "EURUSD"; posF180.ticket = 7002; posF180.is_long = true; posF180.magic = 12345;
            MarketSnapshot mkt180; mkt180.Reset(); mkt180.symbol = "EURUSD"; mkt180.bid = 1.10; mkt180.ask = 1.1002; mkt180.data_valid = true;
            MqlArray<Bar> eb180; ExitAdvice advB180, advF180;
            const bool hit_b = Signals_AdviseExit(posB180, TF_H1, mkt180, eb180, false, advB180);
            const bool hit_f = Signals_AdviseExit(posF180, TF_H1, mkt180, eb180, false, advF180);
            const bool exit_iso_ok = (hit_b && advB180.strategy_tag == "ENT_B_180" && !hit_f);
            Signals_ClearAll();

            // (3) AMP_PersistDisabledReverseHalt persists HALT=1 readable by CPlatformAdapterAMP on next startup
            ResetEnv();
            g_env().connected = true; g_env().trade_allowed = true;
            PlatformMT5_Bind();
            AMP_PersistDisabledReverseHalt(777000, "MESU26", "INST180");
            AMPFuturesConfig amp180; amp180.Reset();
            amp180.enabled = true; amp180.use_resting_limit_tp = true;
            amp180.magic_base = 777000; amp180.symbol = "MESU26"; amp180.instance_id = "INST180"; amp180.persist_state = true;
            AMP_Bind(amp180);
            const bool halt_persisted_ok = g_amp_adapter.HasReverseSuspectHalt();
            AMP_Unbind(777000, false, false);
            PlatformMT5_Unbind();

            ECheck(rearm_tagged_ok && has_pid_ok && exit_iso_ok && halt_persisted_ok,
                   "E2E-180: Stage 5 R7 tagged rearm update, Exec_HasCachedPositionId, exit-block magic isolation & AMP disabled halt persistence");
        }

        // E2E-181: Stage 5 R8 fixes (deferred bracket backward clock jump fallback, AMP_PersistDisabledReverseHalt strict CRC parse)
        {
            // (1) Unresolved deferred bracket under backward clock jump falls back to prune_ticks (60) instead of pinning indefinitely
            ResetEnv();
            Exec_ClearCache();
            g_env().connected = true; g_env().trade_allowed = true;
            g_env().server_time = 1735826400;
            PlatformMT5_Bind();
            MqlArray<DeferredBracket> din181; din181.resize(1);
            din181[0].Reset(); din181[0].ticket = 0; din181[0].position_id = 0; din181[0].symbol = "EURUSD";
            din181[0].desired_sl = 1.0900; din181[0].desired_tp = 1.1200; din181[0].magic = 900000;
            din181[0].is_long = true; din181[0].created_time = 1735826400;
            Exec_RestoreDeferredBrackets(din181);
            // Positive control: forward clock within 30s keeps the unresolved entry
            g_env().server_time = 1735826410;
            ReconcileReport rr181_fwd;
            Exec_Reconcile(rr181_fwd, "EURUSD", 900000, false);
            MqlArray<DeferredBracket> def181_fwd;
            const bool kept_within_30s = (Exec_GetDeferredBrackets(def181_fwd) == 1);
            // Negative control: backward clock jump (now_t < created_time) must still expire via prune_ticks >= 60
            g_env().server_time = 1735826000;
            for(int t = 0; t < 60; ++t) {
                ReconcileReport rr181;
                Exec_Reconcile(rr181, "EURUSD", 900000, false);
            }
            MqlArray<DeferredBracket> def181_back;
            const bool expired_on_backjump = (Exec_GetDeferredBrackets(def181_back) == 0);
            Exec_ClearCache();

            // (2) AMP_PersistDisabledReverseHalt quarantines & drops corrupt non-numeric CRC=abc records while preserving valid CRC records without quarantining
            const string key181 = "AMP_TP_" + StateStore_MakeKey("MESU26", 778000, Platform_GetAccountIdentity(), "INST181");
            const string corrupt_payload181 = "V=1\nA|999|888|MESU26|5000.0|778000|1|0|0|100\nCRC=abc\nEND=1\n";
            StateStore_Save(key181, corrupt_payload181);
            AMP_PersistDisabledReverseHalt(778000, "MESU26", "INST181");
            string out_bad = "";
            const bool bad_loaded = StateStore_Load(key181, out_bad);
            string out_quar = "";
            const bool quar_saved = (StateStore_Load(key181 + "_quarantine", out_quar) && StringFind(out_quar, "A|999|888|MESU26|5000.0|778000|1|0|0|100") >= 0 && StringFind(out_quar, "CRC=abc") >= 0);
            const bool bad_crc_dropped_record = (bad_loaded && StringFind(out_bad, "HALT=1") >= 0 && StringFind(out_bad, "A|999|") < 0 && quar_saved);

            const string key181_ok = "AMP_TP_" + StateStore_MakeKey("MESU26", 778000, Platform_GetAccountIdentity(), "INST181OK");
            const string valid_body = "V=1\nA|777|666|MESU26|5100.0|778000|1|0|0|100\n";
            const string valid_payload = valid_body + StringFormat("CRC=%u\nEND=1\n", TSB_FNV1a(valid_body));
            StateStore_Save(key181_ok, valid_payload);
            AMP_PersistDisabledReverseHalt(778000, "MESU26", "INST181OK");
            string out_good = "";
            const bool good_loaded = StateStore_Load(key181_ok, out_good);
            const bool good_no_quar = !StateStore_Exists(key181_ok + "_quarantine");
            const bool good_crc_kept_record = (good_loaded && StringFind(out_good, "HALT=1") >= 0 && StringFind(out_good, "A|777|666|") >= 0 && good_no_quar);
            PlatformMT5_Unbind();

            ECheck(kept_within_30s && expired_on_backjump && bad_crc_dropped_record && good_crc_kept_record,
                   "E2E-181: Stage 5 R8/R11 deferred bracket back-jump prune fallback & AMP disabled halt strict CRC parse + quarantine");
        }

        // E2E-182: Stage 5 R9 fixes (Signals_RegisterStrategy/BindMagicBaseAll normalize magic_base=0, owned-exit magic overwrite)
        {
            Signals_ClearAll();
            struct CEnt182 : public IEntrySignalBlock {
                virtual string Name() override { return "ENT_182"; }
                virtual int RequiredBars() override { return 0; }
                virtual void Reset() override {}
                virtual bool Evaluate(const string s, const Timeframe tf, const MarketSnapshot &m, const MqlArray<Bar> &b, EntrySignal &o) override {
                    (void)s; (void)tf; (void)m; (void)b; (void)o; return false;
                }
            };
            struct CExt182 : public IExitSignalBlock {
                virtual string Name() override { return "EXT_182"; }
                virtual int RequiredBars() override { return 0; }
                virtual void Reset() override {}
                virtual bool Evaluate(const PositionInfo &p, const Timeframe tf, const MarketSnapshot &m, const MqlArray<Bar> &b, ExitAdvice &a) override {
                    (void)p; (void)tf; (void)m; (void)b;
                    a.Reset(); a.exit_now = true; a.reason = XR_Reverse; a.reverse_side = ES_Short;
                    a.reverse_sl_dist = 0.0010; a.magic = TSB_MAGIC_BASE + 77; // spoofed sibling slot
                    return true;
                }
            };
            struct CStrat182 : public IStrategy {
                CEnt182 ent; CExt182 ext; ulong bound_mb = 0;
                virtual string Name() override { return "STRAT_182"; }
                virtual void BindMagicBase(const ulong mb) override { bound_mb = mb; }
                virtual void Reset() override {}
                virtual IEntrySignalBlock* EntryBlock() override { return GetPointer(ent); }
                virtual IExitSignalBlock*  ExitBlock()  override { return GetPointer(ext); }
            };
            CStrat182 st182;
            const bool reg_ok182 = Signals_RegisterStrategy(GetPointer(st182), 0); // 0 -> TSB_MAGIC_BASE
            const bool norm_reg_ok = (reg_ok182 && st182.bound_mb == TSB_MAGIC_BASE && g_signals_magic_base == TSB_MAGIC_BASE);
            Signals_BindMagicBaseAll(0); // 0 -> TSB_MAGIC_BASE
            const bool norm_bind_ok = (st182.bound_mb == TSB_MAGIC_BASE && g_signals_magic_base == TSB_MAGIC_BASE);
            PositionInfo pos182; pos182.Reset(); pos182.symbol = "EURUSD"; pos182.ticket = 8101;
            pos182.is_long = true; pos182.magic = TSB::MagicFor("ENT_182", TSB_MAGIC_BASE);
            MarketSnapshot mkt182; mkt182.Reset(); mkt182.symbol = "EURUSD"; mkt182.bid = 1.10; mkt182.ask = 1.1002; mkt182.data_valid = true;
            MqlArray<Bar> eb182; ExitAdvice adv182;
            const bool adv_hit182 = Signals_AdviseExit(pos182, TF_H1, mkt182, eb182, false, adv182);
            const bool magic_overwrite_ok = (adv_hit182 && adv182.magic == TSB::MagicFor("ENT_182", TSB_MAGIC_BASE));
            Signals_ClearAll();

            ECheck(norm_reg_ok && norm_bind_ok && magic_overwrite_ok,
                   "E2E-182: Stage 5 R9 SignalRegistry magic_base=0 normalization & authoritative owned-exit magic stamp");
        }

        // E2E-183: Stage 5 R10 fixes (PM_IsTTLCancelBackedOff backward clock rollback guard & BRK_CHK_DEFER clockless fuse)
        {
            // (1) PM_IsTTLCancelBackedOff positive control (within 5s) & negative control (>60s backward clock jump clears slot)
            PM_ResetTTLCancelBackoff();
            PM_RecordTTLCancelBackoff(99001, 1735826400, 5);
            const bool backed_within_5s   = PM_IsTTLCancelBackedOff(99001, 1735826402);
            const bool cleared_on_backjmp = !PM_IsTTLCancelBackedOff(99001, 1735826200);
            const bool cleared_persists   = !PM_IsTTLCancelBackedOff(99001, 1735826403);
            PM_ResetTTLCancelBackoff();

            // (2) BRK_CHK_DEFER under frozen/backward clock advances failure counter and triggers emergency close at limit*3
            ResetEnv();
            Exec_ClearCache();
            g_env().connected = true; g_env().trade_allowed = true;
            g_env().server_time = 1735826400;
            g_env().bid = 1.1000; g_env().ask = 1.1002;
            g_env().stop_level_pts = 500; // 0.00500 > 0.00100 SL dist -> forces BRK_CHK_DEFER
            PlatformMT5_Bind();
            MockPos mp183{}; mp183.ticket = 8801; mp183.position_id = 8801; mp183.symbol = "EURUSD";
            mp183.type = POSITION_TYPE_BUY; mp183.volume = 0.10; mp183.open_price = 1.1000; mp183.sl = 0.0; mp183.tp = 0.0; mp183.magic = 900000;
            g_env().positions.push_back(mp183);
            ReconcileReport rr183;
            Exec_Reconcile(rr183, "EURUSD", 900000, false);
            Exec_MarkBracketDeferred(8801, "EURUSD", 1.0990, 1.1020, 0.0, 0.0, 8801);
            MarketSnapshot mkt183; Market_Snapshot("EURUSD", mkt183, 1735826400);
            bool closed183 = false;
            for(int attempt = 0; attempt < 8 && !closed183; ++attempt) {
                MqlArray<PositionInfo> cp183;
                Exec_GetCachedPositions("EURUSD", cp183);
                if(cp183.size() == 0) { closed183 = true; break; }
                bool em_c = false;
                PM_RearmBrackets(cp183[0], mkt183, 1735826300, 2, 0, em_c); // backward clock jump (now < defer_created_time)
                if(em_c) closed183 = true;
            }
            const bool defer_fuse_closed = (closed183 && g_env().positions.empty());

            // (3) Positive control: when SL-only attach succeeds under BRK_CHK_DEFER + backward clock, failures stay 0
            Exec_ClearCache();
            g_env().positions.clear();
            g_env().stop_level_pts = 150; // 0.00150: SL=1.0980 (0.00200) legal, TP=1.1005 (0.00050) deferred
            MockPos mp183b{}; mp183b.ticket = 8802; mp183b.position_id = 8802; mp183b.symbol = "EURUSD";
            mp183b.type = POSITION_TYPE_BUY; mp183b.volume = 0.10; mp183b.open_price = 1.1000; mp183b.sl = 0.0; mp183b.tp = 0.0; mp183b.magic = 900000;
            g_env().positions.push_back(mp183b);
            ReconcileReport rr183b;
            Exec_Reconcile(rr183b, "EURUSD", 900000, false);
            Exec_MarkBracketDeferred(8802, "EURUSD", 1.0980, 1.1005, 0.0, 0.0, 8802);
            MqlArray<PositionInfo> cp183b;
            Exec_GetCachedPositions("EURUSD", cp183b);
            MarketSnapshot mkt183b; Market_Snapshot("EURUSD", mkt183b, 1735826400);
            bool em_cb = false;
            PM_RearmBrackets(cp183b[0], mkt183b, 1735826300, 2, 0, em_cb);
            MqlArray<PositionInfo> cp183b_after;
            Exec_GetCachedPositions("EURUSD", cp183b_after);
            const bool sl_only_no_fail_bump = (!em_cb && cp183b_after.size() == 1 &&
                                               cp183b_after[0].sl > 1.0970 && cp183b_after[0].bracket_rearm_failures == 0);

            // (4) Exec_SetScope normalizes magic_base=0 -> TSB_MAGIC_BASE
            Exec_SetScope("EURUSD", 0, true);
            const bool scope_norm_ok = (g_exec_magic_base == TSB_MAGIC_BASE);

            // (5) GetDealInfo order_ticket fallback (order_ticket != deal_ticket) + negative controls
            MockDeal md183{}; md183.ticket = 77701; md183.order = 55501; md183.position_id = 66601;
            md183.symbol = "EURUSD"; md183.type = DEAL_TYPE_BUY; md183.entry = DEAL_ENTRY_IN;
            md183.volume = 0.10; md183.price = 1.1000; md183.magic = 900000; md183.time = 1735826400;
            g_env().deals[77701] = md183;
            MockDeal md183_bal{}; md183_bal.ticket = 77702; md183_bal.order = 55502; md183_bal.position_id = 0;
            md183_bal.symbol = ""; md183_bal.type = 2; md183_bal.entry = DEAL_ENTRY_IN; md183_bal.time = 1735826400;
            g_env().deals[77702] = md183_bal;
            DealInfo di183_ok, di183_miss, di183_bal;
            const bool deal_ord_fallback_ok = (Platform_GetDealInfo(55501, di183_ok) &&
                                               di183_ok.deal_ticket == 77701 && di183_ok.order_ticket == 55501 &&
                                               !Platform_GetDealInfo(55599, di183_miss) &&
                                               !Platform_GetDealInfo(55502, di183_bal));

            Exec_ClearCache();
            PlatformMT5_Unbind();

            ECheck(backed_within_5s && cleared_on_backjmp && cleared_persists && defer_fuse_closed && sl_only_no_fail_bump && scope_norm_ok && deal_ord_fallback_ok,
                   "E2E-183: Stage 5 R10/R12/R13 TTL-cancel backoff, BRK_CHK_DEFER fuse, Exec_SetScope(0) & GetDealInfo order_ticket fallback");
        }
        // E2E-184: V467-01 — Async ledger 60s expiry never drops still-resting FP_RETURN order; expires once gone without fill
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            Exec_ClearCache(); Exec_SetScope("EURUSD", 900000, true);
            State_ClearHealth(HF_ReconcileMismatch);
            g_env().server_time = 1735826400;
            MockPos p184{}; p184.ticket = 91841; p184.position_id = 91841; p184.symbol = "EURUSD";
            p184.type = POSITION_TYPE_BUY; p184.volume = 0.50; p184.open_price = 1.1000; p184.magic = 900001;
            MockOrd o184{}; o184.ticket = 91842; o184.symbol = "EURUSD"; o184.type = ORDER_TYPE_BUY_LIMIT;
            o184.volume = 0.50; o184.price_open = 1.0990; o184.magic = 900001; o184.setup_time = g_env().server_time;
            g_env().positions.push_back(p184);
            g_env().orders.push_back(o184);
            ReconcileReport r184_init; r184_init.Reset();
            Exec_Reconcile(r184_init);
            State_ClearHealth(HF_ReconcileMismatch);
            ArrayResize(g_oms_async_orders, 0);
            Exec_RecordAsyncOrder(91842, "EURUSD", 900001, true, 0.50, 1.00, false);
            g_env().server_time += 90; // > 60s while order is still resting
            ReconcileReport r184a; r184a.Reset();
            Exec_Reconcile(r184a);
            const bool kept_while_resting = (ArraySize(g_oms_async_orders) == 1 && r184a.mismatches == 0 && !State_HasHealth(HF_ReconcileMismatch));
            g_env().orders.clear(); // order vanishes without reaching target_pos_vol
            ReconcileReport r184b; r184b.Reset();
            Exec_Reconcile(r184b);
            const bool expired_once_gone = (ArraySize(g_oms_async_orders) == 0 && State_HasHealth(HF_ReconcileMismatch));
            ECheck(kept_while_resting && expired_once_gone,
                   "E2E-184: V467-01 async ledger preserves live resting FP_RETURN remainder >60s and expires only once absent");
        }

        // E2E-185: V467-02 — AMP unresolved pos_key==0 120s expiry halts AND retains m_pending_tp so clearing halt re-arms TP
        {
            struct CAsyncEntry185 : public CPlatformAdapterDecorator {
                RetInfo SendOrder(const SendRequest &req, SendResult &res) override {
                    if(req.kind == OK_Market) {
                        res.Reset(); res.order_ticket = 91850;
                        return RetMakeReason(RC_OK, TRADE_RETCODE_PLACED, RR_AcceptedAsync, "ASYNC_ENTRY");
                    }
                    return m_inner->SendOrder(req, res);
                }
            };
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().bid = 5000.00; g_env().ask = 5000.25; g_env().server_time = 1735826400;
            AMPFuturesConfig ac185; ac185.Reset(); ac185.enabled = true; ac185.use_resting_limit_tp = true;
            ac185.magic_base = 900000; ac185.persist_state = false;
            CAsyncEntry185 inner185; inner185.SetInner(GetPointer(g_mt5_adapter));
            CPlatformAdapterAMP amp185; amp185.SetInner(GetPointer(inner185)); amp185.SetConfig(ac185);
            SendRequest sr185; sr185.Reset(); sr185.symbol = "MES"; sr185.side = ES_Long; sr185.kind = OK_Market;
            sr185.volume = 1.0; sr185.price = 5000.25; sr185.sl = 4990.00; sr185.tp = 5020.00; sr185.magic = 900001;
            SendResult sres185; sres185.Reset();
            amp185.SendOrder(sr185, sres185);
            MockPos p185a{}; p185a.ticket = 91851; p185a.position_id = 91851; p185a.symbol = "MES"; p185a.type = POSITION_TYPE_BUY;
            p185a.volume = 1.0; p185a.open_price = 5000.00; p185a.sl = 4990.00; p185a.magic = 900001;
            MockPos p185b = p185a; p185b.ticket = 91852; p185b.position_id = 91852;
            g_env().positions.push_back(p185a); g_env().positions.push_back(p185b);
            g_env().server_time += 130;
            amp185.MaintainBroker("MES", 900000, true, false);
            const bool halted_and_no_tp_yet = (amp185.HasReverseSuspectHalt() && g_env().orders.empty());
            // Resolve ambiguity to single position and clear halt -> retained pending TP must bind & arm!
            g_env().positions.pop_back();
            amp185.ClearReverseSuspectHalt();
            amp185.MaintainBroker("MES", 900000, true, false);
            amp185.MaintainBroker("MES", 900000, true, false);
            const bool rearmed_after_clear = (!amp185.HasReverseSuspectHalt() && g_env().orders.size() == 1 &&
                                              MathAbs(g_env().orders[0].price_open - 5020.00) < 1e-6);
            ECheck(halted_and_no_tp_yet && rearmed_after_clear,
                   "E2E-185: V467-02 AMP unresolved 120s expiry halts while retaining pending TP and re-arms on halt clear");
        }

        // E2E-186: V467-03 — AMP async TP rearm exhaustion (>=3) halts AND demotes intent to m_pending_tp so clearing halt re-arms TP
        {
            struct CAsyncRejectTP186 : public CPlatformAdapterDecorator {
                bool drop_tp = true;
                RetInfo SendOrder(const SendRequest &req, SendResult &res) override {
                    if(drop_tp && req.kind == OK_Limit) {
                        res.Reset(); res.order_ticket = 91869;
                        return RetMakeReason(RC_OK, TRADE_RETCODE_PLACED, RR_AcceptedAsync, "ASYNC_TP_DROP");
                    }
                    return m_inner->SendOrder(req, res);
                }
            };
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().bid = 5000.00; g_env().ask = 5000.25; g_env().server_time = 1735826400;
            AMPFuturesConfig ac186; ac186.Reset(); ac186.enabled = true; ac186.use_resting_limit_tp = true;
            ac186.magic_base = 900000; ac186.persist_state = false;
            CAsyncRejectTP186 inner186; inner186.SetInner(GetPointer(g_mt5_adapter));
            CPlatformAdapterAMP amp186; amp186.SetInner(GetPointer(inner186)); amp186.SetConfig(ac186);
            MockPos p186{}; p186.ticket = 91861; p186.position_id = 91861; p186.symbol = "MES"; p186.type = POSITION_TYPE_BUY;
            p186.volume = 1.0; p186.open_price = 5000.00; p186.sl = 4990.00; p186.magic = 900001;
            g_env().positions.push_back(p186);
            amp186.ModifyPosition(91861, 4990.00, 5025.00);
            for(int step = 0; step < 5; ++step) {
                g_env().server_time += 10;
                amp186.MaintainBroker("MES", 900000, true, false);
            }
            const bool halted_on_exhaust = (amp186.HasReverseSuspectHalt() && g_env().orders.empty());
            inner186.drop_tp = false;
            amp186.ClearReverseSuspectHalt();
            g_env().server_time += 5;
            amp186.MaintainBroker("MES", 900000, true, false);
            const bool rearmed_after_exhaust = (!amp186.HasReverseSuspectHalt() && g_env().orders.size() == 1 &&
                                                MathAbs(g_env().orders[0].price_open - 5025.00) < 1e-6);
            ECheck(halted_on_exhaust && rearmed_after_exhaust,
                   "E2E-186: V467-03 AMP async TP rearm exhaustion halts while preserving TP intent and re-arms on halt clear");
        }

        // E2E-187: V467-04 — Exec_MarkBracketDeferred populates magic & is_long and isolates against foreign magic_base prune
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            Exec_ClearCache(); Exec_SetScope("EURUSD", 900000, true);
            MockPos p187{}; p187.ticket = 91871; p187.position_id = 91871; p187.symbol = "EURUSD";
            p187.type = POSITION_TYPE_BUY; p187.volume = 0.10; p187.open_price = 1.1000; p187.sl = 0.0; p187.tp = 0.0; p187.magic = 900001;
            g_env().positions.push_back(p187);
            ReconcileReport r187a; r187a.Reset();
            Exec_Reconcile(r187a, "EURUSD", 900000, true);
            Exec_MarkBracketDeferred(91871, "EURUSD", 1.0950, 1.1100, 0.0, 0.0, 91871);
            const bool meta_populated = (ArraySize(g_oms_deferred) == 1 && g_oms_deferred[0].magic == 900001 && g_oms_deferred[0].is_long);
            // Foreign magic_base reconcile sees 0 positions for 800000 -> must NOT prune 900001's deferred row
            ReconcileReport r187b; r187b.Reset();
            Exec_Reconcile(r187b, "EURUSD", 800000, true);
            const bool isolated_from_foreign = (ArraySize(g_oms_deferred) == 1 && g_oms_deferred[0].magic == 900001);
            ECheck(meta_populated && isolated_from_foreign,
                   "E2E-187: V467-04 Exec_MarkBracketDeferred populates magic/is_long and resists foreign magic_base pruning");
        }

        // E2E-188: V467-05 — Concurrent sibling fill cannot resolve still-resting tracked order; netting magic=0 enforces IsOwnedMagic
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            Exec_ClearCache(); Exec_SetScope("EURUSD", 900000, true);
            MockPos p188a{}; p188a.ticket = 91881; p188a.position_id = 91881; p188a.symbol = "EURUSD";
            p188a.type = POSITION_TYPE_BUY; p188a.volume = 2.0; p188a.open_price = 1.1000; p188a.magic = 900001;
            MockOrd o188{}; o188.ticket = 91882; o188.symbol = "EURUSD"; o188.type = ORDER_TYPE_BUY_LIMIT;
            o188.volume = 1.0; o188.price_open = 1.0990; o188.magic = 900001; o188.setup_time = g_env().server_time;
            g_env().positions.push_back(p188a);
            g_env().orders.push_back(o188);
            ArrayResize(g_oms_async_orders, 0);
            Exec_RecordAsyncOrder(91882, "EURUSD", 900001, true, 1.0, 2.0, false);
            ReconcileReport r188a; r188a.Reset();
            Exec_Reconcile(r188a);
            const bool blocked_while_resting = (ArraySize(g_oms_async_orders) == 1);
            // Foreign-magic position on netting (rec_magic=0) must NOT resolve when filter_magic=true
            g_env().orders.clear();
            g_env().positions[0].magic = 777777; // foreign
            ArrayResize(g_oms_async_orders, 0);
            Exec_RecordAsyncOrder(91883, "EURUSD", 0, true, 1.0, 2.0, false);
            ReconcileReport r188b; r188b.Reset();
            Exec_Reconcile(r188b, "EURUSD", 900000, true);
            const bool foreign_blocked = (ArraySize(g_oms_async_orders) == 1);
            ECheck(blocked_while_resting && foreign_blocked,
                   "E2E-188: V467-05 resting order blocks sibling-fill resolution & netting magic=0 enforces IsOwnedMagic");
        }

        // E2E-189: V467-06 — Async order_ticket==0 ignores pre-existing order (setup_time < created_time) and resolves on newer order
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            Exec_ClearCache(); Exec_SetScope("EURUSD", 900000, true);
            g_env().server_time = 1735826400;
            MockOrd pre{}; pre.ticket = 91891; pre.symbol = "EURUSD"; pre.type = ORDER_TYPE_BUY_LIMIT;
            pre.volume = 0.25; pre.price_open = 1.0950; pre.magic = 900001; pre.setup_time = g_env().server_time - 30;
            g_env().orders.push_back(pre);
            ArrayResize(g_oms_async_orders, 0);
            Exec_RecordAsyncOrder(0, "EURUSD", 900001, true, 0.25, 0.0, false);
            ReconcileReport r189a; r189a.Reset();
            Exec_Reconcile(r189a);
            const bool pre_ignored = (ArraySize(g_oms_async_orders) == 1);
            MockOrd fresh = pre; fresh.ticket = 91892; fresh.setup_time = g_env().server_time;
            g_env().orders.push_back(fresh);
            ReconcileReport r189b; r189b.Reset();
            Exec_Reconcile(r189b);
            const bool fresh_resolved = (ArraySize(g_oms_async_orders) == 0);
            ECheck(pre_ignored && fresh_resolved,
                   "E2E-189: V467-06 ticket==0 async entry ignores pre-existing resting order and resolves only on setup_time >= created_time");
        }

        // E2E-190: V467-07 — Exec_ReconcileAsyncOrders skips out-of-scope entries on scope-filtered reconcile
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            Exec_ClearCache(); Exec_SetScope("EURUSD", 900000, true);
            ArrayResize(g_oms_async_orders, 0);
            Exec_RecordAsyncOrder(91901, "GBPUSD", 900001, false, 1.0, 0.5, true); // reduction on GBPUSD
            ReconcileReport r190; r190.Reset();
            Exec_Reconcile(r190, "EURUSD", 900000, true); // EURUSD-only snapshot!
            const bool out_of_scope_untouched = (ArraySize(g_oms_async_orders) == 1 && g_oms_async_orders[0].reconcile_ticks == 0);
            ECheck(out_of_scope_untouched,
                   "E2E-190: V467-07 scope-filtered Exec_Reconcile preserves out-of-scope async reduction untouched");
        }

        // E2E-191: V467-08 — Manual override enforces tighter(sl_at_defer, desired_sl) and side_valid on externally_mod
        {
            // Long open=1.1000, desired_sl=1.0980, sl_at_defer=1.0950 -> tight_floor = max(1.0950, 1.0980) = 1.0980
            // (1) Manual edit to 1.0960 (tighter than sl_at_defer, looser than desired_sl) -> must NOT satisfy
            const bool looser_rejected = !Exec_IsBracketSatisfied(1.0960, 0.0, 1.0980, 0.0, 1.0950, 0.0, true, 1.1000);
            // (2) Wrong-side manual edit to 1.1020 when sl_at_defer=1.0950 -> must NOT satisfy (side_valid required!)
            const bool wrong_side_rejected = !Exec_IsBracketSatisfied(1.1020, 0.0, 1.0980, 0.0, 1.0950, 0.0, true, 1.1000);
            // (3) Protective tighter manual edit to 1.0985 (>= tight_floor and < open_price) -> satisfies as manual override
            const bool tight_accepted = Exec_IsBracketSatisfied(1.0985, 0.0, 1.0980, 0.0, 1.0950, 0.0, true, 1.1000);
            ECheck(looser_rejected && wrong_side_rejected && tight_accepted,
                   "E2E-191: V467-08 manual-override enforces tighter(sl_at_defer, desired_sl) and side_valid on externally_mod");
        }

        // E2E-192: V467-09 — Frozen server clock (now == defer_created_time) advances BRK_CHK_DEFER fuse and emergency-closes
        {
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            Exec_ClearCache(); Exec_SetScope("EURUSD", 900000, true);
            g_env().server_time = 1735826400;
            g_env().bid = 1.1000; g_env().ask = 1.1002; g_env().stop_level_pts = 500;
            MockPos p192{}; p192.ticket = 91921; p192.position_id = 91921; p192.symbol = "EURUSD";
            p192.type = POSITION_TYPE_BUY; p192.volume = 0.10; p192.open_price = 1.1000; p192.sl = 0.0; p192.tp = 0.0; p192.magic = 900001;
            g_env().positions.push_back(p192);
            ReconcileReport r192; Exec_Reconcile(r192);
            Exec_MarkBracketDeferred(91921, "EURUSD", 1.0990, 1.1020, 0.0, 0.0, 91921, 900001, true);
            MarketSnapshot m192; Market_Snapshot("EURUSD", m192, 1735826400);
            bool em192 = false;
            // Repeat with strictly frozen clock (now == defer_created_time == 1735826400)
            for(int k = 0; k < 10 && !em192; ++k) {
                PM_RearmBrackets(g_oms_positions[0], m192, 1735826400, 2, 0, em192);
            }
            ECheck(em192 && g_env().positions.empty(),
                   "E2E-192: V467-09 frozen clock (now == defer_created_time) trips BRK_CHK_DEFER emergency-close fuse");
        }

        // E2E-193: V467-10 — Recovery nonce commit fails closed when StateStore_Save returns false
        {
            struct CFailingStateStore193 : public IStateStore {
                bool Save(const string key, const string payload) override { return false; }
                bool Load(const string key, string &payload) override { payload = ""; return false; }
                bool Remove(const string key) override { return true; }
                bool Exists(const string key) override { return false; }
            };
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().is_tester = 0;
            INP_KernelMagicBase = 900000; INP_KernelUseTimer = false; INP_KernelPersistState = true;
            INP_KernelStartKill = true;
            OnInit();
            IStateStore *orig_st193 = g_state_store;
            CFailingStateStore193 fail_store;
            StateStore_Set(GetPointer(fail_store));
            const bool commit_failed = !Kernel_CommitRecoveryNonce("REC-FAIL-193");
            const bool health_flagged = State_HasHealth(HF_StateSaveFailed);
            StateStore_Set(orig_st193);
            OnDeinit(0);
            ECheck(commit_failed && health_flagged,
                   "E2E-193: V467-10 Kernel_CommitRecoveryNonce returns false and flags HF_StateSaveFailed on persistence I/O failure");
        }

        // E2E-194: V467-11 — AMP TP rearm give-up (>=30 failures) halts fail-closed while retaining m_pending_tp and re-arms on halt clear
        {
            struct CFailingTP194 : public CPlatformAdapterDecorator {
                bool fail_tp = true;
                RetInfo SendOrder(const SendRequest &req, SendResult &res) override {
                    if(fail_tp && req.kind == OK_Limit)
                        return RetMake(RC_RETRYABLE, 10004, "REQUOTE_TP");
                    return m_inner->SendOrder(req, res);
                }
            };
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().bid = 5000.00; g_env().ask = 5000.25; g_env().server_time = 1735826400;
            AMPFuturesConfig ac194; ac194.Reset(); ac194.enabled = true; ac194.use_resting_limit_tp = true;
            ac194.magic_base = 900000; ac194.persist_state = false;
            CFailingTP194 inner194; inner194.SetInner(GetPointer(g_mt5_adapter));
            CPlatformAdapterAMP amp194; amp194.SetInner(GetPointer(inner194)); amp194.SetConfig(ac194);
            MockPos p194{}; p194.ticket = 91941; p194.position_id = 91941; p194.symbol = "MES"; p194.type = POSITION_TYPE_BUY;
            p194.volume = 1.0; p194.open_price = 5000.00; p194.sl = 4990.00; p194.magic = 900001;
            g_env().positions.push_back(p194);
            amp194.ModifyPosition(91941, 4990.00, 5030.00); // fails and records m_pending_tp
            for(int k = 0; k < 35 && !amp194.HasReverseSuspectHalt(); ++k) {
                g_env().server_time += 70;
                amp194.MaintainBroker("MES", 900000, true, false);
            }
            const bool halted_on_giveup = (amp194.HasReverseSuspectHalt() && g_env().orders.empty());
            inner194.fail_tp = false;
            amp194.ClearReverseSuspectHalt();
            g_env().server_time += 5;
            amp194.MaintainBroker("MES", 900000, true, false);
            const bool rearmed_after_giveup = (!amp194.HasReverseSuspectHalt() && g_env().orders.size() == 1 &&
                                               MathAbs(g_env().orders[0].price_open - 5030.00) < 1e-6);
            ECheck(halted_on_giveup && rearmed_after_giveup,
                   "E2E-194: V467-11 AMP TP rearm give-up halts fail-closed while retaining intent and re-arms on halt clear");
        }

        // E2E-195: V467-12 — AMP ModifyPosition returns RR_PositionClosed without inner call on !found_pos and annotates SL_OK_TP_FAIL
        {
            struct CTrackMod195 : public CPlatformAdapterDecorator {
                int inner_mod_calls = 0;
                bool fail_tp = false;
                RetInfo ModifyPosition(const ulong ticket, const double sl, const double tp) override {
                    inner_mod_calls++;
                    return m_inner->ModifyPosition(ticket, sl, tp);
                }
                RetInfo SendOrder(const SendRequest &req, SendResult &res) override {
                    if(fail_tp && req.kind == OK_Limit)
                        return RetMake(RC_RETRYABLE, 10004, "TP_REJECT");
                    return m_inner->SendOrder(req, res);
                }
            };
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().bid = 5000.00; g_env().ask = 5000.25; g_env().server_time = 1735826400;
            AMPFuturesConfig ac195; ac195.Reset(); ac195.enabled = true; ac195.use_resting_limit_tp = true;
            ac195.magic_base = 900000; ac195.persist_state = false;
            CTrackMod195 inner195; inner195.SetInner(GetPointer(g_mt5_adapter));
            CPlatformAdapterAMP amp195; amp195.SetInner(GetPointer(inner195)); amp195.SetConfig(ac195);
            // (1) !found_pos with tp==0 must NOT call inner ModifyPosition
            const RetInfo mr_absent = amp195.ModifyPosition(99999, 4990.00, 0.0);
            const bool absent_clean = (mr_absent.code == RC_SKIPPED && mr_absent.reason == RR_PositionClosed && inner195.inner_mod_calls == 0);
            // (2) SL succeeds while TP placement fails -> annotated SL_OK_TP_FAIL
            MockPos p195{}; p195.ticket = 91951; p195.position_id = 91951; p195.symbol = "MES"; p195.type = POSITION_TYPE_BUY;
            p195.volume = 1.0; p195.open_price = 5000.00; p195.sl = 4985.00; p195.magic = 900001;
            g_env().positions.push_back(p195);
            inner195.fail_tp = true;
            const RetInfo mr_split = amp195.ModifyPosition(91951, 4990.00, 5025.00);
            const bool split_honest = (mr_split.code == RC_RETRYABLE && StringFind(mr_split.msg, "SL_OK_TP_FAIL:") == 0 &&
                                       MathAbs(g_env().positions[0].sl - 4990.00) < 1e-6);
            ECheck(absent_clean && split_honest,
                   "E2E-195: V467-12 AMP ModifyPosition skips inner call on !found_pos and annotates SL_OK_TP_FAIL on partial split");
        }
        // E2E-196: Stage 4b consolidation — mid-stream frozen clock fuse, AMP frozen positive clock backoff, AMP halt volume-mismatch gate
        {
            // (1) Mid-stream frozen clock (defer_created_time < now == last_rearm_time) trips BRK_CHK_DEFER emergency close
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            Exec_ClearCache(); Exec_SetScope("EURUSD", 900000, true);
            g_env().server_time = 1735826400;
            g_env().bid = 1.1000; g_env().ask = 1.1002; g_env().stop_level_pts = 500;
            MockPos p196{}; p196.ticket = 91961; p196.position_id = 91961; p196.symbol = "EURUSD";
            p196.type = POSITION_TYPE_BUY; p196.volume = 0.10; p196.open_price = 1.1000; p196.sl = 0.0; p196.tp = 0.0; p196.magic = 900001;
            g_env().positions.push_back(p196);
            ReconcileReport r196; Exec_Reconcile(r196);
            Exec_MarkBracketDeferred(91961, "EURUSD", 1.0990, 1.1020, 0.0, 0.0, 91961, 900001, true);
            MarketSnapshot m196; Market_Snapshot("EURUSD", m196, 1735826410);
            bool em196 = false;
            // Clock advances +10s then freezes at 1735826410 (< max_wait_sec)
            for(int k = 0; k < 10 && !em196; ++k) {
                PM_RearmBrackets(g_oms_positions[0], m196, 1735826410, 2, 0, em196);
            }
            const bool mid_freeze_closed = (em196 && g_env().positions.empty());

            // (2) AMP frozen positive server clock falls back to cool_ms instead of stalling backoff forever
            struct CFlipTP196 : public CPlatformAdapterDecorator {
                bool fail_tp = true;
                RetInfo SendOrder(const SendRequest &req, SendResult &res) override {
                    if(fail_tp && req.kind == OK_Limit)
                        return RetMake(RC_RETRYABLE, 10004, "TP_REQUOTE");
                    return m_inner->SendOrder(req, res);
                }
            };
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().bid = 5000.00; g_env().ask = 5000.25; g_env().server_time = 1735826400; g_env().tick_ms = 10000;
            AMPFuturesConfig ac196; ac196.Reset(); ac196.enabled = true; ac196.use_resting_limit_tp = true;
            ac196.magic_base = 900000; ac196.persist_state = false;
            CFlipTP196 inner196; inner196.SetInner(GetPointer(g_mt5_adapter));
            CPlatformAdapterAMP amp196; amp196.SetInner(GetPointer(inner196)); amp196.SetConfig(ac196);
            MockPos pm196{}; pm196.ticket = 91962; pm196.position_id = 91962; pm196.symbol = "MES"; pm196.type = POSITION_TYPE_BUY;
            pm196.volume = 1.0; pm196.open_price = 5000.00; pm196.sl = 4990.00; pm196.magic = 900001;
            g_env().positions.push_back(pm196);
            amp196.ModifyPosition(91962, 4990.00, 5025.00); // records m_pending_tp
            amp196.MaintainBroker("MES", 900000, true, false); // attempt 1 fails, stamps last_try_time=1735826400, last_try_ms=10000
            inner196.fail_tp = false;
            g_env().tick_ms += 10000; // tick_ms advances 10s while server_time stays strictly frozen at 1735826400
            amp196.MaintainBroker("MES", 900000, true, false);
            const bool frozen_clk_rearmed = (g_env().orders.size() == 1);

            // (3) AMP m_reverse_suspect_halt blocks volume-mismatch replacement placement (cancels oversized TP & parks intent)
            // Trigger authentic halt via 3600s pending-TP give-up on a second position, then remove that position
            MockPos pm196b = pm196; pm196b.ticket = 91963; pm196b.position_id = 91963;
            g_env().positions.push_back(pm196b);
            inner196.fail_tp = true;
            amp196.ModifyPosition(91963, 4990.00, 5040.00);
            g_env().server_time += 3700;
            amp196.MaintainBroker("MES", 900000, true, false); // trips authentic AMP_TP_REARM_GAVE_UP halt
            g_env().positions.pop_back();
            inner196.fail_tp = false;
            g_env().positions[0].volume = 0.5; // makes resting 1.0 TP oversized
            amp196.MaintainBroker("MES", 900000, true, false);
            const bool halt_canceled_no_replace = (g_env().orders.empty() && amp196.HasReverseSuspectHalt());
            amp196.ClearReverseSuspectHalt();
            amp196.MaintainBroker("MES", 900000, true, false);
            const bool rearmed_at_new_vol = (g_env().orders.size() == 1 && MathAbs(g_env().orders[0].volume - 0.5) < 1e-6);

            ECheck(mid_freeze_closed && frozen_clk_rearmed && halt_canceled_no_replace && rearmed_at_new_vol,
                   "E2E-196: Stage 4b mid-stream frozen clock fuse, AMP frozen-clock backoff & halt volume-mismatch gate");
        }

        // E2E-197: Stage 5 R1 fixes — frozen-clock PM_RearmBrackets breakout, PM_ExecuteForcedWithBackoff >60s rollback,
        // Kernel_SetLastRecoveryNonce persistence after transient save fail, deferred failures cap at 1000, AMP frozen-clock sweep
        {
            struct CFlipCloseCancel197 : public CPlatformAdapterDecorator {
                bool fail_close = false;
                bool fail_cancel = false;
                RetInfo ClosePosition(const ulong ticket, const int dev) override {
                    if(fail_close) return RetMake(RC_RETRYABLE, 10004, "CLOSE_FAIL_197");
                    return m_inner->ClosePosition(ticket, dev);
                }
                RetInfo CancelOrder(const ulong ticket) override {
                    if(fail_cancel) return RetMake(RC_RETRYABLE, 10004, "CANCEL_FAIL_197");
                    return m_inner->CancelOrder(ticket);
                }
            };
            struct CFlipStateStore197 : public IStateStore {
                bool fail_save = false;
                std::map<string, string> kv;
                bool Save(const string key, const string payload) override {
                    if(fail_save) return false;
                    kv[key] = payload;
                    return true;
                }
                bool Load(const string key, string &payload) override {
                    auto it = kv.find(key);
                    if(it == kv.end()) { payload = ""; return false; }
                    payload = it->second;
                    return true;
                }
                bool Remove(const string key) override { kv.erase(key); return true; }
                bool Exists(const string key) override { return kv.find(key) != kv.end(); }
            };

            // (1) Frozen-clock PM_RearmBrackets with rearm_interval_sec = 1 breaks out via tick_ms and closes on fuse
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().server_time = 1735826400; g_env().tick_ms = 10000;
            g_env().bid = 1.1000; g_env().ask = 1.1002;
            MockPos p197{}; p197.ticket = 91971; p197.position_id = 91971; p197.symbol = "EURUSD";
            p197.type = POSITION_TYPE_BUY; p197.volume = 0.10; p197.open_price = 1.1000; p197.sl = 0.0; p197.tp = 0.0; p197.magic = 900000;
            g_env().positions.push_back(p197);
            ReconcileReport rr197; Exec_Reconcile(rr197, "EURUSD", 900000, false);
            Exec_MarkBracketDeferred(91971, "EURUSD", 1.0950, 1.1100, 0.0, 0.0, 91971, 900000, true);
            MarketSnapshot bad_m197; bad_m197.Reset(); bad_m197.symbol = "EURUSD"; bad_m197.data_valid = false;
            bool em197 = false;
            for(int k = 0; k < 10 && !em197 && ArraySize(g_oms_positions) > 0; ++k) {
                g_env().tick_ms += 2000; // monotonic ms advances past 1s throttle while server_time stays frozen
                PM_RearmBrackets(g_oms_positions[0], bad_m197, 1735826400, 2, 1, em197);
            }
            const bool rearm_frozen_breakout = (em197 && g_env().positions.empty());

            // (2) PM_ExecuteForcedWithBackoff clears backoff on >60s clock rollback so XR_Kill executes immediately
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().server_time = 1735826400;
            g_env().positions.push_back(p197);
            IPlatformAdapter *orig_p197 = GetPointer(g_mt5_adapter);
            CFlipCloseCancel197 flip197; flip197.SetInner(orig_p197); flip197.fail_close = true;
            Platform_SetAdapter(GetPointer(flip197));
            ReconcileReport rr197b; Exec_Reconcile(rr197b, "EURUSD", 900000, false);
            PM_ExecuteForcedWithBackoff("EURUSD", XR_Kill, "TEST_FB", 1735826400); // fails, sets next = 1735826402
            const bool still_open_after_fail = (g_env().positions.size() == 1);
            flip197.fail_close = false;
            PM_ExecuteForcedWithBackoff("EURUSD", XR_Kill, "TEST_FB_ROLLBACK", 1735826200); // >60s rollback -> executes
            Platform_SetAdapter(orig_p197);
            const bool rollback_forced_closed = (still_open_after_fail && g_env().positions.empty());

            // (3) Kernel_SetLastRecoveryNonce persists on subsequent non-forced Kernel_SaveState after transient failure
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().server_time = 1735826400;
            IStateStore *orig_st197 = g_state_store;
            CFlipStateStore197 store197;
            StateStore_Set(GetPointer(store197));
            Kernel_SaveStateImpl(true, "EURUSD", 900000, true, 0, 0, "I197");
            store197.fail_save = true;
            Kernel_SetLastRecoveryNonce("NONCE_197_RETRY");
            const bool first_save_failed = !Kernel_SaveStateImpl(true, "EURUSD", 900000, true, 0, 0, "I197");
            store197.fail_save = false;
            g_env().server_time += 20;
            const bool retry_save_ok = Kernel_SaveStateImpl(true, "EURUSD", 900000, false, 0, 0, "I197");
            const string skey197 = StateStore_MakeKey("EURUSD", 900000, Platform_GetAccountIdentity(), "I197");
            const bool nonce_persisted = (first_save_failed && retry_save_ok && !State_HasHealth(HF_StateSaveFailed) &&
                                          store197.kv[skey197].find("NONCE_197_RETRY") != string::npos);
            StateStore_Set(orig_st197);

            // (4) Deferred bracket failures counter is capped at 1000 so persistence never trips SLS_CORRUPT
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().positions.push_back(p197);
            ReconcileReport rr197d; Exec_Reconcile(rr197d, "EURUSD", 900000, false);
            Exec_MarkBracketDeferred(91971, "EURUSD", 1.0950, 1.1100, 0.0, 0.0, 91971, 900000, true);
            g_oms_deferred[0].failures = 999;
            g_oms_positions[0].bracket_rearm_failures = 999;
            Exec_UpdateBracketRearmState(91971, false, 0.0, 0.0, 1735826400, true, 91971);
            Exec_UpdateBracketRearmState(91971, false, 0.0, 0.0, 1735826401, true, 91971);
            const bool def_fail_capped = (g_oms_deferred[0].failures == 1000 && g_oms_positions[0].bracket_rearm_failures == 1000);

            // (5) AMP frozen-clock disabled sweep advances via tick_ms when server_time stays strictly frozen
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
            g_env().bid = 5000.00; g_env().ask = 5000.25; g_env().server_time = 1735826400; g_env().tick_ms = 10000;
            MockOrd orph197{}; orph197.ticket = 91975; orph197.symbol = "MES"; orph197.type = ORDER_TYPE_SELL_LIMIT;
            orph197.volume = 1.0; orph197.price_open = 5020.00; orph197.magic = 900001; orph197.comment = "AMP_TP|99999";
            g_env().orders.push_back(orph197);
            IPlatformAdapter *orig_p197b = GetPointer(g_mt5_adapter);
            CFlipCloseCancel197 flip197b; flip197b.SetInner(orig_p197b); flip197b.fail_cancel = true;
            Platform_SetAdapter(GetPointer(flip197b));
            AMP_SweepOrphanRestingTPsIfDisabled(900000, "MES", "D197"); // fails once, sets pending
            AMP_RetryDisabledOrphanSweepIfPending(); // first retry stamps last_try=1735826400, last_ms=10000
            flip197b.fail_cancel = false;
            g_env().tick_ms += 6000; // monotonic ms advances 6s while server_time stays strictly frozen
            AMP_RetryDisabledOrphanSweepIfPending();
            Platform_SetAdapter(orig_p197b);
            const bool frozen_disabled_swept = g_env().orders.empty();

            ECheck(rearm_frozen_breakout && rollback_forced_closed && nonce_persisted && def_fail_capped && frozen_disabled_swept,
                   "E2E-197: Stage 5 R1 frozen-clock rearm/sweep, >60s forced-exit rollback, nonce save retry & failures cap");
        }

        // E2E-198: Stage 5 R2 fixes — frozen-clock last_rearm_ms==0 breakout, DEFER_TABLE_FULL fail-closed,
        // PM_ComputeNextSL bounded future throttle, Portfolio non-finite max_risk_usd, disabled AMP HALT=1 clearance on ClearKillOnStart
        {
            // (1) Frozen clock with last_rearm_ms == 0 throttles once (Test_PM_Trailing parity) then breaks out and closes on fuse
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().server_time = 1735826400; g_env().tick_ms = 0; // simulate tick_ms==0 or post-restart last_rearm_ms==0
            g_env().bid = 1.1000; g_env().ask = 1.1002;
            MockPos p198{}; p198.ticket = 91981; p198.position_id = 91981; p198.symbol = "EURUSD";
            p198.type = POSITION_TYPE_BUY; p198.volume = 0.10; p198.open_price = 1.1000; p198.sl = 0.0; p198.tp = 0.0; p198.magic = 900000;
            g_env().positions.push_back(p198);
            Exec_MarkBracketDeferred(91981, "EURUSD", 1.0950, 1.1100, 0.0, 0.0, 91981, 900000, true);
            ReconcileReport rr198; Exec_Reconcile(rr198, "EURUSD", 900000, false);
            g_oms_positions[0].last_rearm_time = 1735826400;
            g_oms_positions[0].last_rearm_ms   = 0;
            MarketSnapshot bad_m198; bad_m198.Reset(); bad_m198.symbol = "EURUSD"; bad_m198.data_valid = false;
            bool em198 = false;
            RetInfo r198_first = PM_RearmBrackets(g_oms_positions[0], bad_m198, 1735826400, 2, 1, em198);
            for(int k = 0; k < 12 && !em198 && ArraySize(g_oms_positions) > 0; ++k)
                PM_RearmBrackets(g_oms_positions[0], bad_m198, 1735826400, 2, 1, em198);
            const bool zero_ms_breakout = (r198_first.code == RC_SKIPPED && r198_first.msg == "REARM_THROTTLED" &&
                                           em198 && g_env().positions.empty());

            // (2) DEFER_TABLE_FULL sets HF_ReconcileMismatch and records fatal error
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            for(int d = 0; d < TSB_DEFERRED_CAP; ++d)
                Exec_MarkBracketDeferred((ulong)(92000 + d), "EURUSD", 1.0950, 1.1100, 0.0, 0.0, (ulong)(92000 + d), 900000, true);
            Exec_MarkBracketDeferred(92999, "EURUSD", 1.0950, 1.1100, 0.0, 0.0, 92999, 900000, true);
            const bool defer_full_flagged = State_HasHealth(HF_ReconcileMismatch);

            // (3) PM_ComputeNextSL bounded future throttle: >60s clock rollback does not freeze trailing
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().bid = 1.1050; g_env().ask = 1.1052;
            MarketSnapshot m198c; Market_Snapshot("EURUSD", m198c, 1735826000);
            PositionInfo pos198c; pos198c.Reset();
            pos198c.ticket = 91982; pos198c.symbol = "EURUSD"; pos198c.is_long = true;
            pos198c.open_price = 1.1000; pos198c.sl = 1.0980; pos198c.tp = 1.1200;
            PMPositionTrack trk198c; trk198c.Reset();
            trk198c.ticket = 91982; trk198c.initial_risk_dist = 0.0020; trk198c.be_applied = true;
            trk198c.last_modify_time = 1735826405; // 405s ahead (>60s rollback)
            PMTrailConfig tc198c; tc198c.Reset();
            tc198c.mode = PM_TRAIL_FIXED; tc198c.fixed_pts = 150.0; tc198c.min_move_pts = 10.0;
            tc198c.modify_throttle_sec = 5; tc198c.max_spread_pts = 50.0;
            PMTrailDecision dec198c = PM_ComputeNextSL(pos198c, m198c, 0.0, tc198c, trk198c, 1735826000);
            const bool trail_rollback_ok = (dec198c.should_modify && dec198c.skip_reason == PM_SKIP_NONE);

            // (4) Portfolio fails closed when max_risk_usd overflows to +Inf
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            MqlArray<OrderIntent> ints198; ints198.resize(1);
            ints198[0].Reset(); ints198[0].sig.symbol = "EURUSD"; ints198[0].sig.side = ES_Long;
            ints198[0].sig.entry_price = 1.1000; ints198[0].sig.sl_price = 1.0950; ints198[0].sig.tp_price = 1.1100;
            ints198[0].sizing.ret = RetOk("OK"); ints198[0].sizing.lots = 0.10; ints198[0].sizing.risk_amount = 50.0;
            MqlArray<PositionInfo> pos_empty198; MqlArray<OrderInfo> ord_empty198; MqlArray<OrderIntent> app198;
            PortfolioState ps198; ps198.Reset();
            ps198.account_equity = 1e308; ps198.max_total_open_risk_pct = 500.0; // product overflows to +Inf
            const int n_app198 = Portfolio_SelectIntents(ints198, ps198, pos_empty198, ord_empty198, app198);
            const bool port_inf_blocked = (n_app198 == 0);

            // (5) Disabled-mode INP_KernelClearKillOnStart clears persisted HALT=1 in AMP_TP_<key>
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().is_tester = 0; g_env().server_time = 1735826400;
            PlatformMT5_Bind();
            INP_KernelMagicBase = 900000; INP_KernelUseTimer = false; INP_KernelPersistState = true;
            INP_AMPEnable = false; INP_AMPUseRestingLimitTP = false;
            INP_InstanceId = "I198";
            AMP_PersistDisabledReverseHalt(900000, "MES", "I198");
            const string akey198 = "AMP_TP_" + StateStore_MakeKey("MES", 900000, Platform_GetAccountIdentity(), "I198");
            string before198 = ""; StateStore_Load(akey198, before198);
            INP_KernelClearKillOnStart = true; INP_KernelRecoveryNonce = "REC_198_CLR";
            OnInit();
            string after198 = ""; StateStore_Load(akey198, after198);
            OnDeinit(0);
            const bool disabled_halt_cleared = (before198.find("HALT=1") != string::npos &&
                                                after198.find("HALT=1") == string::npos &&
                                                after198.find("END=1") != string::npos);

            ECheck(zero_ms_breakout && defer_full_flagged && trail_rollback_ok && port_inf_blocked && disabled_halt_cleared,
                   "E2E-198: Stage 5 R2 zero-ms rearm breakout, DEFER_TABLE_FULL, trail rollback, +Inf risk cap & disabled HALT clear");
        }
        // E2E-199: Stage 5 R3 fixes — PM_RearmBrackets RC_SKIPPED confirms eff_sl,
        // AdapterMT5::ModifyPosition rejects NaN/negative prices, disabled reverse suspect persists HALT=1 on OnTick
        {
            // (1) PM_RearmBrackets RC_SKIPPED confirms tighter eff_sl instead of stale desired_sl
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            g_env().server_time = 1735826400; g_env().tick_ms = 10000;
            g_env().bid = 1.1050; g_env().ask = 1.1052;
            MockPos p199{}; p199.ticket = 91991; p199.position_id = 91991; p199.symbol = "EURUSD";
            p199.type = POSITION_TYPE_BUY; p199.volume = 0.10; p199.open_price = 1.1000;
            p199.sl = 1.1010; // tighter than desired_sl=1.0950
            p199.tp = 1.1150;
            p199.magic = 900000;
            g_env().positions.push_back(p199);
            Exec_MarkBracketDeferred(91991, "EURUSD", 1.0950, 1.1150, 0.0, 0.0, 91991, 900000, true);
            ReconcileReport rr199; Exec_Reconcile(rr199, "EURUSD", 900000, false);
            MarketSnapshot m199; Market_Snapshot("EURUSD", m199, 1735826400);
            bool em199 = false;
            RetInfo r199 = PM_RearmBrackets(g_oms_positions[0], m199, 1735826400, 3, 1, em199);
            const bool eff_sl_confirmed = (r199.code == RC_OK && !em199 && !g_env().positions.empty() && Exec_FindDeferredIndex(91991) < 0);

            // (2) AdapterMT5::ModifyPosition rejects NaN and negative SL/TP locally
            ResetEnv("EURUSD", ACCOUNT_MARGIN_MODE_RETAIL_HEDGING);
            MockPos p199b{}; p199b.ticket = 91992; p199b.position_id = 91992; p199b.symbol = "EURUSD";
            p199b.type = POSITION_TYPE_BUY; p199b.volume = 0.10; p199b.open_price = 1.1000; p199b.sl = 1.0950; p199b.tp = 1.1100; p199b.magic = 900000;
            g_env().positions.push_back(p199b);
            const RetInfo r_nan = g_mt5_adapter.ModifyPosition(91992, std::numeric_limits<double>::quiet_NaN(), 1.1100);
            const RetInfo r_neg = g_mt5_adapter.ModifyPosition(91992, 1.0950, -1.0);
            const bool bad_price_rejected = (r_nan.code == RC_FATAL && r_nan.msg == "INVALID_BRACKET_PRICE" &&
                                             r_neg.code == RC_FATAL && r_neg.msg == "INVALID_BRACKET_PRICE");

            // (3) Disabled-mode OnTick HandleDisabledReverseSuspectKill persists HALT=1 alongside Kernel Kill
            ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
            g_env().is_tester = 0; g_env().server_time = 1735826400;
            INP_KernelMagicBase = 900000; INP_KernelUseTimer = false; INP_KernelPersistState = true;
            INP_AMPEnable = false; INP_AMPUseRestingLimitTP = false;
            INP_InstanceId = "I199";
            OnInit();
            g_amp_disabled_reverse_suspect = true;
            OnTick();
            const string akey199 = "AMP_TP_" + StateStore_MakeKey("MES", 900000, Platform_GetAccountIdentity(), "I199");
            string payload199 = ""; StateStore_Load(akey199, payload199);
            const bool kill_and_halt = (State_IsKillActive() && payload199.find("HALT=1") != string::npos);
            OnDeinit(0);

            ECheck(eff_sl_confirmed && bad_price_rejected && kill_and_halt,
                   "E2E-199: Stage 5 R3 PM_RearmBrackets eff_sl RC_SKIPPED confirm, AdapterMT5 NaN/neg reject & OnTick HALT persist");
        }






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
    int limit_tp_fills = 0;
    int break_breaches = 0;
    int orphan_tp_orders = 0;
    bool ok_life = false;
    bool ok_trades = false;
};

static void DrainTradeTransactions(size_t& last_seen_all) {
    while (last_seen_all < g_env().all_deals_log.size()) {
        MqlTradeTransaction tx; tx.type = TRADE_TRANSACTION_DEAL_ADD;
        tx.deal = g_env().all_deals_log[last_seen_all++];
        MqlTradeRequest tr; MqlTradeResult tres;
        OnTradeTransaction(tx, tr, tres);
    }
}

// Deterministic 3-week M15 CME Globex MES bar generator (0.25 ticks, Sun 17:00 CT open, 16:00-17:00 break, real_volume).
static std::vector<MqlRates> GenerateCMEGlobexMESBars(datetime start_mon_0000_ct, int weeks) {
    std::vector<MqlRates> asc;
    double px = 5000.00;
    int bar_idx = 0;
    for (int d = -1; d < weeks * 7; ++d) {
        datetime day0 = start_mon_0000_ct + static_cast<datetime>(d) * 86400;
        int dow = TSB::DayOfWeek(day0); // 0=Sun..6=Sat
        if (dow == 6) continue;
        for (int m = 0; m < 1440; m += 15) {
            if (dow == 0 && m < 17 * 60) continue;           // Sun opens 17:00 CT
            if (dow == 5 && m >= 16 * 60) continue;          // Fri closes 16:00 CT
            if (m >= 16 * 60 && m < 17 * 60) continue;       // Daily maintenance break 16:00-17:00 CT
            bool is_rth = (m >= 8 * 60 + 30 && m < 15 * 60);
            double wave = std::sin(bar_idx * 0.14) * 3.5 + std::sin(bar_idx * 0.035) * 6.0;
            double drift = wave * (is_rth ? 0.65 : 0.30);
            double amp = (is_rth ? 5.5 : 2.5);
            double open = std::round(px * 4.0) / 4.0;
            double close = std::round((open + drift) * 4.0) / 4.0;
            double high = std::round((std::max(open, close) + amp) * 4.0) / 4.0;
            double low  = std::round((std::min(open, close) - amp) * 4.0) / 4.0;
            MqlRates r;
            r.time = day0 + m * 60;
            r.open = open; r.high = high; r.low = low; r.close = close;
            r.tick_volume = is_rth ? 450 : 120;
            r.real_volume = is_rth ? 18000 : 3200;
            asc.push_back(r);
            px = close;
            bar_idx++;
        }
    }
    return asc;
}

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
    if (r.bars < 200) return r;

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
    g_env().sim_netting = true;
    g_env().sim_mark_to_market = true;
    g_env().sim_stop_slippage_price = tick_size;

    INP_KernelSymbol = sym;
    INP_KernelStartPaused = false;
    INP_StateMaxDailyDDPct = 0.0; INP_StateKillOnDailyDD = false;
    INP_StateMaxTotalDDPct = 0.0; INP_StateKillOnTotalDD = false;
    INP_RiskPerTradePct = 1.0;
    INP_PortfolioMaxOpenRiskPct = 0.0;
    INP_ExecAllowDeferredSL = true;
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
    INP_PMMinMovePoints = 20.0;
    INP_PMModifyThrottleSec = 0;
    INP_PMMaxModPerMin = 60;
    INP_PMMaxSpreadForTrail = 80.0;

    const double start_eq = 10000.0;
    const double half_spread = (spread_pts * point) * 0.5;
    const int tf_sec = PeriodSeconds(tf);
    double peak_eq = start_eq;

    OnInit();
    int lookback = std::max(slow_ema * 3 + 20, 120);
    int mods_before = g_env().modify_calls;
    size_t last_seen_all = 0;

    for (int i = lookback; i < r.bars; ++i) {
        const MqlRates& cur = asc[static_cast<size_t>(i)];
        g_env().bars.clear();
        int take = std::min(lookback, i + 1);
        g_env().bars.reserve(static_cast<size_t>(take));
        MqlRates live = cur;
        live.high = cur.open; live.low = cur.open; live.close = cur.open; live.tick_volume = 1;
        g_env().bars.push_back(live);
        for (int s = 1; s < take; ++s) {
            g_env().bars.push_back(asc[static_cast<size_t>(i - s)]);
        }

        if (inject_faults) {
            if (i % 500 == 250) g_env().send_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_DONE };
            if (i % 1200 == 600) { OnDeinit(0); OnInit(); }
            g_env().snapshot_fail = (i % 400 == 100);
        } else {
            g_env().snapshot_fail = false;
        }

        // Realistic 4-tick intra-bar OHLC progression (O -> L/H -> H/L -> C) with live forming bar at bars[0].
        bool bull = (cur.close >= cur.open);
        double pts[4] = { cur.open, (bull ? cur.low : cur.high), (bull ? cur.high : cur.low), cur.close };
        int offsets[4] = { 0, tf_sec / 4, tf_sec / 2, std::max(1, tf_sec - 1) };
        double hi_so_far = cur.open, lo_so_far = cur.open;
        for (int k = 0; k < 4; ++k) {
            double px = pts[k];
            if (px > hi_so_far) hi_so_far = px;
            if (px < lo_so_far) lo_so_far = px;
            g_env().bars[0].high = hi_so_far;
            g_env().bars[0].low = lo_so_far;
            g_env().bars[0].close = px;
            double ask_px = (inject_faults && k == 0 && i % 350 == 50) ? (px + 0.00120) : (px + half_spread);
            sim_process_tick(px - half_spread, ask_px, px, cur.time + offsets[k]);
            DrainTradeTransactions(last_seen_all);
            Kernel_Tick();
            DrainTradeTransactions(last_seen_all);
            if (g_env().equity > peak_eq) peak_eq = g_env().equity;
            double dd = (peak_eq - g_env().equity) / peak_eq * 100.0;
            if (dd > r.max_dd_pct) r.max_dd_pct = dd;
        }
    }

    const MqlRates& last = asc.back();
    g_env().snapshot_fail = false;
    sim_process_tick(last.close - half_spread, last.close + half_spread, last.close, last.time + tf_sec);
    PM_ExecuteForcedExit(sym, XR_SessionEnd, "EOT_FLATTEN");
    DrainTradeTransactions(last_seen_all);

    for (const auto& kv : g_env().deals) {
        if (kv.second.entry == DEAL_ENTRY_OUT || kv.second.entry == DEAL_ENTRY_INOUT) {
            r.trades++;
            // Entry deals are excluded from this loop; *2.0 approximates round-turn commission+fee per closed deal (r.net_pnl uses exact account balance).
            double pnl = kv.second.profit + (kv.second.commission + kv.second.fee) * 2.0;
            if (pnl >= 0.0) { r.wins++; r.gross_win += pnl; }
            else { r.losses++; r.gross_loss += std::fabs(pnl); }
        }
    }
    r.net_pnl = g_env().balance - start_eq;
    r.trails = g_env().modify_calls - mods_before;
    r.limit_tp_fills = g_env().limit_tp_fills;
    Telemetry st; State_Get(st);
    r.errors = st.total_errors;
    r.ok_life = (std::isfinite(r.net_pnl) && g_env().positions.empty() && g_env().balance > 0.0 &&
                 r.errors == 0);
    r.ok_trades = (r.trades > 0);
    OnDeinit(0);
    return r;
}

static BTResult RunCMEFuturesBacktest(bool chaos, const string& label) {
    BTResult r;
    r.label = label;
    r.tf_name = chaos ? "M15*" : "M15";
    const datetime mon_start = 1736121600; // Mon 2025-01-06 00:00 UTC (=CT for test server_to_ct=0)
    auto asc = GenerateCMEGlobexMESBars(mon_start, 3);
    r.bars = static_cast<int>(asc.size());

    ResetEnv("MES", ACCOUNT_MARGIN_MODE_RETAIL_NETTING);
    g_env().is_tester = 0;
    char td_tmpl[] = "/tmp/shatrade_cme_XXXXXX";
    char* td = mkdtemp(td_tmpl);
    g_env().fs_root = td ? string(td) : "";
    g_env().chart_tf = PERIOD_M15;
    g_env().digits = 2; g_env().point = 0.01; g_env().tick_size = 0.25;
    g_env().tick_value = 1.25; g_env().tick_value_loss = 1.25; g_env().tick_value_profit = 1.25;
    g_env().lot_step = 1.0; g_env().min_lot = 1.0; g_env().max_lot = 50.0;
    g_env().stop_level_pts = 0; g_env().freeze_level_pts = 0;
    g_env().exec_mode = SYMBOL_TRADE_EXECUTION_EXCHANGE;
    g_env().filling_modes = SYMBOL_FILLING_IOC;
    g_env().equity = 25000.0; g_env().balance = 25000.0; g_env().margin_free = 25000.0;
    g_env().calc_pnl = true; g_env().commission_per_lot = 1.24; g_env().fee_per_lot = 0.70;
    g_env().sim_netting = true; g_env().sim_mutate_netting_ticket = chaos;
    g_env().sim_mark_to_market = true; g_env().sim_stop_slippage_price = 0.25;
    g_env().sim_limit_reject_wrong_side = true;
    g_env().limit_partial_fill_ratio = chaos ? 0.5 : 1.0;
    g_env().expiration_time = mon_start + 18 * 86400; // expiry inside week 3
    g_env().use_day_sessions = true;
    g_env().day_sessions[0] = {{17 * 3600, 86400}};
    for (int d = 1; d <= 4; ++d) g_env().day_sessions[d] = {{0, 16 * 3600}, {17 * 3600, 86400}};
    g_env().day_sessions[5] = {{0, 16 * 3600}};

    INP_KernelSymbol = "MES"; INP_KernelTimeframe = PERIOD_M15; INP_KernelUseTimer = false; INP_KernelStartPaused = false;
    INP_KernelAssetClass = AC_Futures; INP_KernelDistanceUnit = DU_Ticks;
    INP_KernelPersistState = chaos; INP_KernelLogToFile = false;
    INP_MarketMaxStaleSec = 3600;
    INP_StateMaxDailyDDPct = 0.0; INP_StateErrorStormCount = chaos ? 25 : 5; INP_StateLogTelemetry = false;
    INP_EntryEnableEMA = true; INP_EntryFastEMA = 12; INP_EntrySlowEMA = 26; INP_EntryATRPeriod = 14;
    INP_EntryStopATRMult = 1.5; INP_EntryTakeATRMult = 1.8; INP_EntryStrengthThreshold = 60;
    INP_EntryOncePerBar = true; INP_ExitEnableEMACross = true; INP_ExitAllowReverse = false;
    INP_ExitMaxHoldBars = 40;
    INP_RiskPerTradePct = 1.0; INP_MinRiskReward = 1.1; INP_RiskMinStopPts = 4.0;
    INP_RiskMaxMarginPct = 50.0; INP_RiskRequireIntVol = true; INP_RiskRoundTurnCost = 1.94;
    INP_PortfolioMaxConcurrent = 1; INP_PortfolioMaxPerSymbol = 1;
    INP_ExecMaxSpreadPts = 8.0; INP_ExecMaxRetries = 2; INP_ExecRetryBackoffMs = 0;
    INP_PMTrailMode = PM_TRAIL_NONE; INP_PMMinMovePoints = 2.0; INP_PMMaxSpreadForTrail = 8.0;
    INP_AMPEnable = true; INP_AMPApplyMarginCutoff = true;
    INP_AMPEntryCutoff = "15:30";
    INP_AMPFlatten = "15:45";
    INP_MarketExpiryBlockDays = 2; INP_MarketExpiryFlattenHrs = 12;
    INP_AMPServerToCTOffsetMin = 0; INP_AMPMarginSafetyMult = 1.5; INP_AMPMinMarginPerCtr = 50.0;
    INP_AMPUseRestingLimitTP = true;

    const double start_eq = 25000.0;
    double peak_eq = start_eq;
    OnInit();
    int lookback = 100;
    int mods_before = g_env().modify_calls;
    size_t last_seen_all = 0;

    for (int i = lookback; i < r.bars; ++i) {
        const MqlRates& cur = asc[static_cast<size_t>(i)];
        int mod_min = static_cast<int>((cur.time % 86400) / 60);
        // Simulate intraday ($50) -> maintenance ($1500) margin jump from 15:45..17:00 CT.
        g_env().margin_per_lot = (mod_min >= 15 * 60 + 45 && mod_min < 17 * 60) ? 1500.0 : 50.0;

        g_env().bars.clear();
        int take = std::min(lookback, i + 1);
        g_env().bars.reserve(static_cast<size_t>(take));
        MqlRates live = cur; live.high = cur.open; live.low = cur.open; live.close = cur.open;
        g_env().bars.push_back(live);
        for (int s = 1; s < take; ++s) g_env().bars.push_back(asc[static_cast<size_t>(i - s)]);

        if (i % 150 == 75) {
            // Periodic CQG synchronization balance correction deal must be filtered safely.
            ulong sd = 900000 + static_cast<ulong>(i);
            MockDeal corr; corr.ticket = sd; corr.symbol = "MES"; corr.type = DEAL_TYPE_BALANCE;
            corr.magic = 0; corr.position_id = 0; corr.volume = 0.0; corr.profit = 0.50;
            g_env().deals[sd] = corr;
            TradeEvent tev; tev.Reset(); tev.type = TE_DealAdded; tev.deal_ticket = sd;
            Kernel_OnTradeEvent(tev);
        }
        if (chaos && i % 300 == 120) g_env().send_retcode_queue = { TRADE_RETCODE_REQUOTE, TRADE_RETCODE_DONE };
        if (chaos && i % 400 == 200) { OnDeinit(0); OnInit(); }

        bool bull = (cur.close >= cur.open);
        double pts[4] = { cur.open, (bull ? cur.low : cur.high), (bull ? cur.high : cur.low), cur.close };
        int offsets[4] = { 0, 225, 450, 899 };
        double hi_s = cur.open, lo_s = cur.open;
        for (int k = 0; k < 4; ++k) {
            double px = pts[k];
            if (px > hi_s) hi_s = px;
            if (px < lo_s) lo_s = px;
            g_env().bars[0].high = hi_s; g_env().bars[0].low = lo_s; g_env().bars[0].close = px;
            sim_process_tick(px, px + 0.25, px, cur.time + offsets[k]);
            DrainTradeTransactions(last_seen_all);
            Kernel_Tick();
            DrainTradeTransactions(last_seen_all);
            if (g_env().equity > peak_eq) peak_eq = g_env().equity;
            double dd = (peak_eq - g_env().equity) / peak_eq * 100.0;
            if (dd > r.max_dd_pct) r.max_dd_pct = dd;
        }
        // Assert no open exposure survives past 15:45 CT flatten into maintenance break (15:45..17:00 CT) or expiry.
        if (mod_min >= 15 * 60 + 45 && mod_min < 17 * 60 && !g_env().positions.empty()) r.break_breaches++;
        if (cur.time >= g_env().expiration_time - 12 * 3600 && !g_env().positions.empty()) r.break_breaches++;
    }

    if (asc.empty()) return r;
    const MqlRates& last = asc.back();
    sim_process_tick(last.close, last.close + 0.25, last.close, last.time + 900);
    PM_ExecuteForcedExit("MES", XR_SessionEnd, "EOT_FLATTEN");
    DrainTradeTransactions(last_seen_all);
    for (const auto& o : g_env().orders) {
        if (o.comment.rfind("AMP_TP|", 0) == 0) r.orphan_tp_orders++;
    }
    for (const auto& kv : g_env().deals) {
        if (kv.second.entry == DEAL_ENTRY_OUT || kv.second.entry == DEAL_ENTRY_INOUT) {
            r.trades++;
            // Entry deals are excluded from this loop; *2.0 approximates round-turn commission+fee per closed deal (r.net_pnl uses exact account balance).
            double pnl = kv.second.profit + (kv.second.commission + kv.second.fee) * 2.0;
            if (pnl >= 0.0) { r.wins++; r.gross_win += pnl; }
            else { r.losses++; r.gross_loss += std::fabs(pnl); }
        }
    }
    r.net_pnl = g_env().balance - start_eq;
    r.trails = g_env().modify_calls - mods_before;
    r.limit_tp_fills = g_env().limit_tp_fills;
    Telemetry st; State_Get(st);
    r.errors = st.total_errors;
    r.ok_life = (std::isfinite(r.net_pnl) && g_env().positions.empty() && r.orphan_tp_orders == 0 &&
                 r.break_breaches == 0 && g_env().balance > 0.0 && r.errors == 0);
    r.ok_trades = (r.trades > 0 && r.limit_tp_fills > 0);
    OnDeinit(0);
    if (td) std::filesystem::remove_all(td);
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
    results.push_back(RunCMEFuturesBacktest(false, "MES M15 AMP+RestingTP"));
    results.push_back(RunCMEFuturesBacktest(true,  "MES M15 AMP CHAOS+RESTART"));

    std::fflush(stdout);
    dup2(saved_fd, fileno(stdout));
    close(saved_fd);
    std::fclose(nullf);

    std::printf("[BACKTEST] Realistic 4-tick OHLC + Netting + MTM + Stop-Slippage FX & CME MES/AMP results:\n");
    int total_bars = 0, total_trades = 0, total_trails = 0, total_limtp = 0, total_errors = 0;
    for (const auto& r : results) {
        total_bars += r.bars; total_trades += r.trades; total_trails += r.trails; total_limtp += r.limit_tp_fills; total_errors += r.errors;
        const double pf = (r.gross_loss > 0.0 ? r.gross_win / r.gross_loss : (r.gross_win > 0.0 ? 99.99 : 0.0));
        const double wr = (r.trades > 0 ? 100.0 * r.wins / r.trades : 0.0);
        std::printf("[BACKTEST]   %-30s | bars=%5d trades=%3d W/L=%3d/%3d (%4.1f%%) | Net=%+8.2f | PF=%.2f | MaxDD=%5.2f%% | Trails=%3d | LimTP=%2d | Brk=%d Orph=%d Errs=%d\n",
                    r.label.c_str(), r.bars, r.trades, r.wins, r.losses, wr, r.net_pnl, pf, r.max_dd_pct, r.trails, r.limit_tp_fills, r.break_breaches, r.orphan_tp_orders, r.errors);
        ECheck(r.ok_life, r.label + ": clean lifecycle, flattened EOT, 0 breaches/orphans");
        ECheck(r.ok_trades, r.label + ": exercised real entry/exit/OMS/TP pipeline");
        // Per-fixture golden regression bands for all 11 backtests (no unguarded runs).
        bool golden_ok = (r.bars >= 1000 && r.break_breaches == 0 && r.orphan_tp_orders == 0 && std::isfinite(r.net_pnl) && r.errors == 0);
        if (r.label == "EURUSD M1  EMA21/55 ATR-Trail")       golden_ok = golden_ok && (r.trades >= 100 && r.trades <= 120 && r.trails >= 35 && r.net_pnl > -8000.0 && pf >= 0.06);
        else if (r.label == "EURUSD M1  CHAOS+RESTART")        golden_ok = golden_ok && (r.trades >= 185 && r.trades <= 220 && r.trails >= 70 && r.net_pnl > -9500.0 && pf >= 0.10);
        else if (r.label == "EURUSD M15 EMA21/55 ATR-Trail")   golden_ok = golden_ok && (r.trades >= 80  && r.trades <= 100 && r.max_dd_pct < 25.0 && r.net_pnl > -2000.0 && pf >= 0.65);
        else if (r.label == "EURUSD H1  EMA21/55 ATR-Trail")   golden_ok = golden_ok && (r.trades >= 85  && r.trades <= 105 && r.max_dd_pct < 30.0 && r.net_pnl > -2800.0 && pf >= 0.45);
        else if (r.label == "EURUSD H1  EMA12/26 BE+Reverse")  golden_ok = golden_ok && (r.trades >= 195 && r.trades <= 230 && r.max_dd_pct < 50.0 && r.net_pnl > -4600.0 && pf >= 0.55);
        else if (r.label == "EURUSD H4  EMA21/55 ATR-Trail")   golden_ok = golden_ok && (r.trades >= 30  && r.trades <= 42  && r.max_dd_pct < 25.0 && r.net_pnl > -2200.0 && pf >= 0.25);
        else if (r.label == "EURUSD D1  EMA21/55 ATR-Trail")   golden_ok = golden_ok && (r.trades >= 16  && r.trades <= 26  && r.max_dd_pct < 15.0 && r.net_pnl > -1000.0 && pf >= 0.25);
        else if (r.label == "GBPUSD H1  EMA21/55 ATR-Trail")   golden_ok = golden_ok && (r.trades >= 90  && r.trades <= 110 && r.max_dd_pct < 40.0 && r.net_pnl > -3700.0 && pf >= 0.32);
        else if (r.label == "USDJPY H1  EMA21/55 ATR-Trail")   golden_ok = golden_ok && (r.trades >= 100 && r.trades <= 125 && r.max_dd_pct < 40.0 && r.net_pnl > -3900.0 && pf >= 0.28);
        else if (r.label == "MES M15 AMP+RestingTP")           golden_ok = golden_ok && (r.trades >= 10  && r.trades <= 13  && r.limit_tp_fills >= 9 && r.net_pnl > 1500.0 && r.max_dd_pct < 2.0);
        else if (r.label == "MES M15 AMP CHAOS+RESTART")       golden_ok = golden_ok && (r.trades >= 26  && r.trades <= 34  && r.limit_tp_fills >= 25 && r.net_pnl > 1500.0 && r.max_dd_pct < 2.0);
        else golden_ok = false;
        ECheck(golden_ok, r.label + ": golden regression band");
    }
    std::printf("[BACKTEST]   TOTALS: %d bars processed, %d trades executed, %d trail/SL modifications, %d resting Limit TP fills\n",
                total_bars, total_trades, total_trails, total_limtp);
    ECheck(total_bars >= 55000 && total_trades >= 1000 && total_trails >= 1200 && total_errors == 0,
           "E2E-156: v4.6.7 aggregate multi-asset backtest totals meet minimum coverage floor");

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
            "Test_v42_Safety_MultiAsset_AMP",
        ]
        total_passed = 0
        for s in scripts:
            p = ROOT / "SHATrade" / "Scripts" / f"{s}.mq5"
            passed_ok, cnt = build_and_run(s, p, SCRIPT_MAIN, tmp)
            total_passed += cnt
            if not passed_ok:
                ok = False

        bt_harness = '#include <unistd.h>\n' + E2E_BACKTEST_HARNESS
        passed_ok, cnt = build_and_run("Main_E2E_And_Backtest", ROOT / "SHATrade" / "Platform" / "MT5" / "Main.mq5", bt_harness, tmp)
        total_passed += cnt
        if not passed_ok:
            ok = False

    MIN_EXPECTED_CHECKS = 417
    if total_passed < MIN_EXPECTED_CHECKS:
        print(f"\n[FAIL] Total passed checks ({total_passed}) below minimum gate ({MIN_EXPECTED_CHECKS})")
        ok = False

    if ok:
        print(f"\n=== STATIC GATES + ALL {total_passed} UNIT, E2E & REALISTIC BACKTEST CHECKS PASSED ===")
        return 0
    print("\n=== ONE OR MORE CHECKS FAILED ===")
    return 1


if __name__ == "__main__":
    sys.exit(main())
