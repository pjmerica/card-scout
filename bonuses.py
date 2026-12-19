"""
Transfer bonuses (Frequent Miler) and bank account bonuses (Doctor of Credit).

transfer_bonuses()  frequentmiler.com/current-point-transfer-bonuses/
    Table 0 "Current and Upcoming Transfer Bonuses", table 1 "Expired Transfer Bonuses" (back to 2017).
    Each current bonus is compared with every past bonus for the same from -> to pair.
bank_bonuses()      doctorofcredit.com/best-bank-account-bonuses/
    <h2> sections (checking, savings, business, state-specific, region/branch); each <h3> is one bonus,
    followed by a "Direct link to offer" <p>, a note <p> and a <ul> of facts (pull, funding, direct deposit).
The parse_* functions take HTML so tests can feed them fixtures.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from bs4 import BeautifulSoup

from cards import DOC_END, _date, today_us
from feeds import fetch
from models import NOW

FM_TRANSFER_URL = "https://frequentmiler.com/current-point-transfer-bonuses/"
DOC_BANK_URL = "https://www.doctorofcredit.com/best-bank-account-bonuses/"

US_STATES = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY "
                "NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV WI WY".split())


# ---------------------------------------------------------------------------
# Transfer bonuses
# ---------------------------------------------------------------------------
def _fm_date(cell: str) -> date | None:
    """FM date cells read '46315 10/20/26' (a hidden spreadsheet serial, then mm/dd/yy)."""
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", cell)
    if m:
        mo, d, y = (int(x) for x in m.groups())
        try:
            return date(y + 2000 if y < 100 else y, mo, d)
        except ValueError:
            return None
    m = re.match(r"\s*(4\d{4})\b", cell)  # serial only
    return date(1899, 12, 30) + timedelta(days=int(m.group(1))) if m else None


def _pct(text: str) -> tuple[int | None, bool]:
    vals = [int(x) for x in re.findall(r"(\d{1,3})\s*%", text)]
    return (max(vals) if vals else None), bool(re.search(r"\bup to\b", text, re.I))


def _fm_rows(table) -> list[dict]:
    rows = []
    for tr in table.find_all("tr"):
        tds = tr.find_all("td")
        if len(tds) < 5:
            continue
        cells = [td.get_text(" ", strip=True) for td in tds]
        a = tds[2].find("a", href=True)
        pct, up_to = _pct(cells[2])
        rows.append({"from": cells[0], "to": cells[1], "details": cells[2], "link": a["href"] if a else FM_TRANSFER_URL,
                     "pct": pct, "up_to": up_to, "start": _fm_date(cells[3]), "end": _fm_date(cells[4])})
    return rows


def parse_fm_transfers(page: str, today: date | None = None) -> tuple[list[dict], int]:
    """Returns (current bonuses with past-pair context, number of past bonuses read)."""
    today = today or NOW.date()
    soup = BeautifulSoup(page, "lxml")
    current_t = past_t = None
    for t in soup.find_all("table"):
        head = t.find_previous(["h2", "h3"])
        title = head.get_text(" ", strip=True).lower() if head else ""
        if current_t is None and "current" in title and "transfer" in title:
            current_t = t
        elif past_t is None and "expired" in title:
            past_t = t
    if current_t is None:
        return [], 0
    past = _fm_rows(past_t) if past_t is not None else []
    by_pair: dict[tuple[str, str], list[dict]] = {}
    for p in past:
        by_pair.setdefault((p["from"].lower(), p["to"].lower()), []).append(p)
    out = []
    for r in _fm_rows(current_t):
        if r["end"] and r["end"] < today:
            continue  # FM moves bonuses to the expired table a little after they end
        hist = [p for p in by_pair.get((r["from"].lower(), r["to"].lower()), []) if p["pct"]]
        best = max(hist, key=lambda p: (p["pct"], p["end"] or date.min), default=None)
        last = max(hist, key=lambda p: p["end"] or date.min, default=None)
        r["past_count"] = len(hist)
        r["past_best"] = best["pct"] if best else None
        r["past_best_end"] = best["end"].isoformat() if best and best["end"] else None
        r["last_end"] = last["end"].isoformat() if last and last["end"] else None
        r["record"] = bool(best and r["pct"] and r["pct"] > best["pct"])
        r["first_time"] = not hist
        r["upcoming"] = bool(r["start"] and r["start"] > today)
        r["days_left"] = (r["end"] - today).days if r["end"] else None
        reasons = []
        if r["first_time"]:
            reasons.append("First bonus for this pair since 2017")
        elif r["record"]:
            reasons.append(f"Biggest ever for this pair (past best {best['pct']}%)")
        elif best and r["pct"] == best["pct"]:
            reasons.append(f"Ties the best for this pair ({best['pct']}%)")
        elif best:
            reasons.append(f"Past best {best['pct']}% ({best['end']:%b %Y})" if best["end"] else f"Past best {best['pct']}%")
        if hist:
            reasons.append(f"{len(hist)} past bonus{'es' if len(hist) != 1 else ''} for this pair")
        r["reasons"] = reasons
        r["start"] = r["start"].isoformat() if r["start"] else None
        r["end"] = r["end"].isoformat() if r["end"] else None
        out.append(r)
    out.sort(key=lambda r: (r["upcoming"], (r["start"] if r["upcoming"] else r["end"]) or "9999"))
    return out, len(past)


def transfer_bonuses() -> tuple[list[dict], int]:
    raw = fetch(FM_TRANSFER_URL)
    if not raw:
        return [], 0
    return parse_fm_transfers(raw.decode("utf-8", errors="replace"))


# ---------------------------------------------------------------------------
# Bank account bonuses
# ---------------------------------------------------------------------------
BANK_SECTIONS = [("checking", "checking"), ("saving", "savings"), ("business", "business"),
                 ("state specific", "state"), ("region specific", "local"), ("branch specific", "local")]


def _section(h2_text: str) -> str | None:
    t = h2_text.lower()
    if "recent changes" in t or "final thoughts" in t:
        return "stop"
    return next((v for k, v in BANK_SECTIONS if k in t), None)


def _states(name: str) -> list[str]:
    """State codes anywhere in the entry name ("Truist $500 AL, AR, GA ... or DC", "Fulton Bank $300 – DE, DC – ...").
    Only exact uppercase two-letter codes count, so "In Branch" or "or DC" can't read as Indiana or Oregon."""
    return [s for s in dict.fromkeys(re.findall(r"(?<![\w.])([A-Z]{2})(?![\w.])", name)) if s in US_STATES]


