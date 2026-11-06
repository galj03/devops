# P4: API-hibakezelés, frissítési állapot és ICS-export

## Státusz és ellenőrzési korlát

**Megvalósítás: 2026. november 6.** A felhasználó kérésére P2 és P3 valós Docker-futását sikeresnek **feltételezzük**. Nem állítjuk, hogy ezeket most újramértük; a korábbi jegyzőkönyvek történeti eredményei változatlanok.

P4 közben nem futott Docker-parancs, konténer, adatbázis-szerver, webszerver, image-build, dependency-install vagy TOX-környezetépítés. A már meglévő Python-környezetben kizárólag könnyű, offline teszteket és statikus ellenőrzéseket végeztünk. A Flask tesztkliens nem indít hálózati szervert. A valódi PostgreSQL- és konténerellenőrzés külön, későbbi feladat.

## Megvalósított viselkedés

### Külső API

- A [közös API-kliens](../pycin/api.py) a vetítés- és mozilekéréseket is kezeli. A [korábbi pycin belépési pontok](../pycin/pycin.py) megmaradtak; a mozilekérés korlátlan élettartamú processzcache-e megszűnt.
- Flask-folyamatban konfigurálható `CINEMA_API_BASE_URL`, `CINEMA_API_CONNECT_TIMEOUT` és `CINEMA_API_READ_TIMEOUT`. Alapérték: Cinema City HTTPS-alapcím, 2 másodperces kapcsolódási és 5 másodperces olvasási timeout. A `.env` nem töltődik be automatikusan. Hibás URL vagy nem pozitív/nem véges timeout esetén az indulás explicit hibát ad.
- Egy GET legfeljebb kétszer próbálkozik. Egyetlen 0,1 másodperces késleltetés után csak kapcsolódási/timeout hibát, illetve HTTP 429/500/502/503/504 választ ismétel. Más státusz, átirányítás vagy hibás adattartalom nem ismétlődik. A válaszok minden ágon lezáródnak.
- Ezek kapcsolódási/olvasási időkorlátok, **nem teljes oldalletöltési határidők**. Az összes mozit kérő oldal akár 17 végpontot frissít sorban; ezen a fázison belül nem került be párhuzamos API-lekérés vagy háttérworker. A requests olvasási timeoutja az egyes olvasások várakozását korlátozza, nem a teljes folyamatosan érkező válasz időtartamát.
- HTTP 200 után JSON objektum és objektum típusú `body`, valamint teljes `films`/`events` vagy `cinemas` lista szükséges. Ellenőrizzük a kötelező mezőket, azonosítókat, duplikációkat, filmhivatkozásokat, pozitív egész játékidőt, listás szöveges attribútumokat, boolean telítettséget, HTTP(S)-linkeket és a vetítés helyi dátumát. Üres sikeres lista megengedett; hibás rekord nem válhat üres sikerré.
- Az azonosító-összerendelés szöveges, a mozin belül egyedi vetítésazonosító nem ütközik másik mozi azonos vetítésazonosítójával.
- Naplózás: hibatípus, HTTP-státusz, próbálkozásszám, illetve mozi/dátum és cache létezése. Nem naplózunk teljes upstream választ, hitelesítési titkot vagy adatbázis-URL-t.

### Frissítés és hibaút

A [katalógusréteg](../pycinwa/database/catalog.py) ugyanazt a 15 perces, mozi–dátum páronkénti PostgreSQL-cache-t használja a kereséshez és a filmoldalhoz.

| Helyzet | HTTP/viselkedés |
|---|---|
| Friss cache, akár korábban sikeresen üres | 200; nincs API-lekérés. |
| Lejárt/hiányzó cache, érvényes API-válasz | Tranzakciós upsert és új sikeres frissítési idő; 200. |
| Érvényes, üres API-válasz | 200; `result_count=0`; korábbi vetítések nem aktuálisak, de nem törlődnek. |
| API-hiba, létező korábbi siker | 200, **látható figyelmeztetéssel**, mozi/dátum és utolsó sikeres budapesti idő; korábbi eredmény, akár üres. |
| API-hiba, nincs korábbi siker egy kért mozi–nap párhoz | 503; érthető hibaoldal, nem kitalált üres eredmény. |
| Adatbázishiba | Naplózott 503; nincs memória-/SQLite-fallback. |
| Hibás dátum, játékidőszűrő vagy mozi | 400, API-/adatbázisfrissítés előtt. |
| Hibás mentett exportidő/játékidő | 422 és hibaüzenet; nem készül részleges ICS. |

Az upstream válasz teljes validálása megelőzi a tárolást. A tárolás a mozit, dátumot, duplikációt, időzónát és játékidőt még az első SQL-művelet előtt ellenőrzi. A meglévő tranzakció a sikeres adatcserét és frissítési állapotot együtt commitolja. Hibás API-válasz nem módosítja a korábbi vetítéseket vagy sikeres frissítési időt.

Több mozi lekérésekor a sikeresen frissült párok külön commitolódhatnak. Ha másik párhoz nincs használható előzmény és hibázik a lekérés, az egész oldal 503; nem mutatunk jelöletlenül hiányos összesített találatot. Előzménnyel rendelkező hibás páronként külön figyelmeztetés jelenik meg.

A figyelmeztetés csak az aktuális kérés állapota, nem sessionadat. Az API helyreállítása után a következő lejárt-cache lekérés újra frissít; a figyelmeztetés megszűnik. A mentett watchlist megnyitása/exportja az API-tól független.

### Időzóna és naptár

