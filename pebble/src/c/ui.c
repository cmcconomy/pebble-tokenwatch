#include "ui.h"
#include "appmsg_keys.h"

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

// Proportional layout: six rows scaled to the unobstructed window height.
// Y offsets are expressed as percentages so the layout adapts to every
// supported screen (144x168 .. 260x260) and shrinks when the system shows
// a Quick View / notification overlay.
typedef struct { int y_pct; int h_pct; const char *font; } RowSpec;

static const RowSpec ROW_NAME   = {  2, 12, FONT_KEY_GOTHIC_18 };
static const RowSpec ROW_PCT    = { 16, 30, FONT_KEY_BITHAM_42_BOLD };
static const RowSpec ROW_USED   = { 50, 11, FONT_KEY_GOTHIC_18 };
static const RowSpec ROW_RESET  = { 62, 11, FONT_KEY_GOTHIC_18 };
static const RowSpec ROW_BURN   = { 74, 11, FONT_KEY_GOTHIC_18 };
static const RowSpec ROW_BANNER = { 86, 12, FONT_KEY_GOTHIC_18 };

static TextLayer *make_row(Layer *root, GRect bounds, RowSpec spec) {
  int y = bounds.origin.y + (bounds.size.h * spec.y_pct) / 100;
  int h = (bounds.size.h * spec.h_pct) / 100;
  TextLayer *t = text_layer_create(GRect(bounds.origin.x, y, bounds.size.w, h));
  text_layer_set_font(t, fonts_get_system_font(spec.font));
  text_layer_set_text_alignment(t, GTextAlignmentCenter);
  text_layer_set_background_color(t, GColorClear);
  // GColorWhite resolves to the only non-background color on monochrome
  // hardware (e.g. flint), and to white on color hardware. MUST be set
  // unconditionally — without it the default is GColorBlack, which on
  // our black window background renders as an invisible black-on-black.
  text_layer_set_text_color(t, GColorWhite);
  layer_add_child(root, text_layer_get_layer(t));
  return t;
}

UiHandle *ui_create(Window *window) {
  UiHandle *h = malloc(sizeof(*h));
  Layer *root = window_get_root_layer(window);
  GRect b = layer_get_unobstructed_bounds(root);

  h->l_name   = make_row(root, b, ROW_NAME);
  h->l_pct    = make_row(root, b, ROW_PCT);
  h->l_used   = make_row(root, b, ROW_USED);
  h->l_reset  = make_row(root, b, ROW_RESET);
  h->l_burn   = make_row(root, b, ROW_BURN);
  h->l_banner = make_row(root, b, ROW_BANNER);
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
    snprintf(buf_reset, sizeof(buf_reset), "resets %ld:%02ld", (long)(s / 3600), (long)((s / 60) % 60));
    text_layer_set_text(h->l_reset, buf_reset);

    const char *arrow = (m->trend > 0) ? "^" : (m->trend < 0) ? "v" : "-";
    char rate_s[8];
    format_tokens(rate_s, sizeof(rate_s), m->burn_rate);
    snprintf(buf_burn, sizeof(buf_burn), "%s t/min %s", rate_s, arrow);
    text_layer_set_text(h->l_burn, buf_burn);
  }

#ifdef PBL_COLOR
  text_layer_set_text_color(h->l_pct, pct_color(m->pct));
#else
  (void)pct_color(0);
#endif

  text_layer_set_text(h->l_banner, m->banner);
}
