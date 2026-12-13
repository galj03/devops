# Felhasználói folyamatok

Ez a dokumentum a pycinwa fő felhasználói folyamatait írja le. Mindegyiket a csomagolt rendszeren futó böngészős rendszerteszt ([tests/acceptance/system/test_system.py](../tests/acceptance/system/test_system.py)) is ellenőrzi. A tesztek a valódi alkalmazásképet, PostgreSQL-t és egy vezérelhető Cinema City API-helyettesítőt használnak. A futtatás módja: [README – Reproduction from a clean environment](../README.md#reproduction-from-a-clean-environment).

| Folyamat | Típus | Teszt |
|---|---|---|
| F1 Keresés, belépés, watchlist, ICS-letöltés | fő út | `test_s1` |
| F2 Hibás mentés, majd javítás | hibaút | `test_s2` |
| F3 Cinema City API-kiesés és felépülés | hibaút / helyreállítás | `test_s3` |
| F4 Regisztráció, kijelentkezés, hibás belépés, új böngésző | fő út + hibaút | `test_s7` |
| F5 Újraindítás és adatmegőrzés | helyreállítás | `test_s4` |
| F6 Adatbázis-mentés és visszaállítás | helyreállítás | `test_s5` |
| F7 Verzióváltás és visszalépés | kiadáskezelés | `test_s6` |

## F1. Keresés, belépés, watchlist, ICS-letöltés

1. A felhasználó regisztrál, majd kijelentkezik (a regisztráció automatikusan belépteti).
2. A `/main/` oldalon cím, dátum, hossz és mozi szerint keres. A találati lista csak a szűrőknek megfelelő vetítést mutatja.
3. A bejelentkezés nélküli találatnál a „Sign in to save" hivatkozás a belépő oldalra visz.
4. Belépés után az „Add to watchlist" gomb elmenti a vetítést a felhasználó saját, adatbázisban tárolt listájába.
5. A watchlist oldalon az „Export" gomb `watchlist.ics` fájlt ad. Ebben pontosan egy esemény van, UTC időpontokkal, a film valós hosszával és stabil `@pycinwa` UID-del.

## F2. Hibás mentés, majd javítás (hibaút)

1. A felhasználónak már van mentett vetítése.
2. Érvénytelen vetítésazonosítóval (`/main/api/add-to-watchlist/999999`) próbál menteni a CSRF-védett űrlapon keresztül.
3. Az alkalmazás a „Your watchlist is unchanged" üzenetet mutatja. A lista és az ICS-export (azonos UID) változatlan marad.
4. A felhasználó eltávolítja, majd újra hozzáadja a vetítést. Az export ugyanazt az eseményt (azonos UID) tartalmazza, duplikáció nélkül.

## F3. Cinema City API-kiesés és felépülés (hibaút)

1. A felhasználónak van mentett vetítése, a katalógus adata elavul (15 perces gyorsítótár lejárt).
2. Az API hibát ad. A keresés ekkor is működik: „Showing saved data" jelzés mellett a mentett adatot mutatja.
3. A mentett watchlist exportja nem hív külső API-t, ezért azonos UID-del továbbra is letölthető.
4. Olyan dátumnál, amelyhez még nincs mentett adat, az oldal 200-as válasszal „Programme data is loading" állapotot mutat, nem hibaoldalt.
5. Az API helyreállása után a háttérmunkás (worker) frissíti a katalógust, a frissítési jelzés eltűnik, az export változatlan.

## F4. Regisztráció, kijelentkezés, hibás belépés, új böngésző

1. Túl rövid (3–64 karakteres szabályt sértő) felhasználónévvel a regisztráció elutasításra kerül, és a hibaüzenet a szabályt nevezi meg.
2. Érvényes adatokkal a regisztráció sikeres, a felhasználó a watchlist oldalra kerül. Ott ment egy vetítést.
3. Kijelentkezés után a `/watchlist/` a belépő oldalra irányít.
4. Hibás jelszóval a belépés az „Invalid username or password" üzenetet adja (a rendszer adatbázisban követi a próbálkozásokat).
5. Új böngészőkörnyezetben, helyes jelszóval belépve ugyanaz a lista és ugyanaz az ICS-esemény jelenik meg: a lista nem a munkamenethez, hanem a fiókhoz tartozik.

## F5. Újraindítás és adatmegőrzés (helyreállítás)

1. A felhasználónak van mentett vetítése.
2. Az `app` és `db` szolgáltatás újraindul, az export azonos UID-del működik.
3. Az alkalmazás leáll, az adatbázis-konténer lecserélődik (`--force-recreate`), majd az alkalmazás újraindul.
4. Új böngészőből belépve a lista és az export változatlan, mert az adat a PostgreSQL-kötetben él.

## F6. Adatbázis-mentés és visszaállítás (helyreállítás)

1. A felhasználónak van mentett vetítése.
2. A `pg_dump --format=custom` mentést készít (`PGDMP` fejléc).
3. Egy külön, üres `restored` adatbázis-szolgáltatás indul, és `pg_restore --exit-on-error` tölti be a mentést.
4. Az alkalmazás a visszaállított adatbázisra mutat. Új böngészőből belépve ugyanaz a lista és ugyanaz az UID jelenik meg.

## F7. Verzióváltás és visszalépés

1. A felhasználó az előző verziót futtató alkalmazással ment egy vetítést.
2. Az alkalmazás a jelenlegi, majd újra az előző képre vált (`X-App-Version` a `/health/ready` válaszban jelzi a verziót).
3. Mindkét verzió mellett a mentett adat és az ICS-export (azonos UID) változatlan: a séma-migráció visszafelé kompatibilis.

Kubernetesen a kiadás és a visszalépés a [P7 dokumentumban](p7-gitops-es-kornyezetek.md) leírt `scripts/p7_release.py` folyamattal történik.
