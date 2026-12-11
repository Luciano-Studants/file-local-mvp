"""Leitura de texto de arquivos do usuário (núcleo sem Qt): BOM, UTF-8 e Windows-1252."""
from __future__ import annotations


def decode(data: bytes) -> tuple[str, str | None]:
    """(texto, aviso). BOM decide; sem BOM tenta UTF-8 e cai para Windows-1252 avisando. Fins de linha viram \\n."""
    encoding = 'utf-16' if data.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig'
    note = None
    try:
        text = data.decode(encoding)
    except UnicodeError:
        if encoding == 'utf-16':
            raise ValueError('O arquivo UTF-16 está corrompido.')
        text = data.decode('cp1252', errors='replace')
        note = 'A codificação não era UTF-8; foi lida como Windows-1252. Confira os acentos.'
    if '\x00' in text:
        raise ValueError('O arquivo não parece ser de texto.')
    return text.replace('\r\n', '\n').replace('\r', '\n'), note
