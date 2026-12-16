# SpendOptix: Junior Product Manager

Making the Discover Inventory data trustworthy for a media planner.

**Start here:** [`docs/solution.pdf`](docs/solution.pdf), the 2-page write-up.

## What's in here

| Path | What it is |
| --- | --- |
| `docs/solution.pdf` | The 2-page write-up (page 1: data audit; page 2: verification and planner search) |
| `docs/solution.html` | Source of the PDF |
| `data/raw_inventory.csv` | The 16 rows exactly as supplied |
| `data/audience_split_tv9hindi.json` | The tv9hindi.com audience split exactly as supplied |
| `data/cleaned_inventory.csv` | One row per supplied row: status, seller authorization, campaign confirmation, publisher group, normalised taxonomy, flags, change made, reason, evidence |
| `data/issues_log.csv` | 23 inventory issues with severity. Audience checks appear in the report and cleaner output |
| `data/verification/2026-12-16_source_checks.json` | Dated seller-file checks: exact counts, recorded SHA-256 for Sarkari Result, VDO and Way2News, the seller 3023 match |
| `src/clean_inventory.py` | Validates the input and builds the cleaned file and issue log; checks the audience split |
| `src/search.py` | Runs a planner query on the cleaned file |
| `src/adstxt_check.py` | Fetches and parses ads.txt / app-ads.txt and looks a seller up in sellers.json |
| `tests/test_tools.py` | 22 regression tests (no network needed) |

## Run it

Python 3.9+, standard library only. On Mac or Linux, use `python3` if `python` isn't found.

```bash
python src/clean_inventory.py      # rebuilds data/cleaned_inventory.csv and data/issues_log.csv
python src/search.py               # Hindi | News | mobile | floor < Rs 100
python src/search.py --language hindi --device ctv --category OTT --max-floor 300
python src/adstxt_check.py sarkariresult.com --seller vdo.ai:3023 --save check.json
python src/adstxt_check.py way2news.com --app     # app-ads.txt on the developer site
python tests/test_tools.py         # or: python -m unittest discover -s tests -v
```

`search.py` options: `--device mobile|ctv|desktop|any` (web rows count as mixed web/mobile web), `--max-floor` (floor must be strictly below it), `--near` (upper limit for near misses).

## Definitions

- **Status:** `candidate` (potential lead for research), `exclude` (no buy path evidenced: facebook.com, whatsapp.com, Netflix CTV), `verify` (needs data first: dailyhunt.in languages), `hold` (brand-safety and legal review: Roblox).
- **Seller authorization:** `verified` (ads.txt line matched in the exchange's sellers.json), `file found` (seller file exists; the seller a deal would use is not identified), `checked`, `not checked`.
- **Campaign confirmed:** needs deal-level data. It is `no` for every row.
- **Potential candidate vs confirmed match:** a confirmed match needs a confirmed deal and a measurable target audience. The prototype only shortlists. The default query returns 4 potential publisher groups and 0 confirmed matches.

## Assumptions and limitations

- `reach_m` has no stated unit, period, geography or source. It is kept as a reported value and never summed for planning (sums such as NDTV's 75.2M are arithmetic, not audience reach).
- 9 of 16 floors are exactly Rs 60 and 11 of 16 reach values equal 0.9 x a whole number. Both are flagged for source checks; neither proves anything on its own.
- Six proposed language revisions use property-level evidence. See language_reported for the original tags. App languages do not by themselves show targetable inventory per language.
- Way2News rows 12 (Display) and 13 (Video) are kept as two offers of one publisher. The export has no bundle ID, so which app each row means is unconfirmed.
- The audience split is kept as supplied, including household income totalling 101%. The women 25-34 figure (1.7784M) assumes age and gender are independent; the possible range is 0 to 4.68M.
- Seller files show who may sell. They do not prove availability, an active deal, price, targeting or delivery. Uttar Pradesh share, joint demographics and deal IDs are not in the data.


## Reading the evidence

The 16 December snapshot records the original checks. The source files can change and their full bodies are not archived here. Counts include repeated lines. The current checker requires an exact DIRECT or RESELLER field, accepts an empty optional certificate after a trailing comma, and flags multiple global managers for review. It hashes the original bytes. Compare fresh checks separately from the historical summary.

The default search returns seven offers across four groups. Investigate Way2News first because a seller file is documented. Then review Bhaskar, NDTV and Zee News by highest reported row reach. Confirm the Hindi placement, mobile supply, joint target audience and active DV360 deal on the same offer before recommending spend.
