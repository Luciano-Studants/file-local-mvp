# Plano geral — todas as categorias, funcionalidades e formatos (10/12/2026)

Decisão do usuário (10/12/2026): implementar tudo em sequência, de forma autônoma, informando cada entrega.
Regras de sempre: offline, originais intactos, saída com nome novo, nada parcial, entrada tratada como hostil, sem AGPL, sem libx264/libx265 no FFmpeg.

## Entregues
| Categoria | Entrada | Funcionalidades |
|---|---|---|
| Imagens | png jpg webp tif bmp avif heic svg svgz ai emf wmf | conversões, recortar, redimensionar, girar, canvas, comprimir, ajustar, níveis, nitidez, fundo, remover fundo, anotar, formas, marca d'água, ocultar, metadados, OCR, PDF único, colagem |
| PDF | pdf | texto, imagens, OCR, páginas em imagens, dividir, organizar, unir, carimbar, preencher, tarjar, comprimir, metadados, proteger, remover senha |
| Áudio | mp3 m4a aac wav flac ogg opus aiff wma (e áudio de mp4/mkv/mov/webm) | informações, converter, metadados, canais, cortar, normalizar, comprimir, bleep, visualizador |

## A fazer, nesta ordem (risco crescente)
### 1. Legendas — entrada: srt vtt ass ssa · só biblioteca padrão
Converter (SRT, VTT, TXT) · Sincronizar (adiantar/atrasar, ajustar FPS) · Corrigir (ordem, numeração, sobreposição, marcações, UTF-8) · Unir · Dividir · Verificar (relatório).

### 2. Arquivos — entrada: zip tar tar.gz tgz tar.bz2 tar.xz gz (e qualquer arquivo para compactar) · biblioteca padrão
Compactar (ZIP, TAR.GZ) · Listar conteúdo · Testar integridade · Extrair (pasta nova; sem links, sem caminhos para fora, limites contra bomba) · RAR e 7z só leitura, em decisão separada de dependência.

### 3. Documentos — entrada: txt md html docx odt · markdown-it-py, python-docx, odfpy, defusedxml
Converter (TXT, MD, HTML, DOCX) · Extrair texto e imagens · Metadados e cópia limpa · Unir textos · Codificação e fim de linha · Documento em PDF (conteúdo, sem layout fiel).

### 4. Planilhas — entrada: csv tsv xlsx ods · openpyxl, odfpy
Converter (CSV, TSV, XLSX, ODS, JSON) · Informações · Separar abas · Unir arquivos · Limpar (espaços, linhas vazias, duplicadas) · Proteção contra fórmulas em CSV.

### 5. EPUB — entrada: epub · zipfile, defusedxml
Informações e capa · EPUB em TXT, HTML, MD · Metadados · Validar estrutura · TXT/MD/DOCX em EPUB.

### 6. Slides — entrada: pptx pdf (odp) · python-pptx
Texto e notas · Imagens embutidas · Metadados · PDF em PPTX (visual) · Imagens em PPTX. PPTX em PDF só com LibreOffice instalado (opcional).

### 7. Vídeo — entrada: mp4 mkv mov webm avi wmv · FFmpeg
Informações · Remover áudio · Extrair áudio · Quadro em imagem · Cortar · Dividir · Converter (MKV/MP4 sem recodificar; WebM VP9; MP4 MPEG-4) · Comprimir · Redimensionar/girar · Velocidade · Vídeo em GIF. **Sem H.264** até haver revisão jurídica.

### 8. Ações globais e plataforma
Mover com confirmação · adaptadores Linux · FFmpeg em versão fixa · build e instalador do Windows testados.

## Pronto de cada entrega
Módulo de núcleo sem Qt, testes (válidos, hostis, original intacto), painel e roda (máx. 8 fatias, rótulo ≤ 13), CI, RELEASE e registro no Project.
