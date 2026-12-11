"""
remove_award_presentation.py - removes the Award Presentation page from this dashboard (run once).

    python remove_award_presentation.py

- Takes the Award Presentation entries out of app.py's menu (a backup of app.py is saved first).
- Moves the views\\*Award_Presentation*.py files into removed_pages\\ (not deleted, so it can be undone).
Nothing else changes: other pages, data and style stay as they are.
"""
from datetime import datetime
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parent
app = ROOT / "app.py"
stamp = datetime.now().strftime("%Y%m%d_%H%M%S")

text = app.read_text(encoding="utf-8")
lines = text.splitlines(keepends=True)
keep = [ln for ln in lines if "Award_Presentation" not in ln]
removed = len(lines) - len(keep)
try:
    compile("".join(keep), str(app), "exec")      # never save an app.py that would not start
except SyntaxError:
    raise SystemExit("app.py has an unusual menu layout; nothing changed. Send app.py to Claude.")
if removed:
    shutil.copy2(app, ROOT / f"app.before_remove_presentation_{stamp}.py.bak")
    app.write_text("".join(keep), encoding="utf-8")
print(f"app.py: removed {removed} menu line(s)")

moved = 0
for f in sorted((ROOT / "views").glob("*Award_Presentation*.py")):
    dest = ROOT / "removed_pages"
    dest.mkdir(exist_ok=True)
    shutil.move(str(f), str(dest / f.name))
    moved += 1
    print(f"moved views\\{f.name} -> removed_pages\\")
print(f"Done: {moved} page file(s) moved. Restart the dashboard.")
