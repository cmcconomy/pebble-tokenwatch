#include <pebble.h>
#include "appmsg_keys.h"
#include "model.h"
#include "ui.h"

static Window     *s_window;
static UiHandle   *s_ui;
static UsageModel  s_model;
static uint8_t     s_last_alert = ALERT_LEVEL_OK;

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
