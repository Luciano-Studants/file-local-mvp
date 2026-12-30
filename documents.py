"""Documentos (núcleo sem Qt): lê TXT, Markdown, HTML, DOCX e ODT; grava TXT, Markdown, HTML, DOCX e PDF.

Leva o **conteúdo** (títulos, parágrafos, negrito/itálico, links, listas, tabelas e código), não o layout.
Entrada hostil: tamanhos limitados, XML sem DTD (defusedxml), nada é executado nem baixado.
"""
from __future__ import annotations

import html
import re
import zipfile
import zlib
from html.parser import HTMLParser
from pathlib import Path
from xml.etree.ElementTree import ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring
from markdown_it import MarkdownIt

import formtools
from textio import decode

MAX_TEXT_BYTES = 10 * 1024 * 1024
MAX_PART = 50 * 1024 * 1024
MAX_EXPANDED = 256 * 1024 * 1024
MAX_MEMBERS = 10_000
MAX_BLOCKS = 50_000
TEXT_SUFFIXES = frozenset({'.txt', '.md', '.markdown', '.html', '.htm'})
IMAGE_EXT = frozenset({'.png', '.jpg', '.jpeg', '.gif', '.bmp', '.tif', '.tiff', '.emf', '.wmf', '.svg', '.webp'})
W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
ODF = 'urn:oasis:names:tc:opendocument:xmlns:'
TEXT, TABLE, STYLE, FO = (f'{{{ODF}{n}}}' for n in ('text:1.0', 'table:1.0', 'style:1.0', 'xsl-fo-compatible:1.0'))
XLINK = '{http://www.w3.org/1999/xlink}'


class DocumentError(ValueError):
    pass


def block(kind: str, runs=(), level: int = 0, ordered: bool = False, rows=None) -> dict:
    return {'type': kind, 'runs': list(runs), 'level': level, 'ordered': ordered, 'rows': rows or []}


def run_(text: str, bold=False, italic=False, href=''):
    return (text, bool(bold), bool(italic), href or '')


def plain(runs) -> str:
    return ''.join(r[0] for r in runs)


# ---------------------------------------------------------------- leitura de texto

def _read_text(path: Path) -> tuple[str, str | None]:
    with path.open('rb') as handle:
        data = handle.read(MAX_TEXT_BYTES + 1)
    if len(data) > MAX_TEXT_BYTES:
        raise DocumentError('O texto passa de 10 MiB.')
    return decode(data)


def _from_txt(text: str) -> list[dict]:
    return [block('para', [run_(chunk.strip('\n'))]) for chunk in re.split(r'\n\s*\n', text) if chunk.strip()]


def _inline(token) -> list:
    runs, bold, italic, href = [], 0, 0, ''
    for child in token.children or []:
        kind = child.type
        if kind == 'strong_open':
            bold += 1
        elif kind == 'strong_close':
            bold -= 1
        elif kind == 'em_open':
            italic += 1
        elif kind == 'em_close':
            italic -= 1
        elif kind == 'link_open':
            href = child.attrGet('href') or ''
        elif kind == 'link_close':
            href = ''
        elif kind in ('text', 'code_inline'):
            runs.append(run_(child.content, bold, italic, href))
        elif kind in ('softbreak', 'hardbreak'):
            runs.append(run_('\n' if kind == 'hardbreak' else ' ', bold, italic, href))
        elif kind == 'image':
            runs.append(run_(f'[imagem: {child.content or "sem descrição"}]', bold, italic, href))
    return runs


def _from_markdown(text: str) -> list[dict]:
    blocks, lists, quote, heading, table, row = [], [], 0, 0, None, None
    for token in MarkdownIt('commonmark', {'html': False}).enable('table').parse(text):
        kind = token.type
        if kind in ('bullet_list_open', 'ordered_list_open'):
            lists.append(kind.startswith('ordered'))
        elif kind in ('bullet_list_close', 'ordered_list_close'):
            lists.pop()
        elif kind == 'blockquote_open':
            quote += 1
        elif kind == 'blockquote_close':
            quote -= 1
        elif kind == 'heading_open':
            heading = int(token.tag[1])
        elif kind == 'heading_close':
            heading = 0
        elif kind == 'table_open':
            table = []
        elif kind == 'table_close':
            blocks.append(block('table', rows=table))
            table = None
        elif kind == 'tr_open':
            row = []
        elif kind == 'tr_close':
            table.append(row)
        elif kind == 'inline':
            runs = _inline(token)
            if table is not None:
                row.append(plain(runs))
            elif heading:
                blocks.append(block('heading', runs, heading))
            elif lists:
                blocks.append(block('item', runs, len(lists) - 1, lists[-1]))
            else:
                blocks.append(block('quote' if quote else 'para', runs))
        elif kind in ('fence', 'code_block'):
            blocks.append(block('code', [run_(token.content.rstrip('\n'))]))
    return blocks


