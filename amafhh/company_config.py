"""AMAFHH-only configuration. Shared archives are read-only inputs."""
from pathlib import Path
import json
import re
from functools import lru_cache

APP_ROOT = Path(__file__).resolve().parent
PROJECT_ROOT = APP_ROOT.parent
DATA = PROJECT_ROOT / 'data' / 'amafhh'
SAM_SOURCE = PROJECT_ROOT / 'data' / 'input' / 'sam'
USA_SOURCE = PROJECT_ROOT / 'data' / 'input' / 'usaspending'
CONFIG = APP_ROOT / 'company.json'


def normalized(value):
    return re.sub(r'[^A-Z0-9]', '', str(value or '').upper())


@lru_cache(maxsize=1)
def identity():
    cfg = json.loads(CONFIG.read_text(encoding='utf-8-sig'))
    legal = str(cfg.get('legal_name', '')).strip()
    aliases = cfg.get('verified_name_aliases', [])
    uei = str(cfg.get('uei', '')).strip().upper()
    if not legal or not normalized(legal) or not isinstance(aliases, list):
        raise ValueError('Enter the verified AMAFHH legal name in amafhh/company.json before building or starting.')
    if uei and not re.fullmatch(r'[A-Z0-9]{12}', uei):
        raise ValueError('UEI must be 12 alphanumeric characters or blank.')
    return legal, {normalized(x) for x in [legal, *aliases] if x}, uei


def own_recipient(name, uei=''):
    _, names, our_uei = identity()
    uei = str(uei or '').strip().upper()
    if our_uei and re.fullmatch(r'[A-Z0-9]{12}', uei):
        return uei == our_uei
    # Only exact normalized legal names or verified aliases. Never substring matching.
    return normalized(name) in names


if __name__ == '__main__':
    try:
        legal, _, _ = identity()
        print('Company identity configured:', legal)
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc))
