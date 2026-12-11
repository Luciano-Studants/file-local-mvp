"""Legendas (núcleo sem Qt, só biblioteca padrão): lê SRT, WebVTT e ASS/SSA; grava SRT, WebVTT ou texto.

Uma fala é `[inicio_ms, fim_ms, texto]`. Tempos são inteiros em milissegundos. A entrada é tratada como hostil:
tamanho e quantidade de falas limitados, nada do texto é interpretado.
"""
from __future__ import annotations

import re
from pathlib import Path

import formtools

MAX_BYTES = 5 * 1024 * 1024
MAX_CUES = 20_000
MAX_MS = 100 * 3_600_000          # 100 horas
FAST_CPS = 25                     # caracteres por segundo acima disso é difícil de ler
LONG_LINE = 50


class SubtitleError(ValueError):
    pass


_TIME = r'(?:(\d{1,3}):)?(\d{1,2}):(\d{2})[,.](\d{1,3})'
_ARROW = re.compile(rf'^\s*{_TIME}\s*-->\s*{_TIME}(?:\s.*)?$')
_ASS_TIME = re.compile(r'^(\d{1,3}):(\d{2}):(\d{2})[.:](\d{1,3})$')
_TAGS = re.compile(r'<[^<>]{0,100}>|\{[^{}]{0,200}\}')


def decode(data: bytes) -> tuple[str, str | None]:
    """(texto, aviso). BOM decide; sem BOM tenta UTF-8 e cai para Windows-1252 avisando."""
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        encoding, note = 'utf-16', None
    else:
        encoding, note = 'utf-8-sig', None
    try:
        text = data.decode(encoding)
    except UnicodeError:
        if encoding == 'utf-16':
            raise SubtitleError('O arquivo UTF-16 está corrompido.')
        text = data.decode('cp1252', errors='replace')
        note = 'A codificação não era UTF-8; foi lida como Windows-1252. Confira os acentos.'
    if '\x00' in text:
        raise SubtitleError('O arquivo não parece ser de texto.')
    return text.replace('\r\n', '\n').replace('\r', '\n'), note


def _ms(hours, minutes, seconds, fraction) -> int:
    if int(minutes) > 59 or int(seconds) > 59:
        raise SubtitleError('Há um tempo inválido (minutos ou segundos acima de 59).')
    return int(hours or 0) * 3_600_000 + int(minutes) * 60_000 + int(seconds) * 1000 + int(fraction.ljust(3, '0'))


def _parse_blocks(text: str) -> list[list]:
    """SRT e WebVTT: cada fala é uma linha de tempo seguida de texto até a primeira linha vazia."""
    cues, lines, index = [], text.split('\n'), 0
    while index < len(lines):
        match = _ARROW.match(lines[index])
        index += 1
        if not match:
            continue                    # número da fala, identificador, cabeçalho, NOTE, STYLE, REGION
        start, end = _ms(*match.groups()[:4]), _ms(*match.groups()[4:])
        body = []
        while index < len(lines) and lines[index].strip():
            if _ARROW.match(lines[index]):
                break
            body.append(lines[index].rstrip())
            index += 1
        cues.append([start, end, '\n'.join(body)])
        if len(cues) > MAX_CUES:
            raise SubtitleError(f'A legenda passa de {MAX_CUES} falas.')
    return cues


def _parse_ass(text: str) -> list[list]:
    cues, columns, events = [], None, False
    for line in text.split('\n'):
        stripped = line.strip()
        if stripped.startswith('['):
            events = stripped.lower() == '[events]'
            continue
        if not events:
            continue
        if stripped.lower().startswith('format:'):
            columns = [name.strip().lower() for name in stripped[7:].split(',')]
        elif stripped.startswith('Dialogue:') and columns and columns[-1] == 'text':
            parts = stripped[9:].split(',', len(columns) - 1)
            if len(parts) != len(columns):
                continue
            row = dict(zip(columns, parts))
            times = [_ASS_TIME.match(row.get(key, '').strip()) for key in ('start', 'end')]
            if not all(times):
                raise SubtitleError('Há um tempo inválido no arquivo ASS/SSA.')
            body = re.sub(r'\{[^{}]*\}', '', row['text']).replace('\\N', '\n').replace('\\n', '\n').replace('\\h', ' ')
            cues.append([_ms(*times[0].groups()), _ms(*times[1].groups()), body.strip()])
            if len(cues) > MAX_CUES:
                raise SubtitleError(f'A legenda passa de {MAX_CUES} falas.')
    return cues


