"""Regression tests for Card Scout's logic. Run: python tests/test_cards.py"""
import datetime
import json
import os
import sys
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import bonuses  # noqa: E402
import card_scout  # noqa: E402
import cards  # noqa: E402
import changes  # noqa: E402
import feeds  # noqa: E402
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


def test_news_categories_from_real_titles():
    for title, cat in {
        "[Targeted] Bank of America $1,000 Savings Bonus": "Bank & Brokerage Bonuses",  # "Targeted" isn't the store Target
        "CIT Bank .85% APY Boost For 6 Months – New & Existing Customers (Code BOOST60) [4.6% Total APY]": "Bank & Brokerage Bonuses",
        "Alliant Credit Union $100-$350 Checking Bonus": "Bank & Brokerage Bonuses",
        "World of Hyatt Credit Card welcome offer: Up to 45K bonus points": "Sign-up Bonuses",
        "(Repost) Citi Strata Elite Signup Bonus: 75,000 Points + $300 Rakuten Cashback": "Sign-up Bonuses",
        "Hilton American Express card offers worth up to 200,000 bonus points": "Sign-up Bonuses",
        "ShopBack Shopping Portal $30 Signup Bonus & More Deals": "Shopping & Card-Linked Offers",
        "Target Circle Card: $50 off $50": "Shopping & Card-Linked Offers",
        "Q1 2027 5% Quarterly Categories: Activate Now": "Shopping & Card-Linked Offers",
        "Amex Offers: Spend $100 at Nordstrom, get $20 back": "Shopping & Card-Linked Offers",
    }.items():
        assert item(title).card_category == cat, (title, item(title).card_category)


def test_news_end_dates():
    posted = datetime.date(2026, 12, 18)
    for title, end in {
        "U.S. Bank Smartly Checking Up to $450 Bonus – Ends 6/1/27": "2027-06-01",
        "[Targeted] Delta Shopping Portal: Spend $50 & Get 500 Bonus Miles (12/17-12/23)": "2026-12-23",
        "Chase Offers: 10% back through January 5": "2027-01-05",  # no year: the next January
        "Amex Offer ends Dec 31, 2026": "2026-12-31",
        "Ending Soon! Chase Sapphire Reserve for Business 200K": "", "Wait 1/2 months between cards": "", "Ends 13/45": "",
        "How I saved until May 2025 on 5/24 rules": "", "Getting through 5/24 with business cards": "", "Offer through 5/25": "2027-05-25",
    }.items():
        assert news.end_date(title, posted) == end, (title, news.end_date(title, posted))
    us = cards.today_us()
    past, soon = (f"Chase Offers: $10 back, ends {d.month}/{d.day}/{d.year}" for d in (us - datetime.timedelta(days=1), us))
    kept = news.process([Item(title=t, link="https://x/" + str(n), source="S") for n, t in enumerate((past, soon))])
    assert [i.title for i in kept] == [soon], "dropped the day after its end date, not on it"


def test_ended_bank_bonuses_are_dropped():
    page = ("<article><h2>Best Checking Bonuses</h2><h3>Chase $900</h3><p>Two offers (Valid through 1/27/27).</p><ul><li>Soft pull</li></ul>"
            "<h3>Axos $200</h3><p>Must be incorporated after 6/01/2020</p><h3>Old Bank $300</h3><p>Offer ends 12/1/26.</p></article>")
    rows = bonuses.parse_doc_bank(page)
    assert [b["expires"] for b in rows] == ["2027-01-27", None, "2026-12-01"], rows
    assert [b["name"] for b in bonuses.still_open(rows, datetime.date(2026, 12, 19))] == ["Chase $900", "Axos $200"]
    assert len(bonuses.still_open(rows, datetime.date(2026, 12, 1))) == 3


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


# --- 2026-12-16: Frequent Miler's terms, ended offers, Rakuten's card bonuses, ranking ---------------------------
def _t(terms, fee="No Annual Fee"):
    t = cards.parse_terms(terms, fee)
    return t["spend"], t["months"], t["spend_full"], t["months_full"]


