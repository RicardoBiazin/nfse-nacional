# Histórico

## 0.1.0 — 01/10/2026

Primeira versão.

- DPS leiaute 1.01 (XSD 09/02/2026) com tomador, intermediário, serviço, ISSQN, tributos
  federais, totais aproximados por regime e grupo IBS/CBS opcional.
- Assinatura XMLDSig (RSA-SHA1 padrão, SHA-256 opcional) conferida com libxmlsec1 nos testes.
- Sefin Nacional: emitir, consultar NFS-e, chave por Id da DPS, cancelamento, parâmetros municipais.
- ADN: distribuição por NSU (emitidas e recebidas), eventos, DANFSe.
- Emissão idempotente (pendente → autorizada/rejeitada/indefinida + reconsulta).
- Certificado A1 com senha no Cofre do Windows; mTLS sem chave em claro no disco.
- Interface PySide6 (empresas, emissão, notas) e CLI; exportação .xlsx e XML.
- 43 testes automáticos (API simulada, certificado autoassinado).

Não testado ainda contra o servidor real: precisa de um certificado A1 ICP-Brasil.

## 0.1.1 — 01/10/2026

- Regra E0010: aplicativo próprio só pode usar série 1–49999. A série 70000 que aparece nas
  notas do portal é a do Emissor Web; o app usa a própria série (padrão 1) e numeração própria.
- Dica da faixa de série no cadastro da empresa.

## 0.1.2 — 01/10/2026

- Aba Notas: seletor de ambiente para consulta (padrão **Produção**, onde estão as notas reais),
  separado do ambiente de emissão da empresa. Antes a sincronização rodava na Produção Restrita
  (vazia) e o resultado sumia da barra de status: parecia que "nada acontecia".
- Sincronização mostra o resultado em caixa de mensagem e avisa quando o ambiente de testes está vazio.
- Botão Buscar; período padrão desde 1º de janeiro.
- Confirmação extra para cancelar nota de produção.
- Validado contra o ADN real: mTLS com A1 ICP-Brasil, campos JSON (`LoteDFe`, `NSU`,
  `ChaveAcesso`, `TipoDocumento`, `TipoEvento`, `ArquivoXml`) e leitura de 28 documentos
  (NFS-e emitidas, recebidas e eventos de cancelamento/substituição). O ADN não manda
  `UltimoNSU`/`MaiorNSU`; o fim é o 404 com E2220.

## 0.2.0 — 01/10/2026

- **DANFSe gerado localmente** (novo `danfse.py`, reportlab + segno) no layout da NT SE/CGNFS-e
  008/2026: página única A4, Arial/Microsoft Sans Serif, QR Code da Consulta Pública,
  blocos suprimidos conforme notas 2–4, faixa "NFS-e SEM VALIDADE JURÍDICA" em homologação,
  marca d'água CANCELADA/SUBSTITUÍDA. A API `/danfse` do ADN foi suspensa pela própria NT
  (responde 503 em todos os hosts) — era o erro do botão DANFSe (PDF).
- Tabela IBGE de municípios (Anexo A) e logo oficial da NFS-e em `recursos/`.
- Ícone próprio do aplicativo (janela, barra de tarefas e .exe) e "Sobre" com o ícone.

## 0.3.0 — 01/10/2026

- Emitir: campo **Buscar tomador** (qualquer parte do nome ou do CPF/CNPJ) que preenche o
  tomador inteiro, e botão **Repetir última nota deste tomador** (serviço, valor, códigos e
  tributação da última nota autorizada).
- Notas: botão **Duplicar nota** — copia uma nota emitida para a aba Emitir com competência de hoje.
- Tomadores das notas emitidas (inclusive pelo portal) entram no cadastro automaticamente,
  na sincronização e ao abrir a empresa.

## 0.4.0 — 01/10/2026

