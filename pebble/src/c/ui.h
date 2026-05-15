#pragma once

#include <pebble.h>
#include "model.h"

typedef struct UiHandle UiHandle;

UiHandle *ui_create(Window *window);
void      ui_destroy(UiHandle *h);
void      ui_render(UiHandle *h, const UsageModel *m);
void      ui_update_clock(UiHandle *h, struct tm *t);