def test_fm_terms_spend_and_period():
    assert _t("Earn $750 ( *awarded as 75,000 points ) after $6k spend in the first 3 months.") == (6000, 3, None, None)
    assert _t("Get 75K bonus points and a $99 Companion Fare (plus taxes and fees from $23) after spending $3K in the first 90 days.") \
        == (3000, 3, None, None)
    assert _t("$200 cash back after spending $1.5K in first six months. Note: $200 is awarded as 20,000 points.") == (1500, 6, None, None)
    assert _t("150K miles after $40K spend in first 4 months + additional 150K miles & $1K Capital One Business Travel credit "
              "after $120K total spend within first 4 months") == (40000, 4, 120000, 4)
    assert _t("Earn a $2K cash bonus when you spend $30K in the first 3 months + earn an additional $2K bonus for every $500K "
              "spent within the first year") == (30000, 3, None, None)
    assert _t("$200 after $1K spend in the first 90 days + 6% back in quarterly category of your choice (up to $2,500 spend/qtr) "
              "for the first year") == (1000, 3, None, None)
    assert _t("45K points after $1K spend in first 90 days + 45K points after spending $500 at Wyndham properties in the first "
              "180 days.") == (1000, 3, None, None)
    assert _t("25K miles after $2K spend within 90 days of account opening + 15K miles after $6K spend in first year") == (2000, 3, 6000, 12)
    assert _t("Earn 3 Free Night Awards after spending $3K on eligible purchases within 3 months of account opening. Special Offer "
              "through 6/30/2027: Get up to $100 in statement credits after spending $500 on eligible airline purchases.") == (3000, 3, None, None)
    assert _t("50K points after spending $3K by 3/31/27") == (3000, None, None, None)
    assert _t("$100 Bilt Cash when you apply & are approved") == (None, None, None, None)


def test_fm_terms_fee_end_date_and_no_offer():
    t = cards.parse_terms("Limited Time Offer: Earn 70K bonus points plus a free night reward after you spend $2K in purchases on "
                          "the card in the first 6 months. (Offer Expires 1/13/2027)", "No Annual Fee")
    assert t["annual_fee"] == 0 and not t["fee_waived"] and t["expires"] == "2027-01-13" and t["limited"]
    w = cards.parse_terms("80K miles after $2,000 spend in first 3 months", "$0 introductory annual fee for the first year, then $99")
    assert w["annual_fee"] == 99 and w["fee_waived"] and w["expires"] is None and not w["limited"]
    assert cards.parse_terms("x", "$1,095 Annual Fee")["annual_fee"] == 1095 and cards.parse_terms("x", "")["annual_fee"] is None
    for none in ("None", "No Welcome Offer", "Currently no welcome offer", "This card doesn't currently offer a welcome bonus",
                 "There is currently no welcome offer", "This card no longer offers a welcome offer", "Waitlist Only"):
        assert cards.parse_terms(none)["no_offer"], none
    assert not cards.parse_terms("$150 statement credit after first purchase in first 90 days")["no_offer"]


FM_PAGE = """<table><tr><td><div class="BOtmo"><strong><a href="/AmxHilton/#Goto">Hilton Honors American Express Card</a></strong>
<br/>70K Points + free night certificate<br/><div class="BOfyv"><span><a>ⓘ $725 1st Yr Value Estimate</a></span></div></div></td></tr>
<tr><td><div class="BOtmo"><strong><a href="/old/">Old Offer Card</a></strong><br/>90K points<div class="BOfyv">ⓘ $900 1st Yr Value Estimate</div></div></td></tr>
</table><table><tr><td></td></tr></table>
<div class="BObox"><div class="BOhd"><a>Hilton Honors American Express Card</a></div><div class="BOmo">Limited Time Offer: Earn 70K bonus points
after you spend $2K in purchases on the card in the first 6 months. <a>Rates &amp; Fees</a><br/>(Offer Expires 1/13/2027)<strong>No Annual Fee</strong></div></div>
<div class="BObox"><div class="BOhd"><a>Old Offer Card</a></div><div class="BOmo">90K after $4K spend in the first 3 months
(Offer Expires 12/14/2026)<strong>$95 Annual Fee</strong></div><div class="BOline"><strong>Recent better offer: </strong>None</div></div>"""
DAY = datetime.date(2026, 12, 16)


