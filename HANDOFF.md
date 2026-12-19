# Card Scout: handoff

**Written:** 2026-11-18 · **Updated:** 2026-12-19 (Rakuten reader for its new page layout; What changed tab, feed and CSVs; bank filter, sorting and My cards; badges that last a week; phone layout; §2b lists the page's features) · **Owner:** pjmerica · **Local path:** `C:\Users\pjmer\Documents\card-scout`
**Repo:** https://github.com/pjmerica/card-scout · **Live:** https://pjmerica.github.io/card-scout/

Everything you need to keep this running, change it, or extend it.

> **Read first: the owner's decisions**
> - **2026-11-18: runs until January 17, 2027, no keepalive.** Enforced by the `guard` job in `cards.yml` (`END_DATE`):
>   scheduled runs do nothing after that date, while manual runs and pushes still work. GitHub would also disable the schedule
>   60 days after the last commit. To extend, change `END_DATE` (ask the owner first).
> - **2026-11-18: cards stay separate from Deal Scout.** The only link is Deal Scout reading this site's `cards.json` for badges (§4b).
> - Deferred by the owner: parsing their own Amex/Chase offers (§8). Ask before starting.
> - Deal Scout's `HANDOFF.md` has the shared lessons (Windows, Shopify throttling, heredoc pitfalls) and `tools/shots.js`,
>   a real-browser check (headless Chrome) that screenshots **both** sites. Use it after any UI change.

---

## 1. What this is and where it came from

Card Scout ranks credit card **sign-up offers**, lists **card-linked shopping offers and card/points news**,
compares **cash-back portal rates** (Rakuten and BeFrugal) for clothing and department stores, and since 2026-12-07
lists **point transfer bonuses** and **bank account bonuses** (owner asked for "more sources for card deals and other things"). Until 2026-11-18 it was part of
**Deal Scout** (`Documents\deal-scout`, https://github.com/pjmerica/deal-scout), which now covers only Black Friday
product deals. The user asked for the card material to move to its own folder and repo. The sites link to each other.

What moved here from Deal Scout: `cards.py` (Frequent Miler, Doctor of Credit, Rakuten), the card news feeds,
the card Slickdeals searches, the card news scoring (formerly `scoring.score_card`), the Rakuten store list, the card
playbook, and the Credit cards / Cash back / Playbook tabs. Deal Scout's brand-sale cards no longer show Rakuten rates.

The user's interests: **clothing first** (card-linked offers at clothing and department stores rank higher),
Black Friday timing, and offers reachable with holiday spending.

---

## 2. Run, test, deploy

| Task | Command / place |
|---|---|
| Run locally | `py -X utf8 card_scout.py --open` (or `run_card_scout.bat`). Takes about 20 s |
| Tests | `py -X utf8 tests/test_cards.py` (43 logic tests; the last line is "43 passed, 0 failed") · `node tests/smoke.js site/index.html` (renders every tab and filter against fresh data, then clicks every tab, chip and button; fails on a throw, empty output, `undefined` or `NaN`) |
| Deploy | `.github/workflows/cards.yml`: on push to `main` (not for `.md` files alone), every 4 h (`43 */4 * * *`), or manually (`gh workflow run cards.yml`). Steps: tests → scrape → smoke test → job summary → health (always) → Pages deploy. **A failing test or smoke test blocks the deploy**, so the live site keeps its last good version |
| Builds started by a push | Reuse store rates read less than 90 minutes ago (`REUSE_PORTAL_MIN`, `card_scout.recent_portal_rates`), so a page change doesn't re-read about 230 store pages. `cards.json` → `portals_read` says when each portal was really read. Scheduled and manual builds always read |
| Refresh from the owner's PC | Since 2026-11-27 (owner: "yeah do that"): GitHub ran the 4-hourly schedule only every 8–13 h (the data was 12 h old), so the Windows scheduled task `DealScout-Refresh` on the owner's PC also starts `cards.yml` (`gh workflow run`) when the live `cards.json` is 230+ min old and no run is queued or running. The script is Deal Scout's `tools/pc_refresh.py` (one task for both sites; log `%LOCALAPPDATA%\DealScout\pc_refresh.log`). Every 30 min while the owner is logged in and the PC is awake, until 2027-01-18. `cards.json` must keep `"generated"` as its first key (the script reads only the first 400 bytes). Remove: `Unregister-ScheduledTask -TaskName DealScout-Refresh -Confirm:$false` (that also stops Deal Scout's) |
| Health issue | `tools/health.py` (§4c). Test the alert with `gh workflow run cards.yml -f health_test=true`; the next normal run closes the issue |
| Pages | Source is "GitHub Actions" (`build_type=workflow`). `site/` is gitignored, and nothing generated is committed |
| Secrets | Optional `REDDIT_CLIENT_ID` / `REDDIT_CLIENT_SECRET` |

Windows notes: use `py`, not `python`. Pass `-X utf8` or the console's cp1252 encoding crashes on characters like ‑ and ®.
The script also reconfigures stdout itself. `py -I` (isolated) ignores `PYTHONIOENCODING`.
In Git Bash on the owner's PC, a Python process sometimes reports its exit before its output or files have landed
(2026-12-19). In a script, wait for the tool's own last line ("N passed", "Page: ...", "smoke OK"), not for the exit code.

## 2b. What the page can do (`template.html`)
- **Address:** the tab and its filters are in the hash (`#offers?bank=Chase&sort=back`), written by `toHash()` and read by
  `fromHash()`. A new filter needs a line in `PARAMS` and `TAB_PARAMS`, and a default in `state`.
- **Sign-up offers:** sort (`SORTS`), bank menu (`cards.ISSUERS`, first match wins, unknown = "Other banks"), "% back" = value ÷
  the spend the full bonus needs, and **My cards**: marked cards are hidden from the list. They live in the browser's
  localStorage (`cs-have`) and are never sent or published.
- **What changed:** `changes.build()`, also published as `feed.xml` and `changes.csv`.
- **Phones (560px and under):** tables turn into cards in CSS; `labelCells()` copies each column's title onto its cells.
  Explanations go through `note()`, which folds them.
- **Notices:** a page older than 24 hours says so (`staleNote`), and a portal that can't be read shows its last known rates.

---

## 3. Code map

| File | Role |
|---|---|
| `card_scout.py` | Orchestrator. Gathers offers, portal rates, transfer and bank bonuses and news in parallel threads, applies history, writes `site/` |
| `cards.py` | `parse_fm()` + `parse_terms()`, `parse_doc()`, `rakuten_card_bonuses()`, `rank_offers()` (drop ended, merge, value model, score), `portal_rates()` (Rakuten, BeFrugal; slug cache), `compare_portals()` |
| `bonuses.py` | `parse_fm_transfers()` / `transfer_bonuses()`, `parse_doc_bank()` / `bank_bonuses()` (§4) |
| `changes.py` | The What changed tab (`changes[]`): reads the last 30 days out of `history.json`; skips moves under $25 or 5% and values that bounce within a day |
| `news.py` | News relevance filter, category, explainable score, de-duplication |
| `history.py` | Run-to-run memory (offers, portal rates, bank bonuses, news, portal slug cache), loaded from the live site |
| `feeds.py` | HTTP session (browser UA, honors `Retry-After` up to `max_wait`), `fetch_head_status` (first chunk only, with status; retries 429/5xx once), RSS/Atom parser |
| `models.py` | `Item` dataclass for news posts |
| `config.py` | **All the knobs**: feeds, Slickdeals queries, relevance and junk regexes, categories, hot-word weights, shopping retailers, Rakuten store list, playbook text |
| `template.html` | The page. `card_scout.py` replaces `/*__DATA__*/null` with the JSON payload |
| `tests/` | `test_cards.py`, `smoke.js` (renders every tab, then clicks every control) |
| `tools/health.py` | Breakage alerts (the self-closing health issue, §4c) |

---

## 4. Data sources: how each is read and how it can break

### Frequent Miler "Best Credit Card Offers": `cards.parse_fm()`
- URL: https://frequentmiler.com/best-credit-card-offers/ (about 1.3 MB of HTML).
- **Table 0 = personal cards (~180 rows), table 1 = business (~55)**: the card list, the headline offer and the value.
- **Detail boxes (`.BObox`, one per card, in the issuer tables further down)** carry the exact terms, joined by card name
  (236 of 237 on 2026-12-16). `.BOhd` name; `.BOmo` terms, whose last bold text is the fee; "(Offer Expires 1/13/2027)";
  a `.BOline` "Recent better offer". `parse_terms()` reads spend, months, the full-bonus spend of a tiered offer
  (`spend_full`), fee, first-year waiver and end date. Before 2026-12-16 these boxes were ignored, so spend and fee came
  from Doctor of Credit's entry, which can describe a different offer (Ink Unlimited showed $8,000, not $6,000).
- Each row: `.BOtmo` → `<strong><a>` card name; the text after it is the offer ("As high as 175K points");
  `.BOfyv` → "ⓘ $2511 1st Yr Value Estimate"; `.FMtipL` → credits breakdown (shown as "Credits:" on the site).
- Links are FM's own `/AmxPlat/#Goto`-style redirects, made absolute.
- **Breaks if** FM renames these CSS classes or reorders tables. Symptom: `fm: 0` in the run log or the Sources table.

### Doctor of Credit "Best Current Credit Card Sign Up Bonuses": `cards.parse_doc()`
- URL: https://www.doctorofcredit.com/best-current-credit-card-sign-bonuses/
- Inside `<article>`, `<h2>` sections: "Personal Cards", "Business Card Bonuses", "YMMV/Targeted Offers" are
  read; "Not On List", "Recent Changes" and "Final Thoughts" stop parsing. Each `<h3>` is a card; the following
  `<p>` siblings up to the next heading are its text.
- Regexes pull out: spend (`spending $4,000`, `after $12,000 spend`, `requires $5,000 in spend`), months or days (days ÷ 30),
  annual fee (`$95 annual fee`, `no annual fee` → 0), first-year waiver, points, cash, and elevated wording.
- Its spend, months and fee are used **only for cards FM has no terms for**. "Valid through 12/2/26" in the text is its end date.
- This list goes stale: on 2026-12-16 it still had an offer that ended Dec 14 and one that ended Dec 7.
- **Breaks if** DoC changes heading levels. Symptom: `doc: 0`.

### Merging FM + DoC: `best_card_offers()` → `rank_offers()`
- **An offer whose stated end date has passed is dropped** (owner, 2026-12-16; the last day itself counts as open, US time).
  The build log names the dropped ones. A dropped DoC entry also stops flagging its FM card as a pick. The page hides an
  offer that ends between builds.
- DoC's "Rakuten, Extra $200-$425 On Bank of America Cards" entry becomes the DoC pick of the BofA cards Rakuten is
  paying on, instead of a row of its own.
- Matching is **one-to-one and type-aware**: each DoC card picks its best FM card of the *same* personal/business type
  that isn't already taken, by token Jaccard similarity of 0.5 or more. Tokens drop ®™, numbers, "card", "credit", "business",
  "points", "up to", and so on. (Bug fixed during development: without type-awareness "Venture X Business" matched the personal
  Venture X and created duplicates.)
- DoC picks with no FM match are added on their own with an estimated value.

### Offer value and score
- **Value** = FM's first-year estimate if present. Otherwise points × cents-per-point (`POINT_VALUES` in `cards.py`:
  MR/UR 1.3, TYP/C1 1.2, Bilt 1.4, Hyatt 1.6, Hilton 0.45, Marriott 0.7, airlines 1.0–1.3), plus cash, minus the fee if not waived. A fixed Rakuten card bonus is then added; `base_value` is the
  value without it, and that is what history compares for "Value up".
