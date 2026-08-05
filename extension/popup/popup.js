import { readSettings, writeSettings } from "../src/shared.js";

const $ = (id) => document.getElementById(id);

const LANGUAGE_NAMES = new Intl.DisplayNames(["en"], { type: "language" });

let settings = await readSettings();

$("enabled").checked = settings.enabled;
$("endpoint").value = settings.endpoint;

$("enabled").addEventListener("change", async () => {
  settings = await writeSettings({ enabled: $("enabled").checked });
  refreshHealth();
});

$("endpoint").addEventListener("change", async () => {
  settings = await writeSettings({ endpoint: $("endpoint").value.trim() });
  refreshHealth();
});

function describe(code) {
  try {
    return LANGUAGE_NAMES.of(code) || code;
  } catch {
    return code;
  }
}

async function currentTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab;
}

/**
 * After the app is updated its files are replaced on disk, but Chrome keeps
 * running the service worker it already registered until the extension is
 * reloaded. The popup, by contrast, is always read fresh, so it can notice the
 * mismatch and offer to finish the update with a single click.
 */
async function checkWorkerCurrent() {
  const mine = chrome.runtime.getManifest().version;
  let stale = false;
  try {
    const pong = await chrome.runtime.sendMessage({ type: "ping" });
    // A worker from before this check does not answer ping at all; a newer one
    // reports its version, which must match the files the popup was loaded from.
    stale = !pong?.ok || (pong.version && pong.version !== mine);
  } catch {
    stale = true;
  }
  if (stale) revealUpdate();
  return !stale;
}

function revealUpdate() {
  $("update-panel").hidden = false;
}

$("finish-update").addEventListener("click", () => {
  // Reloads the extension, which re-registers the worker from the new files.
  chrome.runtime.reload();
  window.close();
});

async function refreshHealth() {
  const status = $("status");

  if (!settings.enabled) {
    status.className = "status status--off";
    status.textContent = "Turned off";
    return;
  }

  const result = await chrome.runtime.sendMessage({ type: "health" });

  if (!result?.ok) {
    status.className = "status status--bad";
    status.textContent = "App is not running";
    return;
  }

  const info = result.info;
  if (!info.ready) {
    status.className = "status status--warn";
    status.textContent = "App needs an API key";
    return;
  }

  const from = info.source_lang ? describe(info.source_lang) : "Any language";
  status.className = "status status--ok";
  status.textContent = `${from} → ${describe(info.target_lang)}`;
}

/** The subtitles already handed to the player cannot be swapped after the fact. */
async function refreshReconnect() {
  const tab = await currentTab();
  if (!tab) return;

  const state = await chrome.runtime.sendMessage({ type: "connection", tabId: tab.id });
  $("reload-panel").hidden = !state?.needsReload;
}

$("reload-page").addEventListener("click", async () => {
  const tab = await currentTab();
  if (tab) {
    chrome.tabs.reload(tab.id);
    window.close();
  }
});

async function refreshActivity() {
  const tab = await currentTab();
  if (!tab) return;

  const result = await chrome.runtime.sendMessage({ type: "activity", tabId: tab.id });
  if (!result?.ok || !result.files) return;

  $("activity-panel").hidden = false;
  $("stat-files").textContent = result.files;
  $("stat-lines").textContent = result.lines;
  $("stat-cached").textContent = result.cached;
  $("stat-failed").textContent = result.failed;

  const error = $("activity-error");
  error.hidden = !result.lastError;
  error.textContent = result.lastError;
}

$("retry").addEventListener("click", async () => {
  const tab = await currentTab();
  if (!tab) return;

  const button = $("retry");
  button.disabled = true;
  button.textContent = "Re-translating\u2026";

  const result = await chrome.runtime.sendMessage({ type: "retry", tabId: tab.id });

  if (result?.ok) {
    // The page takes over from here with a progress notice and a reload prompt.
    window.close();
    return;
  }

  button.disabled = false;
  button.textContent = "Translate this video again";

  // The worker not knowing this message means Chrome is still on the old copy.
  if (/unknown message type/.test(result?.error || "")) {
    revealUpdate();
    return;
  }

  const error = $("activity-error");
  error.hidden = false;
  error.textContent = result?.error || "Could not start a retry.";
});

checkWorkerCurrent();
refreshHealth();
refreshActivity();
refreshReconnect();
