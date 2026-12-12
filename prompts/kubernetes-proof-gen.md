User: Hogyan tudom elindítani a Kubernetes környezetet, hogy abban is le tudjam tesztelni a helyes működést? Mely tesztek igazolják a helyes működést, verziókiadást, stb.?

Copilot: Megnézem a megadott rendszer-elfogadási teszteket, valamint a Kubernetes/CI konfigurációkat és projektleírást, hogy konkrét indítási és ellenőrzési lépéseket adjak.

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\tests\\acceptance\\system\\test_system.py"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj"
}

Find files matching `**/*{docker,compose,k8s,kube,helm,chart,workflow,github,jenkins,gitlab}*`

Find files matching `**/{README*,Makefile,pyproject.toml,requirements*.txt,pytest.ini,tox.ini}`

Find files matching `devops/**/*`

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\README.md"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\compose.yaml"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\compose.p5.yaml"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\tox.ini"
}

"Read" failed
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\kovetelmenyek.txt"
}
Tool execution failed: Path does not exist

A projektben már van P7-es kind + Argo CD útvonal, így a lényeg a staging/production indítás, titkok és deploy acceptance szkriptek pontos sorrendje. Ezeket a fájlokat nézem meg, hogy a parancsok ne csak általános Kubernetes-példák legyenek.

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\docs\\p7-gitops-es-kornyezetek.md"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\scripts\\Initialize-P7Cluster.ps1"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\scripts\\Set-P7Secrets.ps1"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\scripts\\Test-P7Deployment.ps1"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\deploy\\kind.yaml"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\deploy\\bootstrap.yaml"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\deploy\\argocd.yaml"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\.github\\workflows\\ci.yaml"
}

Search for `^#{1,4} |Initialize-P7Cluster|Set-P7Secrets|Test-P7Deployment|p7_release|kust...`

Find files matching `deploy\environments\**`

Find files matching `tests\acceptance\**`

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\deploy\\environments\\staging\\kustomization.yaml"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\deploy\\environments\\production\\kustomization.yaml"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\deploy\\base\\kustomization.yaml"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\scripts\\p7_release.py"
}

Read , lines 136 to 216
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\docs\\p7-gitops-es-kornyezetek.md",
  "view_range": [
    136,
    216
  ]
}

Read , lines 215 to 305
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\docs\\p7-gitops-es-kornyezetek.md",
  "view_range": [
    215,
    305
  ]
}

Read , lines 317 to 360
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\docs\\p7-gitops-es-kornyezetek.md",
  "view_range": [
    317,
    360
  ]
}

Search for `^def test_|^def describe|assert .*|S[1-7]|I[1-8]|U[1-9]`

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\deploy\\base\\database.yaml"
}

Read , lines 1 to 135
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\docs\\p7-gitops-es-kornyezetek.md",
  "view_range": [
    1,
    135
  ]
}

Read , lines 1 to 110
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\docs\\p5-tesztek-es-ci.md",
  "view_range": [
    1,
    110
  ]
}

Read , lines 1 to 70
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\docs\\p6-artifact-es-biztonsagi-kapuk.md",
  "view_range": [
    1,
    70
  ]
}

Search for `F1|F2|F3|F4|F5|P7|kind|Kubernetes|TEST_DATABASE_URL|P5_RUN_CONTAINERS`

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\tests\\acceptance\\system\\conftest.py"
}

A projektben a Kubernetes útvonal a **kind + Argo CD**, külön staging és production namespace-szel. Fontos különbség: a megadott `S1–S7 rendszertesztek` **Docker Compose tesztek**, nem Kubernetes-tesztek. A P7 Kubernetes-folyamatot külön kell elindítani; a dokumentáció szerint a valódi klaszterindítás, Argo CD-szinkron, kiadás és rollback még nincs élőben igazolva.

## Kubernetes környezet indítása

PowerShellben, a `devops` projektkönyvtárból:

1. **Előfeltételek:** működő Docker Desktop/WSL2 Linux amd64 konténertámogatással, kind **v0.33.0**, Kubernetes 1.35-tel kompatibilis `kubectl`, Git és Python 3.12.10. A klaszterindító script explicit engedélyezést követel.

```powershell
.\scripts\Initialize-P7Cluster.ps1 -AllowClusterOperations
```

2. Hozz létre két, Gitből kizárt titokfájlt: `.secrets\staging.env` és `.secrets\production.env`. Mindegyikben legyen külön, kriptográfiailag generált, legalább 32 karakteres érték:

