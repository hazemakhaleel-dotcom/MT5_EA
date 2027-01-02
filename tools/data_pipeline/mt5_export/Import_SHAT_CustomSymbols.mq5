#property version "1.00"

bool ImportOne(const string custom_sym, const string tmpl_sym, const string csv_rel,
               const string desc, const datetime min_ts, const double price_shift)
  {
   if(!SymbolSelect(tmpl_sym, true))
     {
      PrintFormat("IMP_ERR template select failed: %s", tmpl_sym);
      return false;
     }

   int digits      = (int)SymbolInfoInteger(tmpl_sym, SYMBOL_DIGITS);
   double point    = SymbolInfoDouble(tmpl_sym, SYMBOL_POINT);
   double tick_sz  = SymbolInfoDouble(tmpl_sym, SYMBOL_TRADE_TICK_SIZE);
   double tick_val = SymbolInfoDouble(tmpl_sym, SYMBOL_TRADE_TICK_VALUE);
   double csz      = SymbolInfoDouble(tmpl_sym, SYMBOL_TRADE_CONTRACT_SIZE);
   double vmin     = SymbolInfoDouble(tmpl_sym, SYMBOL_VOLUME_MIN);
   double vstep    = SymbolInfoDouble(tmpl_sym, SYMBOL_VOLUME_STEP);
   double vmax     = SymbolInfoDouble(tmpl_sym, SYMBOL_VOLUME_MAX);
   double minit    = SymbolInfoDouble(tmpl_sym, SYMBOL_MARGIN_INITIAL);
   double mmaint   = SymbolInfoDouble(tmpl_sym, SYMBOL_MARGIN_MAINTENANCE);
   long fill_m     = SymbolInfoInteger(tmpl_sym, SYMBOL_FILLING_MODE);
   long exe_m      = SymbolInfoInteger(tmpl_sym, SYMBOL_TRADE_EXEMODE);

   PrintFormat("SPEC %s (from %s): digits=%d pt=%.6f tick_sz=%.6f tick_val=%.4f csz=%.2f vol=%.0f/%.0f/%.0f margin=%.2f/%.2f fill=%I64d exe=%I64d",
               custom_sym, tmpl_sym, digits, point, tick_sz, tick_val, csz, vmin, vstep, vmax, minit, mmaint, fill_m, exe_m);

   bool is_custom = false;
   if(SymbolExist(custom_sym, is_custom))
     {
      CustomRatesDelete(custom_sym, 0, LONG_MAX);
     }
   else
     {
      if(!CustomSymbolCreate(custom_sym, "SHATrade", tmpl_sym))
        {
         PrintFormat("IMP_ERR CustomSymbolCreate %s failed err=%d", custom_sym, GetLastError());
         return false;
        }
     }

   CustomSymbolSetString(custom_sym, SYMBOL_DESCRIPTION, desc);
   CustomSymbolSetInteger(custom_sym, SYMBOL_TRADE_MODE, SYMBOL_TRADE_MODE_FULL);
   CustomSymbolSetInteger(custom_sym, SYMBOL_START_TIME, 0);
   CustomSymbolSetInteger(custom_sym, SYMBOL_EXPIRATION_TIME, 0);
   CustomSymbolSetInteger(custom_sym, SYMBOL_TRADE_STOPS_LEVEL, 0);
   CustomSymbolSetInteger(custom_sym, SYMBOL_TRADE_FREEZE_LEVEL, 0);
   for(int d = 0; d < 7; ++d)
     {
      ENUM_DAY_OF_WEEK dow = (ENUM_DAY_OF_WEEK)d;
      for(uint idx = 1; idx < 8; ++idx)
        {
         CustomSymbolSetSessionTrade(custom_sym, dow, idx, 0, 0);
         CustomSymbolSetSessionQuote(custom_sym, dow, idx, 0, 0);
        }
      CustomSymbolSetSessionTrade(custom_sym, dow, 0, 0, 86400);
      CustomSymbolSetSessionQuote(custom_sym, dow, 0, 0, 86400);
     }
   SymbolSelect(custom_sym, true);

   int fh = FileOpen(csv_rel, FILE_READ|FILE_TXT|FILE_ANSI);
   if(fh == INVALID_HANDLE)
     {
      PrintFormat("IMP_ERR FileOpen %s failed err=%d", csv_rel, GetLastError());
      return false;
     }

   // Skip header
   if(!FileIsEnding(fh)) FileReadString(fh);

   const int CHUNK = 100000;
   MqlRates batch[];
   ArrayResize(batch, CHUNK);
   int bcnt = 0;
   long total_in = 0, total_added = 0;
   datetime first_t = 0, last_t = 0;
   double min_low = 1e18, max_high = -1e18;

   while(!FileIsEnding(fh))
     {
      string line = FileReadString(fh);
      if(StringLen(line) < 20) continue;
      string cols[];
      int nc = StringSplit(line, ',', cols);
      if(nc < 8) continue;

      string ts_str = cols[0];
      StringReplace(ts_str, "-", ".");
      datetime ts = StringToTime(ts_str);
      if(ts <= 0 || ts < min_ts) continue;

      double o = NormalizeDouble(StringToDouble(cols[1]) + price_shift, digits);
      double h = NormalizeDouble(StringToDouble(cols[2]) + price_shift, digits);
      double l = NormalizeDouble(StringToDouble(cols[3]) + price_shift, digits);
      double c = NormalizeDouble(StringToDouble(cols[4]) + price_shift, digits);
      if(o <= 0.0 || h <= 0.0 || l <= 0.0 || c <= 0.0) continue;
      if(h < MathMax(o, c)) h = MathMax(o, c);
      if(l > MathMin(o, c)) l = MathMin(o, c);

      long tv = StringToInteger(cols[5]);
      long rv = StringToInteger(cols[6]);
      int sp  = (int)StringToInteger(cols[7]);
      if(tv <= 0) tv = (rv > 0 ? rv : 1);
      if(sp < 0) sp = 0;

      batch[bcnt].time        = ts;
      batch[bcnt].open        = o;
      batch[bcnt].high        = h;
      batch[bcnt].low         = l;
      batch[bcnt].close       = c;
      batch[bcnt].tick_volume = tv;
      batch[bcnt].real_volume = rv;
      batch[bcnt].spread      = sp;
      bcnt++;
      total_in++;
      if(first_t == 0) first_t = ts;
      last_t = ts;
      if(l < min_low) min_low = l;
      if(h > max_high) max_high = h;

      if(bcnt == CHUNK)
        {
         int added = CustomRatesUpdate(custom_sym, batch);
         if(added < 0)
           {
            PrintFormat("IMP_ERR CustomRatesUpdate %s failed err=%d", custom_sym, GetLastError());
            FileClose(fh);
            return false;
           }
         total_added += added;
         bcnt = 0;
        }
     }
   FileClose(fh);

   if(bcnt > 0)
     {
      ArrayResize(batch, bcnt);
      int added = CustomRatesUpdate(custom_sym, batch);
      if(added < 0)
        {
         PrintFormat("IMP_ERR CustomRatesUpdate tail %s failed err=%d", custom_sym, GetLastError());
         return false;
        }
      total_added += added;
     }

   MqlRates verify[];
   int m1_cnt = CopyRates(custom_sym, PERIOD_M1, 0, 5000000, verify);
   int d1_cnt = CopyRates(custom_sym, PERIOD_D1, 0, 10000, verify);
   PrintFormat("IMP_OK %s: loaded=%I64d updated=%I64d verified_M1=%d verified_D1=%d [%s..%s] range=[%.4f..%.4f] shift=+%.1f",
               custom_sym, total_in, total_added, m1_cnt, d1_cnt,
               TimeToString(first_t, TIME_DATE), TimeToString(last_t, TIME_DATE),
               min_low, max_high, price_shift);
   return (m1_cnt > 0 && d1_cnt > 0);
  }

