var TREND_DEAD_ZONE_PCT = 0.05;

var LIMIT_SOURCE_CODES = {
  unknown: 0,
  local_state: 1,
  cli_probe: 2,
  inferred: 3,
  user: 4,
};

function limitSourceCode(s) {
  if (s && Object.prototype.hasOwnProperty.call(LIMIT_SOURCE_CODES, s)) {
    return LIMIT_SOURCE_CODES[s];
  }
  return 0;
}

function snapshotToMessage(snap, nowMs, prevSnap) {
  var startMs = new Date(snap.window_start).getTime();
  var endMs = new Date(snap.window_end).getTime();
  var idle = startMs === endMs;
  var resetSec = idle ? 0 : Math.max(0, Math.floor((endMs - nowMs) / 1000));

  var pct;
  if (idle) {
    pct = 0;
  } else if (snap.tokens_limit == null || snap.tokens_limit <= 0) {
    pct = 255;
  } else {
    pct = Math.min(100, Math.max(0, Math.floor((snap.tokens_used / snap.tokens_limit) * 100)));
  }

  var trend = 0;
  if (prevSnap && typeof prevSnap.burn_rate_tokens_per_min === 'number') {
    var prev = prevSnap.burn_rate_tokens_per_min;
    var curr = snap.burn_rate_tokens_per_min || 0;
    var threshold = Math.max(1, prev * TREND_DEAD_ZONE_PCT);
    if (curr - prev > threshold) trend = 1;
    else if (prev - curr > threshold) trend = -1;
  }

  return {
    PROVIDER_ID: String(snap.provider_id),
    DISPLAY_NAME: String(snap.display_name),
    PCT: pct,
    TOKENS_USED: Math.max(0, Math.floor(snap.tokens_used || 0)),
    TOKENS_LIMIT: snap.tokens_limit == null ? 0 : Math.max(0, Math.floor(snap.tokens_limit)),
    RESET_IN_SEC: resetSec,
    BURN_RATE: Math.max(0, Math.floor(snap.burn_rate_tokens_per_min || 0)),
    TREND: trend,
    ALERT_LEVEL: 0,
    LIMIT_SOURCE: limitSourceCode(snap.limit_source),
    BANNER: '',
  };
}

module.exports = {
  snapshotToMessage: snapshotToMessage,
  limitSourceCode: limitSourceCode,
};
