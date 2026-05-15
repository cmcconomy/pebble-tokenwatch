#include "ui.h"
#include "appmsg_keys.h"
#include <string.h>

struct UiHandle {
  TextLayer    *l_clock;   // top header: "15:30  May 15"
  Layer        *l_sep;     // 1px separator under header
  BitmapLayer  *l_icon;    // provider icon (PNG bitmap) left of pct
  GBitmap      *icon_bmp;  // owned; reloaded when provider changes
  char          icon_provider_id[32];  // tracks which icon is currently loaded
  TextLayer    *l_pct;     // big percent glyph
  Layer        *l_bar;     // 3px progress bar under pct
  TextLayer    *l_used;
  TextLayer    *l_reset;
  TextLayer    *l_burn;
  TextLayer    *l_banner;
};

// Bar state. update_proc reads this; ui_render writes it then marks dirty.
static uint8_t s_bar_pct = 255;  // 255 = unknown / no fill

static void set_icon_for_provider(UiHandle *h, const char *provider_id);

// Provider → bitmap resource. Add new entries here when adding providers.
// The empty provider_id is the fallback (used when no provider has reported).
static uint32_t icon_resource_for(const char *provider_id) {
  if (provider_id && strcmp(provider_id, "claude-code") == 0) {
    return RESOURCE_ID_ICON_CLAUDE_CODE;
  }
  return RESOURCE_ID_ICON_CLAUDE_CODE;  // fallback until more providers ship
}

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

// 1px horizontal separator line.
static void sep_update_proc(Layer *layer, GContext *ctx) {
  GRect b = layer_get_bounds(layer);
  graphics_context_set_stroke_color(ctx, GColorWhite);
  graphics_draw_line(ctx, GPoint(0, 0), GPoint(b.size.w - 1, 0));
}

// 3px progress bar.
static void bar_update_proc(Layer *layer, GContext *ctx) {
  GRect b = layer_get_bounds(layer);
  GColor stroke = pct_color(s_bar_pct);
  graphics_context_set_stroke_color(ctx, stroke);
  graphics_draw_line(ctx, GPoint(0, 0), GPoint(b.size.w - 1, 0));
  graphics_draw_line(ctx, GPoint(0, b.size.h - 1), GPoint(b.size.w - 1, b.size.h - 1));
  if (s_bar_pct != 255 && b.size.h >= 3) {
    int fill_w = (b.size.w * s_bar_pct) / 100;
    if (fill_w > 0) {
      graphics_draw_line(ctx, GPoint(0, 1), GPoint(fill_w - 1, 1));
    }
  }
}

// Proportional layout. Vertical percentages of the unobstructed window height.
typedef struct { int y_pct; int h_pct; const char *font; } RowSpec;

static const RowSpec ROW_CLOCK  = {  1, 10, FONT_KEY_GOTHIC_14 };
static const RowSpec ROW_PCT    = { 15, 31, FONT_KEY_BITHAM_42_BOLD };
static const RowSpec ROW_USED   = { 50, 11, FONT_KEY_GOTHIC_18 };
static const RowSpec ROW_RESET  = { 62, 11, FONT_KEY_GOTHIC_18 };
static const RowSpec ROW_BURN   = { 74, 11, FONT_KEY_GOTHIC_18 };
static const RowSpec ROW_BANNER = { 86, 12, FONT_KEY_GOTHIC_18 };

static int pct_of(int total, int p) { return (total * p) / 100; }

static TextLayer *make_text_row(Layer *root, GRect bounds, RowSpec spec,
                                int x_offset, int width) {
  int y = bounds.origin.y + pct_of(bounds.size.h, spec.y_pct);
  int h = pct_of(bounds.size.h, spec.h_pct);
  TextLayer *t = text_layer_create(GRect(bounds.origin.x + x_offset, y, width, h));
  text_layer_set_font(t, fonts_get_system_font(spec.font));
  text_layer_set_text_alignment(t, GTextAlignmentCenter);
  text_layer_set_background_color(t, GColorClear);
  text_layer_set_text_color(t, GColorWhite);
  layer_add_child(root, text_layer_get_layer(t));
  return t;
}

UiHandle *ui_create(Window *window) {
  UiHandle *h = malloc(sizeof(*h));
  Layer *root = window_get_root_layer(window);
  GRect b = layer_get_unobstructed_bounds(root);

  // Top header: clock + date, full width.
  h->l_clock = make_text_row(root, b, ROW_CLOCK, 0, b.size.w);

  // 1px separator just below the clock row.
  int sep_y = b.origin.y + pct_of(b.size.h, ROW_CLOCK.y_pct + ROW_CLOCK.h_pct + 1);
  h->l_sep = layer_create(GRect(b.origin.x + 4, sep_y, b.size.w - 8, 1));
  layer_set_update_proc(h->l_sep, sep_update_proc);
  layer_add_child(root, h->l_sep);

  // Icon: square BitmapLayer, left of the PCT row, vertically centered with
  // the big percent glyph. Bitmap is loaded lazily based on provider_id.
  int pct_y = b.origin.y + pct_of(b.size.h, ROW_PCT.y_pct);
  int pct_h = pct_of(b.size.h, ROW_PCT.h_pct);
  int icon_size = pct_h * 80 / 100;
  if (icon_size > 36) icon_size = 36;
  int icon_x = b.origin.x + 6;
  int icon_y = pct_y + (pct_h - icon_size) / 2;
  h->l_icon = bitmap_layer_create(GRect(icon_x, icon_y, icon_size, icon_size));
  bitmap_layer_set_background_color(h->l_icon, GColorClear);
  bitmap_layer_set_compositing_mode(h->l_icon, GCompOpSet);
  bitmap_layer_set_alignment(h->l_icon, GAlignCenter);
  h->icon_bmp = NULL;
  h->icon_provider_id[0] = '\0';
  layer_add_child(root, bitmap_layer_get_layer(h->l_icon));

  // PCT TextLayer: from right of icon to right edge.
  int pct_x_off = icon_size + 10;
  int pct_w = b.size.w - pct_x_off - 4;
  h->l_pct = make_text_row(root, b, ROW_PCT, pct_x_off, pct_w);

  // 3px progress bar spans full width, just under the PCT row.
  int bar_y = b.origin.y + pct_of(b.size.h, ROW_PCT.y_pct + ROW_PCT.h_pct + 1);
  h->l_bar = layer_create(GRect(b.origin.x, bar_y, b.size.w, 3));
  layer_set_update_proc(h->l_bar, bar_update_proc);
  layer_add_child(root, h->l_bar);

  h->l_used   = make_text_row(root, b, ROW_USED, 0, b.size.w);
  h->l_reset  = make_text_row(root, b, ROW_RESET, 0, b.size.w);
  h->l_burn   = make_text_row(root, b, ROW_BURN, 0, b.size.w);
  h->l_banner = make_text_row(root, b, ROW_BANNER, 0, b.size.w);
  // Load the fallback icon so something shows before the first message lands.
  set_icon_for_provider(h, "claude-code");
  return h;
}