- **Vários certificados por empresa** (nova tabela `certificados`, aba "Certificados" no cadastro):
  adicionar, tornar principal, remover. Aceita o mesmo CNPJ ou o mesmo CNPJ raiz (filial).
  O principal é usado na emissão; se vencer, o app usa sozinho o válido com maior validade.
- Senha no keyring passa a ser por certificado (`CNPJ:serial`); o certificado único das versões
  anteriores é migrado automaticamente na primeira abertura.
- CLI: `empresa-importar` pode ser repetido (`--principal`, `--cnpj` para filial) e novo `certificados`.

## 0.5.0 — 01/10/2026

- Descritivo oficial abaixo dos campos de código (tributação nacional, NBS, local da prestação,
  município do tomador e do cadastro da empresa), inclusive do valor padrão da empresa;
  código inexistente aparece em laranja.
- Esses campos aceitam busca pela descrição ("consultoria", "Belo Horizonte"...) e gravam só o código.
- Tabelas do Anexo B (lista de serviços nacional e NBS 2.0) em `recursos/`; novo `tabelas.py`.

## 0.5.1 — 01/10/2026

- Executável em **arquivo único** (`nfse_nacional_unico.spec` → `dist_unico\NFSE_Nacional.exe`)
  para rodar de Google Drive/pasta de rede. A versão em pasta copiada para o Drive dava
  "Failed to load Python DLL ... python313.dll" (DLL carregada do drive virtual). Testado
  abrindo direto de `G:\Drives compartilhados\...`.

## 0.6.0 — 01/10/2026

- **Importar XML/PDF…** (aba Notas): vários arquivos ou uma pasta inteira (com subpastas), XML,
  PDF de DANFSe e .zip. Do PDF o app lê a chave de acesso e baixa o XML oficial da Sefin
  (testado em produção com a NFS-e nº 17), e busca os eventos no ADN. Notas repetidas são puladas.
- **Exportar XML/PDF…**: das notas selecionadas (Ctrl/Shift + clique, Ctrl+A) ou de todas as
  listadas, escolhendo XML (com eventos), PDF do DANFSe ou os dois. Arquivos `NFSe_<nº>_<chave>`.
- CLI: `importar CNPJ caminhos...` e `exportar --pdf-pasta`.

## 0.6.1 — 01/10/2026

- **Correção grave:** "Nova empresa" com certificado (ou CNPJ) de empresa já cadastrada
  sobrescrevia o cadastro existente com o formulário vazio (município, regime do SN, serviço
  padrão, NBS, descrição). Agora o app abre o cadastro existente e só adiciona o certificado.
  Cadastro da empresa restaurado (backup do banco em `nfse_nacional_backup_20261001.db`).
- Campo "Alíquota ISS" trava sozinho quando a regra proíbe informá-la (ex.: Simples Nacional
  sem retenção) e avisa quando é obrigatória (com retenção), evitando E0595/E0617 e afins.

## 0.6.2 — 01/10/2026

- Emitir: campo **"Tributos aprox. Simples (%)"** (só para ME/EPP) com a alíquota efetiva do
  mês, por nota (`pTotTribSN`). Vem preenchido com o padrão da empresa e, ao emitir, o valor
  usado vira o novo padrão — a alíquota do Simples varia mês a mês com a receita de 12 meses.

## 0.6.3 — 01/10/2026

- **Primeira NFS-e emitida pelo app** em Produção Restrita (nº 1, série 1, 01/10/2026): DPS,
  assinatura e envio aceitos pela Sefin Nacional.
- DPS de ME/EPP passa a levar `tribFed/piscofins` com CST 00 e tpRetPisCofins 0, como o Emissor
  Web do portal — no DANFSe aparece "0 - PIS/COFINS/CSLL Não Retidos".
- DANFSe: "Valor Líquido da NFS-e + IBS/CBS" mostra R$ 0,00 quando a nota não tem IBS/CBS,
  igual ao DANFSe oficial (antes "-").

## 0.7.0 — 01/10/2026

