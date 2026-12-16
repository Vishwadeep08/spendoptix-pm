# SpendOptix: making the inventory data trustworthy

## 📄 [Read the solution: SpendOptix_Solution.pdf](SpendOptix_Solution.pdf)

**Start with the 2-page PDF.** It answers all three tasks: the ranked data problems, the three rows checked against public sources, and the planner's query. Everything below backs it up: the cleaned data, the code and the evidence for every change.

---

## What I found

| | |
| --- | --- |
| Rows reviewed | 16, all kept so every change can be traced |
| Status after cleaning | 11 candidate, 3 exclude, 1 verify, 1 hold |
| No evidence the inventory can be bought | facebook.com, whatsapp.com, Netflix CTV |
| Language tags corrected | 6 (rows 6, 8, 10, 12, 13, 16) |
| Publishers split across several rows | JioHotstar, Bhaskar, NDTV, Way2News |
| Floors under ₹100 | 12 of 16 (9 at exactly ₹60, 3 at ₹80) |
| Reach values equal to 0.9 × a whole number | 11 of 16 |
| Issues logged | 23 |
| Planner query result | 4 potential publisher groups (7 offers), 0 confirmed campaign matches |

## What's in the repo

| Path | What it is |
| --- | --- |
| `SpendOptix_Solution.pdf` | **The 2-page write-up. Start here.** |
| `docs/solution.html` | The write-up's source; `docs/build_pdf.py` turns it into the PDF with ReportLab |
| `data/raw_inventory.csv` | The 16 rows exactly as supplied |
| `data/audience_split_tv9hindi.json` | The tv9hindi.com audience split exactly as supplied |
| `data/cleaned_inventory.csv` | One row per supplied row, with status, seller evidence, publisher group, cleaned fields, the change made, the reason and the source |
| `data/issues_log.csv` | The 23 issues, each with a severity |
| `data/verification/seller_file_checks.json` | What the seller files showed when I checked them in December 2026: counts, file hashes and the seller 3023 match |
| `src/clean_inventory.py` | Checks the raw file and builds the cleaned file and issue log |
| `src/search.py` | Runs a planner query against the cleaned file |
| `src/adstxt_check.py` | Reads a site's ads.txt or app-ads.txt and looks a seller up in sellers.json |
| `tests/test_tools.py` | 28 tests; none need the internet |

## How to run it

You need Python 3.9 or later; nothing else for the main tools. On Mac or Linux, type `python3` if `python` doesn't work.

```bash
python src/clean_inventory.py      # rebuilds the cleaned file and the issue log
python src/search.py               # the planner's query: Hindi, news, mobile, floor under ₹100
python src/search.py --language hindi --device ctv --category OTT --max-floor 300
python src/adstxt_check.py sarkariresult.com --seller vdo.ai:3023
python src/adstxt_check.py way2news.com --app
python tests/test_tools.py
```

Search options: `--device` can be `mobile`, `ctv`, `desktop` or `any` (web rows count as mixed web and mobile web), `--max-floor` is the price limit (the floor must be below it) and `--near` sets how far above the limit a near miss can be.

To rebuild the PDF, which is optional and needs ReportLab:

```bash
pip install reportlab
python docs/build_pdf.py
```

## How to read the results

| Term | Meaning |
| --- | --- |
| `candidate` | Worth researching. Not yet confirmed for a campaign. |
| `exclude` | No evidence it can be bought as a SpendOptix deal |
| `verify` | Needs more data first (dailyhunt.in's languages) |
| `hold` | Needs brand-safety and legal review first (Roblox) |
| Seller `verified` | The ads.txt line matches the seller in that exchange's sellers.json |
| Seller `file found` | A seller file exists, but the seller a deal would use isn't identified |
| Campaign confirmed | Needs deal-level data, so it's `no` for every row |
| Language "as supplied" | The language tag from the export |
| Language "property-level hypothesis" | My sourced correction, still to be checked at placement level |

A language tag only shows the language may be available. It doesn't confirm there is ad inventory you can target in it.

## Assumptions and limits

- The export doesn't say what `reach_m` measures (period, geography, people or devices), so I kept it as reported and never added it up. NDTV's three rows sum to 75.2M, but that isn't real reach because the same people appear in several rows.
- The repeated ₹60 floors and the 0.9 × pattern in reach need checking with the source. On their own they don't prove anything.
- The Way2News Display (row 12) and Video (row 13) rows stay as two offers of one publisher. The export has no bundle ID, so I can't confirm which app each row means.
- The audience split is unchanged, including household income adding up to 101%. The 1.7784M figure for women aged 25–34 assumes age and gender are independent; the true number could be anywhere from 0 to 4.68M.
- Seller files show who is allowed to sell. They don't show that inventory is available, that a deal exists, or anything about price, targeting or delivery. The export also has no state split, joint age and gender data or deal IDs.

## About the evidence

I checked the three seller files twice on the same day in December 2026, and the file hashes and counts matched both times. Seller files change often, so a fresh check may differ. Compare it with `data/verification/seller_file_checks.json` rather than overwriting that file. The counts include repeated lines.
