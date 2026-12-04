# Spåret: a job application tracker on Azure

Spåret ("the track" in Swedish) is a board for keeping track of a job search. Every application is a card that moves along a line, from saved listing to offer, like a train between stations.

I built it for the CoderCo Azure assignment. The app runs on Azure Container Apps, the infrastructure is written in Terraform, features are switched on and off with Unleash, and every push to `main` is tested, scanned, deployed and checked against the live site.

**Live:** https://tm.omertiftikci.com
The demo button gives you your own sandbox with sample data, so you don't need an account. Server health is at [/status](https://tm.omertiftikci.com/status).

![Landing page](docs/images/app-landing.png)

## Contents

- [What the app does](#what-the-app-does)
- [Architecture](#architecture)
- [Repository layout](#repository-layout)
- [Running it locally](#running-it-locally)
- [How it was built](#how-it-was-built)
- [CI/CD](#cicd)
- [Feature flags](#feature-flags)
- [Monitoring](#monitoring)
- [Security](#security)
- [Tech stack](#tech-stack)
- [Lessons learned](#lessons-learned)
- [What I would do next](#what-i-would-do-next)

## What the app does

- **Board.** Five columns: Saved, Applied, Interview, Offer, Rejected. Drag cards between them with the mouse, or long-press on a phone.
- **Application page.** Interviews with preparation notes and "how it went", a timeline of every status change, and a calendar file for each interview.
- **Overview.** How many applications reached each stage, reply rate, and a to-do list of deadlines and applications waiting too long for a reply.
- **Demo mode.** Every visitor gets an isolated workspace with sample data. It is deleted after 24 hours.
- **Status page.** Database, Unleash, running version (commit SHA), migrations and the current state of each feature flag.

| Board | Application |
| --- | --- |
| ![Board](docs/images/app-board.png) | ![Application](docs/images/app-application.png) |

![Overview](docs/images/app-overview.png)

## Architecture

```mermaid
flowchart LR
    user([User]) -->|HTTPS| dns[Azure DNS<br/>tm.omertiftikci.com]
    dns --> afd[Azure Front Door<br/>managed TLS certificate]

    subgraph rg[rg-unleash-app, North Europe]
        subgraph vnet[VNet 10.0.0.0/16]
            subgraph snetapps[snet-apps]
                subgraph cae[Container Apps environment]
                    flask[ca-flask<br/>Spåret, Flask + Gunicorn]
                    unleash[ca-unleash<br/>Unleash server]
                end
            end
            subgraph snetdb[snet-db]
                pg[(PostgreSQL Flexible Server<br/>databases: jobtracker, unleash)]
            end
        end
        kv[Key Vault<br/>passwords and tokens]
        acr[Container Registry]
        appi[Application Insights<br/>+ Log Analytics]
        alerts[Availability test<br/>and alerts]
    end

    afd --> flask
    flask -->|feature flags| unleash
    flask --> pg
    unleash --> pg
    kv -.->|secret references| flask
    kv -.->|secret references| unleash
    acr -.->|image pull, managed identity| cae
    flask -.->|telemetry| appi
    alerts -.->|email| user

    gh[GitHub Actions] -->|OIDC, no stored secrets| acr
    gh -->|deploy new revision| cae
    gh -->|smoke test| afd
```

How a request travels: the browser hits Front Door, which terminates TLS with a certificate Azure manages, and forwards to the Flask container. Flask reads its data from PostgreSQL over the private network and asks Unleash which features are on. The database has no public endpoint at all, only a private DNS zone inside the VNet.

The Terraform state lives in a separate resource group (`rg-unleash-terraform`) together with the DNS zone and the GitHub identity. Those things should outlive a `terraform destroy` of the app itself: the DNS zone's name servers are registered with the domain registrar, and the pipeline's identity needs a stable client ID.

## Repository layout

```
.
├── app/                     Spåret (Flask)
│   ├── app.py               routes, login, CSRF, security headers
│   ├── db.py, logic.py      queries and business rules
│   ├── flags.py             Unleash client
│   ├── telemetry.py         OpenTelemetry to Application Insights
│   ├── migrate.py           runs migrations/*.sql before Gunicorn starts
│   ├── migrations/          SQL schema, one file per change
│   ├── templates/, static/  HTML, CSS and JavaScript, no frontend framework
│   ├── tests/               pytest, runs against a real PostgreSQL
│   ├── requirements.txt     direct dependencies, pinned
│   ├── requirements.lock    every package, pinned (used by the Dockerfile)
│   └── Dockerfile
├── unleash/                 Unleash image and a documented .trivyignore
├── db/init/                 creates the jobtracker database locally
├── terraform/
│   ├── bootstrap/           state storage, DNS zone, GitHub OIDC identity
│   └── infra/               everything else
├── .github/workflows/       CI/CD
├── docs/
│   ├── notes.md             my build diary (in Swedish)
│   └── images/
└── docker-compose.yml       the whole stack locally
```

## Running it locally

You need Docker.

```bash
cp .env.example .env         # fill in your own values
docker compose up --build
```

- Spåret: http://localhost:3000
- Unleash: http://localhost:4242

`docker compose` starts PostgreSQL, Unleash and Spåret. The `jobtracker` database is created on the first start, and the app runs its migrations itself before it starts.

To run the tests you need a PostgreSQL with a `jobtracker` database:

```bash
cd app
pip install -r requirements-dev.txt
DATABASE_HOST=localhost DATABASE_USERNAME=... DATABASE_PASSWORD=... pytest -v
```

## How it was built

I built it in phases and wrote down every step and problem in [docs/notes.md](docs/notes.md).

1. **Unleash locally.** Docker Compose with Unleash and PostgreSQL, and a first Flask app that reads a flag.
2. **Budget and Terraform bootstrap.** A budget alert on the subscription, then a storage account for remote state and the DNS zone.
3. **Network and database.** VNet with one subnet for Container Apps and one delegated to PostgreSQL. Private DNS, no public database access.
4. **Key Vault and identities.** Passwords are generated by Terraform and stored in Key Vault. The containers read them as Key Vault references through a managed identity, which also pulls images from ACR.
5. **Container Apps.** Unleash and Flask in one Container Apps environment, with readiness and liveness probes.
6. **Domain and HTTPS.** I bought `omertiftikci.com`, pointed it at Azure DNS and put Front Door in front with a managed certificate on `tm.omertiftikci.com`.
7. **CI/CD.** GitHub Actions with OIDC, Trivy scanning and deploy by commit SHA.
8. **Monitoring.** Application Insights, an availability test from three locations and email alerts.
9. **Spåret.** I replaced the sample app with my own and added migrations, a demo mode, a status page and a smoke test after deploy.

## CI/CD

![Pipeline](docs/images/16-pipeline-smoke-test.png)

On every push to `main` that touches the app:

1. **Test.** Pytest against a real PostgreSQL 17 service container (34 tests).
2. **Build, scan, push, deploy.** Runs for both images at once (matrix). Docker build with the commit SHA baked in, Trivy fails the job on critical vulnerabilities, push to ACR, then `az containerapp update` with the new image tag.
3. **Check the live site.** Polls `https://tm.omertiftikci.com/status.json` until it reports the commit that was just deployed and that everything is healthy. If the new version isn't live within five minutes, the pipeline goes red.

GitHub logs in to Azure with OIDC (federated credentials), so there are no Azure passwords stored in GitHub. The identity only has AcrPush and Contributor on the app's resource group.

Terraform owns the infrastructure and the pipeline owns the image version. Terraform has `ignore_changes` on the image, so a `terraform apply` never rolls back a deploy.

## Feature flags

Four flags in Unleash control Spåret in production. A change shows up in the app within about 15 seconds, without a deploy.

| Flag | What it does |
| --- | --- |
| `show-statistics` | Key figures on the overview |
| `follow-up-reminder` | Highlights applications waiting too long for a reply |
| `csv-export` | The "Download CSV" button on the board |
| `maintenance-mode` | Kill switch: the app stays readable but blocks every change |

![Flags on the status page](docs/images/15-flags-live.png)

## Monitoring

- **Application Insights** gets requests, errors and custom counters through OpenTelemetry.
- **Availability test** loads the site every 15 minutes from Amsterdam, Dublin and Paris.
- **Alerts** email me if the site goes down or if Unleash keeps restarting.
- **/health** checks the database and is used as the readiness probe, so a container that can't reach the database gets no traffic.

![Availability test](docs/images/13-availability-test.png)

## Security

- No secrets in the repo. Passwords live in Key Vault, locally in a git-ignored `.env`.
- The database is only reachable from inside the VNet.
- The containers run as a non-root user.
- Trivy scans both images on every build. Unleash has three known critical CVEs in its own packages with no fixed version yet. They are listed in `unleash/.trivyignore` with a reason and an expiry date, and the Flask image is scanned without exceptions.
- The app sets a strict Content Security Policy (no inline scripts or styles), uses CSRF tokens on every form, and only redirects to internal paths after login.
- Exact package versions in `requirements.lock`, so a rebuild gives the same image.

## Tech stack

| Area | Tools |
| --- | --- |
| App | Python 3.12, Flask, Gunicorn, psycopg 3, plain HTML/CSS/JS |
| Feature flags | Unleash |
| Database | Azure Database for PostgreSQL Flexible Server |
| Containers | Docker, Azure Container Registry, Azure Container Apps |
| Networking | VNet, private DNS, Azure Front Door, Azure DNS |
| Secrets | Azure Key Vault, managed identities |
| IaC | Terraform with remote state in Azure Storage |
| CI/CD | GitHub Actions, OIDC, Trivy |
| Monitoring | Application Insights, OpenTelemetry, Log Analytics, Azure Monitor alerts |

## Lessons learned

- **Infrastructure first, then code.** I once pushed the new app before running `terraform apply`. The new revision couldn't find its database and crashed, and Container Apps quietly kept serving the old revision. Nothing broke for users, but the pipeline was green while the site still showed the old app. That is why the smoke test now checks the commit SHA, not just that the site answers.
- **Key Vault updates aren't instant.** Container Apps caches Key Vault secrets. After changing a password I had to force a new revision before the app picked it up.
- **`data` blocks are not owned by Terraform.** `terraform destroy` only removed one resource, because the rest were `data` lookups. Things Terraform should delete must be `resource` blocks.
- **Re-run uses the old workflow file.** "Re-run jobs" in GitHub Actions runs the workflow from the original commit, so changes to the workflow need a new run.
- **Check default passwords.** Unleash started with its default admin password even though I had set another one. I changed it by hand and stopped trusting that config alone does the job.
- **Simple wins.** The first version of Spåret had contacts, file uploads and settings. I removed them, because a smaller app that works well was worth more than many half-finished features.

## What I would do next

- Run `terraform plan` on pull requests and `terraform apply` from the pipeline, with approval.
- Split the Terraform into modules (network, database, apps, front door).
- Dependabot for Python packages, base images and GitHub Actions.
- Email reminders for follow-ups and interviews.
- Staging environment in front of production.
