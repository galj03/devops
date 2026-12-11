# Háttérworker a külső API frissítéséhez

## Megvalósítás

**A webes kérés csak feladatot ütemez.** A Cinema City API lekérése és a
PostgreSQL-mentés külön worker folyamatban fut. A feladatsor PostgreSQL-t
használ, nem igényel Redis-t vagy más infrastruktúrát.

### Feladat-életciklus

- A `refresh_jobs` egy mozi–helyi dátum párhoz egy feladatot tart fenn;
  egyedi kulcsa deduplikál. A `FetchState` változatlanul csak a sikeres
  adatfrissítést jelzi.
- A worker PostgreSQL-tranzakcióban, `SKIP LOCKED` zárolással veszi fel a munkát,
  majd tranzakción kívül kérdezi le és validálja az API-t. A 60 másodperces,
  lease-tokenes zárolás lejárat után újra felvehető. A meglévő `fetch_events()`
  és `store_events()` végzi a validálást és az atomi adatmentést.
- Legfeljebb öt feldolgozási kísérlet van, exponenciális, legfeljebb 60
  másodperces várakozással. A véglegesen hibás feladat 5 perc után újra
  ütemezhető.
- A webalkalmazás friss adat hiányakor sorba állít, és az adatbázisból válaszol.
  Korábbi adat frissítés alatt stale jelzést kap; előzmény nélkül a felület
  betöltést/hibát jelez, nem sikeres üres eredményt. Az oldal a státuszvégpontot
  lekérdezve frissül a worker befejeztével.

### Konténer és ellenőrzés

A [Compose](../compose.yaml) az alkalmazással azonos runtime image-ből külön
workert indít. A worker a `database` hálózaton éri el a PostgreSQL-t, az
`outbound` hálózaton az API-t; nincs hostportra kitéve. A P5 integrációs stack
konténerként is elindítja.

A [worker PostgreSQL-tesztjei](../tests/test_worker_database.py) ellenőrzik a
deduplikációt, a sikeres feldolgozást és mentést, a korlátozott újrapróbálást
és a lejárt lease visszavételét. A CI külön worker-ellenőrzést futtat
PostgreSQL-lel; az offline regresszió a worker egységtesztjeit is futtatja.
Az [Alembic `0003` migráció](../migrations/versions/0003_refresh_jobs.py)
hozza létre a feladatsort.
