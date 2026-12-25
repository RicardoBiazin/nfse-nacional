"""Fluxos do Emissor contra uma API simulada (sem rede)."""
import datetime as dt
import json
import re
from decimal import Decimal

import pytest
import requests
from lxml import etree

from nfse_nacional import compactacao
from nfse_nacional.banco import Banco, Empresa, Tomador
from nfse_nacional.config import NS_NFSE
from nfse_nacional.servico import DadosNota, Emissor, ErroValidacao

from .conftest import CNPJ

CHAVE = "4115200" + "1" * 43
N = {"n": NS_NFSE}


def resposta(status=200, corpo=None, conteudo: bytes | None = None):
    r = requests.Response()
    r.status_code = status
    if conteudo is not None:
        r._content = conteudo
    else:
        r._content = json.dumps(corpo or {}).encode()
        r.headers["Content-Type"] = "application/json"
    return r


def nfse_de(dps_xml: bytes, chave=CHAVE, numero="15", emitente=CNPJ) -> bytes:
    dps = etree.fromstring(dps_xml)
    nfse = etree.Element(f"{{{NS_NFSE}}}NFSe", nsmap={None: NS_NFSE}, versao="1.01")
    inf = etree.SubElement(nfse, f"{{{NS_NFSE}}}infNFSe", Id=f"NFS{chave}")
    for nome, valor in (("xLocEmi", "Maringá"), ("nNFSe", numero), ("cStat", "100"),
                        ("dhProc", "2026-10-01T10:00:00-03:00")):
        etree.SubElement(inf, f"{{{NS_NFSE}}}{nome}").text = valor
    emit = etree.SubElement(inf, f"{{{NS_NFSE}}}emit")
    etree.SubElement(emit, f"{{{NS_NFSE}}}CNPJ").text = emitente
    etree.SubElement(emit, f"{{{NS_NFSE}}}xNome").text = "EMPRESA TESTE LTDA"
    val = etree.SubElement(inf, f"{{{NS_NFSE}}}valores")
    etree.SubElement(val, f"{{{NS_NFSE}}}vISSQN").text = "30.00"
    etree.SubElement(val, f"{{{NS_NFSE}}}vLiq").text = "1500.00"
    inf.append(dps)
    return etree.tostring(nfse)


def evento_cancelamento(chave=CHAVE) -> bytes:
    return f"""<evento xmlns="{NS_NFSE}" versao="1.01"><infEvento Id="EVT{chave}101101001">
<dhProc>2026-10-01T11:00:00-03:00</dhProc><pedRegEvento versao="1.01"><infPedReg Id="PRE{chave}101101">
<chNFSe>{chave}</chNFSe><e101101><xDesc>Cancelamento de NFS-e</xDesc><cMotivo>1</cMotivo>
<xMotivo>Erro na emissão da nota fiscal</xMotivo></e101101></infPedReg></pedRegEvento></infEvento></evento>""".encode()


class SessaoFalsa:
    """Responde por (método, regex do caminho); grava as chamadas."""

    def __init__(self):
        self.rotas = []
        self.chamadas = []

    def rota(self, metodo, padrao, funcao):
        self.rotas.append((metodo, re.compile(padrao), funcao))

    def _req(self, metodo, url, **kw):
        self.chamadas.append((metodo, url, kw))
        if "/dps/" in url and not re.search(r"/dps/\d{8}[0-9A-Z]{14}\d{20}$", url):      # como a Sefin real
            return resposta(400, {"erro": {"codigo": "E2400", "descricao": "Identificador mal formado. "
                                           "O ID da DPS deve conter 42 números."}})
        for m, p, f in self.rotas:
            if m == metodo and p.search(url):
                return f(url, kw)
        return resposta(404, {"erros": [{"codigo": "404", "descricao": "rota não simulada"}]})

    def post(self, url, **kw): return self._req("POST", url, **kw)
    def get(self, url, **kw): return self._req("GET", url, **kw)
    def head(self, url, **kw): return self._req("HEAD", url, **kw)


