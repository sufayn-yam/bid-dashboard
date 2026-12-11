<<<<<<< HEAD
# SAM.gov Bid Analysis dashboard

Shows **only our own SAM.gov bids**, matched to their SAM.gov notices, with the result of each bid,
the winner and price on the bids we lost, competitors, buckets (Go for / Stay away / High margin /
Low margin) and recommendations.

## Install (one time)

1. Unzip this file into `C:\bid-dashboard` (the files go straight into that folder).
2. Double-click **setup.bat**. It creates `.venv` in the folder and installs 3 packages
   (streamlit, pandas, plotly). No other packages are needed.
3. Double-click **start_dashboard.bat**. The dashboard opens in your browser.

## Pages

| Page | What it shows |
|---|---|
| Overview | KPIs, status buttons (click one to list those bids), bids per month, agents, agencies |
| Our bids | Pick a status (Won, Lost, Not awarded yet, Open, Cancelled, Not found on SAM). Click a row to see its SAM.gov history |
| Won bids | Why we won, offers received on wins vs losses, notes |
| Lost bids vs winner | Our price vs the winning award, the gap %, and the likely reason we lost |
| Competitors | Who beat us, how often, where, and at what price |
| Buckets & advice | Go for / Stay away / High margin / Low margin by NAICS, agency, PSC or set-aside, plus recommendations |

The sidebar filters (date, agent, agency, NAICS, set-aside, search, data problems) apply to every page.
Every table has a **Download CSV** button.

## USAspending award files (main source for Won / Lost)

Put the extracted USAspending "Award Data Archive" contract CSVs here (any number of files):

```
data\input\usaspending\FY2026\*.csv
data\input\usaspending\FY2027\*.csv
```

`update_data.bat` reads them in chunks (they are big, this can take several minutes), keeps only the
award rows that belong to our bids, and writes:

| File | What it holds |
|---|---|
| `data\usa_awards.csv` | One row per award tied to one of our bids: bid ID, how it was matched, winner, amount, offers received, how it was competed, set-aside, award date, link |
| `data\bid_results.csv` | One row per bid: Won / Lost / Cancelled / Not awarded yet, match method, winner, winning price, our price and the difference |
| `data\usa_winner_stats.csv` | How many awards each winner has at each office (for "Regular supplier") |

Matching (strongest first, no time limit, the award just has to be on or after our bid date):
1. **Solicitation #** on the award equals ours.
2. **Award # built from our solicitation #**: only the 9th character differs
   (70Z08526**Q**30025B00 -> 70Z08526**P**30025B00).
3. **Same office + NSN, part # or strong item words** in the award description ("please check").
4. **Same office + NAICS/PSC + a shared item word + amount 1/3 to 3x our price** ("please check").

The update window prints how many bids each level matched and the total value lost.
To run only this step: `update_data.bat --usa-only`.

Result priority: `our_awards.csv` (your manual list) > USAspending files > SAM.gov award notices.

## Our awards (manual list)

`data\our_awards.csv` lists our awards copied from USAspending.gov. It is the main source for **Won**,
because many small purchases never get an award notice on SAM.gov and the award # (PIID) is
different from the solicitation #. Add new awards as new rows. The dashboard links each award to a bid by:
1. the `bid_id` column, if you type one
2. the same solicitation #
3. the award # found on a SAM.gov award notice
4. the same contracting office and matching item words (shown as "please check")

Rows with status `Cancelled` (or a note saying terminated) count as **Cancelled**. No update step is
needed: save the file and refresh the browser. The Overview page lists every award and how it was linked.

## Why we lost, and your notes

The **Lost bids vs winner** page splits every lost bid by **Price position**:
Lower price (we were 5%+ cheaper), Close on price (within 5%), Higher price (5%+ above), or No price.
Next to it, **Reason we lost** lists the other reasons found in the data, strongest first:
late bid, only 1 offer counted, split award, different scope / quantity, quantity or spec changed,
brand or manufacturer direct, brand-name requirement, set-aside we may not qualify for,
supplier cost above winning price, margin too high, possibly missing items, regular supplier to that office,
tie-break (delivery / past performance), experienced federal seller, sheet data problem, or
**Not in data: ask for debrief**. The page has 4 charts (price position, then the reasons for each group),
recommendations for each group, and a table explaining every reason.

- **Notes:** type your research or debrief answer in the Notes column and click **Save notes**
  (or use the note box under a bid on the Our bids page). Notes are saved in `data\our_notes.csv`.
  That file is not in the zip, so unzipping a new version never overwrites your notes.
- **More detail from USAspending.gov:** double-click **fetch_award_details.bat** (needs internet).
  It adds "Offers received" and "How it was competed" for each award. If only 1 offer was received,
  our quote was probably not counted (not received, late, or rejected). DoD awards appear on
  USAspending about 90 days after the award date.

## Status rules

- **Won / Lost**: an award was found for the bid by any search (USAspending solicitation #, award #,
  office + NSN / part # / item words, office + NAICS/PSC), a SAM.gov award notice, or `our_awards.csv`.
  The **Match method** column shows how. A wrong match can be rejected on Our bids >
  "Award matches found by item search" (saved in `data\match_decisions.csv`).
- **Open**: the response deadline has not passed.
- **Cancelled**: SAM.gov cancellation notice, a terminated award, or `our_awards.csv`.
- **Not awarded yet**: no award found by any search. The **Why not awarded yet** column says why:
  deadline passed recently, award data not loaded for that period, no matching award found by any search
  (follow up with the contracting officer), not a SAM.gov solicitation #, typo, or no solicitation #.

## Updating the data

The `data` folder already has the files the dashboard needs:

- `data\sam_bids.csv` has our SAM.gov bids only (rows with PORTAL = SAM.GOV, plus 11 rows labelled
  UNISON/OHIO/blank whose solicitation # is on SAM.gov; see the `include_reason` column).
- `data\sam_records.csv` has only the SAM.gov notices for our solicitations (2,587 of 448,976).

To refresh them with a newer bids sheet or newer SAM.gov downloads:

1. Put the bids file in `data\input\Submitted_Bids.xlsx`. Reading .xlsx needs `pip install openpyxl`;
   or save it from Excel as `Submitted_Bids.csv` instead.
2. Put the SAM.gov CSV downloads (for example `FY2026.csv` and `current.csv`) in `data\input\sam\`.
3. Double-click **update_data.bat**, then click the browser refresh button.
   You can delete the big SAM.gov files afterwards.

`data\input\rows_to_fix_in_sheet.csv` is the earlier sheet audit. Its problems show up in the
"Data problem" column.

## Notes

- Award $ on SAM.gov can include option years or several line items, so a very large price gap may
  mean the award covers more than we priced.
- Many small federal buys never get an award notice on SAM.gov, which is why so many bids show
  "Not awarded yet".
=======
# bid-dashboard
>>>>>>> 63b7ad87e8601f36e2ae36175a2a743748970908