def _amount(name: str) -> int | None:
    vals = [int(x.replace(",", "")) for x in re.findall(r"\$(\d{1,3}(?:,\d{3})+|\d+)", name)]
    return max(vals) if vals else None


def _is_direct_link(a) -> bool:
    t = a.get_text(" ", strip=True).lower()
    return "direct" in t and "link" in t


def _p_text(p) -> str:
    """Paragraph text without its "Direct link to ..." anchors (and the "|" between them)."""
    parts = [str(t) for t in p.find_all(string=True)
             if not (t.find_parent("a") and _is_direct_link(t.find_parent("a")))]
    txt = re.sub(r"\s+", " ", " ".join(parts)).strip()
    return re.sub(r"^(?:\|\s*)+", "", txt).strip()


def parse_doc_bank(page: str) -> list[dict]:
    soup = BeautifulSoup(page, "lxml")
    art = soup.find("article") or soup
    out, section = [], None
    for h in art.find_all(["h2", "h3"]):
        if h.name == "h2":
            section = _section(h.get_text(" ", strip=True))
            if section == "stop":
                break
            continue
        if section is None or h.find(["del", "s"]):
            continue
        name = h.get_text(" ", strip=True)
        offer_link = link = None
        notes, facts = [], []
        for sib in h.find_next_siblings():
            if sib.name in ("h2", "h3"):
                break
            for a in sib.find_all("a", href=True):
                if offer_link is None and _is_direct_link(a):
                    offer_link = a["href"]
                elif link is None and "full post" in a.get_text(" ", strip=True).lower():
                    link = a["href"]
            if sib.name == "ul":
                facts += [li.get_text(" ", strip=True) for li in sib.find_all("li")]
            elif sib.name == "p":
                t = _p_text(sib)
                if t and not re.fullmatch(r"(?i)no direct link.*", t):
                    notes.append(t)
        dd = next((f for f in facts if "direct deposit" in f.lower()), "")
        dl = dd.lower()
        dd_required = (None if not dd else False if re.search(r"not required|no direct deposit|optional", dl) else True)
        pull = next((f for f in facts if re.search(r"\b(?:soft|hard) pull\b|hard/soft", f, re.I)), "")
        pull_kind = ("Soft" if re.match(r"(?i)soft pull", pull) else "Hard" if re.match(r"(?i)hard pull", pull) else None)
        funding = next((f for f in facts if re.search(r"credit card|visa or mastercard", f, re.I)
                        and "pull" not in f.lower()), "")
        states = _states(name)
        end = DOC_END.search(" ".join([name, *notes, *facts]))
        out.append({
            "name": name, "section": section, "amount": _amount(name), "states": states,
            "nationwide": section in ("checking", "savings", "business") and not states,
            "dd_required": dd_required, "dd": dd, "pull": pull_kind, "pull_text": pull, "funding": funding,
            "note": " ".join(notes)[:320], "link": link or offer_link or DOC_BANK_URL, "offer_link": offer_link,
            "expires": _date(end.group(1)) if end else None,
        })
    for n, b in enumerate(out, 1):
        b["rank"] = n
    return out


def bank_bonuses() -> list[dict]:
    raw = fetch(DOC_BANK_URL)
    return still_open(parse_doc_bank(raw.decode("utf-8", errors="replace"))) if raw else []


def still_open(rows: list[dict], today: date | None = None) -> list[dict]:
    """Without the bonuses whose stated end date has passed (the last day itself counts as open)."""
    day = (today or today_us()).isoformat()
    return [b for b in rows if not (b["expires"] and b["expires"] < day)]


if __name__ == "__main__":  # quick manual check
    t, n = transfer_bonuses()
    print(f"transfer bonuses: {len(t)} current, {n} past")
    for r in t:
        print(f"  {r['pct']}% {r['from']} -> {r['to']} ends {r['end']} | {'; '.join(r['reasons'])}")
    b = bank_bonuses()
    print(f"bank bonuses: {len(b)}")
    for x in b[:8]:
        print(f"  [{x['section']}] {x['name']} | ${x['amount']} | dd={x['dd_required']} pull={x['pull']} | {x['link']}")