- **Versão web interna** (`nfse_nacional/web/`, FastAPI + Jinja2 + HTMX) sobre o mesmo núcleo:
  Emitir (busca de tomador, repetir/duplicar, descritivos e busca de códigos, alíquota pela regra,
  % Simples), Notas (filtros, sincronizar ADN em segundo plano, DANFSe, XML, planilha, exportar
  .zip, importar XML/PDF/ZIP, reconsultar, cancelar), Empresa/Certificados, Usuários, Auditoria.
- Login por usuário (scrypt), papéis consulta/emissor/admin, bloqueio após 5 erros, sessão com
  expiração por inatividade, CSRF em todo POST, auditoria de emissão/cancelamento/login.
- `NFSE_Servidor.exe` (`servidor.py`): HTTPS autoassinado, `instalar-servico` (tarefa ao iniciar o
  Windows como SYSTEM + regra de firewall), sincronização automática do ADN (padrão 4 h),
  backup diário do banco (`NFSE_BACKUP_DESTINO` para uma cópia extra), `importar-dados-desktop`.
- Cofre do servidor: senha do certificado no banco cifrada com DPAPI de máquina (o serviço não vê
  o keyring do usuário). Dados em `C:\ProgramData\NFSE_Nacional`, pasta só para SYSTEM/Admins.

## 0.7.1 — 01/10/2026

- **Consultar município** (desktop: Configurar empresa → Tributação → Consultar; web: Empresa →
  "Consultar município no sistema nacional"): dava HTTP 404. Os parâmetros municipais ficam no
  **ADN** (`/parametrizacao/{IBGE}/convenio` e `/parametrizacao/{IBGE}/{01.06.01.000}/{data}/aliquota`),
  não nos caminhos `/parametros_municipais` da Sefin citados no manual. Validado com certificado
  real: Florianópolis com convênio ativo e ISS de 2,00% para o serviço 01.06.01.
- A consulta marca o convênio como Ativo/Inativo e preenche a "Alíquota ISS padrão" com a do
  município (usada só quando a regra exige, como na retenção pelo tomador).

## 0.7.2 — 15/10/2026

- **Busca de tomador por empresa:** a lista mostrava os tomadores de todas as empresas. Nova
  tabela `empresa_tomadores` liga cada tomador às empresas que emitiram para ele (o cadastro do
  tomador continua único por CPF/CNPJ). Desktop e web filtram pela empresa selecionada.
- Bancos antigos são ligados automaticamente pelas notas emitidas ao abrir o app.

## 0.7.3 — 15/10/2026

- `NFSE_Servidor.bat`: menu da versão web (iniciar nesta janela, abrir no navegador, instalar e
  remover o serviço com elevação automática para administrador, situação do serviço e da porta,
  importar dados do desktop, criar/redefinir administrador, ver o log). Aceita a opção por
  argumento (`NFSE_Servidor.bat 5`) e a porta pela variável `NFSE_PORTA`. Fica ao lado do
  `NFSE_Servidor.exe` (ou usa o `.venv` na pasta do código). `.gitattributes` força CRLF em `.bat`.

## 0.7.4 — 15/10/2026

- **HTTPS que o navegador aceita:** o certificado autoassinado fazia o Chrome/Edge mostrar
  "Sua conexão não é particular" (CertificateAuthorityInvalid) — parecia que a versão web não
  funcionava. Agora o servidor cria uma **AC local** e emite o certificado do site assinado por
  ela (SAN com nome e IPs, uso de chave de servidor, 825 dias). Renova sozinho se o IP mudar ou
  perto do vencimento, mantendo a mesma AC. O certificado antigo é trocado na primeira partida.
- Cada PC confia uma vez na AC: `NFSE_Servidor.bat` opção 9 (no servidor) ou
  `Confiar_no_servidor_NFSe.bat` (nos outros PCs; baixa `https://SERVIDOR:8443/ca.crt`, mostra a
  impressão digital e instala em Raiz Confiável do usuário, sem administrador).
