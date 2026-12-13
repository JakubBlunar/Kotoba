# Kotoba

Translates video subtitles into your own language while you watch, in the browser, on
any site. The original line is kept underneath by default, so it doubles as a language
learning aid instead of hiding the source.

Everything runs on your own machine by default: no account, no API key, no per-episode
cost, and nothing leaves the computer.

[**Download the latest release**](https://github.com/JakubBlunar/Kotoba/releases/latest)
· step-by-step setup [in English](docs/setup-guide.md) or [po slovensky](docs/navod-sk.md)

There are two pieces:

- **The app** (`service/`) — a small desktop window that does the translating. It parses
  subtitle files, batches lines to a translation service, and remembers every line it has
  ever translated so a re-watch costs nothing.
- **The extension** (`extension/`) — a Chrome/Edge add-on that notices subtitle files as
  the video player downloads them, sends them to the app, and hands the translated
  version back to the player.

Nothing is uploaded anywhere except the subtitle text itself, and with the default
setup that does not leave the machine either.

## Installing

### 1. Install Ollama

Kotoba translates with a model running on your own computer, which is what makes it free
and private. Get it from [ollama.com/download](https://ollama.com/download) and install
it; there is nothing to configure afterwards.

Prefer a cloud service instead? Skip this step and see
[choosing a translation service](#choosing-a-translation-service).

### 2. Start Kotoba

Download **`Kotoba.exe`** from the
[latest release](https://github.com/JakubBlunar/Kotoba/releases/latest) and double-click
it. Nothing to install, and Python is not needed.

Windows will probably show a blue *Windows protected your PC* box the first time, because
the file is not signed by a company. Click **More info** and then **Run anyway**.

The window is where all the settings live: which language to translate into, which
translation service to use, and whether to keep the original line. Press **Download
model** the first time to fetch the translation model, which is a one-off download of
about 8 GB. The **Test line** box then lets you check the result on any sentence you like
before opening a video, which is also the quickest way to compare two models.

Closing the window sends Kotoba to the notification area rather than quitting it, so
subtitles keep working while it stays out of the way. Right-click the tray icon to bring
the window back or to quit for real.

Settings, the cache and a log are kept in `%LOCALAPPDATA%\Kotoba`. The app checks for a
newer release on startup and says so in the corner of the window if there is one.

> Running from source instead? Double-click `Kotoba.bat`. The first run builds a virtual
> environment and installs dependencies, which takes a minute or two. If it says Python is
> missing, install it from [python.org](https://www.python.org/downloads/) and tick *Add
> python.exe to PATH* on the first screen of the installer.

### 3. Install the extension

The extension is bundled inside the executable and unpacks itself on first run, so there
is nothing extra to download.

1. Open `chrome://extensions` and turn on **Developer mode**.
2. Choose **Load unpacked**. Press **Open extension folder** in the app to jump straight
   to the folder to select.
3. Play a video. The extension icon shows a badge counting the subtitle files it has
   translated on that tab.

## How it works

The extension does not draw its own subtitles. It intercepts the subtitle file *in
transit* and rewrites it, so the site's own player renders the result with its own
styling, positioning and timing. Nothing has to be reverse-engineered per site, and there
is no lag while watching: the whole episode is translated in one batch before the first
line is due on screen.

Three things are hooked, which between them cover most players:

| Hook | Covers |
| --- | --- |
| `window.fetch` | Modern players such as shaka and hls.js in fetch mode |
| `XMLHttpRequest` | Older players, JW Player, and hls.js in its default mode |
| `<track>` elements | Plain HTML5 video with a subtitle track |

A response is only touched if its first few hundred bytes actually look like a subtitle
file, so ordinary page traffic is left alone.

Players often preload every language a site offers. To avoid spending the monthly
allowance on tracks nobody will read, a file whose name positively identifies some other
language is skipped. The guess is deliberately cautious — `ep25-en-1785522004.vtt` is
recognised as English, while `episode-01-so-far.vtt` is treated as unknown and translated
anyway rather than being mistaken for Somali.

### Not keeping the player waiting

Interception happens inside the player's own request for the subtitle file, so the
player sits blocked until the translation comes back. That is fine for a file already
in the cache, which returns in about a second, but a fresh episode takes the better
part of a minute and some players give up on the track entirely and show no subtitles
at all.

So the request is only held for a grace period, after which the original is let
through and the video keeps working in the original language. The translation carries
on in the background, and when it lands the page offers a reload button. That reload is
instant because the work is now cached. Subtitles delivered as `<track>` elements avoid
all of this: they can be swapped in place at any time, so they update on their own.

### Telling the viewer what is happening

A small notice in the corner of the page reports each subtitle file as it is
translated, then how many lines came back, and disappears a few seconds later. It is
driven by the service worker rather than the page, so it still appears when the player
lives in an iframe, and it can be dismissed without silencing the next file.

### Translating a bad episode again

Machine translation is not deterministic across models or runs, and a local model
occasionally makes a poor job of a whole episode. Because every line is cached, a plain
reload just returns the same poor result. The extension popup has a **Translate this
video again** button for exactly this: it re-sends the subtitles with a refresh flag that
skips the cache on the way in and overwrites it on the way out, then offers a reload so
the freshly translated file is served. The desktop app can also forget everything at once
under **Saved translations → Clear**, for a clean slate.

### When the app is closed

The extension keeps working across restarts of the desktop app without needing to be
touched. A subtitle request that arrives while the app is down is retried a few times over
the next few seconds, so restarting it mid-episode usually goes unnoticed. If it is still
missing, the extension stops guessing and starts checking for it in the background every
half minute.

What happens when it comes back depends on how the subtitle reached the player:

| Route | Recovery |
| --- | --- |
| `<track>` element | Fetched and swapped again automatically, no reload needed |
| `fetch` / `XHR` | The player already holds the untranslated cues, so the page must be reloaded |

In the second case a small notice appears in the corner of the page offering to reload,
and the toolbar icon shows the same prompt. Tabs that were not watching anything stay
quiet — a stopped app does not nag every open tab.

### VLC

The same app translates a subtitle **track stored inside a local video**, which is the usual
way an MKV carries its SRT or ASS. VLC extensions cannot read that track, so Kotoba reads
the file, writes a translated subtitle, and VLC loads it.

In the Kotoba window, press **Install VLC extension**, restart VLC, play the video, and
open **View → Kotoba → Translate subtitles**. The first pass takes about as long as an
episode in the browser; after that the lines are cached. Picture tracks such as PGS are
not text, so those files need an SRT or ASS track.

### What it cannot do

Subtitles **burned into the video image** are invisible to this approach, and a browser
extension cannot read pixels from a cross-origin `<video>` — the canvas becomes tainted
and `getImageData` throws. Handling those would need a separate screen-capture app doing
OCR, which is a different project.

## Choosing a translation service

The engine is swappable, and the cache is keyed by engine and model, so you can compare
two of them on the same episode without one poisoning the other's results.

| Engine | Notes |
| --- | --- |
| `ollama` | The default. A model on your own machine: no key, no cost, slower. |
| `google` | Cloud Translation v2. Fast, cheap, needs an API key and billing. |
| `openai` | Any OpenAI-compatible endpoint — OpenAI, Gemini, OpenRouter, LM Studio. |
| `pseudo` | Tags each line with the language code. For testing the plumbing. |

Google gives 500,000 characters a month free, then charges about $20 per million. An
episode is roughly 12,000–18,000 characters, so the free allowance covers 30–40 episodes
a month. The app has a *How do I get a key?* button that walks through setting one up.

Plain machine translation of anime dialogue is mediocre: pronouns, grammatical gender and
formality all get guessed line by line. The LLM engines are handed the surrounding lines
as context and told what they are translating, which helps noticeably. If quality matters
more than speed, try one of those and compare.

### Running a model locally

Ollama is a separate program and the app cannot install it, but it handles everything
after that. Choose `ollama` as the service and the app finds the installation, starts the
server if it is not already running, and loads the model so the first episode is not slow.
The **Model** box lists the models you already have; anything else can be fetched with
**Download model**, which shows progress.

Pick a plain instruct model. Reasoning models think in prose before answering, and since
the translator asks for JSON the two fight each other — `qwen3.5:9b` spent over five
minutes failing to translate three lines, while a non-reasoning 7B model did them in
sixteen seconds. The app says so if a model times out rather than leaving you guessing.

The default is `translategemma:12b`, Google's translation-tuned build of Gemma 3. On
English to Slovak it was the only model tested that got every sample line right, and
the only one to keep the informal register anime dialogue needs; general models of the
same size fell back on formal address that reads oddly between teenagers.

Judge a model by its effective parameter count, not its download size, and prefer a
translation-tuned one over a general model. `gemma4:e4b` is a 9.6 GB download but only
4.5B effective parameters because it is built for phones, and it invented Slovak words
outright. `qwen2.5:7b-instruct` did the same. Ranking on the same six lines:
`translategemma:12b` > `gemma3:12b` > `gemma2:9b` > `gemma4:e4b` > `qwen2.5:7b-instruct`.

Counter-intuitively, TranslateGemma is better used through the batch protocol here than
through the single-line prompt its model card specifies: asked one line at a time it
loses the surrounding scene, drops into formal address and leaks gender-agreement
slashes such as "nemyslel/a" into the subtitle. Test a candidate on real lines before
committing; the differences are large and not predictable from the spec sheet.

Adding another backend means writing a single `translate_batch` method in
`service/subtrans/engines/` and registering it. Deduplication, caching, chunking and
concurrency are handled for you by `subtrans.translator`.

## Supported subtitle formats

WebVTT, SubRip (`.srt`), SubStation Alpha (`.ass`/`.ssa`) and YouTube's `json3` timedtext.

Formatting is preserved rather than stripped. ASS positioning tags such as `{\an8}` stay
on the line, karaoke and vector-drawing lines are skipped instead of mangled, and `<i>`
wrappers in WebVTT survive the round trip. Timings are never touched: files are rewritten
by splicing translated text into the exact byte ranges the original text occupied.

## Building the executable

```bash
pip install -r service/requirements-dev.txt
python build.py
```

That produces `dist/Kotoba.exe` and `dist/extension.zip`. Send the `.exe` on its own;
the extension is packed inside it, so the zip is only needed if you want to install the
extension separately.

Releases are built by GitHub Actions rather than by hand. Tagging a commit builds the
executable on a Windows runner and publishes it, so there is nothing to send anyone.

The version lives in three places that have to agree — `subtrans.__version__`, the
extension manifest and the tag — and the workflow refuses to publish when they do not,
because a mismatch would leave everyone with an update notice they could never clear.
`release.ps1` keeps them in step:

```powershell
.\release.ps1 -v 1.1.0
```

It bumps both files, runs both test suites, commits, tags and pushes. Everything that
could make the release fail is checked before anything is written, so a rejected run
leaves the working tree untouched: it insists on a clean `main` that is up to date with
origin, refuses a tag that already exists, and refuses a version that is not newer than
the current one. Add `-DryRun` to see the plan without acting on it, `-Watch` to wait for
the build, or `-SkipTests` when you have just run them.

Windows runners are free on public repositories, so this costs nothing.

Three things matter in a frozen build, and `build.py` and `subtrans/paths.py` handle them:

- A one-file build unpacks into a temporary folder that Windows deletes on exit, so
  settings, the cache and the unpacked extension are written to `%LOCALAPPDATA%\Kotoba`
  instead. Chrome also remembers the extension path between restarts, which a temporary
  folder would break.
- A windowed build has no console, so `sys.stdout` and `sys.stderr` are `None`. Anything
  writing to them, including logging's default handler, would crash before a window ever
  appeared.
- uvicorn picks its event loop and protocol implementations by name at runtime, so
  `--collect-submodules uvicorn` is needed for them to be included.

The icons — the executable's, the tray's and the extension's — all come from
`assets/make_icon.py`. It draws the K from three oriented rectangles and writes the PNG
and ICO formats directly, so there is no font file and no image library involved. The
generated files are committed, so a fresh checkout has them; rerun the script after
changing the design.

## For developers

Settings live in `service/config.toml`, written by the app but perfectly safe to edit by
hand; `service/config.example.toml` documents every field. Any value can be overridden
with an environment variable such as `SUBTRANS_TARGET_LANG` or `SUBTRANS_GOOGLE_API_KEY`.

To run the service without the window:

```bash
cd service
python run.py
```

Tests:

```bash
pip install -r service/requirements-dev.txt
cd service && python -m pytest       # 131 tests, no API key needed
cd extension && node --test          # no argument: a path is loaded as a module
```

The suite uses the `pseudo` engine throughout, so it runs offline and for free. Both are
run by GitHub Actions on every push and pull request.

The `smoke_*.py` scripts under `service/tests/` are not part of the suite. They need a
real model or a running service, and exist for the things unit tests cannot answer: how
good a model's Slovak actually is, how long an episode takes, whether the window still
builds.

## Layout

```
build.py                  packages everything into one .exe
release.ps1               bump, tag and push a release in one command
Kotoba.bat                run from source instead
assets/make_icon.py       draws the K; app, tray and extension icons
docs/                     setup guides, English and Slovak
packaging/                the config a fresh install starts from
.github/workflows/        tests on every push, release build on a tag
service/
  gui.py                  desktop window; runs the service in-process
  tray.py                 the notification-area icon the window hides into
  run.py                  headless entry point
  subtrans/
    paths.py              where settings live, source vs. packaged
    ollama.py             finds, starts and provisions a local Ollama server
    updates.py            asks GitHub whether a newer release exists
    formats/              subtitle parsers; extract plain text and splice it back
    engines/              translation backends behind one translate_batch method
    translator.py         dedupe, cache lookup, chunking, concurrency
    cache.py              SQLite translation memory, keyed per line
    config.py             load and save config.toml
    app.py                HTTP endpoints
extension/
  src/page-hook.js        runs in the page, wraps fetch/XHR/<track>
  src/language.js         works out which language a subtitle URL is for
  src/grace.js            how long a player will wait before it gives up
  src/bridge.js           relays between the page and the service worker
  src/background.js       talks to the local app, keeps per-tab stats
  src/reconnect.js        retry policy and which tabs missed a translation
  popup/                  status and on/off switch
  icons/                  toolbar icons, generated by make_icon.py
```

## Ideas not built yet

- **Look for an existing human translation first.** For popular shows a properly
  translated subtitle often already exists on OpenSubtitles or Jimaku. Fetching that and
  aligning its timings against the English track would beat any machine translation, with
  MT as the fallback when nothing is found.
- **A DOM observer fallback** for players that render subtitles into HTML without ever
  fetching a file the extension can see.
- **TTML/DFXP support**, which a few commercial players use.

## Licence

MIT. See [LICENSE](LICENSE).

The name is the Japanese word for "words".
