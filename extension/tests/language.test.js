const test = require("node:test");
const assert = require("node:assert");

const { languageFromUrl, isWrongLanguage, normaliseCode } = require("../src/language.js");

test("recognises two and three letter codes", () => {
  assert.equal(normaliseCode("en"), "en");
  assert.equal(normaliseCode("EN"), "en");
  assert.equal(normaliseCode("eng"), "en");
  assert.equal(normaliseCode("slo"), "sk");
  assert.equal(normaliseCode("banana"), null);
});

test("finds the language in a real track filename", () => {
  const url =
    "https://cdn.example.com/that-time-i-got-reincarnated-as-a-slime-s3-e25-en-1785522004.vtt";
  assert.equal(languageFromUrl(url), "en");
});

test("ignores a trailing numeric id", () => {
  assert.equal(languageFromUrl("https://x.test/show-e01-sk-99887766.vtt"), "sk");
});

test("handles common naming shapes", () => {
  assert.equal(languageFromUrl("https://x.test/movie.eng.srt"), "en");
  assert.equal(languageFromUrl("https://x.test/subs/en.vtt"), "en");
  assert.equal(languageFromUrl("https://x.test/subtitles/de/episode1.vtt"), "de");
  assert.equal(languageFromUrl("https://x.test/ep1_ja.ass"), "ja");
});

test("query strings and fragments do not confuse it", () => {
  assert.equal(languageFromUrl("https://x.test/ep1-en.vtt?token=abc&lang=de"), "en");
  assert.equal(languageFromUrl("/relative/ep1-pl.vtt", "https://x.test/watch"), "pl");
});

test("gives up rather than guessing from ordinary words", () => {
  // "so" and "as" are real language codes, but neither of these names a language.
  assert.equal(languageFromUrl("https://x.test/episode-01-so-far.vtt"), null);
  assert.equal(languageFromUrl("https://x.test/reincarnated-as-a-slime.vtt"), null);
  assert.equal(languageFromUrl("https://x.test/12345.vtt"), null);
  assert.equal(languageFromUrl("https://x.test/show-s3-e25.vtt"), null);
});

test("only skips tracks that positively name a different language", () => {
  const url = (name) => `https://cdn.example.com/${name}`;

  assert.equal(isWrongLanguage(url("show-e01-de-123.vtt"), "en"), true);
  assert.equal(isWrongLanguage(url("show-e01-en-123.vtt"), "en"), false);

  // Unknown language means translate it anyway rather than silently skipping.
  assert.equal(isWrongLanguage(url("show-e01.vtt"), "en"), false);

  // With auto-detect configured, nothing is ever skipped.
  assert.equal(isWrongLanguage(url("show-e01-de-123.vtt"), ""), false);
});

test("the multi-track case this was built for", () => {
  const tracks = [
    "https://cdn.example.com/slime-s3-e25-en-1785522004.vtt",
    "https://cdn.example.com/slime-s3-e25-de-1785522005.vtt",
    "https://cdn.example.com/slime-s3-e25-fr-1785522006.vtt",
  ];
  const translated = tracks.filter((url) => !isWrongLanguage(url, "en"));

  assert.deepEqual(translated, [tracks[0]]);
});
