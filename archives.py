"""Arquivos compactados (núcleo sem Qt, só biblioteca padrão): ZIP, TAR (gz/bz2/xz) e GZ/BZ2/XZ de um arquivo só.

O conteúdo de um compactado é hostil. Nunca se usa `extractall`: cada nome é validado (nada de `..`, caminho absoluto,
unidade, fluxo alternativo ou nome reservado do Windows), links e dispositivos são ignorados com aviso, os bytes são
contados enquanto saem (bomba de compressão) e qualquer problema descarta tudo — não há extração pela metade.
"""
from __future__ import annotations

import bz2
import gzip
import lzma
import shutil
import stat
import tarfile
import zipfile
import zlib
from pathlib import Path

import formtools

MAX_MEMBERS = 10_000
MAX_EXPANDED = 512 * 1024 * 1024
MAX_DEPTH = 20
MAX_NAME = 180
CHUNK = 1024 * 1024
_SINGLE = {'.gz': gzip.open, '.bz2': bz2.open, '.xz': lzma.open}
_RESERVED = {'CON', 'PRN', 'AUX', 'NUL', *(f'COM{i}' for i in range(1, 10)), *(f'LPT{i}' for i in range(1, 10))}
_BROKEN = (zipfile.BadZipFile, tarfile.TarError, zlib.error, lzma.LZMAError, EOFError, OSError, NotImplementedError)


class ArchiveError(ValueError):
    pass


def base_stem(name: str) -> str:
    lower = name.lower()
    for suffix in ('.tar.gz', '.tar.bz2', '.tar.xz'):
        if lower.endswith(suffix):
            return name[:-len(suffix)]
    return Path(name).stem


def kind_of(path: Path) -> str:
    lower = path.name.lower()
    if lower.endswith('.zip'):
        return 'zip'
    if lower.endswith(('.tar', '.tgz', '.tar.gz', '.tar.bz2', '.tar.xz')):
        return 'tar'
    if path.suffix.lower() in _SINGLE:
        return 'single'
    raise ArchiveError('Formato não suportado. Use ZIP, TAR, TAR.GZ, TGZ, TAR.BZ2, TAR.XZ, GZ, BZ2 ou XZ (RAR e 7z ainda não).')


def safe_parts(name: str) -> tuple[str, ...]:
    """Componentes de um nome de membro, ou erro. Recusar é melhor que «consertar» um nome malicioso."""
    text = name.replace('\\', '/')
    if text.startswith('/'):
        raise ArchiveError(f'Caminho absoluto dentro do arquivo: «{name[:80]}».')
    parts = tuple(part for part in text.split('/') if part not in ('', '.'))
    if len(parts) > MAX_DEPTH:
        raise ArchiveError('Há pastas aninhadas demais dentro do arquivo.')
    for part in parts:
        if (part == '..' or len(part) > MAX_NAME or part.endswith((' ', '.')) or part.split('.')[0].upper() in _RESERVED
                or any(ch in '<>:"|?*' or ord(ch) < 32 for ch in part)):
            raise ArchiveError(f'Nome perigoso ou inválido dentro do arquivo: «{name[:80]}».')
    return parts


def _members(path: Path, kind: str):
    """Gera `(nome, é_pasta, tamanho_declarado, abrir, ignorado_por)` para cada membro."""
    if kind == 'zip':
        with zipfile.ZipFile(path, metadata_encoding='cp850') as bundle:
            infos = bundle.infolist()
            if len(infos) > MAX_MEMBERS:
                raise ArchiveError(f'O arquivo tem mais de {MAX_MEMBERS} itens.')
            for info in infos:
                if info.flag_bits & 0x1:
                    raise ArchiveError('O ZIP é protegido por senha; ainda não é possível abri-lo aqui.')
                mode = info.external_attr >> 16
                skip = 'link ou arquivo especial' if stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR) else None
                yield info.filename, info.is_dir(), info.file_size, lambda info=info: bundle.open(info), skip
    elif kind == 'tar':
        with tarfile.open(path, 'r:*') as bundle:
            for number, info in enumerate(bundle, 1):
                if number > MAX_MEMBERS:
                    raise ArchiveError(f'O arquivo tem mais de {MAX_MEMBERS} itens.')
                if info.size > MAX_EXPANDED:
                    raise ArchiveError('O conteúdo expandido passa de 512 MiB.')
                skip = None if info.isreg() or info.isdir() else 'link ou arquivo especial'
                yield info.name, info.isdir(), info.size if info.isreg() else 0, lambda info=info: bundle.extractfile(info), skip
    else:
        yield base_stem(path.name), False, 0, lambda: _SINGLE[path.suffix.lower()](path, 'rb'), None


