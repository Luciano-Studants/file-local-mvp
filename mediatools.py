"""Base de mídia (0.9.43): localizar o FFmpeg/ffprobe, conferir a licença e as capacidades do build e ler as informações de um áudio.

Núcleo puro (sem Qt, sem importar o motor): erros são `MediaError` e o motor os converte em `ConversionError`.
O FFmpeg NÃO é carregado dentro do processo: é chamado como programa separado, sem shell, sem rede (`-protocol_whitelist file`),
sem ler o teclado, com tempo máximo e saída limitada. Procura-se, nesta ordem: a pasta `ffmpeg/` (ou `ffmpeg/bin/`) ao lado do
aplicativo (pacote do Windows) e o PATH do sistema (Linux: `apt install ffmpeg`).

Licença: o pacote distribuído usa um build **LGPL** (sem `--enable-gpl`/`--enable-nonfree`). Um build GPL funciona para desenvolver
e testar, mas `capability_report()` avisa que ele não pode ser distribuído com o aplicativo.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

PROBE_TIMEOUT = 30                       # segundos de relógio para ler um arquivo
INFO_TIMEOUT = 20                        # segundos para `-version`/`-encoders`
MAX_OUTPUT = 4 * 1024 * 1024             # bytes aceitos da saída de um programa de mídia
MAX_STREAMS = 32                         # fluxos por arquivo (acima disso o arquivo é recusado)
MAX_DURATION = 24 * 3600                 # segundos; acima disso o arquivo é recusado
MAX_TAG = 200                            # caracteres por etiqueta mostrada
MAX_EXTRA_TAGS = 40                      # etiquetas fora da lista editável mostradas por arquivo
TECHNICAL_TAGS = frozenset({'encoder', 'major_brand', 'minor_version', 'compatible_brands', 'handler_name', 'vendor_id', 'creation_time', 'language'})
COVER_TAG = 'metadata_block_picture'     # capa de OGG/Opus: vem como etiqueta (imagem em base64), não como fluxo
TAG_KEYS = ('title', 'artist', 'album', 'album_artist', 'date', 'genre', 'track', 'disc', 'composer', 'comment')

# codificadores de áudio necessários para as saídas planejadas (formato → codificadores aceitos, em ordem de preferência)
OUTPUT_ENCODERS = {
    'mp3': ('libmp3lame',), 'm4a': ('aac',), 'flac': ('flac',), 'ogg': ('libvorbis',), 'opus': ('libopus',),
    'wav': ('pcm_s16le',), 'aiff': ('pcm_s16be',),
}

# demuxers aceitos na entrada (nomes do FFmpeg): impede que listas de reprodução (HLS, concat…) abram outros arquivos
INPUT_FORMATS = ('mov,mp4,m4a,3gp,3g2,mj2', 'mp3', 'flac', 'ogg', 'wav', 'w64', 'aiff', 'caf', 'matroska,webm', 'asf', 'aac', 'ac3', 'eac3', 'amr', 'ape',
                 'wv', 'tta', 'mpc', 'mpc8', 'dsf', 'avi', 'flv', 'mpegts', 'mpeg', 'au', 'sox', 'voc', 'oma', 'ac4', 'dts', 'dtshd', 'truehd', 'mlp', 'wtv', 'rm', 'ogv')

_EXE = {'ffmpeg': 'ffmpeg.exe' if os.name == 'nt' else 'ffmpeg', 'ffprobe': 'ffprobe.exe' if os.name == 'nt' else 'ffprobe'}
_cache: dict = {}


class MediaError(ValueError):
    pass


def app_dirs():
    """Pastas onde procurar `ffmpeg/`: ao lado deste módulo e, em pacote do PyInstaller, no diretório de dados/executável."""
    dirs = [Path(__file__).resolve().parent]
    for raw in (getattr(sys, '_MEIPASS', None), Path(sys.executable).parent if getattr(sys, 'frozen', False) else None):
        if raw and Path(raw).resolve() not in dirs:
            dirs.append(Path(raw).resolve())
    return dirs


def find_tool(name: str):
    """Caminho absoluto de `ffmpeg` ou `ffprobe`, ou None."""
    if name not in _EXE:
        raise ValueError('programa de mídia desconhecido')
    if name in _cache:
        return _cache[name]
    candidates = []
    for base in app_dirs():
        candidates += [base / 'ffmpeg' / _EXE[name], base / 'ffmpeg' / 'bin' / _EXE[name]]
    found = shutil.which(name)
    if found:
        candidates.append(Path(found))
    result = next((str(path.resolve()) for path in candidates if path.is_file()), None)
    _cache[name] = result
    return result


def reset_cache() -> None:
    _cache.clear()


def _clean_env() -> dict:
    env = {key: value for key, value in os.environ.items() if key.upper() not in ('FFREPORT', 'FFMPEG_DATADIR')}
    env['LC_ALL'] = 'C'
    return env


def run_tool(exe: str, args: list, timeout: float = INFO_TIMEOUT) -> str:
    """Executa o programa sem shell, sem teclado e com tempo máximo; devolve a saída padrão (texto)."""
    command = [exe, '-hide_banner', *args]      # stdin já é o DEVNULL (o ffprobe não aceita -nostdin; as conversões usarão -nostdin no ffmpeg)
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout, env=_clean_env(), creationflags=flags, shell=False)
    except subprocess.TimeoutExpired:
        raise MediaError('O programa de áudio demorou demais e foi interrompido.') from None
    except OSError:
        raise MediaError('Não foi possível executar o programa de áudio (FFmpeg).') from None
    if len(done.stdout) > MAX_OUTPUT:
        raise MediaError('O programa de áudio devolveu uma resposta grande demais.')
    if done.returncode != 0:
        raise MediaError('O arquivo não pôde ser lido como áudio ou vídeo.')
    return done.stdout.decode('utf-8', errors='replace')


# ---------------------------------------------------------------------------
# build: versão, licença e codificadores
# ---------------------------------------------------------------------------
def classify_license(configuration: str) -> str:
    """'nonfree' | 'gpl' | 'lgpl' a partir da linha `configuration:` do `-version`."""
    flags = set(configuration.split())
    if '--enable-nonfree' in flags:
        return 'nonfree'
    if '--enable-gpl' in flags:
        return 'gpl'
    return 'lgpl'


def parse_version(text: str) -> dict:
    version = re.search(r'^ff(?:mpeg|probe) version (\S+)', text, re.M)
    configuration = re.search(r'^configuration:(.*)$', text, re.M)
    config = configuration.group(1).strip() if configuration else ''
    return {'version': version.group(1) if version else '', 'configuration': config, 'license': classify_license(config),
            'version3': '--enable-version3' in config.split()}


def parse_encoders(text: str) -> set:
    """Nomes dos codificadores de áudio da saída de `ffmpeg -encoders` (linhas «A..... nome descrição»)."""
    names = set()
    for line in text.splitlines():
        match = re.match(r'^\s*A[\.A-Z]{5}\s+(\S+)\s', line)
        if match and match.group(1) != '=':          # a linha de legenda «A..... = Audio» não é um codificador
            names.add(match.group(1))
    return names


def parse_video_encoders(text: str) -> set:
    """Nomes dos codificadores de vídeo da saída de `ffmpeg -encoders` (linhas «V..... nome descrição»)."""
    names = set()
    for line in text.splitlines():
        match = re.match(r'^\s*V[\.A-Z]{5}\s+(\S+)\s', line)
        if match and match.group(1) != '=':
            names.add(match.group(1))
    return names


FILTERS_NEEDED = {
    'channels': ('aresample', 'astats', 'pan', 'volume'),
    'trim': ('silencedetect',),
    'normalize': ('loudnorm', 'volume'),
    'bleep': ('aeval',),
    'viz': ('aformat', 'format', 'fps', 'showspectrum', 'showwaves'),
}


def parse_filters(text: str) -> set:
    """Nomes dos filtros da saída de `ffmpeg -filters` (linhas « TSC nome  A->A  descrição»; o FFmpeg novo usa só duas marcas)."""
    names = set()
    for line in text.splitlines():
        match = re.match(r'^\s*[A-Za-z\.\|]{2,3}\s+(\S+)\s+\S+->\S+\s', line)
        if match:
            names.add(match.group(1))
    return names


def _filter_exists(exe: str, name: str) -> bool:
    """Confirma um filtro direto com o FFmpeg (`-h filter=nome`); na dúvida (erro, tempo) diz que existe, para não bloquear à toa."""
    key = ('filter', exe, name)
    if key not in _cache:
        try:
            text = run_tool(exe, ['-h', 'filter=' + name], timeout=15)
            _cache[key] = 'Unknown filter' not in text and ('Filter ' + name) in text
        except MediaError:
            _cache[key] = True
    return _cache[key]


def _missing(info: dict, names) -> list:
    """Filtros de `names` que o build não tem: o que a lista não mostra é conferido um a um (o formato de `-filters` muda entre versões)."""
    filters = info.get('filters')
    if filters is None:
        return []
    return [name for name in names if name not in filters and not _filter_exists(info.get('exe', ''), name)]


def unavailable_tools(info: dict) -> list:
    """Ferramentas de Áudio que este build não consegue executar (filtro ou codificador de vídeo ausente)."""
    gaps = []
    if info.get('filters') is not None:
        labels = {'channels': 'Canais', 'trim': 'Cortar por silêncio', 'normalize': 'Normalizar', 'bleep': 'Bleep', 'viz': 'Visualizador'}
        for tool, names in FILTERS_NEEDED.items():
            missing = _missing(info, names)
            if missing:
                gaps.append(f"{labels[tool]} (sem filtro {', '.join(missing)})")
    if info.get('video_encoders') is not None and 'mpeg4' not in info['video_encoders'] and not any('Visualizador' in g for g in gaps):
        gaps.append('Visualizador (sem codificador mpeg4)')
    return gaps


def require_filters(tool: str) -> None:
    """Recusa com explicação quando este FFmpeg foi compilado sem um filtro que a ferramenta usa (builds enxutos)."""
    build = build_info()
    if not build or build.get('filters') is None:
        return
    missing = _missing(build, FILTERS_NEEDED[tool])
    if missing:
        raise MediaError('Este FFmpeg foi compilado sem o filtro «' + '», «'.join(missing) + '» que esta ferramenta usa. Use um build completo (veja docs/DEPENDENCIAS.md).')


def build_info(refresh: bool = False) -> dict | None:
    """Versão, licença e codificadores de áudio do FFmpeg encontrado (None se não houver)."""
    if 'build' in _cache and not refresh:
        return _cache['build']
    exe = find_tool('ffmpeg')
    info = None
    if exe:
        info = parse_version(run_tool(exe, ['-version']))
        listing = run_tool(exe, ['-encoders'])
        encoders = parse_encoders(listing)
        info['encoders'] = sorted(encoders)
        info['video_encoders'] = sorted(parse_video_encoders(listing))
        found = parse_filters(run_tool(exe, ['-filters']))
        info['filters'] = sorted(found) if len(found) > 20 else None      # lista irreconhecível → não bloquear (cada filtro é conferido na hora)
        info['outputs'] = sorted(fmt for fmt, names in OUTPUT_ENCODERS.items() if any(name in encoders for name in names))
        info['exe'] = exe
    _cache['build'] = info
    return info


def capability() -> tuple:
    """(disponível, motivo) para a trava da interface; não executa conversão."""
    ffmpeg, ffprobe = find_tool('ffmpeg'), find_tool('ffprobe')
    if not ffmpeg or not ffprobe:
        faltam = ' e '.join(name for name, path in (('ffmpeg', ffmpeg), ('ffprobe', ffprobe)) if not path)
        return False, f'Falta o programa de mídia ({faltam}). No Windows ele acompanha o pacote; no Linux instale o pacote «ffmpeg».'
    try:
        info = build_info()
    except MediaError as error:
        return False, str(error)
    if not info or not info['outputs']:
        return False, 'O FFmpeg encontrado não tem codificadores de áudio suficientes.'
    return True, f"FFmpeg {info['version']} ({info['license'].upper()}) com {len(info['outputs'])} formatos de saída."


def capability_report() -> dict:
    """Dados para o diagnóstico: o que foi encontrado e se o build pode ser distribuído."""
    info = build_info()
    if not info:
        return {'found': False, 'distributable': False, 'note': 'FFmpeg não encontrado.'}
    distributable = info['license'] == 'lgpl'
    note = 'Build LGPL: pode acompanhar o aplicativo.' if distributable else f"Build {info['license'].upper()}: serve para desenvolver e testar, mas NÃO pode acompanhar o aplicativo (use um build LGPL)."
    gaps = unavailable_tools(info)
    if gaps:
        note += ' Ferramentas que este build não atende: ' + '; '.join(gaps) + '.'
    return {'found': True, 'distributable': distributable, 'note': note, 'gaps': gaps, **{key: info[key] for key in ('version', 'license', 'outputs', 'exe')}}


# ---------------------------------------------------------------------------
# leitura de um arquivo (ffprobe)
# ---------------------------------------------------------------------------
def _text(value, limit=MAX_TAG) -> str:
    text = ''.join(ch if ch.isprintable() else ' ' for ch in str(value)).strip()
    return text[:limit]


def _number(value, cast=float, default=0):
    try:
        return cast(value)
    except (TypeError, ValueError):
        return default


def parse_probe(data: dict) -> dict:
    """Resumo seguro de um JSON do ffprobe. Levanta `MediaError` se não houver áudio ou se passar dos limites."""
    streams = data.get('streams') or []
    if not isinstance(streams, list) or not streams:
        raise MediaError('Este arquivo não contém nenhum fluxo de áudio ou vídeo.')
    if len(streams) > MAX_STREAMS:
        raise MediaError(f'O arquivo tem fluxos demais ({len(streams)}); o limite é {MAX_STREAMS}.')
    audio = [s for s in streams if s.get('codec_type') == 'audio']
    if not audio:
        raise MediaError('Este arquivo não contém áudio.')
    fmt = data.get('format') or {}
    first = audio[0]
    duration = _number(fmt.get('duration'), float, 0) or _number(first.get('duration'), float, 0)
    if duration > MAX_DURATION:
        raise MediaError('O áudio é longo demais para esta versão (limite de 24 horas).')
    tags = {str(k).lower(): v for k, v in {**(first.get('tags') or {}), **(fmt.get('tags') or {})}.items()}
    # capa embutida aparece como fluxo de vídeo com disposição attached_pic
    has_cover = any(s.get('codec_type') == 'video' and (s.get('disposition') or {}).get('attached_pic') for s in streams) or COVER_TAG in tags
    extra = {key: _text(value) for key, value in tags.items() if key not in TAG_KEYS and key not in TECHNICAL_TAGS and key != COVER_TAG and not key.startswith('tag:') and _text(value)}
    video = [s for s in streams if s.get('codec_type') == 'video' and not (s.get('disposition') or {}).get('attached_pic')]
    return {
        'container': _text(fmt.get('format_name', ''), 60), 'container_label': _text(fmt.get('format_long_name', ''), 80),
        'duration': round(duration, 3), 'size': _number(fmt.get('size'), int, 0), 'bit_rate': _number(fmt.get('bit_rate'), int, 0),
        'audio_streams': len(audio), 'has_video': bool(video), 'has_cover': has_cover, 'chapters': len(data.get('chapters') or []),
        'codec': _text(first.get('codec_name', ''), 40), 'codec_label': _text(first.get('codec_long_name', ''), 80), 'profile': _text(first.get('profile', ''), 40),
        'sample_rate': _number(first.get('sample_rate'), int, 0), 'channels': _number(first.get('channels'), int, 0),
        'channel_layout': _text(first.get('channel_layout', ''), 40), 'bits_per_sample': _number(first.get('bits_per_sample') or first.get('bits_per_raw_sample'), int, 0),
        'stream_bit_rate': _number(first.get('bit_rate'), int, 0),
        'video_codec': _text(video[0].get('codec_name', ''), 40) if video else '', 'video_width': _number(video[0].get('width'), int, 0) if video else 0,
        'video_height': _number(video[0].get('height'), int, 0) if video else 0,
        'tags': {key: _text(tags[key]) for key in TAG_KEYS if key in tags and _text(tags[key])},
        'extra_tags': dict(list(extra.items())[:MAX_EXTRA_TAGS]), 'extra_tag_count': len(extra),
    }


def probe_args(path: str) -> list:
    return ['-v', 'error', '-protocol_whitelist', 'file', '-format_whitelist', ','.join(INPUT_FORMATS), '-print_format', 'json', '-show_format', '-show_streams', '-show_chapters', '-i', 'file:' + path]


def probe(path) -> dict:
    """Informações de um arquivo de áudio (ou vídeo com áudio). Somente leitura."""
    exe = find_tool('ffprobe')
    if not exe:
        raise MediaError('O programa de mídia (ffprobe) não foi encontrado.')
    source = Path(path)
    if source.is_symlink() or not source.is_file():
        raise MediaError('O arquivo de áudio não foi encontrado.')
    if source.stat().st_size == 0:
        raise MediaError('O arquivo está vazio.')
    output = run_tool(exe, probe_args(str(source.resolve())), PROBE_TIMEOUT)
    try:
        data = json.loads(output)
    except ValueError:
        raise MediaError('O arquivo não é um áudio reconhecido.') from None
    if not isinstance(data, dict):
        raise MediaError('O arquivo não é um áudio reconhecido.')
    return parse_probe(data)


def format_duration(seconds: float) -> str:
    total = int(round(seconds))
    hours, rest = divmod(total, 3600)
    minutes, secs = divmod(rest, 60)
    return f'{hours}:{minutes:02d}:{secs:02d}' if hours else f'{minutes}:{secs:02d}'


# ---------------------------------------------------------------------------
# operações pedidas pela interface (executadas no worker) e texto de apresentação
# ---------------------------------------------------------------------------
MAX_PATHS = 100
CHANNEL_NAMES = {1: 'Mono', 2: 'Estéreo', 6: '5.1', 8: '7.1'}
TAG_LABELS = {'title': 'Título', 'artist': 'Artista', 'album': 'Álbum', 'album_artist': 'Artista do álbum', 'date': 'Data', 'genre': 'Gênero',
              'track': 'Faixa', 'disc': 'Disco', 'composer': 'Compositor', 'comment': 'Comentário'}


def _plain_source(raw) -> Path:
    path = Path(str(raw or ''))
    if not path.is_absolute() or path.is_symlink() or not path.is_file():
        raise MediaError('Escolha um arquivo de áudio local.')
    return path


def run_op(job: dict, source_file=None) -> dict:
    """`audio_info`: `paths` (1 a 100) → `{'infos': [info | {'name', 'error'}]}`; um erro de arquivo não derruba a lista.

    `source_file` valida o caminho (o motor passa a sua função; sem ela só se exige caminho absoluto e arquivo comum).
    """
    if job.get('op') != 'audio_info':
        raise MediaError('Operação de áudio desconhecida.')
    raws = job.get('paths')
    if not isinstance(raws, list) or not 1 <= len(raws) <= MAX_PATHS:
        raise MediaError('Escolha de 1 a 100 arquivos de áudio.')
    check = source_file or _plain_source
    infos = []
    for raw in raws:
        name = Path(str(raw)).name
        try:
            info = probe(check(raw))
            info['name'] = name
            infos.append(info)
        except OSError:
            infos.append({'name': name, 'error': 'O arquivo não pôde ser aberto (foi movido, apagado ou está em uso).'})
        except ValueError as error:                      # MediaError e ConversionError do motor
            infos.append({'name': name, 'error': str(error)[:300] or 'Não foi possível ler o áudio.'})
    return {'infos': infos}


def human_size(size: int) -> str:
    value = float(size)
    for unit in ('B', 'KB', 'MB', 'GB'):
        if value < 1024 or unit == 'GB':
            return (f'{value:.0f} {unit}' if unit == 'B' else f'{value:.1f} {unit}').replace('.', ',')
        value /= 1024
    return f'{size} B'


def describe(info: dict) -> list:
    """Linhas (rótulo, valor) em texto puro para a interface; os valores vêm do arquivo e são escapados por quem os exibe."""
    rows = [('Duração', format_duration(info.get('duration', 0)))]
    codec = info.get('codec_label') or info.get('codec') or '—'
    if info.get('profile'):
        codec += f" ({info['profile']})"
    rows.append(('Codec', codec))
    rows.append(('Formato do arquivo', info.get('container_label') or info.get('container') or '—'))
    if info.get('sample_rate'):
        rows.append(('Taxa de amostragem', f"{info['sample_rate'] / 1000:g} kHz".replace('.', ',')))
    channels = info.get('channels', 0)
    if channels:
        name = CHANNEL_NAMES.get(channels)
        rows.append(('Canais', f'{name} ({channels})' if name else str(channels)))
    if info.get('bits_per_sample'):
        rows.append(('Profundidade', f"{info['bits_per_sample']} bits"))
    bit_rate = info.get('stream_bit_rate') or info.get('bit_rate')
    if bit_rate:
        rows.append(('Taxa de bits', f'{bit_rate // 1000} kb/s'))
    if info.get('size'):
        rows.append(('Tamanho', human_size(info['size'])))
    if info.get('audio_streams', 1) > 1:
        rows.append(('Fluxos de áudio', f"{info['audio_streams']} (só o primeiro é descrito)"))
    if info.get('has_video'):
        rows.append(('Vídeo', 'o arquivo também tem imagem (é um vídeo)'))
    if info.get('has_cover'):
        rows.append(('Capa', 'embutida'))
    if info.get('chapters'):
        rows.append(('Capítulos', str(info['chapters'])))
    for key, value in (info.get('tags') or {}).items():
        rows.append((TAG_LABELS.get(key, key), value))
    for key, value in (info.get('extra_tags') or {}).items():
        rows.append((f'Outra: {key}', value))
    if info.get('extra_tag_count', 0) > len(info.get('extra_tags') or {}):
        rows.append(('Outras etiquetas', f"mais {info['extra_tag_count'] - len(info['extra_tags'])} não mostradas"))
    return rows