```text
POSTGRES_PASSWORD=<egyedi titok>
SECRET_KEY=<ettől különböző sessionkulcs>
```

Telepítsd őket:

```powershell
.\scripts\Set-P7Secrets.ps1 staging .\.secrets\staging.env -AllowClusterOperations
.\scripts\Set-P7Secrets.ps1 production .\.secrets\production.env -AllowClusterOperations
```

A Kubernetes Secret értékei base64-kódoltak, nem titkosítottak; védd a gépet és a kubeconfigot. Ha a GHCR image privát, a registry-pull és privát Git-repository beállítása is szükséges.

3. **Kiadás nélkül az alkalmazás overlaye inaktív.** Előbb a GitHub Actionsből kell egy sikeres, publikált P6-kiadás és annak teljes system artifactja. Kézi workflow futtatáskor válaszd a `run_container_checks=true` és `publish_release=true` opciókat; ez csak az alapértelmezett ágról engedélyezett. Az artifact teljes tartalmát mentsd el, ne csak a `release.json`-t.

4. Az artifactból készíts staging kívánt állapotot, ellenőrizd, majd review/commit/push után alkalmazd az Argo CD konfigurációt:

```powershell
.\.venv\Scripts\python.exe -m scripts.p7_release promote staging .\reports\p7\release-a
.\.venv\Scripts\python.exe -m scripts.p7_release check

# A staging-változás review/commit/push után:
kubectl --context kind-pycinwa apply -f .\deploy\argocd.yaml
```

Argo CD `main` ágat figyel, ezért a változásnak fel kell kerülnie a távoli repóba. A deploy részletes sorrendje és privát registry/Git hozzáférés beállítása: `P7 runbook`.

5. Külön PowerShell-ablakban indítsd a staging port-forwardot, majd futtasd az élő verzióellenőrzést:

```powershell
kubectl --context kind-pycinwa -n pycinwa-staging port-forward --address 127.0.0.1 service/pycinwa 5001:8000
```

```powershell
.\scripts\Test-P7Deployment.ps1 staging -AllowClusterOperations
```

A production előléptetés külön, staging elfogadása után történik; ahhoz a `promote production ... --confirm-production` szükséges. A runbook kezdetben **nem aktív production kiadást** tartalmaz.

## Mely tesztek mit bizonyítanak?

- **Offline P7 kiadáskezelési tesztek:**  
  `tests\test_p6_release.py` és `tests\test_p7_release.py` az artifact érvényességét, digestet, migrációs szerződést, Git desired state-et, staging→production szabályt és kompatibilis rollbacket ellenőrzik. Korábban **95 célzott P6/P7 teszt ment át, ebből 42 P7**; ez offline bizonyíték, nem élő klaszterteszt.

```powershell
.\.venv\Scripts\python.exe -m pytest tests\test_p6_release.py tests\test_p7_release.py -q -p no:cacheprovider
.\.venv\Scripts\python.exe -m scripts.p7_release check
```

- **Élő Kubernetes verzióellenőrzés:** a `Test-P7Deployment.ps1` rolloutot, a futó image digestjét, `/health/ready` HTTP 200-at, az `X-App-Version` commitazonosítót, valamint az Argo CD `Synced`/`Healthy`/`Succeeded` állapotát ellenőrzi és riportot ír. **Nem ellenőrzi** a felhasználói watchlist vagy ICS tartalmát.

- **Funkcionális staging-elfogadás:** stagingen böngészőből is ellenőrizd a F1–F5 utakat: keresés; bejelentkezés, watchlist és ICS; hibás művelet utáni adatmegőrzés és javítás; API-hiba/helyreállás; regisztráció, kijelentkezés és új böngészőből visszajelentkezés. A rollout-riport önmagában nem helyettesíti ezeket.

- **Compose-os S1–S7:** ezek böngészős rendszerelfogadási tesztek; többek között restart/adatmegőrzést, külön adatbázisba mentés-visszaállítást és image-verzióváltást tesztelnek, de **nem igazolják a Kubernetes PVC-t, Argo CD-szinkront vagy valódi Kubernetes rollbacket**. Az S6 tesztverzió-váltása sem bizonyít két eltérő forráskód-kiadást; ehhez két valódi, külön commitból publikált kompatibilis artifact kell.

