# Setting up Kotoba

The English copy of the instructions. [`navod-sk.md`](navod-sk.md) says the same
thing in Slovak and is the one meant for the person actually using it.

Everything runs locally: no account, no API key, no cost. Setup takes about fifteen
minutes and is done once.

## 1. Install Ollama

Go to [ollama.com/download](https://ollama.com/download), get the Windows build and
install it. Nothing needs configuring afterwards; it is what runs the translation
model.

## 2. Start Kotoba

Download `Kotoba.exe` from the [latest release](https://github.com/JakubBlunar/Kotoba/releases/latest)
and double-click it. If Windows shows *Windows protected your PC*, click **More
info** then **Run anyway** — the program is not signed with a paid certificate.

Closing the window sends the app to the notification area rather than quitting, so
subtitles keep working. Right-click the tray icon and choose **Quit** to stop it for
real.

## 3. Download the model

Once, about 8 GB.

In the **Local model** section, click **Download model** and wait for the progress to
finish. The header turns green and reads *Running — English to Slovak* when it is
ready. The model is TranslateGemma, Google's translation-tuned build of Gemma 3.

## 4. Install the browser extension

Also once.

1. Click **Open extension folder** at the bottom of the app window.
2. In Chrome, go to `chrome://extensions`.
3. Turn on **Developer mode** in the top right.
4. Click **Load unpacked** and choose the folder from step 1.

## 5. Watch

Turn on English subtitles. The first file takes up to a minute because the whole
episode is translated in one go; after that it is instant.

A small notice in the page corner reads *Translating subtitles…* while the work is
happening and clears itself once the lines are in.

On a brand new episode the English subtitles may appear first, with a **Reload**
button in the corner. That is deliberate: the video is never left waiting for the
translation. Clicking it shows the Slovak lines at once.

## VLC

For a video file whose subtitles are a track inside the file rather than a separate download:

1. In Kotoba, press **Install VLC extension**, then restart VLC.
2. Play the video.
3. Open **View → Kotoba** and press **Translate subtitles**.

Kotoba reads the SRT or ASS track, translates it, and VLC switches to the new subtitles.
The app has to be running. A picture track (PGS) is not text, so it cannot be translated
this way.

## If something goes wrong

| Symptom | What to do |
| --- | --- |
| Nothing is translated | Check the app is running and reads *Running*, then reload the page with <kbd>F5</kbd> |
| App was quit by accident | Start it again; a box appears on the page with a button that reloads and translates |
| Says Ollama is not running | Click **Start Ollama** in the app window |
| A whole episode came out badly | Open the extension icon and press **Translate this video again**, then **Reload** when it offers to |
| A button says *unknown message type*, or the popup asks to **Finish update** | You updated the app but the browser is still on the old copy. Click **Finish update**, or fully close and reopen Chrome |
| Very slow | The model uses the graphics card; closing games and other heavy programs helps |

## Starting over

The app remembers every line it has translated so a rewatch is instant. To throw that
away — for a clean retranslation of everything — open the app, find **Saved
translations**, and press **Clear**. Nothing about your videos is affected; already-seen
subtitles are simply translated again next time.

## A note on quality

Translation runs on a 12B model on the viewer's own machine, so it is good but not
flawless: expect an occasional wrong word or missed idiom. The original English line
is kept underneath every translation for exactly that reason.
