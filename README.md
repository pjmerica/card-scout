# Card Scout

The best **credit card sign-up offers**, ranked by estimated first-year value, plus **card-linked shopping offers**,
**card and points news**, **Rakuten and BeFrugal cash-back rates** for clothing and department stores, **point transfer
bonuses** and **bank account bonuses**. GitHub Actions re-scrapes every 4 hours and redeploys to GitHub Pages:

**https://pjmerica.github.io/card-scout/**

Companion site for the deals themselves: [Deal Scout](https://pjmerica.github.io/deal-scout/)
([repo](https://github.com/pjmerica/deal-scout)). The two were one project until 2026-11-18. See [HANDOFF.md](HANDOFF.md).

## What's on the site

| Tab | What it shows |
|---|---|
| 💳 Sign-up offers | About 270 cards (personal and business). Each shows the offer, estimated first-year value, minimum spend, annual fee, end date, any extra cash for applying through Rakuten, why it ranks, and badges (Value up, New, Elevated, DoC pick, Targeted, Shopping perk). Filter by bank, no fee in year 1 or minimum spend of $5k or less; sort by value, back per dollar spent, spend, fee or end date; hide the cards you already have |
| 📈 What changed | The last 30 days: sign-up offers that got better, worse, appeared or ended, Rakuten card bonuses that moved, new and raised bank bonuses, transfer bonuses that started. Also a [feed](https://pjmerica.github.io/card-scout/feed.xml) |
| 📰 Card news & offers | Card-linked offers (Amex, Chase, Capital One), portal deals, sign-up bonus news, bank bonuses and transfer bonuses, ranked with reasons. A NEW badge marks posts that appeared since the last run |
| 💸 Cash back | Rakuten and BeFrugal side by side for about 100 clothing and department stores, the better rate shaded, with usual and highest-seen rates and an Elevated flag. Filters: 5%+, 10%+, elevated only |
| 🔁 Transfer bonuses | Current and upcoming bank-points → airline/hotel transfer bonuses (Frequent Miler), each compared with every past bonus for the same pair since 2017 (biggest ever, ties the best, first time) |
| 🏦 Bank bonuses | About 265 bank account bonuses from Doctor of Credit, in its order: direct deposit, soft/hard pull, card funding and states. Filters: account type, your state, no direct deposit; sort by size |
| 📋 Playbook | Evergreen guidance for stacking a portal, a card-linked offer, the right card and a promo code |
| ⚙️ How it works | The ranking formulas, plus every source with live status and item count |

## Run locally

```
pip install -r requirements.txt
python card_scout.py --open          # or double-click run_card_scout.bat
python tests/test_cards.py && node tests/smoke.js site/index.html
```

Output in `site/`: `index.html`, `cards.json`, `offers.csv`, `changes.csv`, `cashback.csv`, `transfers.csv`, `bank.csv`, `feed.xml` (Atom feed of changes), `history.json` (`site/` is gitignored; CI builds it).

Sources: Frequent Miler (card offers, transfer bonuses), Doctor of Credit (card offers, bank bonuses, news), Rakuten,
BeFrugal, about 20 card and points blogs, and Slickdeals searches. The full list, with what each one breaks on, is in
[HANDOFF.md](HANDOFF.md) §4 and on the site's "How it works" tab.

## Optional: Reddit

Anonymous Reddit access is blocked. To add r/CreditCards, r/churning and r/awardtravel, create a free "script" app at
https://www.reddit.com/prefs/apps and add `REDDIT_CLIENT_ID` and `REDDIT_CLIENT_SECRET` as repository secrets.
