#include "ui.h"
#include "appmsg_keys.h"
#include <stdio.h>

struct UiHandle {
  TextLayer *l_name;
  TextLayer *l_pct;
  TextLayer *l_used;
  TextLayer *l_reset;
  TextLayer *l_burn;
  TextLayer *l_banner;
};

static void format_tokens(char *out, size_t cap, uint32_t v) {
  if (v >= 1000000) {
    snprintf(out, cap, "%lu.%01luM", (unsigned long)(v / 1000000),
             (unsigned long)((v / 100000) % 10));
  } else if (v >= 1000) {
    snprintf(out, cap, "%luk", (unsigned long)(v / 1000));
  } else {
    snprintf(out, cap, "%lu", (unsigned long)v);
  }
}

static GColor pct_color(uint8_t pct) {
#ifdef PBL_COLOR
  if (pct == 255) return GColorWhite;
  if (pct >= 95) return GColorRed;
  if (pct >= 80) return GColorOrange;
  if (pct >= 50) return GColorYellow;
  return GColorGreen;
#else
  return GColorWhite;
#endif
}

UiHandle *ui_create(Window *window) {
  UiHandle *h = malloc(sizeof(*h));
  Layer *root = window_get_root_layer(window);
  GRect b = layer_get_bounds(root);

  h->l_name = text_layer_create(GRect(0, 4, b.size.w, 18));
  text_layer_set_font(h->l_name, fonts_get_system_font(FONT_KEY_GOTHIC_14));
  text_layer_set_text_alignment(h->l_name, GTextAlignmentCenter);
  text_layer_set_background_color(h->l_name, GColorClear);
  layer_add_child(root, text_layer_get_layer(h->l_name));

  h->l_pct = text_layer_create(GRect(0, 28, b.size.w, 56));
  text_layer_set_font(h->l_pct, fonts_get_system_font(FONT_KEY_BITHAM_42_BOLD));
  text_layer_set_text_alignment(h->l_pct, GTextAlignmentCenter);
  text_layer_set_background_color(h->l_pct, GColorClear);
  layer_add_child(root, text_layer_get_layer(h->l_pct));

  h->l_used = text_layer_create(GRect(0, 84, b.size.w, 18));
  text_layer_set_font(h->l_used, fonts_get_system_font(FONT_KEY_GOTHIC_14));
  text_layer_set_text_alignment(h->l_used, GTextAlignmentCenter);
  text_layer_set_background_color(h->l_used, GColorClear);
  layer_add_child(root, text_layer_get_layer(h->l_used));

  h->l_reset = text_layer_create(GRect(0, 104, b.size.w, 18));
  text_layer_set_font(h->l_reset, fonts_get_system_font(FONT_KEY_GOTHIC_14));
  text_layer_set_text_alignment(h->l_reset, GTextAlignmentCenter);
  text_layer_set_background_color(h->l_reset, GColorClear);
  layer_add_child(root, text_layer_get_layer(h->l_reset));

  h->l_burn = text_layer_create(GRect(0, 124, b.size.w, 18));
  text_layer_set_font(h->l_burn, fonts_get_system_font(FONT_KEY_GOTHIC_14));
  text_layer_set_text_alignment(h->l_burn, GTextAlignmentCenter);
  text_layer_set_background_color(h->l_burn, GColorClear);
  layer_add_child(root, text_layer_get_layer(h->l_burn));

  h->l_banner = text_layer_create(GRect(0, 148, b.size.w, 18));
  text_layer_set_font(h->l_banner, fonts_get_system_font(FONT_KEY_GOTHIC_14));
  text_layer_set_text_alignment(h->l_banner, GTextAlignmentCenter);
  text_layer_set_background_color(h->l_banner, GColorClear);
  layer_add_child(root, text_layer_get_layer(h->l_banner));

  return h;
}

void ui_destroy(UiHandle *h) {
  text_layer_destroy(h->l_name);
  text_layer_destroy(h->l_pct);
  text_layer_destroy(h->l_used);
  text_layer_destroy(h->l_reset);
  text_layer_destroy(h->l_burn);
  text_layer_destroy(h->l_banner);
  free(h);
}

static char buf_pct[8];
static char buf_used[24];
static char buf_reset[16];
static char buf_burn[24];

void ui_render(UiHandle *h, const UsageModel *m) {
  text_layer_set_text(h->l_name, m->display_name[0] ? m->display_name : "tokenwatch");

  if (m->alert_level == ALERT_LEVEL_DISCONNECTED) {
    text_layer_set_text(h->l_pct, "—");
    text_layer_set_text(h->l_used, "no signal");
    text_layer_set_text(h->l_reset, "");
    text_layer_set_text(h->l_burn, "");
  } else if (m->reset_in_sec == 0 && m->tokens_used == 0) {
    // Idle sentinel (window_start == window_end).
    text_layer_set_text(h->l_pct, "—");
    text_layer_set_text(h->l_used, "idle");
    text_layer_set_text(h->l_reset, "ready");
    text_layer_set_text(h->l_burn, "");
  } else {
    if (m->pct == 255) {
      snprintf(buf_pct, sizeof(buf_pct), "—");
    } else {
      snprintf(buf_pct, sizeof(buf_pct), "%u%%", (unsigned)m->pct);
    }
    text_layer_set_text(h->l_pct, buf_pct);

    char used_s[8], limit_s[8];
    format_tokens(used_s, sizeof(used_s), m->tokens_used);
    if (m->tokens_limit == 0) {
      snprintf(buf_used, sizeof(buf_used), "%s / ?", used_s);
    } else {
      format_tokens(limit_s, sizeof(limit_s), m->tokens_limit);
      const char *prefix = (m->limit_source == LIMIT_SOURCE_INFERRED) ? "~" : "";
      snprintf(buf_used, sizeof(buf_used), "%s / %s%s", used_s, prefix, limit_s);
    }
    text_layer_set_text(h->l_used, buf_used);

    int32_t s = m->reset_in_sec < 0 ? 0 : m->reset_in_sec;
    snprintf(buf_reset, sizeof(buf_reset), "resets %ld:%02ld", (long)(s / 3600), (long)((s / 60) % 60));
    text_layer_set_text(h->l_reset, buf_reset);

    const char *arrow = (m->trend > 0) ? "^" : (m->trend < 0) ? "v" : "-";
    snprintf(buf_burn, sizeof(buf_burn), "%lu t/min %s", (unsigned long)m->burn_rate, arrow);
    text_layer_set_text(h->l_burn, buf_burn);
  }

#ifdef PBL_COLOR
  text_layer_set_text_color(h->l_pct, pct_color(m->pct));
#else
  (void)pct_color(0);
#endif

  text_layer_set_text(h->l_banner, m->banner);
}