- **Score** = min(70, value/40) +15 DoC pick +10 elevated (DoC's wording, or an FM limited-time / dated offer with no
  better recent one). **Each of those two is capped at the value part, or 5 if higher** (2026-12-16: a $179 card with both
  flags outranked the $725 no-fee Hilton card). Then +6 shopping perk (`CLOTHING_PERK` regex: Lululemon,
  Saks, Nordstrom, purchase/return protection, Walmart+, Amazon, Target…) +6 if the spend for the full bonus ≤ $4k, −10 if ≥ $15k,
  −4 targeted. Then `card_scout.apply_offer_history_signals`: **+10 value up**, **+4 new offer**.
- Business cards dominate on raw value (300K-point offers). The site shows Personal and Business separately, defaulting to Personal.

### Rakuten's bonus on new cards: `cards.rakuten_card_bonuses()` (added 2026-12-16)
- Rakuten pays cash for getting some Bank of America, Citi and Chase cards through its page for that card
  (`rakuten.com/shop/bofatravelrewardscreditcard`, title "… & $300 Cash Back"). `RAKUTEN_CARDS` maps each page to FM's card
  name; matching is by exact name (`card_key`), so Citi Strata and Citi Strata Premier stay apart.
- The amounts are Rakuten's signed-out website ones. Members can see others and the app often shows more. The Rakuten
  account must pay cash, not Amex points. "Up to $100" (new Chase customers) is shown but not counted in the value.
