"""EPUB (núcleo sem Qt): lê o texto na ordem do livro, informações, capa e metadados; cria EPUB 3.

Entrada hostil: mesmos limites dos documentos, XML sem DTD, caminhos internos que não saem do arquivo.
Livro com DRM é recusado; nada é decifrado.
"""
from __future__ import annotations

import datetime as dt
import html
import posixpath
import re
import uuid
import zipfile
from pathlib import Path
from urllib.parse import unquote

import documents
import formtools

OPF = '{http://www.idpf.org/2007/opf}'
DC = '{http://purl.org/dc/elements/1.1/}'
ENC = '{http://www.w3.org/2001/04/xmlenc#}'
FONT_OBFUSCATION = {'http://www.idpf.org/2008/embedding', 'http://ns.adobe.com/pdf/enc#RC'}


class EpubError(ValueError):
    pass


def _resolve(base: str, href: str) -> str:
    name = posixpath.normpath(posixpath.join(posixpath.dirname(base), unquote(href.split('#')[0])))
    if name.startswith(('/', '..')):
        raise EpubError('O EPUB aponta para fora do próprio arquivo.')
    return name


def _open(path: Path):
    """(zip, caminho do OPF, raiz do OPF)."""
    if path.suffix.lower() != '.epub':
        raise EpubError('Use um arquivo .epub.')
    bundle = documents.open_package(path)
    try:
        names = set(bundle.namelist())
        if 'META-INF/encryption.xml' in names:
            tree = documents.xml(bundle, 'META-INF/encryption.xml')
            if any(m.get('Algorithm') not in FONT_OBFUSCATION for m in tree.iter(ENC + 'EncryptionMethod')):
                raise EpubError('O livro é protegido por DRM; o app não remove proteções.')
        container = documents.xml(bundle, 'META-INF/container.xml')
        root = next((e for e in container.iter() if e.tag.endswith('}rootfile')), None)
        if root is None or not root.get('full-path'):
            raise EpubError('O EPUB não informa onde está o livro (container.xml).')
        opf = _resolve('', root.get('full-path'))
        return bundle, opf, documents.xml(bundle, opf)
    except BaseException:
        bundle.close()
        raise


def _manifest(tree) -> dict[str, dict]:
    return {item.get('id'): dict(item.attrib) for item in tree.iter(OPF + 'item') if item.get('id') and item.get('href')}


def _metadata(tree) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {}
    for key in ('title', 'creator', 'language', 'publisher', 'date', 'description', 'identifier', 'subject', 'rights'):
        values = [(e.text or '').strip()[:500] for e in tree.iter(DC + key)]
        found[key] = [v for v in values if v]
    return found


def read_blocks(path: Path) -> tuple[list[dict], dict]:
    bundle, opf, tree = _open(path)
    with bundle:
        manifest = _manifest(tree)
        blocks: list[dict] = []
        total = 0
        for ref in tree.iter(OPF + 'itemref'):
            item = manifest.get(ref.get('idref'))
            if not item or 'html' not in item.get('media-type', ''):
                continue
            data = documents.part(bundle, _resolve(opf, item['href']))
            total += len(data)
            if total > documents.MAX_TEXT_BYTES * 3:
                raise EpubError('O texto do livro passa de 30 MiB.')
            text = data.decode('utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig', errors='replace')
            blocks += documents._from_html(text)
            if len(blocks) > documents.MAX_BLOCKS:
                raise EpubError('O livro tem parágrafos demais.')
    if not blocks:
        raise EpubError('O livro não tem texto (pode ser só de imagens).')
    return blocks, _metadata(tree)


def cover(path: Path) -> tuple[bytes, str]:
    bundle, opf, tree = _open(path)
    with bundle:
        manifest = _manifest(tree)
        item = next((i for i in manifest.values() if 'cover-image' in i.get('properties', '').split()), None)
        if item is None:
            wanted = next((m.get('content') for m in tree.iter(OPF + 'meta') if m.get('name') == 'cover'), None)
            item = manifest.get(wanted)
        if item is None:
            item = next((i for key, i in manifest.items() if 'cover' in key.lower() and i.get('media-type', '').startswith('image/')), None)
        suffix = {'image/jpeg': 'jpg', 'image/png': 'png', 'image/gif': 'gif', 'image/webp': 'webp', 'image/svg+xml': 'svg'}.get((item or {}).get('media-type'))
        if not item or not suffix:
            raise EpubError('Este livro não declara uma capa.')
        return documents.part(bundle, _resolve(opf, item['href'])), suffix


