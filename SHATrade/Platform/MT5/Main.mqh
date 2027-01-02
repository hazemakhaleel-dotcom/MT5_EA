//+------------------------------------------------------------------+
//| Main.mqh                                                         |
//| Bucket 2: MT5 composition root tying Core, Strategies & MT5 port |
//+------------------------------------------------------------------+
#ifndef PLATFORM_MT5_MAIN_MQH
#define PLATFORM_MT5_MAIN_MQH

#include "Inputs.mqh"
#include "AdapterMT5.mqh"
#include "CoordinatorMT5.mqh"
#include "../../Core/Kernel/RuntimeKernel.mqh"
#include "Brokers/AMPFuturesBlock.mqh"
#include "../../Strategies/EMACross/EMACrossStrategy.mqh"
#include "../../Strategies/Common/MaxHoldExit.mqh"
#include "../../Strategies/Common/CompositeStrategy.mqh"
#include "../../Strategies/SixBlock/SixBlockStrategy.mqh"

#endif // PLATFORM_MT5_MAIN_MQH
