# The company standard

Every repo in this organisation follows the same rules, so anyone on the team can manage, debug and release
any of them without asking. Repos differ in language and purpose; these rules are the middle ground they all obey.

**Check it:** `python .github/scripts/check-repos.py` (from the folder that holds your repo clones). It tests every
repo against this page and lists anything that does not match. It only reads; it changes nothing.

## 1. Branches and releases

| Branch / tag | What it is | What happens |
|---|---|---|
| `staging` | the test version | every merge updates the test site |
| `main` | the live version | nothing by itself |
| `v1.2.3` tag on `main` | a release | the live site updates to exactly this tag |
| `fw-v1.2.3` tag | a firmware release | the `.bin` files are attached to a GitHub Release |

- Work happens on short branches from `staging`, merged by pull request. See [How we work](CONTRIBUTING.md).
- `main` never has changes that `staging` does not have.
- The live site always runs a tag, so "what is live?" always has a one-word answer.

## 2. Files every repo has

| File | Rule |
|---|---|
| `README.md` | starts with the **at-a-glance** table (company, what it is, stack, sites, where it runs, deploy, runbook) |
| `docs/runbook.md` | the same sections in the same order: Where it runs, Settings, Deploy and roll back, Logs and status, Database, Common problems |
| `.github/workflows/` | `ci.yml`, `deploy-staging.yml`, `release.yml`, `monthly-report.yml`, **exact copies** from `repo-template`. Change the shared files here, never a copy. Extra workflows only if listed in `scripts/repos.conf` |
| `.github/dependabot.yml`, `.github/CODEOWNERS`, `.gitattributes`, `.editorconfig` | from `repo-template` |
| settings files | never in git. Only `.env.example` with fake values. The real ones live on the server |

## 3. Deploying

Apps that run on company servers:

- `deploy/staging.env` and `deploy/production.env` hold where the app runs (server, folder, compose file) and public
  build values (like the API address). No secrets. A repo without a test site has only `production.env`.
- In the compose file, every service built from the repo has `build:` and the image
  `ghcr.io/c-zero-sdn-bhd/<repo>-<service>:staging` or `:production`. The two are never shared.
- They are deployed only by the shared [`scripts/deploy.sh`](scripts/deploy.sh): GitHub Actions runs it, and
  anyone can run the same script by hand when Actions is down. It builds a clean copy of the tag, checks the app is
  healthy, puts the previous version back by itself if not, and logs every deploy in `.deploys.log` on the server.
- Nobody edits files or copies code into containers on a server. A fix is a commit and a release.

Repos that do not run on company servers (firmware, sites on outside hosting, apps updated by hand on purpose) have
no `deploy/` folder, and their runbook says where they live and how they are updated.

## 4. Database changes

- Changes that apply themselves when the app starts are fine (EF Core migrations, SQL migration folders, GORM
  auto-migrate). Every new NOT NULL column needs a default, or the app will not start on a database that has rows.
- Anything else is a SQL file in the repo, run on the test database and then the live one **before** deploying the
  code that needs it. The runbook says the exact command.

## 5. Servers

Every company server runs the same set of tools, installed and checked by one kit (see the members' handbook):
nightly encrypted backups with a monthly restore test, security checks, image cleanup, and monitoring with alerts in
Discord. Nothing is set up per app: a new app on a server is backed up and watched by itself.

## 6. Allowed differences

Only these, and each is written down where the checker can see it:

| Difference | Written in |
|---|---|
| language and stack | the README at-a-glance table |
| no test site | `scripts/repos.conf` (`production` only) |
| not on company servers | `scripts/repos.conf` (`none`) and the runbook |
| extra workflow (e.g. a mobile app build) | `scripts/repos.conf` |
| server folder name | `deploy/*.env` |

## 7. Changing the standard

One pull request in this repo that changes this page, `repo-template` and `scripts/check-repos.py` together,
then run the checker. If a rule makes things harder to understand, it is the wrong rule.
