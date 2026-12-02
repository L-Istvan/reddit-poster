# reddit-poster

Önálló Python-csomag szöveges Reddit-poszt létrehozásához Playwrighttal.
A hívó átadja a címet és a Markdown-szövegtörzset; a csomag visszaadja a
visszaigazolt Reddit-poszt linkjét. A cél subreddit beállítás vagy paraméter.

Nincs ütemezés, fájlfigyelés, Videa-ellenőrzés vagy HTTP-szerver. A meghívás
időpontját és a tartalmat a hívó projekt határozza meg. A `latest_upload.json`
olvasása is annak a felelőssége; ez a csomag nem függ a fordítóprojekttől.

## Telepítés

Linux, Python 3.10+ és Chromiumhoz szükséges rendszerkönyvtárak kellenek.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
python -m playwright install chromium
cp .env.example .env
```

Ha hiányoznak a Chromium rendszerfüggőségei, a támogatott Linux-rendszereken
a `python -m playwright install-deps chromium` telepíti őket, rendszergazdai
joggal. A csomag Linux-fájlzárakat használ; Windows nincs támogatva.

A `.env` fájlban állítsd be a saját közösséged nevét:

```dotenv
REDDIT_SUBREDDIT=sajat_kozosseg
```

A parancssori program alapból a munkakönyvtár `.env` fájlját tölti be.
Másik fájl: `reddit-poster --env-file /teljes/ut/.env ...`.
A környezeti változók elsőbbséget élveznek. A Python-könyvtár nem tölt be
automatikusan `.env` fájlt: a hívó adja át a subredditet vagy állítsa be a környezetet.

## Bejelentkezés

```bash
reddit-poster login
```

Látható Chromium nyílik meg. Jelentkezz be kézzel, végezd el a Reddit által
kért ellenőrzéseket, majd a terminálban nyomj Entert. A program ellenőrzi
a klasszikus felület bejelentkezett állapotát, és csak utána ment.
Ez a parancs nem posztol. Jelszót nem kér és nem tárol.

Alapértelmezett munkamenet: `~/.config/reddit-poster/session.json`.
Az `XDG_CONFIG_HOME`, illetve a `REDDIT_SESSION_PATH` felülírhatja ezt.
Explicit fájl: `reddit-poster --session /teljes/ut/session.json login`.
A munkamenetfájl 0600 jogosultságú; belépési sütiket tartalmaz, ezért titokként kezeld.

GUI nélküli VPS-en a kézi belépéshez grafikus elérés szükséges. Alternatívaként
azonos fiókkal másik gépen mentett session másolható át biztonságosan, de a
Reddit a másik gépről/IP-ről használva új belépést kérhet. Ezt nem kerüljük meg.
Lejárt vagy nem igazolható belépésnél a posztolás leáll.

## Próba beküldés nélkül

```bash
reddit-poster post --title "Próba cím" --text "Szöveg és https://videa.hu/..." --preview --headed
```

Kitölti az igazi űrlapot, de nem kattint a beküldésre, és nem ír posztolási
állapotot. Enterre bezárja az ablakot. Ne küldd be kézzel a próbaablakban:
annak eredményét a csomag nem követi. GUI nélkül a `--headed` elhagyható.

## Valódi posztolás

**Az alábbi parancs ténylegesen publikál a beállított subredditbe.**

```bash
reddit-poster post --title "Daha 17 – 25. rész" --text-file poszt.md
```

A `poszt.md` UTF-8 Markdown; benne szerepelhet a Videa-link. Egysoros tartalomhoz
a `--text` is használható. Alapból a böngésző rejtve fut; `--headed` megjeleníti.
A `--subreddit` felülírja a beállított célközösséget.

Ha ablak nélkül HTTP 403 érkezik, de `--headed` módban működik, Linuxon
telepített `xvfb-run` és Xvfb mellett virtuális kijelzővel futtatható:

```bash
xvfb-run -a .venv/bin/reddit-poster post --title "Poszt címe" --text-file poszt.md --headed
```

Ez is ténylegesen publikál. A böngésző a virtuális kijelzőn fut, így nem jelenik
meg ablak az asztalon. Ez nem headless mód; a `--headed` kapcsoló szükséges.
A Reddit ekkor is megtagadhatja a hozzáférést. Beküldés nélküli ellenőrzéshez
add hozzá a `--preview` kapcsolót; a terminálban Enterre bezárul a böngésző.

Sikeres kimenet a stdouton:

```json
{"status": "complete", "url": "https://www.reddit.com/r/sajat_kozosseg/comments/abc123/"}
```

Hibák a stderrre kerülnek, a kilépési kód 1. Siker: 0; beküldés előtti
Ctrl+C: 130. Beküldés közbeni megszakítás bizonytalan eredmény, kilépési kódja 1.
A program nem naplózza a sütiket vagy a szövegtörzset.

## Önálló Docker-futtatás VPS-en

A projekt külön könyvtárba kerüljön, például `~/apps/reddit-poster` alá.
A Compose projekt neve `reddit-poster`; saját hálózatot használ, és csak az
itteni `runtime/session` és `runtime/state` mappákat csatolja. Nem nyit portot.
A konténer parancsonként indul, és a futás végén törlődik; az állapot megmarad.

Másold a `.env.example` fájlt `.env` néven, és állítsd be a subredditet.
A `.env` végére írd a VPS-felhasználó `id -u` és `id -g` értékeit
`REDDIT_UID=...` és `REDDIT_GID=...` formában, hogy a konténer a saját
felhasználóddal írhassa az állapotkönyvtárat.

Rootless Docker esetén (`docker info --format '{{json .SecurityOptions}}'`
kimenetében `rootless` szerepel) `REDDIT_UID=0` és `REDDIT_GID=0` kell:
ilyenkor a konténer 0-s felhasználója a VPS saját, nem root felhasználójára
képeződik le. A munkamenetfájl 600 jogosultságát ne lazítsd.

```bash
mkdir -p runtime/session runtime/state
chmod 700 runtime runtime/session runtime/state
```

A korábban ellenőrzött Reddit-munkamenetet biztonságos SSH-kapcsolaton másold
a `runtime/session/session.json` fájlba, majd állítsd 600 jogosultságúra.
A munkamenet nem kerül a Docker-image-be; a konténer csak olvashatja.
Másik gépen vagy IP-címen a Reddit új bejelentkezést kérhet.

```bash
docker compose build poster
```

Beküldés nélküli ellenőrzés (Enter helyett egy üres sort adunk át):

```bash
printf '\n' | docker compose run --rm -T poster post --title "VPS ellenőrzés" --text "Beküldés nélküli próba" --preview --headed
```

Éles publikálás, saját címmel és szöveggel:

```bash
docker compose run --rm -T poster post --title "Poszt címe" --text "Poszt szövege és link" --headed
```

A `--headed` kapcsoló mindkét parancsnál szükséges: az image az Xvfb virtuális
kijelzőjén indítja a böngészőt. Grafikus asztal nem kell a VPS-re.

## Hívás Pythonból

A csomagot telepítsd a hívó projekt virtuális környezetébe is, például
`python -m pip install /teljes/ut/reddit-poster` paranccsal.

```python
from reddit_poster import PosterError, post_text

