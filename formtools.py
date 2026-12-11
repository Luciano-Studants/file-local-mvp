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
    kind: str                       # 'choice' | 'int' | 'text'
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
    any_input: bool = False         # aceita arquivo de qualquer tipo (ex.: compactar)
    folder_output: bool = False     # a saída é uma pasta nova
    accepts: frozenset = frozenset()  # entradas diferentes das da categoria (vazio = as da categoria)


def _choice(key, label, *choices):
    return Field(key, label, 'choice', choices[0][0], choices)


SUBTITLE_SUFFIXES = frozenset({'.srt', '.vtt', '.ass', '.ssa'})
SUB_CONVERT, SUB_SYNC, SUB_FIX, SUB_JOIN, SUB_SPLIT, SUB_CHECK = (
    'Subtitle Convert', 'Subtitle Sync', 'Subtitle Fix', 'Subtitle Join', 'Subtitle Split', 'Subtitle Check')

_SUB_OUT = _choice('sub_format', 'Formato de saída', ('srt', 'SRT'), ('vtt', 'WebVTT'))

ARCHIVE_SUFFIXES = frozenset({'.zip', '.tar', '.gz', '.tgz', '.bz2', '.xz'})
ARC_PACK, ARC_EXTRACT, ARC_LIST, ARC_TEST = 'Archive Create', 'Archive Extract', 'Archive List', 'Archive Test'

DOCUMENT_SUFFIXES = frozenset({'.txt', '.md', '.markdown', '.html', '.htm', '.docx', '.odt'})
DOC_CONVERT, DOC_JOIN, DOC_IMAGES, DOC_INFO, DOC_CLEAN, DOC_ENCODE = (
    'Document Convert', 'Document Join', 'Document Images', 'Document Info', 'Document Clean', 'Document Encoding')

_DOC_OUT = _choice('doc_format', 'Formato de saída', ('pdf', 'PDF'), ('docx', 'Word (DOCX)'), ('md', 'Markdown'), ('html', 'HTML'), ('txt', 'Texto puro'), ('epub', 'EPUB'))

SPREADSHEET_SUFFIXES = frozenset({'.csv', '.tsv', '.xlsx', '.ods'})
SHEET_CONVERT, SHEET_JOIN, SHEET_INFO, SHEET_CLEAN = 'Sheet Convert', 'Sheet Join', 'Sheet Info', 'Sheet Clean'

_SHEET_OUT = (_choice('sheet_format', 'Formato de saída', ('xlsx', 'Excel (XLSX)'), ('csv', 'CSV'), ('ods', 'ODS'), ('tsv', 'TSV'), ('json', 'JSON')),
              _choice('sheet_delim', 'Separador do CSV', ('semicolon', 'Ponto e vírgula (Excel em português)'), ('comma', 'Vírgula')),
              _choice('sheet_decimal', 'Decimais do CSV', ('comma', 'Vírgula'), ('point', 'Ponto')),
              _choice('sheet_formulas', 'Texto que parece fórmula (CSV)', ('protect', 'Neutralizar (seguro)'), ('keep', 'Manter')))

EPUB_SUFFIXES = frozenset({'.epub'})
EPUB_CONVERT, EPUB_INFO, EPUB_COVER, EPUB_META = 'Epub Convert', 'Epub Info', 'Epub Cover', 'Epub Metadata'

SLIDE_SUFFIXES = frozenset({'.pptx', '.odp'})
SLIDE_CONVERT, SLIDE_IMAGES, SLIDE_INFO, SLIDE_CLEAN, SLIDE_CREATE = 'Slide Text', 'Slide Images', 'Slide Info', 'Slide Clean', 'Slide Create'
SLIDE_CREATE_INPUTS = frozenset({'.pdf', '.png', '.jpg', '.jpeg', '.webp', '.bmp', '.tif', '.tiff', '.gif'})
DOC_FAITHFUL, SLIDE_FAITHFUL, SHEET_FAITHFUL = 'Document Faithful PDF', 'Slide Faithful PDF', 'Sheet Faithful PDF'


