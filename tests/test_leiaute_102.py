"""Leiaute 1.02 (NT 009) e CNPJ com letras: XML, regras, endereços, eventos, leitura e DANFSe.

12ABC34501DE35 é o exemplo público da Receita; os outros CNPJ com letras são inventados.
"""
import datetime as dt
import json
import re
import sqlite3
from decimal import Decimal
from pathlib import Path

import pytest
import requests
from lxml import etree

from nfse_nacional import assinatura, cofre, compactacao, consultas, eventos, leitor, regras, validacao
from nfse_nacional.banco import Banco, Empresa, Tomador
from nfse_nacional.certificado import Certificado
from nfse_nacional.config import NS_NFSE, PRODUCAO, PRODUCAO_RESTRITA
from nfse_nacional.danfse import gerar_pdf
from nfse_nacional.documento import (cnpj_valido, exigir_doc, formatar_doc, normalizar_doc, tem_letras)
from nfse_nacional.dps import (DPS, IBSCBS, Endereco, Pessoa, Prestador, Servico, TributosFederais,
                               Valores, gerar_xml, montar_id_dps, para_bytes, versao_necessaria)
from nfse_nacional.servico import Emissor, ErroValidacao, perdas_ao_duplicar, dados_de_xml

from .conftest import CNPJ, SENHA, _pfx
from .test_servico import CHAVE, N, SessaoFalsa, banco, dados, nfse_de, resposta  # noqa: F401

ALFA, ALFA2, ALFA3 = "12ABC34501DE35", "AB12CD34000184", "XYZW9876000138"
CHAVE_ALFA = "42054072212ABC34501DE3500000000000432612000017K9P8"
V101, V102 = PRODUCAO_RESTRITA.sefin, PRODUCAO_RESTRITA.sefin_102
EXEMPLO = (Path(__file__).parent.parent / "web/test/exemplos/exemplo_nfse_102.xml").read_bytes()


# ------------------------------------------------------------------ CNPJ

@pytest.mark.parametrize("digitado,limpo", [
    ("12.ABC.345/01DE-35", ALFA), (" 12.abc.345/01de-35 ", ALFA), ("CNPJ: 12.ABC.345/01DE-35", ALFA),
    ("11.222.333/0001-81", "11222333000181"), ("CNPJ 11.222.333/0001-81", "11222333000181"),
    ("CPF 123.456.789-09", "12345678909"), ("123.456.789-09", "12345678909"), ("", ""), (None, "")])
def test_normaliza_documento(digitado, limpo):
    assert normalizar_doc(digitado) == limpo


def test_digito_verificador_com_letras():
    assert all(cnpj_valido(c) for c in (ALFA, "12.ABC.345/01DE-35", ALFA2, ALFA3, CNPJ))
    assert not any(cnpj_valido(c) for c in ("12ABC34501DE36", "12ABD34501DE35", "11222333000182", "AAAA", ""))
    assert formatar_doc(ALFA) == "12.ABC.345/01DE-35"
    assert tem_letras(ALFA) and not tem_letras(CNPJ) and not tem_letras("12345678909")


def test_documento_digitado_errado_e_recusado():
    assert exigir_doc("12.abc.345/01de-35", "do tomador") == ALFA
    with pytest.raises(ValueError, match="O e 0"):            # letra O no lugar do zero
        exigir_doc("12.ABC.345/O1DE-35", "do tomador")
    with pytest.raises(ValueError, match="CPF/CNPJ do tomador inválido"):
        exigir_doc("12ABC345", "do tomador")


def test_certificado_com_cnpj_de_letras():
    c = Certificado.de_bytes(_pfx(ALFA), SENHA)
    assert c.documento == ("CNPJ", ALFA) and c.cnpj == ALFA
    assert cofre._raiz(ALFA) == "12ABC345"


# ------------------------------------------------------------------ XML

