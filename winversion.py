"""Metadados de versão do ArquivoLocal.exe (a aba «Detalhes» do Windows), no formato do arquivo de versão do PyInstaller.

Um executável sem nome de produto, versão e descrição parece suspeito para o Defender, o SmartScreen e para quem
abre as propriedades do arquivo; com eles, fica claro o que é. Também é exigido por certificados de assinatura de
projetos de código aberto (nome do produto = nome do projeto e versão igual em todo build). Sem Qt.
"""
from __future__ import annotations

import re

PRODUCT = 'Arquivo Local'
COMPANY = 'Arquivo Local (projeto de código aberto)'
DESCRIPTION = 'Arquivo Local — conversor e ferramentas de arquivos, offline'
COPYRIGHT = 'GPL-3.0-only — https://github.com/Luciano-Studants/file-local-mvp'
FILENAME = 'ArquivoLocal.exe'


def numeric_version(version: str) -> tuple[int, int, int, int]:
    """«1.0.3» (ou «1.0.3-dev») → (1, 0, 3, 0): o Windows só aceita quatro números."""
    found = re.match(r'(\d+)\.(\d+)\.(\d+)', version)
    if not found:
        raise ValueError(f'versão inválida: {version!r}')
    return (*(int(part) for part in found.groups()), 0)


def render(version: str) -> str:
    """Conteúdo do arquivo passado ao PyInstaller em `--version-file`."""
    numbers = numeric_version(version)
    text = '.'.join(str(n) for n in numbers)
    fields = [('CompanyName', COMPANY), ('FileDescription', DESCRIPTION), ('FileVersion', text), ('InternalName', 'ArquivoLocal'),
              ('LegalCopyright', COPYRIGHT), ('OriginalFilename', FILENAME), ('ProductName', PRODUCT), ('ProductVersion', text)]
    strings = ',\n        '.join(f"StringStruct('{name}', {value!r})" for name, value in fields)
    return f'''# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([
      StringTable('041604B0', [
        {strings}
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1046, 1200])])
  ]
)
'''
