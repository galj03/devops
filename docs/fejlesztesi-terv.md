# Pycinwa: fejlesztési és DevOps-megvalósítási terv

## 1. A dokumentum célja és státusza

Ez a terv a meglévő pycinwa alkalmazás továbbfejlesztését és a projektkövetelményekhez szükséges fejlesztési, tesztelési és üzemeltetési folyamat kialakítását írja le.

**A dokumentum tervezett munkát rögzít, nem megvalósítási vagy tesztelési bizonyíték.** A felsorolt feladatok csak ellenőrzött eredménnyel tekinthetők késznek.

**P1 lezárva 2026. november 6-án:** a felhasználói válaszokat, véglegesített architektúradöntéseket, céladatmodellt és ellenőrzött kiinduló utakat a [P1-jegyzőkönyv](p1-kiindulas-es-dontesek.md) rögzíti.

**P2 megvalósítva és natív PostgreSQL-en ellenőrizve 2026. november 6-án:** [adatbázisréteg, migrációk, rögzített verziók és tesztbizonyíték](p2-adatbazis-es-ellenorzes.md). A történeti jegyzőkönyvben a konténeres ellenőrzés függőben maradt; P3 előfeltételeként a felhasználó kérésére annak sikerét feltételezzük, új futási bizonyíték nélkül.

**P3 megvalósítva 2026. november 6-án:** [hitelesítés, adatbázisos felület és felhasználói watchlist](p3-hitelesites-es-watchlist.md). Történeti eredménye: 55 szolgáltatás nélküli teszt sikeres, 16 valódi PostgreSQL-teszt kihagyva. Nem futott Docker-parancs vagy szolgáltatásindítás.

**P4 megvalósítva 2026. november 6-án:** [API-hibakezelés, frissítési állapot, időzóna és párhuzamos ICS-export](p4-api-frissites-es-export.md). A felhasználó kérésére P2 és P3 valós Docker-futását sikeresnek feltételezzük; ez nem új mérési bizonyíték. 150 offline teszt sikeres, 22 valódi PostgreSQL-teszt kihagyva. P4 közben sem futott Docker-parancs, konténer, szolgáltatásindítás vagy memóriaigényes build.

**P5 implementálva, konténeres elfogadása függőben 2026. november 6-án:** [24 elfogadási eset, WSGI-csomagolás, CI és mért offline eredmények](p5-tesztek-es-ci.md). P2/P3/P4 valós Docker-sikerét a felhasználó kérésére feltételezzük, nem újramérjük. 172 teszt sikeres, 37 kihagyva, 96,28% alkalmazás-utasításlefedettség; a 9/8/7 kategória pontosan 24 esetként gyűjthető. Nem futott Docker-parancs, konténer, böngésző, adatbázis-szerver vagy image-build. A teljes integrációs/rendszerszintű CI csak külön kézi engedéllyel indítható. P5 teljes elfogadásához a halasztott futások szükségesek.

**P6 implementálva, valódi registry-/scan-ellenőrzése halasztva 2026. november 6-án:** [GHCR, CycloneDX SBOM, Trivy-kapuk, titokkezelés és commit/image/digest összerendelés](p6-artifact-es-biztonsagi-kapuk.md). A korábbi lépések konténeres sikerét a felhasználó kérésére feltételezzük. Publikálás kizárólag kézzel, a főágról, a konténeres ellenőrzések külön engedélyezésével történhet; minden HIGH/CRITICAL találat blokkol, kivétel nélkül. A rendszer ugyanazt a jelöltet teszteli, vizsgálja és publikálja. 225 offline teszt sikeres, 37 kihagyva; az 53 P6 teszt a riportkapu 93,96%-át fedi. Docker-parancs, konténer, böngésző, szerver, image-build, Trivy vagy távoli CI nem futott.

**P7 implementálva, valódi klaszteres elfogadása halasztva 2026. november 6-án:** [kind, elkülönített Kubernetes-környezetek, Argo CD és digestes kiadás/rollback](p7-gitops-es-kornyezetek.md). 42 új P7 eset, 95 sikeres célzott P6/P7 teszt; 96,43% P7 kiadáskezelő-lefedettség. Mindkét aktív overlay tényleges offline Kustomize-renderelése sikeres. Nincs kitalált kezdeti kiadás; Docker-parancs, konténer, klaszter vagy távoli CI nem futott. P9–P10 továbbra is tervezett munka.

