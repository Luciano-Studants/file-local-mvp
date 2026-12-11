"""Planilhas (núcleo sem Qt): CSV, TSV, XLSX e ODS. Leva os **valores**, não fórmulas, estilos ou gráficos.

Uma planilha é uma lista de `(nome_da_aba, linhas)`; cada célula é str, int, float, bool, data/hora ou None.
Fórmulas: lê-se o último resultado salvo. Ao gravar, texto que parece fórmula nunca vira fórmula.
"""
from __future__ import annotations

import csv
import datetime as dt
import io
import json
import math
import re
import zipfile
from pathlib import Path

import documents
import formtools
from textio import decode

MAX_CELLS = 1_000_000
MAX_SHEETS = 200
MAX_COLUMNS = 16_384
MAX_CELL_TEXT = 32_767
ODF = 'urn:oasis:names:tc:opendocument:xmlns:'
TABLE, TEXT, OFFICE = (f'{{{ODF}{n}:1.0}}' for n in ('table', 'text', 'office'))


class SheetError(ValueError):
    pass


class _Budget:
    def __init__(self):
        self.cells = 0

    def take(self, count: int):
        self.cells += max(1, count)
        if self.cells > MAX_CELLS:
            raise SheetError(f'A planilha passa de {MAX_CELLS} células.')


def _trim(rows: list[list]) -> list[list]:
    for row in rows:
        while row and row[-1] in (None, ''):
            row.pop()
    while rows and not rows[-1]:
        rows.pop()
    return rows


# ---------------------------------------------------------------- leitura

def sniff(text: str) -> str:
    """Separador mais provável: o que divide as primeiras linhas de forma mais regular."""
    sample = text[:20_000]
    best, score = ',', (0, 0)
    for delimiter in (';', '\t', ',', '|'):
        try:
            widths = [len(row) for row, _ in zip(csv.reader(io.StringIO(sample), delimiter=delimiter), range(20)) if row]
        except csv.Error:
            continue
        if not widths:
            continue
        common = max(set(widths), key=widths.count)
        found = (widths.count(common) / len(widths), common) if common > 1 else (0, 0)
        if found > score:
            best, score = delimiter, found
    return best


def _from_csv(path: Path, budget: _Budget):
    data = path.read_bytes()
    text, note = decode(data)
    delimiter = '\t' if path.suffix.lower() == '.tsv' else sniff(text)
    csv.field_size_limit(MAX_CELL_TEXT * 4)
    rows = []
    try:
        for row in csv.reader(io.StringIO(text), delimiter=delimiter):
            budget.take(len(row))
            rows.append(list(row))
    except csv.Error as error:
        raise SheetError('O CSV está malformado (aspas sem fechar ou campo grande demais).') from error
    return [(path.stem, _trim(rows))], [note] if note else []


def _from_xlsx(path: Path, budget: _Budget):
    from openpyxl import load_workbook
    documents.open_package(path).close()          # limites de tamanho e itens antes de entregar ao openpyxl
    sheets, formulas = [], False
    try:
        with documents.open_package(path) as bundle:
            for name in bundle.namelist():
                if name.startswith('xl/worksheets/') and name.endswith('.xml') and b'<f' in documents.part(bundle, name):
                    formulas = True
        book = load_workbook(path, read_only=True, data_only=True, keep_links=False)
        try:
            if len(book.worksheets) > MAX_SHEETS:
                raise SheetError(f'A planilha tem mais de {MAX_SHEETS} abas.')
            for sheet in book.worksheets:
                sheet.reset_dimensions()          # não confiar no tamanho declarado
                rows = []
                for row in sheet.iter_rows(values_only=True):
                    budget.take(len(row))
                    rows.append(list(row))
                sheets.append((sheet.title, _trim(rows)))
        finally:
            book.close()
    except (SheetError, documents.DocumentError):
        raise
    except Exception as error:                    # openpyxl lança tipos variados em arquivo defeituoso
        raise SheetError('O XLSX está corrompido ou usa algo não suportado.') from error
    return sheets, ['Fórmulas foram convertidas no último resultado salvo.'] if formulas else []