- A card Rakuten isn't paying on shows its generic page. So does a busy moment, so each page gets 3 tries.
- New cards: Doctor of Credit's Rakuten posts (https://www.doctorofcredit.com/tag/rakuten/) link the pages.
- `offers[].portal` carries it. It is kept out of `rakuten[]` and `portals[]`, which Deal Scout reads (§4b).

### Cash-back portals: `cards.portal_rates()` (Rakuten, BeFrugal)
BeFrugal puts the store's rate in the page `<title>`, so only the first chunk of each store page is read. Rakuten's is further in (below).
Each portal has a title parser (`parse_rakuten_title`, `parse_befrugal_title`): it returns the rate, `None` for a
store page without a rate, or `False` for the wrong page (then the next slug guess is tried).
- **Slug cache** (`history.json` → `slugs[portal][store name]`): the resolved slug is tried first, so a normal run makes
  one request per store and portal. A store a portal doesn't carry is skipped after **3 misses in a row**
  (`SLUG_MISSES_TO_SKIP`) and re-tried after 7 days. A 429/5xx/network error skips the store for that run and leaves
  its cache entry alone.
- **Why so cautious:** Rakuten sometimes answers a busy moment with its generic home page for a real store (seen
  2026-12-07 during testing: Gap and J.Crew Factory disappeared for one run). That looks exactly like "not carried",
  and the loose first-word guess then finds the sister store ("jcrew" for "J.Crew Factory"). So misses need 3 runs,
  and a match on the first-word guess is used but **never cached**.
