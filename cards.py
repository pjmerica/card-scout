"""
Credit card intelligence:
  * Frequent Miler "Best Credit Card Offers": every current sign-up offer with FM's
    first-year value estimate (bonus value + credits - fee).
  * Doctor of Credit "Best Current Credit Card Sign Up Bonuses": a curated pick list,
    with spend requirement, timeframe and annual fee.
  * Rakuten's cash bonus on top of some cards' own offers (applying through its card pages).
  * Cash-back portal rates (Rakuten, BeFrugal) for clothing / department stores.
The two offer lists are merged and ranked by a transparent first-year value model.
"""
from __future__ import annotations

import concurrent.futures as cf
import html
import json
import re
import time
from datetime import date, datetime, timedelta

from bs4 import BeautifulSoup

import config as C
from feeds import fetch, fetch_head_status
from models import NOW

FM_URL = "https://frequentmiler.com/best-credit-card-offers/"
DOC_URL = "https://www.doctorofcredit.com/best-current-credit-card-sign-bonuses/"

# Rough cents-per-point values used when FM doesn't provide an estimate.
POINT_VALUES = [
    (r"membership rewards|amex|american express(?!.*(?:delta|hilton|marriott))", 1.3),
    (r"ultimate rewards|sapphire|chase ink|freedom", 1.3), (r"thankyou|citi strata|citi premier", 1.2),
    (r"capital one|venture", 1.2), (r"bilt", 1.4), (r"hyatt", 1.6), (r"hilton", 0.45), (r"marriott|bonvoy", 0.7),
    (r"ihg", 0.5), (r"wyndham", 0.8), (r"united", 1.1), (r"delta", 1.1), (r"american airlines|aadvantage", 1.3),
    (r"southwest", 1.3), (r"alaska|atmos", 1.3), (r"jetblue", 1.2), (r"avios|british airways|aer lingus|iberia", 1.3),
]

CLOTHING_PERK = re.compile(r"lululemon|saks|nordstrom|purchase protection|return protection|"
                           r"walmart\+?|amazon|target|apparel|clothing|department store|ralph lauren", re.I)
ELEVATED = re.compile(r"highest|all[- ]time high|best (?:ever|offer)|increased|elevated|record|limited[- ]time", re.I)
STOP = {"card", "credit", "the", "from", "visa", "infinite", "signature", "world", "elite", "mastercard", "®",
        "™", "℠", "american", "express", "rewards", "of", "bank", "business", "&", "-", "–", "personal"}


def _tokens(name: str) -> set[str]:
    name = re.sub(r"[®™℠’'()]", " ", name.lower())
    name = re.split(r"\s[–-]\s|:", name)[0]
    return {t for t in re.split(r"[^a-z0-9+]+", name)
            if t and t not in STOP and not t.isdigit() and not re.fullmatch(r"\d+k|\d+,\d+", t)
            and t not in {"up", "to", "points", "point", "miles", "bonus", "signup", "offer", "k", "increased", "offers"}}


# Which bank issues the card, for the issuer filter. First match wins: cards on the American Express network that another
# bank issues come first. A card that matches nothing is "Other".
ISSUERS = [
    ("Other", r"lifemiles|tap miles|bread rewards|rakuten american express|\bfnbo\b|\busaa\b|navy federal|\bubs\b|penfed"),
    ("Capital One", r"capital one"),
    ("Wells Fargo", r"wells fargo"),
    ("U.S. Bank", r"\bu\.?s\.? bank\b"),
    ("Barclays", r"barclays|jetblue|wyndham|carnival|holland america|princess|hawaiian|emirates|breeze|frontier|\baarp\b"),
    ("Bank of America", r"bank of america|\batmos\b|allegiant|air france|royal caribbean|norwegian cruise"),
    ("Citi", r"\bciti\b|aadvantage|costco|at&t points plus"),
    ("Chase", r"\bchase\b|sapphire|\bink\b|\bunited\b|southwest|\bihg\b|bonvoy (?:boundless|bold|bountiful)|disney|"
              r"amazon (?:prime )?visa|doordash|instacart"),
    ("Discover", r"\bdiscover\b"),
    ("Amex", r"american express|\bamex\b|\bdelta\b|\bhilton\b|bonvoy (?:bevy|brilliant)|blue cash|blue business"),
]


def issuer(name: str) -> str:
    plain = re.sub(r"[®™℠]", "", name)
    return next((who for who, pat in ISSUERS if re.search(pat, plain, re.I)), "Other")