def _ods_value(cell):
    kind = cell.get(OFFICE + 'value-type')
    try:
        if kind in ('float', 'percentage', 'currency'):
            number = float(cell.get(OFFICE + 'value'))
            return int(number) if number.is_integer() and abs(number) < 2**53 else number
        if kind == 'boolean':
            return cell.get(OFFICE + 'boolean-value') == 'true'
        if kind == 'date':
            value = cell.get(OFFICE + 'date-value')
            return dt.datetime.fromisoformat(value) if 'T' in value else dt.date.fromisoformat(value)
    except (TypeError, ValueError):
        pass

    def text_of(node, depth=0):
        if depth > 40:
            raise SheetError('A planilha tem aninhamento demais.')
        out = node.text or ''
        for child in node:
            if child.tag == TEXT + 's':
                out += ' ' * min(1000, int(child.get(TEXT + 'c', '1') or 1))
            elif child.tag == TEXT + 'tab':
                out += '\t'
            elif child.tag == TEXT + 'line-break':
                out += '\n'
            elif child.tag != OFFICE + 'annotation':
                out += text_of(child, depth + 1)
            out += child.tail or ''
        return out

    paragraphs = cell.findall(TEXT + 'p')
    return '\n'.join(text_of(p) for p in paragraphs) if paragraphs else None


def _repeat(node, name: str) -> int:
    value = node.get(TABLE + name, '1')
    return min(2_000_000, int(value)) if value.isdigit() else 1


def _from_ods(path: Path, budget: _Budget):
    with documents.open_package(path) as bundle:
        root = documents.xml(bundle, 'content.xml')
    sheets, formulas = [], False
    for table in root.iter(TABLE + 'table'):
        if len(sheets) >= MAX_SHEETS:
            raise SheetError(f'A planilha tem mais de {MAX_SHEETS} abas.')
        rows, empty_rows = [], 0
        for row in table.iter(TABLE + 'table-row'):
            values, empty = [], 0
            for cell in row:
                if cell.tag not in (TABLE + 'table-cell', TABLE + 'covered-table-cell'):
                    continue
                formulas = formulas or cell.get(TABLE + 'formula') is not None
                value, times = _ods_value(cell), _repeat(cell, 'number-columns-repeated')
                if value is None:
                    empty += times                 # vazias só contam se vier algo depois
                    continue
                if len(values) + empty + times > MAX_COLUMNS:
                    raise SheetError('A planilha tem colunas demais.')
                budget.take(empty + times)
                values += [None] * empty + [value] * times
                empty = 0
            times = _repeat(row, 'number-rows-repeated')
            if not values:
                empty_rows += times
                continue
            budget.take(empty_rows + len(values) * (times - 1))
            rows += [[] for _ in range(empty_rows)]
            rows += [list(values) for _ in range(times)]
            empty_rows = 0
        sheets.append((table.get(TABLE + 'name') or f'Aba{len(sheets) + 1}', rows))
    return sheets, ['Fórmulas foram convertidas no último resultado salvo.'] if formulas else []


def load(path: Path, budget: _Budget | None = None):
    budget = budget or _Budget()
    suffix = path.suffix.lower()
    reader = {'.csv': _from_csv, '.tsv': _from_csv, '.xlsx': _from_xlsx, '.ods': _from_ods}.get(suffix)
    if reader is None:
        raise SheetError('Use CSV, TSV, XLSX ou ODS (XLS antigo ainda não).')
    sheets, notes = reader(path, budget)
    if not any(rows for _name, rows in sheets):
        raise SheetError('A planilha não tem dados.')
    return sheets, notes


# ---------------------------------------------------------------- escrita

