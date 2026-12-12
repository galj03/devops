# P9: megfigyelhetőség, SLI/SLO és terhelési ellenőrzés

**Státusz (2026. december 12.):** a [fejlesztési terv 8.3 pontja](fejlesztesi-terv.md#83-megfigyelhetőség) szerinti metrikák, strukturált naplók, riasztások és dashboard megvalósultak, és helyi Docker Compose környezetben valódi terhelés alatt ellenőrizve lettek. A P9 másik fele (mentési ütemezés, mért RTO/RPO, helyreállítási gyakorlat) **nem része ennek a munkának, nyitott.** A CI-be kötés a 8. pont szerint **bekerült a workflow-ba, de távoli futás még nem volt**.

## 1. Architektúra

Az elrendezés a [c6-galj03 laborét](../../c6-galj03/README.md) követi (`observability/`, `policy/`, konténerben futó ellenőrzők), de az alkalmazásra szabva:

```text
 Böngésző/terhelés ─▶ app (Gunicorn, 2 worker) ──┐  OTLP/HTTP, 5 s
                                                  ├──▶ OpenTelemetry Collector ◀── scrape 5 s ── Prometheus ◀── Grafana
 worker (Cinema City lekérés) ────────────────────┘     (belső hálózat, nincs hostport)          (127.0.0.1)    (127.0.0.1)
```

| Döntés | Indok |
|---|---|
| Az alkalmazás **OpenTelemetry SDK-val küld (push)**, nem saját `/metrics` végpontot ad | Gunicorn két worker-folyamatot indít; folyamatonként külön `/metrics` félrevezető lenne. A collector folyamatonként külön `instance` címkét kap, `sum()` összegzi őket. A worker nem is fogad HTTP-t. |
| Collector → Prometheus exporter, Prometheus scrape (`honor_labels`) | Az OpenTelemetry-jelölés (`job`, `instance`) megmarad; a Prometheus szabályai és riasztásai változatlanok. |
| Nincs `/metrics` az alkalmazásban, az OTLP-fogadó csak belső hálózaton | Nem nő a támadási felület. Csak a Prometheus és a Grafana publikált, `127.0.0.1`-en. |
| Alapértelmezetten nincs exportőr (`OTEL_EXPORTER_OTLP_ENDPOINT` nélkül) | A natív futtatás, a tesztek és a P7 Kubernetes-overlayek viselkedése nem változik; ott a metrikák nem kerülnek exportálásra (**nincs ellenőrizve**, nincs Kubernetes-oldali Prometheus). |
| Rögzített, digestes image-ek | Reprodukálhatóság: collector 0.167.0, Prometheus 3.17.0, Grafana 13.4.0. |

## 2. A terv 8.3 pontjainak teljesítése

| A terv elvárása | Megvalósítás | Ellenőrzés | Eredmény |
|---|---|---|---|
| HTTP-kérésszám, késleltetés, hibaarány **útvonalanként, kis kardinalitással** | `http.server.request.duration` hisztogram (`http_route` = útvonalsablon, módszer, státusz). Nyers URL, felhasználó, ID, session nincs címkében. Health nincs benne. | `tests/test_p9_observability.py` (útvonalsablon, `unmatched`), L4 (élő sorozatok, sorozatszám-korlát, tiltott címkék) | Teljesül |
| Külső API-kérések ideje, hibái, korábbi adat felhasználásának száma | A worker méri: `pycinwa_external_api_fetches_total{outcome}`, `…fetch_duration_seconds`, `pycinwa_refresh_jobs_total`. A régi adat: `pycinwa_catalog_lookups_total{freshness=fresh\|stale\|pending}` | Offline egységtesztek; L5 (kontrollált kiesés: 322 hibás lekérés, riasztás), L6 | Teljesül |
| Adatbázis-kapcsolati hibák, exporthibák | `pycinwa_database_errors_total{source=request\|readiness\|worker}`, `pycinwa_watchlist_exports_total{outcome}` | Offline tesztek; **L10: a db konténer leállítása** → 503, `DatabaseErrors` riasztás, visszaindítás után a mentett lista változatlan | Teljesül |
| Strukturált naplók korrelációs azonosítóval, jelszó/titok/sessioncookie nélkül | JSON-naplók (`pycinwa/logs.py`): `request_id` (`X-Request-ID` a válaszban; csak jól formált bejövő azonosító marad meg), egy `http_request_completed` esemény útvonalsablonnal. Kivétel esetén csak az osztálynév. A worker naplóiban `job_id`. | Offline: lekérdezési string és felhasználó nem kerül a naplóba; L8: élő napló, a session-süti, `SECRET_KEY`, adatbázisjelszó, CSRF-token és felhasználónév nem szerepel | Teljesül. A webes kérés és a worker-feladat között **nincs** közös azonosító (külön folyamat, külön életciklus). |
| Élőségellenőrzés külső API nélkül; készenlét az adatbázissal és sémával | Már létezett (`/health/live`, `/health/ready`) | L10 (db leállítva: live 200, ready 503), korábbi tesztek | Teljesül |
| Dashboard HTTP-, adatbázis- és API-viselkedésről | Grafana „Pycinwa overview”, 18 panel, fájlból provisionálva, `editable: false` | L7: Grafana egészséges, datasource OK, minden panel lekérdezése lefut, hat kulcspanelen adat van; offline: csak létező szabályokra és metrikákra hivatkozik | Teljesül |
| SLI/SLO: watchlist ≥ 99% sikeres, p95 ≤ 1 s dokumentált terhelés mellett; külső API-t igénylő keresés külön SLI | `policy/slo.json` + `observability/rules.yml`, lásd 3. pont | promtool egységtesztek (10 eset), L1–L3, L5 | Teljesül a rögzített labor-terhelésre |
| Kontrollált hibához kapcsolódó látható jelzés | Cinema City-kiesés, adatbázis-kiesés, collector-kiesés | L5, L9, L10 | Teljesül |

## 3. SLI-k, SLO-k és kizárások

Mérési ablak: **30 s** (labor-érték). Rövid tesztből nem állítható havi rendelkezésre állás; a 28–30 napos SLO-megfelelést **nem mértük**.

| SLI | Jó esemény / összes | Cél | Kizárások |
|---|---|---|---|
| Mentett watchlist elérhetősége (`/watchlist/`, `/watchlist/export`) | 2xx / (2xx + 5xx) | ≥ 99% | 3xx (nem bejelentkezett átirányítás), 4xx (kliens- és CSRF-hiba), `unmatched` |
| Mentett watchlist késleltetése | 2xx válaszok p95 | ≤ 1 s | ugyanaz |
| Keresés (`/main/`, `/movies/`) elérhetősége és késleltetése | mint fent | ≥ 99%, p95 ≤ 1 s | ugyanaz. Ezek csak az adatbázist olvassák. |
| **Külső API** (a worker lekérései) | sikeres lekérés / összes (retry-val együtt) | 95% és p95 ≤ 5 s — **saját, jóvá nem hagyott javaslat** (a terv nem ad célt, 12. pont) | – |

A 1 s a hisztogram pontos vödörhatára, így a p95 nem interpolációs műtermék. Szabályok: `pycinwa:*_request_rate`, `*_error_ratio`, `*_latency_p95_seconds` (c6-mintára). **Adathiány nem jelent nulla hibát:** forgalom nélkül a kéréssűrűség 0, de a hibaarány és a p95 *nem létezik* (nem 0 és nem NaN); ezt promtool-teszt és L9 is bizonyítja. A számlálóújraindulás (folyamat-újraindítás) `rate()`-tel kezelt; egyenlőtlen forgalmú példányok forgalommal súlyozva összegződnek.

Riasztások: `WatchlistAvailabilityBelowSLO`, `WatchlistLatencyAboveSLO`, `SearchAvailabilityBelowSLO`, `SearchLatencyAboveSLO` (0,2 kérés/s feletti forgalomnál, 15 s fennállás után), `ExternalApiFailing`, `DatabaseErrors`, `ExportFailures`, `TelemetryMissing`. Gyors labor-értékek, nem éles ajánlások; hibakeret-égési (burn rate) riasztás **nincs**.

## 4. Terhelési terv

`tests/load/` (`P9_RUN_LOAD=1`), jegyzőkönyv: `reports/load/summary.json`. Eldobható, véletlen nevű Compose-projekt (`compose.p5.yaml` + `compose.observability.yaml`): alkalmazás, worker, PostgreSQL, a kontrollált Cinema City-helyettesítő, collector, Prometheus, Grafana. Élő szolgáltatást nem ér el. A terhelést Python-szálak adják (zárt hurok, 4 bejelentkezett fiók munkamenet-sütije újrahasználva, mert a regisztráció/bejelentkezés 10 kísérlet/cím korlátos). Forgalmi arány: 55% mentett lista, 10% export, 25% keresés/filmoldal, 10% hozzáadás+törlés.

| Fázis | Virtuális felhasználó | Idő | Cél |
|---|---:|---:|---|
| baseline | 2 | 20 s | alapállapot |
| peak | 24 | 60 s | SLO nagy terhelés alatt; hideg napokra új külső lekérések |
| fault | 12 | 30 s | a helyettesítő 503-at ad: a mentett lista marad, a külső API jelzése látható |
| recovery | 12 | 30 s | helyreállítás, új napok sikeres lekérése, riasztások megszűnése |

Minden SLI-t **kétszer** mérünk: a kliens saját mintáiból és a szerveroldali OpenTelemetry/Prometheus nyers számlálóinak fázisonkénti különbségéből (nincs extrapoláció). A kettőnek meg kell egyeznie a kérésszámban (tolerancia 2%).

| ID | Állítás |
|---|---|
| L1 | Baseline: mindkét SLI teljesül, kliens- és szerveroldalon is |
| L2 | Csúcs: mindkét SLI teljesül; a szerver minden kérést látott; nincs 5xx/átviteli hiba |
| L3 | A recording rule-ok egyeznek a céllal; normál terhelésnél egyetlen SLO-riasztás sem aktív |
| L4 | Teljes metrikacsaládok, nulla értékű hibaszámláló, korlátos kardinalitás, health nincs benne |
| L5 | Külső API kiesése: hibás lekérések, `ExternalApiFailing`; **mentett lista és keresés SLO-n belül marad** |
| L6 | Helyreállítás: új lekérés sikeres, minden riasztás megszűnik |
| L7 | Grafana dashboard és panel-lekérdezések |
| L8 | JSON-naplók, korreláció, titokmentesség |
| L10 | Adatbázis-kiesés: 503, `DatabaseErrors`, adatmegőrzés, helyreállás |
| L9 | Néma telemetria: `TelemetryMissing`; adathiány nem „nulla hiba” |

### Mért eredmények (2026-12-12, Windows 11, Docker Desktop, 1 futás, 10 teszt sikeres, 423 s)

| Fázis | VU | Csoport | Kérés (kliens/szerver) | Elérhetőség (kliens/szerver) | p95 (kliens/szerver) |
|---|---:|---|---:|---|---|
| baseline | 2 | watchlist | 393/393 | 100,00%/100,00% | 12 ms/10 ms |
| baseline | 2 | search | 171/171 | 100,00%/100,00% | 22 ms/24 ms |
| peak | 24 | watchlist | 8340/8340 | 100,00%/100,00% | 101 ms/23 ms |
| peak | 24 | search | 3225/3225 | 100,00%/100,00% | 118 ms/45 ms |
| fault | 12 | watchlist | 2168/2168 | 100,00%/100,00% | 102 ms/23 ms |
| fault | 12 | search | 894/894 | 100,00%/100,00% | 159 ms/98 ms |
| recovery | 12 | watchlist | 3151/3151 | 100,00%/100,00% | 37 ms/21 ms |
| recovery | 12 | search | 1152/1152 | 100,00%/100,00% | 59 ms/34 ms |

Külső lekérések (sikeres/hibás): baseline 0/0, csúcs 85/0, kiesés 0/322 (`ExternalApiFailing`), helyreállás 86/0. A helyreállítás után egy riasztás sem maradt aktív.

**Megfigyelések és korlátok**

- **A szerveroldali p95 alulméri a felhasználói késleltetést telítettség közelében.** Csúcson a kliens p95 101 ms, a szerver 23 ms: a különbség a Gunicorn (2 worker × 2 szál) sorában várakozás, amit a Flask-hook már nem lát. Az SLO-t ezért a kliensoldali mérés is igazolja; éles környezetben a reverse proxy/ingress késleltetését kell mérni.
- Az 1 s-os cél nagy tartalékkal teljesül (≈ 190 SLI-kérés/s a csúcson); **a telítési pont nincs felkutatva**, így a tartalék nem kapacitásbecslés. A terhelés és az alkalmazás ugyanazon a gépen fut, a mérés terhelt gépen torzulhat.
- Egy futás, nem statisztika. A CI-futóból származó értékek eltérhetnek; erre a küszöbök bőven tartalékot adnak, de **CI-n még nem futott**.
- Az `ExternalApiFailing` riasztás `keep_firing_for: 30s`-et használ, mert a feladatok csak lekérés közben mérnek (szaggatott forgalom). A 5 perces újrapróbálási hűtés miatt a helyreállást új napokra kért adattal mutatjuk be.
- A mentett watchlist SLI-jébe az export is beleszámít; a kliens p95 a teljes válasz törzsét tartalmazza.
- A Kubernetes-overlayekbe (P7) **nem** került collector/Prometheus; az ottani környezetben a telemetria ki van kapcsolva.

## 5. Biztonsági megjegyzések

- Új függőségek: `opentelemetry-api/sdk/exporter-otlp-proto-http 1.46.1` (+ `protobuf`, `googleapis-common-protos`…), hash-zárolva; Trivy (2026-12-12) a `requirements.txt`-re **0** sérülékenységet jelzett.
- A három megfigyelési image-et Trivy-vel is átnéztük (nem része a P6-kapunak): collector 0, Prometheus 0, **Grafana 13.4.0: 7 HIGH/CRITICAL az Alpine-rétegben és 2 a bundled Tempo-pluginban**. Ez fejlesztői eszköz, belső hálózat, csak loopback-port, de a P6-ban a PostgreSQL-hez hasonlóan **nincs kapuval lefedve**.
- Titok: `GRAFANA_ADMIN_PASSWORD` kötelező környezeti érték (`${…:?}`), `scripts\Initialize-LocalEnvironment.ps1` generálja; a repóban nincs literal jelszó (teszt őrzi). A meglévő `.env`-hez kézzel kell generált értéket hozzáadni. A terhelésteszt véletlen jelszavakat használ.
- Az image-ek `read_only`, `cap_drop: ALL`, `no-new-privileges`.

## 6. Futtatás

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_p9_observability.py -q -p no:cacheprovider   # offline, 18 teszt
.\.venv\Scripts\python.exe -m scripts.p9_observability check                                  # promtool + collector + compose
$env:P9_RUN_LOAD = "1"; .\.venv\Scripts\python.exe -m pytest tests/load -q -p no:cacheprovider  # terhelés, ~7 perc
.\.venv\Scripts\python.exe -m scripts.p9_observability report                                  # Markdown-összegzés
```

Az offline tesztek a `policy/slo.json`, a szabályok, a dashboard, a Compose-overlay és a telemetria összhangját is védik (pl. a riasztási küszöb = 1 − cél, az 1 s pontos vödörhatár, a terhelés fiókszáma a hitelesítési korláton belül).

## 7. Mit nem igazol ez a munka

Havi SLO-megfelelés; kapacitás/telítési pont; távoli CI-futás; Kubernetes-oldali telemetria; mentés/visszaállítás RTO/RPO mérése; az egyes kérések és worker-feladatok közös nyomkövetése (trace); a Grafana image sérülékenységeinek kezelése.

## 8. CI-integráció (jóváhagyva és bekötve a `.github/workflows/ci.yaml`-ba; távolon még nem futott)

A meglévő sorrend: `unit`, `worker-unit`, `lint`, `offline-regression`, `source-security` → `build-image` → (`image-security`, `integration`, `opentofu-check`) → `system` (itt történik a publikálás).

1. **`observability-check`** (új, gyors, függetlenül futhat, a `lint` mellé): `python -m scripts.p9_observability check`. Push-on is fusson (nincs szükség a jelölt image-re, ~1–2 perc), és kerüljön a `build-image` `needs` listájába. Indok: hibás szabály/collector-konfiguráció a drága image-build előtt buktat. A `tests/test_p9_observability.py` már az `offline-regression` része (offline, a `tests/load` esetek ott kihagyva).
2. **`load-test`** (új): `needs: build-image`, **párhuzamosan** az `image-security`/`integration` jobbal; csak ott fusson, ahol a többi konténeres job (`pull_request`, vagy `workflow_dispatch` + `run_container_checks`). Lépései: a jelölt `candidate-image.tar` betöltése és az image-azonosító ellenőrzése (mint az `image-security`-ban), `P6_IMAGE=<id>` + `P9_RUN_LOAD=1`, `python -m pytest tests/load`, majd `python -m scripts.p9_observability report >> $GITHUB_STEP_SUMMARY`, végül `reports/load/` feltöltése (`if: always()`, 90 nap). `timeout-minutes: 25`.
3. **A `system` jobhoz `needs: load-test`**, így a publikálás csak teljesült SLO-k mellett történhet, de a kritikus út nem nyúlik meg (a terhelésteszt az integrációval párhuzamos).

Miért a `build-image` *után* és a `system`/publikálás *előtt*: a terhelést pontosan arra a jelölt image-re kell futtatni, amelyet publikálunk (a P6-elv: ugyanazt teszteljük, vizsgáljuk és publikáljuk); korábban nincs mit mérni, később már késő megakadályozni a kiadást. Kockázat: a három megfigyelési image Docker Hubról töltődik (névtelen letöltési korlát; szükség esetén `docker login`). A terhelés-összegzés a `check_p6_release manifest` bizonyítékának kötelező része: `load/load.xml` (pontosan 10 sikeres L-eset, a jelölt image-azonosítóval és commit-tal) és `load/summary.json` (az SLO-policy egyezik a repóbelivel, minden fázis és oldal teljesíti a célt, volt kiesés és helyreállás, nem maradt aktív riasztás). A hiányzó vagy sértő bizonyíték letiltja a kiadást; ezt a `tests/test_p6_release.py` védi.
