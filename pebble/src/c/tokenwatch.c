#include <pebble.h>
#include "appmsg_keys.h"
#include "model.h"
#include "ui.h"

static Window     *s_window;
static UiHandle   *s_ui;
static UsageModel  s_model;
static uint8_t     s_last_alert = ALERT_LEVEL_OK;

static void tick_handler(struct tm *tick_time, TimeUnits units_changed) {
  if (s_ui) ui_update_clock(s_ui, tick_time);
}

static void battery_handler(BatteryChargeState s) {
  if (s_ui) ui_set_battery(s_ui, s.charge_percent);
}

// AppGlance: the launcher quick-info slot. Published on every snapshot
// whose alert_level is not disconnected. Persists in the launcher after
// the app exits, until expiration_time or the next refresh.
static char s_glance_subtitle[64];

static void glance_reload_callback(AppGlanceReloadSession *session,
                                   size_t limit, void *context) {
  APP_LOG(APP_LOG_LEVEL_INFO, "glance callback fired (limit=%zu)", limit);
  if (limit < 1) {
    APP_LOG(APP_LOG_LEVEL_WARNING, "glance limit < 1, skipping");
    return;
  }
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
               "%u%% - %ldh%02ldm left", (unsigned)m->pct, h, mm);
    } else {
      snprintf(s_glance_subtitle, sizeof(s_glance_subtitle),
               "%u%% - %ldm left", (unsigned)m->pct, mm);
    }
  }

  time_t now = time(NULL);
  time_t expires = (m->reset_in_sec > 0) ? (now + m->reset_in_sec) : (now + 3600);

  APP_LOG(APP_LOG_LEVEL_INFO,
          "glance subtitle='%s' now=%ld expires=%ld delta=%ld",
          s_glance_subtitle, (long)now, (long)expires, (long)(expires - now));

  const AppGlanceSlice slice = {
    .layout = {
      .icon = APP_GLANCE_SLICE_DEFAULT_ICON,
      .subtitle_template_string = s_glance_subtitle,
    },
    .expiration_time = expires,
  };
  const AppGlanceResult r = app_glance_add_slice(session, slice);
  APP_LOG(APP_LOG_LEVEL_INFO, "app_glance_add_slice returned %d", (int)r);
}

static void publish_glance(void) {
  if (!s_model.has_data) {
    APP_LOG(APP_LOG_LEVEL_INFO, "publish_glance: !has_data, skipping");
    return;
  }
  if (s_model.alert_level == ALERT_LEVEL_DISCONNECTED) {
    APP_LOG(APP_LOG_LEVEL_INFO, "publish_glance: disconnected, skipping");
    return;
  }
  APP_LOG(APP_LOG_LEVEL_INFO, "publish_glance: invoking app_glance_reload");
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
  // Record this snapshot in the graph history *before* rendering, so the
  // graphs view sees the new point as soon as ui_render fires.
  if (s_model.has_data) {
    ui_push_snapshot(s_model.burn_rate, s_model.tokens_used);
  }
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

static void down_click_handler(ClickRecognizerRef rec, void *ctx) {
  if (!s_ui) return;
  ui_set_view(s_ui, ui_get_view(s_ui) == VIEW_TEXT ? VIEW_GRAPHS : VIEW_TEXT);
}

static void click_config_provider(void *ctx) {
  window_single_click_subscribe(BUTTON_ID_DOWN, down_click_handler);
}

static void window_load(Window *w) {
  window_set_background_color(w, GColorBlack);
  s_ui = ui_create(w);
  model_init(&s_model);
  ui_render(s_ui, &s_model);
  // Prime clock + battery, then subscribe for updates.
  ui_set_battery(s_ui, battery_state_service_peek().charge_percent);
  time_t now = time(NULL);
  ui_update_clock(s_ui, localtime(&now));
  tick_timer_service_subscribe(MINUTE_UNIT, tick_handler);
  battery_state_service_subscribe(battery_handler);
  window_set_click_config_provider(w, click_config_provider);
}

static void window_unload(Window *w) {
  battery_state_service_unsubscribe();
  tick_timer_service_unsubscribe();
  ui_destroy(s_ui);
  s_ui = NULL;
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