def _cpp(name: str) -> float:
    for pat, v in POINT_VALUES:
        if re.search(pat, name, re.I):
            return v
    return 1.0


def _num(s: str) -> int:
    s = s.lower().replace(",", "").strip()
    return int(float(s[:-1]) * 1000) if s.endswith("k") else int(float(s))


_WORD_NUM = {w: i for i, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)}
_PERIOD = re.compile(r"(?:(\d+)|\b(" + "|".join(_WORD_NUM) + r"))[ -]?(day|month|billing cycle)s?\b|\bfirst year\b", re.I)
_MONEY = re.compile(r"\$([\d,]+(?:\.\d+)?k?)\+?", re.I)
NO_OFFER = re.compile(r"^none\b|no (?:longer offers a )?(?:current )?(?:welcome|bonus)|not (?:currently )?(?:have|offer|accepting)"
                      r"|n't currently offer|no longer offers|currently no|waitlist", re.I)


def _date(txt: str) -> str | None:
    """m/d/yy or m/d/yyyy -> ISO date."""
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4}|\d{2})\b", txt or "")
    if not m:
        return None
    mo, d, y = (int(x) for x in m.groups())
    try:
        return date(y if y > 99 else 2000 + y, mo, d).isoformat()
    except ValueError:
        return None


def us_date(when: datetime) -> date:
    """The date in US Eastern winter time (5 hours behind UTC)."""
    return (when - timedelta(hours=5)).date()


def today_us() -> date:
    """Offers end at midnight US time."""
    return us_date(NOW)


def _spend_tiers(terms: str) -> list[tuple[int, int | None]]:
    """(spend, months) for each purchase requirement in an offer's terms, in order. Left out: the bonus amounts
    themselves, caps ("up to $2,500 spend/qtr"), repeats ("every $500K spent") and spend at one property."""
    tiers = []
    for m in _MONEY.finditer(terms):
        before, after = terms[:m.start()].lower(), terms[m.end():].lower()
        if re.search(r"(?:up to|every|per|then|get|earn|worth|plus|\+)\s*(?:an? (?:additional|extra)\s+)?$", before) \
                or re.match(r"\s+(?:or more\s+)?at\s", after):
            continue
        if not (re.search(r"(?:\bspend(?:ing)?|\bafter|\bmak(?:e|ing)|we saw)(?:\s+(?:at least|of|a total of|an?))?\s*$", before)
                or re.match(r"(?:\s+or more)?(?:\s+(?:in|on|total|net|eligible|non-housing))*\s+(?:purchases|spend)\b", after)):
            continue
        p = _PERIOD.search(after[:110])
        months = None
        if p and not re.search(r"\$\d", after[:p.start()]):
            if p.group(3) is None:
                months = 12
            else:
                n = int(p.group(1)) if p.group(1) else _WORD_NUM[p.group(2).lower()]
                months = max(1, round(n / 30)) if p.group(3).lower() == "day" else n
        tiers.append((_num(m.group(1)), months))
    return tiers


def parse_terms(terms: str, fee_txt: str = "") -> dict:
    """Frequent Miler's terms for one card: spend (first tier), spend_full (the top tier, when the headline bonus
    needs more), months, annual fee, first-year waiver and end date."""
    tiers = _spend_tiers(terms)
    spend, months = tiers[0] if tiers else (None, None)
    top = max(tiers, default=(None, None), key=lambda t: t[0])
    more = bool(tiers) and top[0] > spend
    intro = re.search(r"\$([\d,]+) introductory annual fee.*?then \$([\d,]+)", fee_txt, re.I)
    fee = re.search(r"\$([\d,]+)\s+annual fee", fee_txt, re.I)
    exp = re.search(r"Offer Expires\s+([\d/]+)", terms, re.I)
    return {
        "terms": re.sub(r"\s*\(\s*\)", "", re.sub(r"\s*Rates & Fees\s*", " ", re.sub(r"\s+", " ", terms))).strip()[:400],
        "spend": spend, "months": months,
        "spend_full": top[0] if more else None, "months_full": top[1] if more else None,
        "annual_fee": (_num(intro.group(2)) if intro else 0 if re.search(r"no annual fee", fee_txt, re.I)
                       else _num(fee.group(1)) if fee else None),
        "fee_waived": bool(intro and _num(intro.group(1)) == 0),
        "expires": _date(exp.group(1)) if exp else None,
        "limited": bool(exp or re.search(r"limited[- ]time", terms, re.I)),
        "no_offer": bool(NO_OFFER.search(terms.strip())) and not tiers,
    }


