# P7: deklaratív telepítés, környezetek és GitOps

## Státusz és jóváhagyott döntések

2026. november 6. A konfiguráció és az offline kiadáskezelés megvalósítva.
**A klaszter létrehozása, Argo CD-szinkron, Kubernetes-migráció, élő kiadás és
rollback még nem futott.** A korábbi lépések konténeres sikerét a felhasználó
kérésére feltételezzük, nem új bizonyítékként mérjük.

A felhasználó jóváhagyta:

- kind + Argo CD, staging/production külön namespace-ben, adatbázissal és PVC-vel;
- kizárólag localhost port-forward, külön portokkal, helyi HTTP-n kikapcsolt
  secure cookie-val; nincs Ingress, NodePort vagy LoadBalancer;
- kézi, offline P6-artifact-ellenőrzés és Git-módosítás; commit/push után
  automatikus Argo CD-szinkron; production külön kézi előléptetés;
- környezetenként külön, Gitből kizárt helyi titokfájl, Kubernetes Secret;
- csak azonos, explicit támogatott séma és migrációfájlok mellett rollback;
  nincs automatikus Alembic downgrade.

Ebben a munkában nem futott Docker-parancs, konténer, klaszter, szerver,
böngésző, image-build, Trivy vagy távoli CI. Nem telepítettünk függőséget.
A `kubectl kustomize` kizárólag helyi fájlokat renderelt, nem kapcsolódott klaszterhez.

## Megvalósítás

```text
Sikeres, kézzel publikált P6 kiadás: teljes artifact + release.json
    |
offline promote staging: minden eredeti P6 kapu és checksum újraellenőrzése
    |
Git: desired.json + workloads.yaml + kustomization.yaml
    |
kézi review/commit/push a main ágra
    |
Argo CD: staging -> DB Healthy -> migráció -> alkalmazás -> verzió/ready próba
    |
staging élő elfogadás, külön kézi promote production + review/commit/push
    |
Argo CD: ugyanez a digest, külön production adatbázissal
```

- [kind-konfiguráció](../deploy/kind.yaml): egy amd64 control-plane node, kind
  **v0.33.0**, Kubernetes **v1.35.8**, upstream kiadásból ellenőrzött node-digest.
  Ez a P6 Linux amd64 image célplatformja; ARM-hosthoz külön kiadási döntés kell.
- [Bootstrap](../scripts/Initialize-P7Cluster.ps1): explicit opt-in nélkül azonnal
  hibát ad; nincs automatikus telepítés, klasztertörlés vagy adatvisszaállítás.
  Meglévő klasztert nem cserél; ellenőrzi a node verzióját és architektúráját.
  Argo CD **v3.6.1** teljes upstream telepítése immutable Git-commitból történik,
  nem `stable`/`latest` hivatkozásból. Az Argo CD maga klaszterszintű jogosultságú
  infrastruktúra; az alkalmazásprojekt ettől külön, szűkített jogosultságot kap.
- [Bootstrap-erőforrások](../deploy/bootstrap.yaml): három namespace és külön
  `pycinwa-retain` StorageClass. A kind beépített `rancher.io/local-path`
  provisionerét használja, `WaitForFirstConsumer` és **Retain** beállítással.
- [Adatbázis-alap](../deploy/base/database.yaml): környezetenként egy PostgreSQL
  18.2 StatefulSet, belső Service és 2 GiB PVC. A PostgreSQL 18 adatkönyvtárának
  megfelelő `/var/lib/postgresql` csatolás, erőforráskorlátok és probe-ok.
  PVC és StatefulSet Argo CD-prune/törlés ellen védett.
- [Argo CD projekt és alkalmazások](../deploy/argocd.yaml): csak a projekt
  repositoryja, csak a két cél-namespace, csak a szükséges névterezett
  erőforrástípusok; nincs alkalmazásból létrehozható Secret vagy klasztererőforrás.
  `main` követése, automatikus szinkron, prune és self-heal, véges újrapróbálkozás.
