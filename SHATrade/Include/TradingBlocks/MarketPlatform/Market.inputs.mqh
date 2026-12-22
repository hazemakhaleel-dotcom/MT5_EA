//+------------------------------------------------------------------+
//| Market.inputs.mqh                                                |
//| Market data cache, staleness, and session window inputs          |
//+------------------------------------------------------------------+
#ifndef MARKET_INPUTS_MQH
#define MARKET_INPUTS_MQH

input group "Market Data & Session"
input int             INP_MarketDefaultBars      = 500;            // Default bars lookback
input ENUM_TIMEFRAMES INP_MarketDefaultTF        = PERIOD_CURRENT; // Default timeframe
input int             INP_MarketMetaCacheSec     = 60;             // Symbol meta cache TTL (sec)
input bool            INP_MarketUseSessionFilter = false;          // Enable custom session hours
input int             INP_MarketSessionStartHour = 0;              // Session start hour (0-23)
input int             INP_MarketSessionEndHour   = 24;             // Session end hour (1-24)
input int             INP_MarketMaxStaleSec      = 120;            // Max tick staleness (sec, 0=off)

#endif // MARKET_INPUTS_MQH
