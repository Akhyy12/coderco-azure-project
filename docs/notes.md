![Unleash health](images/01-unleash-health.png)
![Feature flag](images/02-feature-flag.png)
![Containers running](images/03-containers-running.png)
![Flask logs](images/04-flask-logs-before.png)

## Steg 4
- Bygger på unleashorg/unleash-server:7 (låst version)
- Kollade med whoami: körs som node, inte root. Satte USER node tydligt
- Hälsokoll mot /health med wget (kollade först att wget finns)
- Compose använder nu build: ./unleash istället för färdig image

## Steg 5: Flask kopplad till Unleash
- Flaggan show-task-priority styr om uppgifter får prioritet
- Problem: prioritet visades aldrig, appen syntes inte i Unleash, inga fel i loggarna
- Felsökning, ett steg i taget:
  - Slog på loggning i Flask (logging.basicConfig), biblioteket var tyst
  - Testade nätverket inifrån Flask: /health svarade GOOD
  - Testade nyckeln med ett anrop mot /api/client/features: fungerade
  - Testade biblioteket ensamt i containern: True
  - Slutsats: felet låg i appens kod
- Orsak: raden unleash.initialize_client() saknades, klienten startade aldrig
- Lösning: lade till raden, appen syns nu under Applications i Unleash
- Test: samma curl-anrop ger priority med flaggan på, ingen priority med flaggan av

![Flag on](images/05-flag-on.png)
![Flag off](images/06-flag-off.png)


## Steg 7: Budgetlarm
- Budget på hela prenumerationen, med larm vid 50 %
- Skapad manuellt i portalen, inte i Terraform, så att terraform destroy inte tar bort skyddsnätet

## Steg 8: Terraform bootstrap
- Delade Terraform i bootstrap/ (state-lagring, körs en gång) och infra/ (projektet)
- Skapade resursgruppen med kod i stället för i portalen som i projekt 1

- Storage Account för state: TLS 1.2, inga publika filer, versionering påslagen
- Container "tfstate" där infra sparar sin state
- Referenser (azurerm_resource_group.main.name) i stället för hårdkodade namn

- infra/provider.tf har backend "azurerm", state sparas som infra.tfstate i Azure
- Backend-blocket kan inte använda referenser, eftersom det läses före allt annat

## Steg 9: Nätverk
- VNet 10.0.0.0/16 med två subnät: snet-apps (Container Apps) och snet-db (PostgreSQL)
- Delegering reserverar varje subnät för en tjänst
- Referenser i stället för hårdkodade namn, så att Terraform skapar saker i rätt ordning

## Steg 10: Databas och Key Vault

### Vad jag byggde
- PostgreSQL Flexible Server (v16, B1ms) i det privata subnätet snet-db, ingen publik åtkomst
- Privat DNS-zon kopplad till VNet:et, så att apparna hittar databasen med namn i stället för IP
- Databaslösenordet genereras av Terraform (random_password), ingen människa skriver det
- Key Vault med RBAC (roller i stället för access policies). Lösenordet sparas som hemligheten db-password
- Mig själv som "Key Vault Secrets Officer", så att Terraform får skriva hemligheten

### Problem jag löste
1. **Varning: enable_rbac_authorization deprecated**
   - Upptäckte med `terraform validate` (VS Code visade bara rött)
   - Lösning: bytte till det nya namnet `rbac_authorization_enabled`
   - Lärdom: lita på `terraform validate`, inte på editorns färger

2. **RegionalAllocationFailed**
   - Azure hade slut på kapacitet för B1ms i Sweden Central
   - Lösning: bytte region till North Europe, en enda rad tack vare referenser

3. **Resursgruppen gick inte att radera ("still contains Resources")**
   - En DNS-zon låg kvar efter databasen som misslyckades
   - Lösning: `prevent_deletion_if_contains_resources = false` i infra/provider.tf
   - OK i dev (gruppen innehåller bara mina resurser), skulle behållas i produktion