**P8 implementálva, a P7-bootstrap OpenTofu-klaszteren való futtatása halasztva 2026. december 12-én:** [OpenTofu 1.12.6 a helyi kind-klaszterhez](../README.md#opentofu-local-kind-cluster-p8) a c5-galj03 labor mintájára (rögzített toolbox-konténer, helyi state, mentett terv, policy-ellenőrző wrapper). 31 offline teszt sikeres; egy eldobható klaszter valódi Docker Desktopon létrejött, a második terv „No changes”, a csere elutasítva, a védett törlés sikeres. A P7-bootstrap/Argo CD OpenTofu-klaszteren, a `pycinwa` nevű klaszter és a POSIX-hoszt nem lett kipróbálva.

**P9 megfigyelhetőségi fele megvalósítva és helyi terhelés alatt ellenőrizve 2026. december 12-én:** [OpenTelemetry → Collector → Prometheus → Grafana, SLI/SLO-szabályok, strukturált naplók, 10 terhelési eset](p9-megfigyelhetoseg-es-terheles.md) a c6-galj03 labor mintájára. A 8.3 pont minden eleme teljesül; mentési ütemezés, RTO/RPO és a CI-be kötés (javaslat a P9-dokumentumban) **még nyitott**.

Kiinduló források:

- [Projektkövetelmények](../../kovetelmenyek.txt).
- [Órai tananyagok](../../materials/).
- [Alkalmazásleírás](../README.md).
- [Alkalmazásindítás és jelenlegi session-konfiguráció](../app.py).
- [Cinema City integráció](../pycin/pycin.py).
- [Watchlist és naptárexport](../pycinwa/watchlist/controller.py).
- [Meglévő tesztek](../tests/) és [tox-konfiguráció](../tox.ini).

A követelményeket és tananyagokat tartalmazó hivatkozások a jelenlegi munkaterületre mutatnak; önálló repository esetén az elvárásokat ebben a dokumentációban kell visszakereshetően rögzíteni.

## 2. Rögzített követelmények és döntések

- A korábbi saját projekt felhasználása megengedett. A korábbi funkcionalitást, az átvett komponenseket és az új egyéni hozzájárulást külön kell bemutatni.
- Tesztkategóriánként lehetőség szerint **5–10 teszt** szükséges: unit, integrációs és rendszerszintű. Ez nem összesen 5–10 tesztet jelent.
- A sessionben tárolt watchlistet és lekért vetítési adatokat **PostgreSQL-adatbázis** váltja ki.
- A PostgreSQL külön konténerben fut; adatai tartós volume-on helyezkednek el.
- A watchlist **bejelentkezett felhasználói fiókhoz** kapcsolódik. Webes regisztráció, bejelentkezés és kijelentkezés szükséges; sikeres regisztráció után automatikus bejelentkezés történik.
- A session csak a hitelesített felhasználó azonosítóját és a szükséges bejelentkezési/CSRF-állapotot kezeli; watchlist, lekért vetítések és fájlelérési utak nem kerülnek bele.
- Kiválasztott megoldás a Flask beépített, aláírt cookie-alapú sessionje stabil, környezetből kapott titkos kulccsal, 8 órás abszolút élettartammal. A fájlrendszeres Flask-Session tárolás nem szükséges.
- Az adatnak túl kell élnie az alkalmazás és az adatbázis konténerének újraindítását. Az elfogadási ellenőrzés ezen túl a konténerek cseréjét is vizsgálja ugyanazon megőrzött adattárolóval.

### 2.1. Funkcionális alkalmasság

A jelenlegi rendszer jó alap: felhasználói belépési ponttal, külső Cinema City API-integrációval, kereséssel, watchlisttel és ICS-előállítással rendelkezik. Az API-adatok feldolgozása és a naptárexport túlmutat az alapvető CRUD-műveleteken.

A fő hiányok nem új üzleti funkciók, hanem az explicit adatmodell, a tartóssági garanciák, a dokumentált hibaút, a megbízható integráció és az ellenőrizhető DevOps-folyamat.

Nem cél mikroszolgáltatások, üzenetsor, külön háttérfeldolgozó, fizetési rendszer vagy közvetlen Google Calendar API-integráció bevezetése. Az ICS-importot fájlon keresztüli együttműködésként kell bemutatni.

## 3. Tervezett architektúra

```text
Böngésző, bejelentkezési sessionnel
              |
              v
Flask alkalmazás és HTTP-belépési pont
        |                      |
        v                      v
PostgreSQL                 Cinema City API
tartós adattárolón         időkorlátos adatlekérés
        |
        v
Watchlistből előállított ICS HTTP-letöltés
```

A helyi reprodukció javasolt alapja Docker Compose, alkalmazás- és adatbázis-szolgáltatással. Az alkalmazás éles jellegű futtatásához WSGI-szerver szükséges, nem a Flask fejlesztői szervere.

A PostgreSQL csak a belső alkalmazáshálózaton legyen elérhető; publikus adatbázisport nem szükséges. Fejlesztési elérés külön, dokumentált beállítással engedhető.

### 3.1. Adatmodell és lekérési állapot

Kiválasztott minimális táblák; a kulcsokat, mezőket és tranzakciós invariánsokat a [P1 céladatmodellje](p1-kiindulas-es-dontesek.md#7-p2-ben-megvalósítandó-céladatmodell) részletezi:

| Tábla | Szerep és fontos invariáns |
|---|---|
| `users` | Belső felhasználóazonosító, kis-/nagybetűtől függetlenül egyedi normalizált felhasználónév és biztonságos jelszóhash; nyers jelszó nem tárolható. |
| `cinemas` | Külső moziazonosító és név. |
| `movies` | Külső filmazonosító, cím, játékidő, előzetes és plakát hivatkozása, szükséges attribútumok. |
| `screenings` | Belső azonosító; mozin belül egyedi külső vetítésazonosító, film és mozi kapcsolata, időpont, foglalási link, telítettség, aktualitás és frissítési idő. |
| `watchlist_items` | Felhasználó és vetítés kapcsolata, idegen kulccsal a `users` táblára; a pár egyedi, így ismételt hozzáadás nem duplikál. |
| `fetch_state` | Mozi–dátum lekérés utolsó sikeres frissítése; üres eredmény is megkülönböztethető a még le nem kért adattól. |
| `auth_rate_limits` | P3-ban hozzáadott, workerfüggetlen hitelesítési próbálkozáskorlát; kliens-IP helyett HMAC-kulcs, időablak és atomi számláló. |

Feladatok:

- Adatbázis-hozzáférési réteg és verziózott sémamigráció kialakítása; javasolt SQLAlchemy és Alembic.
- Kapcsolatok, idegen kulcsok, egyediségi feltételek és szükséges indexek definiálása.
- A külső azonosítók következetes szöveges kezelése.
- API-adatok validálása és tranzakciós upsertje; hibás lekérés nem törölhet korábbi sikeres adatot.
- A mozi helyi időpontjának `Europe/Budapest` szerinti értelmezése, UTC-tárolása és helyes megjelenítése/exportja.
- A watchlist által hivatkozott vetítések megőrzése akkor is, ha már nincsenek a friss műsorban. A felület jelezze a lejárt vagy régi adatot.
- A `session['fetched']` helyett adatbázisból feloldott vetítésazonosító használata. Hiányzó azonosító ne hozzon létre kitalált vetítést.
- A `session['UPLOAD_FOLDER']` kiváltása alkalmazáskonfigurációval, vagy a fájltárolás teljes elhagyása memóriából történő ICS-letöltéssel.

A frissítés kezdetben kérésre történjen, mozi–dátum páronként 15 perces érvényességi idővel; nem szükséges ütemezett worker. A kiválasztott kezdőértéket mérés és az adatforrás használati feltételei alapján felül kell vizsgálni.

### 3.2. Bejelentkezés és felhasználóhoz kötött watchlist

- Regisztrációs és bejelentkezési oldal, hitelesítés és kijelentkezési művelet szükséges. Dokumentált CLI-paranccsal is hozhatók létre fiókok, biztonságos jelszóbekéréssel; ez nem váltja ki a kötelező webes regisztrációt.
- Regisztrációhoz felhasználónév, jelszó és jelszómegerősítés szükséges. E-mail, e-mail-megerősítés és jelszó-visszaállítás nem része az alapváltozatnak.
- A felhasználónév 3–64 karakteres, ASCII betű/szám/pont/kötőjel/aláhúzás lehet; egyedisége kis-/nagybetűtől független. A jelszó 12–128 karakteres, kötelező karakterösszetétel nélkül; a megerősítésnek egyeznie kell.
- A regisztráció CSRF-védett és próbálkozáskorlátozott; hibás vagy foglalt névnél érthető hiba jelenik meg, részleges fiók nem jön létre. Sikeres tranzakció után tiszta sessionnel automatikus bejelentkezés történik.
- A jelszót korszerű, sózott jelszóhashként kell tárolni, bevált könyvtári megoldással. Nyers jelszó, sessioncookie és titkos kulcs nem kerülhet naplóba vagy repositoryba.
- Sikeres hitelesítés előtt a korábbi sessionállapotot törölni kell; utána a session a felhasználó azonosítóját tartalmazza. Kijelentkezéskor a hitelesítési állapot megszűnik.
- A felhasználót minden védett kérésnél az adatbázisból kell feloldani; nem elég egy kliens által megadott `user_id` elfogadása.
- Minden watchlist-művelet, beleértve az exportot is, a bejelentkezett felhasználóhoz legyen korlátozva. Másik felhasználó listája nem olvasható és nem módosítható.
- A filmek és vetítések böngészése maradhat nyilvános. Watchlist hozzáadása, megnyitása, törlése, ürítése és exportja bejelentkezést igényel.
- Közvetlen védett oldalmegnyitás hitelesítés nélkül bejelentkezési oldalra vezessen; API-hívás megfelelő hitelesítési hibát kapjon. A visszatérési URL csak helyi, ellenőrzött cél lehet.
- A hibás bejelentkezés általános hibaüzenetet adjon, ne árulja el külön a felhasználónév létezését. A próbálkozások korlátozását és naplózását ki kell alakítani.
- A cookie éles HTTPS-környezetben `Secure`, minden környezetben `HttpOnly` és megfelelő `SameSite` védelemmel működjön. A session abszolút élettartama 8 óra, aktivitással nem hosszabbodik.
- A jelenlegi indulásonként véletlen `SECRET_KEY` helyett stabil, környezetből betöltött kulcs szükséges, azonos értékkel az alkalmazáspéldányok között. Kulcsrotációkor új bejelentkezés válhat szükségessé, de a watchlist nem veszhet el.
- A session lejárata, a cookie törlése vagy másik eszköz használata után ugyanazzal a fiókkal újra bejelentkezve ugyanaz a watchlist érhető el.
- A módosító GET-végpontok POST/DELETE jellegű műveletre álljanak át, a felülettel együtt. A bejelentkezést, kijelentkezést és watchlist-módosításokat CSRF-védelemmel kell ellátni.

Az adatbázisra váltás nem a teljes session megszüntetése és nem pusztán a Flask-Session SQL-backendre átállítása: az üzleti adatok explicit táblákba kerülnek, a session csak a hitelesítési állapotot kezeli. Jelszó-visszaállítás és minden eszközre kiterjedő session-visszavonás nem része az alapváltozatnak; az aláírt cookie-session korlátait dokumentálni kell.

### 3.3. Átállás a jelenlegi állapotról

- Fejlesztési alapváltozatként tiszta adatbázissal történő indulás tervezett; a jelenlegi ideiglenes watchlistek automatikus átvitele nem része a tervnek.
- Ezt az átállás előtt egyértelműen jelezni kell, és a régi listák ICS-exportját fel kell kínálni. Az export megőrzésre alkalmas, de nem jelent megvalósított visszaimportot.
- Ha a jelenlegi listák megőrzése szükségessé válik, külön, ellenőrzött importeljárás kell; a sessionfájlok vak deszerializálása nem elfogadható.
- Az üzleti adatok áthelyezése után a Flask-Session függőség, inicializálás és fájlrendszeres tárolási konfiguráció eltávolítandó; a Flask beépített sessionje megmarad a bejelentkezéshez.

## 4. Megbízható alkalmazásviselkedés

### 4.1. Külső API és hibák

- Konfigurálható API-alapcím és explicit kapcsolódási/olvasási timeout.
- HTTP-státusz, JSON-formátum és szükséges mezők ellenőrzése.
- Korlátozott újrapróbálás csak átmeneti, biztonságosan ismételhető olvasási hibákra; ne alakuljon ki hosszú, korlátlan várakozás.
- Az API elérhetetlensége és a valóban üres találati lista külön eredmény legyen.
- Korábbi adat használata esetén látható figyelmeztetés és frissítési idő jelenjen meg; ne legyen sikernek álcázott, csendes fallback.
- Korábbi adat hiányában érthető szolgáltatási hiba jelenjen meg. A mentett watchlist maradjon használható, ha az adatbázis elérhető.
- Hibás dátum és játékidő validált, felhasználó által javítható hibát eredményezzen.
- Az adatbázis kiesése ne ürítse a watchlistet és ne váltson át észrevétlenül memóriabeli tárolásra.
- A várt klienshibák és szolgáltatási hibák megfelelő HTTP-státuszt kapjanak; a hibaoldal ne fedjen el minden hibát `200 OK` válasszal.

### 4.2. Watchlist és ICS

- A hozzáadás legyen duplikációmentes; minden művelet kizárólag a bejelentkezett felhasználó saját listájára hasson.
- A jelenlegi keresés, filmoldal, watchlist és letöltés maradjon használható.
- Az export az adatbázisban tárolt lista alapján, memóriából készüljön, a külső API aktuális elérhetőségétől függetlenül.
- Kérésenként külön exportadat készüljön; a közös `watchlist.ics` fájl miatti párhuzamos felülírást meg kell szüntetni.
- Az ICS tartalmazzon helyes kezdő- és befejezőidőt, címet, időzónakezelést és stabil eseményazonosítót.
- Az üres watchlist exportja érvényes, esemény nélküli naptár legyen.

## 5. Dokumentálandó felhasználói folyamatok

Minden leírás tartalmazzon előfeltételeket, lépéseket, elvárt eredményt és a hozzá kapcsolódó ellenőrzés azonosítóját.

| Folyamat | Lépések | Elfogadási eredmény |
|---|---|---|
| F1: vetítés keresése | Oldal megnyitása, dátum és szűrők megadása, találatok ellenőrzése. | Csak a feltételeknek megfelelő vetítések jelennek meg; üres találat nem szolgáltatási hiba. |
| F2: watchlist és naptárexport | Bejelentkezés, vetítés hozzáadása, lista megnyitása, ICS-letöltés. | A felhasználóhoz kötött, adatbázisban mentett vetítés és annak helyes időpontjai szerepelnek a naptárban. |
| F3: hibás művelet és javítás | Bejelentkezés után nem létező vetítés hozzáadása, hiba megtekintése, érvényes vetítéssel ismétlés. | Érthető hiba, változatlan korábbi lista, majd sikeres hozzáadás. |
| F4: külső szolgáltatás kiesése | Bejelentkezett felhasználóval API-hiba előidézése kontrollált tesztkörnyezetben, mentett lista megnyitása/exportja, API helyreállítása. | A mentett lista nem vész el; a friss lekérés hibája látható, helyreállítás után a keresés újra működik. |
| F5: regisztráció, bejelentkezés és tartós hozzáférés | Hibás, majd érvényes webes regisztráció és automatikus bejelentkezés; vetítés mentése, kijelentkezés; hibás, majd helyes bejelentkezés és új kliensből saját lista megnyitása. | Hibás regisztráció nem hoz létre fiókot; siker után tiszta session és hozzáférés; hibás jelszóval/kijelentkezés után nincs hozzáférés; ugyanazzal a fiókkal a mentett lista újra elérhető. |

F1–F3 teljesíti a legalább három folyamatot és a hibás útvonalat. F4 további integrációs megbízhatóságot bizonyít. Ezek mellett külön üzemeltetési mentési és helyreállítási eljárás is szükséges.

## 6. Tesztterv

Cél: **9 unit + 8 integrációs + 7 rendszerszintű teszt, összesen 24 elkülönített teszteset**. Minden kategória az 5–10 darabos tartományban marad. A paraméterezett bemenetekkel nem szabad mesterségesen felduzzasztani a darabszámot.

A meglévő öt teszt újrahasználható, ha a megváltozott szerződéshez igazítjuk. Az objektumgyár-ellenőrzések az U1–U3 esetek alapjai; a két filmvezérlő-tesztet az U5 egy szélesebb, érdemi ellenőrzéssé foghatja össze.

### 6.1. Unit tesztek: 9 eset

Adatbázis, hálózat és futó HTTP-szerver nélkül, tiszta függvényekkel vagy célzott mockokkal.

| ID | Ellenőrzés |
|---|---|
| U1 | Vetítés létrehozása: azonosító, kapcsolatok és időpont helyes feldolgozása. |
| U2 | Film létrehozása: játékidő, cím és hivatkozások helyessége. |
| U3 | Mozi létrehozása: azonosító és név megőrzése. |
| U4 | Keresési szűrők: cím, játékidő és mozi együttes alkalmazása, határértékekkel. |
| U5 | Egyedi filmek kiválasztása: üres bemenet és több vetítésben ismétlődő film. |
| U6 | Dátum és játékidő validációja: hibás érték elutasítása az előírt hibával. |
| U7 | Naptáridőpontok számítása: időzóna, napváltás és óraátállítás. |
| U8 | API-válasz validációja: hiányzó mező vagy hibás típus ne hozzon létre érvénytelen domainadatot. |
| U9 | Fiókvalidáció és hitelesítés: név-/jelszóhatárok és megerősítés; helyes jelszó elfogadása, hibás jelszó és ismeretlen fiók elutasítása, célzott adattármockkal. |

### 6.2. Integrációs tesztek: 8 eset

Valódi, elkülönített PostgreSQL-adatbázissal és szükség szerint helyi HTTP API-helyettesítővel; az élő Cinema City nem kötelező tesztfüggőség.

| ID | Ellenőrzés |
|---|---|
| I1 | Sémamigrációk tiszta adatbázison és egy korábbi támogatott sémáról. |
| I2 | HTTP API-válasz feldolgozása és tranzakciós mentése; ismételt lekérés nem duplikál. |
| I3 | Timeout/hibás válasz esetén explicit hiba és a korábbi sikeres adatok megőrzése. |
| I4 | Watchlist hozzáadás, duplikációmentesség, visszaolvasás, törlés és ürítés a tényleges adattárral. |
| I5 | Két külön bejelentkezett felhasználó listájának izolációja és jogosulatlan olvasás/módosítás elutasítása. |
| I6 | HTTP ICS-export visszaolvasása naptárparserrel: cím, eseményszám, kezdés, befejezés, UID és üres lista. |
| I7 | Új adatbázis-kapcsolattal visszaolvasott watchlist azonos tartalmú; hibás tranzakció nem hagy félkész adatot. |
| I8 | Webes regisztráció valódi adattárral, normalizált névütközés és hibás bemenet elutasítása; automatikus bejelentkezés tiszta sessionnel, kijelentkezés és védett végpontok hitelesítése; hiányzó/hibás CSRF-token és próbálkozási korlát ellenőrzése. |

### 6.3. Rendszerszintű tesztek: 7 eset

A csomagolt alkalmazással, valódi adatbázissal és HTTP-n keresztül. A felhasználói útvonalak böngészőautomatizálással járják be a valódi felületet; javasolt Playwright.

| ID | Ellenőrzés |
|---|---|
| S1 | F1–F2: keresés, szűrés, bejelentkezés, hozzáadás, watchlist megnyitása és a letöltött ICS tartalmi ellenőrzése. |
| S2 | F3: hibás hozzáadás után a lista változatlan; érvényes ismétlés sikeres. |
| S3 | F4: kontrollált API-kiesés alatt a mentett watchlist és export használható; helyreállítás után friss keresés működik. |
| S4 | Adatmegőrzés az alkalmazás és a PostgreSQL konténerének újraindítása, majd cseréje után, ugyanazzal a volume-mal; új bejelentkezéssel is ugyanaz a saját lista érhető el. |
| S5 | Mentés visszaállítása külön, üres tesztadatbázisba; a visszaállított felhasználói fiókkal új bejelentkezés után a lista és export helyességének ellenőrzése. |
| S6 | Ellenőrzött új kiadás, majd korábbi kompatibilis kiadás visszaállítása; verzióazonosító és ugyanazon watchlist ellenőrzése. |
| S7 | F5: hibás/helyes webes regisztráció, siker utáni automatikus bejelentkezés, vetítés mentése; kijelentkezés utáni hozzáférés-elutasítás, hibás/helyes bejelentkezés és új böngészőből ugyanazon fiók listájának elérése. |

Tesztinfrastruktúra-feladatok:

- Egyértelmű tesztfájlnevek és kategóriajelölések; az automatikus discovery ne zárulhasson észrevétlenül nulla teszttel.
- Elkülönített adatbázis és adattároló; az ellenőrzés nem használhatja a fejlesztési vagy éles adatokat.
- Rögzített API-fixture-ök, kontrollálható hibaválaszok és időpontok.
- Tesztenként tiszta, determinisztikus állapot; az esetek ne függjenek futási sorrendtől.
- CI-ben kategóriánkénti esetszám, eredmény és géppel olvasható riport.
- A meglévő 50%-os coverage-küszöb kiindulópont, nem projektkövetelmény. Az új kritikus sikeres és hibás ágak tényleges lefedése szükséges.

## 7. Reprodukálható helyi környezet és repository

- Verziózott Dockerfile és Compose-konfiguráció, alkalmazás- és PostgreSQL-healthcheckkel.
- Rögzített Python-, PostgreSQL- és csomagverziók; reprodukálható függőségfeloldás.
- Az adatbázis támogatott verziójához megfelelő adatkönyvtárra csatolt, egyértelműen elnevezett volume.
- Titokérték nélküli konfigurációminta és a szükséges környezeti változók dokumentációja.
- Egyértelmű indítás, migráció, leállítás, tesztelés és adatmentés; ne legyen PyCharm előfeltétel.
- Új környezetben kipróbált telepítés, az előfeltételek és a ténylegesen végrehajtott parancsok rögzítésével.
- A README frissítése az aktuális repositoryra és futtatási módszerre.
- Runtime sessionfájlok, exportok, adatbázisadatok és valódi titkok ne kerüljenek verziókezelésbe.

## 8. A teljes DevOps-projekthez szükséges feladatok

Az alkalmazás alkalmassága csak az egyik értékelési terület. Az alábbi képességekhez külön megvalósítás és bizonyíték kell.

| Terület | Megvalósítandó képesség | Elfogadási bizonyíték |
|---|---|---|
| Érdemi rendszer és architektúra | Adatfolyam, adatmodell és indokolt technológiai döntések. | Architektúraleírás, döntési indoklások és F1–F5 dokumentációja. |
| Helyi reprodukció | Tiszta környezetből indítható alkalmazás és adatbázis. | Kipróbált README-eljárás és verzióazonosított eredmény. |
| Tesztek és CI | Lint, unit, integrációs és rendszerszintű ellenőrzések automatizálása. | Pipeline-futás, esetszámok és riportok; legalább egy teljes felhasználói út. |
| Artifact, biztonság, SBOM, titkok | Verziózott image, registry, függőség- és image-vizsgálat, SBOM, secret scan. | Commit és image-digest összerendelése, riportok és dokumentált kiadási kapu. |
| Deklaratív telepítés és környezetek | Gitben tárolt konfiguráció, külön staging/éles jellegű környezet és adatállomány. | Telepítés, verzióváltás és kompatibilis rollback ellenőrzése. |
| CD/GitOps | Gitben tárolt kívánt image-digest és automatizált alkalmazása. | Git-változásból indult, követhető kiadás és tényleges verzióellenőrzés. |
| IaC és konfiguráció | A környezet felépítésének automatizálása vagy reprodukálható, indokolt alternatívája. | Új környezet létrehozása; kézi előfeltételek és állapotkezelés leírása. |
| Megfigyelhetőség | Metrikák, strukturált naplók, dashboard, meghatározott SLI/SLO. | Mért eredmények és kontrollált hibához kapcsolódó látható jelzés. |
| Megbízhatóság és helyreállítás | Adatmegőrzés, mentés, visszaállítás és kontrollált hibahelyzet. | S3–S7 eredményei, RTO/RPO és végrehajtott runbook. |
| AI-használat ellenőrzése | AI-javaslatok szakmai ellenőrzésének rögzítése. | Konkrét elfogadott/javított/elvetett javaslat és kapcsolódó ellenőrzés. |

### 8.1. CI és artifactkezelés

Javasolt sorrend: lint és unit tesztek → migráció és integrációs tesztek → image-build → image-vizsgálat és SBOM → csomagolt rendszer tesztjei → kiadási artifact publikálása.

- Javasolt eszközök: pytest, a meglévő lint/biztonsági ellenőrzések rendezése, GitHub Actions és konténerregistry.
- A tesztelt és telepített image ugyanaz legyen; a CD ne építsen észrevétlenül új csomagot.
- Image-hivatkozásnál rögzített digest használata; ne kizárólag változó `latest` tag.
- A sérülékenységi kapu és az indokolt kivételek legyenek dokumentáltak; a riport elkészítése önmagában nem döntés.
- Az adatbázis-hitelesítő és egyéb titkok helyi, nem verziózott forrásból vagy CI-titoktárból érkezzenek; az alkalmazás ne naplózza őket.

### 8.2. Telepítés, GitOps és IaC

A helyi Compose-környezet az első reprodukciós cél. A P1-ben elfogadott, P7-ben implementált további cél a helyi Kubernetes-klaszter deklaratív alkalmazás- és PostgreSQL-telepítéssel, PVC-vel, valamint Argo CD-alapú GitOps-folyamattal.

Ez a technológiai út **P1-ben kiválasztott, P7-ben a telepítés/GitOps részén implementált megoldás**: helyi kind Kubernetes, Argo CD és GitHub Actions/GHCR. Jelenleg a kind-klasztert alapértelmezetten a [P7-inicializáló szkript](../scripts/Initialize-P7Cluster.ps1) és a [kind-konfiguráció](../deploy/kind.yaml) hozza létre; a P8 az [OpenTofu-alternatívát](../infra/opentofu/) adja (`-UseOpenTofu`). Az alkalmazás kívánt állapotát mindkét esetben a Kustomize-overlays és az Argo CD kezeli. A döntési indoklásokat és korlátokat a [P1-jegyzőkönyv](p1-kiindulas-es-dontesek.md), a megvalósítást és a halasztott valódi reprodukciót a [P7-runbook](p7-gitops-es-kornyezetek.md) rögzíti. A Prometheus/Grafana és a mért helyreállítási bizonyítékok a tervezett P9 feladatai. A helyi infrastruktúra-alternatíva elvárt képességeinek valódi reprodukciója továbbra sem igazolt.

- Staging és éles jellegű környezet külön konfigurációt, adatbázist és adattárolót kapjon.
- A migráció kiadási lépés legyen; párhuzamos alkalmazásindítások ne versenyezzenek a séma módosításán.
- PVC esetén a storage provisioner és megőrzési policy is dokumentálandó; egy lokális klaszter törlése nem automatikusan adatbiztos.
- A GitOps-helyreállítás a Gitben tárolt hibás kívánt állapotot is javítsa, ne csak az élő példányt.
- Alkalmazás-rollback csak kompatibilis sémára történjen. Visszafordíthatatlan migrációhoz külön előre javítási vagy adat-visszaállítási eljárás kell.
- Felhőfiók vagy fizetős infrastruktúra nem cél önmagában; a választott IaC-eszköznek valós környezetfelépítési feladatot kell megoldania.

#### 8.2.1. OpenTofu bevezetési terv

A [8. gyakorlat tananyaga](../../materials/8.%20gyakorlat%20-%20IaC,%20Felh%C5%91%20alapok%20-%20jegyzet.pdf) szerinti cél nem pusztán az, hogy a konfiguráció HCL-ben legyen: a változást azonosított környezetre készített, felülvizsgált tervből kell végrehajtani, majd a tényleges működést külön ellenőrizni. Ennek megfelelően a P8 az OpenTofu-t a már kiválasztott, fizetős felhőt nem igénylő kind-környezet életciklusának kezelésére vezeti be, nem az alkalmazás telepítésének újraírására.

- **Hatókör és tulajdonosi határok:** egy `infra/opentofu/` gyökérkonfiguráció kezelje a P7-ben használt egyetlen helyi kind-klasztert: a `pycinwa` nevet, az egy control-plane node-ot, valamint a jelenlegi `kindest/node:v1.35.8@sha256:07b2536e30b803ed61d1677a79df6115f798ce64c80f9e22f6ed45afd09323c0` node image-et és a szükséges kind-beállításokat. A [tehcyx/kind közösségi provider](https://github.com/tehcyx/terraform-provider-kind/blob/master/docs/resources/cluster.md) 0.13.0 kiadását az OpenTofu-regiszter listázza, a beágyazott kind-könyvtár v0.33.0 (megegyezik a P7 által várt verzióval), és a node image digestes hivatkozása a valódi próbán működött. A provider forrása szerint a `kind_cluster` minden argumentuma `ForceNew` (nincs módosítás), és **nincs import**: a node image, a név vagy a kind-konfiguráció későbbi változtatása klaszterlétrehozás/-törlés, ami a PVC-adatokat is érinti, a szkripttel létrehozott klaszter pedig nem vehető át. A kiadás aláírását az OpenTofu nem tudta ellenőrizni (a regiszterben nincs GPG-kulcs), ezért az integritást a verziózott lockfájl adja. Ha a provider később nem teljesíti ezeket a feltételeket, ne váltsunk át rejtett `local-exec` szkriptekre: a P8 tervezését felül kell vizsgálni.
- **Végrehajtás (c5-galj03 minta):** a `scripts/p8_opentofu.py` wrapper egy digestre rögzített base image-re épülő, ellenőrzött összegű OpenTofu-toolboxot használ; a hoston nem fut `tofu` vagy `kind`. A Docker-socketet csak a `plan`, `apply` és `destroy` kapja. A használati útmutató a README-ben van.
- **Döntésváltozás és tartalék út:** a P1-ben elfogadott „verziózott szkript és deklaratív konfiguráció” helyett a klaszterlétrehozás OpenTofu-ra váltása a felhasználó új döntése. A beadási határidő 2026. december 13. 23:59, ezért a P8 első kapuja egy tiszta, eldobható klaszteren végzett `init`/`validate`/`plan`/`apply` próba. Ha ez határidőre nem igazolható, a P7 szkript/`kind.yaml` útja marad a végrehajtható megoldás, az OpenTofu-konfiguráció pedig nem állítható igazolt IaC-bizonyítéknak; csak validált, ki nem próbált tervként jelölhető.
- **A meglévő P7-folyamat megtartása (a felhasználó döntése, 2026-12-12):** a bootstrap-manifeszt (namespace-ek, `pycinwa-retain` StorageClass) és az Argo CD telepítése a P7-ben marad; az OpenTofu nem kezeli őket, és nem kapnak `kubernetes`/`helm` providerrel kezelt HCL-megfelelőt. A döntés indoka a kisebb kockázat és a kettős tulajdonlás elkerülése; következménye, hogy az IaC-hatókör a kind-klaszter létrehozására korlátozódik. Az OpenTofu ne kezelje ugyanazokat az erőforrásokat, mint az Argo CD. A [bootstrap-manifeszt](../deploy/bootstrap.yaml), az Argo CD rögzített upstream telepítése, az alkalmazás Kustomize-manifesztjei, a titkok és a kiadás/rollback maradjanak a meglévő P7-folyamatban. Az inicializáló szkript feladata az OpenTofu-val létrehozott klaszter és a helyes `kind-pycinwa` context ellenőrzése, majd a meglévő bootstrap folytatása legyen; a duplikált `deploy/kind.yaml`-deklarációt csak az OpenTofu-út sikeres, valódi próbája után szabad eltávolítani vagy egyértelműen nem végrehajtható referenciaanyagként megjelölni; addig a tartalék út része.
- **Verziók és újrafuttathatóság:** a P8-ban használt OpenTofu CLI-verzió legyen pontosan rögzítve és dokumentálva; a tananyagban használt 1.12.6 legyen az ellenőrzés kiindulópontja. A `required_version` korlátozza az eszközverziót, a provider pontosan feloldott verzióját és ellenőrző összegeit tartalmazó `.terraform.lock.hcl` pedig kerüljön verziókezelésbe. Mivel az OpenTofu mindig a Linux toolbox-konténerben fut, a lockfájl a `linux_amd64` és `linux_arm64` összegeket tartalmazza (`tofu providers lock -platform=...`), Windows-összeg nem kell. A lockfájl frissítése külön, review-zott változtatás legyen.
- **State, terv és titkok:** a fizetős, megosztott backend helyett kezdetben helyi state használata illik az egyszemélyes, lokális kind-célhoz; ez nem csapaton átívelő state-megosztási vagy egyidejű módosítási megoldás. A kind provider state-je kliens-hitelesítő adatokat is tartalmazhat, ezért a state-et, annak backupját, a mentett plan fájlt és a `.terraform/` könyvtárat ne commitoljuk, ne töltsük fel CI-artifactként és ne adjuk át naplóba vagy AI-eszköznek. A `.gitignore` kizárja a `.local/`, `.terraform/`, `*.tfstate*` és `*.tfplan` útvonalakat; a state hozzáférését a helyi gépen védeni kell. A terv nyers JSON-kimenete a már létező klaszter privát kulcsát is tartalmazza, ezért a wrapper csak a szöveges tervet és egy titokmentes összegzést ment. Az új konfiguráció ne kezeljen adatbázisjelszót vagy más alkalmazástitkot.
- **Végrehajtási kapu:** minden változtatás előtt ellenőrizni kell a Git-revíziót, az OpenTofu working directory-t, a kiválasztott state-et és a kind-célt. A `tofu fmt -check`, `tofu init`, `tofu validate`, majd `tofu plan -out=tfplan` külön ellenőrzési lépések. Felülvizsgálatkor a klaszter neve, node image/digest, műveletenkénti create/update/delete/csere és az adatvesztési vagy kiesési következmény legyen világos. Csak az ellenőrzött mentett tervet lehessen kézi jóváhagyás után `tofu apply tfplan` paranccsal végrehajtani; a CI kizárólag `fmt -check`, `init -backend=false -lockfile=readonly` és `validate` ellenőrzést futtasson, élő klaszter létrehozása/módosítása automatikus pipeline-ból ne történjen.
- **Meglévő klaszter és törlés:** elsőként tiszta, eldobható kind-környezetben kell kipróbálni az új folyamatot. Már létező, szkripttel létrehozott P7-klasztert a provider nem tud átvenni (nincs import): előzetes adatmentéssel és kifejezett jóváhagyással törölni és újra létrehozni kell, vagy a szkriptes út marad; egy üres state-ből megjelenő váratlan klaszter-létrehozást nem szabad vakon jóváhagyni. A `tofu destroy` és a klasztert törlő terv a PostgreSQL PVC-k adatait is elveszítheti: csak külön, igazoltan eldobható környezeten, előzetes ellenőrzőlistával és manuális jóváhagyással próbálható.
- **Elfogadási bizonyíték:** tiszta Windows 11 + Docker Desktop/WSL2 környezetben rögzíteni kell a használt CLI- és providerversiót, a forrásrevíziót, a felülvizsgált tervet, az `apply` eredményét, a `kubectl --context kind-pycinwa` node/image ellenőrzését, majd a P7 bootstrap és Argo CD-szinkron eredményét. Az új, változatlan konfigurációra készített ismételt plan mutasson eltérés nélküli állapotot. A klaszterlétezés önmagában nem igazolja az alkalmazást: a P7 egészség-, adatmegőrzési és felhasználói elfogadási próbái továbbra is külön szükségesek. Az eredmény, korlátok és végrehajtott parancsok kerüljenek a P8-bizonyítékdokumentumba; konfigurációs validációtól külön kell jelölni a tényleges klasztertesztet.

### 8.3. Megfigyelhetőség

- HTTP-kérésszám, késleltetés és hibaarány útvonalanként, kis kardinalitású címkékkel.
- Külső API-kérések ideje, hibái és korábbi adat felhasználásának száma.
- Adatbázis-kapcsolati hibák és exporthibák.
- Strukturált naplók korrelációs azonosítóval, jelszavak, titkok és sessioncookie-k nélkül.
- Élőségellenőrzés, amely nem követeli meg a külső Cinema City elérhetőségét; készenlétellenőrzés az adatbázis és a használható séma állapotával.
- Dashboard a HTTP-, adatbázis- és API-viselkedésről; javasolt Prometheus/Grafana vagy dokumentált megfelelő alternatíva.

Javasolt kiinduló SLO-k: a mentett watchlistet kiszolgáló érvényes kérések legalább 99%-a sikeres, p95 késleltetésük legfeljebb 1 másodperc, dokumentált terhelés mellett. Az első, külső API-t igénylő keresést külön SLI mérje.

Ezek tervezési célok, nem mért eredmények. A mérési időablakot, terhelést, siker definícióját és kizárásokat rögzíteni kell; rövid tesztből nem állítható havi rendelkezésre állás.

## 9. Adatmegőrzés, mentés és helyreállítás

### 9.1. A megőrzési garancia határa

A PostgreSQL-volume a konténerek életciklusától elkülönített adatot ad. Az alkalmazás és az adatbázis újraindítása, illetve konténercseréje ugyanazzal a volume-mal nem törölheti a watchlistet.

A volume nem véd adatbázis-törlés, hibás migráció, tárolóhiba vagy hostvesztés ellen. Volume-törlés és teljes klasztertörlés nem része az automatikusan tolerált eseményeknek.

### 9.2. Végrehajtandó helyreállítási gyakorlat

1. Tesztfelhasználó létrehozása, bejelentkezés és ismert vetítések mentése a saját watchlistbe; rekordok, export és alkalmazásverzió ellenőrzése.
2. PostgreSQL-mentés készítése a futó adatbázis konzisztens mentési eszközével, például `pg_dump` használatával.
3. A mentés tárolása az adatbázis-volume-tól elkülönítve, hozzáférés-védelemmel; jelszóhash, sessioncookie és valódi adat ne kerüljön publikus repositoryba.
4. Konténer-újraindítás és -csere után az eredeti lista visszaellenőrzése.
5. A mentés visszatöltése külön, üres, kompatibilis tesztadatbázisba.
6. Az alkalmazás csatlakoztatása a visszaállított példányhoz, új bejelentkezés a visszaállított tesztfiókkal, a saját lista és ICS ellenőrzése.
7. Időmérés, eredmények, használt image és migrációverzió rögzítése.

Javasolt helyi cél: napi mentés mellett RPO legfeljebb 24 óra, visszaállítási RTO legfeljebb 15 perc. A gyakorlat során használt mentés idejét és a tényleges eredményt külön kell feljegyezni. Ezek csak működő mentési ütemezéssel és sikeres visszaállítással igazolhatók.

A mentés a felhasználói rekordokat és a hozzájuk kötött watchlisteket állítja helyre, nem a böngésző sessioncookie-ját. Azonos felhasználói fiókkal újra bejelentkezve a lista elérhető; a cookie megőrzése nem adatmegőrzési előfeltétel.

## 10. Megvalósítási sorrend és készre jelentési feltételek

| Lépés | Függőség | Feladat | Kész, ha… |
|---|---|---|---|
| P1 | Nincs | Kiinduló funkciók, tesztparancsok és konfigurációk rögzítése; architektúradöntések. | **Kész: 2026-11-06.** [Kiinduló utak, válaszok, céladatmodell és 13 sikeres teszt](p1-kiindulas-es-dontesek.md) visszakereshetők. |
| P2 | P1 | PostgreSQL, Compose-volume, adatmodell és migrációk. | **Megvalósítva és konténerben ellenőrizve:** a korábbi natív PostgreSQL 18.2 mérés 23 tesztje sikeres; a 2026-12-10-i PostgreSQL 19 Alpine Compose-ellenőrzés **298 passed, 9 skipped**, a migráció, readiness és volume-/konténercsere-megőrzés sikeres. [P2-bizonyíték](p2-adatbazis-es-ellenorzes.md). |
| P3 | P2 | Webes regisztráció, felhasználói fiókok, bejelentkezési session, watchlist-végpontok és felület adatbázisra állítása. | **Megvalósítva, offline ellenőrizve:** F1–F3 és F5 route-szerződését mockolt adatbázis-I/O-val teszteltük; nincs sessionben üzleti adat, a listák izoláltak. [P3-bizonyíték és korlátok](p3-hitelesites-es-watchlist.md). A 8 új valódi P3 PostgreSQL-teszt és a konténeres próba függőben. |
| P4 | P3 | API-hibakezelés, frissítési állapot, időzóna és párhuzamosan biztonságos ICS-export. | API-hiba nem okoz adatvesztést; exportált időpontok és tartalom ellenőrzöttek. |
| P5 | P4 | A 24 teszteset teljessé tétele, tiszta környezeti reprodukció és CI. | Mindhárom kategória fut, riportol, és a csomagolt alkalmazás felhasználói útját ellenőrzi. |
| P6 | P5 | Registry, SBOM, titok- és sérülékenységi kapuk. | A kiadható artifact a tesztelt commitra és digestre visszavezethető. |
| P7 | P6 | Deklaratív telepítés, környezetszeparáció, CD/GitOps és környezetfelépítés. | **Implementálva, offline ellenőrizve:** kind/Argo CD, külön staging/production PostgreSQL/PVC, P6-artifactból digestes előléptetés és azonos sémájú Git-rollback. 42 új P7 teszt; 95 sikeres célzott P6/P7 eset. [P7 runbook és korlátok](p7-gitops-es-kornyezetek.md). Valódi klaszter/szinkron/kiadás/rollback külön engedélyezésig halasztva. |
| P8 | P7 | OpenTofu bevezetése a helyi kind-klaszter életciklusára; provider-kompatibilitás, verziózárás, state-védelem és felülvizsgált terv/apply folyamat ellenőrzése. | **Implementálva, részben élőben ellenőrizve:** `infra/opentofu/`, `scripts/p8_opentofu.py`, 31 offline teszt, CI-ellenőrzés (távoli futás nélkül). Eldobható klaszteren valódi `apply`, „No changes” második terv, elutasított csere és védett `destroy`. **Halasztva:** P7-bootstrap és Argo CD OpenTofu-klaszteren, a `pycinwa` nevű klaszter, POSIX-hoszt. [README](../README.md#opentofu-local-kind-cluster-p8). |
| P9 | P8 | Dashboard, SLI/SLO, mentési ütemezés és helyreállítási bizonyítékok lezárása. | Mért jelzések, adatmegőrzés és kipróbált visszaállítás rendelkezésre áll. |
| P10 | P9 | README, architektúra, runbook, bizonyítékok és AI-dokumentáció véglegesítése. | A beadás külső segítség és kézi emlékezet nélkül reprodukálható és értékelhető. |

A unit és integrációs teszteket már P2-től, a naplózást és healthcheckeket a kapcsolódó funkcióval együtt kell építeni. P5 és P9 ezek teljessé tételét jelöli, nem a munka első megkezdését.

A sorrend belső munkaterv, nem hivatalos részbeadási rend. A megadott követelmények szerint a végleges beadási határidő 2026. december 13. 23:59.

## 11. Beadási ellenőrzőlista

- [ ] Korábbi és új munka, külső komponensek és licencek elkülönítése.
- [ ] Indokolt architektúra, explicit adatmodell és hitelesített felhasználóhoz kötött watchlist.
- [ ] Webes regisztráció automatikus bejelentkezéssel, bejelentkezés/kijelentkezés, biztonságos jelszóhash és session-/CSRF-védelem.
- [ ] F1–F3 dokumentált, F4–F5 ellenőrzött.
- [ ] Kategóriánként 5–10 érdemi teszt és CI-riport.
- [ ] Tiszta környezetben kipróbált indítás és migráció.
- [ ] Adatmegőrzés konténer-újraindítás és -csere után.
- [ ] Tesztelt image, registry, SBOM és biztonsági kapuk.
- [ ] Valódi titkok nélküli repository és dokumentált titokkezelés.
- [ ] Deklaratív, elkülönített telepítési környezetek és automatizált kiadás.
- [ ] Gitben rögzített kívánt állapot, ellenőrzött verzióváltás és helyreállítás.
- [ ] OpenTofu-verziózott kind-IaC, felülvizsgált terv, state-/titokvédelem és tiszta környezetből származó reprodukciós bizonyíték.
- [ ] Metrikák, naplók, dashboard és ténylegesen mért SLI/SLO-eredmények.
- [ ] Kipróbált adatmentés/visszaállítás, mért RTO/RPO és runbook.
- [ ] Konkrét AI-használati példák szakmai ellenőrzéssel.

## 12. Még pontosítandó elvárások

A korábbi projekt elfogadhatósága, a kategóriánkénti tesztszám és az adatbázis használata már rögzített. További oktatói vagy tervezési pontosítást igényelhet:

- A „nem triviális” és „érdemi integráció” értékelési küszöbe; a meglévő API-feldolgozás és ICS-export mellett szóló indoklás dokumentált.
- A pontozási területeken belüli részpontok és az elfogadott technikai bizonyítékok részletessége.
- A P1-ben kiválasztott Windows 11 + Docker Desktop/WSL2 + Compose v2 + Git reprodukciós platform oktatói elfogadása és későbbi tiszta környezeti ellenőrzése.
- Az OpenTofu-alapú, kind-klasztert létrehozó IaC-megoldás elvárt képességeinek oktatói elfogadása.
- Az OpenTofu-alapú, kind-klasztert létrehozó IaC-megoldás elvárt képességeinek oktatói elfogadása; a provider aláírás nélküli (lockfájllal rögzített) és importot nem támogat, a state helyi és egyszemélyes. A bootstrap és az Argo CD szándékosan a P7-ben marad.
- Az SLO mérési időablaka és a helyreállítási gyakorlat elvárt terhelése.
- Az RTO/RPO és mérési terhelés véglegesítése; a session 8 órás abszolút élettartama és a 15 perces adatfrissítési érvényesség P1-ben kiválasztott kezdőérték.
- P2-ben a natív kompatibilitási ellenőrzés Python 3.12.10 és PostgreSQL 18.2 mellett, a friss Compose-ellenőrzés Python 3.12.13 Alpine és PostgreSQL 19 Alpine mellett sikeres; a PostgreSQL-image digest rögzített. A webes regisztráció szükségessége P1-ben eldőlt: kötelező.

A teljes projekt elfogadásához legalább 30 pont szükséges. Ettől független kötelező feltétel a tiszta környezetben történő reprodukció, a valódi hozzáférési titkok hiánya és legalább egy felhasználói folyamat automatizált igazolása. Ez a terv nem garantál pontszámot; a megvalósítás és az ellenőrizhető bizonyítékok alapozzák meg az értékelést.
