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
    O = hist["offers"]
    baseline = _is_baseline(hist)
    for o in offers:
        key = o["name"]
        h = O.get(key)
        v = o.get("base_value", o.get("value")) or 0  # without portal bonuses (cards.rank_offers)
        o["value_up"] = o["new_offer"] = False
        o["prev_best"] = None
        if h is None:
            O[key] = {"first": NOW.isoformat(), "values": [[NOW.isoformat(), v]], "offer": o.get("offer", "")}
            o["new_offer"] = not baseline
            continue
        series = h["values"]
        prev_best = max((x for _, x in series), default=0)
        if v and prev_best and v >= prev_best * 1.10 and v - prev_best >= 50:
            o["value_up"] = True
            o["prev_best"] = prev_best
        if not series or series[-1][1] != v:
            series.append([NOW.isoformat(), v])
        h["values"] = series[-60:]
        h["offer"] = o.get("offer", "")
        h["last"] = NOW.isoformat()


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


FRESH_DAYS = 1.5  # a post first seen now but published earlier (a newly added feed) isn't "new since the last check"


def apply_news(hist: dict, items: list[Item]) -> None:
    N = hist["news"]
    baseline = _is_baseline(hist)
    prev = hist["runs"][-1] if hist["runs"] else ""
    for it in items:
        k = f"sd:{it.thread_id}" if it.thread_id else normalize_link(it.link)[:200]
        h = N.get(k)
        fresh = not it.published or it.age_days <= FRESH_DAYS
        if h is None:
            N[k] = {"first": NOW.isoformat(), "last": NOW.isoformat()}
            it.is_new = not baseline and fresh
        else:
            it.is_new = fresh and len(hist["runs"]) >= 2 and h["first"] >= prev and h["first"] != hist["runs"][0]
            h["last"] = NOW.isoformat()


def apply_bank(hist: dict, bonuses: list[dict]) -> None:
    """New bank bonus (first seen after the baseline run) and amount up (above the best amount seen before)."""
    B = hist.setdefault("bank", {})
    baseline = _is_baseline(hist) or not B  # the first run that tracks bank bonuses is their baseline
    seen: dict[str, int] = {}
    for b in bonuses:
        # one Doctor of Credit post can cover several entries (a bank listed twice, sister offers): the 2nd gets "#2"
        base = normalize_link(b["link"])[:200] if b.get("link") else b["name"]
        seen[base] = seen.get(base, 0) + 1
        key = base if seen[base] == 1 else f"{base}#{seen[base]}"
        h = B.get(key)
        amt = b.get("amount") or 0
        b["is_new"] = b["amount_up"] = False
        b["prev_amount"] = None
        if h is None:
            B[key] = {"first": NOW.isoformat(), "last": NOW.isoformat(), "amounts": [amt]}
            b["is_new"] = not baseline
            continue
        prev = max(h["amounts"] or [0])
        if amt and prev and amt > prev:
            b["amount_up"], b["prev_amount"] = True, prev
        if h["amounts"][-1:] != [amt]:
            h["amounts"] = (h["amounts"] + [amt])[-30:]
        h["last"] = NOW.isoformat()
        # NEW for this run and the next, like news; never for bonuses already there on the baseline run
        b["is_new"] = bool(hist["runs"]) and h["first"] >= hist["runs"][-1] and h["first"] != hist["runs"][0]


def save(hist: dict, path: Path) -> None:
    cutoff = NOW - timedelta(days=KEEP_DAYS)
    hist["news"] = {k: v for k, v in hist["news"].items() if datetime.fromisoformat(v["last"]) >= cutoff}
    hist["bank"] = {k: v for k, v in hist.get("bank", {}).items() if datetime.fromisoformat(v["last"]) >= cutoff}
    hist["runs"] = (hist["runs"] + [NOW.isoformat()])[-300:]
    path.write_text(json.dumps(hist, separators=(",", ":")), encoding="utf-8")
