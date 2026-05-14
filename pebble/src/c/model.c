#include "model.h"
#include "appmsg_keys.h"
#include <string.h>

static void copy_string(char *dst, size_t cap, const char *src) {
  if (!src) { dst[0] = '\0'; return; }
  size_t n = strlen(src);
  if (n >= cap) n = cap - 1;
  memcpy(dst, src, n);
  dst[n] = '\0';
}

void model_init(UsageModel *m) {
  memset(m, 0, sizeof(*m));
  m->pct = 255;
  m->alert_level = ALERT_LEVEL_DISCONNECTED;
  m->trend = 0;
  m->has_data = false;
}

void model_apply_dict(UsageModel *m, DictionaryIterator *iter) {
  Tuple *t;
  if ((t = dict_find(iter, MSG_KEY_PROVIDER_ID)))   copy_string(m->provider_id, TW_STRING_MAX, t->value->cstring);
  if ((t = dict_find(iter, MSG_KEY_DISPLAY_NAME)))  copy_string(m->display_name, TW_STRING_MAX, t->value->cstring);
  if ((t = dict_find(iter, MSG_KEY_PCT)))           m->pct = t->value->uint8;
  if ((t = dict_find(iter, MSG_KEY_TOKENS_USED)))   m->tokens_used = t->value->uint32;
  if ((t = dict_find(iter, MSG_KEY_TOKENS_LIMIT)))  m->tokens_limit = t->value->uint32;
  if ((t = dict_find(iter, MSG_KEY_RESET_IN_SEC)))  m->reset_in_sec = t->value->int32;
  if ((t = dict_find(iter, MSG_KEY_BURN_RATE)))     m->burn_rate = t->value->uint32;
  if ((t = dict_find(iter, MSG_KEY_TREND)))         m->trend = t->value->int8;
  if ((t = dict_find(iter, MSG_KEY_ALERT_LEVEL)))   m->alert_level = t->value->uint8;
  if ((t = dict_find(iter, MSG_KEY_LIMIT_SOURCE)))  m->limit_source = t->value->uint8;
  if ((t = dict_find(iter, MSG_KEY_BANNER)))        copy_string(m->banner, TW_BANNER_MAX, t->value->cstring);
  m->has_data = (m->alert_level != ALERT_LEVEL_DISCONNECTED);
}
