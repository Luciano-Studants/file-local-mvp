# Testes: Git (CI) e laboratórios Linux e Windows

Três camadas, da mais barata para a mais cara. Cada uma pega coisas que as outras não pegam.

## 1. Git — CI automática (`.github/workflows/ci.yml`)
Roda em **todo PR** e em todo push para `main`, em duas máquinas: `ubuntu-latest` (Python 3.13, FFmpeg 6–8 do apt) e `windows-latest` (Python 3.12, FFmpeg e Tesseract via choco).

| Etapa | O que garante |
|---|---|
| Diagnóstico (`tools/doctor.py`) | versões de Python, FFmpeg, Tesseract, dependências |
| Testes automáticos (`unittest discover`) | ~1 350 testes; FFmpeg real nos de Áudio; log completo guardado como artefato |
| Teste de fumaça (`app.py --smoke-test`) | o app sobe, registra ferramentas e fecha com código 0 |
| Qualidade do PDF (`--only pdf --fast`) | nota 0–100 por função do PDF |
| **Qualidade do Áudio (`--only audio`)** | 104 verificações em 11 funções, com oráculo independente (o FFmpeg decodifica a saída e o numpy mede frequência, nível, amostras); inclui arquivo de 4 h pelo worker |
| Dependências (`dependencias`) | `pip check`, `pip-audit` (informativo), licenças (bloqueia AGPL) |

Relatórios: aba **Actions → run → Artifacts** (`quality-report-ubuntu-latest`, `quality-report-windows-latest`, `test-log-*`). Aprovado = nenhuma função abaixo de 80 e nenhuma falha bloqueante.
Ler o resultado sem abrir o navegador: `gh run list --branch <branch>` e `gh run view <id> --log-failed`.
**Fora do alcance da CI:** instalador (Inno Setup), app empacotado (PyInstaller; workflow manual «Build Windows»), áudio audível, players reais, antivírus, Explorer.

## 2. Laboratório Linux (máquina limpa ou contêiner)
```bash
git clone https://github.com/Luciano-Studants/file-local-mvp.git && cd file-local-mvp
git switch item-audio-10            # ou a branch do portão
sudo apt-get install -y ffmpeg tesseract-ocr libegl1 libgl1 libxkbcommon0 libdbus-1-3 libfontconfig1 fonts-dejavu-core
./dev.sh setup
python tools/doctor.py
./dev.sh test                       # suíte completa (≈ 3 min)
./dev.sh smoke
python tools/quality_suite.py --only audio --out quality-audio     # completa, com 10 min e 4 h de áudio
python tools/quality_suite.py --only pdf --fast --out quality-pdf
```
Variar o FFmpeg: repetir com a versão do apt e com um build estático (BtbN/johnvansickle) — o FFmpeg 8 já mostrou comportamento diferente do 6 (threads/memória), por isso a suíte roda o visualizador sob `RLIMIT_AS` de 1 GiB.

