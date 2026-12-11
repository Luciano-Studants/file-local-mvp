"""Mover arquivos (núcleo sem Qt): a única ação do app que tira um arquivo do lugar, sempre depois de confirmada.

Nunca sobrescreve (colisão vira «-2», «-3»…). Entre discos, copia, confere o conteúdo e só então apaga o original;
se algo falhar, o original continua onde estava.
"""
from __future__ import annotations

import errno
import hashlib
import os
import shutil
import stat
from pathlib import Path

MAX_FILES = 100


class MoveError(Exception):
    def __init__(self, message: str, moved: list[str] | None = None):
        super().__init__(message)
        self.moved = moved or []


def _regular(path: Path) -> os.stat_result:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise MoveError(f'«{path.name}» não é um arquivo comum (pasta e atalho não são movidos).')
    return info


def check(paths: list[str], destination: str) -> tuple[list[Path], Path]:
    """Valida tudo antes de mover o primeiro arquivo."""
    if not 1 <= len(paths) <= MAX_FILES:
        raise MoveError(f'Selecione de 1 a {MAX_FILES} arquivos.')
    folder = Path(destination)
    if not folder.is_absolute() or str(destination).startswith(('\\\\', '//')) or folder.is_symlink() or not folder.is_dir():
        raise MoveError('Escolha uma pasta local de destino.')
    folder = folder.resolve()
    sources = []
    for raw in paths:
        path = Path(raw)
        try:
            _regular(path)
        except OSError as error:
            raise MoveError(f'«{path.name}» não foi encontrado.') from error
        if path.parent.resolve() == folder:
            raise MoveError(f'«{path.name}» já está nessa pasta.')
        sources.append(path)
    return sources, folder


def _digest(path: Path) -> bytes:
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').digest()


def _copy_then_delete(source: Path, target: Path) -> None:
    handle = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0), 0o600)   # FileExistsError sobe
    try:
        with os.fdopen(handle, 'wb') as out, source.open('rb') as data:
            shutil.copyfileobj(data, out, 1024 * 1024)
            out.flush()
            os.fsync(out.fileno())
        if _digest(source) != _digest(target):
            raise MoveError(f'A cópia de «{source.name}» não conferiu; o original foi mantido.')
        shutil.copystat(source, target)
        source.unlink()
    except BaseException:
        if source.exists():              # nunca apagar a única cópia
            target.unlink(missing_ok=True)
        raise


def _move_one(source: Path, target: Path) -> None:
    try:
        if os.name == 'nt':
            os.rename(source, target)            # no Windows falha se o destino existir
        else:
            os.link(source, target)              # idem; depois remove o nome antigo
            try:
                source.unlink()
            except OSError:
                target.unlink(missing_ok=True)
                raise
    except FileExistsError:
        raise
    except OSError as error:
        if error.errno not in (errno.EXDEV, errno.EPERM, errno.EOPNOTSUPP, errno.ENOSYS) and getattr(error, 'winerror', None) != 17:
            raise
        _copy_then_delete(source, target)


def move(paths: list[str], destination: str) -> list[str]:
    sources, folder = check(paths, destination)
    moved: list[str] = []
    for source in sources:
        try:
            for number in range(1, 10_001):
                target = folder / (source.name if number == 1 else f'{source.stem}-{number}{source.suffix}')
                if target.exists() or target.is_symlink():
                    continue
                try:
                    _move_one(source, target)
                except FileExistsError:
                    continue
                moved.append(str(target))
                break
            else:
                raise MoveError('Já existem arquivos demais com esse nome no destino.')
        except MoveError as error:
            raise MoveError(str(error), moved) from error
        except OSError as error:
            raise MoveError(f'Não foi possível mover «{source.name}» (permissão, arquivo em uso ou disco cheio).', moved) from error
    return moved
