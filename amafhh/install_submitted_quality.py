"""Register the quality page in the currently installed AMAFHH app only."""
import ast
from pathlib import Path
from datetime import datetime
import shutil

root = Path(__file__).resolve().parent
app = root / 'app.py'
page = 'views/7_Data_Quality.py'
for rel in [page, 'core/submitted_quality.py','core/submitted_quality_excel.py']:
    if not (root/rel).is_file(): raise SystemExit('Missing patch file: '+rel)
source = app.read_bytes().decode('utf-8-sig')
tree = ast.parse(source)
navs = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and isinstance(n.func.value, ast.Name) and n.func.value.id == 'st' and n.func.attr == 'navigation']
if any(isinstance(n,ast.Constant) and n.value == page for n in ast.walk(tree)):
    print('Submitted Bid Quality already registered.'); raise SystemExit(0)
if len(navs) != 1 or not navs[0].args or not isinstance(navs[0].args[0],ast.List):
    raise SystemExit('Unsupported navigation layout. No change made to app.py. Share your current AMAFHH app.py for adaptation.')
items=navs[0].args[0].elts
if not items or any(not isinstance(n,ast.Call) for n in items):
    raise SystemExit('Unexpected page list; app.py unchanged.')
if any(isinstance(n,ast.Constant) and n.value == 'Submitted Bid Quality' for n in ast.walk(navs[0])):
    raise SystemExit('A different Submitted Bid Quality page already exists. app.py unchanged.')
lines=source.splitlines(keepends=True)
first=items[0]; line=lines[first.lineno-1]; indent=line[:len(line)-len(line.lstrip())]
if not line.lstrip().startswith('st.Page('): raise SystemExit('Unsupported page formatting. app.py unchanged.')
newline='\r\n' if '\r\n' in source else '\n'
lines.insert(first.lineno, indent+f'st.Page("{page}", title="Submitted Bid Quality", icon=":material/fact_check:"),'+newline)
# insertion after first line only supported when first page is one line with trailing comma
if first.end_lineno != first.lineno or not line.rstrip().endswith(','):
    raise SystemExit('Unsupported first page formatting. app.py unchanged.')
updated=''.join(lines)
ast.parse(updated)
backup=app.with_name('app.before_submitted_quality_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.py.bak')
shutil.copy2(app,backup)
tmp=app.with_suffix('.quality.tmp')
tmp.write_bytes(updated.encode('utf-8'))
tmp.replace(app)
print('Submitted Bid Quality registered. Backup:',backup.name)