@pytest.fixture
def banco(tmp_path):
    b = Banco(tmp_path / "t.db")
    yield b
    b.fechar()


@pytest.fixture
def empresa(banco):
    return banco.salvar_empresa(Empresa(
        cnpj=CNPJ, razao="EMPRESA TESTE LTDA", im="12345", c_mun="4115200",
        op_simp_nac="3", reg_ap_trib_sn="1", c_trib_nac="010701", c_nbs="115013000",
        p_tot_sn="6.00"))


def dados(**kw):
    base = dict(descricao="Suporte técnico", v_serv=Decimal("1500.00"),
                tomador=Tomador(documento="12345678909", nome="Fulano de Tal"),
                d_compet=dt.date(2026, 9, 30))
    base.update(kw)
    return DadosNota(**base)


def _emissao_ok(url, kw):
    dps = compactacao.de_gzip_b64(kw["json"]["dpsXmlGZipB64"])
    return resposta(201, {"chaveAcesso": CHAVE, "idDps": "x",
                          "nfseXmlGZipB64": compactacao.para_gzip_b64(nfse_de(dps)),
                          "alertas": [{"codigo": "A1", "descricao": "aviso"}]})


def test_emissao_autorizada(banco, empresa, certificado):
    s = SessaoFalsa()
    s.rota("POST", r"/nfse$", _emissao_ok)
    r = Emissor(banco, empresa, certificado, sessao=s).emitir(dados())
    assert (r.situacao, r.chave, r.numero) == ("autorizada", CHAVE, "15")
    nota = banco.nota(r.nota_id)
    assert nota["n_dps"] == 1 and nota["v_issqn"] == "30.00" and b"<DPS" in nota["dps_xml"]
    assert "A1" in nota["mensagem"]
    assert banco.tomador("12345678909").nome == "Fulano de Tal"
    # a URL é a da Produção Restrita
    assert s.chamadas[0][1].startswith("https://sefin.producaorestrita.nfse.gov.br/SefinNacional/nfse")


def test_numeracao_sequencial_e_erro_de_validacao_nao_queima_numero(banco, empresa, certificado):
    s = SessaoFalsa()
    s.rota("POST", r"/nfse$", _emissao_ok)
    em = Emissor(banco, empresa, certificado, sessao=s)
    em.emitir(dados())
    with pytest.raises(ErroValidacao):
        em.emitir(dados(v_serv=Decimal("0")))
    s.rotas.clear()
    s.rota("POST", r"/nfse$", lambda u, k: resposta(201, {
        "chaveAcesso": "4115200" + "2" * 43,
        "nfseXmlGZipB64": compactacao.para_gzip_b64(
            nfse_de(compactacao.de_gzip_b64(k["json"]["dpsXmlGZipB64"]),
                    chave="4115200" + "2" * 43, numero="16"))}))
    r = em.emitir(dados())
    assert banco.nota(r.nota_id)["n_dps"] == 2


def test_rejeicao(banco, empresa, certificado):
    s = SessaoFalsa()
    s.rota("POST", r"/nfse$", lambda u, k: resposta(400, {"erros": [
        {"codigo": "E0312", "descricao": "Código de tributação nacional inexistente"}]}))
    r = Emissor(banco, empresa, certificado, sessao=s).emitir(dados())
    assert r.situacao == "rejeitada" and "E0312" in r.mensagem


def test_timeout_recupera_pela_dps(banco, empresa, certificado):
    s = SessaoFalsa()
    enviado = {}

    def timeout(u, k):
        enviado["dps"] = compactacao.de_gzip_b64(k["json"]["dpsXmlGZipB64"])
        raise requests.ReadTimeout("demorou")
    s.rota("POST", r"/nfse$", timeout)
    s.rota("GET", r"/dps/\d{42}$", lambda u, k: resposta(200, {"chaveAcesso": CHAVE}))
    s.rota("GET", rf"/nfse/{CHAVE}$", lambda u, k: resposta(200, {
        "nfseXmlGZipB64": compactacao.para_gzip_b64(nfse_de(enviado["dps"]))}))
    r = Emissor(banco, empresa, certificado, sessao=s).emitir(dados())
    assert r.situacao == "autorizada" and r.chave == CHAVE
    assert [c[0] for c in s.chamadas] == ["POST", "GET", "GET"]


