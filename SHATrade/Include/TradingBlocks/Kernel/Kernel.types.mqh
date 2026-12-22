//+------------------------------------------------------------------+
//| Kernel.types.mqh                                                 |
//| Runtime Kernel context DTO                                       |
//+------------------------------------------------------------------+
#ifndef KERNEL_TYPES_MQH
#define KERNEL_TYPES_MQH

struct KernelContext
  {
   datetime        now;
   string          symbol;
   ENUM_TIMEFRAMES timeframe;
   bool            is_session_open;
   double          spread;
   string          run_id;
   bool            initialized;

   KernelContext()
     : now(0),
       symbol(""),
       timeframe(PERIOD_CURRENT),
       is_session_open(false),
       spread(0.0),
       run_id(""),
       initialized(false)
     {
     }
  };

#endif // KERNEL_TYPES_MQH