- **If most known store pages stop matching in one run, the misses aren't recorded** (`broken` in `portal_rates`): the portal
  changed its layout. On 2026-12-16 Rakuten switched to `<title data-next-head="">`, the reader wanted a bare `<title>`,
  and the live site had no Rakuten rates for 35 minutes. All 100 stores were one miss away from a 7-day skip that would
  have outlived the fix.
- **While a portal can't be read, the Cash back tab shows its last known rates with their date** (`history.last_known`, up to 7
  days, `cards.json` → `last_known`). They stay out of `rakuten[]` and `portals[]`, so Deal Scout never shows them as current,
  and the health issue still opens.
- `compare_portals()` merges the two by config store name into `portals[]` (each portal's rate, usual, highest, and
  the best one). The Cash back tab shows it, and Deal Scout's badges read it (§4b). `rakuten[]` stays as it was.

#### Rakuten
- `rakuten.com/stores/all` is client-rendered: its HTML holds only footer links, so it **can't be used as a directory**.
  Instead, slugs are guessed from each store name in `config.RAKUTEN_STORES` (`oldnavy`, `jcrew`, `abercrombieandfitch`,
  `j-crew`, first word) and validated by the page `<title>`, which reads
  "*Store* Coupons, Promo Codes & **2% Cash Back** - November 2026 | Rakuten" (or "& No Cash Back", "Up to 15%").
- **Since 2026-12-17 the `<title>` is the same on every page** ("Rakuten: Shop. Get Cash Back. Repeat."), and the store's own
  title with the rate is in the page's data as `"metatitle_text"`, about 1.7 MB in (140 KB compressed).
  `cards._rakuten_title` reads that first and falls back to `<title>`; `_rakuten_done` stops the download as soon as either
  has it. The live site had no Rakuten rates from Dec 17 20:48 UTC to Dec 19. About 100 of 118 stores resolve, in about 12 s.
- **Breaks if** Rakuten renames `metatitle_text` or rewords the title in it. Symptom: `rakuten: 0`.

