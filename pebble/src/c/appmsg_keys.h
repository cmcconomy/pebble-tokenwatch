#pragma once

#include <pebble.h>

// Pebble auto-generates MESSAGE_KEY_<NAME> from package.json's messageKeys array.
// Forward those macros under shorter names for use in the rest of the C code.

#define MSG_KEY_PROVIDER_ID   MESSAGE_KEY_PROVIDER_ID
#define MSG_KEY_DISPLAY_NAME  MESSAGE_KEY_DISPLAY_NAME
#define MSG_KEY_PCT           MESSAGE_KEY_PCT
#define MSG_KEY_TOKENS_USED   MESSAGE_KEY_TOKENS_USED
#define MSG_KEY_TOKENS_LIMIT  MESSAGE_KEY_TOKENS_LIMIT
#define MSG_KEY_RESET_IN_SEC  MESSAGE_KEY_RESET_IN_SEC
#define MSG_KEY_BURN_RATE     MESSAGE_KEY_BURN_RATE
#define MSG_KEY_TREND         MESSAGE_KEY_TREND
#define MSG_KEY_ALERT_LEVEL   MESSAGE_KEY_ALERT_LEVEL
#define MSG_KEY_LIMIT_SOURCE  MESSAGE_KEY_LIMIT_SOURCE
#define MSG_KEY_BANNER        MESSAGE_KEY_BANNER

#define ALERT_LEVEL_OK            0
#define ALERT_LEVEL_INFO          1
#define ALERT_LEVEL_WARN          2
#define ALERT_LEVEL_CRITICAL      3
#define ALERT_LEVEL_DISCONNECTED  4

#define LIMIT_SOURCE_UNKNOWN      0
#define LIMIT_SOURCE_LOCAL_STATE  1
#define LIMIT_SOURCE_CLI_PROBE    2
#define LIMIT_SOURCE_INFERRED     3
#define LIMIT_SOURCE_USER         4
