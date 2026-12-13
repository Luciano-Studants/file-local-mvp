# Plano da versão 1.0 — FileHub (nome de trabalho)

Pedido do Luciano (11/12/2026): app para qualquer pessoa no Windows e no Linux, baixar e usar **sem instalar nada além dele**; checagem de atualização a cada 4 dias; atualização pelo próprio instalador/app sem baixar tudo de novo; primeira versão 1.0 publicada; nome «FileHub — Central de ferramentas para arquivos».

## Decisões já tomadas (padrões; mudam se o Luciano disser)
1. **Atualização:** o app consulta o GitHub Releases no máximo a cada 4 dias, **só avisa e baixa se a pessoa aceitar**, confere SHA-256 e assinatura do manifesto antes de instalar. Pode ser desligada em Configurações. É o único código de rede do app; fica isolado em `updater.py`, **nunca** no caminho de conversão (a regra «offline» continua valendo para converter).
2. **Sistema fechado (decisão do Luciano, 11/12):** tudo que o app precisa vem com ele; o usuário não instala nada. Windows: FFmpeg, Tesseract e **LibreOffice** (para o «PDF fiel»). Linux: AppImage com tudo embutido. Para o instalador não ficar gigante, o LibreOffice entra como **componente que o próprio instalador baixa e confere (SHA-256)**, marcado por padrão; existe também o pacote completo offline (ZIP) com tudo dentro. **Estado (0.9.64):** primeira etapa feita — o LibreOffice vai DENTRO do Setup.exe e do ZIP (sem componente baixado na instalação); se o tamanho incomodar, a variante «leve» (instalador que baixa o componente) vem depois, medindo o tamanho real primeiro. Custo conhecido: +300 a 400 MB no disco.
3. **Nome (decisão de 12/12: continua «Arquivo Local»; «FileHub» descartado por ter marca registrada e produtos homônimos):** «FileHub» é um nome comum; antes de publicar é preciso busca de marca (INPI e registros internacionais) e de repositórios/sites. Até lá, o código interno continua «Arquivo Local» e a troca é um único passo (constante de nome + textos + instalador).
4. **Merge na `main`:** necessário para publicar. Só com autorização explícita do Luciano; ordem #11 → … → #35.

## Bloqueios de publicação (não são código)
- Inventário e pendências jurídicas: `docs/REVISAO-JURIDICA-1-0.md` (0.9.70). **O nome «FileHub» tem marca registrada nos EUA e produtos homônimos: escolher outro.**
- Jurídico: redistribuição do FFmpeg LGPL (texto da licença e código-fonte correspondente), patentes AAC/MP3, DLLs do Tesseract, pesos U²-Net/DUTS-TR, nome/marca.
- Assinatura de código do `Setup.exe` (sem ela o SmartScreen avisa «editor desconhecido») e das atualizações.
- Teste manual do instalador num Windows limpo; Linux nunca foi testado em máquina real fora da CI.

## Trabalho técnico, em ordem
1. Fechar pendências abertas: PRs #11–#35 mesclados; FFmpeg em versão fixa (URL + SHA-256 em `tools/dependencias.json`) — **LibreOffice fixado (0.9.69); FFmpeg pendente de decisão: o BtbN não mantém builds datados por muito tempo, então a opção segura é guardar o build usado como arquivo da própria release (também atende à oferta de código-fonte da LGPL)**; teste do instalador.
2. Auditoria completa: `pip-audit`, licenças, cobertura de testes, tamanho do pacote (hoje ~650 MB no instalador: remover o que não usa, comprimir modelos, `--exclude-module`), tempo de inicialização.
3. `updater.py` (sem Qt, testável) + tela de atualização + opção de desligar + testes com servidor local falso.
4. Linux: AppImage (ou .deb + AppImage), integração com gerenciador de arquivos, adaptadores no lugar do `windows_bridge`. **Estado (0.9.66):** parte 1 feita (AppImage com app + FFmpeg LGPL, build manual); parte 2 (0.9.67): Tesseract e LibreOffice embutidos; faltam integração com o gerenciador de arquivos, adaptadores do `windows_bridge` e teste em Linux real.
5. (nome fica «Arquivo Local»; sem renomear) Versão 1.0.0, notas de lançamento, release com ZIP/Setup/AppImage + manifesto assinado.
6. **Feito (0.9.68)** — Rotina a cada 4 dias: CI agendada (`schedule` no GitHub Actions) com testes, `pip-audit`, checagem de licenças e do tamanho do pacote, abrindo issue se algo falhar. Isso é diferente do app consultar atualizações.

## Auditoria de tamanho (build 48905757149, 0.9.60) — resultado
- Instalado: **896 MB**; `Setup.exe` **260 MB**; ZIP portátil 365 MB. (Os «650 MB» do artefato do GitHub eram instalador + ZIP juntos.)
- Maiores: FFmpeg 402 MB (3 executáveis estáticos de ~133 MB; o `ffplay` nem é usado), Tesseract 96 MB, Qt 74 MB, onnxruntime 48 MB, numpy 40 MB.
- Desperdícios achados: `ffplay` (136 MB); DLLs do Tesseract duplicadas na raiz do pacote (~70 MB: o PyInstaller tratava a pasta como binários); `opengl32sw.dll` (20 MB); cópia de `models`/`tessdata` em `source\` (8 MB).
- Correção aplicada (branch `auditoria-tamanho`): FFmpeg «shared» (DLLs compartilhadas) sem `ffplay`; Tesseract e FFmpeg copiados após o PyInstaller; sem `opengl32sw`. Meta: instalado ~450–500 MB, Setup.exe ~130–150 MB.
- Ainda na lista: remoção de fundo (onnxruntime + numpy + modelo, ~100 MB) como componente opcional baixado pelo instalador; idiomas do OCR; `libx265` que vem dentro do `pillow-heif` (revisar licença GPL na revisão jurídica).
- Reescrever bibliotecas próprias foi avaliado e descartado: ganho de 20–35 MB, risco alto (PDF, HEIC, criptografia, OOXML).
