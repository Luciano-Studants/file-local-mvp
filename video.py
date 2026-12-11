"""Vídeo (núcleo sem Qt), com o mesmo FFmpeg do Áudio: processo separado, sem shell e sem rede.

Sem H.264/H.265 na saída (decisão de licença pendente): recodificar usa MPEG-4 Parte 2 (MP4) ou VP9 (WebM);
«sem recodificar» só troca o contêiner. Toda saída é conferida com o ffprobe antes de ser publicada.
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import formtools
import mediatools

TIMEOUT = 800
MAX_BYTES = 500 * 1024 * 1024        # o FFmpeg para aqui; a conferência de duração recusa a saída cortada
MAX_PARTS = 100
_PROBE_FORMATS = ','.join((*mediatools.INPUT_FORMATS, 'gif'))       # «gif» só para conferir a saída
MAX_SIDE = 4096
_QUALITY_MPEG4 = {'high': '3', 'medium': '5', 'low': '9'}
_QUALITY_VP9 = {'high': '30', 'medium': '36', 'low': '44'}
_HEIGHTS = {'orig': 0, '1080': 1080, '720': 720, '480': 480}
_ROTATE = {'0': [], '90': ['transpose=1'], '180': ['hflip', 'vflip'], '270': ['transpose=2']}


class VideoError(ValueError):
    pass


def _tool(name: str) -> str:
    exe = mediatools.find_tool(name)
    if not exe:
        raise VideoError('O FFmpeg não foi encontrado neste computador. Instale-o (veja docs/DEPENDENCIAS.md) e tente de novo.')
    return exe


def _input(source: Path, before=()) -> list[str]:
    return ['-nostdin', '-v', 'error', *before, '-protocol_whitelist', 'file', '-format_whitelist', ','.join(mediatools.INPUT_FORMATS), '-i', 'file:' + str(source)]


def probe(source: Path) -> dict:
    exe = _tool('ffprobe')
    try:
        text = mediatools.run_tool(exe, ['-v', 'error', '-protocol_whitelist', 'file', '-format_whitelist', _PROBE_FORMATS,
                                         '-show_format', '-show_streams', '-of', 'json', 'file:' + str(source)], timeout=mediatools.PROBE_TIMEOUT)
        data = json.loads(text)
    except (mediatools.MediaError, json.JSONDecodeError) as error:
        raise VideoError('O arquivo não pôde ser lido como vídeo (corrompido ou formato sem suporte).') from error
    streams = data.get('streams', [])
    if len(streams) > mediatools.MAX_STREAMS:
        raise VideoError('O vídeo tem fluxos demais.')
    video = next((s for s in streams if s.get('codec_type') == 'video' and not s.get('disposition', {}).get('attached_pic')), None)

    def number(value):
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    rate = 0.0
    if video:
        top, _, bottom = str(video.get('avg_frame_rate', '0/1')).partition('/')
        rate = number(top) / number(bottom) if number(bottom) else 0.0
    info = {'duration': number(data.get('format', {}).get('duration')), 'format': data.get('format', {}).get('format_name', ''),
            'video': video, 'audio': [s for s in streams if s.get('codec_type') == 'audio'],
            'subtitles': sum(s.get('codec_type') == 'subtitle' for s in streams), 'rate': rate}
    if info['duration'] > mediatools.MAX_DURATION:
        raise VideoError('O vídeo passa de 24 horas.')
    return info


def _need_video(info: dict) -> None:
    if not info['video']:
        raise VideoError('O arquivo não tem imagem de vídeo.')
    if max(int(info['video'].get('width') or 0), int(info['video'].get('height') or 0)) > MAX_SIDE * 2:
        raise VideoError('A resolução do vídeo é grande demais.')


def _encoders(*names: str) -> None:
    build = mediatools.build_info()
    for key, name in (('video_encoders', names[0]), ('encoders', names[1] if len(names) > 1 else None)):
        if name and build and build.get(key) is not None and name not in build[key]:
            raise VideoError(f'Este FFmpeg não tem o codificador «{name}».')


def _run(args: list, failure: str = 'O FFmpeg não conseguiu processar este vídeo (corrompido ou formato sem suporte).') -> None:
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) if os.name == 'nt' else 0
    try:
        done = subprocess.run([_tool('ffmpeg'), '-hide_banner', *args], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=TIMEOUT, env=mediatools._clean_env(), creationflags=flags, shell=False)
    except subprocess.TimeoutExpired:
        raise VideoError('A operação demorou demais e foi interrompida; tente um trecho menor.') from None
    except OSError:
        raise VideoError('Não foi possível executar o FFmpeg.') from None
    if done.returncode != 0:
        raise VideoError(failure)


def _check(out: Path, expected: float, audio: bool | None = None) -> None:
    if not out.is_file() or out.stat().st_size == 0:
        raise VideoError('Nada foi gerado.')
    info = probe(out)
    _need_video(info)
    if expected > 0 and info['duration'] < expected - max(2.0, expected * 0.05):
        raise VideoError('A saída ficou incompleta (provavelmente passaria de 512 MiB); use qualidade ou resolução menores.')
    if audio is not None and bool(info['audio']) != audio:
        raise VideoError('A conferência do áudio da saída falhou; nada foi salvo.')


def _mpeg4(rate: float, quality: str) -> list[str]:
    _encoders('mpeg4', 'aac')
    rate = min(120.0, max(1.0, rate or 30.0))
    return ['-c:v', 'mpeg4', '-q:v', _QUALITY_MPEG4[quality], '-pix_fmt', 'yuv420p', '-r', f'{rate:.3f}', '-c:a', 'aac', '-b:a', '160k', '-movflags', '+faststart']


def _filters(parts: list[str]) -> list[str]:
    return ['-vf', ','.join([*parts, 'scale=trunc(iw/2)*2:trunc(ih/2)*2'])]


def _output(muxer: str, out: Path) -> list[str]:
    return ['-fs', str(MAX_BYTES), '-f', muxer, '-n', 'file:' + str(out)]


def _convert(source, info, options, work):
    format_, out = options['video_format'], work / 'saida'
    parts = list(_ROTATE[options['video_rotate']])
    height = _HEIGHTS[options['video_height']]
    if format_.startswith('copy'):
        if parts or height:
            raise VideoError('Para redimensionar ou girar, escolha um formato que recodifica (MP4 MPEG-4 ou WebM).')
        extension = format_.split('-')[1]
        maps = ['-map', '0:v:0', '-map', '0:a?'] + (['-map', '0:s?'] if extension == 'mkv' else [])
        _run([*_input(source), *maps, '-c', 'copy', *_output({'mp4': 'mp4', 'mkv': 'matroska'}[extension], out)],
             'Este vídeo usa um formato que não cabe nesse contêiner; escolha MKV ou um formato que recodifica.')
        _check(out, info['duration'], bool(info['audio']))
        return out, extension, []
    if height:
        parts.append(f"scale=-2:'min({height},ih)'")
    if format_ == 'webm':
        _encoders('libvpx-vp9', 'libopus')
        codec = ['-c:v', 'libvpx-vp9', '-b:v', '0', '-crf', _QUALITY_VP9[options['video_quality']], '-deadline', 'good', '-cpu-used', '4', '-row-mt', '1',
                 '-threads', '4', '-pix_fmt', 'yuv420p', '-c:a', 'libopus', '-b:a', '128k']
        extension = muxer = 'webm'
    else:
        codec, extension, muxer = _mpeg4(info['rate'], options['video_quality']), 'mp4', 'mp4'
    _run([*_input(source), '-map', '0:v:0', '-map', '0:a:0?', *_filters(parts), *codec, *_output(muxer, out)])
    _check(out, info['duration'], bool(info['audio']))
    note = 'Vídeo em MPEG-4 Parte 2 (não é H.264): toca no VLC e no Windows; alguns sites e celulares podem recusar.' if extension == 'mp4' else ''
    return out, extension, [note] if note else []


def _cut(source, info, options, work, stem, suffix):
    exact = options['video_cut'] == 'exact'
    extension = 'mp4' if exact else suffix
    muxer = {'mp4': 'mp4', 'm4v': 'mp4', 'mov': 'mov', 'mkv': 'matroska', 'webm': 'webm', 'avi': 'avi', 'wmv': 'asf'}[extension]
    codec = _mpeg4(info['rate'], 'high') if exact else ['-c', 'copy']
    filters = _filters([]) if exact else []
    note = [] if exact else ['Corte sem recodificar: o início e o fim se ajustam ao quadro-chave mais próximo (pode variar alguns segundos).']
    total = info['duration']
    if options['video_mode'] == 'parts':
        length = options['video_part']
        if total <= 0:
            raise VideoError('Não foi possível saber a duração do vídeo.')
        count = int((total - 0.5) // length) + 1
        if count < 2:
            raise VideoError('O vídeo é menor que a duração de uma parte.')
        if count > MAX_PARTS:
            raise VideoError(f'Seriam mais de {MAX_PARTS} partes; use partes maiores.')
        ranges = [(index * length, min(length, total - index * length)) for index in range(count)]
    else:
        start, end = options['video_start'], options['video_end'] or total
        if total > 0:
            end = min(end, total)
        if end <= start:
            raise VideoError('O fim precisa vir depois do início (e dentro da duração do vídeo).')
        if start == 0 and total > 0 and end >= total:
            raise VideoError('O trecho escolhido é o vídeo inteiro; ajuste o início ou o fim.')
        ranges = [(start, end - start)]
    outputs, written = [], 0
    for number, (start, length) in enumerate(ranges, 1):
        out = work / f'parte{number}'
        _run([*_input(source, ['-ss', f'{start}']), '-t', f'{length:.3f}', '-map', '0:v:0', '-map', '0:a?' if not exact else '0:a:0?', *filters, *codec,
              '-avoid_negative_ts', 'make_zero', *_output(muxer, out)])
        # por cópia, o trecho começa no quadro-chave anterior: só dá para exigir que exista imagem
        _check(out, length if exact else 0)
        written += out.stat().st_size
        if written > 2 * MAX_BYTES:
            raise VideoError('As partes somam mais de 1 GiB.')
        name = f'{stem}-parte{number:03d}' if len(ranges) > 1 else f'{stem}-cortado'
        outputs.append((out, name, extension))
    return outputs, note


def info_report(source: Path) -> str:
    info = probe(source)
    lines = [f'Arquivo: {source.name}', f'Tamanho: {source.stat().st_size} bytes', f'Contêiner: {info["format"]}', f'Duração: {info["duration"]:.2f} s']
    video = info['video']
    if video:
        lines.append(f'Vídeo: {video.get("codec_name")} {video.get("width")}×{video.get("height")}, {info["rate"]:.3g} quadros/s')
    for number, audio in enumerate(info['audio'], 1):
        lines.append(f'Áudio {number}: {audio.get("codec_name")}, {audio.get("sample_rate")} Hz, {audio.get("channels")} canal(is)')
    lines.append(f'Legendas embutidas: {info["subtitles"]}')
    return '\n'.join(lines) + '\n'


def run(target: str, paths: list[Path], job: dict, work: Path) -> tuple[list[tuple[Path, str, str]], list[str]]:
    options = formtools.read_options(formtools.BY_TARGET[target], job)
    source = paths[0]
    stem, suffix = source.stem, source.suffix.lower().lstrip('.')
    if source.suffix.lower() not in formtools.VIDEO_SUFFIXES:
        raise VideoError('Use um arquivo de vídeo (MP4, MKV, MOV, WebM, AVI, WMV ou M4V).')
    if target == formtools.VIDEO_INFO:
        out = work / 'relatorio'
        out.write_text(info_report(source), encoding='utf-8')
        return [(out, f'{stem}-informacoes', 'txt')], []
    info = probe(source)
    _need_video(info)
    out = work / 'saida'
    if target == formtools.VIDEO_CONVERT:
        result, extension, notes = _convert(source, info, options, work)
        return [(result, f'{stem}-convertido', extension)], notes
    if target == formtools.VIDEO_CUT:
        return _cut(source, info, options, work, stem, suffix)
    if target == formtools.VIDEO_AUDIO:
        action = options['video_audio']
        if not info['audio']:
            raise VideoError('O vídeo não tem áudio.')
        if action == 'remove':
            muxer = {'mp4': 'mp4', 'm4v': 'mp4', 'mov': 'mov', 'mkv': 'matroska', 'webm': 'webm', 'avi': 'avi', 'wmv': 'asf'}[suffix]
            _run([*_input(source), '-map', '0:v:0', '-an', '-c', 'copy', *_output(muxer, out)])
            _check(out, info['duration'], False)
            return [(out, f'{stem}-sem-audio', suffix)], []
        encoder, extra, muxer = {'mp3': ('libmp3lame', ['-q:a', '2'], 'mp3'), 'm4a': ('aac', ['-b:a', '192k'], 'ipod'), 'wav': ('pcm_s16le', [], 'wav')}[action]
        _run([*_input(source), '-map', '0:a:0', '-vn', '-c:a', encoder, *extra, *_output(muxer, out)])
        written = probe(out)
        if not written['audio'] or written['duration'] < info['duration'] * 0.9 - 2:
            raise VideoError('O áudio extraído ficou incompleto; nada foi salvo.')
        return [(out, f'{stem}-audio', action)], []
    if target == formtools.VIDEO_FRAME:
        at = options['video_time']
        if info['duration'] and at >= info['duration']:
            raise VideoError(f'O vídeo tem só {info["duration"]:.1f} s.')
        kind = options['video_image']
        codec = ['-c:v', 'png'] if kind == 'png' else ['-c:v', 'mjpeg', '-q:v', '2', '-pix_fmt', 'yuvj420p']
        _run([*_input(source, ['-ss', f'{at}']), '-map', '0:v:0', '-frames:v', '1', *codec, '-f', 'image2', '-update', '1', '-n', 'file:' + str(out)])
        if not out.is_file() or not out.stat().st_size:
            raise VideoError('Não há quadro nesse instante.')
        return [(out, f'{stem}-quadro', kind)], []
    if target == formtools.VIDEO_GIF:
        start, length = options['video_start'], options['video_length']
        if info['duration'] and start >= info['duration']:
            raise VideoError(f'O vídeo tem só {info["duration"]:.1f} s.')
        graph = f"fps={options['video_fps']},scale='min({options['video_width']},iw)':-2:flags=lanczos,split[a][b];[a]palettegen[p];[b][p]paletteuse"
        _run([*_input(source, ['-ss', f'{start}', '-t', f'{length}']), '-map', '0:v:0', '-vf', graph, '-loop', '0', *_output('gif', out)])
        _check(out, 0)
        return [(out, f'{stem}-gif', 'gif')], []
    factor = float(options['video_speed'])
    audio = []
    if info['audio']:
        steps, rest = [], factor
        while rest > 2.0:
            steps.append('atempo=2.0')
            rest /= 2.0
        audio = ['-af', ','.join([*steps, f'atempo={rest}'])]
    codec = _mpeg4(min(60.0, info['rate'] or 30.0), 'high')
    _run([*_input(source), '-map', '0:v:0', '-map', '0:a:0?', *_filters([f'setpts=PTS/{factor}']), *audio, *codec, *_output('mp4', out)])
    _check(out, info['duration'] / factor, bool(info['audio']))
    return [(out, f'{stem}-{options["video_speed"].replace(".", ",")}x', 'mp4')], ['Vídeo em MPEG-4 Parte 2 (não é H.264).']
