# P5: elfogadási tesztek, reprodukció és CI

## Státusz és korlátok

2026. november 6. A P5 implementációja elkészült; **a teljes konténeres elfogadás még nincs igazolva**.
A felhasználó kérésére P2, P3 és P4 valódi Docker-futását sikeresnek feltételezzük.
Ez előfeltétel, nem új futási bizonyíték, és nem írja felül a történeti jegyzőkönyveket.

Ebben a munkában nem futott Docker-parancs, konténer, adatbázis-szerver, böngésző,
image-build vagy tiszta környezeti telepítés. Csak a már meglévő Python-környezet
offline tesztjei, lint, tesztgyűjtés, szintaktikai ellenőrzések és kis erőforrásigényű
függőségi lockgenerálás futott. Chromiumot és új csomagokat nem telepítettünk.

## Megvalósítás

- [Kilenc unit eset](../tests/acceptance/test_unit.py), [nyolc integrációs eset](../tests/acceptance/test_integration.py)
  és [hét rendszerszintű eset](../tests/acceptance/system/test_system.py).
  Mindegyik külön tesztfüggvény, paraméterezéssel mesterségesen növelt esetszám nélkül.
- A korábbi regressziós készlet változatlanul megmarad; nem része a 24-es darabszámnak.
  Az új infrastruktúra külön [regressziós teszteket](../tests/test_p5_infrastructure.py) kapott.
- [JUnit-kapu](../scripts/check_p5_report.py): kategóriánként pontosan U1–U9, I1–I8,
  illetve S1–S7 szükséges. Hiány, duplikáció, idegen teszt, skip, failure vagy error hibát jelent.
  A nulla begyűjtött teszt pytest-hiba is; egy zöld offline futás nem teljes P5-bizonyíték.
- [CI](../.github/workflows/ci.yaml): push esetén lint, U1–U9 és offline regresszió,
  legalább 50% alkalmazáslefedettséggel; pull request esetén ehhez automatikusan
  PostgreSQL-integráció és böngészős rendszerellenőrzés is társul.
  Kézi `workflow_dispatch` esetén ezekhez továbbra is
  `run_container_checks=true` szükséges. Az integráció után fut a rendszerszintű job,
  nem párhuzamos memóriaigényes terhelésként.
  A JUnit- és coverage-riport commitazonosítós artifactként, hiba esetén is feltöltődik.
- [Runtime Dockerfile](../Dockerfile): rögzített Python-alapkép, hash-ellenőrzött runtime
  csomagok, nem root felhasználó, Gunicorn, két web worker és workerenként két szál.
  A [normál Compose](../compose.yaml) loopback HTTP-portot, belső adatbázishálózatot,
  külön kifelé elérő alkalmazáshálózatot, read-only fájlrendszert és 32 MiB tmpfs-t ad.
  Az API-frissítés külön, azonos image-ből futó háttérworkert használ. A migráció
  külön, explicit művelet marad; egyik worker sem migrál.
- [Health végpontok](../pycinwa/health.py): `/health/live` függőségmentes;
  `/health/ready` adatbázist és `0003` sémaverziót ellenőriz, eltérés/kiesés esetén
  naplózott 503-mal. Bejelentkezett cookie sem indít felhasználóbetöltést ezeken.
  `X-App-Version` minden válaszon megjelenik; a verzió a build `APP_VERSION` argumentuma.

## A 24 eset és a felhasználói utak

