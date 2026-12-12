"""«PDF fiel»: usa o LibreOffice instalado no computador (opcional) para manter o layout.

O LibreOffice não é distribuído com o app. Como ele sabe buscar coisas na internet, documentos que referenciam
conteúdo externo (imagem ligada, vínculo de planilha, campos de inclusão, DDE) são recusados antes de abrir, e o
perfil descartável usa um proxy morto e macros desligadas. Só formatos abertos em zip são aceitos, porque dá para
inspecioná-los; .doc, .xls e .ppt antigos não.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import documents
import formtools

SUFFIXES = {'documents': ('.docx', '.odt'), 'slides': ('.pptx', '.odp'), 'spreadsheets': ('.xlsx', '.ods')}
XLINK_HREF = '{http://www.w3.org/1999/xlink}href'
TEXT_LINK = '{urn:oasis:names:tc:opendocument:xmlns:text:1.0}a'
_ACTIVE = re.compile(r'\b(INCLUDEPICTURE|INCLUDETEXT|DDEAUTO|DDE|WEBSERVICE|IMPORT\w*)\b', re.I)
TIMEOUT = 150


class OfficeError(ValueError):
    pass


PROFILE_PREFIX = 'arquivo-local-lo-'


def bundled_soffice() -> str | None:
    """LibreOffice que vem DENTRO do pacote (pasta `libreoffice/program/soffice.exe`), ao lado do módulo ou do executável."""
    bases = []
    for raw in (getattr(sys, '_MEIPASS', None), Path(sys.executable).parent if getattr(sys, 'frozen', False) else None, Path(__file__).resolve().parent):
        if raw and Path(raw).resolve() not in bases:
            bases.append(Path(raw).resolve())
    for base in bases:
        for name in ('soffice.exe', 'soffice'):
            candidate = base / 'libreoffice' / 'program' / name
            if candidate.is_file():
                return str(candidate)
    return None


def find_soffice() -> str | None:
    """Primeiro o LibreOffice embutido no pacote (o sistema fica «fechado»), depois o instalado na máquina."""
    inside = bundled_soffice()
    if inside:
        return inside
    found = shutil.which('soffice') or shutil.which('libreoffice')
    if found:
        return found
    for variable in ('ProgramFiles', 'ProgramFiles(x86)'):
        base = os.environ.get(variable)
        if base:
            candidate = Path(base) / 'LibreOffice' / 'program' / 'soffice.exe'
            if candidate.is_file():
                return str(candidate)
    return None


def external_reference(path: Path) -> str | None:
    """Descrição da primeira referência que faria o LibreOffice buscar algo fora do arquivo, ou None."""
    with documents.open_package(path) as bundle:
        for name in bundle.namelist():
            lower = name.lower()
            if lower.startswith('xl/externallinks/') or lower == 'xl/connections.xml':
                return 'vínculo com outra planilha ou conexão de dados'
            if lower.endswith('.rels'):
                for rel in documents.xml(bundle, name):
                    if rel.get('TargetMode') == 'External' and not rel.get('Type', '').endswith('/hyperlink'):
                        return 'conteúdo ligado a um endereço externo'
                continue
            if not lower.endswith('.xml'):
                continue
            tree = documents.xml(bundle, name)
            instructions = []
            for node in tree.iter():
                local = node.tag.rsplit('}', 1)[-1]
                href = node.get(XLINK_HREF)
                if href and node.tag != TEXT_LINK and not href.startswith('#') and (re.match(r'[a-zA-Z][\w+.-]*:|[\\/]|\.\./\.\.', href)):
                    return 'conteúdo ligado a um endereço externo'
                if local == 'instrText' and node.text:
                    instructions.append(node.text)
                if local == 'f' and node.text and _ACTIVE.search(node.text):
                    return 'fórmula que busca dados fora do arquivo'
                for key, value in node.attrib.items():
                    attribute = key.rsplit('}', 1)[-1]
                    if attribute in ('instr', 'formula') and _ACTIVE.search(value):
                        return 'campo ou fórmula que busca dados fora do arquivo'
                if local in ('dde-source', 'dde-connection-decl', 'table-source', 'section-source', 'ddeLink'):
                    return 'conexão com outro arquivo'
            if _ACTIVE.search(''.join(instructions)):
                return 'campo que inclui conteúdo externo'
    return None


def _profile(folder: Path) -> None:
    def item(path, name, value):
        return f'<item oor:path="{path}"><prop oor:name="{name}" oor:op="fuse"><value>{value}</value></prop></item>'

    inet = '/org.openoffice.Inet/Settings'
    items = [item(inet, 'ooInetProxyType', 2), item('/org.openoffice.Office.Common/Security/Scripting', 'MacroSecurityLevel', 3)]
    for scheme in ('HTTP', 'HTTPS', 'FTP'):
        items += [item(inet, f'ooInet{scheme}ProxyName', '127.0.0.1'), item(inet, f'ooInet{scheme}ProxyPort', 9)]
    (folder / 'user').mkdir(parents=True)
    (folder / 'user' / 'registrymodifications.xcu').write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n<oor:items xmlns:oor="http://openoffice.org/2001/registry" xmlns:xs="http://www.w3.org/2001/XMLSchema">'
        + ''.join(items) + '</oor:items>\n', encoding='utf-8')


def _sweep_old_profiles(max_age: float = 3600.0) -> None:
    """Apaga perfis que ficaram presos em execuções anteriores (melhor esforço)."""
    for old in Path(tempfile.gettempdir()).glob(PROFILE_PREFIX + '*'):
        try:
            if time.time() - old.stat().st_mtime > max_age:
                shutil.rmtree(old, ignore_errors=True)
        except OSError:
            pass


def _drop_profile(profile: Path, wait: float = 10.0) -> None:
    """No Windows o soffice.bin continua vivo por instantes depois que o iniciador sai e segura arquivos do perfil
    (WinError 145 na limpeza). Tenta apagar com pausas; se ainda travar, a limpeza final do job tenta de novo."""
    deadline = time.monotonic() + wait
    while True:
        shutil.rmtree(profile, ignore_errors=True)
        if not profile.exists() or time.monotonic() >= deadline:
            return
        time.sleep(0.25)


def run(target: str, paths: list[Path], job: dict, work: Path) -> tuple[list[tuple[Path, str, str]], list[str]]:
    tool = formtools.BY_TARGET[target]
    formtools.read_options(tool, job)
    path = paths[0]
    suffix = path.suffix.lower()
    if suffix not in SUFFIXES[tool.category]:
        raise OfficeError('Use ' + ' ou '.join(s.lstrip('.').upper() for s in SUFFIXES[tool.category]) + '.')
    soffice = find_soffice()
    if not soffice:
        raise OfficeError('O «PDF fiel» precisa do LibreOffice instalado (gratuito). Sem ele, use «Converter».')
    reason = external_reference(path)
    if reason:
        raise OfficeError(f'O arquivo tem {reason}. Por ser um app offline, ele não é aberto no LibreOffice.')
    # O perfil fica FORA da pasta do job: se o Windows ainda segurar um arquivo dele, só sobra lixo no TEMP e a conversão não falha.
    _sweep_old_profiles()
    profile_root = Path(tempfile.mkdtemp(prefix=PROFILE_PREFIX))
    profile = profile_root / 'perfil'
    _profile(profile)
    source = work / f'entrada{suffix}'
    shutil.copyfile(path, source)
    command = [soffice, '--headless', '--norestore', '--nolockcheck', '--nodefault', f'-env:UserInstallation={profile.as_uri()}',
               '--convert-to', 'pdf', '--outdir', str(work), str(source)]
    flags = {'creationflags': subprocess.CREATE_NO_WINDOW} if os.name == 'nt' else {}
    try:
        subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=TIMEOUT, check=False, **flags)
    except subprocess.TimeoutExpired as error:
        raise OfficeError('O LibreOffice demorou demais e foi interrompido.') from error
    except OSError as error:
        raise OfficeError('Não foi possível executar o LibreOffice.') from error
    finally:
        _drop_profile(profile_root)
    result = work / 'entrada.pdf'
    if not result.is_file() or result.stat().st_size == 0:
        raise OfficeError('O LibreOffice não conseguiu converter este arquivo.')
    return [(result, f'{path.stem}-fiel', 'pdf')], ['Convertido pelo LibreOffice: fontes ausentes no computador podem mudar o layout.']
