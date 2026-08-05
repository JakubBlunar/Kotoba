import {
  ConnectionTracker,
  RECONNECT_PERIOD_MINUTES,
  isUnreachable,
  retryDelay,
} from "./reconnect.js";
import { DEFAULT_SETTINGS, readSettings } from "./shared.js";

/** Per-tab counters for the badge and popup. Lost when the worker sleeps, which is fine. */
const activity = new Map();

/** Whether the desktop app is answering, and which tabs missed out while it was not. */
const connection = new ConnectionTracker();

/** Subtitle files currently being translated, per tab, so the page can say so. */
const busy = new Map();

const RECONNECT_ALARM = "subtrans-reconnect";

chrome.runtime.onInstalled.addListener(async () => {
  const stored = await chrome.storage.local.get("settings");
  if (!stored.settings) await chrome.storage.local.set({ settings: DEFAULT_SETTINGS });
});

chrome.tabs.onRemoved.addListener((tabId) => {
  activity.delete(tabId);
  busy.delete(tabId);
  connection.forget(tabId);
});

// A reload is exactly what we ask a stale tab to do, so let it start clean.
chrome.tabs.onUpdated.addListener((tabId, changeInfo) => {
  if (changeInfo.status !== "loading") return;
  activity.delete(tabId);
  busy.delete(tabId);
  connection.forget(tabId);
  setBadge(tabId, "", "#15803d");
});

chrome.storage.onChanged.addListener((changes, area) => {
  if (area !== "local" || !changes.settings) return;
  serviceInfo = null;
  serviceInfoFetchedAt = 0;
});

chrome.alarms.onAlarm.addListener((alarm) => {
  if (alarm.name === RECONNECT_ALARM) health();
});

chrome.runtime.onMessage.addListener((message, sender, sendResponse) => {
  handle(message, sender)
    .then(sendResponse)
    .catch((error) => sendResponse({ ok: false, error: String(error?.message || error) }));
  return true;
});

async function handle(message, sender) {
  const tabId = message?.tabId ?? sender?.tab?.id;

  switch (message?.type) {
    case "ping":
      // Lets a freshly loaded popup tell whether Chrome is still running an
      // older service worker after an update; see the popup's staleness check.
      return { ok: true, version: chrome.runtime.getManifest().version };
    case "settings":
      return pageSettings(tabId);
    case "translate":
      return translate(message.payload, tabId);
    case "retry":
      return retry(tabId);
    case "health":
      return health();
    case "connection":
      return { ok: true, ...connection.describe(tabId) };
    case "activity":
      return { ok: true, ...(activity.get(message.tabId) || emptyActivity()) };
    default:
      return { ok: false, error: `unknown message type ${message?.type}` };
  }
}

function emptyActivity() {
  return { files: 0, lines: 0, cached: 0, failed: 0, lastUrl: "", lastError: "" };
}

const SERVICE_INFO_TTL_MS = 30_000;
let serviceInfo = null;
let serviceInfoFetchedAt = 0;

/** The desktop app owns the real configuration, so ask it what it is doing. */
async function describeService(settings) {
  if (serviceInfo && Date.now() - serviceInfoFetchedAt < SERVICE_INFO_TTL_MS) return serviceInfo;
  try {
    const response = await fetch(`${settings.endpoint}/health`);
    if (response.ok) {
      serviceInfo = await response.json();
      serviceInfoFetchedAt = Date.now();
    }
  } catch {
    /* keep whatever we knew last */
  }
  return serviceInfo;
}

/**
 * Settings as the page hook needs them, including the language the service expects
 * subtitles to be in so it can skip tracks that are in some other language.
 */
async function pageSettings(tabId) {
  const settings = await readSettings();
  const info = await describeService(settings);
  return {
    ...settings,
    effectiveSourceLang: info?.source_lang || "",
    connection: connection.describe(tabId),
  };
}

// ------------------------------------------------------------------ reachability

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

/**
 * Record what just happened and, when the answer changed, tell the open tabs.
 * While the app is missing an alarm keeps checking for it in the background.
 */
async function setReachable(reachable, tabId) {
  const { changed } = reachable
    ? connection.recordReachable(tabId)
    : connection.recordUnreachable(tabId);

  if (reachable) {
    chrome.alarms.clear(RECONNECT_ALARM).catch(() => {});
  } else {
    chrome.alarms.create(RECONNECT_ALARM, { periodInMinutes: RECONNECT_PERIOD_MINUTES });
  }

  if (changed) await broadcast();
}

async function broadcast() {
  let tabs = [];
  try {
    tabs = await chrome.tabs.query({});
  } catch {
    return;
  }

  await Promise.all(
    tabs.map(async (tab) => {
      if (tab.id === undefined) return;
      const state = connection.describe(tab.id);
      paintBadge(tab.id, state);
      try {
        await chrome.tabs.sendMessage(tab.id, { type: "connection", payload: state });
      } catch {
        /* no content script on that tab */
      }
    })
  );
}

