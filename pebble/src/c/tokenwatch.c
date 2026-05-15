#include <pebble.h>
#include "appmsg_keys.h"
#include "model.h"
#include "ui.h"

static Window     *s_window;
static UiHandle   *s_ui;
static UsageModel  s_model;
static uint8_t     s_last_alert = ALERT_LEVEL_OK;

// AppGlance: the launcher quick-info slot. Published on every snapshot
// whose alert_level is not disconnected. Persists in the launcher after
// the app exits, until expiration_time or the next refresh.
static char s_glance_subtitle[64];

static void glance_reload_callback(AppGlanceReloadSession *session,
                                   size_t limit, void *context) {
  if (limit < 1) return;
  const UsageModel *m = (const UsageModel *)context;

  if (m->reset_in_sec == 0 && m->tokens_used == 0) {
    snprintf(s_glance_subtitle, sizeof(s_glance_subtitle), "Idle");
  } else if (m->pct == 255) {
    snprintf(s_glance_subtitle, sizeof(s_glance_subtitle),
             "%lu tokens used", (unsigned long)m->tokens_used);
  } else {
    long h = m->reset_in_sec / 3600;
    long mm = (m->reset_in_sec / 60) % 60;
    if (h > 0) {
      snprintf(s_glance_subtitle, sizeof(s_glance_subtitle),
               "%u%% • %ldh%02ldm left", (unsigned)m->pct, h, mm);
    } else {
      snprintf(s_glance_subtitle, sizeof(s_glance_subtitle),
               "%u%% • %ldm left", (unsigned)m->pct, mm);
    }
  }

  time_t now = time(NULL);
  time_t expires = (m->reset_in_sec > 0) ? (now + m->reset_in_sec) : (now + 3600);

  const AppGlanceSlice slice = {
    .layout = {
      .subtitle_template_string = s_glance_subtitle,
      // icon left at 0 = default app icon
    },
    .expiration_time = expires,
  };
  app_glance_add_slice(session, slice);
}

static void publish_glance(void) {
  if (!s_model.has_data) return;
  if (s_model.alert_level == ALERT_LEVEL_DISCONNECTED) return;
  app_glance_reload(glance_reload_callback, &s_model);
}

static void vibe_for_level(uint8_t level) {
  if (level <= ALERT_LEVEL_OK || level == ALERT_LEVEL_DISCONNECTED) return;
  if (level == ALERT_LEVEL_INFO) {
    static const uint32_t segments[] = { 80 };
    VibePattern p = { .durations = segments, .num_segments = 1 };
    vibes_enqueue_custom_pattern(p);
  } else if (level == ALERT_LEVEL_WARN) {
    static const uint32_t segments[] = { 80, 80, 80 };
    VibePattern p = { .durations = segments, .num_segments = 3 };
    vibes_enqueue_custom_pattern(p);
  } else { // CRITICAL
    static const uint32_t segments[] = { 150, 80, 150, 80, 150 };
    VibePattern p = { .durations = segments, .num_segments = 5 };
    vibes_enqueue_custom_pattern(p);
  }
}

static void inbox_received(DictionaryIterator *iter, void *ctx) {
  model_apply_dict(&s_model, iter);
  ui_render(s_ui, &s_model);
  publish_glance();
  // Vibrate only on alert-level *transition* upward.
  if (s_model.alert_level > s_last_alert &&
      s_model.alert_level != ALERT_LEVEL_DISCONNECTED &&
      s_model.alert_level != ALERT_LEVEL_OK) {
    vibe_for_level(s_model.alert_level);
  }
  s_last_alert = s_model.alert_level;
}

static void inbox_dropped(AppMessageResult reason, void *ctx) {
  APP_LOG(APP_LOG_LEVEL_WARNING, "inbox dropped: %d", reason);
}

static void window_load(Window *w) {
  window_set_background_color(w, GColorBlack);
  s_ui = ui_create(w);
  model_init(&s_model);
  ui_render(s_ui, &s_model);
}

static void window_unload(Window *w) {
  ui_destroy(s_ui);
}

static void init(void) {
  s_window = window_create();
  window_set_window_handlers(s_window, (WindowHandlers){
    .load = window_load,
    .unload = window_unload,
  });
  app_message_register_inbox_received(inbox_received);
  app_message_register_inbox_dropped(inbox_dropped);
  app_message_open(1024, 256);
  window_stack_push(s_window, true);
}

static void deinit(void) {
  window_destroy(s_window);
}

int main(void) {
  init();
  app_event_loop();
  deinit();
}