## 3. Laboratório Windows (PC limpo, de preferência 10 e 11)
```powershell
winget install -e --id Git.Git; winget install -e --id Python.Python.3.12; winget install -e --id Gyan.FFmpeg
git clone https://github.com/Luciano-Studants/file-local-mvp.git; cd file-local-mvp; git switch item-audio-10
Set-ExecutionPolicy -Scope Process Bypass
.\dev.ps1 setup; python tools\doctor.py; .\dev.ps1 test; .\dev.ps1 smoke
python tools\quality_suite.py --only audio --out quality-audio
.\dev.ps1 run
```
**Checklist manual (o que a CI não vê) — marcar e anotar a versão do Windows e do FFmpeg (`ffmpeg -version`):**
- [ ] `doctor.py` mostra FFmpeg e ffprobe encontrados (PATH ou pasta do app); «Informações» abre um MP3, um FLAC e um MP4.
- [ ] Nomes com acento, espaço, `#`, parênteses e caminho longo (> 260 caracteres) em Converter, Etiquetas e Bleep; pasta em OneDrive e em disco de rede.
- [ ] **Ouvir** as saídas: Converter (MP3/M4A/Opus), Normalizar (volume parecido entre faixas), Bleep (tom e mudo caem onde marcado), Cortar (sem estalo no corte).
- [ ] **Visualizador:** o MP4 (MPEG-4 + AAC) abre em *Filmes e TV*, no VLC e no Windows Media Player; anotar onde não abre (esperado: sites que exigem H.264).
- [ ] Onda: arrastar alças (Cortar) e arrastar para marcar trechos (Bleep) com mouse e com caneta/touch; tela com escala 125 % e 150 %.
- [ ] Roda (Shift+F9 / menu radial): 4 fatias no Áudio, sub-rodas com 3 fatias; rótulos legíveis em 100 %, 125 % e 150 %.
- [ ] Arquivo aberto em outro programa (ex.: tocando no VLC): o app não corrompe o original e avisa se não conseguir ler.
- [ ] Windows Defender/antivírus não bloqueia o `ffmpeg.exe` nem apaga saídas; saída nunca sobrescreve o original.
- [ ] Cancelar um job longo (4 h): o `ffmpeg.exe` some do Gerenciador de Tarefas e não sobra arquivo parcial.
- [ ] `.\dev.ps1 build` (ou workflow «Build Windows»): o pacote portátil e o instalador abrem e convertem um áudio sem Python instalado.
Registrar resultado no Project («Registro de continuidade») e abrir issue para cada falha, com a versão do FFmpeg.

- [ ] Legendas: arrastar um .srt e conferir a roda (Converter, Sincronizar, Corrigir, Dividir, Verificar); sincronizar +500 ms e abrir no player; unir dois arquivos pelo painel; legenda antiga (Windows-1252) mantém os acentos.

- [ ] ZIP: compactar dois arquivos com acento e extrair pelo app e pelo Explorador; extrair um ZIP criado pelo Windows; conferir que a pasta «-extraido» nunca sobrescreve outra.

- [ ] Documentos: converter um .md com título, lista e tabela para DOCX (abrir no Word sem aviso de reparo), PDF e HTML; abrir um .docx real e um .odt; conferir a cópia limpa em Arquivo › Informações.

- [ ] Planilhas: abrir no Excel o XLSX e o CSV gerados (acentos, zeros à esquerda, decimais com vírgula); converter uma planilha real com várias abas; limpar um CSV.

- [ ] EPUB: abrir num leitor o EPUB criado a partir de um .md; converter um livro real sem DRM; editar título e conferir no leitor.

- [ ] Slides: criar PPTX com fotos de celular (orientação correta) e abrir no PowerPoint; «PDF fiel» de um PPTX, DOCX e XLSX com LibreOffice instalado; sem LibreOffice, conferir a mensagem.

- [ ] Vídeo: com um vídeo de celular (vertical), converter para MP4 MPEG-4 e conferir a orientação; cortar sem recodificar e exato; extrair MP3; GIF; arquivo de ~400 MiB sem travar.

## Quando rodar o quê
- Cada PR: só a camada 1 (automática).
- Fim de categoria (Portão B): camadas 1 + 2 + 3, nas duas plataformas; os resultados de cada sistema valem separadamente.
- Antes de uma versão (tag `v*`): camada 3 completa + «Build Windows».