def load(path: Path) -> tuple[list[list], list[str]]:
    suffix = path.suffix.lower()
    if suffix not in formtools.SUBTITLE_SUFFIXES:
        raise SubtitleError('Use um arquivo .srt, .vtt, .ass ou .ssa.')
    with path.open('rb') as handle:
        data = handle.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise SubtitleError('A legenda passa de 5 MiB.')
    text, note = decode(data)
    cues = _parse_ass(text) if suffix in ('.ass', '.ssa') else _parse_blocks(text)
    if not cues:
        raise SubtitleError('Nenhuma fala com tempo foi encontrada no arquivo.')
    notes = [note] if note else []
    if suffix in ('.ass', '.ssa'):
        notes.append('Estilos, posições e efeitos do ASS/SSA não foram levados para a saída.')
    return cues, notes


def _stamp(ms: int, separator: str) -> str:
    hours, rest = divmod(ms, 3_600_000)
    minutes, rest = divmod(rest, 60_000)
    seconds, millis = divmod(rest, 1000)
    return f'{hours:02d}:{minutes:02d}:{seconds:02d}{separator}{millis:03d}'


def dump(cues: list[list], kind: str) -> str:
    if kind == 'txt':
        return '\n\n'.join(_TAGS.sub('', body) for _s, _e, body in cues if body.strip()) + '\n'
    separator = ',' if kind == 'srt' else '.'
    blocks = []
    for number, (start, end, body) in enumerate(cues, 1):
        # linha vazia encerraria a fala no meio do texto
        body = '\n'.join(line for line in body.split('\n') if line.strip())
        if kind == 'vtt':
            body = body.replace('-->', '→')
        head = f'{number}\n' if kind == 'srt' else ''
        blocks.append(f'{head}{_stamp(start, separator)} --> {_stamp(end, separator)}\n{body}')
    return ('WEBVTT\n\n' if kind == 'vtt' else '') + '\n\n'.join(blocks) + '\n'


def shift(cues: list[list], offset_ms: int, factor: float = 1.0) -> tuple[list[list], int]:
    """Escala e desloca; falas que terminariam antes do zero saem. Devolve (falas, quantas saíram)."""
    result, dropped = [], 0
    for start, end, body in cues:
        start, end = round(start * factor) + offset_ms, round(end * factor) + offset_ms
        if end <= 0:
            dropped += 1
            continue
        if end > MAX_MS:
            raise SubtitleError('O deslocamento leva a legenda além de 100 horas.')
        result.append([max(0, start), end, body])
    return result, dropped


def fix(cues: list[list], trim_overlap: bool, strip_tags: bool) -> tuple[list[list], list[str]]:
    removed, trimmed, seen, result = 0, 0, set(), []
    for start, end, body in sorted(cues, key=lambda cue: (cue[0], cue[1])):
        if strip_tags:
            body = _TAGS.sub('', body)
        body = '\n'.join(line.strip() for line in body.split('\n') if line.strip())
        if not body or end <= start or (start, end, body) in seen:
            removed += 1
            continue
        seen.add((start, end, body))
        if trim_overlap and result and result[-1][1] > start and start > result[-1][0]:
            result[-1][1] = start
            trimmed += 1
        result.append([start, end, body])
    notes = []
    if removed:
        notes.append(f'{removed} fala(s) vazia(s), repetida(s) ou com tempo invertido foram removidas.')
    if trimmed:
        notes.append(f'{trimmed} sobreposição(ões) resolvida(s) encurtando a fala anterior.')
    return result, notes


