# P1: kiinduló állapot és architektúradöntések

## 1. Státusz és hatókör

**P1 kész, ellenőrizve: 2026. november 6.** Kiinduló commit: `700c881`; az alkalmazás átvételét rögzítő commit: `d973a16`.

A P1 a jelenlegi funkciók, sikeres és hibás utak, tesztparancsok, konfigurációk és céladatmodell visszakereshetőségét teljesíti. Nem jelenti a PostgreSQL, regisztráció, CI vagy telepítés elkészültét. A jelenlegi hibák rögzítése nem azok elfogadása a célrendszerben.

Kapcsolódó források: [fejlesztési terv](fejlesztesi-terv.md), [alkalmazásindítás](../app.py), [API-integráció](../pycin/pycin.py), [kiinduló HTTP-tesztek](../tests/test_baseline.py), [tesztkonfiguráció](../tox.ini).

## 2. Kérdések és a felhasználó válaszai

Az alábbi válaszok a P1 egyeztetése során születtek; nem oktatói jóváhagyások.

| Kérdés | Rögzített válasz |
|---|---|
| Mi a korábbi/átvett és az új munka? | „Igen; a korábbi saját alkalmazás az alap, a pycin külső MIT-komponens. Az új munka a terv szerinti továbbfejlesztés és DevOps-folyamat.” |
| Mi a reprodukció célplatformja? | „Windows 11 + Docker Desktop (WSL2, Linux-konténerek), Docker Compose v2 és Git; PyCharm nem szükséges.” |
| Elfogadható-e a javasolt technológiai út? | „Elfogadom a javasolt technológiai utat; fizetős felhő nélkül.” |
| Szükséges-e webes regisztráció és régi listák importja? | „Többnyire elfogadom; nincs megőrzendő régi lista, de lehessen a web felületen regisztrálni.” |
| Elfogadható-e a frissítési/exportviselkedés? | „Elfogadom a javasolt viselkedést.” |
| Van további kötöttség? | „Nincs további ismert kötöttség; a verziók P2-ben, a mérési és helyreállítási célok később véglegesíthetők.” |
| Milyen adat kell a regisztrációhoz? | „Elfogadom; felhasználónév, jelszó és jelszómegerősítés elegendő, e-mail és jelszó-visszaállítás nélkül.” |
| Mi történjen sikeres regisztráció után? | „Automatikus bejelentkezés új, tiszta sessionnel” |
| Elfogadható-e a javasolt regisztrációs validáció/védelem? | „Elfogadom a javasolt validációt és védelmet.” |

Az elfogadott javaslatok pontos tartalma:

- Flask monolit, PostgreSQL, SQLAlchemy és Alembic; helyben Docker Compose.
- Később kind Kubernetes, Argo CD, GitHub Actions, GHCR, Prometheus/Grafana; kind-környezet létrehozása verziózott szkripttel és deklaratív konfigurációval. Fizetős felhő nem szükséges.
- Nyilvános böngészés; a watchlist és export bejelentkezéshez kötött. Webes regisztráció **kötelező**, a CLI-s fióklétrehozás kiegészítő lehetőség.
- A bejelentkezési session abszolút élettartama 8 óra, aktivitással nem hosszabbodik. A sikeres regisztráció és bejelentkezés tiszta sessionnel indul. Kijelentkezéskor a hitelesítési állapot megszűnik.
- Nincs régi anonim watchlist-import; az új adatbázis üres üzleti adatállománnyal indul.
- Regisztráció: 3–64 karakteres felhasználónév, ASCII betű/szám/pont/kötőjel/aláhúzás; kis-/nagybetűtől független egyediség. 12–128 karakteres jelszó, kötelező karakterösszetétel nélkül, egyező megerősítéssel. E-mail, e-mail-megerősítés és jelszó-visszaállítás nem része az alapváltozatnak.
- Regisztrációhoz CSRF-védelem és próbálkozáskorlátozás kell. Hibás vagy foglalt név nem hozhat létre részleges fiókot; érthető hiba szükséges.
- 15 perces frissítési érvényesség mozi–dátum páronként. API-hibánál korábbi adat csak látható figyelmeztetéssel és időbélyeggel használható; korábbi adat nélkül szolgáltatási hiba jelenik meg.
- `Europe/Budapest` helyi időből UTC-tárolás és helyes megjelenítés/export. Az üres watchlist érvényes, esemény nélküli ICS-t ad. Régi/lejárt mentett vetítés megmarad, látható jelöléssel.
- A konkrét runtime-/csomagverziók kompatibilitását és rögzítését P2-ben, a mérési és helyreállítási célokat a kapcsolódó későbbi lépésekben kell véglegesíteni.

