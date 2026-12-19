#!/usr/bin/env python3
"""
Card Scout: the best credit card sign-up offers, card-linked shopping offers, card/points
news, cash-back portal rates, transfer bonuses and bank bonuses, ranked and published as a static site.

Pipeline
  1. Gather   (in parallel)
              - Frequent Miler "Best Credit Card Offers" table (first-year value estimates)
              - Doctor of Credit "Best Current Sign Up Bonuses" list (spend, fee, elevated)
              - Rakuten's extra cash for getting some cards through its site
              - Rakuten and BeFrugal cash-back rates for ~120 clothing / department stores
              - Frequent Miler transfer bonuses (current + every past one, for context)
              - Doctor of Credit "Best Bank Account Bonuses"
              - card news RSS (Doctor of Credit, TPG, OMAAT, Frequent Miler, ...) + Slickdeals searches
              - optional Reddit (needs API keys)
  2. Rank     offers by first-year value model (cards.py); news by explainable score (news.py)
  3. Remember compare with the previous run (history.py): value-up / new offers, elevated rates, NEW news,
              new bank bonuses; also caches the portals' store pages
  4. Publish  site/index.html, cards.json, one CSV per tab, feed.xml, history.json

Usage:
    python card_scout.py            # full run
    python card_scout.py --open     # open the page when done
"""
from __future__ import annotations

import argparse
import concurrent.futures as cf
import csv
import json
import os
import sys
import time
import webbrowser
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote_plus

import requests

import bonuses
import cards
import changes
import config as C
import history
import news
from feeds import clean_text, fetch, is_feed, parse_feed
from models import NOW, Item

HERE = Path(__file__).resolve().parent
SITE = HERE / "site"
TEMPLATE = HERE / "template.html"
DEAL_SCOUT_URL = "https://pjmerica.github.io/deal-scout/"
SITE_URL = "https://pjmerica.github.io/card-scout/"
LIVE_DATA_URL = SITE_URL + "cards.json"


def reddit_items() -> list[Item]:
    cid, secret = os.environ.get("REDDIT_CLIENT_ID"), os.environ.get("REDDIT_CLIENT_SECRET")
    if not (cid and secret):
        return []
    ua = "card-scout/1.0 (personal card-offer tracker)"
    try:
        tok = requests.post("https://www.reddit.com/api/v1/access_token", auth=(cid, secret),
                            data={"grant_type": "client_credentials"}, headers={"User-Agent": ua},
                            timeout=20).json()["access_token"]
    except Exception as ex:  # noqa: BLE001
        print(f"  ! reddit auth failed: {ex}")
        return []
    out = []
    for sub, boost in C.REDDIT_SUBS:
        try:
            r = requests.get(f"https://oauth.reddit.com/r/{sub}/hot", params={"limit": 75, "raw_json": 1},
                             headers={"Authorization": f"bearer {tok}", "User-Agent": ua}, timeout=20)
            posts = r.json()["data"]["children"]
        except Exception:  # noqa: BLE001
            continue
        for p in posts:
            d = p["data"]
            if d.get("stickied"):
                continue
            pub = datetime.fromtimestamp(d["created_utc"], timezone.utc)
            out.append(Item(title=clean_text(d["title"], 300), link="https://www.reddit.com" + d["permalink"],
                            source=f"r/{sub}", boost=boost, summary=clean_text(d.get("selftext", ""), 300),
                            votes=d.get("score"), comments=d.get("num_comments"), published=pub.isoformat(),
                            age_days=(NOW - pub).total_seconds() / 86400))
        time.sleep(1)
    return out



def sd_url(q: str) -> str:
    """Slickdeals search URL; multi-word queries are quoted for a phrase match ("free people" otherwise
    matched any post with both words)."""
    return C.SLICKDEALS_SEARCH_URL.format(q=quote_plus(f'"{q}"' if " " in q else q))


def gather_news() -> tuple[list[Item], list[dict]]:
    jobs = [(f["url"], f["name"], f.get("boost", 0)) for f in C.FEEDS]
    jobs += [(sd_url(q), f"Slickdeals: {q}", 0) for q in C.SLICKDEALS_QUERIES]
    items, status = [], []

    def run(job):
        url, name, boost = job
        raw = fetch(url)
        if raw is None or not is_feed(raw):  # an empty search result is still a feed; a maintenance page isn't
            return name, url, None
        try:
            return name, url, parse_feed(raw, name, "card", boost)
        except Exception as ex:  # noqa: BLE001
            print(f"  ! parse error {name}: {ex}")
            return name, url, None

    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        for name, url, res in ex.map(run, jobs):
            status.append({"name": name, "url": url, "kind": "news", "ok": res is not None, "count": len(res or [])})
            if res:
                items.extend(res)
    r = reddit_items()
    items.extend(r)
    status.append({"name": "Reddit" if r else "Reddit (needs API keys)",
                   "url": "https://www.reddit.com/prefs/apps", "kind": "news", "ok": bool(r), "count": len(r)})
    print(f"  news: {len(items)} posts from {sum(s['ok'] for s in status)}/{len(status)} feeds")
    return items, status