- [Offline kiadáskezelő](../scripts/p7_release.py): nem futtat külső parancsot,
  nem épít image-et, nem használ hálózatot és nem commitol/pushol magától.
  A [CI](../.github/workflows/ci.yaml) a Gitben tárolt állapot és generált
  workloadok egyezését is ellenőrzi; kézzel szerkesztett drift piros kapu.

A kezdeti overlayek **inaktívak az alkalmazás szempontjából**: csak adatbázis-alapot
hivatkoznak. Nincs hamis digest, üres alkalmazás vagy kitalált sikeres kiadás.
A klaszterre telepítést a bootstrap sem kezdi el: az Argo-alkalmazások alkalmazása
külön lépés a titkok és az első valódi kiadás kijelölése után.

### Környezet- és adatizoláció határai

Mindkét namespace-ben külön `postgres`, `postgres-data`, `pycinwa-runtime`
és alkalmazás él. A rövid `postgres` DNS-név saját namespace-be oldódik.
Nincsenek hostra kinyitott adatbázisportok. Mindkét környezethez külön jelszó
és sessionkulcs szükséges; staging soha nem production-adatmásolat.

A namespace **nem hálózati vagy hostszintű biztonsági határ**. A kind alapértelmezett
hálózata mellett nem állítunk NetworkPolicy-val kikényszerített izolációt.
Egy helyi klaszter nem magas rendelkezésre állás és nem valódi internetes production.
Az alkalmazásnak szüksége van kifelé HTTPS-re a Cinema City eléréséhez.

### Migráció és visszaállítási szerződés

A P6 kiadási manifest mostantól a séma headjét és az összes verziózott
migráció SHA-256 hashét is tartalmazza. A hash CRLF/LF-normalizált, így a Windows
checkout nem különbözik a Linux-buildtől. Korábbi, `schema` mező nélküli P6
artifact **nem telepíthető**: a P6 pipeline tényleges újrafuttatása szükséges;
a korábbi mérési jegyzőkönyveket ez nem írja át.

A P7 teljesen újraértékeli a P6 eredeti JUnit-, scan-, SBOM-, image-inspect- és
registry-bizonyítékait, majd a rekonstruált teljes manifestet összehasonlítja
a kapott `release.json` tartalmával. Csak `published` állapot, a konfigurált
`ghcr.io/galj03/devops@sha256:...` repository és a helyi jóváhagyott migrációs
szerződés fogadható el. A P6 commitverzióját nem írjuk felül környezeti változóval.
A JSON/checksumok nem kiadói aláírások: az artifactot a megbízható repository
sikeres, megfelelő főági workflow-futásából kell archiválni.

Szinkronhullámok:

1. **-2/-1:** DB Service, majd a PVC és PostgreSQL együtt; Argo CD megvárja a
   Healthy állapotot. A `WaitForFirstConsumer` PVC nem kerülhet a StatefulSet
   előtti hullámba, mert fogyasztó nélkül nem kötődik, és blokkolná a szinkront.
2. **Sync/0:** ugyanazzal a kiadási digesttel migrációs Job. Nem `PreSync`,
   mert első telepítéskor az adatbázis még nem létezne.
3. **1:** alkalmazás Service/Deployment és külön worker Deployment, ugyanazzal
   az immutable image-digesttel. Az alkalmazás readiness-e a DB/séma
   elérhetőségét, liveness-e csak a folyamatot ellenőrzi; egyik sem függ a külső
   API-tól. A worker csak a `DATABASE_URL` Secret-kulcsot kapja meg, a sessionkulcsot nem.
4. **PostSync/2:** ugyanabból az image-ből HTTP readiness- és commitverzió-próba.
   Hibája sikertelen Argo CD-művelet, nem zöld kiadás.

A migráció ellenőrzi a futó image migrációfájljait, egy adatbázis-tranzakcióhoz
kötött PostgreSQL advisory lockot tart, és ugyanazon kapcsolatot adja az
Alembicnek. Üres/0001/0002/0003 séma támogatott, cél **0003**, downgrade nincs.
A lock várakozása legfeljebb 60 másodperc, a Job határideje 180 másodperc.
Hibánál a tranzakció visszagördül; az új Deployment nem indul el.
A régi alkalmazás változatlan sémájú, meghiúsult kiadáskor kiszolgálhat tovább.

