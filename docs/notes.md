# Build notes

My notes from building the project, step by step: what I did, what went wrong and how I fixed it. To run the project yourself, see the [README](../README.md).

## 1. Running it locally

I started with Docker Compose: Unleash, PostgreSQL and a small sample Flask app.

- Unleash uses a pinned version, `unleash-server:7`, and runs as the `node` user instead of root.
- Unleash has a health check on `/health`.

![Unleash health check](images/01-unleash-health.png)
![Containers running](images/03-containers-running.png)

## 2. Connecting Flask to Unleash

I added a flag, `show-task-priority`, that decides if tasks get a priority.

![The flag in Unleash](images/02-feature-flag.png)

The priority never showed up and there were no errors. I checked the network, the API token and the Unleash library one by one, and they all worked. The problem was in my code: I had forgotten to call `unleash.initialize_client()`, so the client never started.

![Flag on](images/05-flag-on.png)
![Flag off](images/06-flag-off.png)

I also moved from Flask's development server to Gunicorn, since the dev server isn't meant for production.

![Flask dev server warning](images/04-flask-logs-before.png)

## 3. Budget alert

A budget on the subscription with an alert at 50 %. I made it in the portal, not in Terraform, so `terraform destroy` can't remove it.

## 4. Terraform bootstrap

- I split Terraform into `bootstrap/` (things that should never be deleted) and `infra/` (the project).
- The Terraform state is stored in an Azure storage account with versioning turned on.
- The backend block can't use variables or references, so the names are written out.

## 5. Network

A virtual network with two subnets: `snet-apps` for Container Apps and `snet-db` for PostgreSQL.

## 6. Database and Key Vault

- PostgreSQL Flexible Server in the private subnet, with no public access, and a private DNS zone so the apps can find it by name.
- Terraform generates the database password and stores it in Key Vault.

Problems:
- `terraform validate` warned that `enable_rbac_authorization` is deprecated. I changed it to `rbac_authorization_enabled`.
- Sweden Central had no capacity for the database size I picked, so I moved to North Europe.
- Resources vanished right after being created, because Azure was still deleting an old resource group with the same name. I gave everything new names, cleaned up the state with `terraform state rm` and built again.

To save money I stop the database with `az postgres flexible-server stop`. Azure starts it again after 7 days.

## 7. Container registry

I created the registry with Terraform, with the admin user turned off, and pushed the first images. Since Azure runs on amd64, I built them with `--platform linux/amd64`.

## 8. Unleash on Container Apps

- The app pulls its image and reads its secrets with a managed identity that only has the roles it needs.
- The connection to the database uses SSL, which Azure requires.

![Unleash health in Azure](images/07.health-good.png)

I tried to set the Unleash admin password from Key Vault, but it had no effect and Unleash kept its default password. I changed it by hand in the Unleash UI and later removed the setting.

## 9. Flask on Container Apps

The Flask app reads the Unleash address and token from Terraform and Key Vault. The flag works in Azure just like it did locally.

![Priority with the flag on](images/08.priority-on.png)
![No priority with the flag off](images/09.priority-off.png)

## 10. Domain and HTTPS

- I bought `omertiftikci.com` and pointed its name servers to Azure DNS.
- The DNS zone lives in bootstrap, so the name servers never change.
- Front Door serves `tm.omertiftikci.com` with a managed certificate. It took a while before the certificate worked, so I waited instead of skipping the check with `curl -k`.

## 11. CI/CD

The pipeline tests, builds, scans with Trivy, pushes to the registry and deploys. GitHub logs in to Azure with OIDC, and images are tagged with the commit SHA.

Problems:
- The OIDC login failed because GitHub includes ID numbers in the subject. I updated the subject to match.
- When the Unleash build failed, GitHub cancelled the Flask build too. I fixed it with `fail-fast: false`.
- Trivy found three critical vulnerabilities in Unleash's own packages, and there was no fixed version. I added them to `unleash/.trivyignore` with a reason and an expiry date.
- "Re-run jobs" uses the workflow file from the old commit, so I have to push again after changing the workflow.

![First pipeline](images/12-cicd-pipeline.png)

## 12. Monitoring

An availability test checks the site every 15 minutes from three locations and sends an email if it fails. At first no emails came, because I hadn't confirmed the email address in Azure.

![Availability test](images/13-availability-test.png)
![Test alert](images/14-alert-email.png)

## 13. Cleanup

`terraform destroy` only removed one resource, because the rest were `data` blocks that only read existing resources. I deleted the resource group with `az group delete`. Anything Terraform should manage has to be a `resource`.

## 14. Spåret

I replaced the sample app with my own job application tracker.

- It has its own database, `jobtracker`, on the same PostgreSQL server as Unleash.
- New database migrations run before the app starts.
- A demo mode gives every visitor their own sample data.
- A status page shows the database, Unleash, the running version and the flags.
- Four flags, including `maintenance-mode` as a kill switch.

I pushed the new app before running `terraform apply`, so the new version crashed and the old one kept running. The pipeline was green anyway. Lesson: infrastructure first, then code.

![Flags on the status page](images/15-flags-live.png)

## 15. My own app password

- Terraform creates the app password, but I wanted to choose my own.
- `ignore_changes = [value]` stops Terraform from overwriting it.
- After changing it in Key Vault I had to start a new revision, because Container Apps caches secrets.

## 16. Checking the live site

I added a last job to the pipeline that waits until the live site reports the new commit. That would have caught the problem in step 14.

![Pipeline with the live site check](images/16-pipeline-smoke-test.png)

## 17. Final cleanup

- Split the Terraform in `infra/` into one file per area.
- Translated all comments to English.
- Removed settings that weren't used.
- Rewrote the README so it's easy to run the project locally.

## 18. Terraform modules and pipelines

- I turned the files in `infra/` into modules: network, database, keyvault, registry, identity, container_apps, frontdoor and monitoring. `main.tf` now only connects them.
- `moved` blocks tell Terraform that the resources only moved into modules, so nothing in Azure was rebuilt.
- Three new pipelines: Terraform plan (format, validate, tflint, Checkov and plan), apply and destroy. Apply and destroy are started by hand, and destroy asks you to type "destroy".
- The pipeline's permissions moved from infra to bootstrap. Otherwise the destroy pipeline would delete its own rights halfway through and fail.
- Before, Terraform gave Key Vault access to whoever ran it. When the pipeline runs Terraform, that would have replaced my access, so it now keeps the first one with `ignore_changes`.
- On a fresh setup the registry is empty, but the apps need an image to start. The apply pipeline creates the registry first and pushes a first version of both images if they are missing.

![Terraform plan pipeline](images/pipeline-terraform-plan.png)

## 19. Destroy and rebuild

To test the pipelines I deleted everything with the destroy pipeline and built it again with apply and CI/CD.

- Destroy took about 30 minutes, mostly Front Door and the database.
- The first apply failed: `Please make sure that the originGroup is created successfully and at least one enabled origin is created`. The origin existed, but Azure wasn't done with it yet when Terraform created the route. Running apply again fixed it, since the state already had everything else.
- The Key Vault was new, so I had to give myself the Key Vault Secrets Officer role again to read the app password.
- Unleash got a new, empty database. I had to change the admin password and create the four flags again by hand. Next time I want that automated.
- After the rebuild the `moved` blocks weren't needed anymore, so I removed `moved.tf`.

![Terraform apply pipeline](images/pipeline-terraform-apply.png)
![Terraform destroy pipeline](images/pipeline-terraform-destroy.png)