#### BeFrugal (added 2026-12-07)
- Store pages `befrugal.com/store/<slug>/`, title "*Store* 9.1% Cash Back + 10 Coupons, Promo Codes & Deals". Without
  cash back the rate is missing ("Nordstrom Rack Cash Back + 4 Coupons"); a store it doesn't carry redirects to another
  page ("Nordstrom Deals And Specials"). About 71 of 118 stores have a rate.
- The name check is strict (`_same_store`): the title's store must equal the configured name (ignoring words like
  "Sportswear"), so a redirect to a sister store ("Nordstrom" for "Nordstrom Rack") is rejected.
- Its rates are often well above Rakuten's (Dec 2026: Old Navy 9.1% vs 2%, Macy's 8% vs 6%).

#### Portals checked and left out (2026-12-07)
- **cashbackmonitor.com** (compares every portal) answers again, but its `robots.txt` blocks AI crawlers by name
  (ClaudeBot and others) and its rate cells load by JavaScript. Left out.
- **TopCashback** (202 bot challenge), **RetailMeNot** (Cloudflare 403), **AAdvantage eShopping** (403),
  **MileagePlus Shopping / Capital One Shopping / Swagbucks** (rates load by JavaScript), **RebatesMe** (the rate is
  often missing from the title, about 1.3 s per page), **Mr. Rebates / MyPoints / Upromise** (no working store URLs).

### Transfer bonuses: `bonuses.parse_fm_transfers()` (added 2026-12-07)
- URL: https://frequentmiler.com/current-point-transfer-bonuses/ (about 660 KB).
- Tables are found by the heading before them: "Current and Upcoming Transfer Bonuses" and "Expired Transfer
  Bonuses" (about 510 rows back to 2017). Columns: from, to, details (with a link to FM's post), start, end. Date cells
  read "46315 10/20/26" (a hidden spreadsheet serial, then mm/dd/yy).
- Each current bonus is compared with past bonuses for the **same from → to pair** (names are consistent in FM's
  table): biggest ever, ties the best, past best with its date, or first time. Ended rows still in the current table are
  dropped; running bonuses sort by end date, upcoming ones after.
- **Breaks if** FM renames those headings or reorders columns. Health checks that the page parsed (100+ past rows),
  not the current count, since a week with no bonus is real.

### Bank bonuses: `bonuses.parse_doc_bank()` (added 2026-12-07)
- URL: https://www.doctorofcredit.com/best-bank-account-bonuses/ (about 570 KB). Inside `<article>`, `<h2>` sections:
  checking, savings, business, state specific, region/branch specific; "Recent Changes" stops parsing. Each `<h3>` is one
  bonus (struck-through ones skipped), followed by a "Direct link to offer" `<p>`, a note `<p>` and a `<ul>` of facts.
- Read from the facts: direct deposit (required / not required / unknown), soft or hard pull, credit-card funding.
  States: every exact uppercase state code in the name. Nationwide = a checking/savings/business entry with no state
  codes. The amount is the largest dollar figure in the name (used only for "Biggest first" and "Up from $").
- **A bonus whose stated end date has passed is dropped** (`still_open`), and the page shows "Ends Jan 27" for the others that state one.
- Kept in DoC's order (DoC ranks them). About 266 entries; 3 local ones name no state (they show "see post").
- One DoC post can cover several entries, so history keys the 2nd entry for a post as `link#2` (`history.apply_bank`).
- Brokerage bonuses (DoC's separate page) use a different layout (`<h2>` per bonus) and were left out.
- **Breaks if** DoC changes the heading levels. Symptom: `Doctor of Credit: Best Bank Bonuses` under 100 in health.

### Card news: `card_scout.gather_news()` + `news.py`
- RSS: Doctor of Credit (main, cards, bank bonuses), The Points Guy, One Mile at a Time, Frequent Miler, Upgraded
  Points, Million Mile Secrets, View from the Wing, CreditCards.com, NerdWallet. Plus 10 Slickdeals keyword searches
  (`config.SLICKDEALS_QUERIES`).
- **Relevance:** the title must match `CARD_RELEVANCE` and must not match `CARD_JUNK`. The Slickdeals "credit card" search returns
  RFID wallets, microSD cards and similar, which is why `CARD_JUNK` exists.
- **Category:** the first match in `CARD_CATEGORIES`, in order. *Points, Awards & Transfers is checked first* so "[Award Alert] stays
  from 150K points" isn't read as a sign-up bonus. Award posts are also excluded from the bonus-value read (`AWARD_RE`).
- **End dates:** a date stated in the title ("Ends 6/1/27", "(12/17-12/23)") is shown, and the post is dropped the day after (`news.end_date`).
- **Score:** see the docstring in `news.py`. Clothing and department stores in `SHOPPING_RETAILERS` add +10.
- Added 2026-12-07: Doctor of Credit's Amex Offers, Chase Offers and Shopping Portals tag feeds (they keep those posts
  longer than the main feed), Miles to Memories, US Credit Card Guide (the English feed, `/en/feed/`; the default feed is in
  Chinese, which is why it was dropped before), AwardWallet, Danny the Deal Guru, 10xTravel, Hustler Money Blog.
  Checked and left out: Bank Deal Guy (same posts as Hustler Money Blog), CardRatings and Points with a Crew (mostly
  evergreen reviews / travel), LoyaltyLobby (robots.txt opts out of AI tools), Forbes Advisor (403), CNBC Select and
  Bankrate (no feed).
