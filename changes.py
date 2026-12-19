"""
What changed lately, read from history.json (the memory every build already keeps): sign-up offers that got better,
worse, appeared or disappeared; Rakuten's card bonuses; bank bonuses; transfer bonuses that started.
"""
from __future__ import annotations

import hashlib
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta

import cards
from models import NOW

DAYS = 30
MIN_DOLLARS, MIN_SHARE = 25, 0.05  # smaller moves in a value estimate aren't news


def _event(when: str, kind: str, what: str, name: str, **kw) -> dict:
    day = cards.us_date(datetime.fromisoformat(when)).isoformat() if "T" in when else when  # 8 pm Eastern is tomorrow in UTC
    return {"date": day, "kind": kind, "what": what, "name": name, "was": None, "now": None, "detail": "", "link": ""} | kw


def _moves(series: list, since: str):
    """(when, before, after) for each change since `since`."""
    for (_, before), (when, after) in zip(series, series[1:]):
        if when >= since and before != after:
            yield when, before, after


def _last_per_day(events: list[dict]) -> list[dict]:
    """A value that bounces within a day (a page read half-way through an edit) is one change, or none."""
    out: dict[tuple, dict] = {}
    for e in events:
        k = (e["date"], e["what"], e["name"])
        if k in out and out[k]["kind"] == "new" and e["kind"] != "ended":
            out[k] |= {"now": e["now"], "detail": e["detail"] or out[k]["detail"]}  # it appeared today: still new
            continue
        if k in out and e["was"] is not None and out[k]["was"] is not None:
            e = e | {"was": out[k]["was"], "kind": "better" if (e["now"] or 0) > out[k]["was"] else "worse"}
        out[k] = e
    return [e for e in out.values() if e["was"] is None or e["was"] != e["now"]]


def build(hist: dict, offers: list[dict], bank: list[dict], transfers: list[dict], days: int = DAYS,
          today: date | None = None) -> list[dict]:
    today = today or cards.today_us()
    since = (today - timedelta(days=days)).isoformat()
    baseline = hist.get("baseline") or (hist["runs"][0] if hist["runs"] else NOW.isoformat())
    by_name = {o["name"]: o for o in offers}
    out = []
    for name, h in hist["offers"].items():
        if name.lower().startswith(("rakuten, extra", "more ")):
            continue  # Doctor of Credit's note on Rakuten's bonuses (merged into its cards) and its pointer to another post
        o = by_name.get(name)
        info = {"link": (o or {}).get("link", ""), "business": bool((o or {}).get("business"))}
        detail = h.get("offer", "")
        if h["first"] > baseline and h["first"] >= since:
            out.append(_event(h["first"], "new", "offer", name, now=h["values"][0][1] or None, detail=detail, **info))
        # A card only Doctor of Credit lists has its amount in its name, so a better offer there is a new entry. Its value
        # is Card Scout's own estimate, and that moves when the reader of their page improves, not the offer.
        for when, was, now in ([] if (o or {}).get("value_is_estimate") else _moves(h["values"], since)):
            if abs(now - was) < MIN_DOLLARS or abs(now - was) < MIN_SHARE * max(was, now):
                continue
            changed = h.get("offer_was") if h.get("offer_changed", "")[:10] == when[:10] else None
            out.append(_event(when, "better" if now > was else "worse", "offer", name, was=was, now=now,
                              detail=f"Was: {changed}. Now: {detail}" if changed else detail, **info))
        if o is None and h.get("last", "") >= since:
            out.append(_event(h["last"], "ended", "offer", name, was=h["values"][-1][1] or None,
                              detail=detail or "No longer listed", **info))
    for slug, h in hist.get("cardbonus", {}).items():
        for when, was, now in _moves(h["rates"], since):
            out.append(_event(when, "better" if now > was else "worse", "Rakuten card bonus", cards.RAKUTEN_CARDS.get(slug, slug),
                              was=was, now=now, link=cards.PORTALS["rakuten"]["url"].format(slug)))
    for b in bank:
        if b.get("is_new"):
            out.append(_event(b["first_seen"], "new", "bank bonus", b["name"], now=b.get("amount"), detail=b.get("note", "")[:160],
                              link=b["link"]))
        elif b.get("amount_up"):
            out.append(_event(b["changed"], "better", "bank bonus", b["name"], was=b["prev_amount"], now=b["amount"],
                              detail=b.get("note", "")[:160], link=b["link"]))
    for t in transfers:
        if t.get("start") and since <= t["start"] <= today.isoformat():
            out.append(_event(t["start"], "new", "transfer bonus", f"{t['from']} → {t['to']}",
                              detail=" · ".join([f"{t['pct']}% bonus" if t.get("pct") else t["details"]] + t.get("reasons", [])[:1]),
                              link=t["link"]))
    order = {"new": 0, "better": 1, "worse": 2, "ended": 3}
    out = _last_per_day(out)
    out.sort(key=lambda e: (order[e["kind"]], -abs((e["now"] or 0) - (e["was"] or 0)), e["name"]))
    out.sort(key=lambda e: e["date"], reverse=True)
    return out


KIND_WORDS = {"new": "New", "better": "Better", "worse": "Worse", "ended": "Ended"}


def feed(events: list[dict], site: str) -> str:
    """The same changes as an Atom feed (site/feed.xml), for a feed reader."""
    root = ET.Element("feed", xmlns="http://www.w3.org/2005/Atom")
    add = lambda parent, tag, text="", **attrs: setattr(ET.SubElement(parent, tag, attrs), "text", text)  # noqa: E731
    add(root, "title", "Card Scout: what changed")
    add(root, "id", site)
    add(root, "link", href=site + "feed.xml", rel="self")
    add(root, "link", href=site + "#changes")
    add(root, "updated", NOW.strftime("%Y-%m-%dT%H:%M:%SZ"))
    author = ET.SubElement(root, "author")
    add(author, "name", "Card Scout")
    for e in events:
        money = lambda x: f"${x:,.0f}"  # noqa: E731
        move = (f"{money(e['was'])} → {money(e['now'])}" if e["was"] is not None and e["now"] is not None
                else money(e["now"]) if e["now"] is not None else f"was {money(e['was'])}" if e["was"] is not None else "")
        entry = ET.SubElement(root, "entry")
        add(entry, "title", f"{KIND_WORDS[e['kind']]}: {e['name']}" + (f" ({move})" if move else ""))
        key = "|".join([e["date"], e["kind"], e["what"], e["name"]])  # the same change keeps its id from build to build
        add(entry, "id", f"tag:pjmerica.github.io,2026:card-scout/{hashlib.sha1(key.encode()).hexdigest()[:16]}")
        add(entry, "updated", f"{e['date']}T05:00:00Z")  # midnight Eastern, so never in the future
        add(entry, "link", href=e["link"] if e["link"].startswith(("http://", "https://")) else site + "#changes")
        add(entry, "summary", " · ".join(x for x in (e["what"].capitalize(), move, e["detail"]) if x))
    return '<?xml version="1.0" encoding="utf-8"?>\n' + ET.tostring(root, encoding="unicode")
