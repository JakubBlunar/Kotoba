// Guesses which language a subtitle URL is for. Loaded both as a content script
// (where it hangs itself off globalThis) and by the Node tests (where it exports).

(() => {
  const LANGUAGE_CODES = new Set(
    ("aa ab af am ar as az be bg bn bo bs ca cs cy da de el en eo es et eu fa fi fr ga gl " +
      "gu he hi hr hu hy id is it ja jv ka kk km kn ko ku ky la lo lt lv mk ml mn mr ms mt " +
      "my ne nl no pa pl ps pt ro ru sd si sk sl so sq sr su sv sw ta te tg th tk tl tr tt " +
      "uk ur uz vi yi zh").split(" ")
  );

  // The three-letter spellings that actually turn up in subtitle filenames.
  const THREE_LETTER_CODES = {
    ara: "ar", bul: "bg", ces: "cs", chi: "zh", cze: "cs", dan: "da", deu: "de", dut: "nl",
    ell: "el", eng: "en", fin: "fi", fra: "fr", fre: "fr", ger: "de", gre: "el", heb: "he",
    hin: "hi", hrv: "hr", hun: "hu", ind: "id", ita: "it", jpn: "ja", kor: "ko", nld: "nl",
    nor: "no", pol: "pl", por: "pt", rom: "ro", ron: "ro", rum: "ro", rus: "ru", slk: "sk",
    slo: "sk", slv: "sl", spa: "es", srp: "sr", swe: "sv", tha: "th", tur: "tr", ukr: "uk",
    vie: "vi", zho: "zh",
  };

  function normaliseCode(token) {
    if (!token) return null;
    const lower = String(token).toLowerCase();
    if (LANGUAGE_CODES.has(lower)) return lower;
    return THREE_LETTER_CODES[lower] || null;
  }

  /**
   * Walking backwards from the file extension and stopping at the first token that
   * is not purely numeric keeps this conservative: "ep25-en-1785522004.vtt" resolves
   * to English, while "episode-01-so-far.vtt" resolves to nothing rather than Somali.
   * Returning null means "no idea", which callers treat as "translate it anyway".
   */
  function languageFromUrl(url, base) {
    let path;
    try {
      path = new URL(url, base || "http://localhost/").pathname;
    } catch {
      path = String(url || "").split(/[?#]/)[0];
    }

    const segments = path.split("/").filter(Boolean);
    const filename = segments.pop() || "";
    const tokens = filename
      .replace(/\.[a-z0-9]+$/i, "")
      .split(/[-._\s]+/)
      .filter(Boolean);

    for (let index = tokens.length - 1; index >= 0; index -= 1) {
      if (/^\d+$/.test(tokens[index])) continue;
      const code = normaliseCode(tokens[index]);
      if (code) return code;
      break;
    }

    // Fall back to layouts like /subtitles/en/episode1.vtt
    for (const segment of segments.reverse()) {
      const code = normaliseCode(segment);
      if (code) return code;
    }
    return null;
  }

  /** True only when the URL positively names a language other than the expected one. */
  function isWrongLanguage(url, expected, base) {
    if (!expected) return false;
    const found = languageFromUrl(url, base);
    return Boolean(found) && found !== expected;
  }

  const api = { normaliseCode, languageFromUrl, isWrongLanguage };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  } else {
    globalThis.__subtrans = globalThis.__subtrans || {};
    globalThis.__subtrans.language = api;
  }
})();
