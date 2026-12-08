# khut-saree-watcher

Emails me when a saree on [khut.shop](https://khut.shop/subcategory/20) goes from **Sold Out** to **available**.

A GitHub Actions workflow starts every 5 minutes (GitHub's minimum) and checks once a minute during each run. It reads every page of the saree section and sends one email to the addresses in `EMAIL_TO` when a saree in `watchlist.txt` comes back in stock.

## Files

- `watch.py`: checks the shop and sends the email
- `watchlist.txt`: sarees to watch, one per line (the name from the end of the product link, e.g. `chitrango`; not case-sensitive)
- `state.json`: last known status of each saree (updated automatically)
- `.github/workflows/watch.yml`: runs the check roughly once a minute

## Setup

Add these repository secrets in **Settings → Secrets and variables → Actions**:

| Name | Value |
|---|---|
| `SMTP_USER` | Gmail address that sends the alerts |
| `SMTP_PASS` | Gmail app password |
| `EMAIL_TO` | recipients, comma-separated |

To test it, go to **Actions → khut.shop restock watcher → Run workflow** and tick **Send a test alert**.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install beautifulsoup4
python watch.py
```

## Changing the watchlist

Run `git pull` first (the workflow commits `state.json`), edit `watchlist.txt`, then commit and push.
