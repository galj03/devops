# P2: PostgreSQL-adatmodell és ellenőrzés

## 1. Státusz és hatókör

**P3-kiegészítés:** a felhasználó a következő fázishoz kérte a P2 valós Docker-futásának sikeres feltételezését. Az alábbi történeti mérési eredmények változatlanok; új Docker-mérés nem történt. A jelenlegi sémaverzió már `0002`; a webes átállás és későbbre halasztott P3-ellenőrzés a [P3-jegyzőkönyvben](p3-hitelesites-es-watchlist.md) szerepel.

**Megvalósítva és natívan ellenőrizve: 2026. november 6.** A [P1 céladatmodellje](p1-kiindulas-es-dontesek.md#7-p2-ben-megvalósítandó-céladatmodell) alapján elkészült a PostgreSQL-adatbázisréteg, az első verziózott migráció, a tartós volume-os Compose-konfiguráció és a reprodukálható ellenőrzések.

A felhasználó kérése: „Állítsd le a dockeres futást, csinálj mindent konténer futtatás nélkül”. **Egyetlen konténer sem indult.** A Compose ellenőrzése kizárólag konfigurációfeldolgozás volt, nem image-build vagy futás. A Docker Desktopot és más projektek szolgáltatásait nem állítottuk le.

Natív PostgreSQL 18.2-n a tiszta adatbázis létrehozása, migrálása, új kapcsolattal visszaolvasása és az újraindítás utáni adatmegőrzés igazolt. A Compose-volume és a konténercsere futási bizonyítéka **függőben**; a natív eredmény nem helyettesíti ezeket.

P3-ra marad a webes regisztráció/hitelesítés, a felhasználóhoz kötött watchlist-végpontok és a sessionből való üzletiadat-kivezetés. P4-re marad az API-validáció/upsert, a mozi–nap konkurens frissítésének összehangolása, az aktualitás megjelenítése és az ICS-javítás. P2 nem vezeti át automatikusan a régi sessionadatokat.

## 2. Megvalósítás

- [Adatbázismodellek](../pycinwa/database/models.py): `users`, `cinemas`, `movies`, `screenings`, `watchlist_items`, `fetch_state`, explicit kapcsolatokkal, indexekkel és elnevezett korlátokkal. A régi [domainobjektumok](../pycinwa/models/models.py) változatlanok maradtak; a két réteg nem keveredik.
- [Kapcsolat és tranzakció](../pycinwa/database/connection.py): kötelező `DATABASE_URL`, kizárólag `postgresql+psycopg`, ötmásodperces kapcsolódási timeout, UTC kapcsolati időzóna, `pool_pre_ping`, naplóparaméterek elrejtése. A tranzakciós context manager siker esetén commitol, kivételnél rollbackel és továbbadja a hibát. Nincs SQLite-/memória-fallback.
- [Alembic-konfiguráció](../alembic.ini), [migrációs környezet](../migrations/env.py), [kezdeti migráció](../migrations/versions/0001_initial_schema.py): `0001` revízió, PostgreSQL tranzakciós DDL, explicit upgrade/downgrade. A migráció nem a később változó ORM-modellből hozza létre a táblákat.
- [Compose](../compose.yaml): PostgreSQL 18.2, belső hálózat, publikált adatbázisport nélkül, healthcheckkel és projektfüggő `postgres_data` volume-mal. PostgreSQL 18-nál a mount `/var/lib/postgresql`, nem a korábbi majorok adatkönyvtára. A `tools` profil migrációt és teszteket biztosít; még nincs éles WSGI-webszolgáltatás.
- [P2 tooling image](../Dockerfile.p2): digesttel rögzített Python-alapimage, hash-ellenőrzött telepítés, nem root futtatófelhasználó. Az image tényleges buildje/futtatása nem történt meg.
- [Környezeti minta](../.env.example) és [helyi inicializáló](../scripts/Initialize-LocalEnvironment.ps1): a jelszó futáskor generált, 32 véletlen bájtból képzett hexadecimális érték; a már létező `.env` nem írható felül. A fájlt a Git és a Docker build context kizárja. A Compose üres/hiányzó jelszónál hibával leáll. A jelszó nem kerül kiírásra.

Fontos invariánsok:

1. A kisbetűs felhasználónév egyedi, megfelel az eredeti név normalizálásának; a név ASCII és 3–64 karakteres.
2. A `password_hash` mező sózott könyvtári hash tárolására szolgál. A teszt és a probe Werkzeug scrypt hash-t használ; nincs P2-es, nyers jelszót fogadó webes végpont. A P3 írórétegének kell minden jelszót hash-elnie és a jelszóhatárokat validálnia; az adatbázis nem tudja önmagában bizonyítani egy szöveg kriptográfiai eredetét.
3. A külső azonosítók szövegek, a vezető nullák megmaradnak. A vetítés belső számazonosítót kap; a külső azonosító csak mozin belül egyedi.
4. A játékidő pozitív; az attribútumok JSONB-tömbök; a találatszám nemnegatív.
5. Egy felhasználó/vetítés pár csak egyszer tárolható. Az idegen kulcsok nem engedik a hivatkozott vetítés törlését; régi vetítés `is_current=False` jelöléssel megőrizhető. Az ORM nem törli automatikusan a kapcsolódó listát.
6. Minden időbélyeg PostgreSQL `timestamptz`. Az ORM a timezone nélküli időpontot elutasítja, az időzónás értéket UTC-re normalizálja. A `local_date` külön budapesti naptári nap, nem UTC-dátumból automatikusan képzett érték.
7. A nulla találatos siker is külön `fetch_state` rekord; hiba esetén a tranzakció nem hagy részleges frissítést.

## 3. Verziók és függőségkezelés

| Elem | Rögzített / ellenőrzött változat |
|---|---|
| Helyi Python és tooling-alapimage | 3.12.10 |
| Natív PostgreSQL és kiválasztott Compose-tag | 18.2 / `postgres:18.2-bookworm` |
| SQLAlchemy / Alembic / psycopg | 2.0.44 / 1.17.1 / 3.2.12, binary extra |
| Flask / Flask-Session | 3.0.3 / 0.8.0; a sessionfüggőség P3-ig megmarad |
| requests / icalendar / mock / tzdata | 2.32.5 / 5.0.12 / 5.1.0 / 2025.2 |
| pip / setuptools / pip-tools | 25.0.1 / 80.9.0 / 7.5.1 |
| pytest / tox | 8.3.5 / 4.24.1 |
| pytest-cov / flake8 / pep8-naming / bandit | 6.0.0 / 7.1.2 / 0.14.1 / 1.8.3 |

A Python-választás a P1-ben már ellenőrzött runtime-ot tartja meg. PostgreSQL 18.2 helyben rendelkezésre állt, így külön, konténer nélküli példánnyal mérhető volt az adatbázisviselkedés. A Linux-image kompatibilitása és a PostgreSQL-image digestje még nincs igazolva; a rögzített tag önmagában nem változtathatatlan digest.

A közvetlen függőségek a [runtime-bemenetben](../requirements.in) és a [fejlesztői bemenetben](../requirements-dev.in) szerepelnek. A [runtime-lock](../requirements.txt) és a [fejlesztői lock](../requirements-dev.txt) UTF-8, exact tranzitív verziókkal és hash-ekkel. A dev-lock az örökölt TOX quality-környezetek eszközeit is rögzíti. A `chardet==5.2.0` a requests 2.32.5 által támogatott tartományban tartja a TOX által is behozott csomagot.

Újragenerálás Python 3.12 alatt, a repository gyökeréből:

```powershell
.\.venv\Scripts\python.exe -m piptools compile --allow-unsafe --generate-hashes --strip-extras --output-file requirements.txt requirements.in
.\.venv\Scripts\python.exe -m piptools compile --allow-unsafe --generate-hashes --strip-extras --output-file requirements-dev.txt requirements-dev.in
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.txt
```

Az `--allow-unsafe` a pip-tools történeti csomagkategóriáját jelenti: így a `pip` és `setuptools` is rögzített és hash-elt, nem maradnak ki a tiszta telepítésből.

A [setup.py](../setup.py) ugyanebből a közvetlen runtime-bemenetből olvas, és a namespace-csomagokat is csomagolja; a [MANIFEST.in](../MANIFEST.in) a forrásdisztribúcióba teszi a szükséges bemeneti fájlt. A build ellenőrzése nem jelenti, hogy a webalkalmazás összes assetje és indítása már pip-csomagból reprodukálható; a teljes WSGI-artifact későbbi feladat.

A [TOX](../tox.ini) alap Python-környezete `py312`, hash-locked dev-függőségekkel. A `py310` külön kérhető maradt, de P2-ben nem lett futtatva; más runtime támogatását nem igazoljuk.

## 4. Konténer nélküli reprodukció

Előfeltétel: Python 3.12.10 és PostgreSQL 18.2 Windows binárisok. Meglévő PostgreSQL-szolgáltatást nem kell elindítani, leállítani vagy konfigurálni.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.txt
.\scripts\Test-P2Local.ps1
```

Eltérő telepítési hely vagy foglalt 55432-es port esetén:

```powershell
.\scripts\Test-P2Local.ps1 -PostgresBin "C:\path\to\PostgreSQL\18\bin" -Port 55433
```

A [helyi ellenőrző](../scripts/Test-P2Local.ps1) egyedi ideiglenes könyvtárban létrehozott, SCRAM-hitelesítésű, kizárólag `127.0.0.1`-en figyelő klasztert indít. A jelszó csak az inicializáláshoz szükséges ideiglenes fájlban és az adott folyamat környezetében létezik. `pg_ctl` csak a saját adatkönyvtárára hat. A script migrál, sémadriftet ellenőriz, lefuttatja a teszteket, majd a [probe](../scripts/p2_probe.py) mind a hat táblában szintetikus adatot tárol.

A probe SHA-256 ujjlenyomatot hasonlít össze külön Python-folyamatból, majd a saját PostgreSQL újraindítása után. Az összehasonlítás a tárolt mezőket, így a lista kapcsolatait, időpontjait és a jelszóhash változatlanságát is érinti; maga a jelszóhash nem kerül a kimenetbe.

A script siker és hiba esetén is megpróbálja leállítani a saját példányt, visszaállítja a környezeti változókat, és csak igazolt leállás után törli a saját ideiglenes könyvtárat. Leállítási hibánál a könyvtár és napló megmarad, explicit hibával. Más adatbázist vagy szolgáltatást nem töröl.

Meglévő, nem éles adatbázishoz az Alembic `DATABASE_URL`-t használ. Az [integrációs tesztek](../tests/test_database.py) kizárólag `TEST_DATABASE_URL` esetén futnak, tesztenként egyedi nevű adatbázist hoznak létre, majd azt törlik. A megadott alapadatbázis tábláit nem migrálják vagy ürítik. Az accountnak `CREATEDB` jogosultság szükséges; ez tesztelési/admin jogosultság, nem a későbbi éles webalkalmazás ajánlott joga.

## 5. Ellenőrzött eredmények

| Ellenőrzés | Parancs / bizonyíték | Eredmény |
|---|---|---|
| Teljes P2 natív ellenőrzés | `.\scripts\Test-P2Local.ps1` | **23 passed**, 9 örökölt deprecation warning; natív PostgreSQL 18.2, Python 3.12.10 |
| Tiszta séma, ismételt upgrade, downgrade/upgrade | `test_migration_is_repeatable_reversible_and_matches_model` | Mind a 6 tábla + Alembic-verzió, indexek és újramigrálás ellenőrizve |
| ORM/migráció egyezése | `alembic check`, a tesztben is | `No new upgrade operations detected.` |
| Kapcsolatok, sózott hash, JSONB, Budapest → UTC, új engine | `test_relationships_hash_json_and_utc_survive_new_connection` | Visszaolvasás és UTC 18:00 helyett 17:00 ellenőrizve |
| Névnormalizálás és egyediség | `test_username_normalization_and_uniqueness_are_database_constraints` | Foglalt, hibás, rövid és túl hosszú név elutasítva, nincs részleges felhasználó |
| Mozihoz kötött vetítés-id és játékidő | `test_screening_identity_is_scoped_to_cinema_and_length_is_positive` | Két mozi azonos külső id-je megengedett; azonos mozin belüli duplikáció és nempozitív hossz tiltott |
| Watchlist-egyediség és hivatkozások | `test_watchlist_is_unique_per_user_and_rejects_missing_references` | Duplikáció és hiányzó FK elutasítva; saját userre szűrt lekérdezés ellenőrizve |
| Hivatkozott vetítés megőrzése | `test_saved_screening_cannot_be_deleted_and_can_be_marked_old` | Törlés tiltott, régi jelöléssel a lista megmarad |
| Nulla találatos állapot | `test_empty_fetch_state_is_persisted_and_count_cannot_be_negative` | 0 tárolható, duplikált mozi–nap és negatív számláló elutasítva |
| Tranzakciós rollback, JSONB és időpontvalidáció | `test_transactions_roll_back_invalid_json_naive_time_and_partial_writes` | Kontrollált hiba, objektum alakú attribútum és naiv időpont nem módosítja a korábbi adatot |
| Új folyamat és natív adatbázis-újraindítás | Helyi script + probe ujjlenyomat | Mind a hat tábla adata változatlan |
| Külön TOX-környezet | `python -m tox run -e py312 -- -q -p no:cacheprovider tests\test_database_unit.py tests\test_baseline.py tests\controller_tests.py tests\pycin_tests.py` | **15 passed**, 9 örökölt warning |
| Telepített függőségek | `python -m pip check` | `No broken requirements found.` |
| Célzott lint | Flake8: új adatbáziskód, migráció, P2-tesztek, probe, setup | Exit 0 |
| Python-/PowerShell-szintaxis | Pylance a modellen/migráción/probe-on, PowerShell parser a három scripten | Nincs szintaktikai hiba |
| Forrás- és wheel-build | `python -m build --no-isolation` | Sikeres; a wheel tartalmazza az adatbázisréteget, az sdist a `requirements.in` fájlt |
| Compose statikus validáció | `docker compose --profile tools config --format json`, csak szintetikus konfigurációs jelszóval | Helyes konfiguráció, belső hálózat, nincs publikált adatbázisport, PostgreSQL 18 volume-mount; **konténer nem indult** |

Darabszám: 5 örökölt teszt + 8 P1 karakterizáló teszt + [2 P2 unit teszt](../tests/test_database_unit.py) + 8 P2 PostgreSQL-integrációs teszt = **23**. Ez nem a P5-ben tervezett végleges 9/8/7 kategorizálás és nem böngészős rendszerteszt.

Az ellenőrzés során két javított probléma derült ki: a túl hosszú `VARCHAR` bemenet PostgreSQL `DataError`, nem `IntegrityError`; illetve a hash-lock mellé külön hozzáadott, hash nélküli TOX-függőségek telepítése hibás volt. A teszt a pontos hibatípust várja, a TOX most teljes dev-lockot telepít. A requests/TOX közös `chardet` kompatibilitási figyelmeztetését célzott pin szüntette meg.

A megmaradt warningok a régi Flask-Session fájlrendszeres backendjéhez és az ICS `datetime.utcnow()` hívásához tartoznak; ezek P3/P4-ben javítandók. Nem állítjuk, hogy a teljes örökölt repository lintje, Bandit-auditja vagy biztonsági kapui sikeresek.

## 6. Elkészített, de nem futtatott Compose-próba

Csak későbbi engedély esetén:

```powershell
.\scripts\Initialize-LocalEnvironment.ps1
.\scripts\Test-P2Compose.ps1
```

A [Compose-ellenőrző](../scripts/Test-P2Compose.ps1) kizárólag `pycinwa-p2-...` nevű, erre fenntartott tesztprojektben használható. Image-buildet, migrációt, teszteket és a probe-ot futtatja. Új tooling-konténerből visszaolvas, majd adatbázis-újraindítás és `--force-recreate` után összehasonlítja az ujjlenyomatot. Végül `down` történik volume-törlés nélkül.

**Függőben:** Linux tooling-image build/futás, PostgreSQL-image digest rögzítése, tiszta Compose-indulás, tényleges volume-adatmegőrzés és konténercsere. A megőrzött volume sem mentés, sem hostvesztés elleni védelem; a mentési/helyreállítási gyakorlat P8 feladata.

## 7. Új hozzájárulás és AI-ellenőrzés

Új P2-hozzájárulás az ORM-réteg, migráció, függőséglock, Compose/tooling és a tíz új teszt, továbbá a natív/Compose ellenőrző scriptek. Az örökölt webes útvonalak és 13 kiinduló teszt változatlan viselkedése igazolt.

Az AI-val előállított séma és scriptek ellenőrzése valós PostgreSQL-tranzakciókkal, upgrade/downgrade/drift-ellenőrzéssel, külön kapcsolatokkal, újraindítással, linttel és csomagépítéssel történt. A felhasználó konténerfuttatást tiltó módosítását végrehajtottuk; a nem végzett ellenőrzéseket nem tüntetjük fel sikeresként. Manuális felhasználói kódfelülvizsgálat nem állított tény.