- Opção 1 do menu abre o navegador sozinha; opção 5 mostra a impressão digital da AC.
- Novo comando `NFSE_Servidor.exe confiar-certificado`; rota pública `/ca.crt` (só o certificado).

## 0.8.0 — 21/10/2026

- **Repositório público** (AGPL-3.0). Antes, o histórico foi reescrito para trocar dados reais
  usados nos testes (cliente, CNPJ, endereço e valor) por fictícios; nenhum certificado, chave
  ou senha jamais foi versionado (conferido em todo o histórico).
- **Versão para navegador** (`web/`, site `nfse-nacional` no Netlify, domínio nfse.biazin.com.br):
  DANFSe a partir do XML (porte do `danfse.py` para jsPDF, mesmo layout), marca d'água pelo
  XML do evento, lote em .zip, consulta de códigos (serviços, NBS, municípios). Nada sai do
  navegador. Portão anti-robô (prova de trabalho + cookie HMAC) igual ao do EditPDFree.
- Executáveis publicados em GitHub Releases.


## 0.11.0 (web 0.2.0) — 29/12/2026

**DANFSe v2.1 (NT 008 v1.03.01, de 15/12/2026)**, no desktop e na web.

- Bloco novo "Simples Nacional" (receita bruta, alíquota e valor do IBS e da CBS), campo "Reg. Apur. Tributária pelo SN
  para IBS/CBS", linha "Código da Atividade do Simples Nacional" e a opção "Optante Pendente".
- "Total de Ajustes (Deduções/Reduções)" no lugar de "Total Deduções/Reduções"; no IBS/CBS, "Ajustes da Base de Cálculo" e
  "Base de Cálculo Após Ajustes".
- PIS/COFINS retidos (código 1) saem da apuração própria e entram nas contribuições retidas.
- Sem IBS/CBS na DPS, "Valor Líquido + IBS/CBS" repete o valor líquido (antes R$ 0,00).
- Descrição do serviço e informações complementares dividem o espaço que sobra, com quebra pela largura do texto.
- Corrigido (desktop): sem o grupo IBSCBS, a "Base de Cálculo" do IBS/CBS mostrava a do ISSQN.
- Os campos `regApIBSCBSSN`, `cAtvSN`, `vReceitaBrutaSN` e `gTribSN` ainda não estão no XSD 1.02: são lidos quando
  vierem no XML, mas o emissor não os envia e não foram testados com XML real da Sefin.

## 0.10.2 — 25/12/2026

- **A sincronização pulava documentos.** O ADN entrega os documentos *depois* do número (NSU) pedido, e o
  programa pedia já a partir do seguinte. O primeiro documento de cada empresa nunca chegava e, na
  primeira carga, podia faltar mais um a cada 50, sem aviso. Notas emitidas pelo programa não eram
  afetadas; podiam faltar notas recebidas, notas emitidas por outro sistema e eventos de cancelamento.
- **O que faltou é recuperado sozinho:** a primeira sincronização depois de atualizar relê tudo uma
  vez, em cada empresa e ambiente, e grava só o que não estiver no banco. Se for interrompida, continua
  de onde parou.
- **Notas recebidas no leiaute 1.02 chegam pela sincronização**, no mesmo endereço de sempre. O endereço
  `/v2` do ADN só recebe lotes de documentos, não distribui.

Conferido no ADN de produção com duas empresas: todos os documentos chegaram, inclusive o primeiro.

## 0.10.1 — 23/12/2026

- **Nota "indefinida" agora é resolvida.** Quando a conexão caía no envio, o programa consultava a DPS
  com o identificador no formato errado e o sistema nacional recusava (E2400), nos dois leiautes. A nota
  ficava "indefinida" e o Reconsultar mostrava erro. Nenhuma nota era duplicada nem perdida. Quem tem
  nota nessa situação deve atualizar e usar **Reconsultar**.
- **Leiaute 1.02 testado na Produção Restrita:** nota autorizada, XML válido no schema oficial, DANFSe,
  consulta pela DPS e pela chave e reconsulta. Falta testar CNPJ com letras, IBS/CBS e cancelamento.