def info_report(path: Path) -> str:
    bundle, opf, tree = _open(path)
    with bundle:
        names = bundle.namelist()
        manifest = _manifest(tree)
        problems = []
        if names[0] != 'mimetype' or bundle.getinfo(names[0]).compress_type != zipfile.ZIP_STORED:
            problems.append('«mimetype» não é o primeiro item sem compressão.')
        elif documents.part(bundle, 'mimetype').strip() != b'application/epub+zip':
            problems.append('«mimetype» tem conteúdo errado.')
        present = set(names)
        missing = [i['href'] for i in manifest.values() if '://' not in i['href'] and _resolve(opf, i['href']) not in present]
        if missing:
            problems.append(f'{len(missing)} item(ns) listado(s) não existem no arquivo: ' + ', '.join(missing[:5]))
        if any('://' in i['href'] for i in manifest.values()):
            problems.append('Há recursos que apontam para a internet.')
        spine = [r.get('idref') for r in tree.iter(OPF + 'itemref')]
        if not spine or any(i not in manifest for i in spine):
            problems.append('A ordem de leitura (spine) está vazia ou aponta para itens inexistentes.')
        data = _metadata(tree)
        for key, label in (('title', 'título'), ('language', 'idioma'), ('identifier', 'identificador')):
            if not data[key]:
                problems.append(f'Falta o {label} nos metadados.')
        scripts = sum(i.get('media-type', '').endswith('javascript') for i in manifest.values())
        version = tree.get('version', '?')
    labels = {'title': 'Título', 'creator': 'Autor', 'language': 'Idioma', 'publisher': 'Editora', 'date': 'Data', 'subject': 'Assunto', 'rights': 'Direitos', 'description': 'Descrição'}
    lines = [f'Arquivo: {path.name}', f'EPUB versão: {version}', *(f'{label}: {"; ".join(data[key])}' for key, label in labels.items() if data[key]),
             f'Capítulos na ordem de leitura: {len(spine)}', f'Imagens: {sum(i.get("media-type", "").startswith("image/") for i in manifest.values())}']
    if scripts:
        lines.append(f'Scripts: {scripts} (nunca executados aqui)')
    lines.append('')
    lines += ['Verificação básica: nenhum problema.'] if not problems else ['Problemas encontrados:', *problems]
    return '\n'.join(lines) + '\n'


def set_metadata(path: Path, target: Path, title: str, author: str) -> None:
    bundle, opf, _tree = _open(path)
    with bundle:
        original = documents.part(bundle, opf)
        encoding = 'utf-16' if original.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
        text = original.decode(encoding)
        for tag, value in (('title', title), ('creator', author)):
            if not value:
                continue
            escaped = html.escape(value, quote=False)
            pattern = re.compile(rf'(<(?:dc:){tag}\b[^>]*?(?<!/)>)(.*?)(</dc:{tag}>)', re.S)
            if pattern.search(text):
                text = pattern.sub(lambda m: m[1] + escaped + m[3], text, count=1)
            else:
                entry = f'<dc:{tag} xmlns:dc="http://purl.org/dc/elements/1.1/">{escaped}</dc:{tag}>'
                text, count = re.subn(r'(</(?:opf:)?metadata>)', lambda m: entry + m[1], text, count=1)
                if not count:
                    raise EpubError('O EPUB não tem a seção de metadados.')
        with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as out:
            out.writestr(zipfile.ZipInfo('mimetype'), 'application/epub+zip', zipfile.ZIP_STORED)
            for info in bundle.infolist():
                if info.filename == 'mimetype' or info.is_dir():
                    continue
                data = re.sub(r'encoding=(["\'])UTF-16\1', 'encoding="UTF-8"', text, flags=re.I).encode('utf-8') if info.filename == opf else documents.part(bundle, info.filename)
                out.writestr(info.filename, data, zipfile.ZIP_DEFLATED)