def as_text(value, decimal: str = '.') -> str:
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'VERDADEIRO' if value else 'FALSO'
    if isinstance(value, float):
        return format(value, '.15g').replace('.', decimal)
    if isinstance(value, dt.datetime):
        return value.date().isoformat() if value.time() == dt.time() else value.isoformat(' ', 'seconds')
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    return str(value)


_NUMBER = re.compile(r'[+-]?\d+([.,]\d+)*([eE][+-]?\d+)?%?')


def neutralize(text: str) -> str:
    """Evita injeção de fórmula ao abrir um CSV no Excel: prefixa um apóstrofo no que seria interpretado."""
    if text[:1] in ('=', '@', '\t', '\r') or (text[:1] in ('+', '-') and not _NUMBER.fullmatch(text)):
        return "'" + text
    return text


def write_delimited(rows, target: Path, delimiter: str, decimal: str, protect: bool) -> int:
    changed = 0
    with target.open('w', encoding='utf-8-sig', newline='') as handle:
        writer = csv.writer(handle, delimiter=delimiter)
        for row in rows:
            out = []
            for value in row:
                text = as_text(value, decimal)
                if protect and isinstance(value, str):
                    safe = neutralize(text)
                    changed += safe != text
                    text = safe
                out.append(text)
            writer.writerow(out)
    return changed


def sheet_names(names: list[str]) -> list[str]:
    used, result = set(), []
    for name in names:
        base = re.sub(r"[\[\]:*?/\\\x00-\x1f]", '_', name).strip().strip("'")[:31] or 'Aba'
        candidate, number = base, 1
        while candidate.casefold() in used:
            number += 1
            candidate = f'{base[:31 - len(str(number)) - 1]}-{number}'
        used.add(candidate.casefold())
        result.append(candidate)
    return result


def write_xlsx(sheets, target: Path) -> None:
    from openpyxl import Workbook
    from openpyxl.cell import WriteOnlyCell
    from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE
    book = Workbook(write_only=True)
    for name, (_old, rows) in zip(sheet_names([n for n, _r in sheets]), sheets):
        sheet = book.create_sheet(name)
        for row in rows:
            cells = []
            for value in row:
                if isinstance(value, str):
                    cell = WriteOnlyCell(sheet, ILLEGAL_CHARACTERS_RE.sub('', value)[:MAX_CELL_TEXT])
                    cell.data_type = 's'                 # nunca fórmula
                    cells.append(cell)
                elif isinstance(value, float) and not math.isfinite(value):
                    cells.append(str(value))
                else:
                    cells.append(value)
            sheet.append(cells)
    book.save(target)


def _keep_spaces(text: str) -> str:
    return re.sub(' {2,}', lambda m: f' <text:s text:c="{len(m[0]) - 1}"/>', text)