Az alkalmazás/worker/migráció/post-sync konténerek nem rootként, írásvédett gyökérrel,
eldobott capabilitykkel, serviceaccount-token nélkül, korlátozott `/tmp`-vel futnak.
Nincs init-containerenként vagy web-/háttérworker-indításonként ismételt migráció.
Ne használj Argo CD selective syncet: az kihagyja a hookokat.

`desired.json` a jelenlegi és az előző, teljes P6 kiadási manifestet tárolja.
A `--rollback` csak a rögzített előző, azonos szerződésű kiadást fogadja el,
és **átírja a Git kívánt állapotát**. `kubectl rollout undo` vagy pusztán
Argo CD UI rollback nem eljárás: self-heal visszaállítaná a Gitben maradt hibát.
Sémaváltást ez a megvalósítás szándékosan blokkol. Új séma támogatásához külön
kompatibilitási döntés, mentés, próba és módosított szerződés kell; nem elég
kézzel átírni a revision mezőt. Visszafordíthatatlan változáshoz előre javítás
vagy külön adat-visszaállítás kell, nem automatikus downgrade.

## Később végrehajtandó reprodukció

**Az alábbi parancsok most nem futottak. Csak a nehéz/konténeres futtatás külön
engedélyezése után hajtsd végre őket.** PowerShell, repositorygyökér.

### 1. Kézi előfeltételek és klaszter

WSL2/Docker Desktop működő Linux amd64 konténertámogatással; kind v0.33.0;
Kubernetes 1.35-tel kompatibilis kubectl; Git; Python 3.12.10 és a meglévő
hash-lockolt fejlesztői függőségek. Elegendő szabad memória/lemez szükséges a
teljes Argo CD-hez és két adatbázishoz. A telepítő semmit nem telepít a hostra.

```powershell
.\scripts\Initialize-P7Cluster.ps1 -AllowClusterOperations
```

Minden klaszterparancs explicit `kind-pycinwa` contextet használ; a globális
current-context nem irányíthatja más klaszterre. Az infrastruktúra Gitből
újraépíthető, de az adatállapot nem Gitből származik és nem regenerálható.
Nincs Terraform state: az állapot a Kubernetes API-ban, a PV-n, a titoktárban,
valamint az archivált mentésekben/kiadási artifactokban él.

### 2. Titkok, registry és repository

Készíts két külön, hozzáférés-védett fájlt a Gitből kizárt `.secrets` könyvtárban:
`staging.env` és `production.env`. Formátumuk az alábbi; a jelölők helyére külön,
kriptográfiailag generált, legalább 32 karakteres érték kell. Ne használj idézőjelet,
ne commitold, ne másold riportba, és ne add át CLI-argumentumként a titkokat.

```text
POSTGRES_PASSWORD=<egyedi-generalt-adatbazistitok>
SECRET_KEY=<ettol-is-kulonallo-generalt-sessionkulcs>
```

```powershell
.\scripts\Set-P7Secrets.ps1 staging .\.secrets\staging.env -AllowClusterOperations
.\scripts\Set-P7Secrets.ps1 production .\.secrets\production.env -AllowClusterOperations
```

A szkript helyesen URL-kódolja a jelszót a `DATABASE_URL`-ben, és stdin-en,
server-side apply-jal küldi a Secretet, nem parancssori értékként vagy
`last-applied-configuration` annotációként. A Kubernetes Secret base64, **nem
titkosítás**; a helyi kind nem garantál encryption-at-restet. Host/kubeconfig
és Secret-olvasási jogosultság hozzáférését védeni kell. A sessionkulcs stabil
marad kiadás/rollback során. Az inicializált PostgreSQL jelszavát nem módosítja
egy Secret átírása; rotációhoz külön összehangolt DB- és alkalmazáskarbantartás kell.

