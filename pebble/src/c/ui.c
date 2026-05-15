#include "ui.h"
#include "appmsg_keys.h"
#include <string.h>

struct UiHandle {
  TextLayer    *l_clock;
  Layer        *l_sep;
  BitmapLayer  *l_icon;
  GBitmap      *icon_bmp;
  char          icon_provider_id[32];
  TextLayer    *l_pct;
  Layer        *l_bar;
  // Below-the-fold (VIEW_TEXT)
  TextLayer    *l_used;
  TextLayer    *l_reset;
  TextLayer    *l_burn;
  // Below-the-fold (VIEW_GRAPHS)
  Layer        *l_burn_graph;        // at-the-instant burn rate sparkline
  Layer        *l_cumulative_graph;  // cumulative tokens_used sparkline
  BitmapLayer  *l_burn_label;        // rotated "NOW" bitmap
  BitmapLayer  *l_cum_label;         // rotated "TOTAL" bitmap
  GBitmap      *bmp_now;
  GBitmap      *bmp_total;
  TextLayer    *l_burn_max;          // small y-max under "NOW"
  TextLayer    *l_cum_max;           // small y-max under "TOTAL"
  // Banner spans both views
  TextLayer    *l_banner;
  ViewMode      view;
};

// Y-axis caps for the two graphs. Both update_procs read these without locking
// because Pebble apps are single-threaded.
static uint32_t s_burn_ymax = 0;  // 0 = autoscale (use history max)
static uint32_t s_cum_ymax  = 0;  // 0 = autoscale; otherwise fixed at tokens_limit

// History ring buffer. Each point is one 1px column in the bar graph;
// 240 points covers a 2-hour window at the default 30s poll cadence and
// fills every screen we target (max graph_w ≈ 210px on gabbro).
// 240 × 8 bytes = 1920 B. Lives in BSS, not heap.
#define HISTORY_CAP 240
typedef struct {
  uint32_t burn_rate;
  uint32_t tokens_used;
} HistoryPoint;
static HistoryPoint s_history[HISTORY_CAP];
static int s_history_count = 0;
static int s_history_head = 0;  // next write slot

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