def _dps(op="1", prestador=ALFA, **kw) -> DPS:
    base = dict(
        c_loc_emi="4205407", serie="1", n_dps=43, d_compet=dt.date(2026, 12, 1), versao="1.02",
        prestador=Prestador(documento=prestador, op_simp_nac=op, reg_ap_trib_sn="1" if op == "3" else "", im="12345"),
        tomador=Pessoa(documento="ab.12c.d34/0001-84", nome="CLIENTE", email="cliente@exemplo.com",
                       endereco=Endereco(c_mun="4205407", cep="88000-000", logradouro="Rua A", numero="10",
                                         bairro="Centro")),
        servico=Servico("010601", "Consultoria", c_trib_mun="" if op == "2" else "123", c_nbs="115011000",
                        c_int_contrib="A1", x_ped="P1", info_complementar="Contrato 1"),
        valores=Valores(v_serv=Decimal("2000"), v_desc_incond=Decimal("100"), v_desc_cond=Decimal("5")),
        ibscbs=IBSCBS(c_ind_op="100301", cst="000", c_class_trib="000001"))
    return DPS(**{**base, **kw})


def _filhos(el):
    return [etree.QName(f).localname for f in el]


@pytest.mark.parametrize("op", ["1", "2", "3"])
@pytest.mark.parametrize("ibs", [True, False])
def test_dps_102_valida_no_xsd_oficial(op, ibs):
    fed = TributosFederais(cst_pis_cofins="01", v_bc_pis_cofins=Decimal("1900"), p_aliq_pis=Decimal("0.65"),
                           p_aliq_cofins=Decimal("3"), v_pis=Decimal("12.35"), v_cofins=Decimal("57"),
                           tp_ret_pis_cofins="1", v_ret_irrf=Decimal("28.5"))
    d = _dps(op, intermediario=Pessoa(documento=ALFA3, nome="INTERMEDIARIO"),
             valores=Valores(v_serv=Decimal("2000"), tp_ret_issqn="2", p_aliq=Decimal("2"), trib_fed=fed),
             ch_substituida=CHAVE_ALFA, c_motivo_subst="99", x_motivo_subst="Correção da nota anterior")
    if not ibs:
        d.ibscbs = None
    validacao.validar_dps(gerar_xml(d))


def test_dps_102_estrutura():
    raiz = gerar_xml(_dps())
    inf = raiz.find("n:infDPS", N)
    assert raiz.get("versao") == "1.02"
    assert inf.get("Id") == "DPS4205407212ABC34501DE3500001000000000000043" == montar_id_dps("4205407", ALFA, 1, 43)
    nomes = _filhos(inf)
    assert nomes[nomes.index("tpEmit"):] == ["tpEmit", "finNFSe", "cLocEmi", "prest", "toma", "indDest", "serv",
                                             "valores", "IBSCBS"]
    assert _filhos(inf.find("n:serv/n:cServ", N)) == ["cTribNac", "cTribMun", "cNBS", "cIntContrib", "xDescServ"]
    assert (inf.findtext("n:finNFSe", namespaces=N), inf.findtext("n:indDest", namespaces=N)) == ("0", "0")
    assert inf.findtext("n:toma/n:CNPJ", namespaces=N) == ALFA2
    assert _filhos(inf.find("n:IBSCBS", N)) == ["indFinal", "cIndOp", "valores"]
    assert _filhos(inf.find("n:IBSCBS/n:valores/n:trib", N)) == ["CST", "cClassTrib"]


def test_cst_sem_tributacao_vai_sem_indicador_da_operacao():
    raiz = gerar_xml(_dps(ibscbs=IBSCBS(c_ind_op="100301", cst="410", c_class_trib="410001")))
    validacao.validar_dps(raiz)
    assert raiz.find(".//n:cIndOp", N) is None
    # no 1.01 nada muda: o campo é obrigatório lá
    raiz = gerar_xml(_dps(versao="1.01", prestador=CNPJ, tomador=None,
                          ibscbs=IBSCBS(c_ind_op="100301", cst="410", c_class_trib="410001")))
    validacao.validar_dps(raiz)
    assert raiz.findtext(".//n:cIndOp", namespaces=N) == "100301"


def test_xsd_101_recusa_letras_e_versao_desconhecida_e_recusada():
    with pytest.raises(validacao.ErroSchema, match="CNPJ|Id"):
        validacao.validar_dps(gerar_xml(_dps(versao="1.01")))
    raiz = gerar_xml(_dps())
    raiz.set("versao", "1.03")
    with pytest.raises(validacao.ErroSchema, match="1.03 não suportado"):
        validacao.validar_dps(raiz)