- **One site counts once** (`news.publishers`): "Doctor of Credit (Cards)" and "Doctor of Credit (Amex Offers)" are one
  site, and two Slickdeals searches returning one thread are one site, for the "Found on N sites" bonus. Before
  2026-12-07 the DoC main + category feeds counted twice.
- **Reddit:** anonymous `.json`/`.rss` requests return 403 or 429 since 2025, so it only works with OAuth app keys.

---

## 4b. Deal Scout reads this site's data (a contract)

Since 2026-11-18, every Deal Scout build fetches `https://pjmerica.github.io/card-scout/cards.json` for its stack-hint badges
(`deal-scout/stacks.py`). Keep these fields stable, or update `stacks.py` in the same change:
- `portals[]` (read since 2026-12-09): `store`, plus `rakuten` / `befrugal`, each with `rate`, `pct`, `url`,
  `elevated`. Deal Scout's 💸 badge shows the best portal rate. A new portal needs a line in Deal Scout's
  `stacks.PORTALS` before it shows there.
- `rakuten[]`: `store`, `rate`, `pct`, `url`, `elevated`. Deal Scout's fallback if `portals` is missing; keep it.
- `news[]`: `title`, `link`, `card_category` ("Shopping & Card-Linked Offers"), `retailers`, `age_days`, `warnings`

If Card Scout is down, Deal Scout just shows no badges and notes it in its health check.

## 4c. Breakage alerts

`tools/health.py` runs as the last CI step, even when earlier steps fail. It keeps one GitHub issue, **"Site health: needs
attention"**: opened when a source falls below its floor (Frequent Miler 150+, its offer terms 150+, Doctor of Credit 40+, Rakuten 70+,
BeFrugal 40+, DoC bank bonuses 100+, the transfer-bonus page parsed, news 50+,
80%+ of sources online, Reddit excluded) or a test fails. It updates when the problem list changes and closes itself when the
next build passes. No open issue means nothing to do. The workflow needs `permissions: issues: write`.

