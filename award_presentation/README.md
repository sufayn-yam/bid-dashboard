# Award Intelligence & Bid Performance dashboards (AMAFHH + YAM TECH)

Two separate Streamlit dashboards in one folder, sharing one calculation engine.
They READ the existing bid dashboards' data and never change it.

## Install (one time, 2 minutes)

1. Unzip so the folder is exactly `C:\bid-dashboard\award_presentation\`
   (next to `C:\bid-dashboard\amafhh\` and `C:\bid-dashboard\data\`).
2. Double-click `install_requirements.bat` (adds python-pptx, reportlab, matplotlib, openpyxl to `C:\bid-dashboard\.venv`).
3. Optional: double-click `run_tests.bat` (should end with `72 passed`).

## Run

| Company | Start | Opens at | Reads (read-only) |
|---|---|---|---|
| AMAFHH | `start_amafhh.bat` | http://localhost:8611 | `C:\bid-dashboard\amafhh\core\data.py` + `C:\bid-dashboard\data\amafhh\` |
| YAM TECH | `start_yam.bat` | http://localhost:8612 | `C:\bid-dashboard\core\data.py` + `C:\bid-dashboard\data\` |

Both can run at the same time. Refresh data the usual way (each dashboard's own update .bat), then press **R** in the browser.

First visit: open **Management access** in the sidebar and create a passcode. Individual bidder pages, editing, the
verification sign-off and approval are locked behind it.

## How it gets its numbers

The app imports each dashboard's own `core/data.py` and calls its `get()`, so Won / Lost / pending / award prices
are exactly what the existing dashboard shows. On top of that `award_intel/master.py` builds the master table and
`award_intel/kpi.py` computes every KPI once. Charts, Excel, PDF and PowerPoint all use those same functions.

## What it writes (only inside this folder)

`award_presentation\data\<company>\`:
- `award_supplement.csv` – management fill-ins (loss reason + evidence, bidder, team lead, product type,
  CO feedback, incumbent, UEI/CAGE …). A backup is saved in `backups\` on every save.
- `validation.csv` – manual verification of sample bids.  `workflow.json` – milestones and approval.  `settings.json` – passcode hash.

No database migrations were needed: the dashboards use CSV files, and the new fields live in the supplement file above.
If the old `data\amafhh\master_additions.csv` exists it is read as a starting point (read-only).

## Generating reports and the presentation

- **13. Company reports & downloads** → *Generate all company reports* → individual buttons or *Download ALL (ZIP)*.
- **15–16. Individual bidder** (management) → *Prepare individual files* → scorecard PDF, full report, plan, Excel, charts, near misses.
- **18. PowerPoint & readiness** → one button builds THREE downloads:
  1. *Company performance deck*: about 21 core slides + appendix (why we win, why we lose, bid factors, beyond price,
     near misses, NAICS, agencies, competitors, actions), editable charts, speaker notes.
  2. *Agent performance deck*: one overview slide, then at most 2 slides per agent. Slide A = results, why they win and KEEP DOING (strengths from data: strong NAICS/agencies, near misses, competitive pricing, sourcing, brand-name buys, activity).
     Slide B = why they lost, where they lost (NAICS, agency, competitor, closest loss) and a ranked list of what to
     change. The speaker notes list that agent's lost bids with reasons. Only the agent's own numbers (no team or company comparison).
  3. *Team lead decks* (ZIP, one 7-slide deck per team lead): team results, agents side by side, why the team lost
     (incl. beyond price), where it lost (NAICS, agency, competitors), what to keep doing (team + each agent), the
     lead's actions + one coaching point per agent, and the lost bids to review. Team = bids approved by that lead
     (bid sheet *approved by* column, or the Team lead fill-in); bids with no lead go in a NO_LEAD_RECORDED deck. It carries a *DRAFT — NOT FULLY VALIDATED* mark until 10+ bids are
  verified on the Data quality page, totals reconcile, and management sets approval to *Approved*.
- Every chart also has a camera icon for a PNG of that chart.

All downloads use the current sidebar filters and reporting period (default: **All dates**, same as the bid dashboard; pick a fiscal year for the FY review). If the win count differs from the bid dashboard, a blue note at the top of each page says how many wins are outside the period/filters or are duplicate rows.

## Award file = source of truth for wins (AMAFHH, and YAM if it has one)

If `data\<company>\input\awards` has CSV/XLSX USAspending exports (Award ID, Modification Number, Recipient Name,
Action Date, Transaction Amount, Awarding Agency, ...), the app reads them read-only and keeps only rows awarded to us.
- Each contract (PIID) is exactly ONE win, dated by its base award (modification 0). Modifications never count as wins.
- Amount = the contract's current total if the export has it, else base + modification amounts ("--" = 0).
- The win is tied to the bid the dashboard linked to that PIID, else to a bid with the same solicitation #.
  A second bid row for the same award gets status *Won - same award as another bid* (not counted).
- An award with no bid row in Submitted Bids still counts as a verified win, labelled **No bid row**.
- A dashboard win that is not in the award file gets status *Won - not in award file* (not counted).
- Verified wins are dated by their award date, so the fiscal-year filter matches USAspending.
- Amount: the largest non-zero source wins. A blank or zero row in a second export never hides a real amount; if the file
  has none, the SAM.gov award notice, usa_awards.csv / our_awards.csv, or the bid dashboard's own amount is used.
- Win page → **Award file check** lists every contract read, the amount used, where it came from, and every file row.
  If a win still shows no amount, that table shows exactly which file rows were read for it.

## Full award details (find_awards.bat → data\award_full_details.csv)

When the dashboard's find-awards step has written `data\award_full_details.csv` (one row per award number, from
prep\award_full_details.py), the app uses it for every won and lost bid:
- Amount = the award's total obligated amount, all modifications included, counted ONCE per award number.
  Awards whose own record names a different solicitation are dropped.
- Winner, UEI, award date, offers, contract type, completion date and awarding office are filled from it.
- A bid with status unknown whose award (found by solicitation #) went to another company becomes Lost.

## Brand and product type

Filled automatically when not entered (`award_intel/enrich.py`), each with a source and confidence column:
- Product type: entered → PSC code (High) → FSC prefix like `6515--` or an NSN in the title (High) → keywords in our item/title (Medium) → keywords in the SAM.gov notice / award description (Low).
- Brand (dictionary of ~950 makers in `enrich.py` + `brands_extra.py`, plus ~90 product lines such as MultiRAE → Honeywell, PRC-117G → L3Harris, RTV-X → Kubota): a known manufacturer named in our item/title (High) → named in the notice/award description (Medium) → "Brand name: X" / "Manufacturer: X" phrase (Medium) → product line → maker before a model/part number → **Inferred**: the proper name in a 'brand name / or equal / OEM' item → **Inferred**: a lost bid won by a maker (winner's name is a brand). Text used: our item, SAM.gov notice title + description, USAspending / award-file description, the dashboard's matched-award description and notes. Otherwise the buy is a commodity buy and is labelled **Generic – <product type>** (for example *Generic – Furniture*), so no slide ever shows Unknown.
- Product type always has a value: when PSC, FSC and keywords give nothing it uses the NAICS code, else the item's own wording.
- Agency: when SAM.gov gave none, it comes from the solicitation prefix (W.. Army, N.. Navy, SP.. DLA, FA.. Air Force, 36C VA, 70.. DHS, 140.. Interior, 12.. USDA, ...).
- Decks never print Unknown / blank: each field gets a plain label (Offers not reported, Full & open (no set-aside listed), Winner not published, ...).

## Certifications and repeat customers

- Both companies compete as **Small Business** (`certifications` in `award_intel/companies.py`). A loss on an SDVOSB,
  WOSB, HUBZone or 8(a) set-aside is reason **OUTSIDE JURISDICTION** ("Outside our jurisdiction (set-aside)"), and it is
  decided before price. Small Business and full & open buys are in our jurisdiction.
- "Repeat customer" needs a named contracting office (from the bid sheet, SAM.gov or the award file's awarding office).
  An unidentified office is never counted as a repeat customer and is never printed.

## Why we win and why we lose (`award_intel/reasons.py`)

- **Every lost bid** gets a loss code, a plain-language reason, a short theme, evidence and a confidence
  (every reason is Confirmed from our data; *Evidence strength* = Strong or Moderate).
- **Every lost bid** also gets *Other reasons we lost (beyond price)*: winner is the office's regular supplier, winner's
  past performance, manufacturer selling direct, brand-name buy, agency brand preference, set-aside, contract over $250K
  (best value), amendment, scope/quantity, split award, response window, crowded field, near-miss tie-breaks.
- **Higher-priced losses** get *Price fix needed*: a smaller markup would have won (cost below award) or we needed a cheaper supplier.
- **Every won bid** gets a win theme and reason: only offer received, supplied the required brand, low competition,
  repeat customer, sharp price, lowest in a crowded field, lowest acceptable / best value.
- **Bid factors** (tags on every decided bid) feed the factor table: win rate when each factor is present.
- Set-aside certifications each company holds are set in `award_intel/companies.py` (`certifications=(...)`). Until
  they are set, restricted set-aside losses are flagged as possible eligibility issues.
- Anything entered in Master table → Fill in (or the uploaded sheet) always wins. Add manufacturers to `_BRANDS` in `enrich.py` as you see them.

## KPI definitions

- Decided = Won + Lost. Win rate = Won / Decided. Loss rate = Lost / Decided. Pending, cancelled and no-award are excluded.
- Price difference = our price − winning price; gap % = difference / winning price × 100 (+ = we were higher).
  Only for comparable prices: single awardee, no scope/financial conflict flagged by the dashboard, both prices > 0.
- Near miss = lost, comparable gap from 0% to under 5%. Exact-price losses are a subgroup. Negative gaps are lower-priced losses.
- Bids per win = Decided / Won. Estimated margin = (price − cost) / price from the bid sheet; actual margin only where entered.
- Competition: Low 1–3 offers, Medium 4–6, High 7+, Unknown; exactly one offer analyzed separately.
- Bidders are ranked only with ≥ 20 decided bids. Duplicate rows (same bid ID, or same solicitation + bidder + price) count once.
- Awarded value counts only wins with a unique award ID (no double counting). Lost submitted value is not "lost revenue".
- Loss reasons: every loss gets a reason confirmed from our data, with an evidence strength (Strong / Moderate).
  A management entry replaces it.
- Price comparison column: Both prices available, Our price missing, Winning price missing, Both prices missing,
  Split / multi-line award, Different scope (flagged). Charts and slides show these instead of one "not comparable" group.
- Removed (not tracked): vendor quote count, selected vendor, management-entered brand, submission date.

## Files

- `app_amafhh.py`, `app_yam.py` – entry points. `start_*.bat`, `install_requirements.bat`, `run_tests.bat`.
- `award_intel/companies.py` (paths), `source.py` (read-only loader), `master.py` (master table), `kpi.py` (KPI engine),
  `quality.py` (data quality, validation, workflow), `insights.py` (findings, NAICS classes, recommendations, bid/no-bid),
  `charts.py`, `filters.py`, `reports.py` (Excel/PDF/PNG/ZIP), `deck.py` (PowerPoint), `app.py` + `pages_*.py` (UI).
- `tests/` – unit tests on synthetic data (never used by the app).
