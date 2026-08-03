// How long a video player is willing to be kept waiting for its subtitle file.
//
// Interception happens inside the player's own request, so the player sits
// blocked until the translation comes back. A whole fresh episode takes the
// better part of a minute, which is long enough that players give up on the
// track and show no subtitles at all. Letting the original through instead
// keeps the video working, and the translation is offered once it lands.

(() => {
  /**
   * Long enough for an already-translated file, which is the common case and
   * comes back in about a second, but far short of a player's patience.
   */
  const GRACE_MS = 8000;

  /**
   * Resolve with `fallback` when `work` takes longer than `graceMs`.
   *
   * A late result is not thrown away: it goes to `onLate`, so a translation
   * that missed its window can still be offered to the viewer.
   */
  function settleWithin(work, graceMs, fallback, onLate) {
    return new Promise((resolve) => {
      let settled = false;

      const timer = setTimeout(() => {
        settled = true;
        resolve(fallback);
      }, graceMs);

      work.then(
        (value) => {
          clearTimeout(timer);
          if (settled) onLate?.(value);
          else {
            settled = true;
            resolve(value);
          }
        },
        () => {
          clearTimeout(timer);
          if (!settled) {
            settled = true;
            resolve(fallback);
          }
        }
      );
    });
  }

  const api = { GRACE_MS, settleWithin };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  } else {
    globalThis.__subtrans = globalThis.__subtrans || {};
    globalThis.__subtrans.grace = api;
  }
})();
