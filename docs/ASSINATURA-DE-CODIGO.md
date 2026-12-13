# Assinatura de código e o aviso do Windows

> Objetivo: o instalador abrir sem a tela «O Windows protegeu seu PC» / «editor desconhecido», ou, enquanto isso não for possível, assustar o mínimo e ser fácil de conferir.

## Por que o aviso aparece
- O **SmartScreen** desconfia de instalador **sem assinatura digital** (Authenticode) e **sem reputação** (poucos downloads). Os dois fatores contam: assinar ajuda, mas a reputação também se constrói com o tempo.
- O **Defender** às vezes marca como suspeito programas empacotados com PyInstaller (alarme falso conhecido). Isso é diferente do SmartScreen e se resolve enviando o arquivo à Microsoft (abaixo).

## O que o app já faz (1.1.0), sem custo
- O `ArquivoLocal.exe` e o `Setup.exe` agora têm nome do produto, versão, descrição e licença na aba «Detalhes» (`winversion.py` e `ArquivoLocal.iss`). Antes eram anônimos.
- O PyInstaller roda com `--noupx` (executável compactado com UPX é o que mais dispara antivírus).
- Instalador **sem administrador**, que só mexe na pasta do usuário e em chaves do usuário (nada de serviço, driver ou alteração do sistema).
- Cada release traz o **SHA-256** do `Setup.exe` (`.sha256`), do ZIP e do AppImage, e o app confere assinatura Ed25519 + SHA-256 antes de instalar uma atualização.
- O build é feito por CI público (GitHub Actions) a partir da tag, e o código-fonte está no pacote.

## O que de fato remove o aviso: assinar o `Setup.exe`
Opções, em ordem do que faz sentido para este projeto:

| Opção | Custo | Quem pode | Avaliação para o Arquivo Local |
|---|---|---|---|
| **SignPath Foundation** (certificado em nome da fundação, para projetos de código aberto) | grátis | projetos OSS com repositório público, build no GitHub Actions e aprovação manual de cada assinatura; não exige identificação pessoal | **Melhor candidato**, mas a condição «reputação verificável» pode barrar um projeto novo e de estudo. Vale tentar. |
| **Azure Artifact Signing** (ex-Trusted Signing) | ~US$ 10/mês | pessoa física só nos **EUA e Canadá**; organizações nos EUA, Canadá, UE e Reino Unido | **Indisponível** para pessoa física no Brasil. |
| **Certificado OV de uma autoridade certificadora** | ~US$ 300 a 500 por ano | qualquer pessoa/empresa, com validação de identidade | Caro para um projeto de estudo; e mesmo assinado o SmartScreen ainda pode avisar até a reputação crescer. |

Não existe atalho legítimo (certificado «EV» não dá mais reputação instantânea). **Não** desative o Defender/SmartScreen para contornar.

### Condições do SignPath Foundation (resumo)
Licença OSI sem componentes proprietários; projeto **mantido** e **já lançado** na forma a assinar; reputação verificada na entrada; sem ferramentas de invasão; privacidade descrita se o app envia dados a algum lugar; avisar antes de mexer em configuração do sistema; instalador com desinstalação; **MFA** para todos que acessam o SignPath e o repositório; papéis (autor, revisor, aprovador) e **aprovação manual** de cada assinatura; metadados do arquivo com nome do produto = nome do projeto e versão igual em todo build; build verificável a partir do código-fonte; e a expressão **«Code signing policy»** na página inicial e na de download, com o texto padrão e os papéis da equipe.

O que o Arquivo Local já cumpre: GPL-3.0, repositório público, build por CI, instalador com desinstalador e sem administrador, privacidade descrita (a única rede é a consulta de versões ao GitHub, desligável em Configuração), metadados de versão (1.1.0). O que falta é **seu**: MFA, candidatura, política publicada (modelo no README), a conta e o aval de reputação.

## Passo a passo para ligar a assinatura (feito por você; eu não tenho nem peço suas credenciais)
1. Ative a **verificação em duas etapas (MFA)** na sua conta do GitHub.
2. Candidate o projeto em <https://signpath.org> (formulário «Apply»). Informe o repositório, a licença e a página de download (a release do GitHub).
3. Se aprovado: no painel do SignPath crie o **projeto** (slug sugerido `arquivo-local`), a **política de assinatura** de release (slug sugerido `release-signing`, com aprovação manual) e a **configuração de artefato**. O artefato enviado pelo GitHub é um ZIP; um exemplo de configuração (confira no painel, a sintaxe vale a do SignPath):
   ```xml
   <artifact-configuration xmlns="http://signpath.io/artifact-configuration/v1">
     <zip-file>
       <pe-file path="Arquivo-Local-*-Setup.exe">
         <authenticode-sign/>
       </pe-file>
     </zip-file>
   </artifact-configuration>
   ```
4. Conecte o GitHub ao SignPath («Trusted build system») e crie um **token de API** de um usuário com permissão de enviar pedidos.
5. No repositório: **Settings → Secrets and variables → Actions**
   - Segredo `SIGNPATH_API_TOKEN` (o token; copie direto do SignPath para o GitHub, sem colar em chats nem prints).
   - Variável `SIGNPATH_ORGANIZATION_ID` (o ID da organização). **É ela que liga** os passos de assinatura do workflow.
   - Opcionais: `SIGNPATH_PROJECT_SLUG` e `SIGNPATH_SIGNING_POLICY_SLUG` se os slugs forem diferentes dos sugeridos.
6. Crie a tag da versão como de costume. O workflow envia o `Setup.exe`, espera você **aprovar** o pedido no SignPath, baixa o assinado, **confere** com `tools\verificar_assinatura.ps1` (falha se não estiver «Valid») e só então gera o manifesto e o `.sha256` do instalador assinado.
7. Publique a release e, no README, troque o texto de «Política de assinatura de código» para o definitivo.

Limites desta primeira etapa: só o `Setup.exe` é assinado (é o arquivo que o SmartScreen avalia ao baixar). O `ArquivoLocal.exe` dentro dele e o ZIP portátil continuam sem assinatura; assiná-los exige separar o build em duas fases. Fica como evolução.

## Alarme falso do Defender (qualquer versão)
1. Reproduza e anote o nome da detecção (Segurança do Windows → Proteção contra vírus → Histórico).
2. Envie o arquivo em <https://www.microsoft.com/wdsi/filesubmission> escolhendo «Software developer», com o link da release e do repositório.
3. Aguarde a análise (de horas a dias) e baixe de novo. Se continuar, responda com o ID do caso.

## Para quem baixa (texto de apoio)
Se aparecer «O Windows protegeu seu PC»: confira o SHA-256 (`Get-FileHash .\Arquivo-Local-<versão>-Setup.exe` no PowerShell, igual ao do arquivo `.sha256` da release), clique em «Mais informações» e depois em «Executar assim mesmo». Em caso de dúvida, não instale.

## Fontes consultadas (13/12/2026)
- Condições do SignPath Foundation: <https://signpath.org/terms>
- Integração com o GitHub Actions: <https://docs.signpath.io/trusted-build-systems/github>
- Azure Artifact Signing, quem pode usar: <https://learn.microsoft.com/azure/artifact-signing/quickstart>
- Preços de referência (Artifact Signing ~US$ 10/mês; certificado OV US$ 300–500/ano): <https://learn.microsoft.com/en-us/windows/msix/package/signing-package-overview>
