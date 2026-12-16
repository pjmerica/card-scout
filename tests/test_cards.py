"""Regression tests for Card Scout's logic. Run: python tests/test_cards.py"""
import datetime
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import cards  # noqa: E402
import history  # noqa: E402
import news  # noqa: E402
from models import NOW, Item  # noqa: E402


def item(title, summary="", **kw):
    it = Item(title=title, link="https://x.com/" + title[:12].replace(" ", "-"), source=kw.pop("source", "T"),
              summary=summary, **kw)
    it.sources = [it.source]
    news.score(it)
    return it


def test_junk_and_relevance():
    assert not news.relevant(Item(title="RFID Wallet with 12-Card Capacity $9", link="x", source="s"))
    assert not news.relevant(Item(title="Samsung 256GB microSD card $15", link="x", source="s"))
    assert news.relevant(Item(title="Chase Offers: 10% back at Nordstrom", link="x", source="s"))


def test_award_posts_are_not_bonuses():
    it = item("[Award Alert] Waldorf Astoria New York: Book Stays From 150K Points")
    assert it.bonus_value is None and it.card_category == "Points, Awards & Transfers"


def test_signup_bonus_value_and_category():
    it = item("Chase Ink Business Preferred Card Bonus: 100K Points Welcome Offer")
    assert it.bonus_value == 1200 and it.card_category == "Sign-up Bonuses"


def test_card_linked_offer_at_clothing_store_ranks_higher():
    a = item("Amex Offers: Spend $100 at Nordstrom, get $20 back")
    b = item("Amex Offers: Spend $100 at Jiffy Lube, get $20 back")
    assert a.score > b.score and a.card_category == "Shopping & Card-Linked Offers" and "Nordstrom" in a.retailers


def test_american_express_is_not_the_store_express():
    it = item("Amex Offers: NJ Transit $8 off $40 (works at EWR)")
    assert not it.retailers and not any("department store" in r for r in it.reasons)


def test_reasons_are_readable_labels():
    it = item("Capital One Shopping/Offers: Up To 18.5% Back On Giftcards.com")
    assert "Shopping portal deal" in it.reasons and "5% / rotating category" not in it.reasons
    alliant = item("Alliant Credit Union $200 Checking Bonus", "Earn via Rakuten too")
    assert "Shopping portal deal" not in alliant.reasons  # summary mentions don't count for title-only terms


def test_doc_only_offer_text():
    d = {"name": "Chase Southwest 80,000 – 90,000 Points",
         "text": "Read our review Earn 80,000 points after $1,000 spend in 3 months. Another option is 90,000."}
    assert cards._doc_offer(d) == "Earn 80,000 points after $1,000 spend in 3 months."


def test_redemption_word_alone_is_not_awards():
    gas = item("[Extended 1/15/27] OnePay: $1 Cashback Per Gallon Of Gas Every Wednesday (50 Gallons, Two Redemptions Per Day)")
    assert gas.card_category == "Shopping & Card-Linked Offers"
    assert item("How Are Hotels Paid When You Redeem Points, And For Elite Perks?").card_category == "Points, Awards & Transfers"


def test_dead_posts_penalized():
    assert item("[Dead] Citi 75K offer").score < item("Citi 75K offer").score


def test_name_matching_is_one_to_one_and_typed():
    fm = [{"name": "Capital One Venture X Business Card", "business": True},
          {"name": "Capital One Venture X Rewards Credit Card", "business": False}]
    d = {"name": "Capital One Venture X Business Up To 300,000 Points", "business": True}
    assert cards._match(d["name"], fm, True, set()) is fm[0]
    assert cards._match(d["name"], fm, True, {id(fm[0])}) is None


def test_offer_history_value_up_and_new():
    h = {"offers": {}, "rakuten": {}, "news": {}, "runs": []}
    o = [{"name": "Card A", "value": 1000, "offer": "60K"}]
    history.apply_offers(h, o)
    assert not o[0]["new_offer"]  # baseline run
    h["runs"].append((NOW - datetime.timedelta(hours=4)).isoformat())
    o2 = [{"name": "Card A", "value": 1300, "offer": "80K"}, {"name": "Card B", "value": 500, "offer": "$500"}]
    history.apply_offers(h, o2)
    assert o2[0]["value_up"] and o2[0]["prev_best"] == 1000 and o2[1]["new_offer"]