4. **Resurser försvann direkt efter att de skapats ("Root object was present, but now absent")**
   - Orsak: Azure raderade fortfarande en resursgrupp med samma namn i bakgrunden
   - Följdfel: Azure och Terraform state blev osynkade ("already exists")
   - Felsökning: `az group show` och `az postgres flexible-server show` för att se verkligt läge
   - Lösning: nya namn (rg-unleash-app, psql-omer-unleash-ne, kv-omer-unleash-ne),
     tömde state med `terraform state rm` och byggde om. 12 resurser skapades
   - Lärdom: när Azure och state är osynkade är en ren omstart ofta snabbare än att lappa

### Kostnad
- Databasen kostar per timme. Vid kort paus: `az postgres flexible-server stop`
  (bara lagring kostar, startar automatiskt efter 7 dagar). Vid längre paus: `terraform destroy`


## Steg 11: ACR och images
- Ny ACR (acrunleashdev) skapad med Terraform, admin_enabled = false (inga lösenord)
- Byggde och pushade unleash:v1 och flask:v1 med --platform linux/amd64
- Problem: "path not found", stod i terraform/infra i stället för repots rot

## Steg 12: Unleash i Azure Container Apps
- Container App med image från ACR, hämtad med Managed Identity (AcrPull)
- Hemligheter hämtas från Key Vault med Managed Identity (Key Vault Secrets User), least privilege
- DATABASE_SSL = true (Azure kräver krypterad anslutning)
- Inget standardlösenord: UNLEASH_DEFAULT_ADMIN_PASSWORD genereras av Terraform
- API-nyckeln för Flask skapas automatiskt med INIT_BACKEND_API_TOKENS
- Liveness och readiness probes mot /health
- Resultat: {"health":"GOOD"} live över HTTPS


- Problem: UNLEASH_DEFAULT_ADMIN_PASSWORD fick ingen effekt, admin skapades med unleash4all
- Åtgärd: bytte admin-lösenordet direkt i Unleash UI (appen är publik på internet)
- Att undersöka: varför variabeln inte användes
- Lärdom: kontrollera alltid att standardlösenord faktiskt är bytta, lita inte bara på konfigurationen


## Steg 13: Flask i Azure
- Container App ca-flask med image från ACR
- UNLEASH_URL är en referens till Unleash-appens adress
- API-nyckeln skapas av Terraform, sparas i Key Vault, används av både Unleash och Flask
  (verifierad med curl mot /api/client/features → 200)
- max_replicas = 1 eftersom appen sparar uppgifter i minnet (samma skäl som en Gunicorn-worker)
- min_replicas = 0, skalar ner när ingen använder den (kallstart vid första anropet)
- Resultat: flaggan styr appen live i Azure, priority syns med flaggan på och försvinner med den av

## Steg 14: Domän
- Köpte omertiftikci.com hos Namecheap (Domain Privacy på, inga tillägg)
- DNS-zonen ligger i bootstrap, inte infra: namnservrarna måste vara stabila,
  annars skulle varje terraform destroy kräva ändring hos registraren
- Bytte namnservrar hos Namecheap till Azures fyra (Custom DNS)
- Verifierade med nslookup mot 8.8.8.8: alla fyra namnservrar är azure-dns

- TODO: skärmdump på https://tm.omertiftikci.com med hänglåset, efter att appens utseende har bytts

- Certifikatet tog en stund efter "Approved" (spridning till Front Doors servrar), fungerade sedan utan varning
- Använde inte curl -k för att komma runt felet, väntade in rätt certifikat


- Trivy stoppade Unleash-imagen: 3 kritiska CVE:er i Unleash egna paket (node-tar m.fl.)
- Testade v7 och v8 lokalt med Trivy: båda sårbara, ingen rättad version finns
- Beslut: dokumenterat undantag i unleash/.trivyignore med motivering och utgångsdatum (exp:)
- Flask skannas fortfarande utan undantag. fail-fast: false så att apparna inte stoppar varandra


