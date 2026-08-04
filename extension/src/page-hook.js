// Runs in the page's own JavaScript context so it can wrap fetch and
// XMLHttpRequest before the video player gets hold of them. It has no access to
// chrome.* APIs, so everything goes through bridge.js via postMessage.

(() => {
  if (window.__subtransInstalled) return;
  window.__subtransInstalled = true;

  const CHANNEL = "subtrans";
  const MAX_BYTES = 4 * 1024 * 1024;
  const TRANSLATE_TIMEOUT_MS = 180_000;
  const SETTINGS_TIMEOUT_MS = 5_000;

  /** How long the "translated N lines" confirmation stays on screen. */
  const DONE_NOTICE_MS = 4_000;

  const nativeFetch = window.fetch;
  const NativeXHR = window.XMLHttpRequest;
  const nativeOpen = NativeXHR.prototype.open;
  const nativeSend = NativeXHR.prototype.send;
  const nativeSetRequestHeader = NativeXHR.prototype.setRequestHeader;

  let settings = { enabled: true };

  // ---------------------------------------------------------------- messaging

  let nextMessageId = 1;
  const pending = new Map();

  window.addEventListener("message", (event) => {
    if (event.source !== window) return;
    const data = event.data;
    if (!data || data.channel !== CHANNEL || data.direction !== "fromBridge") return;

    if (data.id === 0) {
      if (data.type === "settings" && data.payload) applySettings(data.payload);
      if (data.type === "connection" && data.payload) applyConnection(data.payload);
      if (data.type === "progress" && data.payload) applyProgress(data.payload);
      if (data.type === "retry") retryAll();
      return;
    }

    const resolve = pending.get(data.id);
    if (!resolve) return;
    pending.delete(data.id);
    resolve(data.payload);
  });

  function ask(type, payload, timeoutMs) {
    return new Promise((resolve) => {
      const id = nextMessageId++;
      const timer = setTimeout(() => {
        pending.delete(id);
        resolve(null);
      }, timeoutMs);

      pending.set(id, (result) => {
        clearTimeout(timer);
        resolve(result);
      });

      window.postMessage({ channel: CHANNEL, direction: "toBridge", id, type, payload }, "*");
    });
  }

  function applySettings(value) {
    settings = value;
    if (value.connection) applyConnection(value.connection);
  }

  const settingsReady = ask("settings", null, SETTINGS_TIMEOUT_MS).then((value) => {
    if (value) applySettings(value);
  });

  // --------------------------------------------------------------- detection

  const SUBTITLE_URL_RE =
    /(\.(vtt|srt|ass|ssa)(\?|#|$)|timedtext|subtitle|caption|\bsubs?\b|closedcaption)/i;

  function urlMightBeSubtitle(url) {
    return SUBTITLE_URL_RE.test(url || "");
  }

  /** Cheap check on the response body so we only bother the service with real subtitles. */
  function sniffFormat(text, url) {
    if (typeof text !== "string" || text.length < 8) return null;
    const head = text.slice(0, 400).replace(/^\uFEFF/, "").trimStart();

    if (head.startsWith("WEBVTT")) return "vtt";
    if (/^\[Script Info\]/i.test(head)) return "ass";
    if (/^\d+\s*\r?\n\s*[\d:,.]+\s*-->/.test(head)) return "srt";
    if (/^[\d:,.]+\s*-->/.test(head)) return "srt";
    if (head.startsWith("{") && /timedtext/i.test(url || "") && text.includes('"events"')) {
      return "json3";
    }
    return null;
  }

  const language = globalThis.__subtrans && globalThis.__subtrans.language;

  function isWrongLanguage(url) {
    if (!language) return false;
    return language.isWrongLanguage(url, settings.effectiveSourceLang, location.href);
  }

  function shouldInspect(url, contentType) {
    if (/vtt|subrip|x-ssa|octet-stream/.test(contentType) && urlMightBeSubtitle(url)) return true;
    if (contentType.includes("vtt") || contentType.includes("subrip")) return true;
    if (urlMightBeSubtitle(url)) return true;
    return contentType.startsWith("text/plain");
  }

  // -------------------------------------------------------------- translation

  const inFlight = new Map();
  const NOTHING = { text: null, disconnected: false };
  const TOO_SLOW = { text: null, disconnected: false, slow: true };

  const grace = globalThis.__subtrans && globalThis.__subtrans.grace;

  /**
   * The subtitle files handled on this page, keyed by URL, kept so a retry can
   * ask for a fresh translation without fetching them again — the URLs are
   * often one-shot or signed and would not fetch a second time.
   */
  const handled = new Map();

  function remember(content, url, contentType, format) {
    if (url) handled.set(url, { content, url, contentType, format });
  }

  /** @returns {Promise<{text: string|null, disconnected: boolean}>} */
  async function translate(content, url, contentType, format, options = {}) {
    await settingsReady;
    if (!settings.enabled) return NOTHING;

    // Players often preload every language track on offer. Translating the ones
    // that are already in another language would waste the monthly quota.
    if (isWrongLanguage(url)) return NOTHING;

    const refresh = Boolean(options.refresh);
    // A refresh is a different request from the ordinary one, so it must not be
    // handed the in-flight ordinary result for the same file.
    const key = `${format}:${url}:${content.length}:${refresh ? "r" : ""}`;
    if (inFlight.has(key)) return inFlight.get(key);

    const request = ask(
      "translate",
      { content, url, contentType, format, refresh },
      TRANSLATE_TIMEOUT_MS
    )
      .then((result) => ({
        text: result && result.ok ? result.content : null,
        disconnected: Boolean(result && result.disconnected),
      }))
      .finally(() => inFlight.delete(key));

    inFlight.set(key, request);
    return request;
  }

  /** Set once a retry has produced a fresh translation waiting behind a reload. */
  let retryReady = false;
  let retrying = false;

  /**
   * Translate every subtitle on the page again, ignoring the cache.
   *
   * A response already handed to the player cannot be swapped after the fact,
   * so the fresh version is put in the cache and the page offers a reload; the
   * reload then serves the new translation instantly. This is the only way to
   * escape a batch the model rendered badly the first time.
   */
  async function retryAll() {
    if (retrying) return;

    await settingsReady;
    if (!settings.enabled) return;

    const jobs = [...handled.values()];
    if (!jobs.length) return;

    retrying = true;
    retryReady = false;
    lateTranslation = false;
    dismissed = false;
    renderNotice();

    await Promise.all(
      jobs.map((job) => translate(job.content, job.url, job.contentType, job.format, { refresh: true }))
    );

    retrying = false;
    retryReady = true;
    dismissed = false;
    renderNotice();
  }

  /**
   * Translate without keeping the player waiting indefinitely.
   *
   * The player is blocked on this response, and a fresh episode takes the
   * better part of a minute, which is long enough that a player abandons the
   * track and shows nothing at all. So the original goes through instead, and
   * the translation offers itself when it arrives. An already-translated file
   * answers well inside the grace period, so rewatching is unaffected.
   */
  function translateSoon(content, url, contentType, format) {
    const request = translate(content, url, contentType, format);
    if (!grace) return request;

    return grace.settleWithin(request, grace.GRACE_MS, TOO_SLOW, (late) => {
      if (late && late.text) noteLateTranslation();
    });
  }

  // ------------------------------------------------------- connection feedback

  const isTopFrame = window.top === window;

  let connectionState = { connected: true, known: false, affected: false, needsReload: false };

  /** Set once a subtitle slipped through untranslated in a way we cannot redo live. */
  let missedInterception = false;

  /** Tracks we can simply fetch and swap again once the app is back. */
  const missedTracks = new Set();

  /**
   * A response already handed to the player cannot be swapped afterwards, so the
   * page has to be reloaded once the translator returns.
   */
  function noteMissedInterception() {
    missedInterception = true;
    renderNotice();
  }

  /** Set when a translation landed after the player was already given the original. */
  let lateTranslation = false;

  function noteLateTranslation() {
    lateTranslation = true;
    // This one is worth interrupting for: it is the difference between the
    // viewer seeing their own language and not.
    dismissed = false;
    renderNotice();
  }

  /** Whether a subtitle file is being translated right now, and how the last one went. */
  let progressState = { active: false };
  let progressTimer = null;

  function applyProgress(state) {
    // Dismissing one file's notice should not silence every later one.
    if (state.active && !progressState.active) dismissed = false;

    progressState = state;

    clearTimeout(progressTimer);
    if (!state.active) {
      // Leave the outcome up briefly, then get out of the way of the video.
      progressTimer = setTimeout(() => {
        progressState = { active: false, done: false };
        renderNotice();
      }, DONE_NOTICE_MS);
    }

    renderNotice();
  }

  function progressMessage() {
    if (progressState.active) {
      const more = progressState.pending > 1 ? ` (${progressState.pending} files)` : "";
      return `Translating subtitles${more}\u2026`;
    }

    if (progressState.error) return `Could not translate: ${progressState.error}`;

    const lines = progressState.lines || 0;
    if (!lines) return null;

    const failed = progressState.failed || 0;
    if (failed) return `Translated ${lines - failed} of ${lines} lines.`;
    if ((progressState.cached || 0) >= lines) return `Subtitles ready — ${lines} lines.`;
    return `Translated ${lines} lines.`;
  }

  function applyConnection(state) {
    // Dismissing "the app is not running" should not also silence the reload
    // prompt that follows it, so a recovery earns a fresh hearing.
    if (state.connected && !connectionState.connected) dismissed = false;

    connectionState = state;
    renderNotice();
    if (state.connected) retryMissedTracks();
  }

  async function retryMissedTracks() {
    if (!missedTracks.size) return;

    const tracks = [...missedTracks];
    missedTracks.clear();
    for (const track of tracks) {
      delete track.dataset.subtransHandled;
      await handleTrack(track);
    }

    // Those retries may have cleared the tab's backlog, so ask rather than assume.
    const state = await ask("connection", null, SETTINGS_TIMEOUT_MS);
    if (state) {
      connectionState = state;
      renderNotice();
    }
  }

  // -------------------------------------------------------------- page notice

  const NOTICE_CSS = `
    .box {
      display: flex; align-items: center; gap: 10px;
      max-width: 360px; padding: 10px 12px;
      font: 13px/1.45 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
      color: #f1f5f9; background: #1e293b;
      border: 1px solid #334155; border-radius: 8px;
      box-shadow: 0 8px 24px rgba(0, 0, 0, 0.4);
    }
    p { margin: 0; flex: 1; }
    button { font: inherit; border: 0; border-radius: 6px; cursor: pointer; }
    .action { padding: 5px 10px; font-weight: 600; color: #0f172a; background: #38bdf8; }
    .close { padding: 2px 5px; font-size: 15px; color: #94a3b8; background: none; }
  `;

  let host = null;
  let shadow = null;
  let dismissed = false;

  function noticeParent() {
    return document.fullscreenElement || document.body || document.documentElement;
  }

  function buildNotice() {
    host = document.createElement("div");
    host.style.cssText =
      "position:fixed;right:16px;bottom:16px;z-index:2147483647;margin:0;padding:0;";

    shadow = host.attachShadow({ mode: "open" });
    const style = document.createElement("style");
    style.textContent = NOTICE_CSS;
    shadow.append(style);
  }

  function showNotice(text, action) {
    if (!isTopFrame || dismissed) return;
    if (!host) buildNotice();

    shadow.querySelector(".box")?.remove();

    const box = document.createElement("div");
    box.className = "box";

    const message = document.createElement("p");
    message.textContent = text;
    box.append(message);

    if (action) {
      const button = document.createElement("button");
      button.className = "action";
      button.textContent = action.label;
      button.addEventListener("click", action.onClick);
      box.append(button);
    }

    const close = document.createElement("button");
    close.className = "close";
    close.textContent = "\u00d7";
    close.title = "Dismiss";
    close.addEventListener("click", () => {
      dismissed = true;
      hideNotice();
    });
    box.append(close);

    shadow.append(box);
    noticeParent().append(host);
  }

  function hideNotice() {
    host?.remove();
  }

  function renderNotice() {
    if (!isTopFrame) return;

    // Something being wrong matters more than something being in progress.
    const affected = missedInterception || connectionState.affected || missedTracks.size > 0;

    if (affected && !connectionState.connected) {
      showNotice(
        "Kotoba is not running, so subtitles are staying in the original language.",
        null
      );
      return;
    }

    if (affected && (missedInterception || connectionState.needsReload)) {
      showNotice("Kotoba is back. Reload the page to translate these subtitles.", {
        label: "Reload",
        onClick: () => location.reload(),
      });
      return;
    }

    if (lateTranslation) {
      showNotice("Subtitles are translated. Reload the page to see them.", {
        label: "Reload",
        onClick: () => location.reload(),
      });
      return;
    }

    if (retryReady) {
      showNotice("Fresh translation ready. Reload the page to see it.", {
        label: "Reload",
        onClick: () => location.reload(),
      });
      return;
    }

    const message = progressMessage();
    if (message) return showNotice(message, null);

    // A retry with nothing else to show still deserves a sign it is working.
    if (retrying) return showNotice("Translating again\u2026", null);

    hideNotice();
  }

  // Going fullscreen hides anything parented outside the fullscreen element.
  document.addEventListener("fullscreenchange", () => {
    if (host?.isConnected || document.fullscreenElement) {
      if (shadow?.querySelector(".box")) noticeParent().append(host);
    }
  });

  // -------------------------------------------------------------------- fetch

  async function rewriteResponse(response, requestUrl) {
    if (!response || !response.ok) return null;
    if (response.type === "opaque" || response.type === "error") return null;
    if (response.status === 204 || response.status === 304) return null;
    if (response.bodyUsed) return null;

    const url = response.url || requestUrl || "";
    const contentType = (response.headers.get("content-type") || "").toLowerCase();

    if (/^(text\/html|video\/|audio\/|image\/|font\/)/.test(contentType)) return null;
    if (Number(response.headers.get("content-length") || 0) > MAX_BYTES) return null;
    if (!shouldInspect(url, contentType)) return null;

    const text = await response.clone().text();
    if (text.length > MAX_BYTES) return null;

    const format = sniffFormat(text, url);
    if (!format) return null;

    remember(text, url, contentType, format);
    const { text: translated, disconnected } = await translateSoon(text, url, contentType, format);
    if (disconnected) noteMissedInterception();
    if (!translated || translated === text) return null;

    const headers = new Headers(response.headers);
    headers.delete("content-length");
    headers.delete("content-encoding");

    return new Response(translated, {
      status: response.status,
      statusText: response.statusText,
      headers,
    });
  }

  window.fetch = async function (...args) {
    const response = await nativeFetch.apply(this, args);
    if (!settings.enabled) return response;

    try {
      const input = args[0];
      const requestUrl = typeof input === "string" ? input : input && input.url;
      return (await rewriteResponse(response, requestUrl)) || response;
    } catch {
      return response;
    }
  };

  // ---------------------------------------------------------------------- XHR

  NativeXHR.prototype.open = function (method, url, ...rest) {
    this.__subtrans = { method: String(method || "GET"), url: String(url || ""), headers: {} };
    return nativeOpen.call(this, method, url, ...rest);
  };

  NativeXHR.prototype.setRequestHeader = function (name, value) {
    if (this.__subtrans) this.__subtrans.headers[name] = value;
    return nativeSetRequestHeader.call(this, name, value);
  };

  NativeXHR.prototype.send = function (body) {
    const meta = this.__subtrans;
    const eligible =
      settings.enabled &&
      meta &&
      /^get$/i.test(meta.method) &&
      urlMightBeSubtitle(meta.url) &&
      (this.responseType === "" || this.responseType === "text");

    if (!eligible) return nativeSend.call(this, body);
    takeOverXhr(this, meta);
  };

  /** Perform a subtitle XHR ourselves so the response can be swapped before the page sees it. */
  async function takeOverXhr(xhr, meta) {
    let response;
    let text;

    try {
      response = await nativeFetch(meta.url, {
        method: "GET",
        headers: meta.headers,
        credentials: xhr.withCredentials ? "include" : "same-origin",
      });
      text = await response.text();
    } catch {
      // Nothing has been written to the instance yet, so the real request can
      // still run and the page never learns we were involved.
      nativeSend.call(xhr);
      return;
    }

    if (response.ok) {
      try {
        const url = response.url || meta.url;
        const format = sniffFormat(text, url);
        if (format) {
          const contentType = (response.headers.get("content-type") || "").toLowerCase();
          remember(text, url, contentType, format);
          const outcome = await translateSoon(text, url, contentType, format);
          if (outcome.disconnected) noteMissedInterception();
          if (outcome.text) text = outcome.text;
        }
      } catch {
        /* fall through with the untranslated text */
      }
    }

    completeXhr(xhr, response, text, meta.url);
  }

  function completeXhr(xhr, response, text, requestUrl) {
    const headerLines = [];
    response.headers.forEach((value, name) => headerLines.push(`${name}: ${value}`));
    const rawHeaders = headerLines.join("\r\n") + "\r\n";

    const define = (name, value) =>
      Object.defineProperty(xhr, name, { configurable: true, get: () => value });

    define("readyState", 4);
    define("status", response.status);
    define("statusText", response.statusText || "");
    define("responseURL", response.url || requestUrl);
    define("responseText", text);
    define("response", text);
    define("responseXML", null);

    xhr.getAllResponseHeaders = () => rawHeaders;
    xhr.getResponseHeader = (name) => response.headers.get(name);

    const size = text.length;
    const progress = { lengthComputable: true, loaded: size, total: size };

    xhr.dispatchEvent(new Event("readystatechange"));
    xhr.dispatchEvent(new ProgressEvent("progress", progress));
    xhr.dispatchEvent(new ProgressEvent("load", progress));
    xhr.dispatchEvent(new ProgressEvent("loadend", progress));
  }

  // ----------------------------------------------------------- <track> elements

  async function handleTrack(track) {
    if (!(track instanceof HTMLTrackElement)) return;
    if (track.dataset.subtransHandled) return;

    const src = track.getAttribute("src");
    if (!src || src.startsWith("blob:")) return;
    track.dataset.subtransHandled = "1";

    try {
      const response = await nativeFetch(src, { credentials: "include" });
      if (!response.ok) return;

      const text = await response.text();
      const format = sniffFormat(text, src);
      if (!format) return;

      remember(text, src, "", format);
      const outcome = await translate(text, src, "", format);
      if (outcome.disconnected) {
        // A track can be swapped at any time, so this one is worth another go
        // rather than costing the viewer a page reload.
        delete track.dataset.subtransHandled;
        missedTracks.add(track);
        renderNotice();
        return;
      }
      if (!outcome.text) return;

      const blob = new Blob([outcome.text], { type: "text/vtt" });
      track.setAttribute("src", URL.createObjectURL(blob));
    } catch {
      /* leave the original track alone */
    }
  }

  function scanForTracks(node) {
    if (!node || node.nodeType !== Node.ELEMENT_NODE) return;
    if (node.nodeName === "TRACK") {
      handleTrack(node);
      return;
    }
    node.querySelectorAll?.("track").forEach(handleTrack);
  }

  function watchTracks() {
    const root = document.documentElement || document;
    new MutationObserver((records) => {
      if (!settings.enabled) return;
      for (const record of records) {
        record.addedNodes.forEach(scanForTracks);
      }
    }).observe(root, { childList: true, subtree: true });

    scanForTracks(document.documentElement);
  }

  if (document.documentElement) {
    watchTracks();
  } else {
    document.addEventListener("DOMContentLoaded", watchTracks, { once: true });
  }
})();
