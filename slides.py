"""Apresentações (núcleo sem Qt): lê PPTX e ODP (texto, notas, imagens) e cria PPTX a partir de imagens ou PDF.

A leitura usa zip + defusedxml com os mesmos limites dos documentos; só a criação usa o `python-pptx`.
PPTX criado aqui é **visual**: cada slide é uma imagem, o texto não fica editável.
"""
from __future__ import annotations

import posixpath
from pathlib import Path

import documents
import formtools

A = '{http://schemas.openxmlformats.org/drawingml/2006/main}'
P = '{http://schemas.openxmlformats.org/presentationml/2006/main}'
R = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
ODF = 'urn:oasis:names:tc:opendocument:xmlns:'
DRAW, TEXT, PRES = (f'{{{ODF}{n}:1.0}}' for n in ('drawing', 'text', 'presentation'))
MAX_SLIDES = 500
MAX_CREATE = 200
MAX_PIXELS = 50_000_000
LONG_SIDE = 2400
IMAGE_INPUTS = frozenset({'.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tif', '.tiff', '.gif'})
EMU = 914_400


class SlideError(ValueError):
    pass


def _paragraphs_pptx(tree) -> list[str]:
    out = []
    # o número do slide nas notas é um campo automático, não texto da pessoa
    skip = set()
    for shape in tree.iter(P + 'sp'):
        holder = shape.find(f'{P}nvSpPr/{P}nvPr/{P}ph')
        if holder is not None and holder.get('type') in ('sldNum', 'dt', 'ftr', 'hdr', 'sldImg'):
            skip.update(id(node) for node in shape.iter(A + 'p'))
    for paragraph in tree.iter(A + 'p'):
        if id(paragraph) in skip:
            continue
        text = ''.join((node.text or '') if node.tag == A + 't' else '\n' for node in paragraph.iter() if node.tag in (A + 't', A + 'br'))
        if text.strip():
            out.append(text)
    return out


def _rels(bundle, part: str) -> list[dict]:
    name = posixpath.join(posixpath.dirname(part), '_rels', posixpath.basename(part) + '.rels')
    if name not in bundle.namelist():
        return []
    found = []
    for rel in documents.xml(bundle, name):
        target = rel.get('Target', '')
        if rel.get('TargetMode') != 'External':
            target = target.lstrip('/') if target.startswith('/') else posixpath.normpath(posixpath.join(posixpath.dirname(part), target))
        found.append({'id': rel.get('Id'), 'type': rel.get('Type', ''), 'target': target})
    return found


def _from_pptx(path: Path) -> list[dict]:
    with documents.open_package(path) as bundle:
        presentation = documents.xml(bundle, 'ppt/presentation.xml')
        targets = {rel['id']: rel['target'] for rel in _rels(bundle, 'ppt/presentation.xml')}
        slides = []
        for entry in presentation.iter(P + 'sldId'):
            part = targets.get(entry.get(R + 'id'))
            if not part:
                continue
            if len(slides) >= MAX_SLIDES:
                raise SlideError(f'A apresentação passa de {MAX_SLIDES} slides.')
            tree = documents.xml(bundle, part)
            notes = []
            for rel in _rels(bundle, part):
                if rel['type'].endswith('/notesSlide'):
                    notes = _paragraphs_pptx(documents.xml(bundle, rel['target']))
            slides.append({'texts': _paragraphs_pptx(tree), 'notes': notes, 'hidden': tree.get('show') == '0'})
    return slides


def _from_odp(path: Path) -> list[dict]:
    with documents.open_package(path) as bundle:
        root = documents.xml(bundle, 'content.xml')

    def text_of(node, depth=0):
        if depth > 40:
            raise SlideError('A apresentação tem aninhamento demais.')
        out = node.text or ''
        for child in node:
            if child.tag == TEXT + 's':
                out += ' '
            elif child.tag in (TEXT + 'tab', TEXT + 'line-break'):
                out += '\t' if child.tag == TEXT + 'tab' else '\n'
            elif child.tag != TEXT + 'page-number':
                out += text_of(child, depth + 1)
            out += child.tail or ''
        return out

    slides = []
    for page in root.iter(DRAW + 'page'):
        if len(slides) >= MAX_SLIDES:
            raise SlideError(f'A apresentação passa de {MAX_SLIDES} slides.')
        notes_node = page.find(PRES + 'notes')
        noted = {id(p) for p in notes_node.iter(TEXT + 'p')} if notes_node is not None else set()
        texts = [text_of(p) for p in page.iter(TEXT + 'p') if id(p) not in noted]
        notes = [text_of(p) for p in notes_node.iter(TEXT + 'p')] if notes_node is not None else []
        slides.append({'texts': [t for t in texts if t.strip()], 'notes': [t for t in notes if t.strip()], 'hidden': False})
    return slides


