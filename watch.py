"""
Watch Khut.shop saree listings and alert when a chosen product goes from "Sold Out" to available.

- Reads product slugs from watchlist.txt (the part after /produdct-details/).
- Scans https://khut.shop/subcategory/20?page=1,2,3... until a page has no products.
- Remembers the last status of each product in state.json.
- On a sold out -> available change, sends one email to every address in EMAIL_TO

Env vars:
    SMTP_USER   Gmail address that sends the alert.
    SMPT_PASS   Gmail app password
    EMAIL_TO    recipients, comma-separated, e.g. "a@gmail.com, b@gmail.com"
    SMTP_HOST   (default smtp.gmail.com), SMPT_PORT (default 465)
    CATEGORY URL (default https:khut.shop/subcategory/20)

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
STATE = HERE /  "state.json"
CATEGORY_URL = os.environ.get("CATEGORY_URL", "https://khut.shop/subcategory/20")
BASE = "https://khut.shop/product-details/"
SLUG_RE = re.compile(r"/product-details/([^/?#\"']+)")
MAX_PAGES = 30
BUTTON_WORDS = {"view", "add to cart", "select option", "buy now", "details"}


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

    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    cards = scan_all()
    print(f"Scanned {len(cards)} products")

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
            restocked.append((card["name"], slug))
        state[slug] = status

    if "--test-alert" in sys.argv:
        notify("khut.shop watcher test", "If you got this, alerts are working.")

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