## 3. Kiinduló funkciók és konfiguráció

| Felület/komponens | Jelenlegi működés |
|---|---|
| `GET /` | Watchlist- és exportkönyvtár-sessionállapot inicializálása, átirányítás a főoldalra. |
| `GET /main/` | Alapértelmezetten a holnapi vetítések lekérése; dátum, cím, maximális játékidő és mozi szerinti szűrés. A találatok a sessionbe kerülnek. |
| `GET /movies/` | A holnapi vetítések filmjeinek megjelenítése, előzetesekkel. |
| `GET /main/api/add-to-watchlist/<event_id>` | Hozzáadás a sessionben lévő találatokból, bejelentkezés nélkül. |
| `GET /main/api/remove-from-watchlist/<event_id>` | Eltávolítás a sessionlistából. |
| `GET /watchlist/`, `POST /watchlist/reset`, `POST /watchlist/export` | Lista megnyitása, ürítése és ICS-letöltése. |
| `GET /event-planner`, `GET /show-movies` | Átirányítás a watchlistre, illetve a filmoldalra. |
| `GET /error/` és 404/500-kezelők | Hibaoldal; a kezelők átirányítanak, a végső hibaoldal HTTP 200 választ ad. |

A konfiguráció forrása jelenleg a kód, nem környezetváltozó:

- [app.py](../app.py): indulásonként véletlen `SECRET_KEY`, `SESSION_PERMANENT=False`, `SESSION_TYPE=filesystem`; exportkönyvtár a munkakönyvtár `uploads` alkönyvtára. A `watchlist`, `fetched` és `UPLOAD_FOLDER` sessionadat.
- [pycin.py](../pycin/pycin.py): rögzített Cinema City API-cím és mozik, `LANGUAGE=en_GB`, `UNTIL_DATE=2020-12-31`. A vetítéslekérés folyamaton belüli LRU-cache-t használ, időalapú lejárat nélkül; nincs explicit timeout vagy HTTP-státuszellenőrzés.
- [watchlist-vezérlő](../pycinwa/watchlist/controller.py): közös `watchlist.ics` fájl, exportonként véletlen UID és időzóna nélküli vetítési idő.
- [requirements.txt](../requirements.txt): UTF-16 kódolású, `~=` verziótartományokkal; requests 2.31, Flask 3.0, Flask-Session 0.8, mock 5.1, icalendar 5.0 és setuptools 65.7 alapvonal. Ez nem tranzitív függőséglock.
- [setup.py](../setup.py): részben eltérő, verziókorlát nélküli függőséglista; nincs rögzített Python-minimum.
- [tox.ini](../tox.ini): alapértelmezett `py310`, `cover`, `flake8`, `bandit` környezetek; coverage-küszöb 50%. A lint a pycinwa/tests/pycin és setup.py fájlokat, a Bandit csak a pycinwa könyvtárat vizsgálja.
- [.gitignore](../.gitignore): kizárja a sessionkönyvtárat, virtuális környezetet, `.env`-et és tesztcache-t. A korábbi `uploads/watchlist.ics` verziózott fájl; az exportkivezetéskor P4-ben el kell távolítani a runtime-artifactot.

Nincs még adatbázis, migráció, felhasználói fiók, Docker/Compose vagy CI. Az alkalmazás fejlesztői szerverrel indul.

## 4. Ellenőrzött kiinduló utak

A [nyolc baseline teszt](../tests/test_baseline.py) Flask tesztklienssel, szintetikus vetítéssel és mockolt API-val fut. A session/export ideiglenes könyvtárba kerül, nem a fejlesztő meglévő adataiba. **Nem élő Cinema City-, böngésző-, PostgreSQL- vagy konténerteszt.**

