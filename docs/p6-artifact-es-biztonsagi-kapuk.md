# P6: registry, SBOM, titok- és sérülékenységi kapuk

## Státusz és jóváhagyott döntések

2026. november 6. A P6 implementációja és könnyű offline ellenőrzése elkészült;
**a tényleges image-vizsgálat, SBOM-generálás és GHCR-publikálás még nem futott**.
A felhasználó kérésére a korábbi lépések konténeres ellenőrzéseinek sikerét
előfeltételként feltételezzük. Ez nem új mérés, és nem módosítja a történeti
jegyzőkönyveket. A későbbi kiadási pipeline nem helyettesíti feltételezéssel a kapukat:
az adott kiadás összes ellenőrzését ténylegesen újra lefuttatja.

### Aktuális Alpine-image ellenőrzés (2026. december 10.)

Az alkalmazás és tooling image Python 3.12.13 Alpine-on, a PostgreSQL `19-alpine`
image-en fut; mindhárom alapkép digesttel rögzített. A P2 Compose-ellenőrzés
**298 teszttel sikeres, 9 kihagyással**, és a runtime PostgreSQL 19 mellett
HTTP 200 readiness választ adott.

Trivy 0.76.2-vel, a 2026-12-10-i adatbázissal kapott image-eredmények:

| Image | CRITICAL | HIGH |
|---|---:|---:|
| Alkalmazás (`pycinwa:local`) | 0 | 0 |
| Tooling (`pycinwa-p2:alpine`) | 0 | 0 |
| PostgreSQL 19 Alpine | 1 | 25 |

A PostgreSQL image mind a 26 HIGH/CRITICAL találatát a Trivy a
`usr/local/bin/gosu` Go standard library csomagjához rendelte. A jelenlegi P6
release scan az alkalmazás-jelöltet vizsgálja; ez a külön adatbázis-image
eredmény nem része a P6 kapunak.

A 2026. november 6-i P6 implementáció idején nem futott Docker-parancs, konténer,
adatbázis-szerver, böngésző, image-build, Trivy-vizsgálat vagy távoli CI. Nem
telepítettünk új függőséget abban a munkamenetben.
Nyilvános upstream forrásból ellenőriztük a Trivy kiadását, Linux-binárisának
ellenőrzőösszegét és a JSON/SBOM-adatmodell érintett mezőit.
A YAML-konfigurációk offline tesztjéhez a már meglévő PyYAML 6.0.3 közvetlen
fejlesztői függőség lett; a hash-lockot pip-compile frissítette, csomagtelepítés nélkül.

A felhasználó jóváhagyta:

- A P1-ben kiválasztott GHCR használatát, **kizárólag kézzel indítható publikálással**.
  Publikálni csak a repository alapértelmezett főágáról, külön engedélyezett
  konténeres ellenőrzéssel lehet.
- **Minden HIGH és CRITICAL sérülékenység blokkol**, akkor is, ha még nincs javítása.
  A LOW, MEDIUM és UNKNOWN megmarad a riportban, de nem blokkol.
- Minden Trivy-titoktalálat blokkol, súlyosságtól függetlenül.
  Kezdetben nincs sérülékenységi vagy titokkeresési kivétel.
- Trivy végzi a fájlrendszeres függőség- és titokvizsgálatot, a runtime image
  sérülékenységi vizsgálatát és a CycloneDX SBOM előállítását.

## Megvalósítás és kiadási sorrend

A [CI workflow](../.github/workflows/ci.yaml) sorrendje:

1. **Offline:** a kiadási kérés előfeltételeinek ellenőrzése, lint, U1–U9,
   offline regresszió és alkalmazáslefedettség. A hibás publikálási kérés piros,
   nem csendben kihagyott kiadás.
2. **Source-security:** natív Trivy-függőségvizsgálat az összes felismert lockfájlon,
   köztük a runtime függőségeken, majd titokkeresés az aktuális checkoutban.
   Ez push/PR esetén is fut, de nem indít konténert.
3. **Integration:** pull requestnél automatikusan, kézi `workflow_dispatch` esetén
   csak `run_container_checks=true` mellett indul PostgreSQL; I1–I8 és a korábbi
   adatbázis-regressziók szükségesek.