def write_ods(sheets, target: Path) -> None:
    escape = documents.xml_escape
    tables = []
    for name, (_old, rows) in zip(sheet_names([n for n, _r in sheets]), sheets):
        width = max((len(r) for r in rows), default=1) or 1
        out = [f'<table:table table:name="{escape(name)}"><table:table-column table:number-columns-repeated="{width}"/>']
        for row in rows:
            cells = []
            for value in row:
                shown = ''.join(f'<text:p>{escape(line)}</text:p>' for line in as_text(value).split('\n'))
                if value is None or value == '':
                    cells.append('<table:table-cell/>')
                    continue
                if isinstance(value, bool):
                    kind = f'office:value-type="boolean" office:boolean-value="{str(value).lower()}"'
                elif isinstance(value, (int, float)) and math.isfinite(value):
                    kind = f'office:value-type="float" office:value="{value!r}"'
                elif isinstance(value, dt.date):
                    kind = f'office:value-type="date" office:date-value="{value.isoformat()}"'
                else:
                    kind = 'office:value-type="string"'
                    shown = ''.join(f'<text:p>{_keep_spaces(escape(line))}</text:p>' for line in as_text(value).split('\n'))
                cells.append(f'<table:table-cell {kind}>{shown}</table:table-cell>')
            out.append(f'<table:table-row>{"".join(cells) or "<table:table-cell/>"}</table:table-row>')
        if not rows:
            out.append('<table:table-row><table:table-cell/></table:table-row>')
        tables.append(''.join(out) + '</table:table>')
    mime = 'application/vnd.oasis.opendocument.spreadsheet'
    namespaces = ' '.join(f'xmlns:{n}="{ODF}{n}:1.0"' for n in ('office', 'table', 'text'))
    content = f'<?xml version="1.0" encoding="UTF-8"?><office:document-content {namespaces} office:version="1.2"><office:body><office:spreadsheet>{"".join(tables)}</office:spreadsheet></office:body></office:document-content>'
    manifest = (f'<?xml version="1.0" encoding="UTF-8"?><manifest:manifest xmlns:manifest="{ODF}manifest:1.0" manifest:version="1.2">'
                f'<manifest:file-entry manifest:full-path="/" manifest:media-type="{mime}"/><manifest:file-entry manifest:full-path="content.xml" manifest:media-type="text/xml"/></manifest:manifest>')
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as bundle:
        bundle.writestr(zipfile.ZipInfo('mimetype'), mime, zipfile.ZIP_STORED)
        bundle.writestr('content.xml', content, zipfile.ZIP_DEFLATED)
        bundle.writestr('META-INF/manifest.xml', manifest, zipfile.ZIP_DEFLATED)


def to_json(sheets) -> str:
    def value_of(value):
        if value is None or isinstance(value, (str, bool, int)):
            return value
        if isinstance(value, float):
            return value if math.isfinite(value) else str(value)
        return as_text(value)

    result = {}
    for name, (_old, rows) in zip(sheet_names([n for n, _r in sheets]), sheets):
        header = rows[0] if rows else []
        if header and all(isinstance(h, str) and h for h in header) and len(set(header)) == len(header) and all(len(r) <= len(header) for r in rows):
            result[name] = [{key: value_of(row[i]) if i < len(row) else None for i, key in enumerate(header)} for row in rows[1:]]
        else:
            result[name] = [[value_of(v) for v in row] for row in rows]
    return json.dumps(result, ensure_ascii=False, indent=2) + '\n'


def clean(rows, trim: bool, empty: bool, duplicates: bool):
    out, seen, removed_empty, removed_dup = [], set(), 0, 0
    for index, row in enumerate(rows):
        if trim:
            row = [re.sub(r'[ \t\xa0]+', ' ', v).strip() if isinstance(v, str) else v for v in row]
        if empty and all(v in (None, '') for v in row):
            removed_empty += 1
            continue
        if duplicates and index:
            key = tuple((type(v).__name__, v) for v in row)
            if key in seen:
                removed_dup += 1
                continue
            seen.add(key)
        out.append(row)
    if empty and out:                                   # colunas inteiramente vazias
        width = max(len(r) for r in out)
        keep = [c for c in range(width) if any(c < len(r) and r[c] not in (None, '') for r in out)]
        out = [[r[c] if c < len(r) else None for c in keep] for r in out]
    return out, removed_empty, removed_dup


def _export(sheets, kind: str, work: Path, stem: str, options: dict):
    """Um arquivo para XLSX/ODS/JSON; um por aba para CSV/TSV."""
    if kind in ('xlsx', 'ods', 'json'):
        target = work / f'saida.{kind}'
        if kind == 'json':
            target.write_text(to_json(sheets), encoding='utf-8')
        else:
            (write_xlsx if kind == 'xlsx' else write_ods)(sheets, target)
        return [(target, stem, kind)], []
    delimiter = '\t' if kind == 'tsv' else options['sheet_delim']
    delimiter = ';' if delimiter == 'semicolon' else ',' if delimiter == 'comma' else delimiter
    decimal = ',' if options['sheet_decimal'] == 'comma' else '.'
    outputs, changed = [], 0
    for number, (name, (_old, rows)) in enumerate(zip(sheet_names([n for n, _r in sheets]), sheets), 1):
        target = work / f'aba{number}'
        changed += write_delimited(rows, target, delimiter, decimal, options['sheet_formulas'] == 'protect')
        outputs.append((target, stem if len(sheets) == 1 else f'{stem}-{name}', kind))
    empty = [o for o in outputs if o[0].stat().st_size <= 3]      # abas vazias não viram arquivo
    outputs = [o for o in outputs if o not in empty]
    notes = [f'{changed} célula(s) que pareciam fórmula receberam um apóstrofo na frente, por segurança.'] if changed else []
    return outputs, notes


