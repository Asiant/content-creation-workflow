"""Bounded, fail-closed parsing of an ideation XLSX shortlist.

Validates structure, not truth, content safety, legal compliance or authorship.
"""
import io
import re
import zipfile

MAX_FILE = 5 * 1024 * 1024
MAX_UNCOMPRESSED = 20 * 1024 * 1024
MAX_ZIP_ENTRIES = 500
MAX_ROWS = 200
MAX_CELL_CHARS = 8000
HEADERS = ('Idea ID', 'Working title', 'Viewer need', 'Angle', 'Sources',
           'Assumptions / risks', 'Leader decision / notes')
ID_RE = re.compile(r'^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$')


def workbook_ideas(data):
    if not data or len(data) > MAX_FILE:
        raise ValueError('Workbook must be a nonempty XLSX file no larger than 5 MiB.')
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            entries=z.infolist()
            if len(entries)>MAX_ZIP_ENTRIES or sum(x.file_size for x in entries)>MAX_UNCOMPRESSED:
                raise ValueError('Workbook archive exceeds safety limits.')
            names={x.filename for x in entries}
            if '[Content_Types].xml' not in names or 'xl/workbook.xml' not in names:
                raise ValueError('Invalid XLSX archive.')
            if any(n.lower().endswith('vbaproject.bin') or n.startswith('xl/externalLinks/') for n in names):
                raise ValueError('Macros and external workbook links are not allowed.')
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            raise ValueError('openpyxl is required for ideation workbooks.') from exc
        book=load_workbook(io.BytesIO(data),read_only=True,data_only=False,keep_links=False)
        try:
            if 'Ideas' not in book.sheetnames: raise ValueError('Workbook must contain an Ideas sheet.')
            sheet=book['Ideas']
            if sheet.max_row is None or sheet.max_column is None or sheet.max_row>MAX_ROWS+1 or sheet.max_column>len(HEADERS):
                raise ValueError('Ideas sheet exceeds 200 rows or 7 columns.')
            rows=sheet.iter_rows(min_row=1,max_col=len(HEADERS))
            header=next(rows,None)
            if not header or tuple(c.value for c in header)!=HEADERS:
                raise ValueError('Ideas sheet headers must match the required columns exactly.')
            ids=[];seen=set()
            for row in rows:
                if any(getattr(c,'data_type',None)=='f' for c in row): raise ValueError('Formulas are not allowed in Ideas cells.')
                vals=[c.value for c in row]
                if all(v is None or (isinstance(v,str) and not v.strip()) for v in vals): continue
                for i,v in enumerate(vals[:6]):
                    if not isinstance(v,str) or not v.strip() or len(v)>MAX_CELL_CHARS:
                        raise ValueError('Each required idea cell must be nonempty text (maximum 8000 characters).')
                if vals[6] is not None and (not isinstance(vals[6],str) or vals[6].strip()):
                    raise ValueError('Leader decision / notes must be blank in a submitted workbook.')
                ident=vals[0]
                if not ID_RE.fullmatch(ident) or ident.casefold() in seen:
                    raise ValueError('Idea IDs must be unique, 1–64 ASCII letters, numbers, underscores or hyphens.')
                ids.append(ident);seen.add(ident.casefold())
            if not ids: raise ValueError('Ideas sheet must contain at least one idea.')
            return ids
        finally:
            book.close()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('Invalid or unreadable XLSX workbook: '+str(exc)) from exc
