"""
Run-to-run memory. On GitHub Actions the previous history.json is downloaded from the
live Pages site (nothing is committed); locally it's read from site/history.json.

Tracks:
  offers   card name -> value series      => "Value up" (vs the highest value seen before) and "New offer"
  rakuten  store slug -> rate series      => "Elevated" (above the usual/median rate), highest seen
  befrugal store slug -> rate series      => the same, for BeFrugal
  cardbonus Rakuten card page -> amounts  => the same, for Rakuten's bonus on new cards
  news     link key -> first seen         => NEW badge (appeared since the previous run)
  bank     bonus link -> amount series    => "New" bank bonus and "Amount up"
  last_good portal -> rates of its last normal read => shown, dated, while a portal can't be read
  slugs    portal -> store name -> slug   => cache of resolved portal store pages (see cards.portal_rates)
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path

from feeds import fetch, normalize_link
from models import NOW, Item

DEFAULT_URL = "https://pjmerica.github.io/card-scout/history.json"
KEEP_DAYS = 45
# How long a badge stays. Until 2026-12-19 "Value up" and "Up from $X" lasted one build (about 4 hours), because the
# next build already counted the new amount as seen before.
BADGE_DAYS = 7       # Value up, New offer, New / Up bank bonus
NEWS_NEW_HOURS = 24  # NEW on a post


def _within(iso: str, **ago) -> bool:
    return bool(iso) and iso >= (NOW - timedelta(**ago)).isoformat()


def load(local: Path) -> dict:
    url = os.environ.get("HISTORY_URL", DEFAULT_URL)
    data = None
    if os.environ.get("GITHUB_ACTIONS") or not local.exists():
        raw = fetch(url, retries=1)
        if raw:
            try:
                data = json.loads(raw)
            except ValueError:
                data = None
    if data is None and local.exists():
        try:
            data = json.loads(local.read_text(encoding="utf-8"))
        except ValueError:
            data = None
    data = data or {}
    for k in ("offers", "rakuten", "befrugal", "news", "bank", "slugs"):
        data.setdefault(k, {})
    data.setdefault("runs", [])
    return data


def _is_baseline(hist: dict) -> bool:
    return not hist["runs"]


def apply_offers(hist: dict, offers: list[dict]) -> None:
    """New offer: first seen in the last BADGE_DAYS, after the baseline run. Value up: the current value started in the
    last BADGE_DAYS and beats everything seen before it by 10% and $50."""
    O = hist["offers"]
    baseline = _is_baseline(hist)
    since = hist.setdefault("baseline", hist["runs"][0] if hist["runs"] else NOW.isoformat())
    for o in offers:
        key = o["name"]
        v = o.get("base_value", o.get("value")) or 0  # without portal bonuses (cards.rank_offers)
        h = O.setdefault(key, {"first": NOW.isoformat(), "values": []})
        series = h["values"]
        if not series or series[-1][1] != v:
            series.append([NOW.isoformat(), v])
        h["values"] = series = series[-60:]
        if h.get("offer") and h["offer"] != o.get("offer", ""):
            h["offer_was"], h["offer_changed"] = h["offer"], NOW.isoformat()  # shown on the What changed tab
        h["offer"], h["last"] = o.get("offer", ""), NOW.isoformat()
        prev_best = max((x for _, x in series[:-1]), default=0)
        o["value_up"] = bool(prev_best and v >= prev_best * 1.10 and v - prev_best >= 50
                             and _within(series[-1][0], days=BADGE_DAYS))
        o["prev_best"] = prev_best if o["value_up"] else None
        o["new_offer"] = not baseline and h["first"] > since and _within(h["first"], days=BADGE_DAYS)


def apply_rakuten(hist: dict, rates: list[dict]) -> None:
    apply_rates(hist, "rakuten", rates)


def apply_rates(hist: dict, portal: str, rates: list[dict]) -> None:
    R = hist.setdefault(portal, {})
    for r in rates:
        h = R.setdefault(r["slug"], {"rates": []})
        series = h["rates"]
        if not series or series[-1][1] != r["pct"]:
            series.append([NOW.isoformat(), r["pct"]])
        h["rates"] = series[-60:]
        vals = sorted(v for _, v in series)
        r["usual"] = vals[len(vals) // 2] if vals else r["pct"]
        r["elevated"] = len(vals) > 1 and r["pct"] > r["usual"]
        r["max_seen"] = vals[-1] if vals else r["pct"]


LAST_KNOWN_DAYS = 7


def last_known(hist: dict, portal: str, rates: list[dict], read: str) -> dict | None:
    """Remembers a portal's rates after a normal read. When a read finds under half as many stores as that, the page
    layout changed or the portal is down: returns the remembered rates and when they were read (up to a week old)."""
    kept = hist.setdefault("last_good", {})
    good = kept.get(portal)
    if rates and (not good or len(rates) * 2 >= len(good["rates"])):
        kept[portal] = {"read": read, "rates": [{k: r.get(k) for k in ("query", "store", "rate", "pct", "url")} for r in rates]}
        return None
    return good if good and _within(good["read"], days=LAST_KNOWN_DAYS) else None


FRESH_DAYS = 1.5  # a post first seen now but published earlier (a newly added feed) isn't "new since the last check"


def apply_news(hist: dict, items: list[Item]) -> None:
    N = hist["news"]
    baseline = _is_baseline(hist)
    since = hist["runs"][0] if hist["runs"] else ""
    for it in items:
        k = f"sd:{it.thread_id}" if it.thread_id else normalize_link(it.link)[:200]
        h = N.setdefault(k, {"first": NOW.isoformat()})
        h["last"] = NOW.isoformat()
        fresh = not it.published or it.age_days <= FRESH_DAYS
        it.is_new = not baseline and fresh and h["first"] != since and _within(h["first"], hours=NEWS_NEW_HOURS)


def apply_bank(hist: dict, bonuses: list[dict]) -> None:
    """New bank bonus (first seen in the last BADGE_DAYS, after the first run that tracked bank bonuses) and amount up
    (raised above the best amount seen before, in the last BADGE_DAYS)."""
    B = hist.setdefault("bank", {})
    since = hist.setdefault("bank_baseline", min((h["first"] for h in B.values()), default=NOW.isoformat()))
    seen: dict[str, int] = {}
    for b in bonuses:
        # one Doctor of Credit post can cover several entries (a bank listed twice, sister offers): the 2nd gets "#2"
        base = normalize_link(b["link"])[:200] if b.get("link") else b["name"]
        seen[base] = seen.get(base, 0) + 1
        key = base if seen[base] == 1 else f"{base}#{seen[base]}"
        amt = b.get("amount") or 0
        h = B.setdefault(key, {"first": NOW.isoformat(), "amounts": [amt]})
        if h["amounts"][-1:] != [amt]:
            h["amounts"] = (h["amounts"] + [amt])[-30:]
            h["changed"] = NOW.isoformat()
        h["last"] = NOW.isoformat()
        prev = max(h["amounts"][:-1], default=0)
        b["amount_up"] = bool(amt and prev and amt > prev and _within(h.get("changed", ""), days=BADGE_DAYS))
        b["prev_amount"] = prev if b["amount_up"] else None
        b["first_seen"], b["changed"] = h["first"], h.get("changed")
        b["is_new"] = h["first"] > since and _within(h["first"], days=BADGE_DAYS)


def save(hist: dict, path: Path) -> None:
    cutoff = NOW - timedelta(days=KEEP_DAYS)
    hist["news"] = {k: v for k, v in hist["news"].items() if datetime.fromisoformat(v["last"]) >= cutoff}
    hist["bank"] = {k: v for k, v in hist.get("bank", {}).items() if datetime.fromisoformat(v["last"]) >= cutoff}
    hist["runs"] = (hist["runs"] + [NOW.isoformat()])[-300:]
    path.write_text(json.dumps(hist, separators=(",", ":")), encoding="utf-8")
