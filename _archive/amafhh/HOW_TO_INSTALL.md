# AMAFHH award presentation pages: how to install

Copy these files into C:\bid-dashboard\amafhh, keeping the folders. Say "yes, replace" when asked.

    app.py                           (changed: menu now has "Award Presentation" and "Bidder scorecards";
                                      your earlier presentation page is still there as "Award Presentation (old)")
    core\master.py                   (new: master table and Step 1 columns)
    core\deck.py                     (new: slide charts)
    core\scorecard.py                (new: bidder scorecards)
    core\data.py                     (the award-finder version from the "AMAFHH award finder" work, plus a one-line
                                      fix: it could crash when an unknown bid had a live-search note)
    views\9_Award_Presentation.py    (new page)
    views\10_Bidder_Scorecards.py    (new page)

Also copy views\1_Bid_List.py and prep\resolve_unknowns.py from the AMAFHH award-finder delivery if you have not yet.
Nothing else changes: company_config.py and your data folder stay as they are. No new packages are needed.

## Using it (same as YAM TECH)
1. Sidebar > Bid date: pick the season. Both pages follow the sidebar filters.
2. Award Presentation > Master table: download the fill-in sheet, have bidders fill it, upload it, press Save.
   It is saved as data\amafhh\master_additions.csv (next to sam_bids.csv).
3. Deck charts: one block per slide; the bold title is the finding. Camera icon on a chart = PNG for PowerPoint.
4. Checks before the mock: totals should all be ticked; tick the 10 hand-checked bids.
5. Bidder scorecards: one page per bidder; download a printable page or all of them as a zip.