| ID | Megvalósított ellenőrzés |
|---|---|
| U1 | Vetítés külső azonosítója, film-/mozikapcsolata, mezői, Budapest→UTC időpontja. |
| U2 | Film címe, hossza, azonosítója, linkjei, attribútumai. |
| U3 | Mozi azonosítója és neve. |
| U4 | Együttes cím/hossz/mozi szűrés, inkluzív hosszkorlát, összes mozi kapcsoló. |
| U5 | Egyedi filmek, üres és több vetítésben ismétlődő bemenetből. |
| U6 | Hibás dátum és nem pozitív/nem numerikus hossz: 400, lekérés nélkül. |
| U7 | ICS-kezdés/befejezés, napváltás, tavaszi/őszi DST, hibás helyi idő elutasítása. |
| U8 | Hibás típus, hiányzó mező és ismeretlen film: explicit API-validációs hiba. |
| U9 | Név-/jelszóhatárok, megerősítés, helyes/hibás jelszó és ismeretlen fiók. |
| I1 | Tiszta és korábbi sémából történő migráció, ismételhetőség, adatmegőrzés, modell-összevetés. |
| I2 | Valódi helyi HTTP→worker→validáció→PostgreSQL, ismételt frissítés duplikáció nélkül. |
| I3 | Worker által kezelt API-kiesés: mentett stale adat megőrzése és későbbi helyreállás. |
| I4 | Watchlist hozzáadás, duplikációmentesség, visszaolvasás, törlés és ürítés. |
| I5 | Két fiók listáinak izolációja és névtelen hozzáférés elutasítása. |
| I6 | HTTP ICS parserrel: üres lista, MIME/cache, cím, UTC-kezdés/befejezés és UID. |
| I7 | Újracsatlakozás utáni tartósság és részleges tranzakció visszagörgetése. |
| I8 | Hibás/ütköző regisztráció, hash, tiszta belépési session, CSRF, kilépés és közös throttle. |
| S1 | F1–F2: valódi böngészős szűrés, bejelentkezés, hozzáadás, lista és letöltés. |
| S2 | F3: böngészőből hibás hozzáadás, változatlan export, majd sikeres ismétlés. |
| S3 | F4: kontrollált kiesés, stale figyelmeztetés, privát export, cache nélküli 503, helyreállás. |
| S4 | App/DB restart és csere megőrzött tesztvolume-mal, új böngészős bejelentkezés. |
| S5 | pg_dump→külön üres adatbázis→pg_restore, új belépés és azonos ICS. |
| S6 | Két kompatibilis, külön verziójú runtime artifact váltása/visszaállítása, verzió és ICS. |
| S7 | F5: hibás/helyes regisztráció, automatikus belépés, mentés, kilépés, hibás jelszó, új böngésző. |

Az S6 kezdeti kiadásváltási smoke-teszt: az első kiadás hiányában ugyanannak a forrásnak
két külön buildverzióját (`p5-previous`, `p5-current`) csomagolja. Nem állít történeti
alkalmazáskód-változásról vagy inkompatibilis migrációról bizonyítékot. A valódi registry
digestekkel vezérelt kiadás/rollback és annak kompatibilitási szabályai P6–P7 feladatai.
S5 előkészíti a helyreállítási bizonyítékot, de nem helyettesíti a P9 üzemeltetési
mentési eljárását, RPO/RTO-mérését vagy egy ténylegesen lefuttatott visszaállítást.

## Izoláció és determinisztikus API

A [helyi HTTP-helyettesítő](../tests/acceptance/api_stub.py) rögzített filmeket és
a kért dátumhoz tartozó időpontokat szolgáltat; success/error/invalid/timeout módja vezérelhető.
Nem továbbít semmit a Cinema Citynek. Az integráció külön generált PostgreSQL-adatbázist
hoz létre tesztenként; a `TEST_DATABASE_URL` felhasználójának CREATEDB kell.
Hiányzó adatbázis esetén explicit skip van, amelyet az elfogadási riportkapu elutasít.

A [rendszerteszt-fixture](../tests/acceptance/system/conftest.py) csak
`P5_RUN_CONTAINERS=1` mellett indul. A [külön teszt-Compose](../compose.p5.yaml)
véletlen `pycinwa-p5-<uuid>` projektet, generált titkokat és saját volume-okat használ.
Üres env-fájlt ad át, tehát a helyi `.env` nem kerül beolvasásra. A hálózat internal,
a hostportok véletlen loopback portok. A böngésző külső HTTPS-erőforrásait letiltja.
Tesztenként tiszta projekt indul; a teardown csak annak saját volume-jait törli.
A két tesztimage külön generált nevet kap, a teljes készlet végén eltávolításra kerül.
A mentés csak a tesztben létrehozott fiókot és listát tartalmazza.

