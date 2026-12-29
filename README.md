# NFS-e Nacional

**Página da ferramenta:** https://biazin.com.br/ferramentas/nfse-nacional/

Aplicativo desktop (Windows) para **emitir** e **consultar** a NFS-e do Padrão Nacional,
direto nas APIs do governo, sem provedor intermediário:

- **Sefin Nacional**: emissão síncrona (DPS → NFS-e), consulta por chave e por Id da DPS,
  cancelamento (evento 101101), parâmetros municipais.
- **ADN (Ambiente de Dados Nacional)**: distribuição por NSU das notas **emitidas e recebidas**
  e eventos.
- **DANFSe** v2.1 gerado no próprio app, conforme a NT 008 v1.03 (a API do governo foi suspensa).

Leiautes **DPS 1.01** (XSD de 09/02/2026) e **1.02** (NT 009, XSD de 08/12/2026), este com
**CNPJ alfanumérico**; o programa escolhe o leiaute sozinho. Começa em **Produção Restrita**;
produção só por escolha explícita no cadastro da empresa.

| | |
|---|---|
| **Download (Windows)** | [Releases](https://github.com/RicardoBiazin/nfse-nacional/releases/latest): `NFSE_Nacional.exe` (desktop), `NFSE_Servidor.exe` + `.bat` (versão para a rede) |
| **No navegador** | <https://nfse.biazin.com.br> — DANFSe a partir do XML e consulta de códigos, sem enviar arquivo a ninguém |
| **Licença** | [AGPL-3.0](LICENSE) |

> **Certificado digital:** nunca fica no repositório nem no executável. O `.gitignore` bloqueia
> `*.pfx`, `*.p12`, `*.pem`, `*.key` e o banco local. No desktop o `.pfx` fica em
> `%LOCALAPPDATA%\NFSE_Nacional` com a senha no Cofre de Credenciais do Windows; no servidor, em
> `C:\ProgramData\NFSE_Nacional` com a senha cifrada por DPAPI. Os testes usam certificado
> autoassinado gerado na hora e dados fictícios.

## Versão para navegador (`web/`)

Site estático (Vite + jsPDF) publicado no Netlify, com **portão anti-robô** próprio (prova de
trabalho + cookie assinado numa Edge Function, sem serviço de terceiros; o mesmo do EditPDFree):

- **DANFSe do XML:** solte XMLs de NFS-e (ou um .zip); inclua o XML do evento de cancelamento
  para sair com a marca "CANCELADA"/"SUBSTITUÍDA". Mesmo layout do app (porte de `danfse.py`).
- **Consultar códigos:** lista de serviços nacional, NBS 2.0 e municípios IBGE.
- **Nada sai do navegador:** sem banco, sem upload; CSP `connect-src 'self'` (mais o Cloudflare Web Analytics, sem cookie: beacon em `web/index.html` e `web/public/sobre/index.html`, único script externo; web 0.1.7).

Emitir nota exige o certificado A1 e mTLS com a Sefin, por isso só existe no programa instalado.

Só a página de apresentação <https://nfse.biazin.com.br/sobre/> (`web/public/sobre/`) e o
`sitemap.xml` ficam abertos a robôs e indexáveis; o resto passa pelo portão e leva `noindex`.
Arquivo novo em `public/sobre/` precisa entrar na lista `PUBLICAS` de `portao.ts`.

```powershell
cd web
npm install
npm test                      # DANFSe (JS) + portão
npm run build                 # gera public/dados a partir de ../recursos e o dist/
npm run portao:local          # serve dist/ atrás do portão, em http://localhost:4181
netlify deploy --build --prod # publica (variável PORTAO_SEGREDO já definida no site)
```

O CNAME `nfse` → `nfse-nacional.netlify.app` existe e `REDIRECIONAR_DOMINIO=1` está definido
no Netlify (30/10/2026): o endereço antigo redireciona (301) ao oficial.

## Instalação (desenvolvimento)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements-lock.txt   # versões exatas (requirements-dev.txt = mínimas)
.\.venv\Scripts\python main.py            # interface
.\.venv\Scripts\python -m pytest -q       # testes (sem rede)
```

Executáveis:

- **Arquivo único (para distribuir / rodar de Google Drive ou rede):**
  `.\.venv\Scripts\pyinstaller --noconfirm --distpath dist_unico nfse_nacional_unico.spec`
  gera `dist_unico\NFSE_Nacional.exe` (~64 MB). Ele extrai o Python para a pasta temporária
  local antes de abrir; por isso funciona de `G:\Drives compartilhados\...`.
- **Pasta (desenvolvimento, abre mais rápido):** `.\.venv\Scripts\pyinstaller --noconfirm nfse_nacional.spec`
  gera `dist\NFSE_Nacional\`. **Não copie essa pasta para o Google Drive**: o Windows não consegue
  carregar as DLLs do drive virtual e dá "Failed to load Python DLL ... python313.dll".

Cada PC tem o próprio banco (`%LOCALAPPDATA%\NFSE_Nacional`) e o próprio cofre de senhas:
em outro computador é preciso importar o certificado de novo e sincronizar o ADN.

## Uso

1. **Nova empresa → aba Certificados → Adicionar certificado (.pfx)**. Pode haver vários (renovação, filial com o mesmo CNPJ raiz); o principal é usado e, se vencer, o app passa para o válido. O CNPJ vem do certificado (OID ICP-Brasil
   2.16.76.1.3.3). O .pfx é copiado para `%LOCALAPPDATA%\NFSE_Nacional\certificados` com ACL só do
   usuário e a senha vai para o Cofre de Credenciais do Windows (keyring), nunca para o banco.
2. Preencha município (IBGE), regime (Simples/MEI/não optante), código de tributação nacional
   padrão, série e, se já emitia por outro sistema, o próximo número da DPS.
3. **Emitir NFS-e**: o app valida as regras do Anexo I que dá para checar localmente, valida no
   XSD oficial, assina (XMLDSig RSA-SHA1, C14N) e envia. "Validar e salvar XML" faz tudo menos enviar.
   No tomador, digite o **CNPJ** (dados da Receita) ou o **CEP** (endereço) e o app preenche o
   resto. **Enviar por e-mail ao tomador** manda DANFSe e XML depois de autorizada (configure o
   SMTP em *Configurar empresa > E-mail*; Gmail e Yahoo exigem senha de app).
4. **Notas → Sincronizar ADN** baixa tudo a partir do último NSU (emitidas pelo portal também e as
   recebidas de fornecedores). Daí saem DANFSe, cancelamento, planilha .xlsx e XMLs.
5. **Empresa de teste** (menu *Teste* no desktop, página *Empresa* na web ou `empresa-teste` na linha
   de comando): empresa fictícia (CNPJ 99.888.777/0001-00) com certificado autoassinado, tomadores
   e 2 notas de exemplo, para conhecer as telas. Não fala com o sistema nacional.
6. **Tema** (menu do desktop ou rodapé da versão web): Claro, Escuro, Sunset ou Azul claro; sem
   escolha, segue o modo claro/escuro do Windows.

### Leiaute 1.02 e CNPJ com letras

O CNPJ novo pode ter letras (ex.: `12.ABC.345/01DE-35`). Digite-o como qualquer outro, com ou sem
pontuação, em maiúsculas ou minúsculas: o dígito verificador é conferido na hora.

- **Automático (padrão):** a nota sai no leiaute 1.01, como antes, e passa para o 1.02 quando o CNPJ
  da empresa ou o do tomador tem letras (o 1.01 não aceita letras).
- **Sempre 1.02:** em *Configurar empresa > Identificação > Leiaute da DPS*, na página *Empresa* da
  versão web ou com `empresa-config CNPJ leiaute=1.02` (`leiaute=` volta ao automático).
- No 1.02 o **IBS/CBS é obrigatório** desde a competência 10/2026 (optante do Simples: 2027). Preencha
  indicador da operação, CST e classificação tributária em *Serviço padrão*; sem isso o programa
  avisa antes de enviar.
- Reconsulta e cancelamento seguem o leiaute em que a nota foi emitida, mesmo que o cadastro mude.

### Linha de comando

```powershell
python -m nfse_nacional empresa-teste            # empresa fictícia para conhecer o app
python -m nfse_nacional empresa-importar --pfx C:\cert\empresa.pfx --senha ****
python -m nfse_nacional empresa-config 11222333000181 c_mun=4115200 op_simp_nac=3 reg_ap_trib_sn=1 c_trib_nac=010701 p_tot_sn=6
python -m nfse_nacional simular 11222333000181 nota.json --saida dps.xml   # não envia
python -m nfse_nacional emitir 11222333000181 nota.json
python -m nfse_nacional sincronizar 11222333000181
python -m nfse_nacional notas 11222333000181 --inicio 2026-10-01
python -m nfse_nacional cancelar 11222333000181 12 --motivo 1 --justificativa "Valor digitado errado"
python -m nfse_nacional danfse 11222333000181 12
python -m nfse_nacional exportar 11222333000181 --inicio 2026-10-01 --fim 2026-10-31 --xlsx out.xlsx --xml-pasta xmls
```

O formato do `nota.json` está no topo de [nfse_nacional/cli.py](nfse_nacional/cli.py).

## Emissão idempotente

A nota é gravada como `pendente` (com a DPS assinada) **antes** do envio. Se a conexão cair, a
Sefin responder 5xx, disser que a DPS já existe (E0014) ou responder sucesso sem a NFS-e, o app
consulta `GET /dps/{id}`; achando a NFS-e, confere se ela veio da mesma DPS (emissão, valor e
tomador), baixa e marca `autorizada`, senão marca `indefinida`. **Reconsultar** resolve depois e só
reenvia a mesma DPS (mesmo número) se a Sefin confirmar que ela não existe. Número de DPS que já
tem nota no banco é pulado, mesmo que a numeração seja recuada no cadastro.

Na versão de rede, cada formulário leva uma ficha de uso único: clique duplo, F5 ou Voltar + Emitir
mostram a nota do primeiro envio em vez de emitir outra.

## Detalhes técnicos que custaram descobrir

- **C14N do lxml em subelemento está quebrada** quando há namespace padrão redeclarado
  (`<Signature xmlns=ds>` dentro de `<DPS xmlns=nfse>`): sai `xmlns=""` espúrio e a assinatura
  não bate com a da Sefin. O assinador reserializa o elemento antes da C14N; os testes conferem
  com o libxmlsec1 (`xmlsec`), que tem C14N própria.
- **XSD oficial usa `^...$` em `xs:pattern`** (ex.: `TSSerieDPS`). No libxml2 esses são
  caracteres literais e nada valida; o carregador remove as âncoras ao montar o schema.
- `pAliq`: as RNs E0600–E0640 dependem do regime, da retenção e do **convênio do município**.
  `regras.aliquota_exigida()` decide; marque o convênio no cadastro (ou "Consultar").
- `totTrib`: não optante usa `pTotTrib`, MEI `indTotTrib=0`, ME/EPP `pTotTribSN` (E0710–E0713).
- Com `tpEmit=1` o nome do prestador **não** pode ir na DPS (E0121).
- **Cada leiaute tem o seu endereço na Sefin.** Produção: `/SefinNacional` (1.01) e `/v2` (1.02);
  Produção Restrita: `/SefinNacional` (1.01) e `/API/SefinNacional` (1.02). O endereço vem
  sempre da versão gravada no XML. Na Produção Restrita os dois endereços acham a mesma nota; na
  Produção isso não foi conferido, e consultar no errado poderia dizer que a nota não existe.
- **`GET /dps/{id}` quer só os 42 caracteres**, sem o "DPS" do atributo `Id`; com ele responde 400
  (E2400 "Identificador mal formado"). O manual não avisa.
- A chave de acesso do 1.02 pode ter letras no fim mesmo quando o CNPJ é todo numérico.
- **ADN no 1.02:** `adn.nfse.gov.br/v2` só **recebe** lotes de documentos (`POST /DFe`; `GET /versao`
  responde que aceita NFS-e e DPS 1.02) e não tem consulta por NSU. A distribuição para o contribuinte
  continua só em `adn.nfse.gov.br/contribuintes`, que entrega as notas dos dois leiautes (conferido
  em 25/12/2026 com notas recebidas no 1.02).
- **O NSU de `GET /DFe/{NSU}` é exclusivo:** vêm os documentos *depois* dele, até 50 por vez. O
  primeiro da empresa só aparece pedindo 0.
- No 1.02 `finNFSe` e `indDest` subiram para `infDPS` (obrigatórios mesmo sem IBS/CBS), `xDescServ`
  foi para o fim de `cServ`, `CST`/`cClassTrib` saíram de `gIBSCBS`, e `cIndOp` não pode ir com
  CST 400, 410 e 820 (E0859).
- **Dígito do CNPJ com letras:** o mesmo módulo 11, com cada posição valendo o código ASCII menos 48.

## Pendências

- Leiaute 1.02 emitido, consultado e reconsultado na Produção Restrita em 23/12/2026, com CNPJ numérico
  e optante do Simples. Falta testar no sistema real: CNPJ com letras, grupo IBS/CBS e cancelamento.
- Do 1.02 ainda não há tela para: serviços 99.02 a 99.05 (locação e cessão de bens, condomínios),
  destinatário diferente do tomador, ajustes da base de cálculo e notas de crédito/débito.
- Substituição de NFS-e pela interface (o modelo `DPS.ch_substituida` já existe).
- Tomador estrangeiro, intermediário, obra e retenções federais não têm campo na tela.
- DANFSe: os campos do Simples Nacional criados pela NT 009 v1.02 (`regApIBSCBSSN`, `cAtvSN`,
  `vReceitaBrutaSN`, `gTribSN`) ainda não estão no XSD 1.02 (08/12/2026); até lá saem com "-" ou a
  linha é suprimida. O "DANFSe Especial" (locações, imóveis, condomínios) não é gerado.

## Referências

- Documentação técnica: https://www.gov.br/nfse/pt-br/biblioteca/documentacao-tecnica/documentacao-atual
- Swagger (Produção Restrita, exige certificado): https://adn.producaorestrita.nfse.gov.br/contribuintes/docs/index.html

## Versão web (uso interno na rede)

Um PC/servidor da rede roda `NFSE_Servidor.exe`; os demais acessam pelo navegador.

**Atalho:** `NFSE_Servidor.bat` (ao lado do `.exe`) tem um menu com todas as operações abaixo —
iniciar, abrir no navegador, instalar/remover o serviço (pede administrador sozinho), situação,
importar dados do desktop, criar administrador e ver o log.

1. Copie `dist_unico\NFSE_Servidor.exe` para o servidor (ex.: `C:\NFSE\`).
2. Opcional — trazer os dados do desktop **deste mesmo usuário/PC**:
   `NFSE_Servidor.exe importar-dados-desktop` (banco, certificados e senhas → cofre do servidor).
3. Em um terminal **como administrador**: `NFSE_Servidor.exe instalar-servico` (inicia com o
   Windows, libera a porta 8443 no firewall).
4. Faça cada PC confiar no HTTPS do servidor (uma vez): no servidor, `NFSE_Servidor.bat` opção 9;
   nos outros PCs, `Confiar_no_servidor_NFSe.bat NOME-DO-SERVIDOR` (sem administrador). Sem isso o
   Chrome/Edge mostram "Sua conexão não é particular".
   Abra `https://NOME-DO-SERVIDOR:8443`; na primeira vez cria-se o administrador.
5. Em **Empresa** envie o certificado A1 (se não importou do desktop); em **Usuários** crie as contas.

Papéis: *consulta* (ver e baixar), *emissor* (emitir/duplicar/importar), *admin* (cancelar, empresa,
certificados, usuários, auditoria). Variáveis: `NFSE_SYNC_HORAS` (sincronização automática,
padrão 4), `NFSE_BACKUP_DESTINO` (pasta extra de backup, ex. no Google Drive),
`NFSE_NACIONAL_DADOS` (pasta de dados). Remover: `NFSE_Servidor.exe remover-servico`.
Senha de administrador esquecida: `NFSE_Servidor.exe criar-admin LOGIN` (no servidor, como admin).

**Atualizar o servidor:** pare o serviço (opção 4 do `.bat`), troque o `.exe` e instale de novo (opção
3). Quem instalou até a 0.9.10 precisa refazer a opção 3 uma vez: a tarefa antiga era encerrada pelo
Windows depois de 72 horas.

**Autoridade certificadora:** o servidor cria a própria (`https\ca.crt`), e cada PC passa a confiar
nela. Desde a 0.9.11 ela só vale para o nome do servidor e endereços de rede interna, e a chave fica
cifrada com DPAPI. A criada por versões anteriores continua em uso, sem esse limite; para trocá-la,
pare o serviço, apague a pasta `C:\ProgramData\NFSE_Nacional\https`, inicie de novo e refaça o passo
4 em todos os PCs (remova a antiga em `certmgr.msc`, "Autoridades de Certificação Raiz Confiáveis").

## Código de conduta

Veja [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

## Visibilidade para agentes de IA

`web/public/llms.txt` descreve o programa para assistentes de IA (padrão llmstxt.org). O portão deixa passar só `/llms.txt`, `/robots.txt`, `/sitemap.xml` e `/sobre/`; `robots.txt` libera os rastreadores de IA conhecidos para essas páginas.