def test_indefinida_e_reconsulta_reenvia_a_mesma_dps(banco, empresa, certificado):
    s = SessaoFalsa()
    s.rota("POST", r"/nfse$", lambda u, k: (_ for _ in ()).throw(requests.ConnectionError("caiu")))
    s.rota("GET", r"/dps/", lambda u, k: (_ for _ in ()).throw(requests.ConnectionError("caiu")))
    em = Emissor(banco, empresa, certificado, sessao=s)
    r = em.emitir(dados())
    assert r.situacao == "indefinida"
    dps_original = banco.nota(r.nota_id)["dps_xml"]

    s.rotas.clear()
    s.rota("GET", r"/dps/", lambda u, k: resposta(404, {}))
    reenvios = []

    def ok(u, k):
        reenvios.append(compactacao.de_gzip_b64(k["json"]["dpsXmlGZipB64"]))
        return _emissao_ok(u, k)
    s.rota("POST", r"/nfse$", ok)
    r2 = em.reconsultar(r.nota_id)
    assert r2.situacao == "autorizada"
    assert reenvios == [dps_original]          # mesma DPS, mesmo número


def test_cancelamento(banco, empresa, certificado):
    s = SessaoFalsa()
    s.rota("POST", r"/nfse$", _emissao_ok)
    recebido = {}

    def evento(u, k):
        recebido["xml"] = compactacao.de_gzip_b64(k["json"]["pedidoRegistroEventoXmlGZipB64"])
        return resposta(201, {"eventoXmlGZipB64": compactacao.para_gzip_b64(evento_cancelamento())})
    s.rota("POST", rf"/nfse/{CHAVE}/eventos$", evento)
    em = Emissor(banco, empresa, certificado, sessao=s)
    r = em.emitir(dados())
    em.cancelar(r.nota_id, "1", "Erro na emissão da nota fiscal")
    assert banco.nota(r.nota_id)["situacao"] == "cancelada"
    assert banco.eventos(CHAVE)[0]["tipo"] == "101101"
    assert b"<CNPJAutor>" + CNPJ.encode() in recebido["xml"]


def test_sincronizacao_adn(banco, empresa, certificado):
    from nfse_nacional.dps import gerar_xml, para_bytes
    em = Emissor(banco, empresa, certificado, sessao=SessaoFalsa())
    dps = para_bytes(gerar_xml(em.montar_dps(dados(), 99)))
    dps_rec = para_bytes(gerar_xml(em.montar_dps(dados(), 100))).replace(
        CNPJ.encode(), b"99888777000166")
    chave_rec = "4115200" + "9" * 43
    lotes = {
        # chave = NSU pedido, que é exclusivo: 0 traz a partir do 1
        0: [{"NSU": 1, "ChaveAcesso": CHAVE, "TipoDocumento": "NFSE",
             "ArquivoXml": compactacao.para_gzip_b64(nfse_de(dps))},
            {"NSU": 2, "ChaveAcesso": chave_rec, "TipoDocumento": "NFSE",
             "ArquivoXml": compactacao.para_gzip_b64(
                 nfse_de(dps_rec, chave=chave_rec, numero="7", emitente="99888777000166"))}],
        2: [{"NSU": 3, "ChaveAcesso": CHAVE, "TipoDocumento": "EVENTO",
             "ArquivoXml": compactacao.para_gzip_b64(evento_cancelamento())}],
    }

    def dfe(u, k):
        nsu = int(re.search(r"/DFe/(\d+)", u).group(1))
        assert k["params"]["cnpjConsulta"] == CNPJ
        if nsu in lotes:
            return resposta(200, {"StatusProcessamento": "DOCUMENTOS_LOCALIZADOS",
                                  "LoteDFe": lotes[nsu], "MaiorNSU": 3})
        return resposta(404, {"StatusProcessamento": "NENHUM_DOCUMENTO_LOCALIZADO"})
    em._sessao.rota("GET", r"/contribuintes/DFe/", dfe)

    assert em.sincronizar() == 3
    assert banco.ultimo_nsu(empresa.id, empresa.ambiente) == 3
    emitida = banco.nota_por_chave(CHAVE)
    recebida = banco.nota_por_chave(chave_rec)
    assert (emitida["origem"], emitida["situacao"]) == ("emitida", "cancelada")
    assert (recebida["origem"], recebida["situacao"]) == ("recebida", "autorizada")
    # Segunda rodada não baixa nada de novo.
    assert em.sincronizar() == 0


