"""
Watch khut.shop saree listings and alert when a chosen product goes
from "Sold Out" to available.

- Reads product slugs from watchlist.txt (the part after /product-details/).
- Scans https://khut.shop/subcategory/20?page=1,2,3... until a page has no products.
- Remembers the last status of each product in state.json.
- On a Sold Out -> available change, sends one email to every address in EMAIL_TO.

Env vars:
  SMTP_USER   Gmail address that sends the alert
  SMTP_PASS   Gmail app password
  EMAIL_TO    recipients, comma-separated, e.g. "a@gmail.com,b@gmail.com"
  SMTP_HOST (default smtp.gmail.com), SMTP_PORT (default 465)
  CATEGORY_URL (default https://khut.shop/subcategory/20)
"""
import json
import os
import re
import smtplib
import sys
import time
import urllib.request
from email.message import EmailMessage
from pathlib import Path

from bs4 import BeautifulSoup

HERE = Path(__file__).parent
WATCHLIST = HERE / "watchlist.txt"
STATE = HERE / "state.json"
CATEGORY_URL = os.environ.get("CATEGORY_URL", "https://khut.shop/subcategory/20")
BASE = "https://khut.shop/product-details/"
SLUG_RE = re.compile(r"/product-details/([^/?#\"']+)")
MAX_PAGES = 30
BUTTON_WORDS = {"view", "add to cart", "select option", "buy now", "details"}
MIN_PRODUCTS = 20      # fewer than this means the listing didn't load properly
FAIL_ALERT_AFTER = 10  # email after this many failed checks in a row


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (stock watcher)"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", errors="replace")


def parse_cards(html: str) -> dict:
    """Return {slug: {"name": str, "sold_out": bool}} for every product card on a page."""
    soup = BeautifulSoup(html, "html.parser")
    out = {}
    for a in soup.find_all("a", href=SLUG_RE):
        slug = SLUG_RE.search(a["href"]).group(1)
        # Walk up to the largest ancestor that still only contains links to this one product:
        # that's the product card.
        card = a
        while card.parent is not None:
            slugs = {SLUG_RE.search(x["href"]).group(1) for x in card.parent.find_all("a", href=SLUG_RE)}
            if slugs != {slug}:
                break
            card = card.parent
        text = card.get_text(" ", strip=True)
        sold_out = "sold out" in text.lower() or "out of stock" in text.lower()
        name = a.get_text(" ", strip=True)
        if name.lower() in BUTTON_WORDS:
            name = ""
        prev = out.get(slug)
        if prev is None:
            out[slug] = {"name": name or slug, "sold_out": sold_out}
        else:
            # Same product linked more than once (image, title, button): sold out if any says so.
            prev["sold_out"] = prev["sold_out"] or sold_out
            if name and prev["name"] == slug:
                prev["name"] = name
    return out


def scan_all() -> dict:
    seen = {}
    for page in range(1, MAX_PAGES + 1):
        cards = parse_cards(fetch(f"{CATEGORY_URL}?page={page}"))
        new = {k: v for k, v in cards.items() if k not in seen}
        if not new:
            break
        seen.update(new)
        time.sleep(1)  # be polite to the shop's server
    return seen


def notify(subject: str, body: str) -> None:
    user, pw = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASS")
    # EMAIL_TO holds one or more addresses separated by commas.
    to = [x.strip() for x in os.environ.get("EMAIL_TO", "").split(",") if x.strip()]
    print(subject, "\n", body)
    if not (user and pw and to):
        print("SMTP_USER / SMTP_PASS / EMAIL_TO not set; no email sent.")
        return
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, user, ", ".join(to)
    msg.set_content(body)
    host = os.environ.get("SMTP_HOST", "smtp.gmail.com")
    port = int(os.environ.get("SMTP_PORT", "465"))
    with smtplib.SMTP_SSL(host, port) as s:
        s.login(user, pw)
        s.send_message(msg, to_addrs=to)
    print(f"Emailed {', '.join(to)}")


def main() -> int:
    wanted = [
        SLUG_RE.search(l).group(1) if "/product-details/" in l else l.strip()
        for l in WATCHLIST.read_text().splitlines()
        if l.strip() and not l.strip().startswith("#")
    ]
    if not wanted:
        print("watchlist.txt is empty")
        return 0

    if "--test-alert" in sys.argv:
        notify("khut.shop watcher test", "If you got this, alerts are working.")

    state = json.loads(STATE.read_text()) if STATE.exists() else {}

    # Health check: if the shop can't be read (blocked, down, page changed),
    # count failed checks and email once when it has failed FAIL_ALERT_AFTER times in a row.
    try:
        cards = scan_all()
        problem = None if len(cards) >= MIN_PRODUCTS else f"only found {len(cards)} products"
    except Exception as e:
        cards, problem = {}, f"{type(e).__name__}: {e}"

    failures = state.get("_failures", 0)
    if problem:
        failures += 1
        state["_failures"] = failures
        print(f"Could not read the shop ({problem}). Failed checks in a row: {failures}")
        if failures == FAIL_ALERT_AFTER:
            notify(
                "khut.shop watcher can't read the shop",
                f"The last {failures} checks failed. Latest error: {problem}\n\n"
                "Restock alerts won't arrive until this is fixed. If it says 403 or 429, "
                "the shop may be blocking GitHub; try checking less often.\n"
                "You'll get another email when it's working again.",
            )
        STATE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
        return 1
    if failures >= FAIL_ALERT_AFTER:
        notify("khut.shop watcher is working again", f"Reading the shop again after {failures} failed checks.")
    state["_failures"] = 0
    print(f"Scanned {len(cards)} products")

    # Match watchlist entries ignoring case and treating spaces as hyphens,
    # so "Chitrango" or "Rajkonna kalo" match chitrango / rajkonna-kalo.
    def norm(s: str) -> str:
        return re.sub(r"\s+", "-", s.strip().lower())

    cards = {norm(k): dict(v, slug=k) for k, v in cards.items()}
    wanted = list(dict.fromkeys(norm(w) for w in wanted))

    restocked = []
    for slug in wanted:
        card = cards.get(slug)
        if card is None:
            status = "missing"  # not listed in this category right now
        else:
            status = "sold_out" if card["sold_out"] else "available"
        before = state.get(slug)
        print(f"{slug}: {before} -> {status}")
        if status == "available" and before in ("sold_out", "missing"):
            restocked.append((card["name"], card["slug"]))
        state[slug] = status

    if restocked:
        lines = [f"{name}: {BASE}{slug}" for name, slug in restocked]
        notify(
            f"Back in stock on khut.shop: {', '.join(n for n, _ in restocked)}",
            "Now available:\n" + "\n".join(lines),
        )

    STATE.write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())