function paintBadge(tabId, state) {
  if (!state.affected) return;
  if (!state.connected) return setBadge(tabId, "!", "#b91c1c");
  if (state.needsReload) return setBadge(tabId, "\u21bb", "#b45309");
}

/** Post the subtitle, retrying briefly so a quick restart of the app goes unnoticed. */
async function postSubtitle(endpoint, body) {
  for (let attempt = 0; ; attempt++) {
    try {
      return await fetch(`${endpoint}/translate/subtitle`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
    } catch (error) {
      const delay = isUnreachable(error) ? retryDelay(attempt) : null;
      if (delay === null) throw error;
      await sleep(delay);
    }
  }
}

/**
 * Track how many subtitle files a tab is waiting on, and tell the page.
 *
 * The count matters because players often fetch several tracks at once; the
 * notice should only disappear when the last one is done.
 */
async function setBusy(tabId, delta, finished) {
  if (tabId === undefined) return;

  const count = Math.max(0, (busy.get(tabId) || 0) + delta);
  if (count) busy.set(tabId, count);
  else busy.delete(tabId);

  const state = { active: count > 0, pending: count, ...(finished || {}) };
  if (state.active) setBadge(tabId, "\u2026", "#1d4ed8");

  try {
    await chrome.tabs.sendMessage(tabId, { type: "progress", payload: state });
  } catch {
    /* no content script on that tab */
  }
}

async function translate(payload, tabId) {
  const settings = await readSettings();
  if (!settings.enabled) return { ok: false, error: "disabled" };

  // Languages and engine are deliberately not sent: the service applies its own
  // configuration, which the desktop app owns.
  const body = {
    content: payload.content,
    url: payload.url || "",
    content_type: payload.contentType || "",
  };
  if (payload.format) body.format = payload.format;
  // A retry means the cached lines were bad, so ask the service to redo them.
  if (payload.refresh) body.refresh = true;

  await setBusy(tabId, 1);

  let response;
  try {
    response = await postSubtitle(settings.endpoint, body);
  } catch {
    const reason = "the Kotoba app is not running";
    record(tabId, { lastError: reason });
    await setBusy(tabId, -1);
    await setReachable(false, tabId);
    setBadge(tabId, "!", "#b91c1c");
    return { ok: false, error: reason, disconnected: true };
  }

  // It answered, so it is running even if it did not like the request.
  await setReachable(true, tabId);

  if (!response.ok) {
    const detail = await describeFailure(response);
    record(tabId, { lastError: detail });
    await setBusy(tabId, -1, { error: detail });
    setBadge(tabId, "!", "#b91c1c");
    return { ok: false, error: detail };
  }

  const result = await response.json();
  await setBusy(tabId, -1, {
    lines: result.line_count,
    failed: result.failed_count,
    cached: result.cached_count,
  });

  const stats = record(tabId, {
    files: 1,
    lines: result.line_count,
    cached: result.cached_count,
    failed: result.failed_count,
    lastUrl: payload.url || "",
    lastError: result.errors?.[0] || "",
  });

  setBadge(tabId, String(stats.files), result.failed_count ? "#b45309" : "#15803d");
  return { ok: true, content: result.content, stats: result };
}

/**
 * Ask a tab to translate its subtitles again from scratch.
 *
 * The page hook holds the original files and knows how each reached the player,
 * so the work happens there. The message reaches every frame, since the player
 * may live in one, and only the frames that actually handled a subtitle act.
 */
async function retry(tabId) {
  if (tabId === undefined) return { ok: false, error: "no tab" };
  try {
    await chrome.tabs.sendMessage(tabId, { type: "retry" });
    return { ok: true };
  } catch {
    return { ok: false, error: "the page is not ready" };
  }
}

async function describeFailure(response) {
  try {
    const body = await response.json();
    return body.detail || `translator returned HTTP ${response.status}`;
  } catch {
    return `translator returned HTTP ${response.status}`;
  }
}

async function health() {
  const settings = await readSettings();
  try {
    const response = await fetch(`${settings.endpoint}/health`);
    await setReachable(true);
    if (!response.ok) return { ok: false, error: `HTTP ${response.status}` };
    return { ok: true, info: await response.json() };
  } catch {
    await setReachable(false);
    return { ok: false, error: `no service at ${settings.endpoint}` };
  }
}

function record(tabId, delta) {
  if (tabId === undefined) return emptyActivity();

  const current = activity.get(tabId) || emptyActivity();
  const next = {
    files: current.files + (delta.files || 0),
    lines: current.lines + (delta.lines || 0),
    cached: current.cached + (delta.cached || 0),
    failed: current.failed + (delta.failed || 0),
    lastUrl: delta.lastUrl ?? current.lastUrl,
    lastError: delta.lastError ?? current.lastError,
  };
  activity.set(tabId, next);
  return next;
}

function setBadge(tabId, text, color) {
  if (tabId === undefined) return;
  chrome.action.setBadgeText({ tabId, text }).catch(() => {});
  chrome.action.setBadgeBackgroundColor({ tabId, color }).catch(() => {});
}