## 5. Memory between runs: `history.py`
- At start, in CI, it downloads `https://pjmerica.github.io/card-scout/history.json` (the previous deploy's copy).
  Locally it reads `site/history.json`. Override with the `HISTORY_URL` env var. Nothing is committed.
- `offers`: per card name, a series of values. **Value up** = at least 10% *and* at least $50 above the best value seen before.
  **New offer** = a card name first seen after the baseline run. Both badges stay for 7 days (`BADGE_DAYS`); until
  2026-12-19 Value up lasted one build, because the next one already counted the new value as seen before.
- `rakuten`, `befrugal`: per slug, a rate series. **Elevated** = above the median of the series. **Highest seen** = its max.
  The page shows "usual" / "high" only when they differ from the current rate.
- `cardbonus`: the same rate series for Rakuten's card bonuses (amounts in dollars).
- `news`: first-seen per link (Slickdeals thread id when present). **NEW** = first seen in the last 24 hours (`NEWS_NEW_HOURS`)
  *and* published within the last 1.5 days (`FRESH_DAYS`), so a newly added feed's older posts aren't NEW.
  The baseline run never marks anything new.
- `bank`: per DoC post link (`link#2` for a post's 2nd entry), the amounts seen. **New** = first seen after the bank
  baseline (the first run that tracked bank bonuses, 2026-12-07); **Up from $X** = raised above the highest amount seen. Both stay for 7 days.
- `slugs`: the portal store-page cache (§4, cash-back portals).
- If the live site is down or the file is missing, the run starts a fresh history (`runs_tracked` resets to 0).
  Signals return after two runs.
- Card names are the keys, so if FM renames a card, it shows up as a "new offer" once.

---

## 6. How to change common things
- **Add a news feed:** append to `config.FEEDS` (`name`, `boost`, `url`). It appears in the Sources table automatically.
- **Add a store (both portals):** append its display name to `config.RAKUTEN_STORES`. If the slug guess fails, it's silently
  skipped: check `https://www.rakuten.com/shop/<slug>` / `https://www.befrugal.com/store/<slug>/` by hand and extend
  `cards._slugs` if needed. A wrong cached slug clears itself: when its page stops matching, the guesses run again.
- **Add a portal:** an entry in `cards.PORTALS` (label, store URL pattern, title parser), a `gather_portal` call in
  `card_scout.main`, a column in `renderCashback`, and a floor in `tools/health.py`.
- **Re-weight ranking:** offers are in `cards.best_card_offers` (the block that builds `score`); news is `config.CARD_HOT_TERMS`,
  `SHOPPING_RETAILER_BONUS`, `NEWS_HALF_LIFE_DAYS`; history bumps are in `card_scout.apply_offer_history_signals`.
- **Point valuations:** `cards.POINT_VALUES` (only used when FM has no estimate), and `config.POINT_VALUE_CENTS` for news titles.
- **Scraped text in the page:** wrap it in `esc()` and every link in `href()` (http and https only). `card_scout.page_json` keeps the data from closing its `<script>`. The smoke test renders a hostile post.
- **Every logic change needs a regression case** in `tests/test_cards.py`. Any new tab or field must render in `tests/smoke.js`.

---

## 7. Known limitations
- Values are estimates. FM's include credits at FM's valuations. Targeted or "as high as" offers vary by person
  (flagged as Targeted, and as variable in the data).
- Spend and fee are blank for some cards only DoC lists. A DoC-only offer without a stated end date stays until DoC removes it.
- Rakuten's card bonuses: the page can't show which amount a member will see.
- Personal targeted offers (Amex Offers / Chase Offers in your own account) are not visible to scrapers (see §8).
- GitHub cron can start runs late, sometimes by hours. Trigger manually with `gh workflow run cards.yml` if needed.
- Node 20 deprecation warnings from `configure-pages`, `upload-pages-artifact` and `deploy-pages` are harmless. Bump them when newer majors exist.

---

## 8. Future work (discussed with the user on 2026-11-18, deferred: "we can do that later")

**Your own Amex/Chase card-linked offers.** The user asked whether logging in to Amex/Chase would let us scrape them. Agreed approach:
- **Never** store bank credentials in GitHub or automate logins in CI: two-factor auth, bot detection, terms of
  service, and the site is public.
- **Option A (preferred first):** the user copies each offers page (Ctrl+A) into a local text file. A parser extracts
  merchant / spend / reward / expiry and cross-references Deal Scout's deals and brand sales plus Rakuten rates into
  "stacks" (for example, a Nordstrom Amex Offer of $20 back on $100 + Rakuten 2% + a 40% sale ≈ 60% off).
- **Option B:** with the Claude in Chrome extension or the Claude desktop app's built-in browser, the user logs in themselves and
  Claude reads the offers pages (read-only; no "Add to card" clicks unless asked).
- **Option C:** CardPointers (third-party app) auto-adds and lists offers.
- **The output must stay private**: a local file or private page, gitignored, never the public Pages site.

Other ideas: TopCashback, Capital One Shopping or airline portal rates if a scrapable source appears (checked again
2026-12-07, still not, §4); rotating 5% categories (Discover's calendar loads by JavaScript; Hustler Money Blog's posts
reach the news tab); brokerage bonuses (§4); per-card benefit
lookups (purchase/return protection windows); alerts (GitHub issue or email) when a tracked offer goes "Value up".