def parse_fm_terms(soup: BeautifulSoup) -> dict[str, dict]:
    """Card name -> terms, from the detail boxes (`.BObox`) below the two ranked tables."""
    out = {}
    for box in soup.select(".BObox"):
        head, body = box.select_one(".BOhd"), box.select_one(".BOmo")
        if not head or not body:
            continue
        name = head.get_text(" ", strip=True)
        if name in out:
            continue
        strongs = body.find_all("strong")
        fee_txt = strongs[-1].extract().get_text(" ", strip=True) if strongs else ""  # the fee is always the last bold text
        t = parse_terms(body.get_text(" ", strip=True), fee_txt)
        better = next((x.get_text(" ", strip=True) for x in box.select(".BOline")
                       if x.get_text().strip().lower().startswith("recent better offer")), "")
        t["recent_better"] = re.sub(r"^recent better offer:\s*", "", better, flags=re.I)[:200]
        if t["recent_better"].strip(" .").lower() == "none":
            t["recent_better"] = ""
        out[name] = t
    return out


def parse_fm(raw: bytes | str | None = None) -> list[dict]:
    raw = raw or fetch(FM_URL)
    if not raw:
        return []
    soup = BeautifulSoup(raw, "lxml")
    tables = soup.find_all("table")
    terms = parse_fm_terms(soup)
    out, seen = [], set()
    for ti, tbl in enumerate(tables[:2]):
        for row in tbl.find_all("tr"):
            box = row.select_one(".BOtmo")
            if not box:
                continue
            a = box.find("a")
            name = a.get_text(" ", strip=True) if a else ""
            if not name or name in seen:
                continue
            seen.add(name)
            full = box.get_text(" ", strip=True)
            val_m = re.search(r"\$([\d,]+)\s*1st Yr Value", full)
            tip = box.select_one(".FMtipL")
            tip_txt = tip.get_text(" ", strip=True).replace("Click to learn about first year value estimates", "").strip() if tip else ""
            offer = full.replace(name, "", 1)
            offer = re.split(r"ⓘ|\$[\d,]+\s*1st Yr", offer)[0].strip()
            href = a.get("href", "") if a else ""
            out.append({
                "name": name, "offer": offer, "fm_value": _num(val_m.group(1)) if val_m else None,
                "business": ti == 1 or "business" in name.lower(), "targeted": "targeted" in full.lower(),
                "variable": "as high as" in offer.lower() or "up to" in offer.lower(),
                "details": tip_txt[:400], "link": ("https://frequentmiler.com" + href) if href.startswith("/") else (href or FM_URL),
                "terms": terms.get(name),
            })
    return out


DOC_END = re.compile(r"\b(?:through|until|ends?|ending|expires?|expiring)\s+(?:on\s+|through\s+)?(\d{1,2}/\d{1,2}/\d{2,4})", re.I)