## 0.10.0 — 23/12/2026

**Leiaute 1.02 (NT 009) e CNPJ com letras**, no desktop, na linha de comando e na versão de rede.

- **CNPJ alfanumérico** aceito no certificado, no cadastro da empresa, no tomador, na consulta à
  Receita, na importação (XML e PDF), na sincronização e no DANFSe. Pode ser digitado com ou sem
  pontuação, em maiúsculas ou minúsculas; dígito verificador errado é recusado na hora.
- **O leiaute é escolhido sozinho:** 1.01 enquanto os CNPJ da nota são numéricos e 1.02 quando o da
  empresa ou o do tomador tem letras. Quem quiser pode fixar "Sempre 1.02" no cadastro da empresa
  (campo "Leiaute da DPS"). O XML do 1.01 não mudou.
- **Cada leiaute no seu endereço da Sefin:** emissão, reconsulta e cancelamento seguem o leiaute em
  que a nota foi emitida, mesmo que o cadastro mude depois.
- **Regras novas conferidas antes do envio no 1.02:** IBS/CBS obrigatório desde a competência 10/2026
  (Simples: 2027), NBS obrigatória com IBS/CBS, classificação tributária do mesmo CST, indicador da
  operação e código municipal do MEI.
- **DANFSe** lê os dois leiautes, inclusive o destinatário diferente do tomador e os ajustes de base
  de cálculo. Duplicar uma nota avisa também quando esses dados ficam de fora.
- Schemas oficiais do 1.02 incluídos; os do 1.01 continuam.
- Linha de comando: erro comum (empresa de teste, valor recusado, arquivo que não existe) sai em uma
  linha, com código 1. No `.exe` abria a janela "Unhandled exception in script".

Conferido com os schemas oficiais e uma Sefin simulada; ainda falta uma emissão no sistema real. A
sincronização continua no endereço do ADN do 1.01: falta conferir se as notas recebidas no 1.02 chegam
por ele. Se alguma não aparecer, importe o XML ou o PDF do DANFSe.

## Web 0.1.9 — 23/12/2026

- DANFSe de notas do leiaute 1.02 e de CNPJ com letras.

## Web 0.1.8 — 23/12/2026

- Dependências atualizadas para corrigir alertas de segurança (`npm audit` sem pendências):
  dompurify 3.5.2 e vite 8.4.5. O funcionamento do site e o layout do DANFSe não mudam.

## 0.9.11 — 23/12/2026

Correções de uma revisão completa do programa. **Ao abrir, o banco é convertido** (a cópia de
antes fica ao lado, em `nfse_nacional_antes_da_0.9.11.db`). Uma versão anterior não deve ser usada
no banco convertido: para voltar, use a cópia.

Emissão:

- **"1.500" era emitido como R$ 1,50.** Agora é mil e quinhentos; valor que dá para ler de dois
  jeitos ("1,500") é recusado, e a confirmação mostra o valor lido, não o texto digitado. No JSON da
  linha de comando, "1.500" é recusado por ser ambíguo.
- **Nota autorizada aparecia como rejeitada** quando o envio caía e o reenvio recebia E0014 ("DPS já
  existe"): agora o programa busca a nota que existe e confere se é a mesma. Se for outra (número
  já usado por outro sistema), explica e não assume a nota alheia. Resposta de sucesso sem a NFS-e
  dentro vira "indefinida", nunca "autorizada".
- **Versão de rede: clique duplo, F5 ou Voltar emitiam a nota duas vezes.** Cada formulário emite no
  máximo uma. Uma emissão lenta também não para mais o servidor para os outros usuários.
- **Numeração:** salvar o cadastro não desfaz mais os números usados desde que a tela foi aberta, nem
  leva o número do ambiente de testes para produção; número que já tem nota é pulado.
