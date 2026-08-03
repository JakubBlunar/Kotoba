const test = require("node:test");
const assert = require("node:assert");

const { GRACE_MS, settleWithin } = require("../src/grace.js");

const after = (ms, value) => new Promise((resolve) => setTimeout(() => resolve(value), ms));
const FALLBACK = { slow: true };

test("a result that arrives in time is passed straight through", async () => {
  const late = [];
  const outcome = await settleWithin(after(5, "translated"), 60, FALLBACK, (v) => late.push(v));

  assert.equal(outcome, "translated");
  assert.deepEqual(late, [], "nothing was late, so nothing should be reported as late");
});

test("a slow result gives the caller the fallback rather than making it wait", async () => {
  let reported = null;
  const started = Date.now();

  const outcome = await settleWithin(after(80, "translated"), 20, FALLBACK, (v) => {
    reported = v;
  });

  assert.equal(outcome, FALLBACK);
  assert.ok(Date.now() - started < 70, "the caller should be released at the grace point");

  // The player already has the original; the translation still has to be offered.
  await after(100);
  assert.equal(reported, "translated");
});

test("a failure is treated as slow, so the original still gets through", async () => {
  const outcome = await settleWithin(Promise.reject(new Error("boom")), 20, FALLBACK, () => {
    assert.fail("a failure is not a late result");
  });

  assert.equal(outcome, FALLBACK);
});

test("the late callback fires once, not also on the normal path", async () => {
  let calls = 0;
  await settleWithin(after(60, "x"), 10, FALLBACK, () => {
    calls += 1;
  });

  await after(100);
  assert.equal(calls, 1);
});

test("the grace period leaves room for a cached file but not a fresh episode", () => {
  assert.ok(GRACE_MS >= 3000, "an already-translated episode needs a second or two");
  assert.ok(GRACE_MS <= 15000, "longer than this and players abandon the track");
});