def test_versao_necessaria():
    assert versao_necessaria(CNPJ, "11.444.777/0001-61", "12345678909", "", None) == "1.01"
    assert versao_necessaria(CNPJ, "ab.12c.d34/0001-84") == "1.02"
    assert versao_necessaria(ALFA, "") == "1.02"


def test_assinatura_do_102(certificado):
    raiz = gerar_xml(_dps())
    assinatura.assinar(raiz, "infDPS", certificado)
    validacao.validar_dps(raiz)
    assinatura.verificar(etree.fromstring(para_bytes(raiz)))


def test_cancelamento_no_102(certificado):
    raiz = eventos.pedido_cancelamento(CHAVE_ALFA, ALFA, "1", "Erro na emissão do valor", versao="1.02")
    assinatura.assinar(raiz, "infPedReg", certificado)
    validacao.validar_ped_reg_evento(raiz)
    assert raiz.get("versao") == "1.02" and raiz.findtext(".//n:CNPJAutor", namespaces=N) == ALFA
    assert raiz.find("n:infPedReg", N).get("Id") == f"PRE{CHAVE_ALFA}101101"
    for errada in (CHAVE_ALFA[:-1], CHAVE_ALFA.lower(), "A" * 50):
        with pytest.raises(ValueError, match="50 posições"):
            eventos.pedido_cancelamento(errada, ALFA, "1", "Erro na emissão do valor", versao="1.02")


def test_exemplo_102_dos_testes_do_site_e_valido(certificado):
    raiz = etree.fromstring(EXEMPLO, etree.XMLParser(remove_blank_text=True))
    assinatura.assinar(raiz, "infNFSe", certificado)
    validacao.validar_nfse(raiz)


# ------------------------------------------------------------------ regras

def _erros(**kw):
    return " | ".join(regras.validar_negocio(_dps(**kw)))


def test_regras_do_102():
    assert _erros() == "" and _erros(op="3") == ""
    assert "E0855" in _erros(ibscbs=None)
    assert _erros(ibscbs=None, d_compet=dt.date(2026, 9, 30)) == ""        # antes de 01/10/2026
    assert _erros(op="3", ibscbs=None) == ""                               # Simples: só em 2027
    assert "E0322" in _erros(servico=Servico("010601", "x"))
    assert "E0959" in _erros(ibscbs=IBSCBS("100301", "000", "200001"))
    assert "E0860" in _erros(ibscbs=IBSCBS("", "000", "000001"))
    assert _erros(ibscbs=IBSCBS("", "410", "410001")) == ""
    assert "E0910" in _erros(ibscbs=IBSCBS("100301", "000", "000001", ind_dest="1"))
    assert "E0313" in _erros(op="2", servico=Servico("010601", "x", c_trib_mun="1", c_nbs="115011000"))
    assert "E0233" in _erros(tomador=Pessoa(documento=ALFA2))


def test_simples_fica_obrigado_ao_ibscbs_em_2027(monkeypatch):
    class Data(dt.date):
        @classmethod
        def today(cls):
            return cls(2027, 1, 5)
    monkeypatch.setattr(regras.dt, "date", Data)
    assert "01/01/2027" in _erros(op="3", ibscbs=None, d_compet=dt.date(2027, 1, 2))


def test_regras_que_dependem_da_versao():
    fed = Valores(v_serv=Decimal("10"), trib_fed=TributosFederais(cst_pis_cofins="01"))
    assert "E0675" not in _erros(prestador="12345678909", valores=fed)
    assert "E0675" in _erros(prestador="12345678909", valores=fed, versao="1.01", tomador=None)
    assert "só existe no leiaute 1.02" in _erros(prestador=CNPJ, versao="1.01")
    assert "não confere" in _erros(tomador=Pessoa(documento="AB12CD34000185", nome="X"))
    # o 1.01 segue sem as exigências novas
    assert _erros(prestador=CNPJ, versao="1.01", tomador=None, ibscbs=None) == ""