A CI pull requestnél automatikusan futtatja a PostgreSQL integrációt és a Compose-os rendszerellenőrzést; kézi workflow-futtatásnál ezekhez `run_container_checks=true` kell. A workflow-követelmények a `CI konfigurációban`, az S1–S7 tesztek jelentése a `P5 tesztdokumentációban` található.

User: Csináltam release-eket. Ezekkel tervezz meg, majd miután jóváhagytam azt, futtass egy próbát és mentsd ki a bizonyítékokat az #attachment:evidence mappába. A próba tartalmazza a klaszter felépítését a leírt módon, egy verzióváltást és rollbacket. Bizonyítékként mentsd ki a futtatott parancsok outputját külön fájlokba, futtatásonként. Élőben is futtasd  a kiadáskezelési teszteket

Copilot: Előbb csak a helyi release-artifactokat, Git állapotot és a futtatási előfeltételeket ellenőrzöm; klasztert nem hozok létre és kiadást/tesztet nem futtatok a jóváhagyásod előtt. Az ezek alapján készülő tervben külön jelzem az esetleges hiányzó artifactokat vagy kockázatokat.

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\evidence"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\reports"
}

Find files matching `**/release.json`

Find files matching `reports/**/*`

Find files matching `.secrets/*`

Ran terminal command: Set-Location 'D:\Programs\University\devops-proj\devops'; git status --short; git branch --show-current; git remote -v

Search Tools

List GitHub Actions workflows in a repository
Completed with input: {
  "method": "list_workflow_runs",
  "owner": "galj03",
  "repo": "devops",
  "resource_id": "ci.yaml",
  "perPage": 10,
  "workflow_runs_filter": {
    "status": "completed"
  }
}

List GitHub Actions workflows in a repository
Completed with input: {
  "method": "list_workflows",
  "owner": "galj03",
  "repo": "devops",
  "perPage": 20
}

List GitHub Actions workflows in a repository
Completed with input: {
  "method": "list_workflow_runs",
  "owner": "galj03",
  "repo": "devops",
  "resource_id": "ci.yaml",
  "perPage": 20,
  "workflow_runs_filter": {
    "event": "workflow_dispatch",
    "status": "completed"
  }
}

List GitHub Actions workflows in a repository
Completed with input: {
  "method": "list_workflow_jobs",
  "owner": "galj03",
  "repo": "devops",
  "resource_id": "48877035123",
  "workflow_jobs_filter": {
    "filter": "all"
  }
}

List GitHub Actions workflows in a repository
Completed with input: {
  "method": "list_workflow_run_artifacts",
  "owner": "galj03",
  "repo": "devops",
  "resource_id": "48877035123",
  "perPage": 20
}

List GitHub Actions workflows in a repository
Completed with input: {
  "method": "list_workflow_run_artifacts",
  "owner": "galj03",
  "repo": "devops",
  "resource_id": "48874050865",
  "perPage": 20
}

Ran terminal command: Set-Location 'D:\Programs\University\devops-proj\devops'; git tag --list; git log -5 --oneline --decorate

List GitHub Actions workflows in a repository
Completed with input: {
  "method": "list_workflow_runs",
  "owner": "galj03",
  "repo": "devops",
  "resource_id": "ci.yaml",
  "perPage": 5,
  "workflow_runs_filter": {
    "branch": "v0.1.1",
    "status": "completed"
  }
}

List GitHub Actions workflows in a repository
Completed with input: {
  "method": "list_workflow_runs",
  "owner": "galj03",
  "repo": "devops",
  "resource_id": "ci.yaml",
  "perPage": 5,
  "workflow_runs_filter": {
    "branch": "v0.1.0",
    "status": "completed"
  }
}

Ran terminal command: $names = @('docker','kind','kubectl','python'); foreach ($name in $names) { $cmd = Get-Command $name -ErrorAction SilentlyContinue; if ($cmd) { "$name=$($cmd.Source)" } else { "$name=NOT_FOUND" } }; Set-Location 'D:\Programs\University\devops-proj\devops'; foreach ($path in @('.secrets\staging.env','.secrets\production.env','reports\p7\release-a')) { "$path exists=$(Test-Path -LiteralPath $path)" }

List GitHub Actions workflows in a repository
Completed with input: {
  "method": "list_workflow_run_artifacts",
  "owner": "galj03",
  "repo": "devops",
  "resource_id": "48576370576",
  "perPage": 20
}

