# Finding the award for "Award Status Unknown" bids

## One-time setup (5 minutes)
1. Copy these files over your dashboard folder (same folder structure). Nothing else changes.
2. Put your SAM.gov key in `data\api_keys.txt` (one line, see `data_api_keys_example.txt`):
   `SAM_API_KEY=your-key`. Do not share this file.
3. Check your key's daily limit on SAM.gov (Account Details > API Key). A personal key with **no SAM.gov role
   = 10 calls a day**; with a role in your company's entity registration = **1,000 a day**. Ask your
   entity administrator for a role (e.g. "Viewer"): it makes the search finish in one run instead of weeks.
4. Optional but recommended, once: make the database lookups fast (close the dashboard first):
   `python prep\db_check.py --db "D:\path\to\search.db" --fix`
   It also runs the corruption check correctly (the old diagnostic had a bug, so that check never ran).

## Every time (daily or weekly)
Double-click `find_awards.bat` and paste the path of your search database. Or:

    python prep\resolve_unknowns.py --db "D:\path\to\search.db"                  (10/day key)
    python prep\resolve_unknowns.py --db "D:\path\to\search.db" --sam-calls 900  (1,000/day key)

It prints the counts before and after, and writes:

| File | What it is |
|---|---|
| `data\award_evidence.csv` | The proof for every result: source, award #, winner, amount, award date, offers, link |
| `data\unknowns_review.csv` | **The short list for a person**: still-unknown bids, biggest first, with what to do |
| `data\status_by_agent.csv` | Won / Lost / Cancelled / Not Awarded Yet / Unknown per agent (for the performance reports) |
| `data\award_checks.csv` | What was searched for each bid and when |

## Where it looks (cheapest first)
1. **Your search database**: exact solicitation # on award rows, SAM.gov award/cancel notices,
   award # built from the solicitation # (e.g. `...Q30025` -> `...P30025`), and a word/NSN/part # search.
2. **USAspending API** (free, no key): award #s newer than your downloaded files (they stop at Nov 4).
3. **SAM.gov Contract Awards API** (your key): exact solicitation # search, 10 bids per call.
4. **SAM.gov award notices API** (your key): award and cancellation notices posted after your files.

## How sure is each result?
- **Exact** (solicitation # is on the award or notice): counted automatically. "Confirmed identifier".
- **Strong** (award # built from our solicitation #, same office, after our bid date): counted automatically,
  shown as "Inferred". You can Reject it on the Our bids page.
- **Candidate** (word / NSN / part # match only): **never counted** until you open it and choose Confirm on
  Our bids > "Possible awards to confirm". Reject hides it.

## What the remaining Unknown reasons mean
- **DoD award not public yet**: Defense awards are published 90 days after signing (DoD policy). Nothing to
  do; the date to search again is shown. These are not "unknown forever".
- **No award published anywhere**: every source was searched. Ask the contracting officer (or for DLA
  `SP...` solicitations, check DIBBS awards first). Many small buys are never published.
- **Possible award found**: open the candidate and Confirm / Reject.
- **Not a SAM.gov solicitation #** / **No solicitation #**: fix the sheet.