4. **System:** pull requestnél az integráció sikerét követően automatikusan,
   kézi futtatásnál ugyanezen kifejezett engedély után
   épül egyetlen Linux amd64 kiadásjelölt, `APP_VERSION=<teljes commit SHA>` értékkel.
   A digesttel rögzített Python-alapkép építéskor megkapja az elérhető Debian
   biztonsági frissítéseket, ezután települnek a hash-lockolt Python-függőségek.
   Az image-et a helyi, tartalomcímzett konfigurációazonosítója alapján vizsgáljuk.
   A sérülékenységi riportnak OS- és Python-csomagokat is tartalmaznia kell.
   Az SBOM-nak ugyanazt az image ID-t és a runtime Python-komponenseket kell azonosítania.
5. A hét böngészős elfogadási eset **ezt az előre megépített image-et** használja;
   a fixture nem építi újra és nem törli a kiadásjelöltet. Az S6 külön
   `p5-previous` kompatibilitási csomagot használ a váltás/visszaállítás próbájához.
   A többi rendszerút a jelöltön indul. Az S6 a korábbi verzióról a jelöltre,
   majd vissza vált; továbbra sem történeti kódverziók kompatibilitási bizonyítéka.
   A health válaszban a jelölt commitverzióját is ellenőrizzük.
6. A [P6 riportkapu](../scripts/check_p6_release.py) újra ellenőrzi a pontos
   **9/8/7 sikeres** elfogadási esetet; a rendszer-JUnitban kötelező a
   `p6_image_id` és `p6_commit` tulajdonság. Összeveti az image inspect
   eredményét, az OCI revision címkét, az alkalmazás verzióját, a forrás- és
   image-vizsgálatot, a titokkeresési összesítőt és az SBOM-ot.
   Ebből készül a `candidate.json`, `tested-not-published` státusszal.
7. **Csak `publish_release=true` esetén**, a főági előfeltételek és minden előző
   kapu után kerül ugyanaz az image a `ghcr.io/<owner>/<repository>:sha-<teljes SHA>`
   címkére. Nincs új build és nincs `latest` címke.
8. A publikált manifestet a registryből **digesttel címezve** olvassuk vissza.
   A manifest saját SHA-256 digestjét és `config.digest` mezőjét is összevetjük
   a publikált referenciával, illetve a tesztelt helyi image ID-val.
   Csak siker esetén készül `release.json`, `published` státusszal és
   `ghcr.io/...@sha256:...` referenciával.

### Azonosítók és bizonyítékok

A helyi **image ID a konfiguráció digestje**, nem a registry-manifest digestje;
a kettőt nem szabad összekeverni. A registry-manifest config digestje teremti
meg közöttük a kapcsolatot. A tag újrafuttatáskor átírható: **telepítéshez a
`release.json` digestes referenciája az irányadó**, nem a SHA-tag feloldása.
P7/CD ezt az artifactot használja, és nem építhet új image-et.

P7-től a manifest `schema` mezője a migrációs headet és a verziózott migrációk
CRLF/LF-normalizált SHA-256 hashét is tartalmazza. Ez az azonos sémájú kiadás és
rollback szerződése; régebbi, ilyen mező nélküli artifacthoz új P6 futás kell.
A P7 a teljes archivált artifactot újraellenőrzi, nem csak a JSON digestjét olvassa.
Lásd a [P7 telepítési és visszaállítási eljárást](p7-gitops-es-kornyezetek.md).

A workflow commitazonosítós artifactjai:

| Artifact | Tartalom |
|---|---|
| `pycinwa-offline-<SHA>` | Unit JUnit, regressziós JUnit és alkalmazáslefedettség. |
| `pycinwa-source-security-<SHA>` | Teljes függőségi sérülékenységi JSON, kizárólag darabszámot és eszközverziót tartalmazó titokkeresési összesítő. |
| `pycinwa-integration-<SHA>` | Integrációs és adatbázis-regressziós JUnit. |
| `pycinwa-system-<SHA>` | Image inspect, image-sérülékenységek, `sbom.cdx.json`, rendszer-JUnit, az előző riportok, siker esetén `candidate.json` és publikáláskor `release.json`/registry-bizonyítékok. |

