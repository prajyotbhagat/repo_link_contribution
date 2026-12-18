// Centralized event bus for Radar Octocat companion reactions across the app.

const listeners = new Set();
let lastSignature = '';
let lastTimestamp = 0;

export const RADAR_EVENTS = {
  VISIT: 'visit',
  LOGIN: 'login',
  SEARCH: 'search',
  SEARCH_GFI: 'search_gfi',
  REPO_OPEN: 'repo_open',
  REPO_SAVE: 'repo_save',
  ISSUE_SAVE: 'issue_save',
  CONTRIBUTION_START: 'contribution_start',
  CONTRIBUTION_COMPLETE: 'contribution_complete',
  FEED: 'feed',
  PLAY: 'play',
};

export function emitRadarEvent(type, payload = {}) {
  if (!type) return;
  const sig = `${type}:${payload.targetId || payload.label || ''}`;
  const now = Date.now();
  // Deduplicate rapid duplicate emissions within 1.2s
  if (sig === lastSignature && now - lastTimestamp < 1200) {
    return;
  }
  lastSignature = sig;
  lastTimestamp = now;

  const event = { type, payload, timestamp: now };
  listeners.forEach((cb) => {
    try {
      cb(event);
    } catch {
      // keep bus resilient
    }
  });
}

export function subscribeRadarEvents(listener) {
  if (typeof listener !== 'function') return () => {};
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}
