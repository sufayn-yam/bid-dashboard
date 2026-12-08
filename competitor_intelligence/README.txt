CMI v1.0 | Competitive Market Intelligence
Extract at C:\bid-dashboard. Launch competitor_intelligence\start_dashboard.bat.
Local URL http://127.0.0.1:8504. Existing dashboards are untouched.
Uses existing shared .venv with streamlit, pandas and plotly. No automatic installation.
Input snapshots included from user uploads. Store privately and replace with new exports at data\competitor_intelligence\input\ (same names and headers).
Cross-company mode is off by default; checkbox is an acknowledgement, NOT access control. Do not distribute across company boundaries without authorization. Local Windows file permissions are necessary for access restrictions.
Filters apply to aggregate export rows. Combined totals count recorded losses, not distinct awards. Name punctuation/case normalization is provisional; no UEI available. No live API, no data transmission or archive scans. Price gap = (our bid - award)/award * 100; positive means our price higher. Extreme abs(gap)>100 is a review heuristic only. No per-agent loss counts or exact category award totals can be derived. Reported award totals may double count contracts or include incomparable scope. No artificial threat score.