# ------------------------------------------------------------------ emissão: leiaute e endereço

@pytest.fixture(scope="module")
def cert_alfa():
    return Certificado.de_bytes(_pfx(ALFA), SENHA)


def _empresa(b, cnpj=CNPJ, **kw):
    return b.salvar_empresa(Empresa(**{**dict(
        cnpj=cnpj, razao="EMPRESA TESTE LTDA", c_mun="4205407", op_simp_nac="3", reg_ap_trib_sn="1",
        c_trib_nac="010601", c_nbs="115011000", p_tot_sn="6.00"), **kw}))


class Sefin(SessaoFalsa):
    """Sefin de mentira que, como a de verdade, só conhece em cada endereço as notas dele."""

    def __init__(self, amb=PRODUCAO_RESTRITA):
        super().__init__()
        self.guardadas = {}          # (base, id da DPS) -> (chave, xml)
        self.eventos = []
        for base, versao in ((amb.sefin, "1.01"), (amb.sefin_102, "1.02")):
            b = "^" + re.escape(base)
            self.rota("POST", b + "/nfse$", lambda u, k, base=base, v=versao: self._emitir(base, v, k))
            self.rota("GET", b + "/dps/", lambda u, k, base=base: self._dps(base, u))
            self.rota("GET", b + "/nfse/[^/]+$", lambda u, k, base=base: self._nfse(base, u))
            self.rota("POST", b + "/nfse/[^/]+/eventos$", lambda u, k, base=base, v=versao: self._evento(base, v, u, k))

    def _emitir(self, base, versao, kw):
        xml = compactacao.de_gzip_b64(kw["json"]["dpsXmlGZipB64"])
        raiz = etree.fromstring(xml)
        validacao.validar_dps(raiz)
        assinatura.verificar(raiz)
        if raiz.get("versao") != versao:
            return resposta(400, {"erros": [{"codigo": "E1235", "descricao": "versão errada para o endereço"}]})
        inf = raiz.find("n:infDPS", N)
        doc = inf.findtext("n:prest/n:CNPJ", namespaces=N)
        n = len(self.guardadas) + 1
        chave = f"420540722{doc}{n:013d}261200001{n:04d}0"
        nfse = etree.fromstring(nfse_de(xml, chave=chave, numero=str(n), emitente=doc))
        nfse.set("versao", versao)
        nfse = etree.tostring(nfse)
        self.guardadas[base, inf.get("Id").removeprefix("DPS")] = (chave, nfse)
        return resposta(201, {"chaveAcesso": chave, "nfseXmlGZipB64": compactacao.para_gzip_b64(nfse)})

    def _dps(self, base, url):
        achada = self.guardadas.get((base, url.rsplit("/", 1)[1]))
        return resposta(200, {"chaveAcesso": achada[0]}) if achada else resposta(404, {})

    def _nfse(self, base, url):
        for (b, _id), (chave, xml) in self.guardadas.items():
            if b == base and chave == url.rsplit("/", 1)[1]:
                return resposta(200, {"nfseXmlGZipB64": compactacao.para_gzip_b64(xml)})
        return resposta(404, {"erros": [{"codigo": "E2202", "descricao": "NFS-e não encontrada"}]})

    def _evento(self, base, versao, url, kw):
        chave = url.split("/")[-2]
        raiz = etree.fromstring(compactacao.de_gzip_b64(kw["json"]["pedidoRegistroEventoXmlGZipB64"]))
        validacao.validar_ped_reg_evento(raiz)
        if raiz.get("versao") != versao or not any(c == chave for (b, _), (c, _x) in self.guardadas.items() if b == base):
            return resposta(400, {"erros": [{"codigo": "E1831", "descricao": "NFS-e não encontrada neste endereço"}]})
        self.eventos.append((base, versao))
        ev = f"""<evento xmlns="{NS_NFSE}" versao="{versao}"><infEvento Id="EVT{chave}101101001">
<dhProc>2026-12-02T11:00:00-03:00</dhProc><pedRegEvento versao="{versao}"><infPedReg Id="PRE{chave}101101">
<chNFSe>{chave}</chNFSe><e101101><xDesc>Cancelamento de NFS-e</xDesc></e101101></infPedReg></pedRegEvento></infEvento></evento>"""
        return resposta(201, {"eventoXmlGZipB64": compactacao.para_gzip_b64(ev.encode())})

    def bases(self):
        return [next(b for b in (V101, V102, PRODUCAO.sefin, PRODUCAO.sefin_102) if u.startswith(b + "/"))
                for _m, u, _k in self.chamadas]


