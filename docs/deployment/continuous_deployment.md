# GitHub Actions CI/CD for Modal

The existing `.github/workflows/ci.yml` now defines both continuous
integration and an opt-in production deployment job. CD is deliberately
disabled until the repository owner configures credentials and enables it.

## Release flow

```text
Push to main -> tests + dataset validation + coverage + container checks
                         |
                         v (success only, CD enabled)
               deploy the exact tested commit to Modal
                         |
                         v
               bounded read-only hosted smoke checks
```

CI runs on pushes, pull requests and manual dispatch. Deployment runs only
on a successful `main` push or manual dispatch on `main`, and only when
`ENABLE_MODAL_DEPLOY` is `true`. A failed CI job or disabled variable skips
deployment. Pull requests cannot deploy. Main-branch runs and production
deployments are serialized rather than cancelling an in-progress deployment.

## Activate the deployment job

1. In the existing Modal workspace, create a dedicated deployment token
   authorized for `medrag-portfolio` in the `main` environment. Prefer
   the least privilege available. Do not expose the token in chat, source,
   notebook outputs, terminal screenshots or the README.
2. In the GitHub repository's **Settings > Secrets and variables > Actions**,
   create the two repository secrets `MODAL_TOKEN_ID` and
   `MODAL_TOKEN_SECRET` from that token. The existing Modal secret
   `medrag-demo` continues to hold database, SMTP and OpenAI settings;
   do not copy them into GitHub secrets for this job.
3. Under **Variables**, create `ENABLE_MODAL_DEPLOY` with value `true`
   only when you are ready to allow automatic production redeployment.
   Set it to `false` (or remove it) to return to CI-only operation.
4. Push the reviewed commit to `main`. GitHub Actions runs CI first and,
   if all checks succeed, the **Deploy verified revision to Modal** job.
   You may also run the workflow manually on `main` after checking the
   current deployment budget. Review the production environment settings
   in GitHub if you want to require approval before releasing.

The deployment job checks out the exact tested SHA, installs the pinned
Modal CLI, and deploys `deploy/modal_app.py` in Modal's `main` environment,
tagging the deployment with the commit's short SHA. It reuses the existing
app name, model cache and external cloud databases. It does not provision,
reset, re-index or delete databases, or run the paid quality evaluation.

## Post-deployment health gates

The job runs `deploy/http_smoke.py` against the existing public HTTPS
origin and retries for a bounded period while models and databases become
ready. The checks cover dependency health, required authentication,
denial of anonymous session access, proxied API docs/schema, the frontend
and frontend health. They issue no model requests, register no accounts
and send no email. A failed health gate fails the deployment job, but does
not automatically roll back production code. Semantic answer quality and
clinical accuracy are outside these smoke checks.

## Operational safeguards

- Deployments and cold-start smoke checks can consume Modal compute
  credit. Review the available budget before enabling the switch.
- Keep production token secrets separate from application credentials.
  Revoke and replace the deployment token if it is compromised.
- The deployment tag identifies the release; if verification fails,
  disable the variable, inspect Modal logs, and deliberately return to
  a known-good Modal deployment or redeploy its reviewed commit. Never
  automatically reset database state to perform a rollback.
- Existing accounts and chats stay in their current PostgreSQL database.
  Schema changes should maintain compatibility and be reviewed separately.

## Verification status

20 December 2026: workflow configuration added and locally checked. The
GitHub secret/variable setup, first remote CI/CD run and automated hosted
health verification still need to be completed. The manually deployed
release was already smoke tested separately.