def run(target: str, paths: list[Path], job: dict, work: Path) -> tuple[list[tuple[Path, str, str]], list[str]]:
    tool = formtools.BY_TARGET[target]
    options = formtools.read_options(tool, job)
    if len(paths) < tool.min_files:
        raise SheetError(f'Escolha pelo menos {tool.min_files} planilhas.')
    budget = _Budget()
    loaded = [load(path, budget) for path in paths]
    notes = list(dict.fromkeys(note for _s, found in loaded for note in found))
    sheets, stem = loaded[0][0], paths[0].stem
    if target == formtools.SHEET_INFO:
        lines = [f'Arquivo: {paths[0].name}', f'Tamanho: {paths[0].stat().st_size} bytes', f'Abas: {len(sheets)}', '']
        for name, rows in sheets:
            width = max((len(r) for r in rows), default=0)
            lines.append(f'{name}: {len(rows)} linha(s) × {width} coluna(s)')
            if rows:
                lines.append('  Primeira linha: ' + ' | '.join(as_text(v) for v in rows[0])[:300])
        report = work / 'relatorio'
        report.write_text('\n'.join(lines + notes) + '\n', encoding='utf-8')
        return [(report, f'{stem}-informacoes', 'txt')], notes
    if target == formtools.SHEET_CLEAN:
        cleaned, empty, dup = [], 0, 0
        for name, rows in sheets:
            rows, e, d = clean(rows, options['sheet_trim'] == 'yes', options['sheet_empty'] == 'yes', options['sheet_dup'] == 'yes')
            empty, dup = empty + e, dup + d
            cleaned.append((name, rows))
        if empty:
            notes.append(f'{empty} linha(s) vazia(s) removida(s).')
        if dup:
            notes.append(f'{dup} linha(s) repetida(s) removida(s).')
        sheets, stem = cleaned, f'{stem}-limpa'
        kind = paths[0].suffix.lower().lstrip('.')
        options = {**options, 'sheet_delim': {';': 'semicolon', ',': 'comma'}.get(sniff(decode(paths[0].read_bytes())[0]), 'comma') if kind == 'csv' else 'comma',
                   'sheet_decimal': 'point', 'sheet_formulas': 'protect'}
    else:
        kind = options['sheet_format']
        if target == formtools.SHEET_JOIN:
            if options['sheet_join'] == 'stack':
                rows = []
                for found, _notes in loaded:
                    for _name, part in found:
                        skip = 1 if rows and part and part[0] == rows[0] else 0      # cabeçalho repetido
                        rows += part[skip:]
                sheets = [('Dados', rows)]
            else:
                sheets = [(name if len(found) > 1 else path.stem, rows) for path, (found, _n) in zip(paths, loaded) for name, rows in found]
                if len(sheets) > MAX_SHEETS:
                    raise SheetError(f'O resultado teria mais de {MAX_SHEETS} abas.')
            stem = f'{stem}-unida'
        else:
            stem = f'{stem}-convertida'
    if not any(rows for _n, rows in sheets):
        raise SheetError('Não sobrou nenhum dado; nada foi salvo.')
    outputs, more = _export(sheets, kind, work, stem, options)
    return outputs, notes + more