def test_rakuten_elevated():
    h = {"offers": {}, "rakuten": {"macys": {"rates": [["2026-11-01T00:00:00+00:00", 2.0], ["2026-11-02T00:00:00+00:00", 2.0]]}},
         "news": {}, "runs": ["x"]}
    r = [{"slug": "macys", "pct": 10.0}]
    history.apply_rakuten(h, r)
    assert r[0]["elevated"] and r[0]["usual"] == 2.0 and r[0]["max_seen"] == 10.0



# --- 2026-12-07: transfer bonuses, bank bonuses, BeFrugal, slug cache, one site = one source -------------------
import bonuses  # noqa: E402

FM_TRANSFER_HTML = """<h2>Current and Upcoming Transfer Bonuses</h2><table>
<tr><th>Transfer From</th><th>Transfer To</th><th>Details</th><th>Start Date</th><th>End Date</th></tr>
<tr><td>Chase Ultimate Rewards</td><td>Virgin Atlantic Flying Club</td><td><a href="https://fm/a">40% transfer bonus</a></td>
    <td>46343 11/17/26</td><td>46386 12/30/26</td></tr>
<tr><td>Rove Miles</td><td>Copa Airlines ConnectMiles</td><td><a href="https://fm/b">Up to 55% transfer bonus</a></td>
    <td>46352 11/26/26</td><td>46387 12/31/26</td></tr>
<tr><td>Capital One Miles</td><td>Qatar Privilege Club Avios</td><td>15% transfer bonus</td><td>11/15/26</td><td>12/14/26</td></tr>
<tr><td>Amex Membership Rewards</td><td>Hilton</td><td>30% transfer bonus</td><td>11/01/26</td><td>12/01/26</td></tr>
<tr><td>Citi ThankYou Rewards</td><td>Turkish Airlines Miles &amp; Smiles</td><td>25% transfer bonus</td><td>12/20/26</td><td>01/20/27</td></tr>
</table><h2>Expired Transfer Bonuses</h2><table>
<tr><th>Transfer From</th><th>Transfer To</th><th>Details</th><th>Start Date</th><th>End Date</th></tr>
<tr><td>Chase Ultimate Rewards</td><td>Virgin Atlantic Flying Club</td><td>40% transfer bonus</td><td>05/01/25</td><td>05/31/25</td></tr>
<tr><td>Chase Ultimate Rewards</td><td>Virgin Atlantic Flying Club</td><td>30% transfer bonus</td><td>05/01/24</td><td>05/31/24</td></tr>
<tr><td>Rove Miles</td><td>Copa Airlines ConnectMiles</td><td>40% transfer bonus</td><td>05/01/26</td><td>05/31/26</td></tr>
</table>"""


def test_fm_transfers_compared_with_past_pairs():
    rows, past = bonuses.parse_fm_transfers(FM_TRANSFER_HTML, today=datetime.date(2026, 12, 7))
    by = {r["to"]: r for r in rows}
    assert past == 3
    assert "Hilton" not in by, "a bonus that ended (Dec 1) but is still in FM's current table is dropped"
    v = by["Virgin Atlantic Flying Club"]
    assert v["pct"] == 40 and not v["record"] and v["past_best"] == 40 and v["past_count"] == 2 and v["end"] == "2026-12-30"
    c = by["Copa Airlines ConnectMiles"]
    assert c["record"] and c["up_to"] and c["pct"] == 55 and c["link"] == "https://fm/b"
    assert by["Qatar Privilege Club Avios"]["first_time"] and by["Qatar Privilege Club Avios"]["link"] == bonuses.FM_TRANSFER_URL
    assert rows[-1]["to"].startswith("Turkish") and rows[-1]["upcoming"], "upcoming bonuses sort after the running ones"
    assert rows[0]["to"].startswith("Qatar"), "running bonuses sort by end date (soonest first)"