def create(blocks: list[dict], target: Path, title: str) -> None:
    """EPUB 3 mínimo: um capítulo por título de nível 1, com índice."""
    chapters: list[list[dict]] = [[]]
    for item in blocks:
        if item['type'] == 'heading' and item['level'] == 1 and chapters[-1]:
            chapters.append([])
        chapters[-1].append(item)

    def page(heading: str, body: str, extra: str = '') -> str:
        return ('<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE html>\n'
                f'<html xmlns="http://www.w3.org/1999/xhtml"{extra} xml:lang="pt-BR" lang="pt-BR">\n<head><title>{documents.xml_escape(heading)}</title></head>\n<body>\n{body}\n</body>\n</html>\n')

    files, index = [], []
    for number, chapter in enumerate(chapters, 1):
        heading = next((documents.plain(b['runs']) for b in chapter if b['type'] == 'heading'), '') or (title if len(chapters) == 1 else f'Parte {number}')
        body = documents._XML_BAD.sub('', documents.html_body(chapter)).replace('<br>', '<br/>')
        files.append((f'cap{number}.xhtml', page(heading, body)))
        index.append(f'<li><a href="cap{number}.xhtml">{documents.xml_escape(heading)}</a></li>')
    nav = page('Sumário', f'<nav epub:type="toc"><h1>Sumário</h1><ol>{"".join(index)}</ol></nav>', ' xmlns:epub="http://www.idpf.org/2007/ops"')
    manifest = ''.join(f'<item id="c{n}" href="{name}" media-type="application/xhtml+xml"/>' for n, (name, _d) in enumerate(files, 1))
    spine = ''.join(f'<itemref idref="c{n}"/>' for n in range(1, len(files) + 1))
    now = dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
    package = ('<?xml version="1.0" encoding="UTF-8"?>\n<package xmlns="http://www.idpf.org/2007/opf" version="3.0" unique-identifier="id">'
               f'<metadata xmlns:dc="http://purl.org/dc/elements/1.1/"><dc:identifier id="id">urn:uuid:{uuid.uuid4()}</dc:identifier>'
               f'<dc:title>{documents.xml_escape(title)}</dc:title><dc:language>pt-BR</dc:language><meta property="dcterms:modified">{now}</meta></metadata>'
               f'<manifest><item id="nav" href="nav.xhtml" media-type="application/xhtml+xml" properties="nav"/>{manifest}</manifest><spine>{spine}</spine></package>')
    container = ('<?xml version="1.0" encoding="UTF-8"?>\n<container version="1.0" xmlns="urn:oasis:names:tc:opendocument:xmlns:container">'
                 '<rootfiles><rootfile full-path="OEBPS/content.opf" media-type="application/oebps-package+xml"/></rootfiles></container>')
    with zipfile.ZipFile(target, 'w', zipfile.ZIP_DEFLATED) as out:
        out.writestr(zipfile.ZipInfo('mimetype'), 'application/epub+zip', zipfile.ZIP_STORED)
        for name, data in (('META-INF/container.xml', container), ('OEBPS/content.opf', package), ('OEBPS/nav.xhtml', nav), *((f'OEBPS/{n}', d) for n, d in files)):
            out.writestr(name, data, zipfile.ZIP_DEFLATED)


def run(target: str, paths: list[Path], job: dict, work: Path) -> tuple[list[tuple[Path, str, str]], list[str]]:
    options = formtools.read_options(formtools.BY_TARGET[target], job)
    path, stem = paths[0], paths[0].stem
    out = work / 'saida'
    if target == formtools.EPUB_INFO:
        out.write_text(info_report(path), encoding='utf-8')
        return [(out, f'{stem}-informacoes', 'txt')], []
    if target == formtools.EPUB_COVER:
        data, suffix = cover(path)
        out.write_bytes(data)
        return [(out, f'{stem}-capa', suffix)], []
    if target == formtools.EPUB_META:
        title, author = options['epub_title'].strip(), options['epub_author'].strip()
        if not title and not author:
            raise EpubError('Preencha o título ou o autor.')
        set_metadata(path, out, documents._XML_BAD.sub('', title), documents._XML_BAD.sub('', author))
        return [(out, f'{stem}-editado', 'epub')], []
    blocks, _data = read_blocks(path)
    kind = options['epub_format']
    result, notes = documents.write(blocks, kind, work, stem)
    return [(result, f'{stem}-convertido', kind)], ['Imagens e aparência do livro não são levadas.', *notes]
