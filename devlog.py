"""Modo de Desenvolvedor: registro contínuo do que acontece no app (sem Qt), para depurar durante um período de testes.

- **Uma linha JSON por evento**, gravada e descarregada na hora (e com `fsync` nos eventos importantes): se o PC desligar de
  repente, tudo o que já aconteceu está no disco. Na próxima abertura o app avisa no log que a sessão anterior não terminou.
- **Só existe com o modo ligado.** Desligado, `log()` não faz nada. O log fica só neste computador; nada é enviado.
- **Senhas nunca entram**: qualquer campo cujo nome lembre senha/segredo/token é trocado por «oculto». Digitação não é registrada.
  Caminhos de arquivos entram completos (é o que permite achar o problema); no relatório .md a pasta pessoal vira «~».
- **Rotação**: o arquivo corrente passa a `devlog.1.jsonl`, `devlog.2.jsonl`… quando chega a `MAX_BYTES`; guarda `MAX_FILES`.
- `build_report()` transforma tudo num Markdown em português (resumo, erros com o que veio antes, linha do tempo).
"""
from __future__ import annotations

import faulthandler
import json
import os
import platform
import sys
import threading
import time
import traceback
import uuid
from collections import Counter
from datetime import datetime
from pathlib import Path

MAX_BYTES = 8 * 1024 * 1024
MAX_FILES = 8                       # corrente + 7 antigos ≈ 64 MB no máximo
MAX_TEXT = 600                      # tamanho máximo de um texto dentro de um evento
MAX_ITEMS = 50                      # itens de lista/dicionário por evento
HIDDEN = '«oculto»'
# opções de job cujo CONTEÚDO é dado pessoal (campos preenchidos num PDF, termos a tarjar): só a quantidade é registrada
CONTENT_KEYS = frozenset({'form_values', 'redact_terms', 'redact_patterns'})
SENSITIVE = ('senha', 'password', 'passwd', 'passphrase', 'secret', 'segredo', 'token', 'chave', 'apikey', 'credential')
# eventos que vão para o disco com fsync (sobrevivem até a queda de energia)
DURABLE = {'sessao_inicio', 'sessao_fim', 'encerramento_inesperado', 'erro', 'erro_qt', 'job_fim', 'nota', 'modo'}
CURRENT = 'devlog.jsonl'
STATE = 'sessao.json'
FATAL = 'falha-fatal.txt'

_lock = threading.RLock()
_state: dict = {'folder': None, 'handle': None, 'size': 0, 'session': None, 'fatal': None, 'hooks': None}


# ---------------------------------------------------------------- redação
def is_sensitive(name: str | None) -> bool:
    lowered = (name or '').lower()
    return any(word in lowered for word in SENSITIVE)


def redact(value, key: str | None = None, depth: int = 0):
    """Devolve uma cópia segura para gravar: sem segredos, com tamanhos limitados e só tipos simples do JSON."""
    if is_sensitive(key):
        return HIDDEN
    if key in CONTENT_KEYS:
        size = len(value) if isinstance(value, (list, tuple, set, dict, str)) else 1
        return f'«conteúdo omitido ({size})»'
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return value if len(value) <= MAX_TEXT else value[:MAX_TEXT] + f'… (+{len(value) - MAX_TEXT} caracteres)'
    if depth >= 4:
        return '…'
    if isinstance(value, dict):
        items = list(value.items())
        out = {str(k): redact(v, str(k), depth + 1) for k, v in items[:MAX_ITEMS]}
        if len(items) > MAX_ITEMS:
            out['…'] = f'+{len(items) - MAX_ITEMS} itens'
        return out
    if isinstance(value, (list, tuple, set, frozenset)):
        items = list(value)
        out = [redact(v, None, depth + 1) for v in items[:MAX_ITEMS]]
        if len(items) > MAX_ITEMS:
            out.append(f'… +{len(items) - MAX_ITEMS} itens')
        return out
    return redact(repr(value), key, depth + 1)