def load(path: Path) -> list[dict]:
    reader = {'.pptx': _from_pptx, '.odp': _from_odp}.get(path.suffix.lower())
    if reader is None:
        raise SlideError('Use PPTX ou ODP (PPT antigo ainda não).')
    slides = reader(path)
    if not slides:
        raise SlideError('A apresentação não tem slides.')
    return slides


def to_blocks(slides: list[dict], with_notes: bool) -> list[dict]:
    blocks = []
    for number, slide in enumerate(slides, 1):
        blocks.append(documents.block('heading', [documents.run_(f'Slide {number}' + (' (oculto)' if slide['hidden'] else ''))], 2))
        blocks += [documents.block('para', [documents.run_(text)]) for text in slide['texts']]
        if with_notes and slide['notes']:
            blocks.append(documents.block('quote', [documents.run_('Notas: ' + '\n'.join(slide['notes']))]))
    return blocks


def info_report(path: Path) -> str:
    slides = load(path)
    suffix = path.suffix.lower()
    lines = [f'Arquivo: {path.name}', f'Tamanho: {path.stat().st_size} bytes', f'Slides: {len(slides)}',
             f'Slides com notas: {sum(bool(s["notes"]) for s in slides)}', f'Slides ocultos: {sum(s["hidden"] for s in slides)}',
             f'Palavras nos slides: {sum(len(t.split()) for s in slides for t in s["texts"])}']
    with documents.open_package(path) as bundle:
        names = set(bundle.namelist())
        lines.append(f'Imagens: {len(documents.media_members(bundle, suffix))}')
        meta = 'docProps/core.xml' if suffix == '.pptx' else 'meta.xml'
        if meta in names:
            tree = documents.xml(bundle, meta)
            for label, key in (('Título', 'title'), ('Autor', 'creator'), ('Autor inicial', 'initial-creator'), ('Modificado por', 'lastModifiedBy'),
                               ('Criado em', 'created'), ('Criado em', 'creation-date')):
                value = documents._property(tree, key)
                if value:
                    lines.append(f'{label}: {value}')
        if any(n.lower().endswith('vbaproject.bin') or n.startswith('Basic/') for n in names):
            lines.append('Atenção: há macros (não são executadas aqui).')
    return '\n'.join(lines) + '\n'


# ---------------------------------------------------------------- criação

def _frames(paths: list[Path], work: Path):
    """Gera (arquivo de imagem pronto, largura, altura) para cada imagem ou página de PDF."""
    from PIL import Image, ImageOps
    count = 0
    for path in paths:
        suffix = path.suffix.lower()
        if suffix == '.pdf':
            import pypdfium2
            try:
                document = pypdfium2.PdfDocument(path)
            except pypdfium2.PdfiumError as error:
                raise SlideError(f'Não foi possível abrir «{path.name}» (corrompido ou com senha).') from error
            try:
                for index in range(len(document)):
                    count += 1
                    if count > MAX_CREATE:
                        raise SlideError(f'São no máximo {MAX_CREATE} slides.')
                    page = document[index]
                    width, height = page.get_size()
                    scale = min(150 / 72, LONG_SIDE / max(width, height, 1))
                    image = page.render(scale=scale).to_pil().convert('RGB')
                    out = work / f'quadro{count}.png'
                    image.save(out)
                    yield out, image.width, image.height
            finally:
                document.close()
        elif suffix in IMAGE_INPUTS:
            count += 1
            if count > MAX_CREATE:
                raise SlideError(f'São no máximo {MAX_CREATE} slides.')
            try:
                with Image.open(path) as original:
                    if original.width * original.height > MAX_PIXELS:
                        raise SlideError(f'«{path.name}» tem pixels demais.')
                    image = ImageOps.exif_transpose(original)
                    image.thumbnail((LONG_SIDE, LONG_SIDE))
                    photo = suffix in ('.jpg', '.jpeg')
                    image = image.convert('RGB' if photo else 'RGBA')
            except (OSError, Image.DecompressionBombError) as error:
                raise SlideError(f'Não foi possível abrir a imagem «{path.name}».') from error
            out = work / f'quadro{count}.{"jpg" if photo else "png"}'
            image.save(out, **({'quality': 92} if photo else {}))
            yield out, image.width, image.height
        else:
            raise SlideError('Para criar slides, use imagens (PNG, JPEG, WebP, BMP, TIFF, GIF) ou PDF.')