def check(cues: list[list]) -> str:
    problems = []
    previous_start, previous_end = 0, 0
    for number, (start, end, body) in enumerate(cues, 1):
        plain = _TAGS.sub('', body).strip()
        found = []
        if not plain:
            found.append('sem texto')
        if end <= start:
            found.append('fim antes do início')
        elif plain and len(plain.replace('\n', '')) / ((end - start) / 1000) > FAST_CPS:
            found.append(f'leitura rápida demais (mais de {FAST_CPS} caracteres por segundo)')
        if start < previous_start:
            found.append('fora de ordem')
        elif start < previous_end:
            found.append('sobrepõe a anterior')
        if any(len(line) > LONG_LINE for line in plain.split('\n')):
            found.append(f'linha com mais de {LONG_LINE} caracteres')
        if len(plain.split('\n')) > 2:
            found.append('mais de duas linhas')
        if found:
            problems.append(f'Fala {number} ({_stamp(start, ",")}): ' + '; '.join(found))
        previous_start, previous_end = start, max(previous_end, end)
    head = f'Falas: {len(cues)}\nÚltimo tempo: {_stamp(max(c[1] for c in cues), ",")}\nFalas com problema: {len(problems)}\n'
    return head + ('\n' + '\n'.join(problems) + '\n' if problems else '\nNenhum problema encontrado.\n')


def _write(work: Path, name: str, text: str) -> Path:
    path = work / name
    path.write_bytes(text.encode('utf-8'))
    return path


def run(target: str, paths: list[Path], job: dict, work: Path) -> tuple[list[tuple[Path, str, str]], list[str]]:
    tool = formtools.BY_TARGET[target]
    options = {}
    for field in tool.fields:
        value = job.get(field.key, field.default)
        if field.kind == 'choice' and value not in [choice for choice, _label in field.choices]:
            raise SubtitleError(f'Opção inválida em «{field.label}».')
        if field.kind == 'int' and (type(value) is not int or not field.minimum <= value <= field.maximum):
            raise SubtitleError(f'«{field.label}» deve ficar entre {field.minimum} e {field.maximum}.')
        options[field.key] = value
    if len(paths) < tool.min_files:
        raise SubtitleError(f'Escolha pelo menos {tool.min_files} legendas.')
    loaded = [load(path) for path in paths]
    notes = list(dict.fromkeys(note for _cues, found in loaded for note in found))
    cues, stem, kind = loaded[0][0], paths[0].stem, options.get('sub_format', 'srt')

    if target == formtools.SUB_CHECK:
        return [(_write(work, 'relatorio', check(cues)), f'{stem}-verificacao', 'txt')], notes
    if target == formtools.SUB_SPLIT:
        at = options['sub_split_s'] * 1000
        first = [[s, min(e, at), t] for s, e, t in cues if s < at]
        second, _dropped = shift([[max(s, at), e, t] for s, e, t in cues if e > at], -at)
        if not first or not second:
            raise SubtitleError('O ponto de corte deixa uma das partes sem falas.')
        return [(_write(work, f'parte{n}', dump(part, kind)), f'{stem}-parte{n}', kind) for n, part in enumerate((first, second), 1)], notes
    if target == formtools.SUB_SYNC:
        factor = 1.0
        if options['sub_fps'] != 'none':
            source, destination = (float(v) for v in options['sub_fps'].split('-'))
            source = 24000 / 1001 if source == 23.976 else source
            destination = 24000 / 1001 if destination == 23.976 else destination
            factor = source / destination
        cues, dropped = shift(cues, options['sub_shift_ms'], factor)
        if dropped:
            notes.append(f'{dropped} fala(s) terminariam antes do início do vídeo e saíram.')
        suffix = 'sincronizada'
    elif target == formtools.SUB_FIX:
        cues, found = fix(cues, options['sub_overlap'] == 'trim', options['sub_tags'] == 'strip')
        notes += found
        suffix = 'corrigida'
    elif target == formtools.SUB_JOIN:
        joined: list[list] = []
        for part, _notes in loaded:
            if joined and options['sub_join'] == 'sequence':
                part, _dropped = shift(part, max(cue[1] for cue in joined) + options['sub_gap_ms'])
            joined += part
            if len(joined) > MAX_CUES:
                raise SubtitleError(f'O resultado passaria de {MAX_CUES} falas.')
        cues, suffix = sorted(joined, key=lambda cue: cue[0]), 'unida'
    else:
        suffix = 'convertida'
    if not cues:
        raise SubtitleError('Não sobrou nenhuma fala; nada foi salvo.')
    return [(_write(work, 'saida', dump(cues, kind)), f'{stem}-{suffix}', kind)], notes