try:
    url = post_text(
        title="Daha 17 – 25. rész",
        text="Elkészült a magyar felirat.\n\nMegtekintés: https://videa.hu/...",
        subreddit="sajat_kozosseg",
    )
except PosterError as error:
    print(f"Reddit-posztolás nem igazolt: {error}")
else:
    print(url)
```

A további kulcsszavas paraméterek: `session_path`, `state_dir`, `headless`
(alapból `True`), `timeout_ms` (egy-egy böngészőműveletre, alapból 30000).
A böngésző és a fájlrendszer alacsonyabb szintű hibái is továbbjuthatnak a
hívóhoz; ezek sem jelenthetnek sikeres publikálást.

## Állapot és ismétlés elleni védelem

Alapértelmezett állapotkönyvtár: `~/.local/state/reddit-poster/posts/`.
Az `XDG_STATE_HOME`, a `REDDIT_STATE_DIR` vagy a `state_dir` paraméter módosíthatja.
A könyvtár legyen tartós, és az azonos feladatot indító folyamatok közösen használják.
Külön állapotkönyvtárak között nincs duplikálás elleni védelem.

A subreddit + cím + teljes szöveg SHA-256 lenyomata azonosít egy feladatot:

- `submitting`: közvetlenül beküldés előtt tartósan elmentve. Összeomlás után is
  blokkolja az automatikus újraposztolást.
- `complete`: a megfelelő subreddit posztoldala és a szöveges poszt azonosítója,
  illetve címe visszaigazolt; az állapotfájl tartalmazza az `url` mezőt.

Azonos bemenet ismételt hívása kész állapotnál böngészőindítás nélkül a korábbi
linket adja vissza. A párhuzamos azonos feladatokat fájlzár védi. A módosított cím
vagy szöveg új feladat: ugyanannak a Videa-linknek más szöveggel való posztolását
a hívó projektnek kell megakadályoznia, ha ezt szeretné.

Hibánál az üzenet megadja az állapotfájl útvonalát. `submitting` állapotnál
először kézzel ellenőrizd a Redditen, létrejött-e a poszt:

- Ha igen, a megfelelő állapotfájlban állítsd a `status` mezőt `complete` értékre,
  és add meg a tényleges posztlinket az `url` mezőben.
- Csak akkor töröld az adott állapotfájlt és próbáld újra, ha igazoltad, hogy
  nem jött létre a poszt. Előtte állítsd le az esetleg még futó posztoló folyamatot.

A `.lock` fájlokat nem kell törölni: a kernel a folyamat végén feloldja a zárat.
A siker azt igazolja, hogy a poszt létrejött; nem garantálja, hogy moderáció után
is nyilvánosan látható marad.

## Támogatás és ellenőrzés

Az első adapter a `old.reddit.com` klasszikus szöveges űrlapját használja.
Ha a Reddit átirányítja, blokkolja, CAPTCHA-t kér, megváltoztatja a felületet,
vagy kötelező flairt kér, a program megáll. Flairválasztás és az új Reddit-szerkesztő
ebben a verzióban nincs megvalósítva. Nincs CAPTCHA-megkerülés vagy automatikus
beküldési újrapróbálás. A Playwright nem igényel külön szolgáltatási díjat.

A tesztek nem publikálnak Redditre. Az éles, bejelentkezett Reddit-folyamatot
és a konkrét VPS-ről való hozzáférést még külön ellenőrizni kell.

```bash
PYTHONPATH=src python -m unittest discover -s tests -v
```

Helyi HTML-űrlapokon Chromiumot is indító tesztek (minden kérés helyi válaszra irányítva):

```bash
REDDIT_POSTER_BROWSER_TESTS=1 PYTHONPATH=src python -m unittest discover -s tests -v
```
