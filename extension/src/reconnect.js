// Deciding when the translator counts as reachable, and which tabs missed out
// while it was down. Kept free of chrome.* calls so it can be unit tested.

/** Short waits, so a restart that takes a couple of seconds is never noticed. */
export const RETRY_DELAYS_MS = [400, 1200, 2500];

/** How often to look for the app once we know it is gone. Chrome floors this at 30s. */
export const RECONNECT_PERIOD_MINUTES = 0.5;

/**
 * True when a request failed because nothing answered, rather than because the
 * service answered with an error. Only the former is worth retrying.
 */
export function isUnreachable(error) {
  if (!error) return false;
  if (error.name === "AbortError") return false;
  if (error instanceof TypeError) return true;
  return /failed to fetch|networkerror|load failed|connection refused/i.test(
    String(error.message || error)
  );
}

export function retryDelay(attempt, delays = RETRY_DELAYS_MS) {
  return attempt < delays.length ? delays[attempt] : null;
}

/**
 * Tracks whether the desktop app is answering, and remembers the tabs that
 * wanted a subtitle while it was not.
 *
 * Those tabs cannot be fixed in place: the player has already been handed the
 * untranslated cues, so the page has to be reloaded once the app is back.
 */
export class ConnectionTracker {
  constructor() {
    /** null until the first attempt tells us something. */
    this.connected = null;
    this.missed = new Set();
  }

  /** @returns {{changed: boolean, connected: boolean}} */
  recordReachable(tabId) {
    if (tabId !== undefined) this.missed.delete(tabId);
    return this.#set(true);
  }

  /** @returns {{changed: boolean, connected: boolean}} */
  recordUnreachable(tabId) {
    if (tabId !== undefined) this.missed.add(tabId);
    return this.#set(false);
  }

  #set(value) {
    const changed = this.connected !== value;
    this.connected = value;
    return { changed, connected: value };
  }

  /** Tabs that showed untranslated subtitles and would benefit from a reload. */
  staleTabs() {
    return [...this.missed];
  }

  needsReload(tabId) {
    return this.missed.has(tabId);
  }

  forget(tabId) {
    this.missed.delete(tabId);
  }

  /**
   * The state a page or the popup should render. Reachability is global, but
   * `affected` is per tab: a tab showing no video should stay quiet even while
   * the app is down.
   */
  describe(tabId) {
    const missed = this.missed.has(tabId);
    return {
      connected: this.connected !== false,
      known: this.connected !== null,
      affected: missed,
      needsReload: this.connected === true && missed,
    };
  }
}