def parse_doc(raw: bytes | str | None = None) -> list[dict]:
    raw = raw or fetch(DOC_URL)
    if not raw:
        return []
    soup = BeautifulSoup(raw, "lxml")
    art = soup.select_one("article") or soup
    out, section = [], ""
    for el in art.find_all(["h2", "h3"]):
        if el.name == "h2":
            section = el.get_text(" ", strip=True)
            if section.lower().startswith(("not on", "recent", "final")):
                section = "STOP"
            continue
        if section in ("", "STOP") or el.find_parent(["nav", "aside"]) or el.find_parent(class_=re.compile("toc", re.I)):
            continue
        title = el.get_text(" ", strip=True)
        if re.match(r"more\b.*\bbonuses$", title, re.I):
            continue  # "More Regional Bonuses" is a link to another post, not an offer
        body, sib = [], el.find_next_sibling()
        while sib is not None and sib.name not in ("h2", "h3"):
            body.append(sib.get_text(" ", strip=True))
            sib = sib.find_next_sibling()
        text = " ".join(body)
        end = DOC_END.search(text)
        spend = (re.search(r"spend(?:ing)?\s+(?:of\s+)?\$([\d,]+k?)", text, re.I)
                 or re.search(r"\$([\d,]+k?)\s+(?:in\s+)?(?:purchases|spend)", text, re.I)
                 or re.search(r"\$([\d,]+k?)\s+(?:in\s+)?(?:purchases|spend)", title, re.I))
        months = re.search(r"(?:within|in|first)\s+(?:the\s+first\s+)?(\d+)\s+months", text, re.I)
        days = re.search(r"(?:within|in|first)\s+(?:the\s+first\s+)?(\d+)\s+days", text, re.I)
        fee = re.search(r"\$([\d,]+)\s+annual fee|annual fee (?:of |is )?\$([\d,]+)", text, re.I)
        pts = re.search(r"([\d,]{5,9}|\d{2,3}k)\s+(?:bonus\s+)?(?:points|miles)", f"{title} {text}", re.I)
        cash = (re.search(r"\$([\d,]{3,5})\s+(?:cash|bonus|statement credit|signup)", f"{title} {text}", re.I)
                or re.search(r"[–-]\s*\$([\d,]{3,5})\b|\bget \$([\d,]{3,5})", f"{title} {text}", re.I))
        # The amount alone in the title: "Northwest Federal Credit Union $500". Not "Delta – Up To 125,000": that's the top
        # card of several, and its fee isn't stated
        if not pts and not cash and not re.search(r"\bup to\b", title, re.I):
            cash = re.search(r"\$([\d,]{3,6})(?!\S*\s+(?:in\s+)?(?:spend|purchases))", title, re.I)
            pts = None if cash else re.search(r"(?<![\d,$])(\d{2,3},000)\b", title)
        out.append({
            "name": title, "section": section, "text": text[:500],
            "spend": _num(spend.group(1)) if spend else None, "months": int(months.group(1)) if months else (round(int(days.group(1)) / 30) if days else None),
            "annual_fee": (0 if re.search(r"no annual fee|\$0 annual fee", text, re.I)
                           else (_num(fee.group(1) or fee.group(2)) if fee else None)),
            "fee_waived": bool(re.search(r"waived (?:the )?first year|first year (?:annual fee )?waived", text, re.I)),
            "points": _num(pts.group(1)) if pts else None,
            "cash": _num(next(g for g in cash.groups() if g)) if cash else None,
            "expires": _date(end.group(1)) if end else None,
            "elevated": bool(ELEVATED.search(text)), "targeted": "ymmv" in section.lower() or "targeted" in section.lower(),
            "business": "business" in section.lower() or "business" in title.lower(),
            "link": DOC_URL + "#" + (el.find("span").get("id", "") if el.find("span") else ""),
        })
    return out


def _doc_offer(d: dict) -> str:
    """First sentence of Doctor of Credit's write-up (the name alone repeats the card)."""
    t = re.sub(r"^\s*Read our review(?: of this offer)?\s*", "", d.get("text") or "")
    first = re.split(r"(?<=[.!])\s", t)[0].strip()
    return (first[:160] + "…") if len(first) > 160 else (first or d["name"])


def _match(name: str, cands: list[dict], business: bool, taken: set) -> dict | None:
    a = _tokens(name)
    best, best_s = None, 0.0
    for c in cands:
        if id(c) in taken or bool(c.get("business")) != bool(business):
            continue
        b = _tokens(c["name"])
        if not a or not b:
            continue
        s = len(a & b) / len(a | b)
        if s > best_s:
            best, best_s = c, s
    return best if best_s >= 0.5 else None


# Rakuten pays a cash bonus for getting some cards through its page for that card (found 2026-12-16 from Doctor of
# Credit's Rakuten posts). Page slug -> Frequent Miler's card name. A card Rakuten isn't paying on now redirects to its
# generic page, so a page that stops matching is normal.
RAKUTEN_CARDS = {
    "bofatravelrewardscreditcard": "Bank of America Travel Rewards credit card",
    "bankofamericapremiumrewardscreditcard": "Bank of America Premium Rewards credit card",
    "bofacustomizedcashrewardscreditcard": "Bank of America Customized Cash Rewards credit card",
    "bofaunlimitedcashrewardscreditcard": "Bank of America Unlimited Cash Rewards credit card",
    "citidoublecashcard": "Citi Double Cash Card",
    "citistratacard": "Citi Strata Card",
    "citistratapremiercard": "Citi Strata Premier Card",
    "citistrataelitecard": "Citi Strata Elite Card",
    "chasefreedomunlimited": "Chase Freedom Unlimited",
    "chasefreedomflex": "Chase Freedom Flex",
    "chasesapphirepreferred": "Chase Sapphire Preferred Card",
    "chaseinkbusinessunlimited": "Ink Business Unlimited Credit Card",
    "chaseinkbusinesscash": "Ink Business Cash Credit Card",
}


