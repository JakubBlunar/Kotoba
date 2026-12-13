# Kotoba — prekladač titulkov

Prekladá anglické titulky do slovenčiny priamo na stránke, kde pozeráš video.
Pod preloženým riadkom zostane aj pôvodný anglický text, takže sa dá aj učiť.

Preklad beží celý u teba v počítači. Nič sa nikam neposiela a nič sa neplatí.

Nastavenie trvá asi 15 minút a robí sa iba raz.

## 1. Nainštaluj Ollama

Je to program, ktorý spúšťa prekladací model priamo v tvojom počítači.

1. Choď na stránku [ollama.com/download](https://ollama.com/download).
2. Stiahni verziu pre Windows a nainštaluj ju (stačí stále klikať **Next**).
3. Po inštalácii nemusíš nič otvárať ani nastavovať.

## 2. Spusti Kotobu

Stiahni si `Kotoba.exe` z [poslednej verzie](https://github.com/JakubBlunar/Kotoba/releases/latest)
a dvakrát naň klikni. Otvorí sa okno — nechaj ho otvorené, kým pozeráš.

Ak Windows zobrazí modré okno *Windows protected your PC*, klikni na **More info**
a potom na **Run anyway**. Je to len preto, že program nie je podpísaný plateným
certifikátom.

Okno môžeš zavrieť krížikom a aplikácia pobeží ďalej dole pri hodinách. Keď ju
chceš naozaj vypnúť, klikni tam pravým tlačidlom na ikonu a daj **Quit**.

## 3. Stiahni prekladací model

Jednorazovo, asi 8 GB.

V okne aplikácie v časti **Local model** klikni na **Download model**. Uvidíš, ako
sťahovanie postupuje; potrvá to podľa rýchlosti internetu. Je to model od Googlu,
robený priamo na prekladanie.

Keď sa dokončí, hore v okne sa objaví zelený nápis *Running — English to Slovak*.
Vtedy je všetko pripravené.

## 4. Nainštaluj rozšírenie do prehliadača

Tiež iba raz.

1. V okne aplikácie klikni dole na **Open extension folder**. Otvorí sa priečinok,
   nechaj ho otvorený, o chvíľu ho budeš potrebovať.
2. V prehliadači Chrome napíš do adresného riadku `chrome://extensions`.
3. Vpravo hore zapni prepínač **Developer mode**.
4. Klikni na **Load unpacked** vľavo hore a vyber ten priečinok z prvého kroku.
5. Hotovo. Vedľa adresného riadku pribudne nová ikona.

## 5. Pozeraj

Otvor video s anglickými titulkami a zapni ich. Titulky sa preložia samé. Pri prvom
zapnutí to môže trvať aj minútu, lebo sa naraz prekladá celá epizóda. Potom už ide
všetko plynulo.

V rohu stránky sa počas prekladu ukáže malé okienko s nápisom *Translating
subtitles…*. Keď je preklad hotový, samo zmizne.

Pri úplne novej epizóde sa najprv môžu ukázať anglické titulky a v rohu pribudne
tlačidlo **Reload**. Je to v poriadku: preklad celej epizódy chvíľu trvá a video sa
kvôli tomu nezasekne. Keď na tlačidlo klikneš, titulky sa hneď zobrazia po slovensky.

Aplikácia musí byť počas pozerania spustená, aspoň dole pri hodinách. Keď ju vypneš,
titulky ostanú v angličtine.

## VLC

Ak má video titulky uložené **priamo v súbore** (stopa v MKV, nie samostatný súbor):

1. V okne Kotoby klikni na **Install VLC extension** a reštartuj VLC.
2. Spusti video.
3. V menu **View** otvor **Kotoba** a klikni na **Translate subtitles**.

Kotoba prečíta textovú stopu (SRT alebo ASS), preloží ju a VLC ju zapne. Aplikácia musí
bežať. Obrazové titulky (PGS) text nie sú, tie takto preložiť nejde.

## Keď niečo nefunguje

**Titulky sa neprekladajú.** Skontroluj, či aplikácia beží a či hore v okne svieti
zelený nápis *Running*. Obnov stránku klávesom <kbd>F5</kbd>. Dole v okne aplikácie
sa píše, čo sa práve deje.

**Zavrel si aplikáciu omylom.** Znova ju spusti. Na stránke sa objaví malé okienko
s tlačidlom, ktoré stránku obnoví a titulky sa preložia.

**V okne svieti, že Ollama nebeží.** Klikni na **Start Ollama** v okne aplikácie.

**Preklad je veľmi pomalý.** Model beží na tvojej grafickej karte, takže na slabšom
počítači to trvá dlhšie. Pomôže zavrieť hry a iné náročné programy.

**Titulky sú preložené divne.** Strojový preklad nie je dokonalý. Práve preto zostáva
pod prekladom aj pôvodný anglický riadok. Ak celá epizóda vyšla zle, klikni na ikonu
rozšírenia vedľa adresného riadka a stlač **Translate this video again** — preklad sa
spraví nanovo a potom sa objaví tlačidlo **Reload**. Niekedy druhý pokus dopadne lepšie.

**Chcem všetko preložiť odznova.** Aplikácia si pamätá už preložené riadky, aby bolo
opätovné pozeranie okamžité. V okne v časti **Saved translations** klikni na **Clear**;
nič sa tým nepokazí, len sa titulky nabudúce preložia znova.

**Po aktualizácii sa objaví chyba alebo výzva „Finish update“.** Stiahol si novú verziu,
ale prehliadač beží ešte na starej kópii rozšírenia. Klikni v okienku rozšírenia na
**Finish update**, prípadne úplne zavri a znova otvor Chrome. Stačí to raz.

## Nová verzia

Keď vyjde novšia verzia, aplikácia to sama napíše dole v okne. Stiahni nový
`Kotoba.exe`, prepíš ním ten starý a spusti ho. Nastavenia ani preložené titulky
sa nestratia.