DOC_BANK_HTML = """<article><h2>Best Checking Account Bonuses</h2>
<h3>Wells Fargo $500 Checking Bonus</h3><p><a href="https://bank/wf">Direct link to offer</a></p>
<p>Can be opened online. Requires $1,000 direct deposit.</p>
<ul><li><a href="https://doc/wf">Read our full post</a></li><li>Soft pull</li><li>No credit card funding</li>
<li>$1,000 direct deposit required</li></ul>
<h3><del>Old Bank $200</del></h3><p>gone</p>
<h3>Chase $900 Checking/Savings</h3><p><a href="https://bank/c1">Direct link to checking/savings combo offer</a> |
<a href="https://bank/c2">Direct link to checking with DD offer</a> Chase has two $900 offers.</p>
<h2>Best Saving Account Bonuses</h2>
<h3>Citi Up To $2,000 Bonus – No Direct Deposit Required</h3><p><a href="https://bank/citi">Direct link to offer</a></p>
<ul><li><a href="https://doc/citi">Read our full post</a></li><li>Hard pull</li><li>Direct deposit not required</li></ul>
<h2>Best State Specific Bonuses</h2>
<h3>Citizens Bank $1,800 Savings Bonuses – CT, DE, MA, MI, NH</h3><ul><li><a href="https://doc/cz">Read our full post</a></li></ul>
<h3>KeyPoint Credit Union $300 Checking – CA Only</h3><ul><li>Unknown if hard/soft pull</li></ul>
<h2>Recent Changes</h2><h3>Removed Eastern Bank $500 – MA, NH</h3></article>"""


def test_doc_bank_bonuses_parse():
    b = bonuses.parse_doc_bank(DOC_BANK_HTML)
    names = [x["name"] for x in b]
    assert len(b) == 5 and not any("Old Bank" in n or "Eastern" in n for n in names), names
    wf, chase, citi, cz, kp = b
    assert chase["note"] == "Chase has two $900 offers." and chase["offer_link"] == "https://bank/c1", chase["note"]
    assert wf["section"] == "checking" and wf["amount"] == 500 and wf["dd_required"] is True and wf["pull"] == "Soft"
    assert wf["link"] == "https://doc/wf" and wf["offer_link"] == "https://bank/wf" and wf["nationwide"]
    assert "Requires $1,000" in wf["note"] and "Direct link" not in wf["note"]
    assert wf["funding"] == "No credit card funding"
    assert citi["amount"] == 2000 and citi["dd_required"] is False and citi["pull"] == "Hard" and citi["states"] == []
    assert cz["states"] == ["CT", "DE", "MA", "MI", "NH"] and not cz["nationwide"] and cz["section"] == "state"
    assert kp["states"] == ["CA"] and kp["pull"] is None and kp["link"] == bonuses.DOC_BANK_URL
    assert [x["rank"] for x in b] == [1, 2, 3, 4, 5]
    # state codes anywhere in the name; "In Branch" / "or DC" / "U.S." must not read as states
    assert bonuses._states("Truist $500 AL, AR, GA or DC In Branch") == ["AL", "AR", "GA", "DC"]
    assert bonuses._states("Fulton Bank $300 – DE, MD – Direct Deposit Not Required") == ["DE", "MD"]
    assert bonuses._states("U.S. Bank $450") == [] and bonuses._states("PNC $200/$400") == []


def test_portal_titles():
    bf = cards.parse_befrugal_title
    assert bf("Old Navy 9.1% Cash Back + 10  Coupons, Promo Codes & Deals", "Old Navy") == ("Old Navy", "9.1%")
    assert bf("Macy's 8.0% Cash Back + 234  Coupons", "Macy's") == ("Macy's", "8%")
    assert bf("Nordstrom Rack Cash Back + 4  Coupons, Promo Codes & Deals", "Nordstrom Rack") is None  # carried, no rate
    assert bf("Nordstrom Deals And Specials", "Nordstrom Rack") is False      # redirected to another store
    assert bf("Nordstrom 5% Cash Back + 2 Coupons", "Nordstrom Rack") is False  # sister store
    assert bf("Gap 9.1% Cash Back", "Gap Factory") is False
    assert bf("Columbia 6% Cash Back + 3 Coupons", "Columbia Sportswear") == ("Columbia", "6%")
    rk = cards.parse_rakuten_title
    assert rk("Old Navy Coupons, Promo Codes & 2% Cash Back - December 2026 | Rakuten", "Old Navy") == ("Old Navy", "2%")
    assert rk("Rakuten: Shop. Get Cash Back. Repeat.", "J.Crew Factory") is False
    assert rk("Saks Coupons & No Cash Back - December 2026 | Rakuten", "Saks Fifth Avenue") == ("Saks", "No")


def _fake_portal(pages):
    def fake(url, *a, **k):
        v = pages.get(url, (200, "<title>Rakuten: Shop. Get Cash Back. Repeat.</title>"))
        return v if isinstance(v, tuple) else (200, f"<title>{v}</title>")
    return fake