def test_sincronizacao_recupera_nsu_que_o_adn_nao_entregou(banco, empresa, certificado):
    """Um documento que o ADN entrega com atraso entra na sincronização seguinte."""
    from nfse_nacional.dps import gerar_xml, para_bytes
    em = Emissor(banco, empresa, certificado, sessao=SessaoFalsa())
    item = {}
    for nsu, n in ((1, "1"), (2, "2"), (3, "3")):
        chave = CHAVE[:-14] + n.rjust(14, "0")
        dps = para_bytes(gerar_xml(em.montar_dps(dados(), 200 + nsu)))
        item[nsu] = {"NSU": nsu, "ChaveAcesso": chave, "TipoDocumento": "NFSE",
                     "ArquivoXml": compactacao.para_gzip_b64(nfse_de(dps, chave=chave, numero=n))}
    entregues = [item[1], item[3]]                 # 1ª passada: o 2 não vem

    def dfe(u, k):
        nsu = int(re.search(r"/DFe/(\d+)", u).group(1))
        docs = [d for d in entregues if d["NSU"] > nsu]
        if not docs:
            return resposta(404, {"StatusProcessamento": "NENHUM_DOCUMENTO_LOCALIZADO"})
        return resposta(200, {"StatusProcessamento": "DOCUMENTOS_LOCALIZADOS",
                              "LoteDFe": docs, "MaiorNSU": 3})
    em._sessao.rota("GET", r"/contribuintes/DFe/", dfe)

    assert em.sincronizar() == 2
    assert banco.ultimo_nsu(empresa.id, empresa.ambiente) == 3
    entregues[:] = [item[1], item[2], item[3]]     # agora o ADN tem o 2
    assert em.sincronizar() == 1
    assert banco.nota_por_chave(item[2]["ChaveAcesso"])["numero"] == "2"
    assert em.sincronizar() == 0


# Até a 0.10.1 o app pedia "a partir do seguinte" e o NSU do ADN é exclusivo: pulava um documento.

def _adn_com(em, quantos):
    """ADN simulado como o real: lotes de 50 com os documentos DEPOIS do NSU pedido."""
    from nfse_nacional.dps import gerar_xml, para_bytes
    docs = []
    for n in range(1, quantos + 1):
        chave = CHAVE[:-14] + str(n).rjust(14, "0")
        dps = para_bytes(gerar_xml(em.montar_dps(dados(), 200 + n)))
        docs.append({"NSU": n, "ChaveAcesso": chave, "TipoDocumento": "NFSE",
                     "ArquivoXml": compactacao.para_gzip_b64(nfse_de(dps, chave=chave, numero=str(n)))})
    pedidos = []

    def dfe(u, k):
        pedidos.append(int(re.search(r"/DFe/(\d+)", u).group(1)))
        lote = [d for d in docs if d["NSU"] > pedidos[-1]][:50]
        if not lote:
            return resposta(404, {"StatusProcessamento": "NENHUM_DOCUMENTO_LOCALIZADO"})
        return resposta(200, {"StatusProcessamento": "DOCUMENTOS_LOCALIZADOS", "LoteDFe": lote})
    em._sessao.rota("GET", r"/contribuintes/DFe/", dfe)
    return pedidos


