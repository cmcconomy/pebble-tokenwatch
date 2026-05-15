#pragma once

#include <pebble.h>
#include "model.h"

typedef struct UiHandle UiHandle;

typedef enum {
  VIEW_TEXT = 0,    // used / reset / burn rows
  VIEW_GRAPHS = 1,  // sparkline graphs: burn rate + cumulative tokens
} ViewMode;

UiHandle *ui_create(Window *window);
void      ui_destroy(UiHandle *h);
void      ui_render(UiHandle *h, const UsageModel *m);
void      ui_update_clock(UiHandle *h, struct tm *t);
void      ui_set_battery(UiHandle *h, uint8_t pct);
void      ui_push_snapshot(uint32_t burn_rate, uint32_t tokens_used);
void      ui_set_view(UiHandle *h, ViewMode v);
ViewMode  ui_get_view(const UiHandle *h);
