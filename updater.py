"""Atualização do aplicativo (núcleo sem Qt). É o ÚNICO módulo com código de rede; a conversão de arquivos continua 100% offline.

Fluxo: a cada 4 dias (se ligado) consulta o GitHub Releases → baixa `manifest.json` e `manifest.json.sig` → confere a assinatura Ed25519
com a chave pública embutida → só então confia no manifesto (versão, nome, tamanho e SHA-256 do instalador) → baixa o instalador e confere
tamanho e SHA-256 → entrega o caminho para a interface abrir. Nada é instalado sem a pessoa aceitar, e nada sem assinatura válida.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

REPOSITORY = 'Luciano-Studants/file-local-mvp'
RELEASES_URL = f'https://api.github.com/repos/{REPOSITORY}/releases/latest'
# Chave pública Ed25519 (base64, 32 bytes) da assinatura dos lançamentos. Vazia = atualização segura ainda não configurada: o app NÃO consulta a rede.
# Gere o par com `python tools/gerar_chave_assinatura.py`; a chave privada vai só para o segredo UPDATE_PRIVATE_KEY do GitHub.
UPDATE_PUBLIC_KEY = '/XHDmu+y0WqqAUKqAwgqmMYnSLTervKIkfqtP231a+w='
CHECK_INTERVAL = 4 * 24 * 3600
ALLOWED_HOSTS = ('api.github.com', 'github.com', 'objects.githubusercontent.com', 'release-assets.githubusercontent.com')
MAX_JSON = 2 * 1024 * 1024
MAX_INSTALLER = 2 * 1024 ** 3
TIMEOUT = 15
INSTALLER_PATTERN = re.compile(r'^[A-Za-z0-9._-]+-Setup\.exe$')


class UpdateError(Exception):
    """Mensagem pronta para mostrar à pessoa (português)."""


@dataclass
class UpdateInfo:
    version: str
    notes: str
    page_url: str
    installer_name: str = ''
    installer_url: str = ''
    installer_sha256: str = ''
    installer_size: int = 0
    manifest: bytes = b''
    signature: bytes = b''

    @property
    def can_install(self) -> bool:
        return os.name == 'nt' and bool(self.installer_url)


def configured() -> bool:
    return bool(UPDATE_PUBLIC_KEY.strip())


def version_key(text: str) -> tuple:
    """'v1.0.0' > '0.9.61-phase2-dev'; a mesma numeração sem sufixo vale mais que a pré-versão."""
    match = re.match(r'^v?(\d+)\.(\d+)\.(\d+)(.*)$', text.strip())
    if not match:
        raise UpdateError(f'Número de versão não reconhecido: {text[:40]!r}.')
    a, b, c, suffix = match.groups()
    return int(a), int(b), int(c), 0 if suffix.strip() else 1


def is_newer(candidate: str, current: str) -> bool:
    return version_key(candidate) > version_key(current)


# ---------- estado (arquivo JSON na pasta de dados; só local) ----------

def _state_path(folder: str | os.PathLike) -> Path:
    return Path(folder) / 'atualizacao.json'


def load_state(folder: str | os.PathLike) -> dict:
    try:
        data = json.loads(_state_path(folder).read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(folder: str | os.PathLike, state: dict) -> None:
    Path(folder).mkdir(parents=True, exist_ok=True)
    target = _state_path(folder)
    temp = target.with_suffix('.tmp')
    temp.write_text(json.dumps(state, ensure_ascii=False), encoding='utf-8')
    os.replace(temp, target)


def due(state: dict, now: float | None = None) -> bool:
    """Automático: ligado (padrão), configurado e passados 4 dias desde a última consulta."""
    if not configured() or not state.get('enabled', True):
        return False
    return (time.time() if now is None else now) - float(state.get('last_check', 0) or 0) >= CHECK_INTERVAL


# ---------- rede (só https, só hosts do GitHub, tamanho limitado) ----------

class _SafeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _check_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme != 'https' or parsed.hostname not in ALLOWED_HOSTS:
        raise UpdateError('Endereço de atualização não permitido.')


def fetch(url: str, limit: int = MAX_JSON, timeout: float = TIMEOUT) -> bytes:
    _check_url(url)
    opener = urllib.request.build_opener(_SafeRedirect)
    request = urllib.request.Request(url, headers={'User-Agent': 'ArquivoLocal-updater', 'Accept': 'application/vnd.github+json'})
    try:
        with opener.open(request, timeout=timeout) as response:
            data = response.read(limit + 1)
    except (urllib.error.URLError, OSError, TimeoutError) as error:
        raise UpdateError('Não consegui falar com o servidor de atualizações. Verifique a internet e tente de novo.') from error
    if len(data) > limit:
        raise UpdateError('A resposta do servidor é grande demais.')
    return data


def verify_signature(manifest: bytes, signature: bytes, public_key_b64: str | None = None) -> None:
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    key_text = (UPDATE_PUBLIC_KEY if public_key_b64 is None else public_key_b64).strip()
    if not key_text:
        raise UpdateError('A atualização segura ainda não está configurada nesta versão.')
    try:
        key = Ed25519PublicKey.from_public_bytes(base64.b64decode(key_text))
        key.verify(base64.b64decode(signature.strip()), manifest)
    except (InvalidSignature, ValueError) as error:
        raise UpdateError('A assinatura da atualização não confere. Ela NÃO será instalada.') from error


def parse_manifest(manifest: bytes, tag: str) -> dict:
    try:
        data = json.loads(manifest.decode('utf-8'))
        assert isinstance(data, dict) and isinstance(data['assets'], dict)
    except (ValueError, KeyError, AssertionError, UnicodeDecodeError) as error:
        raise UpdateError('O manifesto da atualização está ilegível.') from error
    if str(data.get('version', '')).lstrip('v') != tag.lstrip('v'):
        raise UpdateError('O manifesto não é da versão anunciada.')
    return data


def check(current_version: str, fetcher: Callable[..., bytes] = fetch, public_key_b64: str | None = None) -> UpdateInfo | None:
    """Devolve a atualização disponível e verificada, ou None se já está na última versão."""
    if not configured() and public_key_b64 is None:
        raise UpdateError('A atualização segura ainda não está configurada nesta versão.')
    try:
        release = json.loads(fetcher(RELEASES_URL).decode('utf-8'))
        tag = str(release['tag_name'])
        assets = {item['name']: item['browser_download_url'] for item in release.get('assets', [])}
    except (ValueError, KeyError, TypeError, UnicodeDecodeError) as error:
        raise UpdateError('Resposta inesperada do servidor de atualizações.') from error
    if release.get('draft') or release.get('prerelease'):
        return None
    if not is_newer(tag, current_version):
        return None
    if 'manifest.json' not in assets or 'manifest.json.sig' not in assets:
        raise UpdateError('A versão nova não traz manifesto assinado; não será instalada.')
    manifest = fetcher(assets['manifest.json'])
    signature = fetcher(assets['manifest.json.sig'])
    verify_signature(manifest, signature, public_key_b64)          # nada do manifesto é usado antes disto
    data = parse_manifest(manifest, tag)
    info = UpdateInfo(version=tag.lstrip('v'), notes=str(release.get('body') or '')[:4000], page_url=str(release.get('html_url') or ''),
                      manifest=manifest, signature=signature)
    for name, meta in data['assets'].items():
        if INSTALLER_PATTERN.match(name) and name in assets:
            info.installer_name, info.installer_url = name, assets[name]
            info.installer_sha256 = str(meta['sha256']).lower()
            info.installer_size = int(meta['size'])
    if info.installer_url and (not re.fullmatch(r'[0-9a-f]{64}', info.installer_sha256) or not 0 < info.installer_size <= MAX_INSTALLER):
        raise UpdateError('O manifesto traz dados inválidos para o instalador.')
    return info


def download(info: UpdateInfo, folder: str | os.PathLike, progress: Callable[[int, int], None] | None = None,
             cancelled: Callable[[], bool] | None = None, timeout: float = TIMEOUT) -> Path:
    """Baixa o instalador para uma pasta própria, confere tamanho e SHA-256 do manifesto assinado e devolve o caminho."""
    if not info.installer_url:
        raise UpdateError('Esta versão não tem instalador para o seu sistema.')
    _check_url(info.installer_url)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target, partial = folder / info.installer_name, folder / (info.installer_name + '.parte')
    digest = hashlib.sha256()
    received = 0
    opener = urllib.request.build_opener(_SafeRedirect)
    request = urllib.request.Request(info.installer_url, headers={'User-Agent': 'ArquivoLocal-updater'})
    try:
        with opener.open(request, timeout=timeout) as response, partial.open('wb') as out:
            while chunk := response.read(1024 * 1024):
                received += len(chunk)
                if received > info.installer_size:
                    raise UpdateError('O arquivo baixado é maior que o anunciado. Descartado.')
                digest.update(chunk)
                out.write(chunk)
                if progress:
                    progress(received, info.installer_size)
                if cancelled and cancelled():
                    raise UpdateError('Download cancelado.')
        if received != info.installer_size or digest.hexdigest() != info.installer_sha256:
            raise UpdateError('O arquivo baixado não confere com o manifesto assinado. Descartado.')
        os.replace(partial, target)
    except (urllib.error.URLError, OSError, TimeoutError) as error:
        raise UpdateError('O download foi interrompido. Tente de novo.') from error
    finally:
        partial.unlink(missing_ok=True)
    return target


def launch_installer(path: str | os.PathLike) -> None:
    """Abre o instalador (Windows). A interface fecha o app logo depois para o Inno Setup poder substituir os arquivos."""
    if os.name != 'nt':
        raise UpdateError('A instalação automática só existe no Windows por enquanto.')
    os.startfile(str(path))      # noqa: S606 - o arquivo acabou de ser conferido contra o manifesto assinado