class _Html(HTMLParser):
    BLOCKS = {'p', 'div', 'section', 'article', 'header', 'footer', 'main', 'nav', 'aside', 'blockquote', 'figure', 'figcaption', 'dt', 'dd'}
    SKIP = {'script', 'style', 'template', 'noscript', 'title', 'svg', 'iframe', 'object'}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.runs, self.lists = [], [], []
        self.skip = self.bold = self.italic = self.pre = self.quote = 0
        self.heading, self.href, self.table, self.cell = 0, '', None, None

    def flush(self):
        text = plain(self.runs)
        if text.strip():
            runs = self.runs
            if not self.pre:
                runs = [run_(re.sub(r'[ \t\r\f]+', ' ', t), b, i, h) for t, b, i, h in runs]
                runs[0] = (runs[0][0].lstrip(), *runs[0][1:])
                runs[-1] = (runs[-1][0].rstrip(), *runs[-1][1:])
            if self.pre:
                self.blocks.append(block('code', [run_(text.strip('\n'))]))
            elif self.heading:
                self.blocks.append(block('heading', runs, self.heading))
            elif self.lists:
                self.blocks.append(block('item', runs, len(self.lists) - 1, self.lists[-1]))
            else:
                self.blocks.append(block('quote' if self.quote else 'para', runs))
        self.runs = []

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        if tag in ('b', 'strong'):
            self.bold += 1
        elif tag in ('i', 'em'):
            self.italic += 1
        elif tag == 'a':
            self.href = dict(attrs).get('href') or ''
        elif tag == 'br':
            self.add('\n')
        elif tag == 'img':
            self.add(f'[imagem: {dict(attrs).get("alt") or "sem descrição"}]')
        elif tag == 'table':
            self.flush()
            self.table = [] if self.table is None else self.table
        elif tag == 'tr' and self.table is not None:
            self.table.append([])
        elif tag in ('td', 'th') and self.table is not None:
            self.cell = []
        elif self.cell is None:
            if re.fullmatch(r'h[1-6]', tag):
                self.flush()
                self.heading = int(tag[1])
            elif tag in ('ul', 'ol'):
                self.flush()
                self.lists.append(tag == 'ol')
            elif tag == 'pre':
                self.flush()
                self.pre += 1
            elif tag in self.BLOCKS or tag == 'li':
                self.flush()
                self.quote += tag == 'blockquote'

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag in ('b', 'strong'):
            self.bold = max(0, self.bold - 1)
        elif tag in ('i', 'em'):
            self.italic = max(0, self.italic - 1)
        elif tag == 'a':
            self.href = ''
        elif tag in ('td', 'th') and self.cell is not None and self.table:
            self.table[-1].append(' '.join(''.join(self.cell).split()))
            self.cell = None
        elif tag == 'table' and self.table is not None:
            if any(self.table):
                self.blocks.append(block('table', rows=self.table))
            self.table = self.cell = None
        elif self.cell is None:
            if re.fullmatch(r'h[1-6]', tag):
                self.flush()
                self.heading = 0
            elif tag in ('ul', 'ol'):
                self.flush()
                if self.lists:
                    self.lists.pop()
            elif tag == 'pre':
                self.flush()
                self.pre = max(0, self.pre - 1)
            elif tag in self.BLOCKS or tag == 'li':
                self.flush()
                if tag == 'blockquote':
                    self.quote = max(0, self.quote - 1)

    def add(self, text):
        if self.cell is not None:
            self.cell.append(text)
        else:
            self.runs.append(run_(text, self.bold, self.italic, self.href))

    def handle_data(self, data):
        if not self.skip:
            self.add(data if self.pre else data.replace('\n', ' '))


def _from_html(text: str) -> list[dict]:
    parser = _Html()
    parser.feed(text)
    parser.close()
    parser.flush()
    return parser.blocks


# ---------------------------------------------------------------- DOCX / ODT

def open_package(path: Path) -> zipfile.ZipFile:
    try:
        bundle = zipfile.ZipFile(path)
    except (zipfile.BadZipFile, OSError) as error:
        raise DocumentError('O documento está corrompido ou não é um DOCX/ODT de verdade.') from error
    infos = bundle.infolist()
    if len(infos) > MAX_MEMBERS or sum(i.file_size for i in infos) > MAX_EXPANDED:
        bundle.close()
        raise DocumentError('O documento é grande demais quando descompactado.')
    if any(i.flag_bits & 1 for i in infos):
        bundle.close()
        raise DocumentError('O documento é protegido por senha.')
    return bundle


def part(bundle, name: str) -> bytes:
    try:
        info = bundle.getinfo(name)
        if info.file_size > MAX_PART:
            raise DocumentError('Uma parte do documento é grande demais.')
        with bundle.open(info) as source:
            data = source.read(MAX_PART + 1)
    except KeyError:
        raise DocumentError(f'Falta a parte «{name}»: o arquivo não é um documento válido (ou tem senha).')
    except (zipfile.BadZipFile, zlib.error, EOFError, NotImplementedError) as error:
        raise DocumentError('O documento está corrompido.') from error
    if len(data) > MAX_PART:
        raise DocumentError('Uma parte do documento é grande demais.')
    return data


def xml(bundle, name: str):
    try:
        return fromstring(part(bundle, name), forbid_dtd=True)
    except (ParseError, DefusedXmlException) as error:
        raise DocumentError('O documento tem XML inválido ou perigoso.') from error


def _docx_runs(element, links, href=''):
    for child in element:
        if child.tag == W + 'r':
            props = child.find(W + 'rPr')
            on = lambda name: props is not None and props.find(W + name) is not None and props.find(W + name).get(W + 'val') not in ('0', 'false')
            pieces = []
            for node in child:
                if node.tag == W + 't':
                    pieces.append(node.text or '')
                elif node.tag == W + 'tab':
                    pieces.append('\t')
                elif node.tag in (W + 'br', W + 'cr'):
                    pieces.append('\n')
            if pieces:
                yield run_(''.join(pieces), on('b'), on('i'), href)
        elif child.tag == W + 'hyperlink':
            yield from _docx_runs(child, links, links.get(child.get(R + 'id'), ''))
        elif child.tag in (W + 'ins', W + 'smartTag', W + 'sdt', W + 'sdtContent', W + 'fldSimple'):
            yield from _docx_runs(child, links, href)


