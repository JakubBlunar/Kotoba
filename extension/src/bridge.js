// Relay between the page hook (which has no chrome.* access) and the service
// worker (which cannot see the page). Content scripts are not ES modules, so
// the channel name is repeated here rather than imported.

(() => {
  const CHANNEL = "subtrans";

  function reply(id, payload, type) {
    window.postMessage({ channel: CHANNEL, direction: "fromBridge", id, type, payload }, "*");
  }

  window.addEventListener("message", async (event) => {
    if (event.source !== window) return;
    const data = event.data;
    if (!data || data.channel !== CHANNEL || data.direction !== "toBridge") return;

    let payload;
    try {
      payload = await chrome.runtime.sendMessage({ type: data.type, payload: data.payload });
    } catch (error) {
      // Most often the service worker restarted mid-request, or the extension
      // was reloaded while the page stayed open.
      payload = { ok: false, error: String(error && error.message ? error.message : error) };
    }

    reply(data.id, payload, data.type);
  });

  chrome.storage.onChanged.addListener(async (changes, area) => {
    if (area !== "local" || !changes.settings) return;
    try {
      // Ask for the assembled view rather than forwarding the raw stored value,
      // which is missing the fields the service contributes.
      reply(0, await chrome.runtime.sendMessage({ type: "settings" }), "settings");
    } catch {
      /* the worker will hand out fresh settings on the next request anyway */
    }
  });

  // Pushes from the worker: the translator going away or coming back, how the
  // current subtitle file is getting on, and a request to translate afresh.
  const PUSHES = new Set(["connection", "progress", "retry"]);
  chrome.runtime.onMessage.addListener((message) => {
    if (message && PUSHES.has(message.type)) {
      reply(0, message.payload, message.type);
    }
  });
})();