def _dados(**kw):
    kw.setdefault("d_compet", dt.date(2026, 12, 1))
    return dados(**kw)


def test_enderecos_oficiais():
    assert PRODUCAO.url_sefin("1.01") == "https://sefin.nfse.gov.br/SefinNacional"
    assert PRODUCAO.url_sefin("1.02") == "https://sefin.nfse.gov.br/v2"
    assert PRODUCAO_RESTRITA.url_sefin("1.01") == "https://sefin.producaorestrita.nfse.gov.br/SefinNacional"
    assert PRODUCAO_RESTRITA.url_sefin("1.02") == "https://sefin.producaorestrita.nfse.gov.br/API/SefinNacional"


def test_empresa_com_letras_emite_e_cancela_no_102(banco, cert_alfa):
    s = Sefin()
    em = Emissor(banco, _empresa(banco, ALFA), cert_alfa, sessao=s)
    r = em.emitir(_dados())
    assert r.situacao == "autorizada", r.mensagem
    nota = banco.nota(r.nota_id)
    assert ALFA in nota["chave"] and nota["prestador_doc"] == ALFA and nota["id_dps"].startswith("DPS4205407212ABC")
    em.cancelar(r.nota_id, "1", "Erro na emissão da nota fiscal")
    assert banco.nota(r.nota_id)["situacao"] == "cancelada"
    assert s.eventos == [(V102, "1.02")] and set(s.bases()) == {V102}


def test_producao_102_vai_para_o_v2(banco, cert_alfa):
    s = Sefin(PRODUCAO)
    r = Emissor(banco, _empresa(banco, ALFA, ambiente="producao"), cert_alfa, sessao=s).emitir(_dados())
    assert r.situacao == "autorizada"
    assert [u for _m, u, _k in s.chamadas] == ["https://sefin.nfse.gov.br/v2/nfse"]


def test_leiaute_automatico_segue_o_tomador(banco, certificado):
    """Empresa numérica: 1.01, como sempre; só a nota para CNPJ com letras vai no 1.02."""
    s = Sefin()
    em = Emissor(banco, _empresa(banco), certificado, sessao=s)
    a = em.emitir(_dados())
    b = em.emitir(_dados(tomador=Tomador(documento=ALFA2, nome="CLIENTE COM LETRAS")))
    assert (a.situacao, b.situacao) == ("autorizada", "autorizada") and s.bases() == [V101, V102]
    assert [leitor.versao_leiaute(banco.nota(x.nota_id)["dps_xml"]) for x in (a, b)] == ["1.01", "1.02"]
    assert banco.nota(b.nota_id)["n_dps"] == 2 and banco.tomador(ALFA2).nome == "CLIENTE COM LETRAS"


def test_sempre_102_nao_muda_o_cancelamento_das_notas_antigas(banco, certificado):
    s = Sefin()
    e = _empresa(banco)
    antiga = Emissor(banco, e, certificado, sessao=s).emitir(_dados())
    e.leiaute = "1.02"
    em = Emissor(banco, banco.salvar_empresa(e), certificado, sessao=s)
    nova = em.emitir(_dados())
    assert s.bases() == [V101, V102]
    em.cancelar(antiga.nota_id, "1", "Erro na emissão da nota fiscal")
    em.cancelar(nova.nota_id, "1", "Erro na emissão da nota fiscal")
    assert s.eventos == [(V101, "1.01"), (V102, "1.02")]