def test_fm_detail_boxes_join_the_table_and_ended_offers_drop():
    fm = cards.parse_fm(FM_PAGE)
    assert [f["name"] for f in fm] == ["Hilton Honors American Express Card", "Old Offer Card"]
    h = fm[0]["terms"]
    assert (h["spend"], h["months"], h["annual_fee"], h["expires"]) == (2000, 6, 0, "2027-01-13") and "Rates" not in h["terms"]
    ranked, ended = cards.rank_offers(fm, [], today=DAY)
    assert [o["name"] for o in ranked] == ["Hilton Honors American Express Card"] and ended == ["Old Offer Card"]
    o = ranked[0]
    assert o["elevated"] and o["annual_fee"] == 0 and o["spend"] == 2000 and o["expires"] == "2027-01-13"
    same_day, _ = cards.rank_offers(cards.parse_fm(FM_PAGE), [], today=datetime.date(2026, 12, 14))
    assert len(same_day) == 2, "an offer is still open on its last day"


DOC_PAGE = """<article><h2>Personal Cards</h2><h3><span id="sw">Chase Southwest 80,000 – 90,000 Points</span></h3>
<p>Plus card ($99 fee) 80,000 points after spending $1,000. The Priority card has 90,000 points after spending $3,000. Valid through 12/2/26.</p>
<h3><span id="at">Bank of America Alaska Atmos Ascent – 80,000</span></h3><p>80,000 points after spending $5,000. $95 annual fee.</p></article>"""


def test_doc_offer_past_its_stated_date_is_dropped():
    doc = cards.parse_doc(DOC_PAGE)
    assert doc[0]["expires"] == "2026-12-02" and doc[1]["expires"] is None
    ranked, ended = cards.rank_offers([], doc, today=DAY)
    assert [o["name"] for o in ranked] == ["Bank of America Alaska Atmos Ascent – 80,000"] and "Southwest" in ended[0]
    assert len(cards.rank_offers([], doc, today=datetime.date(2026, 12, 2))[0]) == 2


def _fm_card(name, value, terms, fee="No Annual Fee", business=False):
    return {"name": name, "offer": "x", "fm_value": value, "business": business, "targeted": False, "variable": False,
            "details": "", "link": "l", "terms": cards.parse_terms(terms, fee) | {"recent_better": ""}}


def _doc_pick(name, **kw):
    return {"name": name, "section": "", "text": "", "spend": None, "months": None, "annual_fee": None, "fee_waived": False,
            "points": None, "cash": None, "elevated": False, "targeted": False, "business": False, "link": "d", "expires": None} | kw


def test_fm_terms_win_over_doc_for_the_offer_shown():
    fm = [_fm_card("Ink Business Unlimited® Credit Card", 1074, "Earn $750 after $6k spend in the first 3 months.", business=True)]
    doc = [_doc_pick("Chase Ink Unlimited Business – 100,000 Points", spend=8000, months=4, business=True)]
    doc[0]["name"] = "Ink Business Unlimited – 100,000 Points"
    o = cards.rank_offers(fm, doc, today=DAY)[0][0]
    assert o["doc_pick"] and o["spend"] == 6000 and o["months"] == 3, "Doctor of Credit's $8,000 belongs to another offer"