List GitHub Actions workflows in a repository
Completed with input: {
  "method": "list_workflow_run_artifacts",
  "owner": "galj03",
  "repo": "devops",
  "resource_id": "48561675268",
  "perPage": 20
}

Ask User
Completed with input: {
  "message": "**Javasolt próbaterv (még semmit nem módosítottam vagy futtattam):**\n\n1. Két külön forráscommitból származó, teljes P6 publikált artifact ellenőrzése: a kiadási manifest, image digest és azonos migrációs/sémaszerződés legyen meg. Ez kell az A → B → A rollbackhez. A helyi `reports` alatt nincs ilyen bundle; a GitHubon látható v0.1.0/v0.1.1/v0.1.2 futások csak offline/source/unit artifactokat készítettek, az image-build és system jobok nem futottak, ezért ezeket önmagukban nem telepíteném.\n2. A `.secrets\\staging.env` és `.secrets\\production.env` fájlokat te készíted elő külön, erős értékekkel. **A titkokat ne küldd el.** A kind v0.33.0 nincs telepítve; Docker és kubectl viszont elérhető.\n3. Az artifactok és titkok validálása után kind klaszter + Argo CD felépítése, majd A stagingre, live ellenőrzés, A productionre, B stagingre, B productionre, végül rollback A-ra. A klasztert/PVC-ket nem bontanám le a próba végén.\n4. Futtatnám az offline kiadáskezelési teszteket, minden átmenet után a `Test-P7Deployment.ps1` élő ellenőrzést, és stagingen a releváns felhasználói F1–F5 smoke-utakat. Minden egyes parancs stdout/stderr/exit code kimenete külön, sorszámozott fájlba kerülne az `evidence` alatt; titokértéket vagy titkos manifestet nem mentenék oda.\n\n**Fontos:** az Argo CD jelenleg a `main` ágat figyeli, tehát a dokumentált valódi GitOps teszthez a desired-state átmeneteket commitolni és `main`-re pusholni kell. Ezt csak kifejezett jóváhagyásoddal tenném. Ha ezt nem engedélyezed, csak lokális Kubernetes-próbát lehet csinálni, ami nem bizonyít teljes GitOps kiadáskezelést.\n\nKérlek hagyd jóvá a kívánt futtatási kört, add meg a két teljes P6 artifact helyi könyvtárát (ha még nincs meg, írd: „nincs”), és jelezd, hogy a két titokfájl elő van-e készítve. Titkok értékét ne írd be.",
  "requestedSchema": {
    "properties": {
      "execution_scope": {
        "type": "string",
        "title": "Jóváhagyás és hatókör",
        "description": "A teljes terv GitHub main push-sal jár; alternatívaként kérhetsz csak lokális próbát, ami nem teljes GitOps-bizonyíték.",
        "oneOf": [
          {
            "const": "approve_full_with_main_push",
            "title": "Jóváhagyom a teljes próbát, beleértve a main pushokat"
          },
          {
            "const": "approve_local_only_no_push",
            "title": "Csak lokális próbát hagyok jóvá, main push nélkül"
          },
          {
            "const": "revise_plan",
            "title": "Módosítsuk a tervet"
          }
        ]
      },
      "release_a_path": {
        "type": "string",
        "title": "A verzió teljes P6 artifact könyvtára",
        "description": "Helyi útvonal a teljes, publikált release artifacthoz, release.json-nal és a teljes bizonyítékcsomaggal; ha nincs meg, írd: nincs."
      },
      "release_b_path": {
        "type": "string",
        "title": "B verzió teljes P6 artifact könyvtára",
        "description": "Másik forráscommitból készült, teljes publikált artifact; az A-val azonos sémaszerződésű legyen; ha nincs meg, írd: nincs."
      },
      "secrets_ready": {
        "type": "boolean",
        "title": "A titokfájlok előkészítve",
        "description": "Mindkét fájl helyben létezik a .secrets alatt. Az értékeket ne oszd meg."
      }
    }
  }
}

A jóváhagyás megvan, de a két telepíthető P6 artifact hiányzik, ezért a klasztert és a version/rollback próbát még nem indítom. Addig lefuttatom a jóváhagyott, klaszter nélküli P6/P7 kiadáskezelési teszteket és a kívánt állapot ellenőrzését; mindkét parancs kimenetét külön evidence fájlba mentem.