- A nota nº 1 de teste impedia gravar a nº 1 de produção (o Id da DPS é o mesmo nos dois ambientes).
- Emissão nos primeiros segundos do dia não cai mais na véspera.
- Retenção "pelo intermediário" saiu da tela: não havia onde informar o intermediário.

Duplicar nota:

- Nota sem tomador deixava na tela o cliente anterior; nota com ISS retido perdia a alíquota.
- Avisa o que a tela não copia (retenções federais, desconto condicionado, tomador estrangeiro,
  intermediário, obra, dedução).

Consulta e sincronização:

- Nota entre duas empresas do mesmo banco só aparecia em uma delas. A conversão recupera as que faltavam.
- Um documento ilegível travava a sincronização para sempre: agora fica guardado, o resto entra e
  ele é tentado de novo a cada sincronização.
- DANFSe de nota guardada e importação de XML funcionam sem certificado (vencido ou ausente).
- XML de teste não entra mais como nota de produção.
- Percentual com "%" ou inválido no cadastro derrubava as telas: agora é conferido ao salvar.

Servidor da rede:

- **O serviço parava depois de 72 horas** e não iniciava com o notebook na bateria. Em servidor já
  instalado, rode de novo a opção 3 do `NFSE_Servidor.bat`.
- Sair, trocar a senha ou desativar o usuário encerra a sessão de verdade (o cookie antigo deixa de
  valer). Todos precisam entrar de novo uma vez depois da atualização.
- A chave da autoridade certificadora local fica cifrada (DPAPI) e as autoridades novas só valem
  para a rede interna. A que já existe continua a mesma; ver "Autoridade certificadora" no README.
- Links e redirecionamentos só aceitam endereço do próprio site; a sincronização automática pula a
  empresa de teste; mudança manual da numeração fica na auditoria.

Projeto: `pypdf` 7.4.2 e dependências do `web/` sem alertas conhecidos, `requirements-lock.txt` com as
versões exatas, testes automáticos no GitHub Actions e cerca de 70 testes novos.

## Web 0.1.7 — 28/11/2026

- Cloudflare Web Analytics (sem cookie, sem banner) no `/sobre/` e no app web: um `<script defer>`
  externo com o token do site, liberado na CSP (`script-src` e `connect-src`) e fora do portão
  (o navegador busca direto na Cloudflare). Teste novo confere beacon e CSP e barra qualquer outro
  script externo. Programa desktop sem mudança de funcionamento.

## 0.9.10 — 01/12/2026

- **Sobre** do desktop mostra "Criado por Ricardo Biazin", o link do projeto no GitHub, o site
  biazin.com.br e a licença (AGPL-3.0); o rodapé da versão web interna traz os mesmos links.

## 0.9.9 — 01/12/2026

- **Instabilidade do sistema nacional com mensagem clara**: HTTP 5xx, excesso de requisições ou o
  "E999 - Erro não catalogado" do ADN agora aparecem como "O sistema nacional da NFS-e está
  instável... nada foi perdido, tente em alguns minutos" (desktop e web), com o código técnico no
  fim para citar. Ao emitir, E999 deixa a nota "indefinida" (o Reconsultar resolve) em vez de
  "rejeitada", e o histórico da nota traz uma linha curta no lugar do JSON cru.

## 0.9.8 — 02/11/2026

- **Empresa de teste (fictícia)**: menu *Teste* no desktop, cartão na página *Empresa* da web
  (admin) e `empresa-teste` / `empresa-teste-remover` na linha de comando. CNPJ 99.888.777/0001-00,
  certificado autoassinado gerado na hora, 2 tomadores e 2 notas de exemplo (com DANFSe).
  O Emissor recusa falar com o sistema nacional por ela (antes de reservar número); "Validar e
  salvar XML" funciona. Remover apaga só ela e não mexe em tomador que já existia.

## 0.9.7 — 02/11/2026

