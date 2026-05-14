#pragma once

#include <pebble.h>

#define TW_STRING_MAX 32
#define TW_BANNER_MAX 64

typedef struct {
  char  provider_id[TW_STRING_MAX];
  char  display_name[TW_STRING_MAX];
  uint8_t pct;             // 0..100, 255 = unknown
  uint32_t tokens_used;
  uint32_t tokens_limit;   // 0 = unknown
  int32_t  reset_in_sec;
  uint32_t burn_rate;
  int8_t   trend;          // -1, 0, +1
  uint8_t  alert_level;    // 0..4
  uint8_t  limit_source;   // 0..4
  char     banner[TW_BANNER_MAX];
  bool     has_data;       // false until first frame received
} UsageModel;

void model_init(UsageModel *m);
void model_apply_dict(UsageModel *m, DictionaryIterator *iter);
