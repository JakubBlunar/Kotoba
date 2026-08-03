import assert from "node:assert/strict";
import { test } from "node:test";

import {
  ConnectionTracker,
  RETRY_DELAYS_MS,
  isUnreachable,
  retryDelay,
} from "../src/reconnect.js";

test("treats a failed fetch as unreachable", () => {
  assert.equal(isUnreachable(new TypeError("Failed to fetch")), true);
  assert.equal(isUnreachable(new Error("NetworkError when attempting to fetch")), true);
  assert.equal(isUnreachable(new Error("connection refused")), true);
});

test("does not treat a cancelled or server-side failure as unreachable", () => {
  const aborted = new Error("The user aborted a request.");
  aborted.name = "AbortError";

  assert.equal(isUnreachable(aborted), false);
  assert.equal(isUnreachable(new Error("translator returned HTTP 500")), false);
  assert.equal(isUnreachable(null), false);
});

test("retryDelay walks the schedule then gives up", () => {
  RETRY_DELAYS_MS.forEach((expected, index) => {
    assert.equal(retryDelay(index), expected);
  });
  assert.equal(retryDelay(RETRY_DELAYS_MS.length), null);
});

test("retry delays grow so a slow restart still gets a chance", () => {
  const increasing = RETRY_DELAYS_MS.every(
    (value, index) => index === 0 || value > RETRY_DELAYS_MS[index - 1]
  );
  assert.ok(increasing, "delays should back off");
});

test("starts out not knowing anything", () => {
  const tracker = new ConnectionTracker();

  assert.equal(tracker.connected, null);
  assert.deepEqual(tracker.describe(1), {
    connected: true,
    known: false,
    affected: false,
    needsReload: false,
  });
});

test("a tab that never wanted a subtitle stays unaffected while the app is down", () => {
  const tracker = new ConnectionTracker();
  tracker.recordUnreachable(7);

  assert.equal(tracker.describe(99).affected, false);
  assert.equal(tracker.describe(7).affected, true);
});

test("reports a change only on the first failure", () => {
  const tracker = new ConnectionTracker();

  assert.deepEqual(tracker.recordUnreachable(1), { changed: true, connected: false });
  assert.deepEqual(tracker.recordUnreachable(1), { changed: false, connected: false });
});

test("reports a change when the app comes back", () => {
  const tracker = new ConnectionTracker();
  tracker.recordUnreachable(1);

  assert.deepEqual(tracker.recordReachable(2), { changed: true, connected: true });
  assert.deepEqual(tracker.recordReachable(2), { changed: false, connected: true });
});

test("remembers which tabs watched without a translation", () => {
  const tracker = new ConnectionTracker();

  tracker.recordUnreachable(7);
  tracker.recordUnreachable(9);

  assert.deepEqual(tracker.staleTabs().sort(), [7, 9]);
  assert.equal(tracker.needsReload(7), true);
  assert.equal(tracker.needsReload(8), false);
});

test("asks a stale tab to reload only once the app is back", () => {
  const tracker = new ConnectionTracker();
  tracker.recordUnreachable(7);

  assert.deepEqual(tracker.describe(7), {
    connected: false,
    known: true,
    affected: true,
    needsReload: false,
  });

  tracker.recordReachable(undefined);

  assert.deepEqual(tracker.describe(7), {
    connected: true,
    known: true,
    affected: true,
    needsReload: true,
  });
});

test("a tab that translates successfully is no longer stale", () => {
  const tracker = new ConnectionTracker();
  tracker.recordUnreachable(7);

  tracker.recordReachable(7);

  assert.equal(tracker.needsReload(7), false);
  assert.deepEqual(tracker.staleTabs(), []);
});

test("forgetting a closed or reloaded tab clears its reload prompt", () => {
  const tracker = new ConnectionTracker();
  tracker.recordUnreachable(7);
  tracker.recordReachable(undefined);

  tracker.forget(7);

  assert.equal(tracker.describe(7).needsReload, false);
});

test("a failure while already offline does not lose the earlier tabs", () => {
  const tracker = new ConnectionTracker();

  tracker.recordUnreachable(1);
  tracker.recordUnreachable(2);
  tracker.recordUnreachable(1);

  assert.deepEqual(tracker.staleTabs().sort(), [1, 2]);
});