def test_portal_cache_survives_throttling_and_loose_guesses():
    orig = cards.fetch_head_status
    R = "https://www.rakuten.com/shop/{}"
    try:
        # 1) the real page fails (busy): the first-word guess finds the sister store; used, never cached
        cards.fetch_head_status = _fake_portal({R.format("jcrew"): "J.Crew Coupons, Promo Codes & 2% Cash Back | Rakuten"})
        cache = {}
        r = cards.portal_rates("rakuten", ["J.Crew Factory"], cache=cache, workers=1)
        assert r and r[0]["slug"] == "jcrew" and "J.Crew Factory" not in cache
        # 2) a 429 leaves the cache entry alone and skips the store for this run
        cache = {"Gap": {"slug": "gap", "checked": "2026-12-01T00:00:00+00:00"}}
        cards.fetch_head_status = _fake_portal({R.format("gap"): (429, None)})
        assert cards.portal_rates("rakuten", ["Gap"], cache=cache, workers=1) == []
        assert cache["Gap"]["slug"] == "gap"
        # 3) misses are only skipped after SLUG_MISSES_TO_SKIP runs in a row
        cards.fetch_head_status = _fake_portal({})
        cache = {}
        for n in range(1, cards.SLUG_MISSES_TO_SKIP + 1):
            cards.portal_rates("rakuten", ["Zzz Store"], cache=cache, workers=1)
            assert cache["Zzz Store"]["misses"] == n
        calls = []
        cards.fetch_head_status = lambda url, *a, **k: calls.append(url) or (200, "")
        cards.portal_rates("rakuten", ["Zzz Store"], cache=cache, workers=1)
        assert not calls, "a store missing on 3 runs in a row is not fetched again until the retry date"
        # 4) a cached slug is tried first: one request per store
        cache = {"Gap": {"slug": "gap", "checked": "x"}}
        calls.clear()
        cards.fetch_head_status = lambda url, *a, **k: calls.append(url) or (200, "<title>Gap Coupons & 3% Cash Back</title>")
        r = cards.portal_rates("rakuten", ["Gap"], cache=cache, workers=1)
        assert calls == [R.format("gap")] and r[0]["pct"] == 3.0
    finally:
        cards.fetch_head_status = orig


def test_title_tag_with_attributes():
    # 2026-12-16: Rakuten switched to <title data-next-head=""> and the live site showed no Rakuten rates
    assert cards._title('<head><title data-next-head="">Gap Coupons, Promo Codes &amp; 2% Cash Back | Rakuten</title>') \
        == "Gap Coupons, Promo Codes & 2% Cash Back | Rakuten"
    assert cards._title("<title>Plain</title>") == "Plain" and cards._title("<titles>x</titles>") == ""


def test_portal_layout_change_does_not_mark_stores_as_gone():
    orig = cards.fetch_head_status
    names = [f"Store{chr(97 + i)}{chr(97 + i)}" for i in range(12)]
    good = {n: {"slug": n.lower(), "checked": "x"} for n in names}
    try:
        cards.fetch_head_status = lambda url, *a, **k: (200, "<title>something else entirely</title>")
        cache = {k: dict(v) for k, v in good.items()}
        assert cards.portal_rates("rakuten", names, cache=cache, workers=1) == []
        assert cache == good, "every known page failing at once is the portal's change, not 12 stores leaving"
        cache = {n: {"slug": "", "checked": "x", "misses": 2} for n in names}
        cards.portal_rates("rakuten", names, cache=cache, workers=1)
        assert all(v["misses"] == 2 for v in cache.values()), "nothing found at all: misses aren't counted"
        # one store really leaving is still recorded
        cards.fetch_head_status = lambda url, *a, **k: (200, "<title>Rakuten: Shop. Get Cash Back. Repeat.</title>") \
            if "storeaa" in url else (200, f"<title>{url.rsplit('/', 1)[1].title()} Coupons & 2% Cash Back</title>")
        cache = {k: dict(v) for k, v in good.items()}
        r = cards.portal_rates("rakuten", names, cache=cache, workers=1)
        assert len(r) == 11 and cache["Storeaa"]["slug"] == "" and cache["Storebb"]["slug"] == "storebb"
    finally:
        cards.fetch_head_status = orig