def _numeros(banco, empresa):
    return sorted(int(n["numero"]) for n in banco.notas(empresa.id, empresa.ambiente))


def test_sincronizacao_nao_pula_o_primeiro_nem_a_virada_do_lote(banco, empresa, certificado):
    em = Emissor(banco, empresa, certificado, sessao=SessaoFalsa())
    pedidos = _adn_com(em, 103)
    assert em.sincronizar() == 103
    assert _numeros(banco, empresa) == list(range(1, 104))
    assert pedidos == [0, 50, 100, 103]
    pedidos.clear()
    assert em.sincronizar() == 0                    # a rotina só relê os últimos 50
    assert pedidos == [53, 103]


def test_banco_de_versao_anterior_recupera_o_que_foi_pulado(tmp_path, certificado):
    """Banco da 0.10.1: sem a coluna, com o NSU adiantado e os documentos 1 e 52 perdidos."""
    import sqlite3
    from nfse_nacional.banco import Banco, Empresa
    arq = tmp_path / "antigo.db"
    b = Banco(arq)
    empresa = b.salvar_empresa(Empresa(cnpj=CNPJ, razao="EMPRESA EXEMPLO LTDA", c_mun="4205407"))
    em = Emissor(b, empresa, certificado, sessao=SessaoFalsa())
    _adn_com(em, 120)
    em.sincronizar()
    b.con.execute("DELETE FROM notas WHERE numero IN ('1', '52')")
    b.fechar()
    c = sqlite3.connect(arq); c.execute("ALTER TABLE controle_nsu DROP COLUMN nsu_conferido"); c.commit(); c.close()

    b = Banco(arq)
    assert (b.ultimo_nsu(empresa.id, empresa.ambiente), b.nsu_conferido(empresa.id, empresa.ambiente)) == (120, 0)
    em = Emissor(b, empresa, certificado, sessao=SessaoFalsa())
    pedidos = _adn_com(em, 120)
    # Interrompida no primeiro lote, a releitura continua de onde parou.
    assert em.sincronizar(max_lotes=1) == 1 and b.nsu_conferido(empresa.id, empresa.ambiente) == 50
    assert em.sincronizar() == 1
    assert _numeros(b, empresa) == list(range(1, 121))
    assert pedidos == [0, 50, 100, 120]
    pedidos.clear()
    assert em.sincronizar() == 0 and pedidos == [70, 120]     # depois volta ao normal
    b.fechar()


def test_reserva_de_numero_e_definir_proximo(banco, empresa):
    assert banco.reservar_numero(empresa.id, "producao", "1") == 1
    assert banco.reservar_numero(empresa.id, "producao", "1") == 2
    assert banco.reservar_numero(empresa.id, "producao_restrita", "1") == 1
    banco.definir_proximo_numero(empresa.id, "producao", "1", 500)
    assert banco.reservar_numero(empresa.id, "producao", "1") == 500


def test_me_epp_vai_com_piscofins_como_o_portal(banco, empresa, certificado):
    """Nota real do Emissor Web (ME/EPP): tribFed/piscofins CST 00 e tpRetPisCofins 0."""
    em = Emissor(banco, empresa, certificado, sessao=SessaoFalsa())
    raiz = etree.fromstring(em.preparar(em.montar_dps(dados(), 1)))
    pc = raiz.find(".//n:tribFed/n:piscofins", N)
    assert pc.findtext("n:CST", namespaces=N) == "00"
    assert pc.findtext("n:tpRetPisCofins", namespaces=N) == "0"


