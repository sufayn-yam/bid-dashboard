import re
import pandas as pd
from core.submitted_quality import grouped_report, display_names

# Excel downloads only; the audit and grouping rules remain unchanged.
def export_excel(df):
    from io import BytesIO
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    wb = Workbook()
    ws = wb.active
    ws.title = "Correction Report"
    ws.append(list(df.columns))
    for row in df.itertuples(index=False, name=None):
        ws.append([None if pd.isna(v) else ILLEGAL_CHARACTERS_RE.sub('', v) if isinstance(v, str) else v for v in row])
        # User-supplied text is always literal, never executable Excel formulas.
        for c, v in zip(ws[ws.max_row], row):
            if isinstance(v, str):
                c.data_type = 's'
                c.hyperlink = None
    ws.freeze_panes = 'D2'
    ws.auto_filter.ref = ws.dimensions
    for c in ws[1]:
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='17365D')
        c.alignment = Alignment(wrap_text=True, vertical='center')
    ws.row_dimensions[1].height = 32
    widths = {'Source row':12,'CSV line':12,'Agent':18,'Approved by':18,'Bid ID':20,'Solicitation Number':25,'Item Description':44,'DATE':16,'PORTAL':16,'Missing fields':36,'Missing count':14,'Flag count':13,'Affected fields':34,'Flags':34,'Current values':42,'Details':60,'Related rows':35,'Suggested values (verify)':38,'Agent correction':36,'Agent comments':36}
    import math
    for j, col in enumerate(df.columns, 1):
        ws.column_dimensions[get_column_letter(j)].width = widths.get(col, 24)
    for cells in ws.iter_rows(min_row=2):
        lines = 1
        for c in cells:
            c.alignment = Alignment(vertical='top', wrap_text=True)
            if c.row % 2 == 0:
                c.fill = PatternFill('solid', fgColor='F0F5FA')
            if isinstance(c.value, str):
                width = ws.column_dimensions[c.column_letter].width
                lines = max(lines, sum(max(1, math.ceil(len(t)/max(1,width-3))) for t in c.value.splitlines()))
        ws.row_dimensions[cells[0].row].height = min(300, max(30, 15*lines+6))
    result = BytesIO()
    wb.save(result)
    return result.getvalue()


def agent_excel_zip(flags, group_by='Agent'):
    if group_by not in ('Agent', 'Approved by'): raise ValueError('Invalid report grouping')
    from io import BytesIO
    from zipfile import ZipFile, ZIP_DEFLATED
    result = BytesIO()
    used = set()
    with ZipFile(result, 'w', ZIP_DEFLATED) as z:
        for agent, g in flags.groupby(display_names(flags[group_by], group_by), sort=True):
            slug = re.sub(r'[^A-Za-z0-9_-]', '_', str(agent)).strip('_') or 'Unassigned'
            label = 'Team_Lead' if group_by == 'Approved by' else 'Agent'
            base = f'YAM_{label}_{slug}_Correction_Report'
            name = base + '.xlsx'; i = 2
            while name.casefold() in used:
                name = f'{base}_{i}.xlsx'; i += 1
            used.add(name.casefold())
            z.writestr(name, export_excel(grouped_report(g)))
    return result.getvalue()