def gather_offers(hist: dict) -> tuple[list[dict], list[dict]]:
    extra, pages = cards.rakuten_card_bonuses()
    history.apply_rates(hist, "cardbonus", extra)
    offers, st = cards.best_card_offers(extra)
    on = sum(1 for o in offers if o.get("portal"))
    print(f"  offers: {st['fm']} Frequent Miler ({st['terms']} with terms), {st['doc']} Doctor of Credit -> {len(offers)} ranked"
          f" ({len(st['ended'])} ended: {', '.join(st['ended']) or 'none'})")
    print(f"  rakuten card bonuses: {len(extra)} ({on} matched to an offer)")
    return offers, [
        {"name": "Frequent Miler: Best Card Offers", "url": cards.FM_URL, "kind": "offers", "ok": st["fm"] > 0, "count": st["fm"]},
        {"name": "Frequent Miler: Offer terms", "url": cards.FM_URL, "kind": "offers", "ok": st["terms"] > 0, "count": st["terms"]},
        {"name": "Doctor of Credit: Best Sign-up Bonuses", "url": cards.DOC_URL, "kind": "offers", "ok": st["doc"] > 0, "count": st["doc"]},
        # ok = the pages answered; Rakuten paying on no card at all can be real. `matched` is what the page shows
        {"name": "Rakuten card bonuses", "url": "https://www.rakuten.com/", "kind": "offers", "ok": pages > 0,
         "count": len(extra), "matched": on},
    ]


def recent_portal_rates() -> dict[str, tuple[str, list[dict]]]:
    """Portal -> (when read, rates) from the live site, for portals read less than REUSE_PORTAL_MIN minutes ago.
    CI sets that for builds started by a push: a page change shouldn't re-read 250 store pages that were just read.
    The time is when the portal was really read, so a string of pushes can't keep old rates alive."""
    minutes = float(os.environ.get("REUSE_PORTAL_MIN") or 0)
    raw = fetch(LIVE_DATA_URL, retries=1) if minutes else None
    try:
        data = json.loads(raw) if raw else {}
    except ValueError:
        data = {}
    out = {}
    for portal, read in (data.get("portals_read") or {}).items():
        rates = data.get(portal) or []
        if rates and (NOW - datetime.fromisoformat(read)).total_seconds() < minutes * 60:
            out[portal] = (read, rates)
    return out


def gather_portal(portal: str, cache: dict, recent: tuple[str, list[dict]] | None = None) -> tuple[list[dict], list[dict], str]:
    """(rates, source status, when the rates were read)"""
    read, rates = recent or (NOW.isoformat(), None)
    if rates is None:
        rates = cards.portal_rates(portal, cache=cache)
    label = cards.PORTALS[portal]["label"]
    print(f"  {portal}: {len(rates)} store rates" + (f" (reused, read {read[:16]} UTC)" if recent else ""))
    home = {"rakuten": "https://www.rakuten.com/stores/all", "befrugal": "https://www.befrugal.com/coupons/stores/"}[portal]
    return rates, [{"name": f"{label} cash-back rates", "url": home, "kind": "cash back", "ok": bool(rates),
                    "count": len(rates)}], read


def gather_transfers() -> tuple[list[dict], list[dict]]:
    rows, past = bonuses.transfer_bonuses()
    print(f"  transfer bonuses: {len(rows)} current ({past} past read for context)")
    # ok = the page parsed (the past table always has hundreds of rows); zero current bonuses can be real
    return rows, [{"name": "Frequent Miler: Transfer bonuses", "url": bonuses.FM_TRANSFER_URL, "kind": "transfer bonuses",
                   "ok": past >= 100, "count": len(rows), "past": past}]


def gather_bank() -> tuple[list[dict], list[dict]]:
    rows = bonuses.bank_bonuses()
    print(f"  bank bonuses: {len(rows)}")
    return rows, [{"name": "Doctor of Credit: Best Bank Bonuses", "url": bonuses.DOC_BANK_URL, "kind": "bank bonuses",
                   "ok": bool(rows), "count": len(rows)}]