def test_rakuten_card_bonus_is_added_once_and_up_to_is_not_counted():
    fm = [_fm_card("Bank of America® Travel Rewards credit card", 234, "25K after $1K spend in the first 90 days"),
          _fm_card("Bank of America® Business Advantage Travel Rewards World Mastercard® credit card", 300, "50K after $5K spend", business=True),
          _fm_card("Citi Strata℠ Card", 200, "20,000 points after $1,000 spend in the first 3 months"),
          _fm_card("Citi Strata Premier℠ Card", 700, "60,000 points after $4,000 spend in the first 3 months"),
          _fm_card("Chase Freedom Unlimited®", 296, "Earn $200 after spending $500 in the first 3 months")]
    b = lambda card, amount, up_to=False: {"portal": "Rakuten", "card": card, "amount": amount, "up_to": up_to, "url": "u", "slug": card}  # noqa: E731
    extra = [b("Bank of America Travel Rewards credit card", 300), b("Citi Strata Card", 225), b("Chase Freedom Unlimited", 100, True)]
    doc = [_doc_pick("Rakuten, Extra $200-$425 On Bank of America Cards", targeted=True)]
    by = {o["name"]: o for o in cards.rank_offers(fm, doc, extra, today=DAY)[0]}
    boa = by["Bank of America® Travel Rewards credit card"]
    assert boa["value"] == 534 and boa["base_value"] == 234 and boa["doc_pick"], boa
    assert by["Bank of America® Business Advantage Travel Rewards World Mastercard® credit card"]["portal"] is None
    assert by["Citi Strata℠ Card"]["value"] == 425 and by["Citi Strata Premier℠ Card"]["portal"] is None
    assert by["Chase Freedom Unlimited®"]["value"] == 296 and by["Chase Freedom Unlimited®"]["portal"]["amount"] == 100
    assert not any(n.startswith("Rakuten") for n in by), "the pick moves to the cards it's about"
    assert any(o["name"].startswith("Rakuten") for o in cards.rank_offers(fm, doc, [], today=DAY)[0]), "kept when no card has a bonus"
    # a portal bonus appearing isn't "Value up"
    h = {"offers": {boa["name"]: {"first": "x", "values": [["x", 234]]}}, "rakuten": {}, "news": {}, "runs": ["x"]}
    history.apply_offers(h, [boa])
    assert not boa["value_up"] and h["offers"][boa["name"]]["values"] == [["x", 234]]


def test_rakuten_card_pages():
    orig = cards.fetch_head_status
    T = {"bofatravelrewardscreditcard": "Bank of America® Travel Rewards Credit Card Coupons, Promo Codes &amp; $300 Cash Back - December 2026 | Rakuten",
         "chasefreedomunlimited": "Chase Freedom Unlimited® Coupons, Promo Codes &amp; Up to $100 Cash Back - December 2026 | Rakuten",
         "chaseinkbusinesscash": "Chase Ink Business Cash® Credit Card Coupons, Promo Codes &amp; $100 Cash Back - December 2026 | Rakuten",
         "citistratacard": "Citi Strata® Card Coupons, Promo Codes &amp; No Cash Back - December 2026 | Rakuten"}
    try:
        cards.fetch_head_status = lambda url, *a, **k: (
            200, f"<title data-next-head=\"\">{T.get(url.rsplit('/', 1)[1], 'Rakuten: Shop. Get Cash Back. Repeat.')}</title>")
        rows, pages = cards.rakuten_card_bonuses(workers=1, pause=0)
        assert pages == len(cards.RAKUTEN_CARDS)
        assert {r["slug"]: (r["amount"], r["up_to"]) for r in rows} == {
            "bofatravelrewardscreditcard": (300, False), "chasefreedomunlimited": (100, True), "chaseinkbusinesscash": (100, False)}
        # the generic page once, then the real one
        seen = set()
        def busy(url, *a, **k):
            slug = url.rsplit("/", 1)[1]
            first, _ = slug not in seen, seen.add(slug)
            return 200, f"<title>{'Rakuten: Shop. Get Cash Back. Repeat.' if first else T.get(slug, 'Rakuten: Shop.')}</title>"
        cards.fetch_head_status = busy
        assert len(cards.rakuten_card_bonuses(workers=1, pause=0)[0]) == 3
        cards.fetch_head_status = lambda url, *a, **k: (0, None)
        assert cards.rakuten_card_bonuses(workers=1, pause=0) == ([], 0)
    finally:
        cards.fetch_head_status = orig