Privát GHCR esetén read:packages jogosultságú hozzáférés konfigurálható, külön
a publikálási jogosultságtól. Készíts védett `.secrets\ghcr.json` dockerconfigjson
fájlt a registry leírása szerint, majd környezetenként:

```powershell
kubectl --context kind-pycinwa -n pycinwa-staging create secret generic ghcr-pull --type=kubernetes.io/dockerconfigjson --from-file=.dockerconfigjson=.\.secrets\ghcr.json
kubectl --context kind-pycinwa -n pycinwa-production create secret generic ghcr-pull --type=kubernetes.io/dockerconfigjson --from-file=.dockerconfigjson=.\.secrets\ghcr.json
```

Egy `.secrets\pull-secret-patch.json` fájl tartalma:
`{"imagePullSecrets":[{"name":"ghcr-pull"}]}`.

```powershell
kubectl --context kind-pycinwa -n pycinwa-staging patch serviceaccount default --type=merge --patch-file .\.secrets\pull-secret-patch.json
kubectl --context kind-pycinwa -n pycinwa-production patch serviceaccount default --type=merge --patch-file .\.secrets\pull-secret-patch.json
```

Nyilvános, anonim módon olvasható GHCR-image esetén ez nem szükséges.
Privát Git-repositoryhoz az Argo CD repository Secretje is külön szükséges.
GitHub read-only hozzáférés és felhasználónév legyen védett
`.secrets\git-token.txt` és `.secrets\git-user.txt` fájlban, záró újsor nélkül:

```powershell
kubectl --context kind-pycinwa -n argocd create secret generic pycinwa-repository --from-literal=type=git --from-literal=url=https://github.com/galj03/devops.git --from-file=username=.\.secrets\git-user.txt --from-file=password=.\.secrets\git-token.txt
kubectl --context kind-pycinwa -n argocd label secret pycinwa-repository argocd.argoproj.io/secret-type=repository
```

Az Argo CD adminfelületét ne tedd publikussá. Szükség esetén külön terminálban
localhoston továbbítsd: `kubectl --context kind-pycinwa -n argocd port-forward --address 127.0.0.1 service/argocd-server 8443:443`.
Az upstream kezdeti adminjelszót helyileg kezeld, és cseréld le; ne naplózd vagy
mentsd a repositoryba. Az alkalmazás GitOps-működéséhez nem kell nyitva tartott UI.

### 3. Első kiadás és előléptetés

Az új sémaadatot is tartalmazó, sikeres P6 pipeline teljes system artifactját
őrizd meg eredeti alkönyvtáraival, például `reports\p7\release-a` alatt.
A `release.json` önmagában nem elegendő. Az offline parancsok önmagukban
most is biztonságosak, de valódi artifact még nem áll rendelkezésre:

```powershell
.\.venv\Scripts\python.exe -m scripts.p7_release promote staging .\reports\p7\release-a
.\.venv\Scripts\python.exe -m scripts.p7_release check
git diff -- deploy/environments/staging
git add deploy/environments/staging
git commit -m "Promote validated release to staging"
git push origin main
# Csak az infrastruktura es a titkok elokeszitese utan, elso alkalommal:
kubectl --context kind-pycinwa apply -f .\deploy\argocd.yaml
```

A három környezeti fájlt együtt kell review-zni, commitolni és pusholni.
Argo CD ezt követően figyeli a Git kívánt állapotát. Nem indul távoli build/CD
GitHub-hostolt runnerből a helyi klaszter felé. A kezdetben még inaktív production
alkalmazás is létrehozza saját adatbázisát, ha az Argo-konfigurációt alkalmazzuk.

Külön terminálokban:

```powershell
kubectl --context kind-pycinwa -n pycinwa-staging port-forward --address 127.0.0.1 service/pycinwa 5001:8000
kubectl --context kind-pycinwa -n pycinwa-production port-forward --address 127.0.0.1 service/pycinwa 5002:8000
```