void ui_destroy(UiHandle *h) {
  text_layer_destroy(h->l_clock);
  layer_destroy(h->l_sep);
  bitmap_layer_destroy(h->l_icon);
  if (h->icon_bmp) gbitmap_destroy(h->icon_bmp);
  text_layer_destroy(h->l_pct);
  layer_destroy(h->l_bar);
  text_layer_destroy(h->l_used);
  text_layer_destroy(h->l_reset);
  text_layer_destroy(h->l_burn);
  text_layer_destroy(h->l_banner);
  free(h);
}

// Load the icon for `provider_id` if it differs from what's currently loaded.
// Reuses an existing bitmap when the provider hasn't changed.
static void set_icon_for_provider(UiHandle *h, const char *provider_id) {
  const char *id = provider_id ? provider_id : "";
  if (strcmp(h->icon_provider_id, id) == 0 && h->icon_bmp) {
    return;  // already correct
  }
  if (h->icon_bmp) {
    bitmap_layer_set_bitmap(h->l_icon, NULL);
    gbitmap_destroy(h->icon_bmp);
    h->icon_bmp = NULL;
  }
  h->icon_bmp = gbitmap_create_with_resource(icon_resource_for(id));
  if (h->icon_bmp) {
    bitmap_layer_set_bitmap(h->l_icon, h->icon_bmp);
  }
  strncpy(h->icon_provider_id, id, sizeof(h->icon_provider_id) - 1);
  h->icon_provider_id[sizeof(h->icon_provider_id) - 1] = '\0';
}

static char buf_clock[24];
static char buf_pct[8];
static char buf_used[24];
static char buf_reset[24];
static char buf_burn[24];

void ui_update_clock(UiHandle *h, struct tm *t) {
  char timepart[8];
  char datepart[10];
  if (clock_is_24h_style()) {
    strftime(timepart, sizeof(timepart), "%H:%M", t);
  } else {
    strftime(timepart, sizeof(timepart), "%l:%M%p", t);
  }
  strftime(datepart, sizeof(datepart), "%b %e", t);
  snprintf(buf_clock, sizeof(buf_clock), "%s  %s", timepart, datepart);
  text_layer_set_text(h->l_clock, buf_clock);
}

void ui_render(UiHandle *h, const UsageModel *m) {
  if (m->alert_level == ALERT_LEVEL_DISCONNECTED) {
    text_layer_set_text(h->l_pct, "--");
    text_layer_set_text(h->l_used, "no signal");
    text_layer_set_text(h->l_reset, "");
    text_layer_set_text(h->l_burn, "");
  } else if (m->reset_in_sec == 0 && m->tokens_used == 0) {
    text_layer_set_text(h->l_pct, "--");
    text_layer_set_text(h->l_used, "idle");
    text_layer_set_text(h->l_reset, "ready");
    text_layer_set_text(h->l_burn, "");
  } else {
    if (m->pct == 255) {
      snprintf(buf_pct, sizeof(buf_pct), "--");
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
    time_t end_unix = time(NULL) + s;
    struct tm *end_local = localtime(&end_unix);
    char timebuf[12];
    if (clock_is_24h_style()) {
      strftime(timebuf, sizeof(timebuf), "%H:%M", end_local);
    } else {
      strftime(timebuf, sizeof(timebuf), "%l:%M%p", end_local);
    }
    snprintf(buf_reset, sizeof(buf_reset), "resets @ %s", timebuf);
    text_layer_set_text(h->l_reset, buf_reset);

    const char *arrow = (m->trend > 0) ? "^" : (m->trend < 0) ? "v" : "-";
    char rate_s[8];
    format_tokens(rate_s, sizeof(rate_s), m->burn_rate);
    snprintf(buf_burn, sizeof(buf_burn), "%s t/min %s", rate_s, arrow);
    text_layer_set_text(h->l_burn, buf_burn);
  }

#ifdef PBL_COLOR
  text_layer_set_text_color(h->l_pct, pct_color(m->pct));
#endif

  if (m->alert_level == ALERT_LEVEL_DISCONNECTED ||
      (m->reset_in_sec == 0 && m->tokens_used == 0)) {
    s_bar_pct = 255;
  } else {
    s_bar_pct = m->pct;
  }
  layer_mark_dirty(h->l_bar);

  set_icon_for_provider(h, m->provider_id);
  text_layer_set_text(h->l_banner, m->banner);
}