def walk(path: Path, destination: Path | None = None, read: bool = True) -> tuple[list[tuple[str, int, bool]], list[str]]:
    """Percorre o arquivo validando tudo; grava em `destination` se informado. Devolve (itens, ignorados)."""
    kind = kind_of(path)
    items, skipped, total, files, folders = [], [], 0, set(), set()
    try:
        for name, is_dir, declared, opener, skip in _members(path, kind):
            parts = safe_parts(name)
            if not parts:
                continue
            if skip:
                skipped.append(f'{name} ({skip})')
                continue
            keys = [part.casefold() for part in parts]
            parents = {'/'.join(keys[:i]) for i in range(1, len(keys))}
            key = '/'.join(keys)
            if parents & files or key in files or (not is_dir and key in folders):
                raise ArchiveError(f'Há nomes repetidos ou conflitantes dentro do arquivo: «{name[:80]}».')
            folders |= parents | ({key} if is_dir else set())
            if is_dir:
                if destination is not None:
                    destination.joinpath(*parts).mkdir(parents=True, exist_ok=True)
                continue
            files.add(key)
            if total + declared > MAX_EXPANDED:
                raise ArchiveError('O conteúdo expandido passa de 512 MiB.')
            size = declared
            if read:
                size = 0
                target = None if destination is None else destination.joinpath(*parts)
                if target is not None:
                    target.parent.mkdir(parents=True, exist_ok=True)
                with opener() as source, (target.open('xb') if target is not None else _Sink()) as out:
                    while chunk := source.read(CHUNK):
                        size += len(chunk)
                        if total + size > MAX_EXPANDED:
                            raise ArchiveError('O conteúdo expandido passa de 512 MiB.')
                        out.write(chunk)
            total += size
            items.append(('/'.join(parts), size, not (kind == 'single' and not read)))
    except ArchiveError:
        raise
    except _BROKEN as error:
        raise ArchiveError(f'O arquivo está corrompido, incompleto ou não pôde ser gravado ({type(error).__name__}).') from error
    return items, skipped


class _Sink:
    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def write(self, _chunk):
        pass


def _human(size: int) -> str:
    for unit in ('B', 'KiB', 'MiB'):
        if size < 1024:
            return f'{size:.0f} {unit}' if unit == 'B' else f'{size:.1f} {unit}'
        size /= 1024
    return f'{size:.1f} GiB'


def _compress(paths: list[Path], format_: str, level: str, work: Path) -> Path:
    if sum(p.stat().st_size for p in paths) > MAX_EXPANDED:
        raise ArchiveError('Os arquivos somam mais de 512 MiB.')
    names, used = [], set()
    for path in paths:
        safe_parts(path.name)
        name, number = path.name, 1
        while name.casefold() in used:
            number += 1
            name = f'{path.stem}-{number}{path.suffix}'
        used.add(name.casefold())
        names.append(name)
    levels = {'normal': 6, 'max': 9, 'store': 0}
    out = work / 'saida'
    if format_ == 'zip':
        method = zipfile.ZIP_STORED if level == 'store' else zipfile.ZIP_DEFLATED
        with zipfile.ZipFile(out, 'w', method, compresslevel=levels[level] or None, strict_timestamps=False) as bundle:
            for path, name in zip(paths, names):
                bundle.write(path, name)
    else:
        def anonymous(info):
            info.uid = info.gid = 0
            info.uname = info.gname = ''
            return info
        with tarfile.open(out, 'w:gz', compresslevel=levels[level]) as bundle:
            for path, name in zip(paths, names):
                bundle.add(path, arcname=name, recursive=False, filter=anonymous)
    return out


def run(target: str, paths: list[Path], job: dict, work: Path) -> tuple[list[tuple[Path, str, str]], list[str]]:
    options = formtools.read_options(formtools.BY_TARGET[target], job)
    if target == formtools.ARC_PACK:
        format_ = options['arc_format']
        out = _compress(paths, format_, options['arc_level'], work)
        stem = base_stem(paths[0].name) if len(paths) == 1 else 'arquivos'
        return [(out, stem, format_)], []
    path = paths[0]
    stem = base_stem(path.name)
    notes: list[str] = []
    if target == formtools.ARC_EXTRACT:
        folder = work / 'conteudo'
        folder.mkdir()
        items, skipped = walk(path, folder)
        if not items:
            raise ArchiveError('Não há nenhum arquivo para extrair.')
        if skipped:
            notes.append(f'{len(skipped)} link(s) ou arquivo(s) especial(is) não foram extraídos.')
        return [(folder, f'{stem}-extraido', '')], notes
    testing = target == formtools.ARC_TEST
    items, skipped = walk(path, read=testing or kind_of(path) == 'single')
    lines = [f'Arquivo: {path.name}', f'Itens: {len(items)}', f'Tamanho expandido: {_human(sum(size for _n, size, _k in items))}',
             f'Tamanho no disco: {_human(path.stat().st_size)}']
    if testing:
        lines.append('Integridade: todos os itens foram lidos até o fim sem erro.')
    lines += ['', *(f'{_human(size):>12}  {name}' for name, size, _known in items)]
    if skipped:
        lines += ['', 'Ignorados na extração:', *skipped]
    report = work / 'relatorio'
    report.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return [(report, f'{stem}-{"teste" if testing else "conteudo"}', 'txt')], notes
