# C-Zero-Sdn-Bhd/.github

Shared files for every repo in this organization. This repo is public on purpose: GitHub only
applies an organization's default templates from a public `.github` repo. Nothing secret goes here:
no passwords, keys, server names or IP addresses.

## What is here

| File | Used by |
|---|---|
| `pull_request_template.md` | every new pull request, in every repo |
| `ISSUE_TEMPLATE/` (Bug, Task) | every new issue, in every repo |
| `CONTRIBUTING.md` | linked from every repo: how we work |
| `.github/workflows/shared-ci.yml` | each repo's `ci.yml` |
| `.github/workflows/shared-deploy.yml` | each repo's `deploy-staging.yml`, and `shared-release.yml` |
| `.github/workflows/shared-release.yml` | each repo's `release.yml` |
| `.github/workflows/shared-monthly-report.yml` | each repo's `monthly-report.yml` |

A repo that has its own copy of a template file uses its own copy instead of the one here.

## Changing something

Every repo uses these files from `main` on its next run. So a change here reaches all repos at once:
open a pull request, and test it on one repo (Actions tab, "Run workflow") before merging.

New repos start from [repo-template](https://github.com/C-Zero-Sdn-Bhd/repo-template).