def test_rakuten_title_from_page_data():
    """2026-12-17: every page's <title> went generic; the store's own title moved into the page data."""
    generic = '<head><title data-next-head="">Rakuten: Shop. Get Cash Back. Repeat.</title></head><body>' + "x" * 50000
    page = lambda t: generic + '{"itemData":{"metakeywords_text":"a","metatitle_text":"' + t + '","x":1}}'  # noqa: E731
    title = cards._rakuten_title(page("Levi\\u0027s Coupons, Promo Codes \\u0026 3.5% Cash Back - December 2026 | Rakuten"))
    assert cards.parse_rakuten_title(title, "Levi's") == ("Levi's", "3.5%"), title
    assert cards.parse_rakuten_title(cards._rakuten_title(page("Nordstrom Coupons, Promo Codes & No Cash Back - December 2026 | Rakuten")),
                                     "Nordstrom") == ("Nordstrom", "No")
    assert cards.parse_rakuten_title(cards._rakuten_title(generic), "Gap") is False
    # the old layout still works, and stops reading at </title>
    old = "<title>Gap Coupons, Promo Codes &amp; 2% Cash Back - November 2026 | Rakuten</title>"
    assert cards.parse_rakuten_title(cards._rakuten_title(old), "Gap") == ("Gap", "2%")
    assert cards._rakuten_done(bytearray(old.encode()), 0)
    # reading goes on past the generic title, and stops once the whole store title is in (even split across chunks)
    raw = page("Gap Coupons, Promo Codes & 2% Cash Back - December 2026 | Rakuten").encode()
    cut = raw.index(b"Promo Codes")
    assert not cards._rakuten_done(bytearray(raw[:cut]), 0) and cards._rakuten_done(bytearray(raw), cut)


def test_flags_cannot_outweigh_value():
    fm = [_fm_card("Small Card", 179, "$200 after $1K spend in the first 90 days"),
          _fm_card("Hilton Honors American Express Card", 725, "Limited Time Offer: 70K after $2K spend in the first 6 months")]
    doc = [_doc_pick("Small Card $200", elevated=True)]
    ranked = cards.rank_offers(fm, doc, today=DAY)[0]
    assert [o["name"] for o in ranked] == ["Hilton Honors American Express Card", "Small Card"]


def test_offer_history_value_up_and_new():
    h = {"offers": {}, "rakuten": {}, "news": {}, "runs": []}
    o = [{"name": "Card A", "value": 1000, "offer": "60K"}]
    history.apply_offers(h, o)
    assert not o[0]["new_offer"]  # baseline run
    h["runs"].append((NOW - datetime.timedelta(hours=4)).isoformat())
    h["baseline"] = h["runs"][0]  # NOW is fixed in a test; a real second run is later than the first
    o2 = [{"name": "Card A", "value": 1300, "offer": "80K"}, {"name": "Card B", "value": 500, "offer": "$500"}]
    history.apply_offers(h, o2)
    assert o2[0]["value_up"] and o2[0]["prev_best"] == 1000 and o2[1]["new_offer"]


def test_badges_outlast_one_build_and_then_expire():
    ago = lambda **k: (NOW - datetime.timedelta(**k)).isoformat()  # noqa: E731
    run = lambda h, v: history.apply_offers(h, [o := {"name": "A", "value": v}]) or o  # noqa: E731
    seen = lambda up: {"offers": {"A": {"first": ago(days=30), "values": [[ago(days=30), 1000], [up, 1300]]}},  # noqa: E731
                       "rakuten": {}, "news": {}, "runs": [ago(days=30), ago(hours=4)]}
    o = run(seen(ago(days=2)), 1300)
    assert o["value_up"] and o["prev_best"] == 1000, "still up two days and several builds later"
    assert not run(seen(ago(days=9)), 1300)["value_up"], "old news after a week"
    assert not run(seen(ago(days=2)), 1200)["value_up"], "it came back down"
    h = seen(ago(days=2))
    h["offers"]["A"]["first"] = ago(days=3)
    assert run(h, 1300)["new_offer"]
    h = {"offers": {}, "rakuten": {}, "news": {}, "runs": [ago(days=30)],
         "bank": {"https://doc/c": {"first": ago(days=20), "amounts": [900]}}}
    history.apply_bank(h, [b := {"name": "C", "link": "https://doc/c", "amount": 1000}])
    assert b["amount_up"] and b["prev_amount"] == 900
    history.apply_bank(h, [b := {"name": "C", "link": "https://doc/c", "amount": 1000}])
    assert b["amount_up"] and b["prev_amount"] == 900, "the next build keeps it"
    h["bank"]["https://doc/c"]["changed"] = ago(days=8)
    history.apply_bank(h, [b := {"name": "C", "link": "https://doc/c", "amount": 1000}])
    assert not b["amount_up"]
    n = {"offers": {}, "rakuten": {}, "news": {"https://x/a": {"first": ago(hours=10), "last": ago(hours=4)}},
         "runs": [ago(days=30), ago(hours=4)]}
    it = Item(title="t", link="https://x/a", source="S", published="x", age_days=0.5)
    history.apply_news(n, [it])
    assert it.is_new, "first seen two builds ago, still within a day"