def _from_docx(path: Path) -> list[dict]:
    with open_package(path) as bundle:
        names = set(bundle.namelist())
        root = xml(bundle, 'word/document.xml')
        styles, numbering, links = {}, {}, {}
        if 'word/styles.xml' in names:
            for style in xml(bundle, 'word/styles.xml').iter(W + 'style'):
                name = style.find(W + 'name')
                if name is not None:
                    styles[style.get(W + 'styleId')] = (name.get(W + 'val') or '').lower()
        if 'word/numbering.xml' in names:
            tree = xml(bundle, 'word/numbering.xml')
            formats = {}
            for abstract in tree.iter(W + 'abstractNum'):
                for level in abstract.iter(W + 'lvl'):
                    fmt = level.find(W + 'numFmt')
                    formats[(abstract.get(W + 'abstractNumId'), level.get(W + 'ilvl'))] = fmt.get(W + 'val') if fmt is not None else 'bullet'
            for num in tree.iter(W + 'num'):
                ref = num.find(W + 'abstractNumId')
                if ref is not None:
                    numbering[num.get(W + 'numId')] = {lvl: fmt for (aid, lvl), fmt in formats.items() if aid == ref.get(W + 'val')}
        if 'word/_rels/document.xml.rels' in names:
            for rel in xml(bundle, 'word/_rels/document.xml.rels'):
                if rel.get('TargetMode') == 'External':
                    links[rel.get('Id')] = rel.get('Target')
    body = root.find(W + 'body')
    if body is None:
        raise DocumentError('O documento não tem corpo de texto.')
    blocks: list[dict] = []

    def paragraph(element):
        runs = list(_docx_runs(element, links))
        if not plain(runs).strip():
            return
        props = element.find(W + 'pPr')
        style, num = '', None
        if props is not None:
            ref = props.find(W + 'pStyle')
            style = styles.get(ref.get(W + 'val'), ref.get(W + 'val', '').lower()) if ref is not None else ''
            num = props.find(W + 'numPr')
        heading = re.fullmatch(r'(?:heading|título|titulo)\s*([1-9])', style)
        if heading or style == 'title':
            blocks.append(block('heading', runs, min(6, int(heading.group(1))) if heading else 1))
        elif num is not None or style.startswith('list'):
            level_node = num.find(W + 'ilvl') if num is not None else None
            level = level_node.get(W + 'val', '0') if level_node is not None else '0'
            id_node = num.find(W + 'numId') if num is not None else None
            fmt = numbering.get(id_node.get(W + 'val') if id_node is not None else None, {}).get(level, 'bullet')
            ordered = fmt != 'bullet' or 'number' in style
            blocks.append(block('item', runs, min(8, int(level)) if level.isdigit() else 0, ordered))
        else:
            blocks.append(block('quote' if 'quote' in style else 'para', runs))

    def walk(element):
        for child in element:
            if len(blocks) > MAX_BLOCKS:
                raise DocumentError('O documento tem parágrafos demais.')
            if child.tag == W + 'p':
                paragraph(child)
            elif child.tag == W + 'tbl':
                rows = [[' '.join(filter(None, (plain(_docx_runs(p, links)) for p in cell.iter(W + 'p')))) for cell in row.findall(W + 'tc')]
                        for row in child.findall(W + 'tr')]
                blocks.append(block('table', rows=rows))
            elif child.tag in (W + 'sdt', W + 'sdtContent', W + 'ins'):
                walk(child)

    walk(body)
    return blocks


def _from_odt(path: Path) -> list[dict]:
    with open_package(path) as bundle:
        root = xml(bundle, 'content.xml')
    marks = {}
    for style in root.iter(STYLE + 'style'):
        props = style.find(STYLE + 'text-properties')
        if props is not None:
            marks[style.get(STYLE + 'name')] = (props.get(FO + 'font-weight') == 'bold', props.get(FO + 'font-style') == 'italic')
    numbered = {s.get(STYLE + 'name') for s in root.iter(TEXT + 'list-style') if s.find(TEXT + 'list-level-style-number') is not None}

    def runs_of(element, bold=False, italic=False, href='', depth=0):
        if depth > 60:
            raise DocumentError('O documento tem aninhamento demais.')
        if element.text:
            yield run_(element.text, bold, italic, href)
        for child in element:
            if child.tag == TEXT + 's':
                yield run_(' ' * min(1000, int(child.get(TEXT + 'c', '1') or 1)), bold, italic, href)
            elif child.tag == TEXT + 'tab':
                yield run_('\t', bold, italic, href)
            elif child.tag == TEXT + 'line-break':
                yield run_('\n', bold, italic, href)
            elif child.tag in (TEXT + 'span', TEXT + 'a'):
                b, i = marks.get(child.get(TEXT + 'style-name'), (False, False))
                yield from runs_of(child, bold or b, italic or i, child.get(XLINK + 'href', href), depth + 1)
            if child.tail:
                yield run_(child.tail, bold, italic, href)

    blocks: list[dict] = []

    def walk(element, lists=()):
        if len(lists) > 20:
            raise DocumentError('O documento tem aninhamento demais.')
        for child in element:
            if len(blocks) > MAX_BLOCKS:
                raise DocumentError('O documento tem parágrafos demais.')
            if child.tag == TEXT + 'h':
                level = child.get(TEXT + 'outline-level', '1')
                blocks.append(block('heading', runs_of(child), min(6, int(level)) if level.isdigit() else 1))
            elif child.tag == TEXT + 'p':
                runs = list(runs_of(child))
                if plain(runs).strip():
                    blocks.append(block('item', runs, len(lists) - 1, lists[-1]) if lists else block('para', runs))
            elif child.tag == TEXT + 'list':
                walk(child, (*lists, child.get(TEXT + 'style-name') in numbered if child.get(TEXT + 'style-name') else bool(lists and lists[-1])))
            elif child.tag == TABLE + 'table':
                rows = [[' '.join(plain(runs_of(p)) for p in cell.iter(TEXT + 'p')) for cell in row.findall(TABLE + 'table-cell')]
                        for row in child.iter(TABLE + 'table-row')]
                blocks.append(block('table', rows=rows))
            else:
                walk(child, lists)

    body = root.find(f'{{{ODF}office:1.0}}body')
    walk(body if body is not None else root)
    return blocks


