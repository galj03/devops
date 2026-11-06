# P3: hitelesítés és adatbázisos watchlist

## Státusz és ellenőrzési korlát

**Megvalósítás: 2026. november 6.** A felhasználó kérésére a P2 valós Docker-futását sikeresnek **feltételezzük** a P3 előfeltételeként. Ez nem új futási bizonyíték, és nem módosítja a [korábbi P2-jegyzőkönyv](p2-adatbazis-es-ellenorzes.md) történeti eredményeit.

P3 közben nem futott Docker-parancs, konténer, adatbázis-szerver, image-build vagy TOX-környezetépítés. A meglévő Python-környezetben könnyű, offline teszteket és statikus ellenőrzéseket használtunk. A PostgreSQL-es és konténeres P3-ellenőrzés későbbi, külön feladat; az alábbi mockolt eredmény nem helyettesíti azt.

## Megvalósítás

- [Alkalmazásfactory](../app.py): `create_app`, kötelező PostgreSQL URL és legalább 32 karakteres, stabil környezeti `SECRET_KEY`. Nincs automatikus migráció, véletlen indulási kulcs, SQLite-fallback, feltöltési könyvtár vagy Flask-Session-inicializálás. A `.env` betöltése explicit feladat.
- [Webes és CLI-hitelesítés](../pycinwa/auth.py): regisztráció, automatikus bejelentkezés csak sikeres commit után, kis-/nagybetűtől független bejelentkezés, POST kijelentkezés. A felhasználónév és jelszó határai a tervnek megfelelők. A foglalt név adatbáziskorlátja érthető hibát kap; más integritási hibát nem nyelünk el.
- Új jelszavak: Werkzeug sózott `pbkdf2:sha256:1000000` hash. A könyvtári PBKDF2 megoldás tudatosan nem memóriaigényes scrypt-hash-elést használ; a P2-ben létrehozott scrypt-hash-ek ellenőrzését továbbra is támogatja a Werkzeug. Nem létező névnél azonos költségű dummy-hash ellenőrzése történik, általános hibaüzenettel.
- Flask aláírt cookie-session: kizárólag `user_id`, `logged_in_at`, `csrf_token` és Flask `_permanent` állapot. Nyolcórás **abszolút** lejárat, minden hitelesített kérésnél adatbázisból feloldott felhasználó. Aktivitás nem hosszabbítja meg a bejelentkezést.
- Cookie: `HttpOnly`, `SameSite=Lax`; alapértelmezett `Secure=true`, helyi HTTP-fejlesztéshez explicit `SESSION_COOKIE_SECURE=false`. A CSRF-token minden módosító űrlapon szerepel; fejlécből `X-CSRF-Token` is elfogadható.
- [Megosztott próbálkozáskorlát](../migrations/versions/0002_auth_rate_limits.py): új `0002` migráció. Regisztráció és bejelentkezés együtt legfeljebb 10 próbálkozás / 15 perc / kliens-IP; az IP helyett a titkos kulccsal képzett HMAC kerül tárolásra. Atomi PostgreSQL upsert, workerfüggetlen számláló, `429` és `Retry-After`, általános naplóüzenetek. A napi régi bucketek a következő hitelesítési próbálkozáskor törlődnek.
- [Katalógusadapter](../pycinwa/database/catalog.py): sikeres lekért adatok tranzakciós upsertje, mozin belüli külső azonossággal; a felület már a tárolt **belső vetítésazonosítót** használja. Mozi–nap páronként 15 perces adatbáziscache, az üres sikeres eredményt is megőrzi. A korábbi korlátlan idejű processzcache nem fedi el az adatbáziscache lejáratát. A filmoldal is ugyanebből az adapterből olvas.
- [Watchlist](../pycinwa/watchlist/controller.py): minden olvasás, hozzáadás, eltávolítás, ürítés és export a hitelesített felhasználóhoz kötött. Ismételt hozzáadás duplikációmentes; hibás azonosító `404`, változatlan listával. Eltűnt műsorrekordok nem törlődnek, így a mentett lista megmarad.
- [Főoldal](../pycinwa/main/route.py) és [watchlist-felület](../pycinwa/watchlist/templates/watchlist.html): módosító GET-ek helyett CSRF-védett POST-formok. Nyilvános böngészés, bejelentkezést kérő mentés, helyi visszatérési URL; anonim API-módosítás `401`, védett oldal megnyitása bejelentkezésre irányít. Hibás keresési paraméter `400`, ismeretlen oldal `404`, adatbázishiba naplózott `503`.
- Az üzleti sessionadatok eltávolításához az ICS-export memóriába került. Érvényes üres naptár, adatbázisból olvasott lista, stabil vetítés-UID, UTC kezdő-/befejezőidő és valós eltelt játékidő. Ez a P4 fájlverseny-/időkezelési munkájának szorosan kapcsolódó része, nem teljes P4-lezárás.
- [Runtime](../requirements.txt) és [dev-lock](../requirements-dev.txt): a Flask-Session és szükségtelenné vált tranzitív függőségei eltávolítva, hash-lockok pip-tools-szal újragenerálva.