def test_what_changed():
    today = datetime.date(2026, 12, 19)
    t = lambda d: f"2026-12-{d:02}T09:00:00+00:00"  # noqa: E731
    h = {"runs": ["2026-11-18T18:00:00+00:00", t(18)], "baseline": "2026-11-18T18:00:00+00:00", "offers": {
        "Hyatt": {"first": "2026-11-18T18:00:00+00:00", "values": [["2026-11-18T18:00:00+00:00", 785], [t(17), 307]], "last": t(19),
                  "offer": "30K", "offer_was": "60K", "offer_changed": t(17)},
        "Tiny": {"first": "2026-11-18T18:00:00+00:00", "values": [["2026-11-18T18:00:00+00:00", 1000], [t(17), 1020]], "last": t(19)},
        "Glitch": {"first": "2026-11-18T18:00:00+00:00", "values": [["2026-11-18T18:00:00+00:00", 700], [t(16), 0], ["2026-12-16T13:00:00+00:00", 700]], "last": t(19)},
        "Gone": {"first": "2026-11-18T18:00:00+00:00", "values": [["2026-11-18T18:00:00+00:00", 500]], "last": t(15), "offer": "50K"},
        "Rakuten, Extra $200-$425 On Bank of America Cards": {"first": t(14), "values": [[t(14), 425]], "last": t(16)},
        "Fresh": {"first": t(18), "values": [[t(18), 400]], "last": t(19), "offer": "$400"}},
        "cardbonus": {"citidoublecashcard": {"rates": [[t(16), 225.0], [t(19), 255.0]]}}}
    h["offers"]["Doc only $500"] = {"first": "2026-11-18T18:00:00+00:00", "values": [["2026-11-18T18:00:00+00:00", 0], [t(19), 500]], "last": t(19)}
    offers = [{"name": n, "link": "l", "business": False} for n in ("Hyatt", "Tiny", "Glitch", "Fresh")]
    offers.append({"name": "Doc only $500", "link": "l", "business": False, "value_is_estimate": True})  # our reader improved
    bank = [{"name": "Chase $500", "link": "b", "amount": 500, "is_new": False, "amount_up": True, "prev_amount": 300, "changed": t(18), "first_seen": t(8)}]
    tr = [{"from": "Chase", "to": "Virgin", "pct": 40, "details": "40%", "start": "2026-12-10", "link": "t", "reasons": ["Ties"]},
          {"from": "Citi", "to": "Avianca", "pct": 25, "details": "25%", "start": "2026-12-25", "link": "t", "reasons": []}]
    ev = changes.build(h, offers, bank, tr, today=today)
    assert [(e["date"][-2:], e["kind"], e["name"]) for e in ev] == [
        ("19", "better", "Citi Double Cash Card"), ("18", "new", "Fresh"), ("18", "better", "Chase $500"), ("17", "worse", "Hyatt"),
        ("15", "ended", "Gone"), ("10", "new", "Chase → Virgin")], ev
    hyatt = next(e for e in ev if e["name"] == "Hyatt")
    assert (hyatt["was"], hyatt["now"]) == (785, 307) and "60K" in hyatt["detail"] and "30K" in hyatt["detail"]


def test_page_json_cannot_leave_its_script_tag():
    data = {"t": "</script><script>alert(1)</script> <!--<script> 5 < 6"}
    out = card_scout.page_json(data)
    assert "<" not in out and json.loads(out) == data