def _faithful(category, target, accepts):
    return FormTool(category, target, 'PDF fiel', 'PDF com o layout original', 'Converter em PDF mantendo o layout (precisa do LibreOffice)', 'Gerar PDF', 'lock',
                    'Usa o LibreOffice instalado no computador. Arquivos que buscam conteúdo externo são recusados.', module='office', accepts=frozenset(accepts))


VIDEO_SUFFIXES = frozenset({'.mp4', '.mkv', '.mov', '.webm', '.avi', '.wmv', '.m4v'})
VIDEO_CONVERT, VIDEO_CUT, VIDEO_AUDIO, VIDEO_FRAME, VIDEO_GIF, VIDEO_SPEED, VIDEO_INFO = (
    'Video Convert', 'Video Cut', 'Video Audio', 'Video Frame', 'Video GIF', 'Video Speed', 'Video Info')


def _seconds(key, label, default, minimum=0, maximum=86_400):
    return Field(key, label, 'int', default, minimum=minimum, maximum=maximum, suffix=' s')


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
    FormTool('archives', ARC_PACK, 'Compactar', 'Compactar arquivos', 'Juntar os arquivos escolhidos em um ZIP ou TAR.GZ', 'Compactar', 'compress',
             'Aceita qualquer tipo de arquivo (até 100 arquivos de até 100 MiB). Pastas ainda não entram.',
             (_choice('arc_format', 'Formato', ('zip', 'ZIP'), ('tar.gz', 'TAR.GZ')),
              _choice('arc_level', 'Compressão', ('normal', 'Normal'), ('max', 'Máxima'), ('store', 'Sem compressão'))),
             combine=True, module='archives', any_input=True),
    FormTool('archives', ARC_EXTRACT, 'Extrair', 'Extrair arquivo compactado', 'Extrair para uma pasta nova, com checagem de segurança', 'Extrair', 'copy',
             'Extrai para uma pasta nova «-extraido». Nomes perigosos recusam o arquivo inteiro; links são ignorados.', module='archives', folder_output=True),
    FormTool('archives', ARC_LIST, 'Listar', 'Listar conteúdo', 'Salvar a lista do que há dentro, sem extrair', 'Listar conteúdo', 'text',
             'Gera um relatório com nomes e tamanhos. Nada é extraído.', module='archives'),
    FormTool('archives', ARC_TEST, 'Testar', 'Testar integridade', 'Ler tudo e conferir se o arquivo está íntegro', 'Testar arquivo', 'eye',
             'Lê cada item até o fim (conferindo as somas) sem gravar o conteúdo.', module='archives'),
    FormTool('documents', DOC_CONVERT, 'Converter', 'Converter documento', 'TXT, MD, HTML, DOCX ou ODT em PDF, DOCX, MD, HTML ou texto', 'Converter documento', 'text',
             'Leva títulos, parágrafos, negrito, itálico, links, listas, tabelas e código. Não reproduz o layout; imagens não são levadas.',
             (_DOC_OUT,), module='documents'),
    FormTool('documents', DOC_JOIN, 'Unir', 'Unir documentos', 'Juntar vários documentos em um só', 'Unir documentos', 'merge',
             'Os documentos entram na ordem escolhida. Leva o conteúdo, não o layout.', (_DOC_OUT,), min_files=2, combine=True, module='documents'),
    FormTool('documents', DOC_IMAGES, 'Imagens', 'Extrair imagens do documento', 'Salvar as imagens de um DOCX ou ODT em uma pasta', 'Extrair imagens', 'image',
             'Copia as imagens incorporadas, sem recomprimir, para uma pasta nova.', module='documents', folder_output=True),
    FormTool('documents', DOC_INFO, 'Informações', 'Informações do documento', 'Relatório com contagens, autor e alertas', 'Gerar relatório', 'eye',
             'Conta palavras e mostra metadados, comentários, alterações controladas e macros.', module='documents'),
    FormTool('documents', DOC_CLEAN, 'Limpar', 'Cópia sem metadados', 'Remover autor, título e datas de um DOCX ou ODT', 'Criar cópia limpa', 'metadata',
             'Remove os metadados e o nome do autor. O texto, os comentários e as alterações controladas continuam.', module='documents'),
    FormTool('documents', DOC_ENCODE, 'Codificação', 'Mudar a codificação', 'UTF-8 ou Windows-1252, fim de linha Windows ou Unix', 'Converter codificação', 'adjust',
             'Vale para TXT, MD e HTML. O conteúdo não muda, só a forma de gravar.',
             (_choice('doc_encoding', 'Codificação', ('utf-8', 'UTF-8'), ('utf-8-sig', 'UTF-8 com BOM'), ('cp1252', 'Windows-1252')),
              _choice('doc_eol', 'Fim de linha', ('crlf', 'Windows (CRLF)'), ('lf', 'Unix (LF)'))), module='documents'),
    FormTool('spreadsheets', SHEET_CONVERT, 'Converter', 'Converter planilha', 'CSV, TSV, XLSX e ODS em XLSX, CSV, ODS, TSV ou JSON', 'Converter planilha', 'text',
             'Leva os valores (não fórmulas, estilos ou gráficos). Em CSV e TSV, cada aba vira um arquivo.', _SHEET_OUT, module='spreadsheets'),
    FormTool('spreadsheets', SHEET_JOIN, 'Unir', 'Unir planilhas', 'Juntar arquivos em abas separadas ou empilhar as linhas', 'Unir planilhas', 'merge',
             'Os arquivos entram na ordem escolhida. Ao empilhar, o cabeçalho repetido aparece uma vez só.',
             (_choice('sheet_join', 'Como unir', ('sheets', 'Uma aba para cada'), ('stack', 'Empilhar linhas')), *_SHEET_OUT),
             min_files=2, combine=True, module='spreadsheets'),
    FormTool('spreadsheets', SHEET_INFO, 'Informações', 'Informações da planilha', 'Relatório com abas, linhas e colunas', 'Gerar relatório', 'eye',
             'Mostra cada aba, o tamanho e a primeira linha.', module='spreadsheets'),
    FormTool('spreadsheets', SHEET_CLEAN, 'Limpar', 'Limpar planilha', 'Tirar espaços sobrando, linhas vazias e repetidas', 'Limpar planilha', 'adjust',
             'Gera uma cópia no mesmo formato, só com valores. A primeira linha é tratada como cabeçalho.',
             (_choice('sheet_trim', 'Espaços sobrando', ('yes', 'Tirar'), ('no', 'Manter')),
              _choice('sheet_empty', 'Linhas e colunas vazias', ('yes', 'Remover'), ('no', 'Manter')),
              _choice('sheet_dup', 'Linhas repetidas', ('no', 'Manter'), ('yes', 'Remover'))), module='spreadsheets'),
    FormTool('epub', EPUB_CONVERT, 'Converter', 'Converter EPUB', 'Livro sem DRM em PDF, DOCX, Markdown, HTML ou texto', 'Converter livro', 'text',
             'Leva o texto na ordem do livro. Imagens e aparência não são levadas. Livros com DRM são recusados.',
             (_choice('epub_format', 'Formato de saída', ('pdf', 'PDF'), ('docx', 'Word (DOCX)'), ('md', 'Markdown'), ('html', 'HTML'), ('txt', 'Texto puro')),), module='epub'),
    FormTool('epub', EPUB_INFO, 'Informações', 'Informações do EPUB', 'Metadados, contagens e verificação básica', 'Gerar relatório', 'eye',
             'Mostra título, autor e capítulos e aponta problemas de estrutura.', module='epub'),
    FormTool('epub', EPUB_COVER, 'Capa', 'Extrair a capa', 'Salvar a imagem de capa do livro', 'Extrair capa', 'image',
             'Copia a imagem de capa sem recomprimir.', module='epub'),
    FormTool('epub', EPUB_META, 'Metadados', 'Editar título e autor', 'Corrigir título e autor numa cópia do livro', 'Salvar cópia', 'metadata',
             'Campo em branco mantém o valor atual.',
             (Field('epub_title', 'Título', 'text', ''), Field('epub_author', 'Autor', 'text', '')), module='epub'),
    FormTool('slides', SLIDE_CONVERT, 'Converter', 'Texto da apresentação', 'Texto e notas em PDF, DOCX, Markdown ou texto', 'Extrair texto', 'text',
             'Leva o texto de cada slide, sem a aparência.',
             (_choice('slide_format', 'Formato de saída', ('txt', 'Texto puro'), ('docx', 'Word (DOCX)'), ('md', 'Markdown'), ('pdf', 'PDF')),
              _choice('slide_notes', 'Notas do apresentador', ('yes', 'Incluir'), ('no', 'Deixar fora'))), module='slides'),
    FormTool('slides', SLIDE_CREATE, 'Criar PPTX', 'Criar apresentação', 'Imagens ou páginas de PDF viram slides', 'Criar PPTX', 'collage',
             'Aceita imagens e PDF. Cada imagem ou página vira um slide, na ordem escolhida.',
             (_choice('slide_size', 'Formato do slide', ('16:9', 'Largo (16:9)'), ('4:3', 'Padrão (4:3)'), ('auto', 'Igual à primeira imagem')),
              _choice('slide_fit', 'Encaixe', ('fit', 'Inteira'), ('fill', 'Preencher e recortar'))),
             combine=True, module='slides', accepts=SLIDE_CREATE_INPUTS),
    FormTool('slides', SLIDE_IMAGES, 'Imagens', 'Extrair imagens da apresentação', 'Salvar as imagens em uma pasta', 'Extrair imagens', 'image',
             'Copia as imagens incorporadas, sem recomprimir.', module='slides', folder_output=True),
    FormTool('slides', SLIDE_INFO, 'Informações', 'Informações da apresentação', 'Relatório com slides, notas e autor', 'Gerar relatório', 'eye',
             'Conta slides, notas, ocultos e imagens.', module='slides'),
    FormTool('slides', SLIDE_CLEAN, 'Limpar', 'Cópia sem metadados', 'Remover autor, título e datas', 'Criar cópia limpa', 'metadata',
             'Remove os metadados e os nomes dos autores de comentários. O conteúdo continua.', module='slides'),
    FormTool('video', VIDEO_CONVERT, 'Converter', 'Converter vídeo', 'Trocar o formato, comprimir, redimensionar ou girar', 'Converter vídeo', 'video',
             '«Sem recodificar» só troca o contêiner: rápido e sem perda. Para comprimir, redimensionar ou girar, escolha MPEG-4 ou WebM.',
             (_choice('video_format', 'Formato', ('copy-mp4', 'MP4 sem recodificar'), ('copy-mkv', 'MKV sem recodificar'), ('mpeg4', 'MP4 (MPEG-4)'), ('webm', 'WebM (VP9, mais lento)')),
              _choice('video_quality', 'Qualidade (ao recodificar)', ('medium', 'Média'), ('high', 'Alta'), ('low', 'Menor arquivo')),
              _choice('video_height', 'Altura máxima', ('orig', 'Original'), ('1080', '1080p'), ('720', '720p'), ('480', '480p')),
              _choice('video_rotate', 'Girar', ('0', 'Não'), ('90', '90° à direita'), ('180', '180°'), ('270', '90° à esquerda'))), module='video'),
    FormTool('video', VIDEO_CUT, 'Cortar', 'Cortar ou dividir vídeo', 'Guardar um trecho ou dividir em partes iguais', 'Cortar vídeo', 'crop',
             'Rápido corta no quadro-chave; Exato recodifica em MP4 (MPEG-4). «Fim» 0 = até o final.',
             (_choice('video_mode', 'O que fazer', ('range', 'Guardar um trecho'), ('parts', 'Dividir em partes')),
              _seconds('video_start', 'Início', 0), _seconds('video_end', 'Fim', 0), _seconds('video_part', 'Duração de cada parte', 60, 1),
              _choice('video_cut', 'Precisão', ('copy', 'Rápido (sem recodificar)'), ('exact', 'Exato (recodifica)'))), module='video'),
    FormTool('video', VIDEO_AUDIO, 'Áudio', 'Áudio do vídeo', 'Extrair o áudio ou remover o som do vídeo', 'Aplicar', 'audio',
             'Extrai a primeira faixa de áudio, ou gera o vídeo sem som (sem recodificar a imagem).',
             (_choice('video_audio', 'Ação', ('mp3', 'Extrair em MP3'), ('m4a', 'Extrair em M4A'), ('wav', 'Extrair em WAV'), ('remove', 'Remover o áudio')),), module='video'),
    FormTool('video', VIDEO_FRAME, 'Quadro', 'Salvar um quadro', 'Salvar a imagem de um instante do vídeo', 'Salvar quadro', 'image',
             'Salva o quadro do instante escolhido.', (_seconds('video_time', 'Instante', 0), _choice('video_image', 'Formato', ('png', 'PNG'), ('jpg', 'JPEG'))), module='video'),
    FormTool('video', VIDEO_GIF, 'GIF', 'Vídeo em GIF', 'Transformar um trecho curto em GIF animado', 'Gerar GIF', 'collage',
             'Trechos de até 30 s. GIFs ficam grandes: use largura e quadros menores.',
             (_seconds('video_start', 'Início', 0), _seconds('video_length', 'Duração', 5, 1, 30),
              _choice('video_width', 'Largura', ('480', '480 px'), ('320', '320 px'), ('640', '640 px')),
              _choice('video_fps', 'Quadros por segundo', ('10', '10'), ('8', '8'), ('15', '15'))), module='video'),
    FormTool('video', VIDEO_SPEED, 'Velocidade', 'Mudar a velocidade', 'Acelerar ou desacelerar o vídeo e o áudio', 'Gerar vídeo', 'rotate',
             'Recodifica em MP4 (MPEG-4); o tom da voz é preservado.',
             (_choice('video_speed', 'Velocidade', ('1.5', '1,5×'), ('2', '2×'), ('4', '4×'), ('1.25', '1,25×'), ('0.75', '0,75×'), ('0.5', '0,5×')),), module='video'),
    FormTool('video', VIDEO_INFO, 'Informações', 'Informações do vídeo', 'Relatório com formato, duração e faixas', 'Gerar relatório', 'eye',
             'Mostra contêiner, codecs, resolução e faixas.', module='video'),
    _faithful('documents', DOC_FAITHFUL, ('.docx', '.odt')),
    _faithful('slides', SLIDE_FAITHFUL, ('.pptx', '.odp')),
    _faithful('spreadsheets', SHEET_FAITHFUL, ('.xlsx', '.ods')),
)

