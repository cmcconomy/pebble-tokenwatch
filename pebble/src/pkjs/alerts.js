function pct(snap) {
  if (!snap.tokens_limit || snap.tokens_limit <= 0) return 0;
  return Math.floor((snap.tokens_used / snap.tokens_limit) * 100);
}

function thresholdLevel(threshold) {
  if (threshold >= 95) return 3;
  if (threshold >= 80) return 2;
  return 1;
}

function checkThresholds(curr, prev, cfg, seen) {
  if (!cfg.alerts || !cfg.alerts.threshold) return null;
  var prevPct = pct(prev);
  var currPct = pct(curr);
  // Find the highest unseen threshold that was crossed upward.
  var crossed = null;
  for (var i = 0; i < cfg.thresholds_pct.length; i++) {
    var t = cfg.thresholds_pct[i];
    if (prevPct < t && currPct >= t) {
      var key = curr.provider_id + '|threshold|' + t + '|' + curr.window_start;
      if (seen.indexOf(key) === -1) {
        if (crossed === null || t > crossed.t) {
          crossed = { t: t, key: key };
        }
      }
    }
  }
  if (!crossed) return null;
  var hoursLeft = Math.max(0, Math.floor((new Date(curr.window_end).getTime() - new Date(curr.window_start).getTime()) / 3600000));
  return {
    level: thresholdLevel(crossed.t),
    banner: curr.display_name + ': ' + crossed.t + '% used, ~' + hoursLeft + 'h left.',
    seenKey: crossed.key,
  };
}

function checkReset(curr, prev, cfg, seen) {
  if (!cfg.alerts || !cfg.alerts.reset) return null;
  if (curr.window_start === prev.window_start) return null;
  // Don't fire on the very first ever snapshot, only when we've actually seen one window close.
  var key = curr.provider_id + '|reset|new|' + curr.window_start;
  if (seen.indexOf(key) !== -1) return null;
  return {
    level: 1,
    banner: 'Window reset. 0% used.',
    seenKey: key,
  };
}

function checkBurnSpike(curr, prev, cfg, seen) {
  if (!cfg.alerts || !cfg.alerts.burn_spike) return null;
  var prevRate = prev.burn_rate_tokens_per_min || 0;
  var currRate = curr.burn_rate_tokens_per_min || 0;
  if (prevRate <= 0) return null;
  if (currRate < prevRate * cfg.burn_rate_spike_multiplier) return null;
  var key = curr.provider_id + '|burn_spike|' + curr.window_start + '|' + Math.floor(currRate / 100);
  if (seen.indexOf(key) !== -1) return null;
  return {
    level: 2,
    banner: 'Burn rate just spiked.',
    seenKey: key,
  };
}

function evaluate(curr, prev, cfg, seen) {
  if (!prev) return { level: 0, banner: '', seenKey: null };
  // Highest-severity wins.
  var results = [
    checkBurnSpike(curr, prev, cfg, seen),
    checkThresholds(curr, prev, cfg, seen),
    checkReset(curr, prev, cfg, seen),
  ];
  var best = null;
  for (var i = 0; i < results.length; i++) {
    var r = results[i];
    if (r && (best === null || r.level > best.level)) best = r;
  }
  if (!best) return { level: 0, banner: '', seenKey: null };
  return best;
}

function disconnected() {
  return { level: 4, banner: '', seenKey: null };
}

module.exports = {
  evaluate: evaluate,
  disconnected: disconnected,
};
