"""Ferramentas de formulário: categorias novas se descrevem aqui, e motor, bandeja, painel e roda derivam daqui.

Cada categoria tem um módulo de núcleo com `run(target, paths, job, work) -> (saidas, avisos)`, onde `saidas` é uma lista de
`(arquivo preparado em work, nome sem extensão, extensão)`. Quem publica é o motor, sem sobrescrever nada.
Sem Qt: o formulário que desenha os campos é `form_options.py`.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Field:
    key: str
    label: str
    kind: str                       # 'choice' | 'int'
    default: object
    choices: tuple = ()             # ((valor, rótulo), …) para 'choice'
    minimum: int = 0
    maximum: int = 0
    suffix: str = ''


@dataclass(frozen=True)
class FormTool:
    category: str
    target: str
    label: str                      # fatia da roda (≤ 13 caracteres)
    title: str
    tip: str
    run_label: str
    icon: str
    help: str
    fields: tuple = ()
    min_files: int = 1
    combine: bool = False           # True: um job recebe todos os arquivos
    module: str = ''


def _choice(key, label, *choices):
    return Field(key, label, 'choice', choices[0][0], choices)


SUBTITLE_SUFFIXES = frozenset({'.srt', '.vtt', '.ass', '.ssa'})
SUB_CONVERT, SUB_SYNC, SUB_FIX, SUB_JOIN, SUB_SPLIT, SUB_CHECK = (
    'Subtitle Convert', 'Subtitle Sync', 'Subtitle Fix', 'Subtitle Join', 'Subtitle Split', 'Subtitle Check')

_SUB_OUT = _choice('sub_format', 'Formato de saída', ('srt', 'SRT'), ('vtt', 'WebVTT'))

TOOLS: tuple[FormTool, ...] = (
    FormTool('subtitles', SUB_CONVERT, 'Converter', 'Converter legenda', 'Converter para SRT, WebVTT ou texto puro', 'Converter legenda', 'text',
             'Lê SRT, WebVTT, ASS e SSA. Estilos e posições do ASS/WebVTT não são levados para o outro formato.',
             (_choice('sub_format', 'Formato de saída', ('srt', 'SRT'), ('vtt', 'WebVTT'), ('txt', 'Texto puro')),), module='subtitles'),
    FormTool('subtitles', SUB_SYNC, 'Sincronizar', 'Sincronizar legenda', 'Adiantar, atrasar ou ajustar a velocidade (FPS)', 'Sincronizar legenda', 'levels',
             'Valor positivo atrasa a legenda; negativo adianta. A correção de FPS é aplicada antes do deslocamento.',
             (Field('sub_shift_ms', 'Deslocamento', 'int', 0, minimum=-3_600_000, maximum=3_600_000, suffix=' ms'),
              _choice('sub_fps', 'Correção de FPS', ('none', 'Nenhuma'), ('23.976-25', '23,976 → 25'), ('25-23.976', '25 → 23,976'),
                      ('23.976-24', '23,976 → 24'), ('24-25', '24 → 25'), ('25-24', '25 → 24')),
              _SUB_OUT), module='subtitles'),
    FormTool('subtitles', SUB_FIX, 'Corrigir', 'Corrigir legenda', 'Ordenar, renumerar, tirar sobreposição e marcações, salvar em UTF-8', 'Corrigir legenda', 'adjust',
             'Ordena e renumera as falas, remove as vazias ou repetidas e grava em UTF-8.',
             (_choice('sub_overlap', 'Sobreposições', ('trim', 'Encurtar a anterior'), ('keep', 'Manter')),
              _choice('sub_tags', 'Marcações (<i>, {…})', ('keep', 'Manter'), ('strip', 'Remover')),
              _SUB_OUT), module='subtitles'),
    FormTool('subtitles', SUB_JOIN, 'Unir', 'Unir legendas', 'Juntar duas ou mais partes em sequência', 'Unir legendas', 'merge',
             'As partes entram na ordem escolhida. Em «Em sequência», cada parte começa depois do fim da anterior.',
             (_choice('sub_join', 'Tempos', ('sequence', 'Em sequência'), ('keep', 'Manter os tempos')),
              Field('sub_gap_ms', 'Intervalo entre partes', 'int', 0, minimum=0, maximum=600_000, suffix=' ms'),
              _SUB_OUT), min_files=2, combine=True, module='subtitles'),
    FormTool('subtitles', SUB_SPLIT, 'Dividir', 'Dividir legenda', 'Separar em duas partes a partir de um instante', 'Dividir legenda', 'split',
             'A parte 2 recomeça do zero, para acompanhar um vídeo cortado no mesmo ponto.',
             (Field('sub_split_s', 'Cortar em', 'int', 600, minimum=1, maximum=86_400, suffix=' s'), _SUB_OUT), module='subtitles'),
    FormTool('subtitles', SUB_CHECK, 'Verificar', 'Verificar legenda', 'Gerar um relatório de problemas', 'Gerar relatório', 'eye',
             'Aponta sobreposições, falas fora de ordem, rápidas demais, longas demais ou vazias. Não altera a legenda.',
             module='subtitles'),
)

BY_TARGET = {tool.target: tool for tool in TOOLS}
TARGETS = tuple(BY_TARGET)
CATEGORY_SUFFIXES = {'subtitles': SUBTITLE_SUFFIXES}


def category_tools(category: str) -> list[FormTool]:
    return [tool for tool in TOOLS if tool.category == category]


def category_of_suffix(suffix: str) -> str | None:
    return next((category for category, suffixes in CATEGORY_SUFFIXES.items() if suffix.lower() in suffixes), None)


def option_keys(kind: str) -> frozenset[str]:
    return frozenset(field.key for tool in TOOLS for field in tool.fields if field.kind == kind)