def apply_offer_history_signals(offers: list[dict]) -> None:
    for o in offers:
        if o.get("value_up"):
            o["score"] = round(o["score"] + 10, 1)
            o["reasons"].insert(1, f"Value up from ${o['prev_best']:,} (best seen before)")
        if o.get("new_offer"):
            o["score"] = round(o["score"] + 4, 1)
            o["reasons"].insert(1, "New offer this week")
    offers.sort(key=lambda x: -x["score"])


def csv_cell(v):
    """Lists as "a; b". Scraped text that a spreadsheet would run as a formula gets a leading apostrophe."""
    if isinstance(v, (list, tuple)):
        v = "; ".join(str(x) for x in v)
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def write_csv(name: str, cols: list[str], rows: list[dict]) -> None:
    with open(SITE / name, "w", newline="", encoding="utf-8-sig") as f:  # -sig: Excel reads it as UTF-8
        w = csv.writer(f)
        w.writerow(cols)
        w.writerows([csv_cell(r.get(c)) for c in cols] for r in rows)


def page_json(data: dict) -> str:
    """JSON that is safe inside <script>: with no "<" left, a scraped title can't close the script or open a comment."""
    return json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")


def write_outputs(offers, rates, items, status, hist, extra=None) -> Path:
    SITE.mkdir(exist_ok=True)
    extra = extra or {}
    portals, transfers, bank = extra.get("portals", []), extra.get("transfers", []), extra.get("bank", [])
    data = {
        "generated": NOW.isoformat(),
        "counts": {
            "offers": len(offers), "personal": sum(1 for o in offers if not o["business"]),
            "business": sum(1 for o in offers if o["business"]), "news": len(items),
            "rakuten": len(rates), "elevated": sum(1 for r in rates if r.get("elevated")),
            "value_up": sum(1 for o in offers if o.get("value_up")), "new_news": sum(1 for i in items if i.is_new),
            "sources_ok": sum(1 for s in status if s["ok"]), "sources_total": len(status),
            "runs_tracked": len(hist.get("runs", [])),
            "befrugal": len(extra.get("befrugal", [])), "portal_stores": len(portals),
            "transfers": len(transfers), "bank": len(bank),
            "changes_week": sum(1 for e in extra.get("changes", []) if e["date"] >= (cards.today_us() - timedelta(days=7)).isoformat()),
            "bank_new": sum(1 for b in bank if b.get("is_new")),
        },
        "offers": offers,
        "rakuten": rates,  # Deal Scout reads this list (HANDOFF 4b): keep its fields
        "befrugal": extra.get("befrugal", []),
        "portals": portals,
        "portals_read": extra.get("portals_read", {}),
        "last_known": extra.get("last_known", {}),  # never in `portals`: Deal Scout would show old rates as current
        "changes": extra.get("changes", []),
        "transfers": transfers,
        "bank": bank,
        "news": [{k: v for k, v in asdict(i).items() if k not in ("boost", "feed_tags", "thread_id", "price",
                                                                   "staff_pick", "expires", "kind")}
                 for i in items[:400]],
        "sources": status,
        "playbook": [{"title": t, "body": b} for t, b in C.PLAYBOOK],
        "deal_scout_url": DEAL_SCOUT_URL,
    }
    (SITE / "cards.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    cols = ["score", "name", "issuer", "business", "offer", "value", "value_is_estimate", "spend", "months", "spend_full", "annual_fee",
            "fee_waived", "expires", "doc_pick", "elevated", "value_up", "new_offer", "targeted", "clothing_perk", "reasons", "link"]
    write_csv("offers.csv", cols, offers)
    write_csv("changes.csv", ["date", "kind", "what", "name", "was", "now", "detail", "link"], data["changes"])
    write_csv("bank.csv", ["rank", "name", "section", "amount", "dd_required", "dd", "pull", "funding", "states", "nationwide", "expires",
                           "is_new", "amount_up", "note", "link", "offer_link"], bank)
    write_csv("transfers.csv", ["from", "to", "pct", "up_to", "start", "end", "past_best", "past_best_end", "past_count", "record", "reasons", "link"],
              transfers)
    write_csv("cashback.csv", ["store", "best", "best_pct", "rakuten", "rakuten_usual", "rakuten_high", "befrugal", "befrugal_usual", "befrugal_high"],
              [{"store": p["store"], "best": p["best"], "best_pct": p["best_pct"]}
               | {f"{k}{suffix}": (p.get(k) or {}).get(field) for k in ("rakuten", "befrugal")
                  for suffix, field in (("", "rate"), ("_usual", "usual"), ("_high", "max_seen"))} for p in portals])
    (SITE / "feed.xml").write_text(changes.feed(data["changes"], SITE_URL), encoding="utf-8")
    page = TEMPLATE.read_text(encoding="utf-8").replace(
        "/*__DATA__*/null", page_json(data))
    out = SITE / "index.html"
    out.write_text(page, encoding="utf-8")
    (SITE / ".nojekyll").write_text("", encoding="utf-8")
    history.save(hist, SITE / "history.json")
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--open", action="store_true", help="open the page when done")
    args = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    t0 = time.time()
    hist = history.load(SITE / "history.json")
    print(f"History: {len(hist['offers'])} offers, {len(hist['rakuten'])} Rakuten stores, {len(hist['runs'])} runs")
    print("Gathering…")
    slugs, recent = hist["slugs"], recent_portal_rates()
    with cf.ThreadPoolExecutor(max_workers=6) as ex:
        fo, fn = ex.submit(gather_offers, hist), ex.submit(gather_news)
        fr = ex.submit(gather_portal, "rakuten", slugs.setdefault("rakuten", {}), recent.get("rakuten"))
        fb = ex.submit(gather_portal, "befrugal", slugs.setdefault("befrugal", {}), recent.get("befrugal"))
        ft, fk = ex.submit(gather_transfers), ex.submit(gather_bank)
        offers, st_o = fo.result()
        rates, st_r, read_r = fr.result()
        bf, st_b, read_b = fb.result()
        transfers, st_t = ft.result()
        bank, st_k = fk.result()
        raw, st_n = fn.result()
    status = st_o + st_r + st_b + st_t + st_k + st_n
    items = news.process(raw)
    history.apply_offers(hist, offers)
    apply_offer_history_signals(offers)
    history.apply_rakuten(hist, rates)
    history.apply_rates(hist, "befrugal", bf)
    history.apply_bank(hist, bank)
    history.apply_news(hist, items)
    old = {"rakuten": history.last_known(hist, "rakuten", rates, read_r), "befrugal": history.last_known(hist, "befrugal", bf, read_b)}
    portals = cards.compare_portals({"rakuten": rates, "befrugal": bf})
    changed = changes.build(hist, offers, bank, transfers)
    out = write_outputs(offers, rates, items, status, hist,
                        {"befrugal": bf, "portals": portals, "transfers": transfers, "bank": bank,
                         "portals_read": {"rakuten": read_r, "befrugal": read_b}, "changes": changed,
                         "last_known": {k: v for k, v in old.items() if v}})

    print(f"\nDone in {time.time() - t0:.0f}s: {len(offers)} offers, {len(rates)} Rakuten + {len(bf)} BeFrugal rates, "
          f"{len(transfers)} transfer bonuses, {len(bank)} bank bonuses, {len(items)} news posts")
    print("\nTop personal card offers:")
    for o in [o for o in offers if not o["business"]][:8]:
        print(f"  {o['score']:5.1f}  {o['name'][:50]:50} ${o['value'] or 0:>5,}  {' · '.join(o['reasons'][1:3])}")
    print("\nTop business card offers:")
    for o in [o for o in offers if o["business"]][:4]:
        print(f"  {o['score']:5.1f}  {o['name'][:50]:50} ${o['value'] or 0:>5,}")
    print(f"\nChanged in the last {changes.DAYS} days: {len(changed)}")
    for e in changed[:6]:
        print(f"  {e['date']}  {e['kind']:6} {e['name'][:50]:50} {e['was'] or '-'} -> {e['now'] or '-'}")
    print("\nBest cash back (any portal):")
    print("  " + ", ".join(f"{p['store']} {p['best_pct']:g}% ({p['best']})" for p in portals[:12] if p["best"]))
    print("\nTransfer bonuses:")
    for t in transfers:
        print(f"  {t['pct']}% {t['from']} -> {t['to']} (ends {t['end']}) {' · '.join(t['reasons'][:1])}")
    print(f"\nBank bonuses: {len(bank)} ({sum(1 for b in bank if b.get('is_new'))} new); top of Doctor of Credit's list:")
    for b in bank[:5]:
        print(f"  {b['name']}")
    print("\nTop card news:")
    for i in items[:8]:
        print(f"  {i.score:5.1f}  [{i.card_category}] {i.title[:90]}")
    print(f"\nPage: {out}")
    if args.open:
        webbrowser.open(out.as_uri())
    return 0


if __name__ == "__main__":
    sys.exit(main())