| ID | Előfeltétel és lépések | Megfigyelt eredmény / teszt |
|---|---|---|
| B1 | Kezdőoldal → keresés rögzített dátummal és szűrőkkel → nem illeszkedő cím → filmoldal. | Megfelelő találat, majd üres session-találatlista; filmoldal HTTP 200. `test_search_filters_and_movie_page` |
| B2 | Kezdőoldal és keresés → hozzáadás → lista → export → törlés → ürítés → üres export. | Cím és 18:00–19:30 időpont visszaolvasható az ICS-ből; ürítés után nincs esemény. `test_watchlist_export_remove_and_reset` |
| B3 | Mentett vetítés mellett ismeretlen azonosító hozzáadása/törlése → helyes törlés és ismételt hozzáadás. | Hibánál átirányítás a hibaoldalra, változatlan lista; javítás után sikeres művelet. `test_unknown_screening_preserves_list_and_can_be_corrected` |
| B4 | Új kliens közvetlenül a hozzáadási végpontot vagy főoldalt nyitja meg, inicializálás nélkül. | `KeyError`; a sessionállapot hiánya nincs kezelve. `test_missing_initialization_raises_key_error` |
| B5 | Inicializált kliens hibás dátumot, majd nem számszerű maximális játékidőt ad. | `ValueError`, nem felhasználó által javítható validációs válasz. `test_invalid_filters_raise_value_error` |
| B6 | Mentett lista mellett kontrollált API-timeout → lista megnyitása/export. | A keresésből a timeout kivétel továbbterjed; a már mentett lista és export továbbra is olvasható. `test_upstream_timeout_propagates_but_saved_list_is_readable` |
| B7 | Nem létező URL megnyitása, átirányítás követése. | HTTP 302 → HTTP 200 hibaoldal, nem végső 404. `test_not_found_redirects_to_http_200_error_page` |
| B8 | Azonos vetítés kétszeri hozzáadása → kétszeri export. | Duplikált lista és két naptáresemény; az UID két export között változik. `test_duplicates_and_export_uid_changes_are_current_behavior` |

A B4–B6 kivételeket a tesztek `TESTING=True` mellett ellenőrzik; normál módban a Flask 500-kezelője veszi át őket. A hibás viselkedést rögzítő tesztek a P3/P4 javításaival együtt átírandók a célzott szerződésre. A B1–B3 a jelenlegi sikeres és javítható hibás utak bizonyítéka, nem a jövőbeli hitelesített F1–F3 teljesítése.

## 5. Tesztparancsok és futási eredmény

A parancsokat a repository gyökerében, PowerShellből kell futtatni. A most ellenőrzött interpreter **Python 3.12.10**; ez nem végleges támogatási tartomány vagy Python-verzióváltási döntés.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r .\requirements.txt pytest==8.3.5 tox==4.24.1
.\.venv\Scripts\python.exe -m pytest --collect-only -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m tox run -e py312 -- -q -p no:cacheprovider
```

| Ellenőrzés | 2026-11-06 eredmény |
|---|---|
| Eredeti két tesztfájl explicit futtatása | **5 passed**. |
| Eredeti automatikus discovery | **0 teszt**, mert a `*_tests.py` fájlok nem feleltek meg a pytest alapmintáinak. |
| P1 utáni automatikus discovery és futás | **13 tests collected; 13 passed**: 5 eredeti + 8 baseline teszt. |
| Javított TOX `py312` elkülönített környezetben | **13 passed; py312 OK**. |
| TOX `py310` | **SKIP / evaluation failed**: nincs Python 3.10 interpreter. Nem sikeres ellenőrzés. |
| `cover`, `flake8`, `bandit` | P1-ben nem futtatott; nincs állítás a sikerükről. |

P1-ben a TOX pytest-függősége explicit lett, a runner `python -m pytest`, a discovery-minták megtartják az eredeti fájlokat és az új teszteket is. A coverage-parancs is ugyanezt a tesztkészletet célozza. A `py310` alapértelmezés változatlan maradt.

Egyéb meglévő parancsok: `python -m tox run -e cover`, `python -m tox run -e flake8`, `python -m tox run -e bandit`; a teljes `python -m tox` a `py310` interpretert is igényli.

A tényleges P1-futtatás virtuális környezete és TOX-munkakönyvtára a Copilot sessiontárolóban volt, nem globális telepítésben. Ellenőrzött fő csomagok: pytest 8.3.5, tox 4.24.1, Flask 3.0.3, Flask-Session 0.8.0, requests 2.31.0, icalendar 5.0.14, mock 5.1.0.

Figyelmeztetések: elavult filesystem session és `datetime.utcnow()`; a teszt izolációjához használt `SESSION_FILE_DIR` szintén elavult. A runner környezetében requests-függőségi figyelmeztetés is megjelent a TOX tranzitív csomagjaival együtt; az elkülönített `py312` tesztkörnyezetben nem. Az első pytest-cache-írás hozzáférési figyelmeztetést adott; a végleges ellenőrzések cacheprovider nélkül futottak. Ezeket nem tüntettük el alkalmazásmódosítással.

A 13 kiinduló teszt nem a terv szerinti 9 unit + 8 integrációs + 7 rendszerteszt teljesítése.

## 6. Architektúradöntés és indoklás

```text
Böngésző -- Flask monolit (WSGI)
                  |          |
             PostgreSQL   Cinema City API
             tartós volume   időkorlátos lekérés
                  |
            saját watchlist -> memóriából ICS-letöltés