- Mover (0.9.60): mover um arquivo para outra pasta e para outro disco/pendrive; recusar na confirmação e conferir que nada saiu; mover para uma pasta que já tem o mesmo nome (deve virar `-2`).
- Seletores (0.9.61): abrir qualquer lista de escolha (ex.: «O que fazer» no Vídeo) e conferir que a lista aberta é um cartão arredondado, **sem** retângulo de sombra do Windows em volta; abrir a roda e conferir o mesmo.
- Atualização (0.9.62): com a chave configurada e uma release de teste (rascunho publicado) mais nova, usar «Verificar atualizações agora»: deve oferecer, baixar com barra de progresso, pedir confirmação e abrir o instalador. Testar também: release com manifesto adulterado (deve recusar), sem internet (mensagem amigável) e a opção de desligar a verificação.
- LibreOffice embutido (0.9.64): numa máquina **sem LibreOffice instalado**, instalar o Setup.exe e fazer «PDF fiel» de um DOCX, um XLSX e um PPTX; conferir que funciona e que não aparece janela do LibreOffice. Depois, com o app aberto, conferir no Gerenciador de Tarefas que não sobra `soffice.bin` rodando. Anotar o tamanho do Setup.exe e do ZIP (o relatório do build mostra).
- AppImage (0.9.66): numa distribuição Linux de verdade (Ubuntu/Fedora), `chmod +x` no `.AppImage`, abrir, converter uma imagem e um áudio, conferir ícone e que fechar o app não deixa processo. Anotar a distribuição e o que faltou (bibliotecas gráficas, bandeja do sistema).
- Ícone (1.0.1): no Windows, conferir o ícone novo no `ArquivoLocal.exe` (Explorer), no atalho do Menu Iniciar, na barra de tarefas com o app aberto, na bandeja, no título da janela e em «Aplicativos instalados». Se o Windows ainda mostrar o ícone antigo, é cache: reiniciar o Explorer. No Linux, conferir o ícone do AppImage no gerenciador de arquivos e na janela.
- Painel (1.0.2): no Windows (e com escala de tela 125% e 150%), abrir o app e conferir a tela inicial: dez cartões legíveis sem texto cortado, passar o mouse (fundo claro), Tab até um cartão (borda laranja), clicar e voltar; arrastar um arquivo para a janela.
- Configuração (1.0.3): no Windows, abrir «Configuração»; em «Geral» ligar «Iniciar junto com o Windows», sair e entrar na conta (o app deve abrir na bandeja) e depois desligar (conferir em Gerenciador de Tarefas > Inicializar); desligar o aviso, converter algo e conferir que só a barra de status mostra o resultado; em «Atualizações» desligar/ligar e conferir o item da bandeja; em «Sobre» clicar «Copiar diagnóstico», colar num editor (sem sua pasta pessoal) e «Abrir pasta de dados».
- Modo de Desenvolvedor (1.1.0): ligar em Configuração → Desenvolvedor e conferir a faixa laranja, o título da janela e a dica da bandeja; usar várias ferramentas (uma com erro de propósito, ex.: arquivo inválido), clicar «Anotar problema…», **forçar o fim do app** pelo Gerenciador de Tarefas, reabrir (deve voltar ligado) e gerar o .md em «Registrar Log em .Md»: conferir que mostra «encerramento inesperado», as funções, o erro e a nota, e que **nenhuma senha** aparece (testar «Proteger PDF» com uma senha). Desligar ou reiniciar o PC com o modo ligado: na próxima abertura **não** deve aparecer «sessão sem fechamento registrado» (1.1.2); matar o app pelo Gerenciador de Tarefas deve aparecer, com «último sinal». Conferir que o app não fica perceptivelmente mais lento.
- Propriedades do arquivo (1.1.0): no Windows, clicar com o botão direito em `ArquivoLocal.exe` e no `Setup.exe` → Propriedades → Detalhes: conferir nome do produto, versão (1.1.0.0), descrição e licença. Baixar o `Setup.exe` pelo navegador e anotar se o SmartScreen avisa e o que o Defender diz; se marcar como ameaça, seguir «Alarme falso do Defender» em `docs/ASSINATURA-DE-CODIGO.md`.
- Prateleira (roda global → «Prateleira»): adicionar arquivos de pastas diferentes, arrastar para o Explorer (sempre copia, nunca move), «Remover selecionados», «Limpar prateleira» e conferir que fechar o app esvazia a lista.
- Imagem grande (1.1.2): converter uma imagem entre 40 e 120 megapixels (ex.: cartaz) pela roda rápida; deve converter ou explicar a falta de memória. Cancelar um lote de vários arquivos com **um** clique.