def test_doc_amount_only_in_the_title():
    h = lambda t, b="Might need to join a foundation.": f"<h3>{t}</h3><p>{b}</p>"  # noqa: E731
    doc = cards.parse_doc("<article><h2>Personal Cards</h2>" + h("Northwest Federal Credit Union $500") + h("American Express Delta – Up To 125,000")
                          + h("Navy Federal (NFCU) Flagship 40,000 & Amazon Prime") + h("Some Bank Card", "Requires $1,000 in spend.")
                          + h("More Regional Bonuses", "You can find more here.") + h("Chase Ink – $900", "x")
                          + h("Truist Premium Business Card: $1,000 Bonus After $15,000 In Spend [AL]", "Card also earns 2%.") + "</article>")
    assert [(d["cash"], d["points"]) for d in doc] == [(500, None), (None, None), (None, 40000), (None, None), (900, None), (1000, None)], doc
    assert doc[-1]["spend"] == 15000 and doc[3]["spend"] == 1000
    assert not any(d["name"].startswith("More") for d in doc)


def test_issuer():
    for name, bank in {"Hilton Honors American Express Card": "Amex", "Delta SkyMiles® Gold American Express Card": "Amex",
                       "Ink Business Unlimited® Credit Card": "Chase", "United Quest℠ Card": "Chase", "Marriott Bonvoy Bold® Credit Card": "Chase",
                       "Marriott Bonvoy Brilliant® American Express® Card": "Amex", "Citi® / AAdvantage® Globe™ Mastercard®": "Citi",
                       "Citizens Summit™ World Mastercard®": "Other", "Atmos™ Rewards Summit Visa Infinite® credit card": "Bank of America",
                       "avianca lifemiles American Express® Card": "Other", "USAA Cashback Rewards Plus American Express® Credit Card": "Other",
                       "U.S. Bank Altitude® Go Visa Signature® Card": "U.S. Bank", "Korean Air SKYPASS Visa issued by US Bank": "U.S. Bank",
                       "Wells Fargo Choice Privileges Mastercard": "Wells Fargo", "Discover it®": "Discover", "Bilt Blue Card": "Other",
                       "The Hawaiian Airlines® Business MasterCard® issued by Barclays": "Barclays", "Huntington Voice": "Other"}.items():
        assert cards.issuer(name) == bank, (name, cards.issuer(name))


def test_last_known_rates_while_a_portal_is_down():
    rates = [{"query": f"S{i}", "store": f"S{i}", "rate": "2%", "pct": 2.0, "url": "u", "slug": "s", "usual": 2} for i in range(100)]
    h, at = {}, (NOW - datetime.timedelta(days=1)).isoformat()
    assert history.last_known(h, "rakuten", rates, at) is None, "a normal read is remembered, not shown as old"
    for few in ([], rates[:10]):
        old = history.last_known(h, "rakuten", few, NOW.isoformat())
        assert old["read"] == at and len(old["rates"]) == 100, "an outage doesn't overwrite the last normal read"
    assert history.last_known(h, "rakuten", rates[:60], NOW.isoformat()) is None and len(h["last_good"]["rakuten"]["rates"]) == 60
    h["last_good"]["rakuten"]["read"] = (NOW - datetime.timedelta(days=8)).isoformat()
    assert history.last_known(h, "rakuten", [], NOW.isoformat()) is None, "too old to show"
    assert history.last_known({}, "rakuten", [], NOW.isoformat()) is None


def test_changes_use_us_dates_and_keep_new():
    assert changes._event("2026-12-20T01:30:00+00:00", "new", "offer", "A")["date"] == "2026-12-19", "8:30 pm Eastern"
    assert changes._event("2026-12-20T05:30:00+00:00", "new", "offer", "A")["date"] == "2026-12-20"
    assert changes._event("2026-12-20", "new", "transfer bonus", "A")["date"] == "2026-12-20", "a plain date stays as stated"
    h = {"runs": ["2026-11-18T18:00:00+00:00"], "offers": {"A": {"first": "2026-12-18T14:00:00+00:00", "last": "2026-12-19T09:00:00+00:00",
         "offer": "80K", "values": [["2026-12-18T14:00:00+00:00", 400], ["2026-12-18T20:00:00+00:00", 600]]}}}
    ev = changes.build(h, [{"name": "A", "link": "l", "business": False}], [], [], today=datetime.date(2026, 12, 19))
    assert [(e["kind"], e["was"], e["now"]) for e in ev] == [("new", None, 600)], ev