- "Re-run" kör om med workflow-filen från den GAMLA commiten.
  Efter ändringar i workflow-filen: kontrollera att körningen hör till rätt commit.


## Steg 16: CI/CD med GitHub Actions
- Pipeline: test (syntax + smoke test) → build → Trivy → push till ACR → deploy till Container Apps
- OIDC: GitHub-identiteten ligger i bootstrap (stabilt client_id), AcrPush + Contributor på projektets resursgrupp
- Images taggas med commit-SHA, så man vet exakt vilken kod som körs
- Terraform ignorerar image-taggen (lifecycle ignore_changes): Terraform äger infran, pipelinen äger versionen
- Problem 1: OIDC-subject saknade GitHubs ID-nummer → läste felet, uppdaterade subject
- Problem 2: fail-fast avbröt Flask när Unleash föll → fail-fast: false
- Problem 3: Trivy hittade 3 kritiska CVE:er i Unleash egna paket (v7 och v8) →
  dokumenterat undantag i unleash/.trivyignore med utgångsdatum. Flask skannas utan undantag
- Lärdom: "Re-run" använder workflow-filen från den gamla commiten

![CI/CD pipeline](images/12-cicd-pipeline.png)


- Verifierat: availability test 100 % (18/18 lyckade) från 3 platser
- Problem: action group skickade inga mejl, e-postverifiering stod på "Väntar"
- Lösning: bekräftade mejladressen via verifieringsmejlet från Azure
- Testlarm (Metric alert, statisk) kom fram som mejl ✅

![Availability test](images/13-availability-test.png)


## Steg 18: Städning
- Tog bort projekt 1 (gamla terraform/main.tf) och resurserna i Azure
- Problem: terraform destroy tog bara bort 1 resurs, för RG, ACR och miljön var data-block
- Lösning: az group delete på resursgruppen
- Lärdom: det Terraform ska äga och kunna radera måste vara resource, inte data

## Steg 19: Spåret, egen app
- Bytte exempelappen mot Spåret: en tavla för jobbansökningar (Flask, PostgreSQL, Unleash)
- Egen databas jobtracker på samma server som unleash, migreringar körs av migrate.py innan Gunicorn startar
- Demoläge: varje besökare får en egen sandlåda med exempeldata som raderas efter 24 h
- /status och /status.json visar databas, Unleash, version (commit-SHA) och flaggor
- Fyra flaggor: show-statistics, follow-up-reminder, csv-export, maintenance-mode (kill switch)
- Förenklade appen till slut: tog bort kontakter, uppladdningar och inställningar. Hellre en liten app som funkar
- Bytte allt till engelska, låste paketversioner (requirements.lock), min_replicas = 1 mot kallstarter
- Problem: pushade appen innan terraform apply → nya revisionen kraschade (ingen databas),
  Container Apps behöll den gamla. Pipelinen var grön men sajten visade gamla appen
- Lösning: terraform apply, sen körde jag om pipelinen (workflow_dispatch)
- Lärdom: infra först, sen kod

## Steg 20: Eget lösenord i Key Vault
- Lösenordet skapas av Terraform, men jag ville sätta ett eget
- lifecycle ignore_changes = [value] på secreten, annars skriver Terraform över mitt lösenord
- zsh: read -s "PW?Nytt lösenord: " (bash-syntaxen read -p funkar inte i zsh)
- az keyvault secret set, sen ny revision med --revision-suffix, annars läser appen inte in det nya värdet
- Lärdom: Container Apps cachar Key Vault-hemligheter, en ny revision tvingar fram en omläsning

## Steg 21: Kontroll av live-sajten efter deploy
- Nytt jobb i pipelinen: "Check the live site"
- Frågar /status.json tills den visar commit-SHA:n som just deployades och ok = true (max 5 min)
- Fångar just felet från steg 19: grön pipeline men gammal version live
- Tog bort min mejladress ur variables.tf (repot är publikt)

![Pipeline med smoke test](images/16-pipeline-smoke-test.png)
![Larmmejl](images/14-alert-email.png)