def card_key(name: str) -> str:
    """Exact-name key ("Citi Strata" and "Citi Strata Premier" stay different cards)."""
    name = re.sub(r"[®™℠*]", " ", html.unescape(name).lower())
    return " ".join(w for w in re.findall(r"[a-z0-9+&]+", name) if w not in {"card", "credit", "the"})


def rakuten_card_bonuses(workers: int = 4, pause: float = 2.0) -> tuple[list[dict], int]:
    """Cards Rakuten pays a bonus on now (signed-out website amounts; members can see others), and pages read."""
    def run(item):
        slug, card = item
        url = PORTALS["rakuten"]["url"].format(slug)
        for attempt in range(3):  # a busy Rakuten answers with its generic page: 2 of 11 bonuses went missing in one run
            time.sleep(pause * attempt)
            status, title = read_store_page("rakuten", slug)
            res = parse_rakuten_title(title, card.replace("Ink", "Chase Ink", 1)) if status == 200 else False
            if res is not False:
                break
        m = re.fullmatch(r"(up to\s+)?\$(\d+)(?:\.\d+)?", res[1], re.I) if res else None
        row = {"portal": "Rakuten", "slug": slug, "card": card, "amount": int(m.group(2)), "up_to": bool(m.group(1)),
               "pct": float(m.group(2)), "url": url} if m else None
        return status, row

    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        res = list(ex.map(run, RAKUTEN_CARDS.items()))
    return [r for _, r in res if r], sum(1 for s, _ in res if s == 200)


def best_card_offers(portal_bonuses: list[dict] | None = None) -> tuple[list[dict], dict]:
    fm, doc = parse_fm(), parse_doc()
    ranked, ended = rank_offers(fm, doc, portal_bonuses)
    return ranked, {"fm": len(fm), "doc": len(doc), "terms": sum(1 for f in fm if f.get("terms")), "ended": ended}