def load(path: Path) -> tuple[list[dict], list[str]]:
    suffix = path.suffix.lower()
    note = None
    try:
        if suffix == '.docx':
            blocks = _from_docx(path)
        elif suffix == '.odt':
            blocks = _from_odt(path)
        elif suffix in TEXT_SUFFIXES:
            text, note = _read_text(path)
            blocks = (_from_markdown if suffix in ('.md', '.markdown') else _from_html if suffix in ('.html', '.htm') else _from_txt)(text)
        else:
            raise DocumentError('Use TXT, MD, HTML, DOCX ou ODT.')
    except RecursionError as error:
        raise DocumentError('O documento tem aninhamento demais.') from error
    if len(blocks) > MAX_BLOCKS:
        raise DocumentError('O documento tem parágrafos demais.')
    if not blocks:
        if suffix in ('.html', '.htm'):
            raise DocumentError('A página não tem texto visível. Sites compilados (React, Vue etc.) montam o texto com JavaScript, que não é executado aqui; abra a página no navegador e salve como PDF ou como «HTML completo».')
        raise DocumentError('O documento não tem texto.')
    return blocks, [note] if note else []


# ---------------------------------------------------------------- escrita

def to_txt(blocks) -> str:
    out, counters, previous = [], {}, ''
    for b in blocks:
        if b['type'] == 'item':
            level = b['level']
            counters = {k: v for k, v in counters.items() if k <= level}
            counters[level] = counters.get(level, 0) + 1 if b['ordered'] else 0      # marcador reinicia a numeração
            marker = f'{counters[level]}. ' if b['ordered'] else '- '
            text = '  ' * level + marker + plain(b['runs'])
        else:
            counters = {}
            text = '\n'.join('\t'.join(row) for row in b['rows']) if b['type'] == 'table' else plain(b['runs'])
        if out:
            out.append('\n' if previous == b['type'] == 'item' else '\n\n')
        out.append(text)
        previous = b['type']
    return ''.join(out) + '\n'


def _md_escape(text: str) -> str:
    return re.sub(r'([\\`*_\[\]<>|])', r'\\\1', text)


def _md_runs(runs) -> str:
    merged = []
    for text, bold, italic, href in runs:
        if merged and merged[-1][1:] == [bold, italic, href]:
            merged[-1][0] += text
        else:
            merged.append([text, bold, italic, href])
    out = ''
    for text, bold, italic, href in merged:
        core = text.strip()
        if not core:
            out += text
            continue
        lead, trail = text[:len(text) - len(text.lstrip())], text[len(text.rstrip()):]
        mark = '**' * bold + '*' * italic
        piece = f'{mark}{_md_escape(core)}{mark}'
        if safe_link(href):
            piece = f'[{piece}]({href.replace(" ", "%20").replace(")", "%29")})'
        out += lead + piece + trail
    out = out.replace('\n', '  \n')
    return re.sub(r'(?m)^(\s*)([#+\-]|\d+(?=\.\s))', lambda m: m[1] + (m[2] + '\\' if m[2].isdigit() else '\\' + m[2]), out)


def to_markdown(blocks) -> str:
    out, previous = [], ''
    for b in blocks:
        kind = b['type']
        if kind == 'heading':
            text = '#' * b['level'] + ' ' + _md_runs(b['runs'])
        elif kind == 'item':
            text = '   ' * b['level'] + ('1. ' if b['ordered'] else '- ') + _md_runs(b['runs'])
        elif kind == 'quote':
            text = '> ' + _md_runs(b['runs']).replace('\n', '\n> ')
        elif kind == 'code':
            code = plain(b['runs'])
            fence = '```'
            while fence in code:
                fence += '`'
            text = f'{fence}\n{code}\n{fence}'
        elif kind == 'table':
            width = max((len(r) for r in b['rows']), default=1) or 1
            rows = [[_md_escape(c).replace('\n', ' ') for c in r] + [''] * (width - len(r)) for r in b['rows']] or [['']]
            rows.insert(1, ['---'] * width)
            text = '\n'.join('| ' + ' | '.join(r) + ' |' for r in rows)
        else:
            text = _md_runs(b['runs'])
        if out:
            out.append('\n' if previous == kind == 'item' else '\n\n')
        out.append(text)
        previous = kind
    return ''.join(out) + '\n'


def safe_link(href: str) -> bool:
    return href.lower().startswith(('http://', 'https://', 'mailto:'))


def _html_runs(runs) -> str:
    out = ''
    for text, bold, italic, href in runs:
        piece = html.escape(text).replace('\n', '<br>')
        if italic:
            piece = f'<em>{piece}</em>'
        if bold:
            piece = f'<strong>{piece}</strong>'
        if safe_link(href):
            piece = f'<a href="{html.escape(href)}">{piece}</a>'
        out += piece
    return out