def test_compare_portals_picks_best():
    rk = [{"store": "Old Navy", "query": "Old Navy", "slug": "oldnavy", "rate": "2%", "pct": 2.0, "url": "r", "elevated": True}]
    bf = [{"store": "Old Navy", "query": "Old Navy", "slug": "oldnavy", "rate": "9.1%", "pct": 9.1, "url": "b"},
          {"store": "kate spade", "query": "Kate Spade", "slug": "katespade", "rate": "25%", "pct": 25.0, "url": "b2"}]
    rows = cards.compare_portals({"rakuten": rk, "befrugal": bf})
    assert [r["store"] for r in rows] == ["kate spade", "Old Navy"]
    on = rows[1]
    assert on["best"] == "BeFrugal" and on["best_pct"] == 9.1 and on["rakuten"]["rate"] == "2%" and on["elevated"]
    assert rows[0].get("rakuten") is None and rows[0]["best"] == "BeFrugal"
    none = cards.compare_portals({"rakuten": [{"store": "Saks", "query": "Saks", "slug": "s", "rate": "None", "pct": 0.0, "url": "u"}]})
    assert none[0]["best"] is None


def test_one_site_counts_once_for_multi_source_bonus():
    same = item("Amex Offers: Spend $100 at Saks, get $20 back", source="Doctor of Credit")
    same.sources = ["Doctor of Credit", "Doctor of Credit (Amex Offers)", "Slickdeals: amex offer", "Slickdeals: credit card"]
    same.reasons = []
    news.score(same)
    assert "Found on 2 sites" in same.reasons, same.reasons
    two = item("Amex Offers: Spend $100 at Saks, get $20 back", source="Doctor of Credit")
    two.sources, two.reasons = ["Doctor of Credit", "Doctor of Credit (Cards)"], []
    news.score(two)
    assert not any(r.startswith("Found on") for r in two.reasons), two.reasons


def test_bank_history_new_and_amount_up():
    h = {"offers": {}, "rakuten": {}, "news": {}, "runs": []}
    b1 = [{"name": "Chase $900", "link": "https://doc/chase", "amount": 900}]
    history.apply_bank(h, b1)
    assert not b1[0]["is_new"], "nothing is new on the baseline run"
    h["runs"].append((NOW - datetime.timedelta(hours=8)).isoformat())
    h["bank"]["https://doc/chase"]["first"] = h["runs"][0]
    b2 = [{"name": "Chase $1,000", "link": "https://doc/chase", "amount": 1000},
          {"name": "SoFi $300", "link": "https://doc/sofi", "amount": 300}]
    history.apply_bank(h, b2)
    assert b2[0]["amount_up"] and b2[0]["prev_amount"] == 900 and not b2[0]["is_new"]
    assert b2[1]["is_new"] and not b2[1]["amount_up"]
    h2 = {"offers": {}, "rakuten": {}, "news": {}, "runs": ["2026-11-01T00:00:00+00:00", "2026-11-02T00:00:00+00:00"]}
    b3 = [{"name": "SoFi $300", "link": "https://doc/sofi", "amount": 300}]
    history.apply_bank(h2, b3)
    assert not b3[0]["is_new"], "the first run that tracks bank bonuses is their baseline, even with older runs"
    b4 = [{"name": "Citi $325", "link": "https://doc/citi", "amount": 325},
          {"name": "Citi Up To $2,000", "link": "https://doc/citi", "amount": 2000}]
    h3 = {"offers": {}, "rakuten": {}, "news": {}, "runs": ["2026-11-01T00:00:00+00:00"]}
    history.apply_bank(h3, b4)
    assert not any(x["is_new"] for x in b4), "two entries sharing one post are tracked separately, both baseline"
    assert set(h3["bank"]) == {"https://doc/citi", "https://doc/citi#2"}


def test_old_posts_from_a_new_feed_are_not_new():
    h = {"offers": {}, "rakuten": {}, "news": {}, "runs": ["2026-11-01T00:00:00+00:00", "2026-11-02T00:00:00+00:00"]}
    old = Item(title="Old post", link="https://x/old", source="New Feed", published="x", age_days=6)
    fresh = Item(title="Fresh post", link="https://x/fresh", source="New Feed", published="x", age_days=0.2)
    history.apply_news(h, [old, fresh])
    assert not old.is_new and fresh.is_new

if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn()
                print("ok  ", name)
            except AssertionError as e:
                fails += 1
                print("FAIL", name, e)
    sys.exit(1 if fails else 0)