# ---------------------------------------------------------------- gravação
def configure(folder: Path | str) -> Path:
    """Define a pasta do log (criada se faltar). Não liga o modo."""
    path = Path(folder)
    path.mkdir(parents=True, exist_ok=True)
    with _lock:
        _state['folder'] = path
    return path


def folder() -> Path | None:
    return _state['folder']


def is_enabled() -> bool:
    return _state['session'] is not None


def session_id() -> str | None:
    return _state['session']


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec='milliseconds')


def _open_current():
    path = _state['folder'] / CURRENT
    _state['handle'] = open(path, 'a', encoding='utf-8', newline='\n')
    _state['size'] = path.stat().st_size if path.exists() else 0


def _rotate():
    handle = _state['handle']
    if handle:
        handle.close()
        _state['handle'] = None
    base = _state['folder']
    oldest = base / f'devlog.{MAX_FILES - 1}.jsonl'
    if oldest.exists():
        oldest.unlink()
    for index in range(MAX_FILES - 2, 0, -1):
        source = base / f'devlog.{index}.jsonl'
        if source.exists():
            source.replace(base / f'devlog.{index + 1}.jsonl')
    (base / CURRENT).replace(base / 'devlog.1.jsonl')
    _open_current()


def log(kind: str, **data) -> bool:
    """Grava um evento. Sem efeito (e sem custo) com o modo desligado; nunca levanta exceção para quem chamou."""
    if _state['session'] is None:
        return False
    try:
        record = {'t': _now(), 'sessao': _state['session'], 'tipo': kind}
        for key, value in data.items():
            record[key if key not in record else key + '_'] = redact(value, str(key))      # nunca sobrescreve t/sessao/tipo
        line = json.dumps(record, ensure_ascii=False, separators=(',', ':')) + '\n'
        with _lock:
            if _state['handle'] is None:
                return False
            if _state['size'] + len(line.encode('utf-8')) > MAX_BYTES:
                _rotate()
            handle = _state['handle']
            handle.write(line)
            handle.flush()
            if kind in DURABLE:
                os.fsync(handle.fileno())
            _state['size'] += len(line.encode('utf-8'))
        return True
    except Exception:
        return False


def _write_state(session: str, clean: bool, started: str) -> None:
    try:
        path = _state['folder'] / STATE
        temp = path.with_suffix('.tmp')
        temp.write_text(json.dumps({'sessao': session, 'limpa': clean, 'inicio': started, 'ultimo': _now()}), encoding='utf-8')
        temp.replace(path)
    except OSError:
        pass


def _environment() -> dict:
    version = ''
    try:
        from engine import VERSION as version
    except Exception:
        pass
    return {'app': version, 'sistema': f'{platform.system()} {platform.release()} ({platform.machine()})',
            'python': platform.python_version(), 'empacotado': bool(getattr(sys, 'frozen', False)), 'pid': os.getpid()}


