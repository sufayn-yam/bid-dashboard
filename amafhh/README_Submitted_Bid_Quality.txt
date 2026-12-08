AMAFHH Submitted Bid Quality v1.1
Reference: finalized YAM Submitted Bid Quality v1.5.1.

INSTALL
1. Close the AMAFHH dashboard. Back up amafhh/core/submitted_quality.py,
   amafhh/core/submitted_quality_excel.py and amafhh/views/7_Data_Quality.py.
2. Extract this ZIP into C:\bid-dashboard, preserving the amafhh folder.
   Allow replacement of the three audit files and installer if prompted.
3. Run C:\bid-dashboard\amafhh\install_submitted_quality.bat.
   The installer adds the missing navigation entry to app.py and creates a
   timestamped backup. Re-running it will not add a duplicate page.
4. Start AMAFHH normally with amafhh\start_dashboard.bat. Choose Submitted Bid Quality.
   No data rebuild or API calls are required for this patch. Existing main app
   startup prerequisites still apply.

FEATURES
- Agent and Team Lead (Approved by) filters; minimum 20 SAM.gov records per
  named agent, calculated before filters; excluded agents shown at bottom.
- Original missing fields, duplicate IDs, repeat solicitations, invalid dates,
  invalid amounts, financial inconsistencies and suggested corrections.
- One row per flagged source record; actual Excel source row, not dashboard index.
- Filtered Excel, bulk individual Agent Excel ZIP and Team Lead Excel ZIP.
- Original names preserved, blank Agent correction / Agent comments fields.
- No writes to source or changes to award logic. No YAM data is read.
- Individual exports include only flagged rows for the relevant group. Clear
  filters for full-company reports. Do not share the bulk ZIP with all agents.

SOURCE
C:\bid-dashboard\data\amafhh\input\Submitted_Bids.xlsx
Worksheet: Submitted Bids, headers at row 1. AMAFHH sam_records.csv recognizes
additional SAM.gov solicitations; if unavailable, explicit SAM portal only.
Approved by is mandatory; Internal Status remains optional in AMAFHH, matching
its previous audit schema. Cached formula results may be missing if Excel has
not recalculated/saved the workbook. Repeated solicitations can be legitimate.

VALIDATION
Compared the supplied archive's three audit files with the finalized YAM patch.
The key issue was missing app navigation registration. The supplied AMAFHH
workbook is an empty template, so live counts cannot be validated here.
Synthetic workbook/export and navigation installation tests are documented
in the chat. Windows/Streamlit live runtime is not tested here.