@pytest.mark.parametrize("chegou", [True, False])
def test_queda_na_emissao_do_102_consulta_o_mesmo_endereco(banco, cert_alfa, chegou):
    """Procurar a DPS no endereço do 1.01 diria que ela não existe e a nota sairia em dobro."""
    s = Sefin()
    emitir = s._emitir

    def cai(url, kw):
        if chegou:
            emitir(V102, "1.02", kw)
        raise requests.ReadTimeout("demorou")
    s.rotas.insert(0, ("POST", re.compile(r"/nfse$"), cai))
    em = Emissor(banco, _empresa(banco, ALFA), cert_alfa, sessao=s)
    r = em.emitir(_dados())
    assert r.situacao == ("autorizada" if chegou else "indefinida")
    s.rotas.pop(0)
    r = em.reconsultar(r.nota_id)
    assert r.situacao == "autorizada" and len(s.guardadas) == 1 and set(s.bases()) == {V102}


def test_nota_indefinida_do_101_nao_segue_a_troca_de_leiaute(banco, certificado):
    s = Sefin()
    emitir = s._emitir

    def cai(url, kw):
        emitir(V101, "1.01", kw)
        raise requests.ReadTimeout("demorou")
    s.rotas.insert(0, ("POST", re.compile(r"/nfse$"), cai))
    s.rotas.insert(0, ("GET", re.compile(r"/dps/"), lambda u, k: resposta(503, {})))
    e = _empresa(banco)
    r = Emissor(banco, e, certificado, sessao=s).emitir(_dados())
    assert r.situacao == "indefinida"
    del s.rotas[:2]
    e.leiaute = "1.02"
    r = Emissor(banco, banco.salvar_empresa(e), certificado, sessao=s).reconsultar(r.nota_id)
    assert r.situacao == "autorizada" and set(s.bases()) == {V101}


def test_sem_ibscbs_o_nao_optante_e_avisado_antes_de_gastar_numero(banco, cert_alfa):
    e = _empresa(banco, ALFA, op_simp_nac="1", reg_ap_trib_sn="")
    em = Emissor(banco, e, cert_alfa, sessao=Sefin())
    with pytest.raises(ErroValidacao, match="E0855"):
        em.emitir(_dados())
    assert banco.proximo_numero(e.id, e.ambiente, e.serie) == 1
    e.ibs_cst, e.ibs_c_class_trib = "000", "000001"
    with pytest.raises(ErroValidacao, match="E0860"):
        em.emitir(_dados())
    e.ibs_c_ind_op = "100301"
    assert em.emitir(_dados()).situacao == "autorizada"


def test_ibscbs_incompleto_no_101_continua_fora_da_nota(banco, certificado):
    e = _empresa(banco, ibs_cst="000", ibs_c_class_trib="000001")
    assert Emissor(banco, e, certificado).montar_dps(_dados()).ibscbs is None


# ------------------------------------------------------------------ baixar, importar, sincronizar

def test_baixar_pela_chave_acha_o_endereco_certo(banco, certificado):
    s = Sefin()
    e = _empresa(banco, leiaute="1.02")
    nova = Emissor(banco, e, certificado, sessao=s).emitir(_dados())          # chave numérica, leiaute 1.02
    s.chamadas.clear()
    em = Emissor(banco, e, certificado, sessao=s)
    assert leitor.versao_leiaute(em._baixar_nfse(nova.chave)) == "1.02"
    assert s.bases() == [V101, V102]
    s.chamadas.clear()
    with pytest.raises(Exception, match="E2202"):
        em._baixar_nfse(CHAVE)
    s.chamadas.clear()
    with pytest.raises(Exception, match="E2202"):
        em._baixar_nfse(CHAVE_ALFA)                                            # com letras: só no 1.02
    assert s.bases() == [V102]


def test_sefin_fora_do_ar_nao_vira_consulta_em_outro_endereco(banco, certificado):
    s = SessaoFalsa()
    s.rota("GET", "/nfse/", lambda u, k: resposta(503, {}))
    with pytest.raises(Exception):
        Emissor(banco, _empresa(banco), certificado, sessao=s)._baixar_nfse(CHAVE)
    assert len(s.chamadas) == 1