def rank_offers(fm: list[dict], doc: list[dict], portal_bonuses: list[dict] | None = None,
                today: date | None = None) -> tuple[list[dict], list[str]]:
    """Merge and rank. Returns the offers and the names of those dropped because their stated end date has passed."""
    day = (today or today_us()).isoformat()
    is_over = lambda iso: bool(iso) and iso < day  # noqa: E731 - the end date itself still counts as open
    ended = [f["name"] for f in fm if is_over((f.get("terms") or {}).get("expires"))]
    ended += [d["name"] for d in doc if is_over(d.get("expires"))]
    fm = [f for f in fm if not is_over((f.get("terms") or {}).get("expires"))]
    doc = [d for d in doc if not is_over(d.get("expires"))]
    bonus_for = {card_key(b["card"]): b for b in portal_bonuses or []}
    # Doctor of Credit lists "Rakuten, Extra $200-$425 On Bank of America Cards" as one pick. It belongs to the cards
    # Rakuten is paying on, so it becomes their pick instead of a row of its own.
    via = [d for d in doc if re.match(r"rakuten\b", d["name"], re.I) and re.search(r"bank of america", d["name"], re.I)]
    boosted = [f for f in fm if not f["business"] and card_key(f["name"]).startswith("bank of america")
               and card_key(f["name"]) in bonus_for]
    if via and boosted:
        doc = [d for d in doc if d not in via]
    offers = []
    taken_fm, doc_for = set(), {}
    for d in doc:
        f = _match(d["name"], fm, d["business"], taken_fm)
        if f:
            taken_fm.add(id(f))
            doc_for[id(f)] = d
    for f in fm:
        offers.append({**f, "doc": doc_for.get(id(f)) or (via[0] if via and f in boosted else None)})
    matched_doc = {id(v) for v in doc_for.values()}
    for d in doc:  # DoC picks FM doesn't list
        if id(d) not in matched_doc:
            offers.append({"name": d["name"], "offer": _doc_offer(d), "fm_value": None, "business": d["business"],
                           "targeted": d["targeted"], "variable": False, "details": "", "link": d["link"], "doc": d})
    ranked = []
    for o in offers:
        d = o.get("doc") or {}
        value = o.get("fm_value")
        est = False
        if value is None:
            pts = d.get("points") or 0
            value = int(pts * _cpp(o["name"]) / 100) + (d.get("cash") or 0)
            fee = d.get("annual_fee") or 0
            if not d.get("fee_waived"):
                value -= fee
            est = True
        base_value = value  # what history compares: a portal bonus moving isn't the card's own offer going up
        bonus = bonus_for.get(card_key(o["name"]))
        if bonus and not bonus["up_to"]:  # "up to $100" (new customers only) is shown but not counted
            value = (value or 0) + bonus["amount"]
        score = worth = min(70, (value or 0) / 40)
        # a flag can at most double what the value earns, or a $180 card with two flags outranks a $725 one
        flag = lambda points: min(points, max(5, worth))  # noqa: E731
        reasons = []
        if o.get("fm_value"):
            reasons.append(f"${o['fm_value']:,} est. first-year value (Frequent Miler)")
        elif base_value:
            reasons.append(f"≈${base_value:,} est. first-year value")
        if bonus:
            reasons.append(f"{'Up to ' if bonus['up_to'] else ''}${bonus['amount']:,} more through {bonus['portal']}")
        # Frequent Miler's terms go with the offer shown; Doctor of Credit's fill in only for cards FM has no terms for
        t = o.get("terms") or {}
        src = t if t else d
        if d:
            score += flag(15)
            reasons.append("On Doctor of Credit's best-offers list")
        fm_peak = bool(t.get("limited") and not t.get("recent_better") and not t.get("no_offer"))
        if d.get("elevated") or fm_peak:
            score += flag(10)
            reasons.append("Elevated / highest-ever wording" if d.get("elevated")
                           else "Limited time, and no better recent offer (Frequent Miler)")
        perk_txt = f"{o.get('details', '')} {d.get('text', '')}"
        clothing_perk = bool(CLOTHING_PERK.search(perk_txt))
        if clothing_perk:
            score += 6
            m = CLOTHING_PERK.search(perk_txt)
            reasons.append(f"Shopping perk: {m.group(0)}")
        spend, spend_full = src.get("spend"), src.get("spend_full")
        need = spend_full or spend  # the value counts the whole bonus, so judge the spend that earns it
        if need:
            if need <= 4000:
                score += 6
                reasons.append(f"Reachable with holiday spend (${need:,})")
            elif need >= 15000:
                score -= 10
        if o.get("targeted"):
            score -= 4
        ranked.append({
            "name": o["name"], "offer": o["offer"], "value": value, "value_is_estimate": est, "base_value": base_value,
            "issuer": issuer(o["name"]), "business": o["business"], "targeted": o.get("targeted", False), "variable": o.get("variable", False),
            "details": o.get("details", ""), "link": o["link"], "doc_pick": bool(d),
            "elevated": bool(d.get("elevated")) or fm_peak,
            "spend": spend, "months": src.get("months"), "spend_full": spend_full, "months_full": src.get("months_full"),
            "annual_fee": src.get("annual_fee"), "fee_waived": src.get("fee_waived", False),
            "expires": src.get("expires"), "terms": t.get("terms", ""), "portal": bonus, "clothing_perk": clothing_perk,
            "score": round(score, 1), "reasons": reasons,
        })
    ranked.sort(key=lambda x: -x["score"])
    return ranked, ended


# ---------------------------------------------------------------------------
# Cash-back portal rates for clothing stores (Rakuten, BeFrugal)
# Store pages are found by guessing slugs from the store name and checked against the page <title>,
# which carries the rate. Resolved slugs are cached in history.json (`slugs`), so a normal run makes
# one request per store and portal; stores a portal doesn't carry are re-tried after SLUG_RETRY_DAYS.
# ---------------------------------------------------------------------------
SLUG_RETRY_DAYS = 7
SLUG_MISSES_TO_SKIP = 3
GENERIC_WORDS = r"sportswear|company|online|store|stores|usa|us|inc|official|the"


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", html.unescape(s).lower().replace("&", "and"))


def _slugs(name: str) -> list[str]:
    base = html.unescape(name).lower().replace("’", "'")
    a = re.sub(r"[^a-z0-9]", "", base.replace("&", ""))
    b = re.sub(r"[^a-z0-9]", "", base.replace("&", "and"))
    c = re.sub(r"[^a-z0-9]+", "-", base.replace("'", "").replace("&", "and")).strip("-")
    d = re.sub(r"[^a-z0-9]", "", base.split(" ")[0])
    out = []
    for x in (a, b, c, d):
        if x and x not in out:
            out.append(x)
    return out