def test_tomadores_separados_por_empresa(banco, empresa, certificado):
    """Regressão (0.7.1): a busca de tomador listava os tomadores de todas as empresas."""
    from nfse_nacional.banco import Empresa
    outra = banco.salvar_empresa(Empresa(cnpj="99888777000166", razao="OUTRA"))
    banco.salvar_tomador(Tomador(documento="11111111000191", nome="CLIENTE DA PRIMEIRA"), empresa.id)
    banco.salvar_tomador(Tomador(documento="22222222000191", nome="CLIENTE DA OUTRA"), outra.id)
    banco.salvar_tomador(Tomador(documento="33333333000191", nome="CLIENTE DAS DUAS"), empresa.id)
    banco.ligar_tomador(outra.id, "33333333000191")
    nomes = lambda e: [t.nome for t in banco.tomadores(empresa_id=e.id)]   # noqa: E731
    assert nomes(empresa) == ["CLIENTE DA PRIMEIRA", "CLIENTE DAS DUAS"]
    assert nomes(outra) == ["CLIENTE DA OUTRA", "CLIENTE DAS DUAS"]
    assert len(banco.tomadores()) == 3                     # sem empresa: todos (uso interno)
    # emitir liga o tomador à empresa que emitiu
    s = SessaoFalsa(); s.rota("POST", r"/nfse$", _emissao_ok)
    Emissor(banco, empresa, certificado, sessao=s).emitir(dados())
    assert "Fulano de Tal" in nomes(empresa) and "Fulano de Tal" not in nomes(outra)


def test_ligacao_recuperada_das_notas_antigas(tmp_path):
    """Banco da 0.7.1 (sem empresa_tomadores): ao abrir, liga pelos tomadores das notas emitidas."""
    from nfse_nacional.banco import Banco, Empresa
    b = Banco(tmp_path / "antigo.db")
    e = b.salvar_empresa(Empresa(cnpj=CNPJ))
    b.salvar_tomador(Tomador(documento="11444777000161", nome="CLIENTE"))      # sem empresa
    b.inserir_nota(empresa_id=e.id, ambiente="producao", origem="emitida", situacao="autorizada",
                   tomador_doc="11444777000161", tomador_nome="CLIENTE")
    b.con.execute("DELETE FROM empresa_tomadores")
    b.fechar()
    b2 = Banco(tmp_path / "antigo.db")
    assert [t.nome for t in b2.tomadores(empresa_id=e.id)] == ["CLIENTE"]
    b2.fechar()


def test_sistema_nacional_instavel_vira_mensagem_amigavel(banco, empresa, certificado):
    from nfse_nacional.cliente_http import ErroApi, Mensagem
    from nfse_nacional.interface.comum import texto_erro
    from nfse_nacional.web.app import texto_erro as texto_web
    e999 = ErroApi(400, [Mensagem("E999", "Erro não catalogado", "0601")], "{}")
    e500 = ErroApi(500, [], '{"message": "An error has occurred."}')
    recusa = ErroApi(400, [Mensagem("E0312", "Código de tributação nacional inexistente")], "{}")
    assert e999.fora_do_ar and e500.fora_do_ar and not recusa.fora_do_ar
    for texto in (texto_erro(e999), texto_erro(e500), texto_web(e999)):
        assert "instável" in texto and "nada foi perdido" in texto
    assert "E999" in texto_erro(e999)                       # código técnico fica para citar
    assert "instável" not in texto_erro(recusa) and "E0312" in texto_erro(recusa)

    # E999 ao emitir não vira "rejeitada": a nota fica indefinida e o Reconsultar resolve.
    s = SessaoFalsa()
    s.rota("POST", r"/nfse$", lambda u, k: resposta(400, {"Erros": [
        {"Codigo": "E999", "Descricao": "Erro não catalogado", "Complemento": "0601"}]}))
    s.rota("GET", r"/dps/", lambda u, k: resposta(500, {}))
    r = Emissor(banco, empresa, certificado, sessao=s).emitir(dados())
    assert r.situacao == "indefinida" and "instável" in r.mensagem and "{" not in r.mensagem