- **Quatro temas**: Claro, Escuro, Sunset e Azul claro. No desktop, menu *Tema* (fica salvo em`n  `preferencias.ini` na pasta de dados); na versão web interna, seletor no rodapé (cookie por
  navegador). Sem escolha, segue o modo do Windows/navegador.
- Botão "Emitir NFS-e" sem folha de estilo própria (ela fazia o botão ignorar as cores do tema).

## 0.9.6 — 02/11/2026

- **Nota que faltava na sincronização**: o ADN entregou os NSU 31 e 32 sem o 30 (NFS-e nº 18)
  e o app seguiu adiante, então ela nunca mais vinha. Agora cada sincronização relê os últimos
  50 NSU já vistos e grava o que não estiver no banco; basta clicar em "Sincronizar ADN".

## 0.9.5 — 30/10/2026

- **Página de apresentação indexável** na versão web: <https://nfse.biazin.com.br/sobre/>
  (título, descrição, Open Graph, recursos, perguntas frequentes e JSON-LD WebApplication +
  FAQPage). O portão anti-robô deixa passar só `/sobre/` (lista fechada de arquivos) e
  `/sitemap.xml`; o app continua protegido e com `noindex` (que agora sai da Edge Function, não
  mais do `netlify.toml`). `robots.txt` com `Allow: /sobre/` e `Sitemap:`; `sitemap.xml` novo.
  Web 0.1.1. Programa desktop sem mudança de funcionamento.

## 0.9.4 — 27/10/2026

- Porta e segurança do e-mail trocadas (SSL/TLS na 587, STARTTLS na 465) davam`n  `[SSL: WRONG_VERSION_NUMBER]`: agora o envio avisa o par certo antes de conectar, a tela de
  empresa valida ao salvar e trocar a Segurança ajusta a porta.

## 0.9.3 — 27/10/2026

- Gmail derrubando a conexão no login (`SMTPServerDisconnected: Connection unexpectedly closed`)
  agora aparece como senha recusada, com a dica da senha de app; espaços nas pontas da senha
  são ignorados.

## 0.9.2 — 27/10/2026

- O programa fechou sozinho uma vez no "Enviar e-mail de teste" (queda nativa 0xc0000409, sem
  mensagem). Não reproduziu em teste (Gmail real com usuário errado, SMTP local aceitando, envio
  de nota): agora o desktop grava `falhas.log` na pasta de dados (erro sem tratamento e queda do
  processo, com a pilha de todas as threads) para achar a causa se voltar a acontecer.
- Botão de teste fica desabilitado ("Enviando teste…") até o resultado; não dispara com Enter.
- Erro de e-mail com mensagem clara: usuário/senha recusados lembram da "senha de app".
## 0.9.0 — 27/10/2026

- **Consulta de CNPJ** no tomador (desktop e web): razão social, endereço, telefone e e-mail da
  base pública da Receita (BrasilAPI; se falhar, CNPJ.ws). Automática ao digitar um CNPJ novo
  com o nome vazio; o botão "Consultar CNPJ" força. Avisa se a situação não for ATIVA. CPF não
  tem fonte pública.
- **CEP preenche o endereço**: logradouro, bairro e município (IBGE) pelo ViaCEP (reserva:
  BrasilAPI). A grafia com acento do CEP substitui a da Receita quando é a mesma rua.
- **Envio da NFS-e por e-mail** ao tomador, com DANFSe (PDF) e XML (e o XML do cancelamento):
  SMTP por empresa (Configurar empresa > E-mail, com atalhos para Gmail, Microsoft 365, Yahoo,
  Locaweb e Hostinger), senha no cofre (Windows no desktop, DPAPI no servidor), cópia oculta,
  assunto e mensagem com campos ({numero}, {tomador}, {valor}...), botão de teste. Na emissão,
  "Enviar por e-mail ao tomador"; na aba Notas, "Enviar por e-mail" para uma ou várias notas e
  coluna com a data do último envio. Cada envio (ou falha) fica registrado.
- Mensagem do E0595 explica quando o percentual do Simples foi digitado na alíquota do ISS
  (empresa cadastrada como "Não optante"); erro de município aponta onde corrigir.