A kiadási JSON tartalmazza a commitot, image ID-t, futás URL-jét, a kapuszabályt,
az esetszámokat és minden kötelező bizonyíték SHA-256 ellenőrzőösszegét.
Ezek a fájlokat a kiadáshoz kötik; nem helyettesítenek kriptográfiai kiadói aláírást.
SBOM és riportok a workflow artifactjában vannak, nem GHCR OCI-referrerként.
Megőrzésük 90 nap; a beadáshoz/üzemeltetéshez a teljes artifactot időben archiválni kell.
A GHCR-image nem törlődik ettől automatikusan.

A push és a registry-visszaellenőrzés közötti hiba esetén maradhat tag a registryben,
de sikeresen validált `release.json` nélkül **nem kiadható**. A workflow összstátuszát
és a kiadási JSON meglétét együtt kell ellenőrizni.

## Sérülékenységi kapu és eszközbizalom

A [közös telepítő action](../.github/actions/setup-trivy/action.yaml) **Trivy 0.76.2**
natív Linux amd64 binárist tölt le, repositoryban rögzített SHA-256 ellenőrzőösszeggel.
Ezt most nem futtattuk. A [Trivy-konfiguráció](../trivy.yaml) nem enged
`.trivyignore` fájlt és nem szűri ki a javítás nélküli találatokat.
Az eszközverzióhoz a riportkapu is ragaszkodik.
A repository gyökerének `trivy fs` riportja `ArtifactType=repository` értéket kap;
a forráskapu ezt az értéket várja, helyi futtatáskor is.
Titokkereséskor a Trivy emellett `lang-pkgs` leltársort is adhat; ez csak
sérülékenységi mező nélkül fogadható el, és nem helyettesíti a `Secrets` találatok ellenőrzését.

A sérülékenységi riport minden súlyosságot megőriz; a saját kapu HIGH/CRITICAL
szinten blokkol. Fel nem ismert súlyosság, hibás/hiányzó JSON, hiányzó csomagleltár,
eltérő image, elnyomott találat vagy hibás SBOM nem értelmezhető sikernek.
Trivy-letöltési, adatbázisfrissítési és vizsgálati hibák szintén leállítják a kiadást;
nincs `continue-on-error` vagy kihagyásból gyártott siker.

A sérülékenységi adatbázis idővel változik: a rögzített image ma és később eltérő
eredményt adhat. A riport és a futás időpontja ezért a bizonyíték része.
Egy blokkolt kiadás javítása verziózott függőség-/alapképfrissítés, új lock,
új commit, új image és az összes kapu újrafuttatása. Automatikus kivétel,
`ignore-unfixed`, severity-csökkentés és zöldre állított hiba nincs.
Kivételi folyamat bevezetése új, külön jóváhagyandó döntés.

## Titokkezelés és vizsgálati korlátok

- Helyi `SECRET_KEY` és adatbázis-jelszó a nem verziózott `.env`/folyamatkörnyezetből
  jön; a meglévő inicializáló csak nem létező `.env`-et készít, generált titkokkal.
  Az alkalmazás továbbra sem tölti be magától ezt a fájlt.
- `.env` és virtuális környezet nem kerül Gitbe; a buildkörnyezetből a
  [dockerignore](../.dockerignore) is kizárja őket.
  Futási titkot nem adunk build argumentumban vagy image-környezeti változóként.
- A CI adatbázisa eldobható, szintetikus jelszót használ; a rendszertesztek saját
  generált adatbázis- és sessiontitkot kapnak.
- Publikáláshoz kizárólag a rövid életű `GITHUB_TOKEN` szükséges, csak a system
  job kap `packages: write` jogosultságot; az alapjog `contents: read`.
  Nincs repositoryban tárolt PAT. A login csak a kapuk után történik,
  elkülönített ideiglenes Docker-auth könyvtárban, kilépéskori kijelentkezéssel/törléssel.
  A package kezdeti létrehozását és a repository írási jogosultságát a GHCR-ben
  a tulajdonosnak engedélyeznie kell; jogosultsághiba nem kerülhető meg a pipeline-ban.
- A nyers titokriport csak a runner ideiglenes könyvtárába kerül. Nem írjuk ki
  a konzolra és nem töltjük fel, mert kódrészletet/illeszkedő titkot tartalmazhat.
  A biztonságos artifact kizárólag a találatok számát és a scanner verzióját tartalmazza.