- A Cinema City offset nélküli időpontja `Europe/Budapest` helyi idő. A téli és nyári időszámítás külön ellenőrzött UTC-pillanatot ad; az adatbázis továbbra is UTC-t tárol, a felület budapesti időt mutat.
- Nem létező tavaszi helyi idő vagy kétértelmű őszi helyi idő offset nélkül explicit adathiba. Nem választunk csendben foldot. A két őszi előfordulás explicit `+02:00`/`+01:00` offsettel elfogadható. A várt formátum másodperces ISO-időpont, opcionális `Z` vagy numerikus offsettel.
- A [watchlist felülete](../pycinwa/watchlist/templates/watchlist.html) jelzi a friss műsorból eltűnt, már elkezdődött és legalább 15 perce frissített vetítést, valamint az utolsó frissítési időt. A sor nem törlődik automatikusan.
- Az [ICS-export](../pycinwa/watchlist/controller.py) felhasználónként a tárolt listából, kérésenként külön `BytesIO` bufferrel készül. Nincs közös fájl, nincs külső API-hívás; a letöltés `Cache-Control: private, no-store`.
- UTC `DTSTART`, `DTEND` és `DTSTAMP`, stabil `screening-<belső azonosító>@pycinwa` UID, `VERSION:2.0`, `PRODID`; a befejezés UTC-kezdés plusz valós eltelt játékidő. Így mindkét DST-váltáson a 90 perces film pontosan 90 perces marad.
- Az icalendar könyvtár kezeli a szövegek escape-elését és a Unicode-tartalmat; visszaparszolt teszt igazolja. Az üres lista érvényes üres naptár. A régi adat exportálható, de aktualitását a felület jelzi.

## Ellenőrzött eredmények

```powershell
$env:TEST_DATABASE_URL = ""
$env:PYTHONDONTWRITEBYTECODE = "1"
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

**150 passed, 22 skipped**. P3-hoz képest 95 új offline teszteset; a 22 kihagyás 16 korábbi P2/P3 és 6 új P4 PostgreSQL-es eset. A teljes offline futás 3 másodperc volt; nincs élő API vagy adatbázis. Ez nem konténeres/rendszerszintű futási bizonyíték.

- [API-tesztek](../tests/test_api.py): konfigurált URL és timeout, pontos kétpróbás korlát, átmeneti/permanens HTTP-hibák, JSON/séma/mezőhibák, üres siker, azonosítók, téli/nyári és DST-időpontok.
- [P4 offline tesztek](../tests/test_p4.py): keresési/filmoldali figyelmeztetés és frissítési idő, üres előzmény vs. hiányzó cache, F4 kiesés és helyreállítás, mentett lista/export függetlensége, írás nélküli hibás frissítés, adatbázis-503, szűrő-400, export-422 és megőrzött lista.
- Két szinkronizált szálban, külön felhasználói tesztklienssel ellenőrzött export: az egyik lista egy vetítés, a másik üres; egyik sem keveredik a másikba. A teszt az export alatt tiltja a fájlmegnyitást és ellenőrzi, hogy nincs API-hívás. Ez valódi párhuzamos Python-kérés, de mockolt adatbázis.
- A [korábbi tesztek](../tests/test_catalog.py) változatlan adatbázis-/auth-invariánsokat és DST-naphatárokat is ellenőriznek. Az örökölt factory-elvárás szándékosan timezone-aware budapesti időre változott.
- Célzott flake8 az összes módosított Python-fájlon és új teszten. Pylance szintaxisellenőrzés az új API-modulon, illetve szerkesztői diagnosztika az API-kliensen, alkalmazásfactoryn, katalóguson és exportvezérlőn: nincs jelzett hiba.
- A végső katalógus-/exportellenőrzés 38 tesztje sikeres; a célzott Bandit-vizsgálat és a `git diff --check` is sikeres. Ezek könnyű statikus ellenőrzések, nem éles biztonsági audit.

## Későbbre halasztott valódi elfogadás

A [PostgreSQL-elfogadási tesztek](../tests/test_web_database.py) hat új P4-es esete:

1. F4 timeout alatt minden korábbi mozi/film/vetítés/frissítési állapot/watchlist adat változatlan, majd helyreállításkor friss adat látható.
2. Ugyanez hibás JSON mellett.
3. Ugyanez hiányzó kötelező mező mellett.
4. Ugyanez hibás játékidő mellett.
5. Valódi üres API-siker megőrzi a mentett vetítést, `result_count=0`, a következő kérés cache-t használ.
6. Két felhasználó párhuzamos exportja valódi PostgreSQL-lekéréssel sem keveredik.

Ezek most **nem futottak**. A meglévő fixture csak explicit `TEST_DATABASE_URL` mellett, már elérhető PostgreSQL-en hoz létre külön véletlen nevű tesztadatbázist; szolgáltatást nem indít. Nem éles, `CREATEDB` jogosultságú fiók szükséges.

Amikor a szolgáltatásalapú ellenőrzés engedélyezett:

```powershell
# TEST_DATABASE_URL: külön, eldobható PostgreSQL a folyamat környezetében.
.\.venv\Scripts\python.exe -m pytest tests\test_database.py tests\test_web_database.py -q -p no:cacheprovider
```

Elvárt: **22 sikeres, 0 skip**. Ezen felül a későbbi éles konténeres ellenőrzésben a keresés → mentés → kontrollált upstream kiesés → látható régi adat/503 → mentett lista és export → API-helyreállítás folyamatot kell megismételni. P4 nem bővíti a P2 tooling image-et éles WSGI-telepítéssé; a csomagolás/CI/telepítés a következő fázisok feladata.
