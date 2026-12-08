# Standalone Search Engine v0.4 (layout-only migration of v0.3)

Extract this ZIP in the existing bid-dashboard project root (the folder containing app.py and .venv). It creates search_engine/ only. Do not extract into data/ or replace the parent app with the child app.

1. Finish any current indexing and close the dashboards before migration.
2. Run search_engine/start_search_engine.bat. The app uses the parent .venv and opens on localhost:8502. The existing Bid Analysis launcher is unchanged. If the parent launcher also uses port 8502, choose a different free port in the new launcher.
3. If the old index completed successfully, it is reused at ../data/bid_search/search.sqlite3; no rebuild is required. Otherwise run search_engine/build_search_index.bat first. This is the same v0.3 index format, manifest, incremental logic and API cache; no database copying. Close both apps before rebuilding. --full forces rebuild.
4. After verifying standalone search, close the original dashboard and run search_engine/detach_from_bid_analysis.bat once. It backs up the parent app.py and removes only the exact known Search Engine navigation entry. If the entry differs, the script stops without changing the app. If already absent, nothing changes. You can instead manually remove the st.Page entry for views/6_Search_Engine.py. Restore the timestamped app.py.before_search_detach_*.bak as app.py if rollback is needed.
5. Start the original Bid Analysis via its original start_dashboard.bat. Six pages should remain. Old root-level search add-on files are not automatically deleted; leave them unused until verified. Use only the new search_engine launcher/index builder going forward. No need to reinstall libraries.

Shared dependencies: parent .venv (Streamlit, pandas, SQLite FTS5), parent data/input CSVs, sam_bids.csv and bid_results.csv, existing search index and API cache/usage databases. Separate app process/session, navigation and code; search does not import legacy core or views. Existing bid analysis refresh commands are unchanged. Refresh the search index when data changes. No write to raw CSVs or bid results.

SAM API configuration remains at ../sam_search.local.env. A sample is included; do not overwrite existing configuration. Keep disabled until authorized. Both APIs require an explicit click/authorization; no background requests. USAspending API remains as in v0.3, with separate displayed results and caching. Existing data and request limits are shared rather than reset. See original v0.3 limitations: keyword matches are candidates, external award totals are not unit prices, offer counts and solicitation identifiers unavailable from selected USAspending endpoint. Modified or removed files require full rebuild. No live API calls were tested.

Test from search_engine: ..\.venv\Scripts\python.exe -m unittest discover -s search_engine_tests -v
