"""Corte final em Ogg (núcleo sem Qt).

No Ogg, a posição (granule) da última página diz quantas amostras o decodificador deve entregar. O FFmpeg 9.1, ao copiar
Vorbis sem recodificar, perde esse corte e a cópia fica alguns milissegundos mais longa. Aqui a posição da última
página volta a ser a do original; nenhum pacote de áudio é tocado.
"""
from __future__ import annotations

from pathlib import Path

_TAIL = 2 * 65307          # duas páginas Ogg no tamanho máximo


def _table():
    table = []
    for byte in range(256):
        crc = byte << 24
        for _ in range(8):
            crc = ((crc << 1) ^ 0x04C11DB7 if crc & 0x80000000 else crc << 1) & 0xFFFFFFFF
        table.append(crc)
    return table


_CRC = _table()


def page_crc(page: bytes) -> int:
    """CRC da página, com o próprio campo de CRC (bytes 22–25) zerado."""
    crc = 0
    for byte in page[:22] + b'\0\0\0\0' + page[26:]:
        crc = ((crc << 8) & 0xFFFFFFFF) ^ _CRC[(crc >> 24) ^ byte]
    return crc


def last_page(path: Path) -> tuple[int, bytes] | None:
    """(posição no arquivo, bytes) da última página, ou None se o fim não for uma página Ogg íntegra."""
    size = path.stat().st_size
    start = max(0, size - _TAIL)
    with path.open('rb') as handle:
        handle.seek(start)
        tail = handle.read()
    at = tail.rfind(b'OggS')
    while at >= 0:
        page = tail[at:]
        if len(page) >= 27 and page[4] == 0:
            segments = page[26]
            if len(page) == 27 + segments + sum(page[27:27 + segments]) and page_crc(page) == int.from_bytes(page[22:26], 'little'):
                return start + at, page
        at = tail.rfind(b'OggS', 0, at)
    return None


def restore_end_trim(source: Path, copy: Path) -> bool:
    """Se a cópia termina depois do original, regrava a posição final e o CRC. Devolve se mudou algo."""
    original, new = last_page(source), last_page(copy)
    if not original or not new:
        return False
    wanted = int.from_bytes(original[1][6:14], 'little', signed=True)
    offset, page = new
    current = int.from_bytes(page[6:14], 'little', signed=True)
    # só encurta, e menos que um bloco máximo do Vorbis: diferença maior é outra coisa, que a conferência deve apontar
    if not 0 <= wanted < current or current - wanted > 8192:
        return False
    page = page[:6] + wanted.to_bytes(8, 'little') + page[14:]
    page = page[:22] + page_crc(page).to_bytes(4, 'little') + page[26:]
    with copy.open('r+b') as handle:
        handle.seek(offset)
        handle.write(page)
    return True
