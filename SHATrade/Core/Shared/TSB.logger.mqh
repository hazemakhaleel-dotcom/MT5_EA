//+------------------------------------------------------------------+
//| TSB.logger.mqh                                                   |
//| Platform-neutral structured logger routed through ILogSink       |
//+------------------------------------------------------------------+
#ifndef TSB_LOGGER_MQH
#define TSB_LOGGER_MQH

#include "TSB.util.mqh"

interface ILogSink
  {
   bool Open(const string run_id, const bool to_file);
   void Close();
   void Write(const string ts, const string run_id, const string event, const string details);
  };

static ILogSink *g_log_sink   = NULL;
static string    g_log_run_id = "INIT";
static datetime  g_log_now    = 0;

inline void Logger_SetSink(ILogSink *sink)
  {
   if(g_log_sink != NULL && g_log_sink != sink && CheckPointer(g_log_sink) != POINTER_INVALID)
      g_log_sink.Close();
   g_log_sink = sink;
  }

inline void Logger_Deinit()
  {
   if(g_log_sink != NULL && CheckPointer(g_log_sink) != POINTER_INVALID)
      g_log_sink.Close();
   g_log_now = 0;
  }

inline void Logger_ClearSink()
  {
   Logger_Deinit();
   g_log_sink = NULL;
  }

inline void Logger_SetTime(const datetime now)
  {
   if(now > 0)
      g_log_now = now;
  }

inline void Logger_Init(const string run_id, const bool to_file)
  {
   const datetime prev_now = g_log_now;
   Logger_Deinit();
   if(prev_now > 0)
      g_log_now = prev_now;
   g_log_run_id = (run_id != "" ? run_id : "RUN");
   if(g_log_sink != NULL && CheckPointer(g_log_sink) != POINTER_INVALID)
      g_log_sink.Open(g_log_run_id, to_file);
  }

inline void Kernel_Log(const string event, const string details = "")
  {
   if(g_log_sink == NULL || CheckPointer(g_log_sink) == POINTER_INVALID)
      return;
   const string ts = TSB::TimeISO(g_log_now);
   g_log_sink.Write(ts, g_log_run_id, event, details);
  }

#endif // TSB_LOGGER_MQH