def test_importar_xml_e_pdf_de_nota_com_letras(banco, certificado, cert_alfa, tmp_path):
    e, outra = _empresa(banco, ALFA, ambiente="producao"), _empresa(banco, CNPJ, ambiente="producao")
    (tmp_path / "n.xml").write_bytes(EXEMPLO)
    (tmp_path / "n.pdf").write_bytes(gerar_pdf(EXEMPLO))
    em = Emissor(banco, e, cert_alfa, sessao=SessaoFalsa())
    r = em.importar_arquivos([tmp_path / "n.xml"])
    assert (r.importados, r.erros) == (1, [])
    n = banco.nota_por_chave(CHAVE_ALFA, e.id, "producao")
    assert (n["origem"], n["tomador_doc"]) == ("emitida", ALFA2) and banco.tomador(ALFA2)
    r = em.importar_arquivos([tmp_path / "n.pdf", tmp_path / "n.xml"])         # a mesma nota, pelas duas vias
    assert (r.importados, r.ja_existiam, r.erros) == (0, 2, [])
    # no banco de outra empresa o PDF traz a chave e o XML vem do endereço do 1.02
    s = SessaoFalsa()
    s.rota("GET", rf"^https://sefin\.nfse\.gov\.br/v2/nfse/{CHAVE_ALFA}$",
           lambda u, k: resposta(200, {"nfseXmlGZipB64": compactacao.para_gzip_b64(EXEMPLO)}))
    r = Emissor(banco, outra, certificado, sessao=s).importar_arquivos([tmp_path / "n.pdf"])
    assert r.importados == 1 and banco.nota_por_chave(CHAVE_ALFA, outra.id, "producao")["origem"] == "recebida"


def _pdf(tmp_path, *linhas):
    from reportlab.pdfgen import canvas
    c = canvas.Canvas(str(tmp_path / "x.pdf"))
    for i, ln in enumerate(linhas):
        c.drawString(20, 800 - 20 * i, ln)
    c.save()
    return (tmp_path / "x.pdf").read_bytes()


def test_chaves_com_letras_no_pdf(tmp_path):
    em_blocos = " ".join(CHAVE_ALFA[i:i + 4] for i in range(0, 50, 4))
    errado = CHAVE_ALFA.replace("DE35", "DE36")                                # CNPJ de dentro não confere
    assert leitor.chaves_em_pdf(_pdf(tmp_path, f"Chave {CHAVE_ALFA}", errado, CHAVE)) == [CHAVE, CHAVE_ALFA]
    assert leitor.chaves_em_pdf(_pdf(tmp_path, em_blocos)) == [CHAVE_ALFA]
    assert leitor.chaves_em_pdf(_pdf(tmp_path, "42" + "A" * 48, errado)) == []


def test_sincronizar_reconhece_nota_propria_com_letras(banco, cert_alfa):
    e = _empresa(banco, ALFA, ambiente="producao")
    s = SessaoFalsa()
    s.rota("GET", r"/contribuintes/DFe/", lambda u, k: resposta(200, {
        "StatusProcessamento": "DOCUMENTOS_LOCALIZADOS",
        "LoteDFe": [{"NSU": 1, "ChaveAcesso": CHAVE_ALFA, "TipoDocumento": "NFSE",
                     "ArquivoXml": compactacao.para_gzip_b64(EXEMPLO)}]} if u.endswith("/1") or "/1?" in u
        else {"StatusProcessamento": "NENHUM_DOCUMENTO_LOCALIZADO", "LoteDFe": []}))
    assert Emissor(banco, e, cert_alfa, sessao=s).sincronizar() == 1
    assert banco.nota_por_chave(CHAVE_ALFA)["origem"] == "emitida"
    assert s.chamadas[0][2]["params"]["cnpjConsulta"] == ALFA


def test_duplicar_nota_do_102_avisa_o_que_fica_de_fora():
    d = dados_de_xml(EXEMPLO)
    assert (d.tomador.documento, d.c_nbs, d.v_serv) == (ALFA2, "115011000", Decimal("2000.00"))
    assert d.descricao.startswith("Consultoria em implantação")
    assert perdas_ao_duplicar(d) == ["ajustes da base de cálculo", "destinatário diferente do tomador"]


# ------------------------------------------------------------------ consulta, DANFSe e banco

