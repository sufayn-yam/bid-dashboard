# Award presentation pages: how to install

Copy these files into C:\bid-dashboard, keeping the folders. Say "yes, replace" for app.py.

    app.py                          (changed: adds 2 menu items)
    core\master.py                  (new: the master table and Step 1 columns)
    core\deck.py                    (new: slide charts)
    core\scorecard.py               (new: bidder scorecards)
    views\7_Award_Presentation.py   (new page)
    views\8_Bidder_Scorecards.py    (new page)

One more thing: in the bid-dashboard you sent, the newest data.py (from the "Shrink unknown award outcomes" fix)
was sitting in the main folder, next to app.py. The dashboard only reads core\data.py. Move it:
copy C:\bid-dashboard\data.py over C:\bid-dashboard\core\data.py, then delete the copy in the main folder.

Then start the dashboard as usual (streamlit run app.py). No new packages are needed.

## Using it
1. Sidebar > Bid date: pick the season you are presenting. Every number on both pages follows this filter.
2. Award presentation > Master table: download the fill-in sheet, have the bidders fill it, upload it, press Save.
   It is saved as data\master_additions.csv. Their entries replace the dashboard's guesses.
3. Award presentation > Deck charts: one block per slide. The bold title is the finding, so use it as the slide title.
   The camera icon on each chart saves a 16:9 PNG for PowerPoint.
4. Checks before the mock: all totals should show a green tick. Tick the 10 hand-checked bids as you go.
5. Bidder scorecards: one per bidder. "Download scorecard" gives a page you can print to PDF (Ctrl+P).
   Use "Make all scorecards" to get everyone's at once.
