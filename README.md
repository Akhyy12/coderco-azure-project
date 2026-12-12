# Spåret

A job application tracker running on Azure. Each application is a card on a board that moves from Saved to Applied, Interview, Offer or Rejected.

The app runs on Azure Container Apps, the infrastructure is built with Terraform, and GitHub Actions tests, scans and deploys every change to `main`.

**Live:** https://tm.omertiftikci.com (click "Try the demo", no account needed)

![The live app over HTTPS](docs/images/app-https.png)

| Board | Application |
| --- | --- |
| ![Board](docs/images/app-board.png) | ![Application](docs/images/app-application.png) |

## About the project

**What is it?** Spåret keeps track of a job search. You add the jobs you apply for, drag them between columns as they move forward, and keep interview dates, notes and a timeline of every step in one place. The overview page shows how many applications reached each stage and which ones need a follow-up. Visitors can try a demo with their own sample data.

**Why this app?** I'm looking for a job myself, so I built something I actually use. It is also a good DevOps project: it has a database, secrets, migrations, feature flags and a health check, which is much closer to a real service than a static page.

**Why Container Apps and not a VM or Vercel?** Vercel and Netlify are made for frontends and serverless functions. They can't run my own containers next to a private database in my own network. A VM could, but then I would have to patch the operating system, install Docker, set up HTTPS and handle restarts myself. Container Apps runs my containers without any servers to manage, and still gives me a private network, managed identities, health probes and a new revision for every deploy.

**How many users?** Right now it's me and the people who try the demo, so a handful of users a day. One replica of each app and the smallest database are enough. If it grew, I would raise `max_replicas`, move to a bigger database and run more than one replica so a restart doesn't take the site down.

## Architecture

![Architecture](docs/images/architecture.png)

1. The user goes to `tm.omertiftikci.com`. Azure DNS points the domain to Azure Front Door.
2. Front Door handles HTTPS with a managed certificate and forwards traffic to the Flask app on Container Apps.
3. Flask stores its data in PostgreSQL, which sits in a private subnet with no public access.
4. Flask asks Unleash which feature flags are turned on.

Passwords and tokens are stored in Key Vault. The apps read them, and pull their images from the container registry, with a managed identity, so no passwords are stored in the code.

## Run it locally

You need Git and Docker.

```bash
git clone https://github.com/Akhyy12/coderco-azure-project.git
cd coderco-azure-project
cp .env.example .env     # then fill in your own values
docker compose up --build
```

- Spåret: http://localhost:3000 (log in with your `APP_PASSWORD`, or click "Try the demo")
- Unleash: http://localhost:4242 (`admin` / `unleash4all`)

The first time, log in to Unleash and create the four flags listed under [Feature flags](#feature-flags) in the `default` project, and turn them on in `development` (leave `maintenance-mode` off).

Stop it with `docker compose down`. Add `-v` to also delete the database.

## Pipelines

There are four GitHub Actions workflows. All of them log in to Azure with OIDC, so no Azure credentials are stored in GitHub.

| Workflow | When it runs | What it does |
| --- | --- | --- |
| `ci-cd.yml` | Push to `main` that changes the app | Runs the tests, builds the images tagged with the commit SHA, scans them with Trivy, pushes them to the registry, deploys them and checks that the live site runs the new version |
| `terraform-plan.yml` | Pull request or push that changes `terraform/` | Checks formatting, validates, lints with tflint, scans with Checkov and shows the plan |
| `terraform-apply.yml` | Started by hand | Creates or updates the infrastructure |
| `terraform-destroy.yml` | Started by hand, you have to type `destroy` | Deletes the infrastructure, but not bootstrap |

**App pipeline**

![App pipeline](docs/images/16-pipeline-smoke-test.png)

**Terraform plan**

![Terraform plan pipeline](docs/images/pipeline-terraform-plan.png)

**Terraform apply**

![Terraform apply pipeline](docs/images/pipeline-terraform-apply.png)

**Terraform destroy**

![Terraform destroy pipeline](docs/images/pipeline-terraform-destroy.png)

## Infrastructure

The Terraform code is split into two folders:

- `terraform/bootstrap` creates what should never be deleted: the storage account for the Terraform state, the DNS zone and the identity GitHub Actions logs in with, together with its permissions. I run it once from my machine.
- `terraform/infra` creates everything else and is built from modules:

| Module | What it creates |
| --- | --- |
| `network` | Virtual network with one subnet for Container Apps and one for the database |
| `database` | PostgreSQL Flexible Server with no public access, and a private DNS zone |
| `keyvault` | Key Vault and the generated passwords and tokens |
| `registry` | Azure Container Registry |
| `identity` | The managed identity the apps run as, allowed only to pull images and read secrets |
| `container_apps` | The Container Apps environment, Unleash and Spåret |
| `frontdoor` | Front Door, the HTTPS certificate and the DNS records for the custom domain |
| `monitoring` | Log Analytics, Application Insights, an availability test and email alerts |

**Terraform state:** the state is stored remotely in an Azure Storage account. Azure Storage locks the state file while Terraform runs (a blob lease), so two runs can't change it at the same time.

## Feature flags

The app has four flags in Unleash. Turning one on or off takes effect within about 15 seconds, without a new deploy.

| Flag | What it does |
| --- | --- |
| `show-statistics` | Shows statistics on the overview page |
| `follow-up-reminder` | Marks applications that have waited too long for a reply |
| `csv-export` | Shows a button to download all applications as CSV |
| `maintenance-mode` | Makes the app read-only, as a kill switch |

## Project structure

```
app/                  Flask app, tests and Dockerfile
unleash/              Unleash Dockerfile and Trivy exceptions
terraform/bootstrap/  state storage, DNS zone, GitHub identity
terraform/infra/      all other Azure resources, as modules in modules/
.github/workflows/    app pipeline and Terraform pipelines
docs/                 build notes and screenshots
docker-compose.yml    runs everything locally
```

## What I learned

- **Infrastructure before code.** I once deployed the app before running `terraform apply`. The new version crashed and Container Apps kept the old one running, so the pipeline was green but the site was out of date. That is why the pipeline now checks the commit on the live site.
- **Container Apps caches Key Vault secrets.** After changing a password I had to start a new revision before the app used it.
- **`data` blocks are not managed by Terraform.** `terraform destroy` only removes `resource` blocks, so anything Terraform should delete has to be a resource.
- **Keep it simple.** The first version had more features than it needed. I removed them and ended up with a smaller app that works better.

The full build notes, with every problem I ran into, are in [docs/notes.md](docs/notes.md).

## Next steps

- Only rebuild the image that changed
- Add a staging environment and a manual approval before apply
- Give the pipeline identity narrower permissions than Contributor on the subscription
- Create the feature flags and the Unleash admin password automatically, so a rebuild needs no manual steps