// Compact integer form: rounds to nearest k or M. Used for graph y-max
// readouts where every pixel of width counts.
static void format_tokens_int(char *out, size_t cap, uint32_t v) {
  if (v >= 1000000) {
    uint32_t r = (v + 500000) / 1000000;
    snprintf(out, cap, "%luM", (unsigned long)r);
  } else if (v >= 1000) {
    uint32_t r = (v + 500) / 1000;
    snprintf(out, cap, "%luk", (unsigned long)r);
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

void ui_push_snapshot(uint32_t burn_rate, uint32_t tokens_used) {
  s_history[s_history_head].burn_rate = burn_rate;
  s_history[s_history_head].tokens_used = tokens_used;
  s_history_head = (s_history_head + 1) % HISTORY_CAP;
  if (s_history_count < HISTORY_CAP) s_history_count++;
}

// Read history in chronological order. i=0 is oldest, i=count-1 is newest.
static HistoryPoint history_at(int i) {
  int tail = (s_history_count < HISTORY_CAP) ? 0 : s_history_head;
  return s_history[(tail + i) % HISTORY_CAP];
}

// Shared sparkline drawer. Takes a getter so we can plot either field.
typedef uint32_t (*HistoryGetter)(HistoryPoint);
static uint32_t get_burn(HistoryPoint p)   { return p.burn_rate; }
static uint32_t get_cum(HistoryPoint p)    { return p.tokens_used; }

// Draw a horizontal dotted line at row y.
static void draw_dotted_hline(GContext *ctx, int x0, int x1, int y) {
  for (int x = x0; x <= x1; x += 2) {
    graphics_draw_pixel(ctx, GPoint(x, y));
  }
}

// Vertical bar graph. Newest point is on the right.
// `fixed_ymax`: if > 0, anchor y-axis at [0, fixed_ymax] and draw a dotted
// reference line at the top; otherwise autoscale from 0 to history peak.
static void draw_bars(GContext *ctx, GRect b, HistoryGetter getter,
                      uint32_t fixed_ymax) {
  graphics_context_set_stroke_color(ctx, GColorWhite);
  graphics_context_set_fill_color(ctx, GColorWhite);
  // Bottom baseline so empty graphs still have structure.
  graphics_draw_line(ctx, GPoint(0, b.size.h - 1), GPoint(b.size.w - 1, b.size.h - 1));

  uint32_t mx;
  if (fixed_ymax > 0) {
    mx = fixed_ymax;
    draw_dotted_hline(ctx, 0, b.size.w - 1, 0);  // limit line at top
  } else {
    if (s_history_count < 1) return;
    mx = 0;
    for (int i = 0; i < s_history_count; i++) {
      uint32_t v = getter(history_at(i));
      if (v > mx) mx = v;
    }
    if (mx == 0) return;
  }

  if (s_history_count < 1) return;

  // Each bar is exactly 1px wide. Newest sample sits at the right edge;
  // each new sample pushes the previous bars one column left. Bars that
  // exceed graph_w columns fall off the left.
  int chart_h = b.size.h - 1;  // leave the baseline row visible
  int visible = (s_history_count > b.size.w) ? b.size.w : s_history_count;
  int start = s_history_count - visible;  // first index we'll plot

  for (int i = start; i < s_history_count; i++) {
    uint32_t v = getter(history_at(i));
    if (v > mx) v = mx;
    int bar_h = (int)((uint64_t)v * chart_h / mx);
    if (bar_h < 1 && v > 0) bar_h = 1;
    int x = b.size.w - (s_history_count - i);  // newest → b.size.w - 1
    int y_top = chart_h - bar_h;
    graphics_fill_rect(ctx, GRect(x, y_top, 1, bar_h), 0, GCornerNone);
  }
}

static void burn_graph_update_proc(Layer *layer, GContext *ctx) {
  draw_bars(ctx, layer_get_bounds(layer), get_burn, s_burn_ymax);
}

static void cumulative_graph_update_proc(Layer *layer, GContext *ctx) {
  draw_bars(ctx, layer_get_bounds(layer), get_cum, s_cum_ymax);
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

// Layout vertical zones (% of unobstructed window height):
//   0–11   clock + battery header   (~11%)
//   12     1px separator
//   13–15  top padding around main area  (3%)
//   15–46  PCT row (icon + big % glyph)  (31%)
//   47–49  3px progress bar
//   50–52  bottom padding around main area (3%, mirrors top)
//   52–84  below-the-fold (graphs or used/reset/burn rows)
//   85–98  banner
static const RowSpec ROW_CLOCK  = {  1, 10, FONT_KEY_GOTHIC_14 };
static const RowSpec ROW_PCT    = { 15, 31, FONT_KEY_BITHAM_42_BOLD };
static const RowSpec ROW_USED   = { 52, 11, FONT_KEY_GOTHIC_18 };
static const RowSpec ROW_RESET  = { 63, 11, FONT_KEY_GOTHIC_18 };
static const RowSpec ROW_BURN   = { 74, 11, FONT_KEY_GOTHIC_18 };
static const RowSpec ROW_BANNER = { 85, 12, FONT_KEY_GOTHIC_18 };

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

  // Below-the-fold layout in graphs view:
  //   [label][----- graph -----][ymax value]
  // Top row: TOTAL (cumulative). Bottom row: NOW (burn rate).
  // Graphs view reclaims the banner's footer space, so graphs_bot extends
  // to the bottom edge (98%). Each graph row is ~22% of the screen height,
  // big enough for the original 13x40 TOTAL label to render without crop.
  int graphs_top = b.origin.y + pct_of(b.size.h, 52);
  int graphs_bot = b.origin.y + pct_of(b.size.h, 98);
  int graphs_h   = graphs_bot - graphs_top;
  int graph_h    = (graphs_h - 4) / 2;
  const int LEFT_PAD  = 2;
  const int RIGHT_PAD = 2;
  const int LABEL_W   = 15;
  const int YMAX_W    = 28;
  int label_x = b.origin.x + LEFT_PAD;
  int graph_x = label_x + LABEL_W + 2;
  int ymax_x  = b.origin.x + b.size.w - RIGHT_PAD - YMAX_W;
  int graph_w = ymax_x - graph_x - 2;
  int top_y    = graphs_top;
  int bottom_y = graphs_top + graph_h + 4;

  // TOTAL graph on top.
  h->l_cumulative_graph = layer_create(GRect(graph_x, top_y, graph_w, graph_h));
  layer_set_update_proc(h->l_cumulative_graph, cumulative_graph_update_proc);
  layer_add_child(root, h->l_cumulative_graph);

  // NOW graph on bottom.
  h->l_burn_graph = layer_create(GRect(graph_x, bottom_y, graph_w, graph_h));
  layer_set_update_proc(h->l_burn_graph, burn_graph_update_proc);
  layer_add_child(root, h->l_burn_graph);

  // Rotated PNG labels.
  h->bmp_now   = gbitmap_create_with_resource(RESOURCE_ID_LABEL_NOW);
  h->bmp_total = gbitmap_create_with_resource(RESOURCE_ID_LABEL_TOTAL);

  h->l_cum_label = bitmap_layer_create(
      GRect(label_x, top_y, LABEL_W, graph_h));
  bitmap_layer_set_background_color(h->l_cum_label, GColorClear);
  bitmap_layer_set_compositing_mode(h->l_cum_label, GCompOpSet);
  bitmap_layer_set_alignment(h->l_cum_label, GAlignBottom);
  bitmap_layer_set_bitmap(h->l_cum_label, h->bmp_total);
  layer_add_child(root, bitmap_layer_get_layer(h->l_cum_label));

  h->l_burn_label = bitmap_layer_create(
      GRect(label_x, bottom_y, LABEL_W, graph_h));
  bitmap_layer_set_background_color(h->l_burn_label, GColorClear);
  bitmap_layer_set_compositing_mode(h->l_burn_label, GCompOpSet);
  bitmap_layer_set_alignment(h->l_burn_label, GAlignBottom);
  bitmap_layer_set_bitmap(h->l_burn_label, h->bmp_now);
  layer_add_child(root, bitmap_layer_get_layer(h->l_burn_label));

  // Y-max readouts: right of the rotated label, vertically centered.
  int ymax_h = 16;
  int cum_ymax_y  = top_y    + (graph_h - ymax_h) / 2;
  int burn_ymax_y = bottom_y + (graph_h - ymax_h) / 2;

  h->l_cum_max = text_layer_create(GRect(ymax_x, cum_ymax_y, YMAX_W, ymax_h));
  text_layer_set_font(h->l_cum_max, fonts_get_system_font(FONT_KEY_GOTHIC_14));
  text_layer_set_text_alignment(h->l_cum_max, GTextAlignmentLeft);
  text_layer_set_background_color(h->l_cum_max, GColorClear);
  text_layer_set_text_color(h->l_cum_max, GColorWhite);
  layer_add_child(root, text_layer_get_layer(h->l_cum_max));

  h->l_burn_max = text_layer_create(GRect(ymax_x, burn_ymax_y, YMAX_W, ymax_h));
  text_layer_set_font(h->l_burn_max, fonts_get_system_font(FONT_KEY_GOTHIC_14));
  text_layer_set_text_alignment(h->l_burn_max, GTextAlignmentLeft);
  text_layer_set_background_color(h->l_burn_max, GColorClear);
  text_layer_set_text_color(h->l_burn_max, GColorWhite);
  layer_add_child(root, text_layer_get_layer(h->l_burn_max));

  // Default view is the graphs dashboard — hide everything text-pane-only.
  layer_set_hidden(text_layer_get_layer(h->l_used),   true);
  layer_set_hidden(text_layer_get_layer(h->l_reset),  true);
  layer_set_hidden(text_layer_get_layer(h->l_burn),   true);
  layer_set_hidden(text_layer_get_layer(h->l_banner), true);
  h->view = VIEW_GRAPHS;

  // Load the fallback icon so something shows before the first message lands.
  set_icon_for_provider(h, "claude-code");
  return h;
}

void ui_set_view(UiHandle *h, ViewMode v) {
  h->view = v;
  bool text_hidden   = (v != VIEW_TEXT);
  bool graphs_hidden = (v != VIEW_GRAPHS);
  layer_set_hidden(text_layer_get_layer(h->l_used),   text_hidden);
  layer_set_hidden(text_layer_get_layer(h->l_reset),  text_hidden);
  layer_set_hidden(text_layer_get_layer(h->l_burn),   text_hidden);
  // Banner only shows in the text pane; in graphs view it'd cover a graph row.
  layer_set_hidden(text_layer_get_layer(h->l_banner), text_hidden);
  layer_set_hidden(h->l_burn_graph,                        graphs_hidden);
  layer_set_hidden(h->l_cumulative_graph,                  graphs_hidden);
  layer_set_hidden(bitmap_layer_get_layer(h->l_burn_label), graphs_hidden);
  layer_set_hidden(bitmap_layer_get_layer(h->l_cum_label),  graphs_hidden);
  layer_set_hidden(text_layer_get_layer(h->l_burn_max),    graphs_hidden);
  layer_set_hidden(text_layer_get_layer(h->l_cum_max),     graphs_hidden);
  if (v == VIEW_GRAPHS) {
    layer_mark_dirty(h->l_burn_graph);
    layer_mark_dirty(h->l_cumulative_graph);
  }
}

ViewMode ui_get_view(const UiHandle *h) {
  return h->view;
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
  layer_destroy(h->l_burn_graph);
  layer_destroy(h->l_cumulative_graph);
  bitmap_layer_destroy(h->l_burn_label);
  bitmap_layer_destroy(h->l_cum_label);
  if (h->bmp_now)   gbitmap_destroy(h->bmp_now);
  if (h->bmp_total) gbitmap_destroy(h->bmp_total);
  text_layer_destroy(h->l_burn_max);
  text_layer_destroy(h->l_cum_max);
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

static char buf_clock[32];
static uint8_t s_battery_pct = 100;  // updated by ui_set_battery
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
  snprintf(buf_clock, sizeof(buf_clock), "%s  %s  B.%u",
           timepart, datepart, (unsigned)s_battery_pct);
  text_layer_set_text(h->l_clock, buf_clock);
}

void ui_set_battery(UiHandle *h, uint8_t pct) {
  s_battery_pct = pct;
  // Repaint the clock string immediately with the new value.
  time_t now = time(NULL);
  ui_update_clock(h, localtime(&now));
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

  // Y-axis settings + readouts for the graphs view.
  // TOTAL: y-max = tokens_limit (fixed; dotted line at top). If the limit is
  //        unknown, fall back to autoscale.
  // NOW: always autoscale; the readout shows the current history max.
  s_cum_ymax = (m->tokens_limit > 0) ? m->tokens_limit : 0;

  static char buf_burn_max[8];
  static char buf_cum_max[8];
  uint32_t burn_peak = 0;
  for (int i = 0; i < s_history_count; i++) {
    uint32_t v = history_at(i).burn_rate;
    if (v > burn_peak) burn_peak = v;
  }
  format_tokens_int(buf_burn_max, sizeof(buf_burn_max), burn_peak);
  text_layer_set_text(h->l_burn_max, buf_burn_max);

  if (s_cum_ymax > 0) {
    format_tokens_int(buf_cum_max, sizeof(buf_cum_max), s_cum_ymax);
  } else {
    uint32_t cum_peak = 0;
    for (int i = 0; i < s_history_count; i++) {
      uint32_t v = history_at(i).tokens_used;
      if (v > cum_peak) cum_peak = v;
    }
    format_tokens_int(buf_cum_max, sizeof(buf_cum_max), cum_peak);
  }
  text_layer_set_text(h->l_cum_max, buf_cum_max);

  if (h->view == VIEW_GRAPHS) {
    layer_mark_dirty(h->l_burn_graph);
    layer_mark_dirty(h->l_cumulative_graph);
  }

  set_icon_for_provider(h, m->provider_id);
  text_layer_set_text(h->l_banner, m->banner);
}
