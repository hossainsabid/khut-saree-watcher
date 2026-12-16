# khut-saree-watcher

Emails me when there's a new drop in the [khut.shop saree section](https://khut.shop/subcategory/20):

- a **sold-out** saree comes back **in stock**
- a **brand-new** saree is listed

It checks every page of the saree section about once a minute and sends one email (with names and links) to the addresses in `EMAIL_TO`. It also emails if it can't read the shop for 10 checks in a row, and again when it's working again.

## How it runs

- [cron-job.org](https://cron-job.org) triggers the GitHub Actions workflow every minute through the GitHub API (using a fine-grained token with Actions read/write on this repo only).
- Each run does one check and saves the result to `state.json`.
- The workflow's own GitHub schedule (every 10 minutes) is a backup in case cron-job.org stops.

## Files

- `watch.py`: checks the shop and sends the emails
- `watchlist.txt`: `*` watches the whole saree section; or list specific sarees, one per line (the name from the end of the product link, e.g. `chitrango`; not case-sensitive)
- `state.json`: last known status of every saree (updated automatically, don't edit)
- `.github/workflows/watch.yml`: the workflow that runs the check

## Setup

Add these repository secrets in **Settings → Secrets and variables → Actions**:

| Name | Value |
|---|---|
| `SMTP_USER` | Gmail address that sends the alerts |
| `SMTP_PASS` | Gmail app password |
| `EMAIL_TO` | recipients, comma-separated |

To test the emails, go to **Actions → khut.shop restock watcher → Run workflow** and tick **Send a test alert**.

The first check after switching to `*` records every saree and sends no email; alerts start from the next check.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install beautifulsoup4
python watch.py
```

Delete the local `state.json` afterwards so it isn't committed.

## Making changes

The workflow commits `state.json` often, so always pull first:

```bash
git config pull.rebase true   # once
git pull
# edit, then commit and push
```

## Maintenance

- The cron-job.org token expires on **8 Dec 2027**. Make a new one and paste it into the job's `Authorization` header (`Bearer github_pat_...`). Update the `X-GitHub-Api-Version` header at the same time (2022-11-28 stops working on 10 Mar 2028).
- GitHub disables scheduled workflows in public repos after 60 days with no activity; re-enable it from the Actions tab if that happens.