def html_body(blocks) -> str:
    body, stack = [], []

    def close(depth):
        while len(stack) > depth:
            body.append(f'</li></{stack.pop()}>')

    for b in blocks:
        kind = b['type']
        if kind == 'item':
            depth, tag = b['level'] + 1, 'ol' if b['ordered'] else 'ul'
            close(depth)
            if len(stack) == depth:
                if stack[-1] != tag:
                    close(depth - 1)
                else:
                    body.append('</li>')
            while len(stack) < depth:
                body.append(f'<{tag}>')
                stack.append(tag)
                if len(stack) < depth:
                    body.append('<li>')
            body.append(f'<li>{_html_runs(b["runs"])}')
            continue
        close(0)
        if kind == 'heading':
            body.append(f'<h{b["level"]}>{_html_runs(b["runs"])}</h{b["level"]}>')
        elif kind == 'code':
            body.append(f'<pre><code>{html.escape(plain(b["runs"]))}</code></pre>')
        elif kind == 'table':
            rows = ''.join('<tr>' + ''.join(f'<td>{html.escape(c)}</td>' for c in r) + '</tr>' for r in b['rows'])
            body.append(f'<table>{rows}</table>')
        elif kind == 'quote':
            body.append(f'<blockquote><p>{_html_runs(b["runs"])}</p></blockquote>')
        else:
            body.append(f'<p>{_html_runs(b["runs"])}</p>')
    close(0)
    return '\n'.join(body)


def to_html(blocks, title: str) -> str:
    style = 'body{font-family:sans-serif;max-width:46rem;margin:2rem auto;padding:0 1rem;line-height:1.5}table{border-collapse:collapse}td{border:1px solid #999;padding:.3em .6em}pre{white-space:pre-wrap}'
    return (f'<!doctype html>\n<html lang="pt-BR">\n<head>\n<meta charset="utf-8">\n<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'">\n'
            f'<title>{html.escape(title)}</title>\n<style>{style}</style>\n</head>\n<body>\n' + html_body(blocks) + '\n</body>\n</html>\n')


_XML_BAD = re.compile('[^\t\n\r\x20-퟿-�\U00010000-\U0010ffff]')


def xml_escape(text: str) -> str:
    return html.escape(_XML_BAD.sub('', text))