Ran terminal command: Set-Location 'D:\Programs\University\devops-proj\devops'; $dir = 'evidence'; New-Item -ItemType Directory -Force -Path $dir | Out-Null; $file = Join-Path $dir '001-p6-p7-offline-tests.txt'; $command = '.\.venv\Scripts\python.exe -m pytest tests\test_p6_release.py tests\test_p7_release.py -q -p no:cacheprovider --cov=scripts.p7_release --cov-report=term'; $started = (Get-Date).ToUniversalTime().ToString('o'); $output = & .\.venv\Scripts\python.exe -m pytest tests\test_p6_release.py tests\test_p7_release.py -q -p no:cacheprovider --cov=scripts.p7_release --cov-report=term 2>&1; $code = $LASTEXITCODE; @("Started UTC: $started", "Command: $command", '--- output ---') + @($output | ForEach-Object { "$_" }) + @('--- end output ---', "Exit code: $code") | Set-Content -LiteralPath $file -Encoding UTF8; Write-Output "Evidence: $file"; Write-Output "Exit code: $code"; if ($code -ne 0) { exit $code }

Ran terminal command: Set-Location 'D:\Programs\University\devops-proj\devops'; $dir = 'evidence'; New-Item -ItemType Directory -Force -Path $dir | Out-Null; $file = Join-Path $dir '002-p7-desired-state-check.txt'; $command = '.\.venv\Scripts\python.exe -m scripts.p7_release check'; $started = (Get-Date).ToUniversalTime().ToString('o'); $output = & .\.venv\Scripts\python.exe -m scripts.p7_release check 2>&1; $code = $LASTEXITCODE; @("Started UTC: $started", "Command: $command", '--- output ---') + @($output | ForEach-Object { "$_" }) + @('--- end output ---', "Exit code: $code") | Set-Content -LiteralPath $file -Encoding UTF8; Write-Output "Evidence: $file"; Write-Output "Exit code: $code"; if ($code -ne 0) { exit $code }

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\evidence\\001-p6-p7-offline-tests.txt"
}

Read 
Completed with input: {
  "path": "D:\\Programs\\University\\devops-proj\\devops\\evidence\\002-p7-desired-state-check.txt"
}

Az offline futások zöldek, a kívánt állapot pedig helyesen „inaktív” — nincs még release GitOpsba kijelölve. A teljes próbát továbbra is az artifactok hiánya blokkolja; most csak azt kell eldöntenünk, honnan kerülnek elő a két, valóban kiadási kapukon átment release-bundle-ök.

Ask User
Completed with input: {
  "message": "A helyi és Actions-adatok alapján a `v0.1.0`, `v0.1.1`, `v0.1.2` tagekhez nincs P6 image/system kiadási artifact; a legutóbbi tagfutásban a build, image-security, integration és system jobok kihagyódtak. A rollouthoz két teljes, publikált P6 artifact kell külön commitból, azonos migrációs szerződéssel. Melyik úton folytassuk?",
  "requestedSchema": {
    "properties": {
      "next_step": {
        "type": "string",
        "title": "Következő lépés",
        "oneOf": [
          {
            "const": "provide_artifacts",
            "title": "Később megadom a két teljes P6 artifact helyi útvonalát"
          },
          {
            "const": "help_create_artifacts",
            "title": "Segíts megtervezni, hogyan készülhet el két érvényes P6 release-artifact"
          },
          {
            "const": "revise_or_stop",
            "title": "Álljunk meg vagy módosítsuk a tervet"
          }
        ]
      },
      "additional_context": {
        "type": "string",
        "title": "Megjegyzés (opcionális)",
        "description": "Ne küldj titkokat. Ha később kész artifactod van, itt megadhatod a helyi könyvtárak útvonalát."
      }
    }
  }
}

Megnézem, van-e már a `develop` ágon külön, érdemi forráscommit, amelyből a második verzió kiadható lenne; ez dönti el, hogy csak két workflow-futtatás kell-e, vagy előbb új, valódi kódváltozás szükséges.

Ran terminal command: Set-Location 'D:\Programs\University\devops-proj\devops'; git rev-list --left-right --count origin/main...origin/develop; git log --oneline --left-right origin/main...origin/develop; git diff --stat origin/main...origin/develop

Added 2 artifacts or references
Completed with input: {
  "items": [
    {
      "type": "file",
      "label": "P6/P7 offline kiadáskezelési tesztek",
      "uri": "file:///D:/Programs/University/devops-proj/devops/evidence/001-p6-p7-offline-tests.txt",
      "isArtifact": true
    },
    {
      "type": "file",
      "label": "P7 desired-state ellenőrzés",
      "uri": "file:///D:/Programs/University/devops-proj/devops/evidence/002-p7-desired-state-check.txt",
      "isArtifact": true
    }
  ]
}

