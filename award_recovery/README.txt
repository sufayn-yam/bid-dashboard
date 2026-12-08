YAM Award Recovery v1.0 - evidence collection pilot
Extract to C:\bid-dashboard. No dashboard source files are replaced.
Export current Unknown bids to data\sam_bids_award_status_unknown.csv.
Run award_recovery\start_recovery.bat. Choose 1 first. Outputs under data\award_recovery.
Local mode reads sam_records.csv and usa_awards.csv and the existing search.sqlite3 read-only.
Uses sol_idx and piid_idx explicitly; never queries Our bid records. PIID variants are candidates only.
Live modes reuse installed Search Engine adapters and their TLS, API configuration and request limits.
USAspending searches candidate PIIDs (not an exact solicitation filter); SAM mode searches exact solicitation.
Each live run has bounded lookup attempts. Results are cached for 24 hours. SAM requires configured API access.
First page only; no inference of completeness, no automatic changes to Won/Lost/Unknown.
Local cache keyed by source file sizes/mtime and bid ID; delete recovery.sqlite3 only if you want a fresh recovery cache.
Reports are checkpointed every 25 bids. Rerun after interruption. Close other recovery runs before starting.
Candidate dates in indexed USAspending are action dates, not necessarily original award dates.
No price sums across sources; each row is evidence, not a comparable quote.
Web and DLA links are research shortcuts; automated scraping and full live coverage are not implemented.
The supplied CSV-only test cannot validate your live database or APIs. No existing dashboard data overwritten.
Do not commit data/award_recovery or company reports to GitHub. Store privately.