def test_consulta_de_cnpj_com_letras():
    from .test_consultas_email import BRASILAPI, VIACEP, Rede, Resp
    r = Rede({f"/cnpj/v1/{ALFA}": Resp(200, BRASILAPI), "viacep": Resp(200, VIACEP)})
    assert consultas.consultar_cnpj("12.abc.345/01de-35", r).documento == ALFA
    with pytest.raises(consultas.ErroConsulta, match="O e 0"):
        consultas.consultar_cnpj("12ABC34501DE36", r)


def test_danfse_do_102():
    import io

    import pypdf
    paginas = pypdf.PdfReader(io.BytesIO(gerar_pdf(EXEMPLO))).pages
    t = paginas[0].extract_text()
    assert len(paginas) == 1
    for esperado in (CHAVE_ALFA, "12.ABC.345/01DE-35", "AB.12C.D34/0001-84", "NFS-e regular",
                     "DESTINATÁRIO DA OPERAÇÃO", "XY.ZW9.876/0001-38", "000 / 000001", "100301 / 4205407",
                     "R$ 200,00", "R$ 184,00", "R$ 1.816,00"):
        assert esperado in t, esperado


def test_danfse_do_102_sem_destinatario():
    import io

    import pypdf
    xml = re.sub(rb"<indDest>1</indDest><dest>.*?</dest>", b"<indDest>0</indDest>", EXEMPLO, flags=re.S)
    t = pypdf.PdfReader(io.BytesIO(gerar_pdf(xml))).pages[0].extract_text()
    assert "O DESTINATÁRIO É O PRÓPRIO TOMADOR" in t


def test_banco_de_versao_anterior_ganha_a_coluna(tmp_path):
    arq = tmp_path / "a.db"
    b = Banco(arq)
    b.salvar_empresa(Empresa(cnpj=CNPJ, razao="EMPRESA", p_tot_sn="7.18"))
    b.con.execute("ALTER TABLE empresas DROP COLUMN leiaute")                  # como na 0.9.11
    b.fechar()
    con = sqlite3.connect(arq)
    assert "leiaute" not in [r[1] for r in con.execute("PRAGMA table_info(empresas)")]
    con.close()
    for _ in range(2):                                                         # reabrir não repete
        b = Banco(arq)
        e = b.empresa_por_cnpj(CNPJ)
        assert (e.razao, e.p_tot_sn, e.leiaute) == ("EMPRESA", "7.18", "")
        b.fechar()
    b = Banco(arq)
    e.leiaute = "1.02"
    assert b.salvar_empresa(e).leiaute == "1.02"
    b.fechar()


# ------------------------------------------------------------------ linha de comando

def test_cli_com_cnpj_de_letras(tmp_path, capsys):
    import keyring

    from nfse_nacional import cli

    from .test_cli import CofreMemoria
    anterior = keyring.get_keyring()
    keyring.set_keyring(CofreMemoria())
    try:
        pfx, nota, saida, db = tmp_path / "c.pfx", tmp_path / "n.json", tmp_path / "d.xml", str(tmp_path / "c.db")
        pfx.write_bytes(_pfx(ALFA))
        assert cli.main(["--banco", db, "empresa-importar", "--pfx", str(pfx), "--senha", SENHA]) == 0
        assert ALFA in capsys.readouterr().out
        doc = "12.abc.345/01de-35"
        with pytest.raises(SystemExit, match="leiaute"):
            cli.main(["--banco", db, "empresa-config", doc, "leiaute=2"])
        assert cli.main(["--banco", db, "empresa-config", doc, "leiaute=1.02", "c_mun=4205407", "op_simp_nac=3",
                         "reg_ap_trib_sn=1", "c_trib_nac=010601"]) == 0
        nota.write_text(json.dumps({"descricao": "x", "v_serv": "10.00", "tomador": {
            "documento": "ab.12c.d34/0001-84", "nome": "CLIENTE"}}), encoding="utf-8")
        assert cli.main(["--banco", db, "simular", doc, str(nota), "--saida", str(saida)]) == 0
        assert "leiaute 1.02" in capsys.readouterr().out
        assert f"<CNPJ>{ALFA2}</CNPJ>" in saida.read_text(encoding="utf-8")
    finally:
        keyring.set_keyring(anterior)
