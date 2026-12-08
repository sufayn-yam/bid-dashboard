# AMAFHH Bid Analysis v1.0

Independent adaptation of the six-page YAM TECH dashboard supplied in bid-dashboard.rar. No existing YAM TECH or Search Engine files are part of this package.

## Initial setup (Windows)
1. Back up the existing project. Extract this ZIP directly into C:\bid-dashboard. It adds only `amafhh/` and `data/amafhh/`.
2. In `amafhh/company.json`, enter AMAFHH's verified registered legal name (required). Enter its 12-character UEI if known, and add only independently verified alternate recipient names to `verified_name_aliases`. Do not assume AMAFHH is the exact registered name. No API credentials are needed.
3. Fill `data/amafhh/input/Submitted_Bids.xlsx`. The first worksheet headers must remain unchanged. Enter Bid IDs where available and actual submitted total prices; unknown costs/prices/profits should stay blank. Missing or duplicate Bid IDs are retained with generated technical identifiers after SAM.gov filtering. Original IDs are preserved in source_bid_id and flagged in data_flag. Technical IDs depend on solicitation, portal, item, date and agent; changing these fields or reordering identical rows may change identifiers. Review any saved notes or manual match decisions after such changes. Do not enter unsubmitted quotes as submitted bids. Internal Status is retained in the workbook for reference, not used to infer government award outcome.
4. Close Excel and any running AMAFHH dashboard. Run `amafhh/update_data.bat` (full rebuild). It uses the existing root `.venv` and reads the shared SAM.gov CSV and (if available) USAspending archive files. Do not run the root YAM TECH update for AMAFHH.
5. Run `amafhh/start_dashboard.bat` and manually open http://127.0.0.1:8503. YAM TECH remains 8501; Search Engine remains 8502. No automatic browser launch. AMAFHH binds to loopback only.

## Paths
- Shared environment: `.venv/Scripts/python.exe`
- Read-only government inputs: `data/input/sam/*.csv` and `data/input/usaspending/**/*.csv`
- AMAFHH input: `data/amafhh/input/Submitted_Bids.xlsx` (CSV fallback if Excel does not exist).
- AMAFHH outputs, manual awards, notes, award details, and decisions: `data/amafhh/` (no YAM TECH data is read or overwritten).
- The same dependency versions are used; do not install/upgrade packages indiscriminately. Excel input requires openpyxl in the shared environment, already expected by the original build script.
- `fetch_award_details.bat` is optional and inherited from the source. It makes public USAspending requests only after explicit YES; it is not required for the regular offline build. Its historical API window starts October 1, 2025; it is not a comprehensive historical search. It does not use the SAM.gov API key.

## Pages
Overview, Our bids, Won bids, Lost bids vs winner, Competitors, Buckets & advice. Existing styling, charts, sidebar filters and exports are retained.

## Accuracy safeguards
- USAspending identity uses verified UEI when available on both sides, otherwise exact normalized registered names or verified aliases. SAM.gov notice names may be cleaned to remove address suffixes; review ambiguous name matches manually. No hardcoded YAM TECH identity remains.
- Only exact solicitation matches automatically override SAM notice evidence. Inferred award-number or office/item matches appear in Our bids > Review inferred award matches; Confirm or Reject after checking the original solicitation and award. Unconfirmed matches do not drive win/loss KPIs. The candidate CSV and build log may still list provisional outcomes.
- Award Status Unknown is used when no outcome is established; absence of award evidence is not proof of no award. A terminated USAspending award is not automatically a cancelled solicitation. Explicit SAM cancellation evidence or a verified manual status of Solicitation Cancelled is required. Historical award notices may still show original award outcomes; verify conflicts manually. Manual award entries must be verified company awards and linked by bid ID, solicitation number or known PIID; no loose auto-linking.
- No actual debrief is implied by inferred reasons. Original source retains heuristic price/competition recommendations; validate scope, quantities, award amounts, submissions, and debriefs before acting. Archive coverage and name variants can affect outcomes.
- Full rebuild after each input or identity change. Restart AMAFHH after editing company.json. If a build fails, complete a successful rebuild before trusting outputs. Close AMAFHH while rebuilding. If the USA archive directory is absent the build uses SAM alone and removes stale AMAFHH USA-derived files; no government archives are deleted.

## Testing and limits
Python syntax checked. Offline synthetic tests exercised both builders, the data loader (with a mocked Streamlit cache), company identity, root-output isolation, exact and inferred award matching, review decisions, and empty USA archive behavior. No real AMAFHH bids, verified legal identity, actual government archive data, Windows BAT execution, or browser rendering were available for end-to-end validation. No API calls were made. No dependency changes were made. The archive scan logic is inherited and can be memory/CPU intensive with large datasets. Local file separation is not operating-system access control; anyone with access to the same account can read both companies' files. Only store both with your company's authorization.

First run only: the included blank workbook and company.json are templates. Back up populated files before re-extracting this ZIP.