def _title(head: str | None) -> str:
    # attributes allowed: on 2026-12-16 Rakuten switched to <title data-next-head=""> and every rate vanished
    t = re.search(r"<title\b[^>]*>(.*?)</title>", head or "", re.S | re.I)
    return re.sub(r"\s+", " ", html.unescape(t.group(1))).strip() if t else ""


# Since 2026-12-17 Rakuten's <title> is the same on every page ("Rakuten: Shop. Get Cash Back. Repeat.") and the store's
# own title, with the rate, sits about 1.7 MB in (140 KB compressed), in the page's data.
_RAKUTEN_META = re.compile(rb'"metatitle_text"\s*:\s*("(?:[^"\\]|\\.)*")')


def _rakuten_done(buf: bytearray, new: int) -> bool:
    return b"| Rakuten</title>" in buf[:20000] or bool(_RAKUTEN_META.search(buf, max(0, new - 600)))


def _rakuten_title(head: str | None) -> str:
    """The store's own title: from the page data when it's there, else <title>."""
    m = _RAKUTEN_META.search((head or "").encode("utf-8"))
    if not m:
        return _title(head)
    try:
        return re.sub(r"\s+", " ", html.unescape(json.loads(m.group(1)))).strip()
    except ValueError:
        return _title(head)


def read_store_page(portal: str, slug: str) -> tuple[int, str]:
    """(HTTP status, the title that carries the store and its rate)."""
    P = PORTALS[portal]
    status, head = fetch_head_status(P["url"].format(slug), **P.get("fetch", {}))
    return status, P.get("title", _title)(head)


def _rate_fields(rate_txt: str) -> tuple[str, float]:
    pct = re.search(r"(\d+(?:\.\d+)?)%", rate_txt)
    return (rate_txt if rate_txt.lower() != "no" else "None"), (float(pct.group(1)) if pct else 0.0)


def parse_rakuten_title(title: str, name: str) -> tuple[str, str] | None | bool:
    """Rakuten: "Old Navy Coupons, Promo Codes & 2% Cash Back - December 2026 | Rakuten".
    Returns (store, rate text), None for a valid page without a readable rate, False for the wrong page."""
    first = re.sub(r"[^a-z0-9]", "", html.unescape(name).lower().split(" ")[0].replace("’", "'"))
    if "Cash Back" not in title or first[:4] not in re.sub(r"[^a-z0-9]", "", title.lower()):
        return False
    m = re.search(r"&\s*((?:Up to\s+)?(?:\d+(?:\.\d+)?%|\$\d+(?:\.\d+)?)|No)\s+Cash Back", title, re.I)
    if not m:
        return None
    return (re.split(r"\s+Coupons", title)[0].strip() or name), m.group(1)


def _same_store(name: str, title_store: str) -> bool:
    """Strict name check, so a redirect to a sister store ("Nordstrom" for "Nordstrom Rack") is rejected."""
    strip = lambda s: re.sub(rf"\b(?:{GENERIC_WORDS})\b", " ", html.unescape(s).lower())  # noqa: E731
    a, b = _norm(strip(name)), _norm(strip(title_store))
    return bool(a and b) and (a == b or (len(a) >= 4 and b.startswith(a) and len(b) - len(a) <= 3))


def parse_befrugal_title(title: str, name: str) -> tuple[str, str] | None | bool:
    """BeFrugal: "Old Navy 9.1% Cash Back + 10 Coupons, Promo Codes & Deals"; without cash back the rate is
    missing ("Nordstrom Rack Cash Back + 4 Coupons"); a store it doesn't carry redirects elsewhere."""
    m = re.match(r"(.+?)\s+((?:Up to\s+)?(?:\d+(?:\.\d+)?%|\$\d+(?:\.\d+)?)\s+)?Cash Back\b", title, re.I)
    if not m or not _same_store(name, m.group(1)):
        return False
    if not m.group(2):
        return None
    return m.group(1).strip(), re.sub(r"(\d)\.0%", r"\1%", m.group(2).strip())


PORTALS = {
    "rakuten": {"label": "Rakuten", "url": "https://www.rakuten.com/shop/{}", "parse": parse_rakuten_title,
                "title": _rakuten_title, "fetch": {"max_bytes": 4_000_000, "done": _rakuten_done}},
    "befrugal": {"label": "BeFrugal", "url": "https://www.befrugal.com/store/{}/", "parse": parse_befrugal_title},
}


