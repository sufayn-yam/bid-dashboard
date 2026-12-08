"""Remove only the known v0.2/v0.3 Search Engine navigation entry from parent app."""
from pathlib import Path
from datetime import datetime
import ast, re, shutil, os
ROOT=Path(__file__).resolve().parent.parent
ENTRY=re.compile(rb'''^[ \t]*st\.Page\(["']views/6_Search_Engine\.py["'],\s*title=["']Search Engine["'],\s*icon=["']:material/search:["'],?\),[ \t]*(?:\r?\n|$)''')
def detach(path):
    original=path.read_bytes(); lines=original.splitlines(keepends=True)
    hits=[i for i,l in enumerate(lines) if ENTRY.fullmatch(l)]
    if not hits:
        if b'6_Search_Engine.py' in original: raise ValueError('Navigation differs from known entry; remove it manually. No change made.')
        print('No integrated Search Engine entry found; parent app unchanged.');return None
    if len(hits)!=1:raise ValueError('Unexpected duplicate entries; no change made.')
    updated=b''.join(l for i,l in enumerate(lines) if i!=hits[0]);ast.parse(updated)
    backup=path.with_name('app.py.before_search_detach_'+datetime.now().strftime('%Y%m%d_%H%M%S_%f')+'.bak')
    shutil.copy2(path,backup)
    tmp=path.with_name('app.py.detach_tmp')
    try:
        with tmp.open('xb') as f:f.write(updated)
        os.replace(tmp,path)
    finally:tmp.unlink(missing_ok=True)
    print('Removed one navigation entry. Backup:',backup.name);return backup
if __name__=='__main__':detach(ROOT/'app.py')
