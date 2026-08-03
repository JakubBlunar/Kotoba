export const CHANNEL = "subtrans";

// Languages, engine and dual-subtitle options all live in the desktop app so
// there is exactly one place to change them. The extension only needs to know
// whether it is switched on and where to reach the service.
export const DEFAULT_SETTINGS = {
  enabled: true,
  endpoint: "http://127.0.0.1:8765",
};

export async function readSettings() {
  const stored = await chrome.storage.local.get("settings");
  return { ...DEFAULT_SETTINGS, ...(stored.settings || {}) };
}

export async function writeSettings(patch) {
  const merged = { ...(await readSettings()), ...patch };
  await chrome.storage.local.set({ settings: merged });
  return merged;
}
