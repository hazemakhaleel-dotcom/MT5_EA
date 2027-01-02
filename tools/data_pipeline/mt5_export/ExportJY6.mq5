bool MatchQuarterly(string s, string root) {
  int rl = StringLen(root);
  int sl = StringLen(s);
  if (sl != rl + 2 && sl != rl + 3) return false;
  if (StringFind(s, root) != 0) return false;
  ushort mc = StringGetCharacter(s, rl);
  if (mc != 'H' && mc != 'M' && mc != 'U' && mc != 'Z') return false;
  for (int i = rl + 1; i < sl; i++) {
    ushort ch = StringGetCharacter(s, i);
    if (ch < '0' || ch > '9') return false;
  }
  return true;
}

void ExportContract(string root, string s) {
  string path = "export\\" + root + "\\" + s + "_M1.csv";
  if (FileIsExist(path)) {
    int chk = FileOpen(path, FILE_READ|FILE_BIN);
    if (chk != INVALID_HANDLE) {
      ulong sz = FileSize(chk);
      FileClose(chk);
      if (sz > 10000) return;
    }
  }
  if (!SymbolSelect(s, true)) return;
  int rl = StringLen(root);
  string code = StringSubstr(s, rl);
  string ml = StringSubstr(code, 0, 1);
  int yy = (int)StringToInteger(StringSubstr(code, 1));
  int yr = (StringLen(code) == 2) ? (2010 + yy) : (2000 + yy);
  int mo = (ml == "H") ? 3 : (ml == "M") ? 6 : (ml == "U") ? 9 : 12;

  MqlDateTime dt; ZeroMemory(dt);
  dt.year = yr; dt.mon = mo; dt.day = 20;
  datetime now = TimeCurrent();
  datetime t0 = StructToTime(dt) - 86400 * 300;
  if (t0 < D'2016.07.01') t0 = D'2016.07.01';
  datetime tend = StructToTime(dt) + 86400 * 15;
  if (tend > now) tend = now;
  if (t0 >= tend) return;

  int h = FileOpen(path, FILE_WRITE|FILE_TXT|FILE_ANSI);
  if (h == INVALID_HANDLE) return;
  FileWriteString(h, "time,open,high,low,close,tick_volume,real_volume,spread\n");
  long total = 0; datetime chunk = 86400 * 120; datetime last_w = 0;
  string buf = ""; int bcnt = 0;
  for (datetime a = t0; a < tend; a += chunk) {
    datetime b = a + chunk - 60; if (b > tend) b = tend;
    MqlRates r[]; int got = -1;
    for (int k = 0; k < 3; k++) {
      got = CopyRates(s, PERIOD_M1, a, b, r);
      if (got >= 0) break;
      Sleep(150);
    }
    if (got <= 0) continue;
    for (int i = 0; i < got; i++) {
      if (r[i].time <= last_w) continue;
      last_w = r[i].time;
      buf += TimeToString(r[i].time, TIME_DATE|TIME_SECONDS) + ","
          + DoubleToString(r[i].open, 7) + ","
          + DoubleToString(r[i].high, 7) + ","
          + DoubleToString(r[i].low, 7) + ","
          + DoubleToString(r[i].close, 7) + ","
          + IntegerToString(r[i].tick_volume) + ","
          + IntegerToString(r[i].real_volume) + ","
          + IntegerToString(r[i].spread) + "\n";
      bcnt++; total++;
      if (bcnt >= 1000) { FileWriteString(h, buf); buf = ""; bcnt = 0; }
    }
  }
  if (bcnt > 0) FileWriteString(h, buf);
  FileClose(h);
  Print("EXPORTED ", s, " bars=", total);
  if (yr < 2026) SymbolSelect(s, false);
}

void OnStart() {
  uint t0 = GetTickCount();
  int ntot = SymbolsTotal(false), cnt = 0;
  for (int i = 0; i < ntot; i++) {
    string s = SymbolName(i, false);
    if (MatchQuarterly(s, "JY6")) { ExportContract("JY6", s); cnt++; }
  }
  int d = FileOpen("export_jy6_done.txt", FILE_WRITE|FILE_TXT|FILE_ANSI);
  if (d != INVALID_HANDLE) {
    FileWriteString(d, "done contracts=" + IntegerToString(cnt) + " elapsed_s=" + IntegerToString((int)((GetTickCount()-t0)/1000)) + "\n");
    FileClose(d);
  }
}