def to_docx(blocks, target: Path) -> None:
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'
    links: dict[str, str] = {}

    def run_xml(text, bold, italic, href, extra=''):
        props = ('<w:b/>' if bold else '') + ('<w:i/>' if italic else '') + extra
        pieces = []
        for token in re.split(r'([\n\t])', text):
            if token == '\n':
                pieces.append('<w:br/>')
            elif token == '\t':
                pieces.append('<w:tab/>')
            elif token:
                pieces.append(f'<w:t xml:space="preserve">{xml_escape(token)}</w:t>')
        xml_ = f'<w:r>{"<w:rPr>" + props + "</w:rPr>" if props else ""}{"".join(pieces)}</w:r>'
        if safe_link(href):
            rid = links.setdefault(href, f'rLink{len(links) + 1}')
            xml_ = f'<w:hyperlink r:id="{rid}">{xml_}</w:hyperlink>'
        return xml_

    def para(runs, style='', num=None, extra=''):
        props = f'<w:pStyle w:val="{style}"/>' if style else ''
        if num:
            props += f'<w:numPr><w:ilvl w:val="{num[1]}"/><w:numId w:val="{num[0]}"/></w:numPr>'
        return f'<w:p>{"<w:pPr>" + props + "</w:pPr>" if props else ""}{"".join(run_xml(*r, extra) for r in runs)}</w:p>'

    body, number_id, in_ordered = [], 1, False
    ordered_ids: list[int] = []
    for b in blocks:
        kind = b['type']
        if kind != 'item':
            in_ordered = False
        if kind == 'heading':
            body.append(para(b['runs'], f'Heading{b["level"]}'))
        elif kind == 'item':
            if b['ordered'] and not in_ordered:
                number_id += 1                       # cada lista numerada recomeça em 1
                ordered_ids.append(number_id)
                in_ordered = True
            body.append(para(b['runs'], 'ListParagraph', (number_id if b['ordered'] else 1, min(b['level'], 8))))
        elif kind == 'code':
            body.append(para(b['runs'], 'Code'))
        elif kind == 'quote':
            body.append(para(b['runs'], 'Quote'))
        elif kind == 'table':
            width = max((len(r) for r in b['rows']), default=1) or 1
            border = ''.join(f'<w:{s} w:val="single" w:sz="4" w:color="808080"/>' for s in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'))
            rows = ''.join('<w:tr>' + ''.join(f'<w:tc><w:tcPr><w:tcW w:w="{9000 // width}" w:type="dxa"/></w:tcPr>{para([run_(c)])}</w:tc>' for c in r + [''] * (width - len(r))) + '</w:tr>' for r in b['rows'])
            grid = ''.join(f'<w:gridCol w:w="{9000 // width}"/>' for _ in range(width))
            body.append(f'<w:tbl><w:tblPr><w:tblW w:w="5000" w:type="pct"/><w:tblBorders>{border}</w:tblBorders></w:tblPr><w:tblGrid>{grid}</w:tblGrid>{rows}</w:tbl><w:p/>')
        else:
            body.append(para(b['runs']))
    section = '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1134" w:right="1134" w:bottom="1134" w:left="1134" w:header="708" w:footer="708" w:gutter="0"/></w:sectPr>'
    document = f'<w:document {ns}><w:body>{"".join(body)}{section}</w:body></w:document>'

    def style(sid, name, size=0, bold=False, extra_p='', extra_r=''):
        run_props = ('<w:b/>' if bold else '') + (f'<w:sz w:val="{size}"/>' if size else '') + extra_r
        return f'<w:style w:type="paragraph" w:styleId="{sid}"><w:name w:val="{name}"/><w:basedOn w:val="Normal"/><w:pPr>{extra_p}</w:pPr><w:rPr>{run_props}</w:rPr></w:style>'

    styles = (f'<w:styles {ns}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/><w:sz w:val="22"/></w:rPr></w:rPrDefault>'
              '<w:pPrDefault><w:pPr><w:spacing w:after="120"/></w:pPr></w:pPrDefault></w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>'
              + ''.join(style(f'Heading{n}', f'heading {n}', max(22, 36 - 4 * (n - 1)), True, f'<w:keepNext/><w:outlineLvl w:val="{n - 1}"/>') for n in range(1, 7))
              + style('ListParagraph', 'List Paragraph', extra_p='<w:spacing w:after="40"/>') + style('Quote', 'Quote', extra_p='<w:ind w:left="567"/>', extra_r='<w:i/>')
              + style('Code', 'Code', 20, extra_r='<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/>') + '</w:styles>')

    def abstract(aid, fmt):
        levels = ''.join(f'<w:lvl w:ilvl="{n}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/><w:lvlText w:val="{"•" if fmt == "bullet" else "%" + str(n + 1) + "."}"/>'
                         f'<w:pPr><w:ind w:left="{720 * (n + 1)}" w:hanging="360"/></w:pPr></w:lvl>' for n in range(9))
        return f'<w:abstractNum w:abstractNumId="{aid}">{levels}</w:abstractNum>'

    numbering = (f'<w:numbering {ns}>{abstract(0, "bullet")}{abstract(1, "decimal")}<w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>'
                 + ''.join(f'<w:num w:numId="{i}"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride></w:num>' for i in ordered_ids) + '</w:numbering>')
    main = 'application/vnd.openxmlformats-officedocument.wordprocessingml.'
    types = ('<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/>'
             + ''.join(f'<Override PartName="/word/{n}.xml" ContentType="{main}{k}+xml"/>' for n, k in (('document', 'document.main'), ('styles', 'styles'), ('numbering', 'numbering'))) + '</Types>')
    base = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/'
    rels = f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="{base}officeDocument" Target="word/document.xml"/></Relationships>'
    doc_rels = ('<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                f'<Relationship Id="rId1" Type="{base}styles" Target="styles.xml"/><Relationship Id="rId2" Type="{base}numbering" Target="numbering.xml"/>'
                + ''.join(f'<Relationship Id="{rid}" Type="{base}hyperlink" Target="{xml_escape(url)}" TargetMode="External"/>' for url, rid in links.items()) + '</Relationships>')
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as bundle:
        for name, data in (('[Content_Types].xml', types), ('_rels/.rels', rels), ('word/document.xml', document), ('word/styles.xml', styles),
                           ('word/numbering.xml', numbering), ('word/_rels/document.xml.rels', doc_rels)):
            bundle.writestr(zipfile.ZipInfo(name), '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>' + data, zipfile.ZIP_DEFLATED)


def to_pdf(blocks, target: Path) -> int:
    """PDF pesquisável com fontes padrão (A4). Devolve quantos caracteres não existiam na fonte e viraram «?»."""
    from pypdf._codecs.core_font_metrics import CORE_FONT_METRICS
    width, height, margin = 595.0, 842.0, 56.0
    fonts = ['Helvetica', 'Helvetica-Bold', 'Helvetica-Oblique', 'Helvetica-BoldOblique', 'Courier']
    metrics = [CORE_FONT_METRICS[name].character_widths for name in fonts]
    missing = 0
    pages: list[list[str]] = [[]]
    y = height - margin

    def measure(text, font, size):
        return sum(metrics[font].get(ch, 600 if font == 4 else 556) for ch in text) * size / 1000

    def clean(text):
        nonlocal missing
        text = text.replace('\t', '    ')
        out = ''.join(ch for ch in text if ch == '\n' or ord(ch) >= 32)
        encoded = out.encode('cp1252', errors='replace').decode('cp1252')
        missing += encoded.count('?') - out.count('?')
        return encoded

    def emit(line, size, indent):
        nonlocal y
        leading = size * 1.35
        if y - leading < margin:
            pages.append([])
            if len(pages) > 2000:
                raise DocumentError('O resultado passaria de 2000 páginas.')
            y = height - margin
        y -= leading
        x = margin + indent
        for text, font in line:
            escaped = text.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')
            pages[-1].append(f'BT /F{font} {size} Tf {x:.2f} {y:.2f} Td ({escaped}) Tj ET')
            x += measure(text, font, size)

    def flow(runs, size, indent, prefix='', keep_spaces=False):
        limit = width - 2 * margin - indent
        line, used = ([(prefix, 0)], measure(prefix, 0, size)) if prefix else ([], 0.0)
        for text, bold, italic, _href in runs:
            font = 4 if keep_spaces else (1 if bold else 0) + (2 if italic else 0)
            for token in re.findall(r'\n|[^\S\n]+|\S+', clean(text)):
                if token == '\n':
                    emit(line, size, indent)
                    line, used = [], 0.0
                    continue
                size_of = measure(token, font, size)
                if used + size_of > limit and line:
                    emit(line, size, indent)
                    line, used = [], 0.0
                    if token.isspace() and not keep_spaces:
                        continue
                while measure(token, font, size) > limit:           # palavra maior que a linha
                    cut = len(token) - 1
                    while cut > 1 and measure(token[:cut], font, size) > limit:
                        cut -= 1
                    emit([(token[:cut], font)], size, indent)
                    token = token[cut:]
                line.append((token, font))
                used += measure(token, font, size)
        if line:
            emit(line, size, indent)

    counters: dict[int, int] = {}
    for b in blocks:
        kind = b['type']
        if kind != 'item':
            counters = {}
        if kind == 'heading':
            size = max(12, 22 - 3 * (b['level'] - 1))
            y -= size * .5
            flow([(t, True, i, h) for t, _b, i, h in b['runs']], size, 0)
        elif kind == 'item':
            level = b['level']
            counters = {k: v for k, v in counters.items() if k <= level}
            counters[level] = counters.get(level, 0) + 1 if b['ordered'] else 0      # marcador reinicia a numeração
            flow(b['runs'], 11, 14 * (level + 1), f'{counters[level]}. ' if b['ordered'] else '• ')
        elif kind == 'code':
            flow(b['runs'], 9, 14, keep_spaces=True)
        elif kind == 'quote':
            flow(b['runs'], 11, 24)
        elif kind == 'table':
            for row in b['rows']:
                flow([run_('  |  '.join(row))], 10, 8)
        else:
            flow(b['runs'], 11, 0)
        y -= 3 if kind == 'item' else 8

    objects = [b'<< /Type /Catalog /Pages 2 0 R >>', b'']
    first_font = 3
    for name in fonts:
        objects.append(f'<< /Type /Font /Subtype /Type1 /BaseFont /{name} /Encoding /WinAnsiEncoding >>'.encode())
    resources = ' '.join(f'/F{i} {first_font + i} 0 R' for i in range(len(fonts)))
    kids = []
    for content in pages:
        data = zlib.compress('\n'.join(content).encode('cp1252', errors='replace'))
        objects.append(b'<< /Length %d /Filter /FlateDecode >>\nstream\n' % len(data) + data + b'\nendstream')
        objects.append(f'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {width:.0f} {height:.0f}] /Resources << /Font << {resources} >> >> /Contents {len(objects)} 0 R >>'.encode())
        kids.append(f'{len(objects)} 0 R')
    objects[1] = f'<< /Type /Pages /Count {len(kids)} /Kids [{" ".join(kids)}] >>'.encode()
    out = bytearray(b'%PDF-1.7\n%\xe2\xe3\xcf\xd3\n')
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b'%d 0 obj\n' % number + body + b'\nendobj\n'
    start = len(out)
    out += b'xref\n0 %d\n0000000000 65535 f \n' % (len(objects) + 1) + b''.join(b'%010d 00000 n \n' % o for o in offsets)
    out += b'trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n' % (len(objects) + 1, start)
    target.write_bytes(bytes(out))
    return missing


def write(blocks, kind: str, work: Path, title: str) -> tuple[Path, list[str]]:
    target, notes = work / 'saida', []
    if kind == 'docx':
        to_docx(blocks, target)
    elif kind == 'epub':
        import epub
        epub.create(blocks, target, title)
    elif kind == 'pdf':
        missing = to_pdf(blocks, target)
        if missing:
            notes.append(f'{missing} caractere(s) não existem nas fontes do PDF e viraram «?». Use DOCX ou HTML para preservá-los.')
    else:
        text = to_html(blocks, title) if kind == 'html' else to_markdown(blocks) if kind == 'md' else to_txt(blocks)
        target.write_bytes(text.encode('utf-8'))
    return target, notes


# ---------------------------------------------------------------- imagens, informações, limpeza, codificação

def media_members(bundle, suffix):
    prefix = {'.docx': 'word/media/', '.pptx': 'ppt/media/'}.get(suffix, 'Pictures/')
    return [i for i in bundle.infolist() if i.filename.startswith(prefix) and Path(i.filename).suffix.lower() in IMAGE_EXT]


def extract_images(path: Path, folder: Path) -> int:
    with open_package(path) as bundle:
        members = media_members(bundle, path.suffix.lower())
        for number, info in enumerate(members, 1):
            # o nome vem do app, não do documento
            (folder / f'imagem-{number:03d}{Path(info.filename).suffix.lower()}').write_bytes(part(bundle, info.filename))
    return len(members)


def _property(tree, local: str) -> str:
    for node in tree.iter():
        if node.tag.rsplit('}', 1)[-1] == local and node.text:
            return node.text.strip()[:200]
    return ''


def info_report(path: Path) -> str:
    blocks, notes = load(path)
    text = to_txt(blocks)
    lines = [f'Arquivo: {path.name}', f'Tamanho: {path.stat().st_size} bytes', f'Parágrafos e blocos: {len(blocks)}',
             f'Palavras: {len(text.split())}', f'Caracteres: {len(text)}', f'Tabelas: {sum(b["type"] == "table" for b in blocks)}']
    suffix = path.suffix.lower()
    if suffix in ('.docx', '.odt'):
        with open_package(path) as bundle:
            names = set(bundle.namelist())
            lines.append(f'Imagens: {len(media_members(bundle, suffix))}')
            meta = 'docProps/core.xml' if suffix == '.docx' else 'meta.xml'
            if meta in names:
                tree = xml(bundle, meta)
                for label, key in (('Título', 'title'), ('Autor', 'creator'), ('Autor inicial', 'initial-creator'), ('Modificado por', 'lastModifiedBy'),
                                   ('Assunto', 'subject'), ('Criado em', 'created'), ('Criado em', 'creation-date')):
                    value = _property(tree, key)
                    if value:
                        lines.append(f'{label}: {value}')
            if 'word/comments.xml' in names:
                lines.append('Atenção: o documento tem comentários.')
            if suffix == '.docx' and re.search(rb'<w:(ins|del) ', part(bundle, 'word/document.xml')):
                lines.append('Atenção: o documento tem alterações controladas.')
            if any(n.lower().endswith('vbaproject.bin') or n.startswith('Basic/') for n in names):
                lines.append('Atenção: o documento tem macros (não são executadas aqui).')
    return '\n'.join(lines + notes) + '\n'


_EMPTY_CORE = (b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
               b'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/"/>')
_EMPTY_APP = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties"/>'
_EMPTY_CUSTOM = b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/custom-properties"/>'
_EMPTY_META = (b'<?xml version="1.0" encoding="UTF-8"?><office:document-meta xmlns:office="urn:oasis:names:tc:opendocument:xmlns:office:1.0" office:version="1.2"><office:meta/></office:document-meta>')


def clean_copy(path: Path, target: Path) -> list[str]:
    suffix = path.suffix.lower()
    with open_package(path) as bundle, zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as out:
        for info in bundle.infolist():
            name = info.filename
            if name.startswith(('docProps/thumbnail', 'Thumbnails/')):
                continue                                   # miniatura é uma prévia do conteúdo
            data = b'' if info.is_dir() else part(bundle, name)
            if suffix in ('.docx', '.pptx'):
                data = {'docProps/core.xml': _EMPTY_CORE, 'docProps/app.xml': _EMPTY_APP, 'docProps/custom.xml': _EMPTY_CUSTOM}.get(name, data)
                if name == '_rels/.rels':
                    data = re.sub(rb'<Relationship\b[^>]*Target="/?docProps/thumbnail[^>]*/>', b'', data)
                elif name in ('ppt/commentAuthors.xml', 'ppt/authors.xml'):
                    data = re.sub(rb'\b(name|initials|userId)="[^"]*"', rb'\1=""', data)
                elif name.startswith('word/') and name.endswith('.xml'):
                    data = re.sub(rb'\b(w\d*:(?:author|initials|userId))="[^"]*"', rb'\1=""', data)
                    data = re.sub(rb'\bw:date="[^"]*"', b'w:date="2000-01-01T00:00:00Z"', data)
            elif name == 'meta.xml':
                data = _EMPTY_META
            elif name in ('content.xml', 'styles.xml'):
                data = re.sub(rb'<dc:(creator|date)>[^<]*</dc:\1>', rb'<dc:\1></dc:\1>', data) if b'<dc:creator>' in data else data
            entry = zipfile.ZipInfo(name)                  # sem datas do original
            out.writestr(entry, data, zipfile.ZIP_STORED if name == 'mimetype' else zipfile.ZIP_DEFLATED)
    return ['Comentários e alterações controladas continuam no documento (sem o nome do autor).']


def recode(path: Path, encoding: str, eol: str) -> tuple[bytes, list[str]]:
    text, note = _read_text(path)
    text = text.replace('\n', '\r\n' if eol == 'crlf' else '\n')
    try:
        data = text.encode(encoding)
    except UnicodeEncodeError as error:
        raise DocumentError(f'O caractere «{text[error.start]}» não existe em Windows-1252; escolha UTF-8.') from error
    return data, [note] if note else []


def run(target: str, paths: list[Path], job: dict, work: Path) -> tuple[list[tuple[Path, str, str]], list[str]]:
    tool = formtools.BY_TARGET[target]
    options = formtools.read_options(tool, job)
    if len(paths) < tool.min_files:
        raise DocumentError(f'Escolha pelo menos {tool.min_files} documentos.')
    path, stem = paths[0], paths[0].stem
    suffix = path.suffix.lower()
    if target == formtools.DOC_ENCODE:
        if suffix not in TEXT_SUFFIXES:
            raise DocumentError('A codificação vale para arquivos de texto (TXT, MD, HTML).')
        data, notes = recode(path, options['doc_encoding'], options['doc_eol'])
        out = work / 'saida'
        out.write_bytes(data)
        return [(out, f'{stem}-codificado', suffix.lstrip('.'))], notes
    if target in (formtools.DOC_IMAGES, formtools.DOC_CLEAN) and suffix not in ('.docx', '.odt'):
        raise DocumentError('Esta ferramenta aceita DOCX ou ODT.')
    if target == formtools.DOC_IMAGES:
        folder = work / 'imagens'
        folder.mkdir()
        if not extract_images(path, folder):
            raise DocumentError('O documento não tem imagens incorporadas.')
        return [(folder, f'{stem}-imagens', '')], []
    if target == formtools.DOC_CLEAN:
        out = work / 'saida'
        notes = clean_copy(path, out)
        return [(out, f'{stem}-limpo', suffix.lstrip('.'))], notes
    if target == formtools.DOC_INFO:
        out = work / 'relatorio'
        out.write_text(info_report(path), encoding='utf-8')
        return [(out, f'{stem}-informacoes', 'txt')], []
    blocks, notes = [], []
    for item in paths:
        found, more = load(item)
        blocks += found
        notes += more
        if len(blocks) > MAX_BLOCKS:
            raise DocumentError('O resultado teria parágrafos demais.')
    kind = options['doc_format']
    out, more = write(blocks, kind, work, stem)
    return [(out, f'{stem}-{"unido" if target == formtools.DOC_JOIN else "convertido"}', kind)], list(dict.fromkeys(notes + more))