- A Trivy az aktuális checkoutot vizsgálja, nem a teljes Git-történetet;
  az ismert minták felismerése nem bizonyítja minden lehetséges titok hiányát.
  Észlelt valódi titkot azonnal vissza kell vonni/rotálni; puszta törlése a
  legújabb commitból nem vonja vissza és nem tisztítja meg a történetet.
  Teljes történeti vizsgálat és incidenskezelés nem tekinthető most elvégzettnek.
- P7 titokátadása/környezetszeparációja külön feladat; most nincs Kubernetesben
  tárolt éles titok vagy automatikus telepítés.

## Offline bizonyíték és reprodukció

A már meglévő környezetben, a repository gyökeréből:

```powershell
$env:TEST_DATABASE_URL = ""
$env:P5_RUN_CONTAINERS = ""
$env:P6_IMAGE = ""
$env:P6_APP_VERSION = ""
.\.venv\Scripts\python.exe -m flake8 app.py pycin pycinwa tests scripts setup.py
.\.venv\Scripts\python.exe -m pytest tests -q -p no:cacheprovider --junitxml=reports\p6-regression.xml
.\.venv\Scripts\python.exe -m pytest tests\test_p6_release.py -q -p no:cacheprovider --cov=scripts.check_p6_release --cov-report=term-missing --cov-report=xml:reports\p6-gate-coverage.xml --cov-fail-under=90
```

Mért eredmény:

- **225 sikeres, 37 kihagyott** teszt; a 37 adatbázis-/konténer-/böngészős eset
  változatlanul halasztott. Ez nem teljes konténeres elfogadási bizonyíték.
- **53 P6 offline teszt**, a P6 kapu utasításlefedettsége **93,96%**.
- Teljes projektlint sikeres; az új Python-fájlok Pylance szintaxisellenőrzése sikeres.
  A kapuszkript Pylance-diagnosztikája üres. A tesztfájlnál a szerkesztő
  `pytest`/`yaml` importfeloldási figyelmeztetést jelzett; a meglévő `.venv`-ben
  mindkettővel sikeres volt a tényleges futás. Nem változtattunk szerkesztői interpretert.
- A tesztek lefedik a pontos 9/8/7 riportkövetelményt, titokriport-adatszivárgás
  megelőzését, javítás nélküli HIGH/CRITICAL blokkolását, hiányos és eltérő
  bizonyítékok elutasítását, a publikált manifest digestjének és image configjának
  összerendelését, valamint a kézi/főági kiadási workflow szerkezetét.
- A fixture-parancsokat teszt közben mockoltuk: **nem Docker-futtatással**
  igazoltuk, hogy a kívülről kapott jelölt nem épül újra és nem törlődik.
  A szintetikus JSON/XML minták nem valódi Trivy- vagy konténeres futásriportok.

## Később elvégzendő elfogadás

**Most ne indítsuk el.** A korlátozás feloldása után:

1. Commit/push után ellenőrizni kell a valódi offline és source-security jobot.
   Most nincs igazolt tiszta Trivy-sérülékenységi vagy titokvizsgálati eredmény.
2. A pull request automatikusan elindítja a konténeres ellenőrzéseket. Kiadásjelölt
   kézi ellenőrzéséhez az Actions felületén a főágon indítsd a workflow-t:
   `run_container_checks=true`, `publish_release=false` értékekkel.
   Ez konténert, Chromiumot, buildet, scan-adatbázisletöltést és image-vizsgálatot indít.
3. Ellenőrizni kell az I1–I8/S1–S7 riportokat, a valódi SBOM-ot, a jelöltazonosítót
   és a `candidate.json` fájlt. Valós találat esetén a jóváhagyott szabály szerint javítani kell.
4. GHCR-jogosultságok ellenőrzése után mindkét flag `true` értékével külön
   főági futás publikálhat. Ez ismét végigfut az összes kapun.
5. A `release.json` commitját, digestes referenciáját, ellenőrzőösszegeit és a
   letöltött SBOM-ot archiválni kell; P7 ugyanebből a digestből telepít.

P6 teljes, registryben igazolt elfogadása csak ezek után zárható le.
