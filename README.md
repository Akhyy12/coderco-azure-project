# Spåret

A job application tracker running on Azure. Each application is a card on a board that moves from Saved to Applied, Interview, Offer or Rejected.

The app runs on Azure Container Apps, the infrastructure is built with Terraform, and GitHub Actions tests, scans and deploys every change to `main`.

**Live:** https://tm.omertiftikci.com (click "Try the demo", no account needed)

![Landing page](docs/images/app-landing.png)

| Board | Application |
| --- | --- |
| ![Board](docs/images/app-board.png) | ![Application](docs/images/app-application.png) |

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
docker compose up --build
```

- Spåret: http://localhost:3000 (password `admin`, or click "Try the demo")
- Unleash: http://localhost:4242 (`admin` / `unleash4all`)

Stop it with `docker compose down`. Add `-v` to also delete the database.

## CI/CD

![Pipeline](docs/images/16-pipeline-smoke-test.png)

On every push to `main` that changes the app:

1. Runs the tests against a real PostgreSQL.
2. Builds the Flask and Unleash images, tags them with the commit SHA, scans them with Trivy, pushes them to Azure Container Registry and deploys them to Container Apps.
3. Checks the live site until it reports the new commit. If that doesn't happen within five minutes, the pipeline fails.

GitHub logs in to Azure with OIDC, so there are no Azure credentials stored in GitHub.

## Infrastructure

The Terraform code is in two folders:

- `terraform/bootstrap` creates the things that should never be deleted: the storage for the Terraform state, the DNS zone and the identity GitHub Actions uses.
- `terraform/infra` creates everything else: the network, database, Key Vault, container registry, Container Apps, Front Door and monitoring. Each area has its own file.

An availability test checks the site every 15 minutes and sends an email alert if it goes down.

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
terraform/infra/      all other Azure resources
.github/workflows/    CI/CD pipeline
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

- Run `terraform plan` and `apply` from the pipeline, with manual approval
- Split the Terraform into modules
- Only rebuild the image that changed
- Add a staging environment