## Reprodukció

A már telepített környezetben, a repository gyökeréből, szolgáltatások nélkül:

```powershell
$env:TEST_DATABASE_URL = ""
$env:P5_RUN_CONTAINERS = ""
.\.venv\Scripts\python.exe -m flake8 app.py pycin pycinwa tests scripts setup.py
.\.venv\Scripts\python.exe -m pytest tests\acceptance --collect-only -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m pytest tests\acceptance\test_unit.py -q -p no:cacheprovider --junitxml=reports\unit.xml
.\.venv\Scripts\python.exe -m scripts.check_p5_report unit reports\unit.xml
.\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --cov=app --cov=pycin --cov=pycinwa --cov-report=xml:reports\coverage.xml --cov-report=term --cov-fail-under=50 --junitxml=reports\offline.xml
```

A tiszta környezeti receptet a CI tartalmazza: checkout, Python 3.12.10,
`pip install --require-hashes -r requirements-dev.txt`, majd a kategóriák és riportkapuk.
A böngészőcsomag külön [hash-lockban](../requirements-browser.txt) van, a normál runtime
és offline fejlesztői telepítés nem húz be Playwrightot vagy Chromiumot.
A későbbi rendszerteszthez a CI a dev- és browser-lockot együtt telepíti, utána a pontos
Playwright-verzióhoz tartozó Chromiumot tölti le. A böngészőbináris nem a pip-lock része.

Később, ha a szolgáltatások és nagyobb erőforrásigény engedélyezettek:

1. Pull request automatikusan elindítja a konténeres jobokat; ezen kívüli kézi
   futtatáshoz a GitHub Actions **P5 verification** workflowban be kell kapcsolni
   a **run_container_checks** jelölőt.
2. Megkövetelni a unit **9/9**, integration **8/8**, system **7/7** sikeres riportkaput.
3. Ellenőrizni a PostgreSQL-regressziót és letölteni a commitazonosítós artifactokat.
4. A valós eredményt ehhez a jegyzőkönyvhöz hozzáadni; sikert előre nem bejegyezni.

Alternatív kategóriafuttatás a meglévő tox-eszközzel: `tox -e unit`,
`tox -e integration` és `tox -e system`. Az utóbbi kettő csak engedélyezett környezetben:
integrációnál külön `TEST_DATABASE_URL`, rendszertesztnél telepített Chromium és
`P5_RUN_CONTAINERS=1` kell. Ezek a tox-környezetek most nem lettek létrehozva/futtatva.

## Tényleges, offline bizonyíték

| Ellenőrzés | Mért eredmény |
|---|---|
| flake8: app, pycin, pycinwa, tests, scripts, setup | Sikeres. |
| Elfogadási discovery | Pontosan 24 eset: 9 unit + 8 integráció + 7 rendszer. |
| Unit JUnit és riportkapu | 9/9 sikeres, nulla skip. |
| Teljes szolgáltatás nélküli pytest | **172 passed, 37 skipped**. |
| Alkalmazás-utasításlefedettség | **96,28%**, 833 utasításból 802 lefedve; health modul 100%. |
| Compose/CI YAML | YAML-szintaxis és kézi CI-opt-in feltételek ellenőrizve; nem Compose-validáció. |
| Python-szintaxis | Pylance ellenőrizte a health modult és a rendszer-fixture/teszt fájlokat. |

A 37 skip: **22 korábbi PostgreSQL-regresszió + 8 P5 integráció + 7 P5 rendszer**.
A lefedettség mockolt offline alkalmazáságakat mér, nem a PostgreSQL vagy Gunicorn működését.
A riportok helyben a Git által figyelmen kívül hagyott `reports` könyvtárban találhatók.

**Hátralévő elfogadás:** tiszta Linux-függőségtelepítés, valódi image-build és Compose-validáció,
Gunicorn/readiness/read-only működés, I1–I8, S1–S7, valamint a GitHub Actions éles futása.
Ezeket ebben a körben nem futtattuk és nem tekintjük igazoltnak.