Az utóbbi csak az első production-előléptetés után használható. A localhost HTTP
secure-cookie kivétel **nem használható internetes éles telepítéshez**; ahhoz TLS,
`SESSION_COOKIE_SECURE=true` és külön elérési konfiguráció kell.

```powershell
.\scripts\Test-P7Deployment.ps1 staging -AllowClusterOperations
# Ezutan F1/F2/F3/F5 es az API-hibas F4 ut ellenorzese stagingen.
# Csak sikeres staging-elfogadas utan:
.\.venv\Scripts\python.exe -m scripts.p7_release promote production .\reports\p7\release-a --confirm-production
git diff -- deploy/environments/production
git add deploy/environments/production
git commit -m "Promote staging digest to production"
git push origin main
# Inditsd el a production port-forwardot is.
.\scripts\Test-P7Deployment.ps1 production -AllowClusterOperations
```

Az előléptető az **aktuális staginggel teljesen azonos** P6 kiadást követeli.
Az élő staging felhasználói elfogadás emberi kapu: a program nem állítja,
hogy a Gitbeli staging-digest önmagában működési bizonyíték.

A live ellenőrző hibánál leáll; rolloutot, élő digestet, HTTP readiness-t és
commitverziót, Argo CD Synced/Healthy állapotot és a hookokat is tartalmazó
Succeeded műveletet követel. Csak ezután ír `reports\p7-<környezet>.json` riportot.
Ez verzióbizonyíték, nem watchlist-/ICS-tartalmi teszt.

### 4. Valódi verzióváltás és kompatibilis rollback

1. Kiadás A stagingen/productionben; tesztfiók, ismert watchlist és ICS.
   Rögzítsd a commitot, digestet, sémahash-szerződést és az Argo Git-revízióját.
   A fiókadatokat/ICS-t ne commitold.
2. Kiadás B valóban **másik forráscommitból**, ugyanazzal a sémaszerződéssel,
   teljes sikeres P6 kiadási pipeline után. Nem elegendő ugyanazt a kódot
   másik `APP_VERSION` értékkel újracsomagolni.
3. B előléptetése előbb stagingre, majd annak élő elfogadása után productionre.
   Mindkét környezetben futtasd a live ellenőrzőt; ugyanazzal a tesztfiókkal
   új bejelentkezés után a korábbi saját lista és ICS tartalmát is ellenőrizd.
4. Production rollback az archivált A artifactból:

   ```powershell
   .\.venv\Scripts\python.exe -m scripts.p7_release promote production .\reports\p7\release-a --rollback --confirm-production
   git diff -- deploy/environments/production
   git add deploy/environments/production
   git commit -m "Restore previous compatible production digest"
   git push origin main
   .\scripts\Test-P7Deployment.ps1 production -AllowClusterOperations
   ```

5. Az image ismét A, de a watchlist nem A időpontjára áll vissza: a közös,
   változatlan production-PVC **aktuális adata** marad. Új bejelentkezés, saját
   lista és ICS összevetése szükséges. Dokumentáld a tényleges időket/hibákat.
6. Staging külön állapot: szükség esetén saját `--rollback` művelettel állítsd
   vissza, nem production-adatmásolással.

Megerősített hiba esetén a hibás Git-digestet ezzel az eljárással javítsd.
Sikertelen bootstrap/szinkron után a hibát a Job/Pod eseményeiből, Argo állapotból
és titokmentes naplókból vizsgáld; ne töröld a PVC-t és ne kapcsold ki a kapukat.
Adatbázis vagy klaszter elvesztésekor mentésből helyreállítás kell (P9).

### Tárolómegőrzés és lebontás

A PVC/StatefulSet prune-védelme és a PV `Retain` policy nem mentés. A kind node
konténerének törlése, teljes klasztertörlés és hostvesztés adatvesztést okozhat.
Namespace-törlés szintén veszélyes, ezért nincs automatizált teardown.
PVC véletlen törlése utáni `Released` PV újrakötése külön kézi, ellenőrzött
helyreállítás; nem automatikus újraprovisionálás és nem igazolt P7 képesség.

