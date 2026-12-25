# NFSE_Nacional

App desktop (PySide6) + CLI para emitir e consultar NFS-e Padrão Nacional direto na Sefin
Nacional e no ADN. Python 3.13, venv em `.venv`.

## Comandos

- Testes: `.\.venv\Scripts\python -m pytest -q` (sem rede; a interface roda offscreen). O GitHub
  Actions roda os mesmos com `requirements-lock.txt`; mudou dependência, atualize esse arquivo
- Interface: `.\.venv\Scripts\python main.py`
- Executável: `.\.venv\Scripts\pyinstaller --noconfirm nfse_nacional.spec` e abrir
  `dist\NFSE_Nacional\NFSE_Nacional.exe` para conferir
- Arquivo único para distribuir (Google Drive/rede):
  `.\.venv\Scripts\pyinstaller --noconfirm --distpath dist_unico nfse_nacional_unico.spec`.
  A versão em pasta falha rodando do Google Drive ("Failed to load Python DLL"); gerar as duas a cada versão.

## Mapa

- `dps.py` monta o XML nos leiautes 1.01 e 1.02 (ordem do XSD de cada um); `assinatura.py` XMLDSig
  próprio; `validacao.py` XSD (escolhe pelo atributo `versao` do XML)
- `documento.py` CNPJ/CPF: `normalizar_doc()`, dígito e máscara. CNPJ pode ter letras: documento de
  pessoa nunca passa por `so_digitos()` nem é testado com `isdigit()`
- `cliente_sefin.py` / `cliente_adn.py` HTTP; `cliente_http.py` mTLS e erros
- `servico.py` orquestra (emissão idempotente, cancelamento, sincronização NSU)
- `banco.py` SQLite em `%LOCALAPPDATA%\NFSE_Nacional` (env `NFSE_NACIONAL_DADOS` sobrepõe)
- `regras.py` RNs do Anexo I checadas antes do envio
- `valores.py` lê e mostra valores e percentuais digitados ("1.500" = mil e quinhentos). Única
  porta de entrada: nada de `Decimal(texto)` em tela, web ou CLI
- `demo.py` empresa de teste fictícia (CNPJ 99888777000100, cert autoassinado); o Emissor barra rede para ela
- `interface/temas.py` temas claro/escuro/sunset/azul (paleta; web usa as mesmas cores em app.css)
- `consultas.py` CNPJ (BrasilAPI/CNPJ.ws) e CEP (ViaCEP/BrasilAPI); testes nunca vão à rede
  (conftest troca `consultas._get`)
- `email_nfse.py` envio por SMTP da empresa (tabelas `config_email` e `envios_email`; senha no
  cofre sob `smtp:<empresa_id>`)
- `schemas/` XSDs oficiais v1.01 e v1.02 (não editar à mão; as âncoras `^$` são tratadas no carregamento)

## Versão web (`web/`)

- `cd web; npm test; npm run build; netlify deploy --build --prod` (site Netlify `nfse-nacional`,
  domínio nfse.biazin.com.br). `src/danfse.js` é porte de `danfse.py`: mudou um, mude o outro.
- Portão anti-robô copiado do EditPDFree (`src/portao/`, `netlify/edge-functions/portao.ts`).

## Regras do projeto

- Repositório PÚBLICO (AGPL-3.0). Testes e exemplos só com dados fictícios; nada de CNPJ, valor
  ou nome real de cliente (o histórico foi reescrito em 21/10/2026 para tirar isso).
- Versão em `nfse_nacional/__init__.py` (`VERSAO`): incrementar a cada alteração publicada.
- Nunca versionar `.pfx/.p12/.pem`, `.db`, nem `docs_ref/` (material baixado do gov.br).
- Não trocar `_c14n()` de `assinatura.py` por `tostring(el, method="c14n")` direto: o lxml gera
  `xmlns=""` espúrio em subelemento e a Sefin recusa a assinatura. O teste com `xmlsec` pega isso.
- Nota é única por empresa + ambiente (`id_dps` e `chave`): o Id da DPS não traz o ambiente e a
  mesma NFS-e pode ser de duas empresas do banco. Toda busca por chave passa `empresa_id` e `ambiente`.
- Cada leiaute tem o seu endereço na Sefin (`Ambiente.url_sefin`). O da nota gravada sai do XML dela
  (`Emissor._versao`), nunca do cadastro da empresa: consultar no outro diria que a DPS não existe.
- O XML do 1.01 não pode mudar por causa do 1.02: empresa e tomador com CNPJ numérico seguem no 1.01.
- O NSU pedido ao ADN é exclusivo: `distribuicao(n)` traz o que vem depois de `n`, e o ADN simulado dos
  testes faz igual (`> nsu`). `controle_nsu.nsu_conferido` só avança em leitura seguida, desde o 0.
- `autorizada` só com a NFS-e em mãos e vinda da mesma DPS; na dúvida é `indefinida`.
- Na web, rota que fala com a rede é `def` (thread), nunca `async def`; POST que emite toma a ficha.
- Padrão de ambiente é Produção Restrita; produção exige confirmação explícita na interface.