## Könnyű, szolgáltatásindítás nélküli ellenőrzés

```powershell
$env:TEST_DATABASE_URL = ""
.\.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider
```

Eredmény: **55 passed, 16 skipped**. Ebből 8 P2 adatbázisteszt és 8 új P3 PostgreSQL-elfogadási teszt maradt kihagyva. A futás nem hívja a valós Cinema City API-t, és nem indít szervert.

További sikeres ellenőrzések: célzott **flake8** az érintett Python-modulokon, teszteken és az új migráción; **Bandit** az új/módosított alkalmazásútvonalakon; **Alembic offline SQL** upgrade `head` és downgrade `0002:0001`, adatbáziskapcsolat nélkül. Az offline SQL tartalmazza az új táblát és `0002` revíziót, illetve a visszavonásban a tábla törlését. A megvizsgált új Python-fájlokon a Pylance nem jelzett hibát. Ezek statikus eredmények, nem éles biztonsági audit vagy valós migrációs bizonyíték.

A [route-tesztek](../tests/test_baseline.py), [auth-tesztek](../tests/test_auth.py) és [katalógustesztek](../tests/test_catalog.py) ellenőrzik:

- F1 keresést, szűrést és filmoldalt;
- F2 mentést, eltávolítást, ürítést és exportot;
- F3 hibás azonosító utáni változatlan listát és javítást;
- F5 hibás regisztrációt, tiszta automatikus bejelentkezést, kijelentkezést, hibás/helyes bejelentkezést és új kliens hozzáférését;
- felhasználói izolációt, duplikációmentességet, SQL-feltételek felhasználói scope-ját, CSRF-et minden POST-on, nyolcórás határt, törölt felhasználót, cookie-attribútumokat, visszatérési URL-t, rate-limitet, CLI-kontextust és explicit adatbázishibát;
- üres/friss/lejárt cache-t, upsert-azonosságot, budapesti nap határait és DST-n átívelő export játékidejét.

**Az adatbázis-I/O mockolt.** A tesztek a tényleges Flask-route-okat, hitelesítési és watchlist-vezérlőt használják, de nem bizonyítják PostgreSQL-tranzakciók vagy konkurens kérések valós működését. A meglévő factory-tesztek megmaradtak; az örökölt, hibás session-/GET-viselkedést rögzítő baseline-elvárások a P3 új szerződésére változtak.

## Későbbi, valódi PostgreSQL-elfogadás

A [P3 PostgreSQL-tesztek](../tests/test_web_database.py) a P2 fixture-rel külön, véletlen nevű adatbázist hoznak létre és migrálnak, majd csak azt törlik. A megadott, nem éles tesztfióknak `CREATEDB` jog kell. A tesztek **nem indítanak** szolgáltatást.

Miután a futtatás engedélyezett és egy eldobható PostgreSQL már rendelkezésre áll:

```powershell
# TEST_DATABASE_URL: külön, nem éles postgresql+psycopg kapcsolat a folyamat környezetében.
.\.venv\Scripts\python.exe -m pytest tests\test_database.py tests\test_web_database.py -q -p no:cacheprovider
```

Elfogadás: mind a 16 teszt sikeres, **nincs skip**. Többek között a `0002` migráció és visszavonás, valódi egyediség/rollback, új kapcsolat és alkalmazáspéldány, kulcsrotáció utáni adatmegőrzés, közös próbálkozáskorlát konkurens atomi működése és F1–F3/F5 ellenőrzése történik.

A webalkalmazás migrált adatbázison így indul:

