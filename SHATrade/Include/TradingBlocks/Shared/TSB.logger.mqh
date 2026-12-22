//+------------------------------------------------------------------+
//| TSB.logger.mqh                                                   |
//| Structured single-line logger (terminal + optional logs/ CSV)    |
//+------------------------------------------------------------------+
#ifndef TSB_LOGGER_MQH
#define TSB_LOGGER_MQH

#include "TSB.util.mqh"

static string   g_log_run_id  = "INIT";
static int      g_log_handle  = INVALID_HANDLE;
static bool     g_log_to_file = false;
static datetime g_log_now     = 0;

inline void Logger_SetTime(const datetime now)
  {
   if(now > 0)
      g_log_now = now;
  }

inline void Logger_Deinit()
  {
   if(g_log_handle != INVALID_HANDLE)
     {
      FileClose(g_log_handle);
      g_log_handle = INVALID_HANDLE;
     }
   g_log_to_file = false;
  }

inline void Logger_Init(const string run_id, const bool to_file)
  {
   Logger_Deinit();
   g_log_run_id  = (run_id != "" ? run_id : "RUN");
   g_log_to_file = to_file;

   if(to_file)
     {
      FolderCreate("logs");
      const string fname = "logs/SHATrade_" + g_log_run_id + ".csv";
      g_log_handle = FileOpen(fname, FILE_WRITE | FILE_CSV | FILE_ANSI | FILE_SHARE_READ, ',');
      if(g_log_handle != INVALID_HANDLE)
         FileWrite(g_log_handle, "timestamp", "run_id", "event", "details");
      else
         PrintFormat("[SHATrade] LOGGER_FILE_FAIL file=%s err=%d", fname, GetLastError());
     }
  }

inline void Kernel_Log(const string event, const string details = "")
  {
   const string ts = TSB::TimeISO(g_log_now);
   PrintFormat("[SHATrade] ts=%s run=%s ev=%s %s", ts, g_log_run_id, event, details);
   if(g_log_to_file && g_log_handle != INVALID_HANDLE)
     {
      string safe_details = details;
      StringReplace(safe_details, ",", ";");
      FileWrite(g_log_handle, ts, g_log_run_id, event, safe_details);
      FileFlush(g_log_handle);
     }
  }

#endif // TSB_LOGGER_MQH
