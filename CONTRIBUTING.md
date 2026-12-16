# How we work

## Daily flow

1. **Pick an issue** from the task board, or create one (Bug or Task template).
2. **Make a branch from `staging`** named after the issue:
   ```bash
   git checkout staging && git pull
   git checkout -b feature/12-short-name     # new work
   git checkout -b fix/15-login-error        # bug fix
   ```
3. **Commit in small steps.** Message format: `type: what changed`
   - `feat: add done date to tickets`
   - `fix: recall fails on old browser tab`
   - `chore: update packages`, `docs: deploy steps`, `firmware: retry wifi on boot`
4. **Push and open a pull request into `staging`.** Fill in the template. Write `Closes #12` so the issue closes when merged.
5. **CI runs, the other person reviews.** When CI is green and it is approved, click **Squash and merge**. The branch is deleted by itself.
6. **The test site updates by itself.** Check it there.
7. **Go live:** open a pull request from `staging` into `main`, merge it, then push a version tag (`v1.2.0`). The live site updates to that tag. See the repo's runbook.

Nobody pushes straight to `main` or `staging`, and nobody force pushes, ever. GitHub does not block it on our plan, so this is a team rule. Staging and production only deploy commits that passed CI, so a bad push will not go live, but it skips review.

## Version numbers

`vMAJOR.MINOR.PATCH`, e.g. `v1.4.2`
- **PATCH** (`v1.4.3`): bug fixes only
- **MINOR** (`v1.5.0`): new features, nothing breaks
- **MAJOR** (`v2.0.0`): something old stops working (API change, big database change)

Firmware uses the same numbers with `fw-` in front: `fw-v0.15.0`.

## Risk lanes

| Risk | Examples | Review |
|---|---|---|
| Low | text, styling, small fix | quick look, merge same day |
| Medium | new feature, behaviour change | test on staging before release |
| High | database migration, login/auth, payments, firmware, deploy settings | write a rollback step in the PR, release when someone is around to watch |

## Database changes

- Put every schema change in a migration file inside the pull request.
- Run the migration on staging first, then production, **before** deploying the code that needs it.
- New required (NOT NULL) columns on tables with data need a default value.

## Secrets

- Never commit `.env` files, keys, or passwords. `.gitignore` blocks the usual ones, and CI scans every push.
- Settings the app needs go in `.env.example` with fake values.
- Real values live in the server's `.env` file and in GitHub **Settings → Secrets and variables → Actions**.
- If a secret is pushed by mistake, change the password or key straight away. Deleting the commit is not enough.

## Done means

- [ ] Pull request merged, CI green
- [ ] Checked on staging
- [ ] Issue closed
- [ ] README or runbook updated if setup, deploy or settings changed