def create(paths: list[Path], target: Path, work: Path, size: str, fit: str) -> int:
    from pptx import Presentation
    frames = list(_frames(paths, work))
    if not frames:
        raise SlideError('Não há nada para colocar nos slides.')
    if size == 'auto':
        ratio = frames[0][1] / frames[0][2]
        slide_width, slide_height = (13.333, 13.333 / ratio) if ratio >= 1 else (7.5 * ratio, 7.5)
        slide_width, slide_height = max(1.0, min(56.0, slide_width)), max(1.0, min(56.0, slide_height))
    else:
        slide_width, slide_height = {'16:9': (13.333, 7.5), '4:3': (10.0, 7.5)}[size]
    presentation = Presentation()
    presentation.slide_width, presentation.slide_height = int(slide_width * EMU), int(slide_height * EMU)
    blank = presentation.slide_layouts[6]
    total_width, total_height = presentation.slide_width, presentation.slide_height
    for image, width, height in frames:
        pick = max if fit == 'fill' else min
        scale = pick(total_width / width, total_height / height)
        shown_width, shown_height = int(width * scale), int(height * scale)
        slide = presentation.slides.add_slide(blank)
        picture = slide.shapes.add_picture(str(image), (total_width - shown_width) // 2, (total_height - shown_height) // 2, shown_width, shown_height)
        if fit == 'fill':               # o excesso é recortado, não sai do slide
            horizontal, vertical = max(0.0, (shown_width - total_width) / shown_width / 2), max(0.0, (shown_height - total_height) / shown_height / 2)
            picture.crop_left = picture.crop_right = horizontal
            picture.crop_top = picture.crop_bottom = vertical
            picture.left, picture.top = max(0, picture.left), max(0, picture.top)
            picture.width, picture.height = min(total_width, shown_width), min(total_height, shown_height)
    properties = presentation.core_properties
    properties.author = properties.last_modified_by = properties.title = ''
    presentation.save(target)
    return len(frames)


def run(target: str, paths: list[Path], job: dict, work: Path) -> tuple[list[tuple[Path, str, str]], list[str]]:
    tool = formtools.BY_TARGET[target]
    options = formtools.read_options(tool, job)
    path, stem = paths[0], paths[0].stem
    out = work / 'saida'
    if target == formtools.SLIDE_CREATE:
        create(paths, out, work, options['slide_size'], options['slide_fit'])
        return [(out, f'{stem}-slides', 'pptx')], ['Cada slide é uma imagem: o texto não fica editável.']
    if path.suffix.lower() not in ('.pptx', '.odp'):
        raise SlideError('Use PPTX ou ODP.')
    if target == formtools.SLIDE_IMAGES:
        folder = work / 'imagens'
        folder.mkdir()
        if not documents.extract_images(path, folder):
            raise SlideError('A apresentação não tem imagens incorporadas.')
        return [(folder, f'{stem}-imagens', '')], []
    if target == formtools.SLIDE_INFO:
        out.write_text(info_report(path), encoding='utf-8')
        return [(out, f'{stem}-informacoes', 'txt')], []
    if target == formtools.SLIDE_CLEAN:
        notes = documents.clean_copy(path, out)
        return [(out, f'{stem}-limpa', path.suffix.lower().lstrip('.'))], notes
    blocks = to_blocks(load(path), options['slide_notes'] == 'yes')
    kind = options['slide_format']
    result, notes = documents.write(blocks, kind, work, stem)
    return [(result, f'{stem}-texto', kind)], ['Só o texto é levado; para manter a aparência use «PDF fiel».', *notes]