void OnStart()
  {
   PrintFormat("=== IMPORT SHAT CUSTOM SYMBOLS START ===");
   int ok = 0;
   if(ImportOne("SHAT_GCE", "GCEG27", "import_shat\\GCE_M1.csv", "SHATrade Back-Adjusted Gold (2016-2026)",             0,                           0.0)) ok++;
   if(ImportOne("SHAT_SIE", "SIEH27", "import_shat\\SIE_M1.csv", "SHATrade Back-Adjusted Silver (2016-2026)",           0,                           0.0)) ok++;
   if(ImportOne("SHAT_CLE", "CLEG27", "import_shat\\CLE_M1.csv", "SHATrade Back-Adjusted WTI Crude (+50 shift, 2020+)", D'2020.05.01 00:00:00',     50.0)) ok++;
   if(ImportOne("SHAT_NGE", "NGEG27", "import_shat\\NGE_M1.csv", "SHATrade Back-Adjusted Natural Gas (2016-2026)",      0,                           0.0)) ok++;
   if(ImportOne("SHAT_CPE", "CPEH27", "import_shat\\CPE_M1.csv", "SHATrade Back-Adjusted Copper (2016-2026)",           0,                           0.0)) ok++;
   if(ImportOne("SHAT_PLE", "PLEF27", "import_shat\\PLE_M1.csv", "SHATrade Back-Adjusted Platinum (2016-2026)",         0,                           0.0)) ok++;
   if(ImportOne("SHAT_ZSE", "ZSEH27", "import_shat\\ZSE_M1.csv", "SHATrade Back-Adjusted Soybeans (2016-2026)",         0,                           0.0)) ok++;
   if(ImportOne("SHAT_ZCE", "ZCEH27", "import_shat\\ZCE_M1.csv", "SHATrade Back-Adjusted Corn (2016-2026)",             0,                           0.0)) ok++;
   PrintFormat("=== IMPORT SHAT CUSTOM SYMBOLS DONE: %d/8 ===", ok);
  }