def test_feed_of_changes():
    ev = [changes._event("2026-12-17T20:48:00+00:00", "worse", "offer", "Hyatt & <Co>", was=785, now=307, detail="Was: 60K. Now: 30K", link="https://x/?a=1&b=2"),
          changes._event("2026-12-18", "new", "transfer bonus", "Chase → Virgin", detail="40% bonus", link="javascript:alert(1)"),
          changes._event("2026-12-15", "ended", "offer", "Gone", was=500)]
    xml = changes.feed(ev, "https://site/")
    ns = {"a": "http://www.w3.org/2005/Atom"}
    root = ET.fromstring(xml.encode("utf-8"))
    entries = root.findall("a:entry", ns)
    assert [e.find("a:title", ns).text for e in entries] == ["Worse: Hyatt & <Co> ($785 → $307)", "New: Chase → Virgin", "Ended: Gone (was $500)"]
    assert [e.find("a:link", ns).get("href") for e in entries] == ["https://x/?a=1&b=2", "https://site/#changes", "https://site/#changes"]
    ids = [e.find("a:id", ns).text for e in entries]
    assert len(set(ids)) == 3 and ids == [e.find("a:id", ns).text for e in ET.fromstring(changes.feed(ev, "https://site/").encode()).findall("a:entry", ns)]


def test_maintenance_page_is_not_a_feed():
    assert not feeds.is_feed(b"<!DOCTYPE html><html><head><title>Site is offline</title></head></html>")
    assert feeds.is_feed(b'<?xml version="1.0"?>\n<rss version="2.0"><channel></channel></rss>'), "no results is fine"
    assert feeds.is_feed(b'<?xml version="1.0"?><feed xmlns="http://www.w3.org/2005/Atom"></feed>')


def test_csv_cells():
    assert card_scout.csv_cell('=HYPERLINK("http://x")') == '\'=HYPERLINK("http://x")' and card_scout.csv_cell("-5% off") == "'-5% off"
    assert card_scout.csv_cell(-45) == -45 and card_scout.csv_cell(["MI", "OH"]) == "MI; OH" and card_scout.csv_cell(None) is None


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


def test_push_builds_reuse_fresh_portal_rates():
    ago = lambda m: (NOW - datetime.timedelta(minutes=m)).isoformat()  # noqa: E731
    live = {"portals_read": {"rakuten": ago(30), "befrugal": ago(200)}, "rakuten": [{"slug": "gap"}], "befrugal": [{"slug": "gap"}]}
    orig, env = card_scout.fetch, os.environ.pop("REUSE_PORTAL_MIN", None)
    try:
        card_scout.fetch = lambda *a, **k: json.dumps(live)
        assert card_scout.recent_portal_rates() == {}, "only when asked (scheduled builds always read)"
        os.environ["REUSE_PORTAL_MIN"] = "90"
        assert card_scout.recent_portal_rates() == {"rakuten": (live["portals_read"]["rakuten"], [{"slug": "gap"}])}
        live["rakuten"] = []  # nothing was read last time: read again
        assert card_scout.recent_portal_rates() == {}
        card_scout.fetch = lambda *a, **k: None
        assert card_scout.recent_portal_rates() == {}
    finally:
        card_scout.fetch = orig
        os.environ.pop("REUSE_PORTAL_MIN", None)
        if env is not None:
            os.environ["REUSE_PORTAL_MIN"] = env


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
    h["bank_baseline"] = h["runs"][0]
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
    tests, fails = [(n, f) for n, f in list(globals().items()) if n.startswith("test_")], 0
    for name, fn in tests:
        try:
            fn()
            print("ok  ", name)
        except Exception as e:  # noqa: BLE001 - a crash in one test shouldn't hide the others
            fails += 1
            print("FAIL", name, type(e).__name__, e)
    print(f"{len(tests) - fails} passed, {fails} failed")
    sys.exit(1 if fails else 0)
