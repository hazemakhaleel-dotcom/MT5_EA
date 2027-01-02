void ProbeOne(int h, string root, string sym) {
  if (!SymbolSelect(sym, true)) {
    FileWriteString(h, root + "," + sym + ",SELECT_FAIL\n");
    return;
  }
  Sleep(250);
  int digits = (int)SymbolInfoInteger(sym, SYMBOL_DIGITS);
  double point = SymbolInfoDouble(sym, SYMBOL_POINT);
  double tick_size = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_SIZE);
  double tick_val = SymbolInfoDouble(sym, SYMBOL_TRADE_TICK_VALUE);
  double dpp = (tick_size > 0.0) ? (tick_val / tick_size) : 0.0;
  double csize = SymbolInfoDouble(sym, SYMBOL_TRADE_CONTRACT_SIZE);
  double m_init = SymbolInfoDouble(sym, SYMBOL_MARGIN_INITIAL);
  double m_maint = SymbolInfoDouble(sym, SYMBOL_MARGIN_MAINTENANCE);
  int tmode = (int)SymbolInfoInteger(sym, SYMBOL_TRADE_MODE);
  int sp_cur = (int)SymbolInfoInteger(sym, SYMBOL_SPREAD);
  double sample_c = 0.0;
  MqlRates r[];
  int got = -1;
  for (int k = 0; k < 6; k++) {
    got = CopyRates(sym, PERIOD_M1, 0, 500, r);
    if (got > 0) break;
    Sleep(300);
  }
  int med_sp = 0;
  if (got > 0) {
    sample_c = r[got - 1].close;
    int sps[];
    ArrayResize(sps, got);
    for (int i = 0; i < got; i++) sps[i] = r[i].spread;
    ArraySort(sps);
    med_sp = sps[got / 2];
  }
  string line = root + "," + sym + ","
    + IntegerToString(digits) + ","
    + DoubleToString(point, 10) + ","
    + DoubleToString(tick_size, 10) + ","
    + DoubleToString(tick_val, 6) + ","
    + DoubleToString(dpp, 4) + ","
    + DoubleToString(csize, 4) + ","
    + DoubleToString(m_init, 2) + ","
    + DoubleToString(m_maint, 2) + ","
    + IntegerToString(tmode) + ","
    + DoubleToString(sample_c, 8) + ","
    + IntegerToString(got) + ","
    + IntegerToString(med_sp) + ","
    + IntegerToString(sp_cur) + "\n";
  FileWriteString(h, line);
  Print("PROBE ", line);
}

void OnStart() {
  int h = FileOpen("specs_probe13.csv", FILE_WRITE|FILE_TXT|FILE_ANSI);
  FileWriteString(h, "root,sym,digits,point,tick_size,tick_value,dpp,contract_size,margin_init,margin_maint,trade_mode,sample_close,recent_m1_bars,med_sp_pts,cur_sp_pts\n");
  string roots[] = {"TUA","FVA","TYA","EEU","EJY","M6B","EU6","JY6","BP6","PLE","MGC","SIL"};
  string syms[]  = {"TUAH27","FVAH27","TYAH27","EEUH27","EJYH27","M6BH27","EU6H27","JY6H27","BP6H27","PLEF27","MGCG27","SILH27"};
  // Also fallback lookup if exact contract name differs
  int ntot = SymbolsTotal(false);
  for (int i = 0; i < ArraySize(roots); i++) {
    string s = syms[i];
    if (!SymbolInfoInteger(s, SYMBOL_EXIST)) {
      string best = "";
      for (int j = 0; j < ntot; j++) {
        string cand = SymbolName(j, false);
        if (StringFind(cand, roots[i]) == 0 && StringFind(cand, "27") > 0 && StringLen(cand) <= StringLen(roots[i]) + 3) {
          if (best == "" || cand < best) best = cand;
        }
      }
      if (best != "") s = best;
    }
    ProbeOne(h, roots[i], s);
  }
  FileClose(h);
}
