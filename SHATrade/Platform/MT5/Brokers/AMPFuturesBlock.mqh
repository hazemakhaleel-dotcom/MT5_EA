//+------------------------------------------------------------------+
//| AMPFuturesBlock.mqh                                              |
//| Bucket 2 (optional): standalone AMP Futures broker adapter/preset|
//| Native MT5 SL/TP mode (CME Globex schedule, margin safety floor, |
//| and CQG sync-correction deal filtering).                         |
//+------------------------------------------------------------------+
#ifndef PLATFORM_MT5_BROKERS_AMP_MQH
#define PLATFORM_MT5_BROKERS_AMP_MQH

#include "../../../Core/Platform/PlatformContract.mqh"
#include "../../../Core/Kernel/Kernel.types.mqh"

struct AMPFuturesConfig
  {
   bool   enabled;
   bool   apply_margin_cutoff;
   int    entry_cutoff_min;
   int    flatten_min;
   int    cme_break_start_min;
   int    cme_break_end_min;
   int    server_to_ct_offset_min;
   double margin_safety_mult;
   double min_margin_per_contract;
   int    expiry_block_days;
   int    expiry_flatten_hours;

   AMPFuturesConfig()
     {
      Reset();
     }

   void Reset()
     {
      enabled                 = false;
      apply_margin_cutoff     = true;
      entry_cutoff_min        = 930;  // 15:30 CT
      flatten_min             = 945;  // 15:45 CT
      cme_break_start_min     = 960;  // 16:00 CT
      cme_break_end_min       = 1020; // 17:00 CT
      server_to_ct_offset_min = 0;
      margin_safety_mult      = 2.0;
      min_margin_per_contract = 0.0;
      expiry_block_days       = 3;
      expiry_flatten_hours    = 24;
     }
  };

// Filters zero-volume/no-magic/no-position sync deals (CQG balance deals are already filtered by AdapterMT5).
inline bool AMP_IsSyncCorrectionDeal(const DealInfo &info)
  {
   return(info.magic == 0 && info.position_id == 0 && info.volume <= 0.0);
  }

// Applies AMP CME Globex schedule & futures defaults; preserves explicit >0 overrides and -1 explicit opt-out.
inline void AMP_ApplyConfig(KernelConfig &cfg, const AMPFuturesConfig &amp)
  {
   if(!amp.enabled)
      return;

   cfg.asset_class                     = AC_Futures;
   cfg.pm_cfg.trail.trigger_price_mode = TPM_LastOrBidAsk;
   if(cfg.market_cfg.expiry_block_days == 0)
      cfg.market_cfg.expiry_block_days = amp.expiry_block_days;
   else if(cfg.market_cfg.expiry_block_days < 0)
      cfg.market_cfg.expiry_block_days = 0;
   if(cfg.market_cfg.expiry_flatten_hours == 0)
      cfg.market_cfg.expiry_flatten_hours = amp.expiry_flatten_hours;
   else if(cfg.market_cfg.expiry_flatten_hours < 0)
      cfg.market_cfg.expiry_flatten_hours = 0;

   if(amp.apply_margin_cutoff)
     {
      cfg.market_cfg.use_session_filter    = true;
      cfg.market_cfg.session_start_min     = amp.cme_break_end_min;
      cfg.market_cfg.session_end_min       = amp.flatten_min;
      cfg.market_cfg.use_entry_cutoff      = true;
      cfg.market_cfg.entry_cutoff_min      = amp.entry_cutoff_min;
      cfg.market_cfg.use_daily_break       = true;
      cfg.market_cfg.daily_break_start_min = amp.cme_break_start_min;
      cfg.market_cfg.daily_break_end_min   = amp.cme_break_end_min;
      cfg.market_cfg.flatten_friday_only   = false;
      cfg.market_cfg.friday_flatten_min    = -1;
      cfg.market_cfg.session_tz_offset_min = amp.server_to_ct_offset_min;
      cfg.pm_cfg.flatten_on_session_end    = true;
     }

   Kernel_ApplyAssetClassProfile(cfg);
  }

// Lightweight decorator over CPlatformAdapterDecorator overriding only CheckMargin & GetDealInfo.
// Native MT5 SL/TP orders are handled directly by the underlying adapter and OMS.
class CPlatformAdapterAMP : public CPlatformAdapterDecorator
  {
private:
   AMPFuturesConfig m_cfg;

public:
   CPlatformAdapterAMP()
     {
      m_cfg.Reset();
     }

   void Configure(IPlatformAdapter *inner, const AMPFuturesConfig &cfg)
     {
      SetInner(inner);
      m_cfg = cfg;
     }

   void SetConfig(const AMPFuturesConfig &cfg)
     {
      m_cfg = cfg;
     }

   bool CheckMargin(const string symbol, const EntrySide side, const double volume, const double price, double &margin_required)
     {
      margin_required = 0.0;
      if(!HasInner())
         return(false);
      if(!m_inner.CheckMargin(symbol, side, volume, price, margin_required))
         return(false);
      if(m_cfg.enabled)
        {
         const double mult = (m_cfg.margin_safety_mult > 1.0 ? m_cfg.margin_safety_mult : 1.0);
         margin_required *= mult;
         if(m_cfg.min_margin_per_contract > 0.0 && volume > 0.0)
           {
            const double floor_req = m_cfg.min_margin_per_contract * volume;
            if(floor_req > margin_required)
               margin_required = floor_req;
           }
        }
      return(true);
     }

   bool GetDealInfo(const ulong deal_ticket, DealInfo &out)
     {
      out.Reset();
      if(!HasInner())
         return(false);
      if(!m_inner.GetDealInfo(deal_ticket, out))
         return(false);
      if(m_cfg.enabled && AMP_IsSyncCorrectionDeal(out))
        {
         out.Reset();
         return(false);
        }
      return(true);
     }
  };

static CPlatformAdapterAMP g_amp_adapter;

inline void AMP_Unbind()
  {
   if(g_platform_adapter == GetPointer(g_amp_adapter))
     {
      Platform_SetAdapter(g_amp_adapter.Inner());
      g_amp_adapter.ClearInner();
     }
  }

inline void AMP_Bind(const AMPFuturesConfig &amp)
  {
   if(!amp.enabled)
     {
      AMP_Unbind();
      return;
     }
   if(!Platform_HasAdapter())
      return;
   if(g_platform_adapter != GetPointer(g_amp_adapter))
     {
      g_amp_adapter.Configure(g_platform_adapter, amp);
      Platform_SetAdapter(GetPointer(g_amp_adapter));
     }
   else
     {
      g_amp_adapter.SetConfig(amp);
     }
  }

#endif // PLATFORM_MT5_BROKERS_AMP_MQH