Tiszta újraépítés előtt legyen külön tárolt, kipróbált mentés, titokpéldány és
archivált kiadási artifact. A megőrzött helyi PV ugyanazon hoston sem jelent
klasztertörlés elleni garanciát. A helyi IaC-alternatíva oktatói elfogadását
és a valódi tiszta reprodukciót külön bizonyítani kell.

## Offline bizonyíték és fennmaradó elfogadás

[P7 tesztek](../tests/test_p7_release.py): artifact-újraértékelés és minden
kötelező bizonyíték sérülésének elutasítása; tiltott/hiányos/idegen release;
production megerősítés és staging-azonosság; két kiadás és rollback Gitállapota;
kézi drift; migrációs lock, ismeretlen séma és image-tamper; HTTP post-sync
verzió/siker/hiba; környezeti render és megőrzési/sync-konfigurációk.
A tesztbeli release-ek szintetikusak, **nem éles kiadási bizonyítékok**.

Reprodukálható könnyű ellenőrzés:

```powershell
$env:TEST_DATABASE_URL = ""
$env:P5_RUN_CONTAINERS = ""
$env:P6_IMAGE = ""
$env:P6_APP_VERSION = ""
.\.venv\Scripts\python.exe -m pytest tests\test_p6_release.py tests\test_p7_release.py -q -p no:cacheprovider --cov=scripts.p7_release --cov-report=term
.\.venv\Scripts\python.exe -m scripts.p7_release check
.\.venv\Scripts\python.exe -m flake8 app.py pycin pycinwa tests scripts setup.py
```

A célzott P6/P7 futás: **95 sikeres**, ebből **42 új P7 eset**; a P7 kiadáskezelő
utasításlefedettsége **96,43%**. Mindkét aktív overlay ténylegesen átment a helyi
`kubectl kustomize` renderelésen, mind a hét objektum megfelelő namespace-t kapott,
és mindhárom alkalmazás-/Job-image ugyanazt a digestet használta.
A PowerShell parser mindhárom új szkriptet elfogadta; a bootstrap opt-in nélküli
hibája külső parancs indítása nélkül igazolt. Python szintaxisellenőrzés sikeres.
A teljes könnyű offline regresszió **267 sikeres, 37 kihagyott** esettel zárult;
a kihagyások a korábbról ismert 22 PostgreSQL-, 8 integrációs és 7 rendszerteszt.
A repository teljes meglévő flake8 ellenőrzése és mindkét inaktív környezet
offline kívántállapot-kapuja is sikeres. A riportok a Gitből kizárt
`reports\p7-offline.xml` és `reports\p7-regression.xml` fájlokban vannak.

**Halasztott, még nem bizonyított:** tiszta kind-felépítés; provisioner/PVC tényleges
viselkedése; registry/repository titkokkal pull/szinkron; a hullámok és migrációs
tranzakció valós működése; Git-változásból automatikus kiadás; valódi A/B rollback
azonos saját listával/ICS-sel; konténercsere utáni megőrzés. A korábbi P5 S6
Compose-próbája nem helyettesíti a P7 történeti Kubernetes-kiadási bizonyítékot.
P8 (OpenTofu), P9 (megfigyelhetőség és helyreállítás) és P10 (véglegesítés) továbbra is további munka.

AI-javaslat szakmai ellenőrzése: a migráció nem PreSync hook lett, mert az első
telepítéskor még nincs adatbázis; Sync-hullámban a PostgreSQL Healthy állapota után
fut. A kitalált kezdeti digest helyett inaktív overlay, a pusztán revision-alapú
rollback helyett hash-egyező migrációs szerződés és artifact-újraellenőrzés készült.
Ezeket offline sikeres és hibás ágakkal ellenőriztük, nem klaszterpróbának állítjuk.

Upstream források a verzió-/sorrenddöntésekhez:
[kind v0.33.0](https://github.com/kubernetes-sigs/kind/releases/tag/v0.33.0),
[Argo CD v3.6.1](https://github.com/argoproj/argo-cd/releases/tag/v3.6.1),
[Argo CD sync phases/waves](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-waves/).
