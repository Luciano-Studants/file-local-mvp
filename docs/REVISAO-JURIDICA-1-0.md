# Revisão jurídica da versão 1.0 — inventário e pendências

> **Isto NÃO é parecer jurídico.** É o inventário técnico do que o pacote redistribui, o que cada licença costuma exigir e o que ainda não está resolvido, para levar a um advogado de propriedade intelectual/software. Preparado em 12/12/2026 (0.9.70). Onde há dúvida, está marcado **CONFIRMAR**.

## 1. Decisões que dependem do Luciano (nada disso é código)
1. **Nome: decidido em 12/12 manter «Arquivo Local» (projeto de estudo). «FileHub» foi descartado:** Pesquisa rápida na web (12/12/2026, não substitui busca de anterioridade no INPI/USPTO/EUIPO):
   - há marca **FILEHUB registrada nos EUA** (registro 5836579, de 13/08/2019, nº de série 88266605; conferir classe e titular em https://trademarks.justia.com/882/66/filehub-88266605.html);
   - há vários produtos de software com nome igual ou quase igual: «CB FileHub» (Android), «FileHub – File Explorer» (iOS), «File Hub» da imoreapps (iOS), «RAV FileHub» (app do roteador RAVPower), um serviço de automação chamado «filehub» e um projeto no SourceForge.
   - Mercado igual (gerenciar/converter arquivos) + nome igual = risco real de conflito e de confusão. Sugestão: escolher outro nome (ou manter «Arquivo Local», que também precisa de busca) e **só então** fazer a busca formal de marca. A troca no código é um passo único (constante de nome + textos + instalador).
2. **FFmpeg:** decidido (12/12): a release guarda o build exato e o código-fonte correspondente (0.9.71, `ffmpeg-origem/`).
3. **HEIC com x265 (pillow-heif):** manter, limitar a leitura ou remover a gravação de HEIC (ver §3).
4. **Assinatura de código** do `Setup.exe` (sem ela o SmartScreen avisa «editor desconhecido»). Opções, condições e passo a passo, com o fluxo já preparado no workflow: `docs/ASSINATURA-DE-CODIGO.md`.

## 2. O projeto
- Licença do app: **GPL-3.0-only** (base Open Tangerine, GPL-3.0-only, © 2026 Sintax Error Private Limited; ícones do original **não** usados). Código-fonte completo vai dentro do pacote (`source/`) e no GitHub.
- Nenhum componente AGPL (PyMuPDF e Ghostscript recusados de propósito; o CI bloqueia AGPL).
- Rede: só o `updater.py` (GitHub Releases, manifesto assinado). Aviso de privacidade: a consulta de atualização revela o IP à GitHub; vale uma frase na tela de Configurações e no README. **CONFIRMAR** necessidade de texto de privacidade/LGPD com o advogado.

## 3. Componentes redistribuídos

| Componente | Licença | O que costuma exigir | Estado | Pendência |
|---|---|---|---|---|
| Bibliotecas Python permissivas (Pillow, pypdf, pillow-heif*, resvg-py, pypdfium2, numpy, onnxruntime, cryptography, openpyxl, python-pptx, lxml, XlsxWriter, defusedxml, markdown-it-py…) | MIT, BSD, Apache-2.0, HPND, PSF | manter avisos e textos | textos em `licenses/` e `THIRD_PARTY_NOTICES.md` | conferir lxml/numpy/Pillow «bundled» a cada atualização (feito no CI de licenças só para AGPL) |
| **Qt (PySide6-Essentials / shiboken6)** | LGPL-3.0 (ou GPL) | texto da licença, aviso de uso, permitir trocar as DLLs/`.so` (pacote «onedir» permite), oferecer o código-fonte da versão usada | `LGPL-3.0-only.txt` está no pacote | **CONFIRMAR**: incluir os avisos de terceiros do próprio Qt (libpng, freetype, harfbuzz…) e a indicação do código-fonte da versão exata (6.12.1) |
| **pillow-heif → libheif, libde265, x265** | libheif/libde265 LGPL-3.0; **x265 GPL-2.0** | fonte do x265; compatibilidade com GPL-3.0-only | avisado em `THIRD_PARTY_NOTICES.md` | **CONFIRMAR** se o x265 do wheel é «GPL-2.0-or-later» (compatível) ou só «2.0» (incompatível com GPL-3.0-only); **patentes HEVC** (pools de licenciamento) — risco de distribuir codificador HEVC. Opções: manter só leitura, remover gravação de HEIC, ou aceitar o risco por escrito |
| **FFmpeg (build LGPL, BtbN, «shared»)** | LGPL-2.1+ (sem `--enable-gpl`/`nonfree`, conferido em `package.py` e nos scripts) | texto da licença; aviso de uso; **código-fonte correspondente ou oferta escrita**; ligação dinâmica (DLLs/`.so` separadas: ok); permitir substituição | texto copiado do build para o pacote; versão/SHA-256 em `ffmpeg/ORIGEM.txt` | hospedar o fonte do build exato (commit está na linha `-version`); BtbN não mantém builds datados (§1.2). Sem x264/x265 no FFmpeg |
| **Codecs: AAC e MP3** (encoders nativos/`libmp3lame` do FFmpeg) | LGPL (código) | o código ser livre **não** concede patente | — | **CONFIRMAR** patentes: as do MP3 são tidas como expiradas (2017); AAC ainda tem pool ativo. Decidir se o app avisa ou se a conversão para AAC sai do 1.0 |
| **Tesseract** (Windows: build UB-Mannheim; Linux: pacote apt) + `tessdata_fast` | Apache-2.0 (programa e dados) + licenças das bibliotecas que acompanham | licenças de cada DLL/`.so` | Linux: textos `copyright` de cada pacote são copiados (0.9.70); Windows: lista das DLLs em `tesseract/COPIADOS.txt` | **Windows: identificar a licença de cada DLL** do instalador do UB-Mannheim (leptonica, libpng, libjpeg, libtiff, libwebp, zlib, curl/openssl, libarchive…) e anexar os textos |
| **LibreOffice 26.8.3** (extraído do instalador oficial, podado: sem idiomas além de en-US/pt-BR, dicionários, ajuda, galeria, temas de ícones) | MPL-2.0 + dezenas de componentes de terceiros (fontes, ICU, etc.) | texto da licença, aviso, oferta do código-fonte das partes MPL, avisos de terceiros | `ORIGEM.txt` com URL/SHA-256; textos do raiz copiados para `licenses/LibreOffice/`; fonte: https://www.libreoffice.org/download/download-libreoffice/ | **CONFIRMAR a política de marca da Document Foundation**: uma versão **podada/reempacotada** pode não poder usar o nome «LibreOffice» como se fosse o produto oficial; dizer «inclui componentes do LibreOffice» e nunca usar o logotipo. Conferir licenças das **fontes** que ele traz (Windows: pasta `Fonts`, ~50 MB) |
| **Modelo U²-Net (`u2netp.onnx`)** | Apache-2.0 | aviso | texto em `licenses/` | pesos treinados no conjunto **DUTS-TR**, de termos não revistos (pesquisa/não comercial?). **CONFIRMAR** ou trocar o modelo / tornar a remoção de fundo um componente opcional baixado |
| `models/` IS-Net | uso só não comercial | — | **não usado** | manter fora |
| Open Tangerine (base) | GPL-3.0-only | manter aviso e licença | em `NOTICE` | — |

## 4. Obrigações de distribuição (checklist por release)
- [ ] `LICENSE` (GPL-3.0), `NOTICE`, `THIRD_PARTY_NOTICES.md` e `licenses/` dentro do ZIP, do Setup.exe e do AppImage (feito por `package.py` / `package_linux.py`).
- [ ] Código-fonte do app (`source/Desktop`) dentro do pacote e no repositório, na versão exata do release.
- [ ] Código-fonte (ou oferta escrita) do FFmpeg e das partes MPL do LibreOffice, **na versão distribuída**.
- [ ] Release com o SHA-256 de cada arquivo e `manifest.json` assinado (a chave privada fica só no segredo `UPDATE_PRIVATE_KEY`).
- [ ] Texto de privacidade curto (atualização consulta o GitHub; nada é enviado sobre os arquivos).
- [ ] Revisão do advogado dos itens **CONFIRMAR** acima antes de publicar a 1.0.

## 5. O que o código já faz para ajudar
- `package.py`/`package_linux.py` recusam FFmpeg GPL/nonfree; o CI bloqueia AGPL; `tools/dependencias.json` fixa o LibreOffice; `ORIGEM.txt` registra URL e SHA-256 do que entrou; as licenças dos pacotes do apt usados no Tesseract do Linux são copiadas junto.
