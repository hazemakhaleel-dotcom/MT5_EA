//+------------------------------------------------------------------+
//| TSB.persistence.mqh                                              |
//| Platform-neutral key-value state persistence port (IStateStore)  |
//+------------------------------------------------------------------+
#ifndef TSB_PERSISTENCE_MQH
#define TSB_PERSISTENCE_MQH

#include "TSB.util.mqh"

interface IStateStore
  {
   bool Save(const string key, const string payload);
   bool Load(const string key, string &payload);
   bool Remove(const string key);
   bool Exists(const string key);
  };

static IStateStore *g_state_store = NULL;

inline void StateStore_Set(IStateStore *store)
  {
   g_state_store = store;
  }

inline void StateStore_Clear()
  {
   g_state_store = NULL;
  }

inline bool StateStore_HasStore()
  {
   return(g_state_store != NULL && CheckPointer(g_state_store) != POINTER_INVALID);
  }

inline bool StateStore_Save(const string key, const string payload)
  {
   if(!StateStore_HasStore() || key == "")
      return(false);
   return(g_state_store.Save(key, payload));
  }

inline bool StateStore_Load(const string key, string &payload)
  {
   payload = "";
   if(!StateStore_HasStore() || key == "")
      return(false);
   return(g_state_store.Load(key, payload));
  }

inline bool StateStore_Remove(const string key)
  {
   if(!StateStore_HasStore() || key == "")
      return(false);
   return(g_state_store.Remove(key));
  }

inline bool StateStore_Exists(const string key)
  {
   if(!StateStore_HasStore() || key == "")
      return(false);
   return(g_state_store.Exists(key));
  }

inline string StateStore_MakeKey(const string symbol, const ulong magic_base)
  {
   return(StringFormat("shatrade_%s_%llu", TSB::SanitizeKey(symbol), magic_base));
  }

inline string StateStore_MakeKey(const string symbol, const ulong magic_base, const string account_id)
  {
   if(account_id == "")
      return(StateStore_MakeKey(symbol, magic_base));
   const string clean_acct = TSB::SanitizeKey(account_id);
   return(StringFormat("shatrade_%s_%s_%llu", clean_acct, TSB::SanitizeKey(symbol), magic_base));
  }

inline string StateStore_MakeKey(const string symbol, const ulong magic_base, const string account_id, const string instance_id)
  {
   const string base = StateStore_MakeKey(symbol, magic_base, account_id);
   if(instance_id == "")
      return(base);
   const string clean_inst = TSB::SanitizeKey(instance_id);
   return(base + "_" + clean_inst);
  }

// Canonical 32-bit FNV-1a checksum shared across Kernel and AMP state persistence.
inline uint TSB_FNV1a(const string text)
  {
   uint h = 2166136261U;
   const int n = StringLen(text);
   for(int i = 0; i < n; ++i)
     {
      h ^= (uint)StringGetCharacter(text, i);
      h *= 16777619U;
     }
   return(h);
  }

#endif // TSB_PERSISTENCE_MQH