def portal_rates(portal: str, names: list[str] | None = None, cache: dict | None = None, workers: int = 6) -> list[dict]:
    """Current rate per store at one portal. `cache` (history["slugs"][portal]) maps store name ->
    {"slug": str ("" = not carried), "checked": iso}; it is updated in place."""
    P = PORTALS[portal]
    cache = {} if cache is None else cache
    now = NOW.isoformat()
    retry_before = (NOW - timedelta(days=SLUG_RETRY_DAYS)).isoformat()

    def run(name):
        c = cache.get(name) or {}
        if c.get("slug") == "" and c.get("misses", 0) >= SLUG_MISSES_TO_SKIP and c.get("checked", "") > retry_before:
            return name, None, c  # missing on several runs in a row: skip until the retry date
        guesses = _slugs(name)
        loose = guesses[-1] if len(guesses) > 1 and guesses[-1] == _slugs(name.split(" ")[0])[0] else None
        order = ([c["slug"]] if c.get("slug") else []) + [s for s in guesses if s != c.get("slug")]
        for slug in order:
            status, title = read_store_page(portal, slug)
            if status not in (200, 404, 410):
                # throttled or network error: skip this store for this run and keep its cache entry, so a
                # passing glitch neither hides the store for a week nor maps it to a later, looser guess
                return name, None, cache.get(name)
            res = P["parse"](title, name)
            if res is False:
                continue
            # a match on the loose first-word guess ("jcrew" for "J.Crew Factory") is used but never cached:
            # it can be the sister store, found only because the real page failed this time
            entry = cache.get(name) if slug == loose and slug != c.get("slug") else {"slug": slug, "checked": now}
            if res is None:
                return name, None, entry
            store, rate_txt = res
            rate, pct = _rate_fields(rate_txt)
            return name, {"store": store, "slug": slug, "rate": rate, "pct": pct, "url": P["url"].format(slug),
                          "query": name}, entry
        # Rakuten answers a busy moment with its generic page, which looks like "store not carried",
        # so a store is only skipped after SLUG_MISSES_TO_SKIP misses in a row
        return name, None, {"slug": "", "checked": now, "misses": (c.get("misses", 0) if c.get("slug") == "" else 0) + 1}

    out, seen = [], set()
    with cf.ThreadPoolExecutor(max_workers=workers) as ex:
        results = list(ex.map(run, names or C.RAKUTEN_STORES))
        # When most stores with a known page stop matching at once, the portal changed its layout (or is down);
        # the stores didn't leave. Those misses aren't recorded, so nothing is skipped for a week after a fix.
        known = {n for n, _, _ in results if (cache.get(n) or {}).get("slug")}
        lost = [n for n, _, e in results if n in known and e and e.get("slug") == ""]
        broken = (len(known) >= 10 and len(lost) * 2 > len(known)) or (
            len(results) >= 10 and not any(e and e.get("slug") for _, _, e in results))
        if broken:
            print(f"  ! {portal}: most store pages stopped matching; keeping the cached pages (layout change?)")
        for name, r, entry in results:
            if entry and not (broken and entry.get("slug") == ""):
                cache[name] = entry
            if r and r["slug"] not in seen:
                seen.add(r["slug"])
                out.append(r)
    out.sort(key=lambda r: -r["pct"])
    return out


def rakuten_rates(cache: dict | None = None, workers: int = 6) -> list[dict]:
    return portal_rates("rakuten", cache=cache, workers=workers)


def befrugal_rates(cache: dict | None = None, workers: int = 6) -> list[dict]:
    return portal_rates("befrugal", cache=cache, workers=workers)


def compare_portals(by_portal: dict[str, list[dict]]) -> list[dict]:
    """One row per store (keyed by the config store name) with each portal's rate and the best one."""
    rows: dict[str, dict] = {}
    for portal, rates in by_portal.items():
        for r in rates:
            row = rows.setdefault(r["query"], {"store": r["store"], "query": r["query"]})
            row[portal] = {k: r.get(k) for k in ("rate", "pct", "url", "usual", "elevated", "max_seen")}
            if portal == "rakuten":
                row["store"] = r["store"]
    for row in rows.values():
        have = [(row[p]["pct"], p) for p in by_portal if row.get(p)]
        best_pct, best = max(have) if have else (0.0, None)
        row["best"] = PORTALS[best]["label"] if best and best_pct > 0 else None
        row["best_pct"] = best_pct
        row["elevated"] = any(row.get(p, {}).get("elevated") for p in by_portal if row.get(p))
    return sorted(rows.values(), key=lambda r: (-r["best_pct"], r["store"].lower()))