```powershell
# DATABASE_URL és stabil SECRET_KEY már a folyamat környezetében legyen.
$env:SESSION_COOKIE_SECURE = "false"  # csak helyi HTTP-n
.\.venv\Scripts\python.exe -m alembic upgrade head
.\.venv\Scripts\python.exe -m alembic check
.\.venv\Scripts\python.exe -m flask --app app:create_app run
# Opcionális, biztonságosan bekért jelszóval:
.\.venv\Scripts\python.exe -m flask --app app:create_app create-user
```

A fejlesztői szerver nem éles WSGI-deployment. A Compose továbbra is P2 adatbázis-/tooling-környezet; éles web-image és konténeres P3-folyamat még nincs igazolva.

## Felhasználói folyamatok

| Folyamat | Előfeltétel és lépések | Elvárt eredmény és ellenőrzés |
|---|---|---|
| F1 | Migrált adatbázis; főoldal, dátum/cím/játékidő/mozi megadása, majd filmoldal. | Szűrt adatbázisrekordok; üres találat `200`. `test_search_filters_and_movie_page`, `test_f1_search_and_movies_read_persisted_internal_screening_id`. |
| F2 | Regisztrált, bejelentkezett fiók; keresés, csillag, watchlist, Export, Remove/Reset. | Csak saját lista; adatbázisos mentés és ICS-letöltés. `test_watchlist_export_remove_and_reset`, `test_f2_f3_persistent_watchlist_invalid_id_correction_and_export`. |
| F3 | Mentett vetítés; CSRF-tokenes POST nem létező belső azonosítóval, majd érvényes azonosítóval. | `404`, változatlan lista, majd sikeres művelet. `test_unknown_screening_preserves_list_and_can_be_corrected`. |
| F5 | Regisztrációs oldal; hibás, majd érvényes adatok; mentés, kijelentkezés; új kliensből hibás, majd helyes bejelentkezés. | Hibás kérés nem hoz létre fiókot; automatikus login tiszta sessionnel; lista új kliensből is elérhető. `test_web_registration_logs_in_with_clean_session_and_hash`, `test_f5_invalid_duplicate_registration_login_and_new_client`. |

## Átállás és fennmaradó korlátok

**Nincs régi session-watchlist-import.** Átállás előtt az örökölt alkalmazásból ICS-exporttal őrizhető meg a régi lista; ehhez külön, régi verziót kell használni. Az új változat nem olvassa és nem deszerializálja a korábbi `flask_session` fájlokat, és nem biztosít ICS-visszaimportot. A könyvtárat nem töröltük.

P2-ben létrehozott `.env`-hez külön generált stabil `SECRET_KEY` és a helyi HTTP-flag hozzáadása szükséges; az inicializáló nem ír felül létező fájlt. Új környezetben már mindkét titkot külön generálja. A kulcsnak minden workerben azonosnak kell lennie.

A cookie aláírt, **nem titkosított**. Kijelentkezés a kliens cookie-ját törli; egy korábban ellopott cookie a lejáratáig visszajátszható. Globális session-visszavonás, jelszó-visszaállítás és e-mail nem része P3-nak. A titkos kulcs rotációja új bejelentkezést kíván, a lista megmarad.

Proxy mögött a kliens-IP csak megbízható proxy-konfigurációval értelmezhető. P3 nem bízik meg tetszőleges `X-Forwarded-For` fejlécben; alapból a közvetlen peer alapján számol, így egy proxy mögötti kliensek osztozhatnak a limiten.

P4-re marad az API timeout/státusz/JSON teljes validációja, kontrollált újrapróbálás, látható stale-fallback és régi vetítések jelzése, az egyidejű mozi–nap frissítések összehangolása, valamint az ambivalens/nem létező helyi API-időpontok teljes kezelése. A P3-ban használt adapter nem jelent teljes API-hibatűrést; a timeout kivétel még továbbterjed, miközben a mentett lista és export ettől függetlenül használható.

## AI-munka szakmai kontrollja

A változtatás a P1/P2 adatmodellt és rögzített követelményeket követte; új jelszó- vagy sessionkönyvtár nem került be. A szolgáltatás nélküli tesztek a tényleges útvonalak szerződését vizsgálták, a SQL-állítások pedig a felhasználói scope-ot és konfliktuskulcsokat is ellenőrizték. Az éles adatbázis-/konténereredményt nem állítjuk a mockok alapján. A P4-ből előrehozott, szorosan kapcsolódó exportváltoztatást és a még megmaradt korlátokat külön rögzítettük.