Ask User
Completed with input: {
  "message": "Az offline tesztek 100 sikeres esetet adtak (96% `scripts.p7_release` coverage), a desired-state ellenőrzés pedig mindkét overlayt helyesen inaktívnak találta. A kimenetek: `001-p6-p7-offline-tests.txt` és `002-p7-desired-state-check.txt`.\n\nA két branch jelenlegi fájltartalma azonos; a `develop` csak egy merge commit-tal van a `main` előtt, ezért abból nem lenne szabályos B verziót fabrikálni. A jelenlegi workflow csak `main`-ről enged publikálni, és a régi v0.1.x tagfutások nem adtak kiadási image/artifactot.\n\nAjánlott út: a jelenlegi `main` állapotból teljes P6 publikált artifact legyen A; ezután egy valódi, kívánt forráskód-változás kerüljön `main`-re, abból készüljön B; mindkettő ugyanazon séma/migrációs szerződéssel fusson át a teljes `run_container_checks=true`, `publish_release=true` kapun. Ezután folytatható az A → B → A klaszterpróba. Alternatíva a CI kiadási szabályának módosítása, hogy ellenőrzött történeti tagekből is lehessen artifactot backfill-elni; ez már külön kód- és policy-változás.",
  "requestedSchema": {
    "properties": {
      "artifact_strategy": {
        "type": "string",
        "title": "Artifactok előállításának módja",
        "oneOf": [
          {
            "const": "main_then_real_change",
            "title": "Ajánlott: A a mostani mainből, B egy későbbi valódi kódváltozásból"
          },
          {
            "const": "enable_historical_tag_backfill",
            "title": "Módosítsuk a CI-t, hogy történeti tagekből is publikálhasson"
          },
          {
            "const": "external_artifacts",
            "title": "Más forrásból szerzek két teljes P6 artifactot"
          }
        ]
      },
      "approval_for_ci_change": {
        "type": "boolean",
        "title": "CI/policy módosítás jóváhagyása",
        "description": "Csak a történeti tag backfill opcióhoz releváns; a módosítás külön review-t és új CI-ellenőrzést igényel.",
        "default": false
      }
    }
  }
}

A kiválasztott úton **nem módosítom a CI-t**, és nem készítek mesterséges B verziót. A mostani `main` forráscommit `807f963ad5115b7306f59c3e1413874823aac8e2`; a `develop` eltérése csak merge commit, a fájltartalma azonos. Ezért B-hez valódi, kívánt alkalmazáskód-változás kell.

**Artifactok előállítása:**

1. GitHubon nyisd meg az **Actions → Pycinwa verification → Run workflow** oldalt. Válaszd a `main` ágat, és jelöld be a `run_container_checks=true` és `publish_release=true` opciókat. Publikálás csak az alapértelmezett ágról és sikeres kapuk után történhet.
2. Csak akkor tekintsd A-t érvényesnek, ha a teljes futás sikeres, a P6 kapuk publikált kiadást igazolnak, és létrejön a `pycinwa-system-<commit SHA>` artifact. **A teljes artifactot** töltsd le, ne csak a `release.json`-t; őrizd meg a benne lévő fájlstruktúrát.
3. Később kerüljön egy tényleges alkalmazáskód-változás `main`-re. Ellenőrizzétek, hogy nem változtatta meg a támogatott sémát/migrációszerződést, majd ugyanígy futtasd a teljes workflow-t B-re. A második artifactnak másik forráscommitból kell származnia.
4. Add meg a két letöltött bundle helyi útvonalát. Csak ezek validálása után folytatható az A → B → A klaszterpróba.

A korábbi `v0.1.0–v0.1.2` tagfutások nem adtak kiadási artifactot: nincs hozzájuk publikált, teljes P6 image/system bizonyíték. A **kind klasztert még nem építettem fel**, a verzióváltást és rollbacket nem futtattam.

A jóváhagyott, klaszter nélküli ellenőrzés viszont lefutott: **100 teszt sikeres**, `scripts.p7_release` lefedettsége 96%; a kívánt állapot ellenőrzése mindkét overlayt inaktívnak találta. Kimenetek: `001-p6-p7-offline-tests.txt` és `002-p7-desired-state-check.txt`.