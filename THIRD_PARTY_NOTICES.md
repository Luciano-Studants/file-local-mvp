# Avisos de terceiros — Arquivo Local MVP radial

Dependências fixadas em `requirements.txt`: Pillow 13.0.0 (HPND; os codecs embutidos no wheel, como o libavif usado para AVIF, têm as licenças listadas em `licenses/Pillow-13.0.0-LICENSE.txt`), pypdf 7.3.1 (BSD-3-Clause), pillow-heif 1.9.0 (BSD-3-Clause; leitura e gravação de HEIC/HEIF; os wheels embutem libheif e libde265, LGPL-3.0, e o codificador **x265, GPL-2.0**, cujo código-fonte está nos endereços de `licenses/pillow_heif-1.9.0-LICENSES_bundled.txt`; o HEVC tem patentes de terceiros), resvg-py 0.5.0 (MIT; embute o motor resvg 0.48.1, MIT ou Apache-2.0, e dependências permissivas listadas em `licenses/resvg_py-0.5.0-SBOM.cyclonedx.json`; usado para desenhar SVG, com o QtSvg como alternativa), PySide6-Essentials 6.12.1 e shiboken6 6.12.1 (Qt dinamicamente distribuído sob as opções de licença aplicáveis). O build portátil usa PyInstaller 6.22.3. No Windows, instala também pywin32 (`pywin32>=306,<400`) para consultar a seleção das views Shell do Desktop e do Explorador via COM. O empacotador registra versões e copia os avisos de licença disponíveis das distribuições instaladas; revise o resultado final antes de redistribuir. Textos mantidos no projeto estão em `licenses/`.

A ponte Windows consulta somente o estado atual de Shift via `GetAsyncKeyState` e a seleção da view Shell ativa do Desktop ou do Explorador após o atraso de ativação. Shift+F9 é registrado por `RegisterHotKey`, sem hook de teclado ou registro de outras teclas. As ações globais podem gravar texto ou referências de arquivos no clipboard do sistema, ou iniciar Windows Terminal/PowerShell com um diretório de trabalho; subprocessos usam argumentos separados e `shell=False`. Não captura tela nem envia dados a um servidor. O menu e as conversões não exigem serviço de rede.

A prateleira opcional guarda, apenas em memória até o processo encerrar, no máximo 100 caminhos de arquivo locais selecionados pelo usuário. No arraste, o Qt recebe file URLs como referências com `CopyAction`; o Arquivo Local não lê nem envia o conteúdo desses itens ao arrastá-los.

As conversões da fila usam um processo worker local e uma pasta temporária privada dentro do destino escolhido. O conteúdo gerado só é publicado no destino depois que o worker termina com sucesso. Cancelamento antes dessa promoção remove o staging temporário; falha abrupta do próprio sistema pode deixar uma pasta temporária oculta para limpeza manual.

Este MVP não inclui componentes do aplicativo nativo para macOS e não usa ícones do Tangerine original. O componente Desktop-base é Open Tangerine, Copyright 2026 Sintax Error Private Limited, sob GPL-3.0-only. Consulte `LICENSE` e `NOTICE`.

O OCR da 0.9.22 usa o Tesseract (Apache-2.0) como programa externo opcional e os dados de idioma `tessdata_fast` (Apache-2.0) incluídos em `tessdata/`; ver `licenses/SOURCES.md`. O Tesseract não é uma dependência do `requirements.txt` e roda offline, em processo separado, sem rede.

A leitura de Illustrator (.ai) da 0.9.23 usa o pacote `pypdfium2` 5.15.2 (Apache-2.0 ou BSD-3-Clause), que embute o PDFium (BSD-3-Clause/Apache-2.0) e suas bibliotecas (FreeType, lcms2, libjpeg-turbo, OpenJPEG, libpng, libtiff, zlib, ICU, abseil…, todas permissivas); os textos estão em `licenses/pypdfium2-5.15.2-LICENSE.txt` e `licenses/pypdfium2_5.15.2-LICENSES_bundled.txt`.

A remoção de fundo da 0.9.25 usa o ONNX Runtime 1.29.0 (MIT), o NumPy 2.5.3 (BSD-3-Clause) e os pesos do U²-Net (Apache-2.0; `models/u2netp.onnx`, conferido por SHA-256); textos em `licenses/`. Os pesos foram treinados no conjunto DUTS-TR, cujos termos não foram revistos juridicamente. O modelo IS-Net (DIS5K, só uso não comercial) não é usado. Tudo roda offline.

**Senha de PDF (0.9.39).** O pacote `cryptography` 51.0.1 (Apache-2.0 ou BSD-3-Clause; textos em `licenses/cryptography-51.0.1-LICENSE.APACHE.txt` e `-LICENSE.BSD.txt`) fornece o AES que o `pypdf` usa para proteger e abrir PDFs com AES-256; os wheels embutem o OpenSSL (Apache-2.0). Dependências dele: `cffi` 2.1.1 (MIT-0, `licenses/cffi-2.1.1-LICENSE.txt`) e `pycparser` 3.12 (BSD-3-Clause, `licenses/pycparser-3.12-LICENSE.txt`). Todas compatíveis com a GPL-3.0-only do projeto.

O FFmpeg/ffprobe (0.9.43, categoria Áudio) é usado como programa externo, em processo separado, sem rede (`-protocol_whitelist file`), e não é uma dependência do `requirements.txt`. O pacote distribuído só aceita um build **LGPL** (sem `--enable-gpl` nem `--enable-nonfree`), verificado por `package.py`; a versão, a origem, o SHA-256 e as licenças do build escolhido serão registrados aqui quando ele for fixado (pendente). Builds GPL (apt/choco) servem só para desenvolvimento e testes.

A categoria Documentos (0.9.55) usa `defusedxml` 0.7.1 (PSF-2.0, leitura segura de XML), `markdown-it-py` 4.3.0 (MIT, inclui trechos do markdown-it, MIT) e `mdurl` 0.1.2 (MIT); textos em `licenses/`.

A categoria Planilhas (0.9.56) usa `openpyxl` 3.1.5 (MIT) e `et-xmlfile` 2.0.0 (MIT; inclui código sob a licença PSF); textos em `licenses/`.

A categoria Slides (0.9.58) usa `python-pptx` 1.0.2 (MIT), `lxml` 6.2.1 (BSD-3-Clause; embute libxml2 e libxslt, MIT), `XlsxWriter` 3.3.5 (BSD-2-Clause) e `typing_extensions` 4.16.0 (PSF-2.0); textos em `licenses/`. O «PDF fiel» chama o LibreOffice instalado pela pessoa, que **não** é distribuído.