```

- **Monolit:** egy fő számára átlátható; a keresés, hitelesítés és export nem igényel külön szolgáltatást vagy workert. A későbbi konténerben WSGI-szerver kell.
- **PostgreSQL + SQLAlchemy/Alembic:** kapcsolatok, egyediség, tranzakciók és verziózott séma; a felhasználói lista független lesz a cookie/session és konténer életciklusától. PostgreSQL csak belső hálózaton, megőrzött volume-mal.
- **Flask aláírt cookie-session:** csak hitelesítési/CSRF-állapot, stabil környezeti titkos kulccsal; üzleti adat és exportútvonal nélkül. A fájlrendszeres Flask-Session kivezetendő.
- **Kérésvezérelt frissítés és memóriabeli ICS:** egyszerű működés worker nélkül; explicit frissítési állapot, tranzakciós adatcsere, nincs közös exportfájl.
- **Compose → kind/Argo CD:** előbb reprodukálható alkalmazás/adatbázis, majd deklaratív, elkülönített staging/éles jellegű környezet és Gitben tárolt kívánt image-digest. Helyi kind nem valódi magas rendelkezésre állás és nem véd hostvesztés ellen.
- **GitHub Actions/GHCR:** a tesztelt image és commit/digest összerendelése; CD ugyanazt az artifactot használja.
- **Verziózott kind-létrehozó szkript és konfiguráció:** a helyi infrastruktúra újraépítésének indokolt, felhő nélküli alternatívája; Docker/WSL2 telepítése dokumentált kézi előfeltétel. Ennek oktatói elfogadása és a tényleges reprodukció P7-ben igazolandó.
- **Prometheus/Grafana:** kis kardinalitású HTTP/API/adatbázis-metrikák és dashboard; az SLO-k későbbi mérési célok, nem már mért rendelkezésre állás.

## 7. P2-ben megvalósítandó céladatmodell

Ez tervezett logikai séma, **nem elkészült migráció**. A külső azonosítók szövegek; az adatbázis-időpontok `timestamptz` értékek, UTC-re normalizált be-/kimenettel.

| Tábla | Kulcsok és mezők | Invariáns |
|---|---|---|
| `users` | Belső `id` PK; `username`, `username_normalized`, `password_hash`, `created_at`. | A normalizált, kisbetűs név egyedi és kötelező; csak sózott jelszóhash tárolható. |
| `cinemas` | Szöveges külső `id` PK; `name`. | Külső moziazonosító megőrzése. |
| `movies` | Szöveges külső `id` PK; `name`, pozitív `length_minutes`, opcionális `video_link`/`poster_link`, `attributes` JSONB. | Validált játékidő és cím; attribútumok strukturált listája. |
| `screenings` | Belső `id` PK; `external_id`, `cinema_id` FK, `movie_id` FK, `starts_at`, `booking_link`, `sold_out`, `attributes` JSONB, `updated_at`, `is_current`. | Egyedi `(cinema_id, external_id)`; nem feltételezünk globálisan egyedi külső vetítés-id-t. |
| `watchlist_items` | `(user_id, screening_id)` összetett PK/FK; `created_at`. | Egy felhasználó ugyanazt a vetítést csak egyszer mentheti; minden művelet saját felhasználóra szűrt. |
| `fetch_state` | `(cinema_id, local_date)` összetett PK; `last_success_at`, nemnegatív `result_count`. | A `local_date` budapesti naptári nap. A 0 találatos siker tárolt állapot, nem „még nem lekért” adat. |

Kapcsolatok: `users 1:N watchlist_items N:1 screenings N:1 movies`, illetve `screenings N:1 cinemas` és `fetch_state N:1 cinemas`.

Szükséges indexek: vetítés `(cinema_id, starts_at)` és `movie_id`; watchlist `screening_id` a hivatkozásokhoz. Az összetett watchlist-kulcs a felhasználónkénti lekérést is támogatja.

Mentési szerződés:

1. API-válasz validálása után a film-/vetítés-upsert, a lekért mozi–nap korábbi vetítéseinek `is_current` jelölése és a sikeres `fetch_state` frissítése egy tranzakcióban történik. Azonos mozi–nap konkurens frissítéseit össze kell hangolni.
2. Hibás/timeoutos lekérés nem módosítja a korábbi sikeres adatot vagy annak sikeridőpontját. Az üres sikeres válasz viszont valódi, tárolt frissítés.
3. A watchlist által hivatkozott vetítés nem törölhető műsorfrissítéskor; az idegen kulcs védi a hivatkozást. A felületen az elmúlt időpont vagy nem aktuális adat jelölést kap.
4. A végpontok belső vetítésazonosítót oldanak fel az adatbázisból, nem a sessionben tárolt objektumot. Hiányzó id explicit hibát ad, nem új, kitalált vetítést.
5. A felhasználói egyediséget az adatbázis is kikényszeríti, párhuzamos regisztráció esetén is. Fióklétrehozás tranzakciós; csak sikeres commit után kezdődhet az automatikus bejelentkezés.
6. ICS UID az adatbázisban mentett vetítés stabil azonosítójából, exportonkénti véletlen generálás nélkül.

## 8. Elkülönítés, további lépések és AI-ellenőrzés

- Korábbi alkalmazás: keresés, filmoldal, session-watchlist és ICS. Új P1-hozzájárulás: egyeztetett döntések, kiinduló bizonyítékok, nyolc karakterizáló teszt és tesztfelderítés/runner rendezése.
- A [pycin forrásfejléce](../pycin/pycin.py) külső szerzőt és MIT-licencet jelöl; a saját projekt [MIT-licence](../LICENSE) ettől külön forrás. A teljes upstream licencszöveg és forráshivatkozás összegyűjtése a külső komponensek dokumentációjának későbbi feladata; a fejléc önmagában nem teljes licencaudit.
- AI-javaslat: kezdetben CLI-s fióklétrehozás webes regisztráció nélkül. Felhasználói javítás: webes regisztráció kötelező, siker után automatikus bejelentkezés. Ez átvezetve a funkciókon, adatmodellen és tesztterven.
- AI-val készített baseline-tesztek ellenőrzése: előbb az eredeti 5 teszt, majd mind a 13 teszt és az elkülönített TOX-futtatás sikeres; az eredeti nulla tesztes discovery mért hibája megszüntetve. A felhasználói döntések jóváhagyottak, az új forráskód manuális felhasználói felülvizsgálata nem állított tény.

**Következő lépés P2:** verziók és függőségek összehangolása/rögzítése, PostgreSQL + Compose-volume, SQLAlchemy-modellek, Alembic-migrációk, tiszta adatbázis és új kapcsolattal történő visszaolvasás tesztjei. P3 hozza a regisztrációt/hitelesítést; P4 az API-/exporthibák javítását; P5 a teljes háromkategóriás tesztbizonyítékot.

**P1 utáni állapot:** a [P2-jegyzőkönyv](p2-adatbazis-es-ellenorzes.md) rögzíti a megvalósított adatbázisréteget és a natív PostgreSQL-ellenőrzést. Ez a P1-dokumentum továbbra is a történeti kiinduló állapotot írja le; a konténeres ellenőrzés felhasználói kérésre függőben maradt.