def enable(folder_path: Path | str | None = None, **info) -> str:
    """Liga o registro (idempotente). Detecta se a sessão anterior terminou de forma anormal e começa uma nova."""
    with _lock:
        if _state['session'] is not None:
            return _state['session']
        if folder_path is not None:
            configure(folder_path)
        if _state['folder'] is None:
            raise RuntimeError('devlog: pasta não configurada')
        previous = None
        try:
            previous = json.loads((_state['folder'] / STATE).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            pass
        session = datetime.now().strftime('%Y%m%d-%H%M%S-') + uuid.uuid4().hex[:4]
        _open_current()
        _state['session'] = session
        started = _now()
        _state['started'] = started
        _write_state(session, False, started)
        try:
            _state['fatal'] = open(_state['folder'] / FATAL, 'a', encoding='utf-8')
            faulthandler.enable(file=_state['fatal'], all_threads=True)
        except Exception:
            _state['fatal'] = None
    log('sessao_inicio', **{**_environment(), **info})
    if isinstance(previous, dict) and previous.get('limpa') is False:
        log('encerramento_inesperado', sessao_anterior=previous.get('sessao'), iniciada_em=previous.get('inicio'),
            ultimo_sinal=previous.get('ultimo'),
            observacao='o app anterior não chegou a fechar normalmente (queda, desligamento do PC ou encerramento forçado)')
    install_hooks()
    return session


def heartbeat() -> None:
    """Sinal de vida: regrava o estado da sessão com a hora atual, para saber até quando o app esteve ativo se ele cair."""
    with _lock:
        if _state['session'] is None:
            return
        _write_state(_state['session'], False, _state.get('started') or _now())


def disable(reason: str = 'modo desligado') -> None:
    """Desliga o registro marcando o fim limpo da sessão."""
    if _state['session'] is None:
        return
    log('sessao_fim', motivo=reason)
    uninstall_hooks()
    with _lock:
        session = _state['session']
        _write_state(session, True, _now())
        _state['session'] = None
        if _state['handle']:
            try:
                _state['handle'].close()
            except OSError:
                pass
            _state['handle'] = None
        if _state['fatal']:
            try:
                faulthandler.disable()
                _state['fatal'].close()
            except Exception:
                pass
            _state['fatal'] = None


# ---------------------------------------------------------------- captura de falhas
def _format_exception(exc_type, exc, tb) -> str:
    return ''.join(traceback.format_exception(exc_type, exc, tb))[-6000:]


def log_exception(where: str, exc: BaseException | None = None, **extra) -> None:
    exc = exc if exc is not None else sys.exc_info()[1]
    if exc is None:
        return
    log('erro', onde=where, excecao=type(exc).__name__, mensagem=str(exc), traceback=_format_exception(type(exc), exc, exc.__traceback__), **extra)


def install_hooks() -> None:
    if _state['hooks'] is not None:
        return
    previous = {'sys': sys.excepthook, 'thread': threading.excepthook, 'unraisable': sys.unraisablehook}

    def on_exception(exc_type, exc, tb):
        log('erro', onde='exceção não tratada', excecao=exc_type.__name__, mensagem=str(exc), traceback=_format_exception(exc_type, exc, tb))
        previous['sys'](exc_type, exc, tb)

    def on_thread_exception(args):
        if args.exc_type is not SystemExit:
            log('erro', onde=f'exceção em thread «{getattr(args.thread, "name", "?")}»', excecao=args.exc_type.__name__,
                mensagem=str(args.exc_value), traceback=_format_exception(args.exc_type, args.exc_value, args.exc_traceback))
        previous['thread'](args)

    def on_unraisable(args):
        log('erro', onde=f'exceção ignorada em {args.object!r}'[:200], excecao=getattr(args.exc_type, '__name__', '?'), mensagem=str(args.exc_value))
        previous['unraisable'](args)

    sys.excepthook, threading.excepthook, sys.unraisablehook = on_exception, on_thread_exception, on_unraisable
    _state['hooks'] = (previous, on_exception, on_thread_exception, on_unraisable)


def uninstall_hooks() -> None:
    hooks = _state['hooks']
    if hooks is None:
        return
    previous, on_exception, on_thread_exception, on_unraisable = hooks
    if sys.excepthook is on_exception:
        sys.excepthook = previous['sys']
    if threading.excepthook is on_thread_exception:
        threading.excepthook = previous['thread']
    if sys.unraisablehook is on_unraisable:
        sys.unraisablehook = previous['unraisable']
    _state['hooks'] = None


# ---------------------------------------------------------------- leitura e manutenção
def log_files(base: Path | None = None) -> list[Path]:
    """Arquivos do log do mais antigo para o mais novo."""
    base = base or _state['folder']
    if base is None or not Path(base).exists():
        return []
    files = [Path(base) / f'devlog.{index}.jsonl' for index in range(MAX_FILES - 1, 0, -1)]
    files.append(Path(base) / CURRENT)
    return [path for path in files if path.exists()]


def read_events(base: Path | None = None) -> list[dict]:
    """Todos os eventos gravados, em ordem; linhas quebradas (queda no meio da escrita) são ignoradas."""
    events: list[dict] = []
    for path in log_files(base):
        try:
            with open(path, encoding='utf-8', errors='replace') as handle:
                for line in handle:
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(item, dict) and 'tipo' in item:
                        events.append(item)
        except OSError:
            continue
    return events


def read_fatal(base: Path | None = None, limit: int = 200) -> str:
    base = base or _state['folder']
    try:
        lines = (Path(base) / FATAL).read_text(encoding='utf-8', errors='replace').splitlines()
    except (OSError, TypeError):
        return ''
    return '\n'.join(lines[-limit:]).strip()


def total_bytes(base: Path | None = None) -> int:
    return sum(path.stat().st_size for path in log_files(base))


def clear(base: Path | None = None) -> None:
    """Apaga o log (usado pelo botão «Limpar»). Se o modo estiver ligado, continua gravando num arquivo novo."""
    with _lock:
        was_open = _state['handle'] is not None
        if was_open:
            _state['handle'].close()
            _state['handle'] = None
        for path in log_files(base):
            try:
                path.unlink()
            except OSError:
                pass
        try:
            (Path(base or _state['folder']) / FATAL).write_text('', encoding='utf-8')
        except OSError:
            pass
        if was_open:
            _open_current()
    log('modo', acao='log limpo pelo usuário')


def unique_path(path: Path | str) -> Path:
    """Devolve `path` ou, se já existir, `nome-2.ext`, `nome-3.ext`… (nunca sobrescreve)."""
    path = Path(path)
    if not path.exists():
        return path
    for number in range(2, 10_000):
        candidate = path.with_name(f'{path.stem}-{number}{path.suffix}')
        if not candidate.exists():
            return candidate
    raise OSError('sem nome livre para o arquivo')


# ---------------------------------------------------------------- relatório
def _time(value: str | None) -> str:
    return (value or '')[11:23] or '??'


def describe(event: dict) -> str:
    """Uma linha legível para a linha do tempo."""
    kind = event.get('tipo')
    if kind == 'clique':
        extra = ' (' + str(event['estado']) + ')' if 'estado' in event else ''
        return f"clique {event.get('botao', 'esquerdo')} em «{event.get('texto') or event.get('nome') or event.get('widget')}» [{event.get('widget')}] na janela «{event.get('janela', '')}»{extra}"
    if kind == 'tecla':
        return f"tecla {event.get('tecla')} em {event.get('widget', '?')}"
    if kind == 'alternancia':
        return f"«{event.get('texto') or event.get('nome')}» ficou {'marcado' if event.get('marcado') else 'desmarcado'}"
    if kind == 'janela':
        return f"janela «{event.get('titulo')}» {event.get('acao')}"
    if kind == 'pagina':
        if event.get('ferramenta'):
            return f"ferramenta aberta: {event.get('ferramenta')}"
        return f"categoria: {event.get('categoria') or event.get('pagina')}"
    if kind == 'painel_msg':
        return f"mensagem do painel ({event.get('ferramenta')}): {event.get('mensagem')}"
    if kind == 'arquivos':
        return f"{event.get('quantidade')} arquivo(s) no painel: {', '.join(str(p) for p in event.get('caminhos', [])[:3])}"
    if kind == 'executar':
        return f"executar «{event.get('ferramenta')}» com {event.get('arquivos')} arquivo(s)"
    if kind == 'job_pedido':
        return f"job pedido: {event.get('funcao')} em {len(event.get('caminhos', []))} arquivo(s), opções {json.dumps(event.get('opcoes', {}), ensure_ascii=False)}"
    if kind == 'job_inicio':
        return f"job iniciou: {event.get('funcao')} ({event.get('fila', 0)} na fila)"
    if kind == 'job_fim':
        state = 'OK' if event.get('sucesso') else 'FALHA'
        return f"job terminou [{state}] {event.get('funcao')} em {event.get('segundos')} s — {event.get('mensagem', '')}"
    if kind == 'aviso':
        return f"aviso ao usuário: {event.get('mensagem')}"
    if kind in ('erro', 'erro_qt'):
        return f"ERRO ({event.get('onde') or event.get('nivel')}): {event.get('excecao', '')} {event.get('mensagem', '')}".strip()
    if kind == 'nota':
        return f"NOTA DO TESTADOR: {event.get('texto')}"
    if kind == 'roda':
        return f"roda {event.get('modo')}: {event.get('acao') or ''} {event.get('arquivos', '')}".strip()
    if kind == 'atualizacao':
        return f"atualização: {event.get('resultado')}"
    if kind == 'sessao_inicio':
        return f"SESSÃO INICIOU (app {event.get('app')}, {event.get('sistema')}, pid {event.get('pid')})"
    if kind == 'sessao_fim':
        return f"SESSÃO TERMINOU ({event.get('motivo')})"
    if kind == 'encerramento_inesperado':
        return f"ENCERRAMENTO INESPERADO da sessão {event.get('sessao_anterior')} (iniciada em {event.get('iniciada_em')})"
    rest = {k: v for k, v in event.items() if k not in ('t', 'sessao', 'tipo')}
    return f'{kind} {json.dumps(rest, ensure_ascii=False)}' if rest else str(kind)


MAX_TIMELINE = 4000
HEAD_TIMELINE = 300
MAX_ERRORS = 40
CONTEXT = 8


def build_report(events: list[dict], environment: str = '', fatal: str = '', generated: datetime | None = None) -> str:
    """Relatório Markdown (pt-BR) do log: pronto para anexar numa conversa. A pasta pessoal aparece como «~»."""
    generated = generated or datetime.now()
    kinds = Counter(event.get('tipo') for event in events)
    sessions = [e for e in events if e.get('tipo') == 'sessao_inicio']
    jobs = [e for e in events if e.get('tipo') == 'job_fim']
    errors = [e for e in events if e.get('tipo') in ('erro', 'erro_qt')]
    notes = [e for e in events if e.get('tipo') == 'nota']
    unexpected = [e for e in events if e.get('tipo') == 'encerramento_inesperado']
    lines = ['# Log do Modo de Desenvolvedor — Arquivo Local', '',
             f'- **Gerado em:** {generated.strftime("%d/%m/%Y %H:%M")}',
             f"- **Período registrado:** {events[0].get('t', '?')[:19].replace('T', ' ')} até {events[-1].get('t', '?')[:19].replace('T', ' ')}" if events else '- **Período registrado:** (sem eventos)',
             f"- **Versão do app:** {', '.join(sorted({str(s.get('app')) for s in sessions})) or '?'}",
             f'- **Sessões:** {len(sessions)} • **sessões sem fechamento registrado:** {len(unexpected)}',
             f"- **Ações:** {kinds.get('clique', 0)} cliques, {kinds.get('tecla', 0)} atalhos de teclado • **jobs:** {len(jobs)} ({sum(1 for j in jobs if j.get('sucesso'))} ok, {sum(1 for j in jobs if not j.get('sucesso'))} com falha)",
             f"- **Erros e falhas:** {len(errors)} • **notas do testador:** {len(notes)}", '']
    if not events:
        lines.append('_Nenhum evento registrado. Ligue o Modo de Desenvolvedor em Configuração → Desenvolvedor e use o app._')
    # resumo por função
    per_function: dict[str, list[dict]] = {}
    for job in jobs:
        per_function.setdefault(str(job.get('funcao')), []).append(job)
    if per_function:
        lines += ['## Funções usadas', '', '| Função | Execuções | OK | Falhas | Média (s) | Máx (s) |', '|---|---:|---:|---:|---:|---:|']
        for name, items in sorted(per_function.items(), key=lambda kv: -len(kv[1])):
            secs = [float(i.get('segundos') or 0) for i in items]
            ok = sum(1 for i in items if i.get('sucesso'))
            lines.append(f'| {name} | {len(items)} | {ok} | {len(items) - ok} | {sum(secs) / len(secs):.2f} | {max(secs):.2f} |')
        lines.append('')
    if notes:
        lines += ['## Notas do testador', '']
        lines += [f"- `{_time(n.get('t'))}` {n.get('texto')}" for n in notes] + ['']
    if unexpected:
        lines += ['## Sessões sem fechamento registrado', '',
                  'O app não chegou a registrar o fim da sessão. Desligar ou reiniciar o PC sem fechar o app pelo menu da bandeja (versões antes da 1.1.2) conta aqui; compare o «último sinal» com a hora em que você desligou. Uma falha real aparece em «Erros e falhas».', '']
        for u in unexpected:
            seen = f", último sinal {_time(u.get('ultimo_sinal'))}" if u.get('ultimo_sinal') else ''
            lines.append(f"- `{u.get('t', '')[:19]}` sessão anterior {u.get('sessao_anterior')} (iniciada em {u.get('iniciada_em')}{seen}) não fechou normalmente")
        lines.append('')
    if fatal:
        lines += ['## Falha fatal registrada pelo Python (faulthandler)', '', '```', fatal, '```', '']
    # erros agrupados, cada um com o que aconteceu antes
    if errors:
        lines += ['## Erros e falhas', '']
        groups: dict[tuple, list[dict]] = {}
        for error in errors:
            signature = (error.get('tipo'), error.get('onde') or error.get('nivel'), error.get('excecao'), str(error.get('mensagem'))[:160])
            groups.setdefault(signature, []).append(error)
        index = {id(e): i for i, e in enumerate(events)}
        for number, (signature, items) in enumerate(list(groups.items())[:MAX_ERRORS], 1):
            first = items[0]
            title = f"{signature[2] or signature[0]}: {signature[3]}" if signature[3] else str(signature[2] or signature[0])
            lines += [f"### {number}. {title}", '',
                      f"- **Onde:** {signature[1] or '?'} • **ocorrências:** {len(items)} • **primeira:** {first.get('t', '')[:19]} • **última:** {items[-1].get('t', '')[:19]}"]
            position = index.get(id(first), 0)
            before = events[max(0, position - CONTEXT):position]
            if before:
                lines += ['- **O que aconteceu antes (primeira ocorrência):**'] + [f"  - `{_time(b.get('t'))}` {describe(b)}" for b in before]
            if first.get('traceback'):
                lines += ['', '```', str(first['traceback']).rstrip(), '```']
            lines.append('')
        if len(groups) > MAX_ERRORS:
            lines += [f'_… mais {len(groups) - MAX_ERRORS} tipos de erro não detalhados aqui; estão na linha do tempo._', '']
    if environment:
        lines += ['## Ambiente', '', environment.strip(), '']
    # linha do tempo
    lines += ['## Linha do tempo', '']
    shown = events
    omitted = 0
    if len(events) > MAX_TIMELINE:
        omitted = len(events) - MAX_TIMELINE
        shown = events[:HEAD_TIMELINE] + events[-(MAX_TIMELINE - HEAD_TIMELINE):]
    lines.append('```')
    for number, event in enumerate(shown):
        if omitted and number == HEAD_TIMELINE:
            lines.append(f'… {omitted} eventos do meio omitidos (os erros estão acima, completos) …')
        stamp = event.get('t', '')
        lines.append(f"{stamp[:10]} {_time(stamp)}  {describe(event)}")
    lines += ['```', '']
    from diagnostics import mask_home
    return mask_home('\n'.join(lines))