BY_TARGET = {tool.target: tool for tool in TOOLS}
TARGETS = tuple(BY_TARGET)
CATEGORY_SUFFIXES = {'subtitles': SUBTITLE_SUFFIXES, 'archives': ARCHIVE_SUFFIXES, 'documents': DOCUMENT_SUFFIXES, 'spreadsheets': SPREADSHEET_SUFFIXES, 'epub': EPUB_SUFFIXES, 'slides': SLIDE_SUFFIXES, 'video': VIDEO_SUFFIXES}
CATEGORY_NAMES = {'subtitles': 'Legendas', 'archives': 'Compactados', 'documents': 'Documentos', 'spreadsheets': 'Planilhas', 'epub': 'EPUB', 'slides': 'Slides', 'video': 'Vídeo'}


def category_tools(category: str) -> list[FormTool]:
    return [tool for tool in TOOLS if tool.category == category]


def category_of_suffix(suffix: str) -> str | None:
    return next((category for category, suffixes in CATEGORY_SUFFIXES.items() if suffix.lower() in suffixes), None)


def read_options(tool: FormTool, job: dict) -> dict:
    """Valida as opções do job contra os campos da ferramenta."""
    options = {}
    for field in tool.fields:
        value = job.get(field.key, field.default)
        if field.kind == 'choice' and value not in [choice for choice, _label in field.choices]:
            raise ValueError(f'Opção inválida em «{field.label}».')
        if field.kind == 'int' and (type(value) is not int or not field.minimum <= value <= field.maximum):
            raise ValueError(f'«{field.label}» deve ficar entre {field.minimum} e {field.maximum}.')
        if field.kind == 'text' and (not isinstance(value, str) or len(value) > 200):
            raise ValueError(f'«{field.label}» aceita até 200 caracteres.')
        options[field.key] = value
    return options


def option_keys(kind: str) -> frozenset[str]:
    return frozenset(field.key for tool in TOOLS for field in tool.fields if field.kind == kind)
