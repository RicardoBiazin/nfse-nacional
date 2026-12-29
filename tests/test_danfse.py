import datetime as dt
import io
from decimal import Decimal

import pytest
from lxml import etree

from nfse_nacional.config import NS_NFSE
from nfse_nacional.danfse import Y_CANHOTO, gerar_pdf, nome_municipio
from nfse_nacional.dps import (DPS, IBSCBS, Endereco, Pessoa, Prestador, Servico, Valores,
                               gerar_xml, para_bytes)

from .conftest import CNPJ
from .test_servico import nfse_de

pypdf = pytest.importorskip("pypdf")


def _texto(pdf: bytes) -> str:
    leitor = pypdf.PdfReader(io.BytesIO(pdf))
    assert len(leitor.pages) == 1                      # NT 008: página única
    return leitor.pages[0].extract_text()


def _nfse(tp_amb="1", tomador=True, ibs=False) -> bytes:
    d = DPS(c_loc_emi="4205407", serie="1", n_dps=3, tp_amb=tp_amb,
            d_compet=dt.date(2026, 9, 1),
            prestador=Prestador(documento=CNPJ, op_simp_nac="3", reg_ap_trib_sn="1"),
            tomador=Pessoa(documento="11444777000161", nome="CLIENTE EXEMPLO",
                           endereco=Endereco(c_mun="3106200", cep="30110000",
                                             logradouro="RUA DOS EXEMPLOS", numero="6627",
                                             bairro="CENTRO")) if tomador else None,
            servico=Servico("010601", "Gestão de projeto ERP " * 30, c_nbs="115011000",
                            info_complementar="Contrato 12/2026"),
            valores=Valores(v_serv=Decimal("1500"), p_tot_trib_sn=Decimal("6")),
            ibscbs=IBSCBS("030101", "000", "000001") if ibs else None)
    return nfse_de(para_bytes(gerar_xml(d)), numero="17")


def test_danfse_campos_principais():
    t = _texto(gerar_pdf(_nfse()))
    for esperado in ("DANFSe v2.1", "Documento Auxiliar da NFS-e", "11.222.333/0001-81",
                     "11.444.777/0001-61", "Belo Horizonte / MG", "3106200 / 30.110-000",
                     "01.06.01", "1.1501.10.00", "R$ 1.500,00", "01/09/2026",
                     "Inf. Cont.: Contrato 12/2026", "Alíquota no Simples Nacional: 6,00 %"):
        assert esperado in t, esperado
    assert "SEM VALIDADE" not in t


def test_danfse_homologacao_e_sem_tomador():
    t = _texto(gerar_pdf(_nfse(tp_amb="2", tomador=False, ibs=True)))
    assert "NFS-e SEM VALIDADE JURÍDICA" in t
    assert "TOMADOR/ADQUIRENTE DA OPERAÇÃO NÃO IDENTIFICADO" in t
    assert "O DESTINATÁRIO É O PRÓPRIO TOMADOR" in t
    assert "000 / 000001" in t


def test_danfse_marca_dagua():
    assert "CANCELADA" in _texto(gerar_pdf(_nfse(), "CANCELADA"))


def test_nome_municipio():
    assert nome_municipio("4205407") == "Florianópolis / SC"
    assert nome_municipio("3106200") == "Belo Horizonte / MG"


def _inclui(xml: bytes, pai: str, fragmento: str) -> bytes:
    """Acrescenta elementos ao XML; serve também para os campos que o XSD ainda não traz."""
    raiz = etree.fromstring(xml)
    alvo = raiz.find("/".join(f"n:{p}" for p in pai.split("/")), {"n": NS_NFSE})
    for el in etree.fromstring(f'<x xmlns="{NS_NFSE}">{fragmento}</x>'):
        alvo.append(el)
    return etree.tostring(raiz)


DPS_ = "infNFSe/DPS/infDPS"
TOTAL_NF = "Valor Líquido da NFS-e + IBS/CBS\n"


def test_sem_ibscbs_o_ultimo_total_repete_o_liquido():
    assert TOTAL_NF + "R$ 1.500,00" in _texto(gerar_pdf(_nfse()))
    assert TOTAL_NF + "-" in _texto(gerar_pdf(_nfse(ibs=True)))     # com IBSCBS vale o vTotNF
    xml = _inclui(_nfse(ibs=True), "infNFSe", "<IBSCBS><totCIBS><vTotNF>1516.00</vTotNF></totCIBS></IBSCBS>")
    assert TOTAL_NF + "R$ 1.516,00" in _texto(gerar_pdf(xml))


def test_simples_nacional_sem_os_campos_novos_no_xml():
    t = _texto(gerar_pdf(_nfse()))
    assert "SIMPLES NACIONAL" in t
    assert "Receita Bruta no Simples Nacional\n-" in t
    assert "Reg. Apur. Tributária pelo SN para IBS/CBS\n-" in t
    assert "Alíq. Total do IBS" not in t                            # linha sem dado nenhum (nota 6)
    assert "Código da Atividade do Simples Nacional" not in t


def test_simples_nacional_com_os_campos_da_nt009():
    xml = _inclui(_nfse(), f"{DPS_}/prest/regTrib", "<regApIBSCBSSN>2</regApIBSCBSSN>")
    xml = _inclui(xml, f"{DPS_}/serv/cServ", "<cAtvSN>09</cAtvSN>")
    xml = _inclui(xml, "infNFSe", "<IBSCBS><valores><vReceitaBrutaSN>1480.00</vReceitaBrutaSN></valores>"
                  "<totCIBS><gTribSN><pIBSSN>0.25</pIBSSN><vIBSSN>3.70</vIBSSN><pCBSSN>1.23</pCBSSN>"
                  "<vCBSSN>18.20</vCBSSN></gTribSN></totCIBS></IBSCBS>")
    t = _texto(gerar_pdf(xml))
    for esperado in ("CBS apurada pelo SN e IBS", "Código da Atividade do Simples Nacional",
                     "Sujeitos ao Fator", "R$ 1.480,00", "0,25 %", "R$ 3,70", "1,23 %", "R$ 18,20"):
        assert esperado in t, esperado


def test_nao_optante_nao_tem_o_bloco_simples_nacional():
    xml = _nfse().replace(b"<opSimpNac>3</opSimpNac>", b"<opSimpNac>1</opSimpNac>")
    t = _texto(gerar_pdf(xml))
    assert "Não Optante" in t
    assert "SIMPLES NACIONAL" not in t and "Receita Bruta" not in t
    pendente = _nfse().replace(b"<opSimpNac>3</opSimpNac>", b"<opSimpNac>4</opSimpNac>")
    assert "Optante Pendente" in _texto(gerar_pdf(pendente))


@pytest.mark.parametrize("tipo, retidas, pis", [("1", "R$ 69,75", "R$ 0,00"), ("3", "R$ 15,00", "R$ 9,75")])
def test_pis_cofins_retidos(tipo, retidas, pis):
    xml = _inclui(_nfse(), f"{DPS_}/valores/trib", "<tribFed><piscofins><vPis>9.75</vPis>"
                  f"<vCofins>45.00</vCofins><tpRetPisCofins>{tipo}</tpRetPisCofins></piscofins>"
                  "<vRetCSLL>15.00</vRetCSLL></tribFed>")
    t = _texto(gerar_pdf(xml))
    assert f"Contribuições Sociais - Retidas\n{retidas}" in t
    assert f"PIS - Débito Apuração Própria\n{pis}" in t


def test_ajustes_de_base_de_calculo():
    xml = _inclui(_nfse(), f"{DPS_}/valores", "<vAjusteBC><vAjusteBCISSQN>30.00</vAjusteBCISSQN>"
                  "<vAjusteBCIBSCBSComExt>-500.00</vAjusteBCIBSCBSComExt></vAjusteBC>")
    xml = _inclui(xml, "infNFSe/valores", "<vCalcAjusteBCISSQN>12.34</vCalcAjusteBCISSQN>")
    t = _texto(gerar_pdf(xml))
    assert "Total de Ajustes (Deduções/Reduções)\nR$ 42,34" in t
    assert "Ajustes da Base de Cálculo\nR$ 470,00" in t            # 30 (ISSQN) - 500, sem o sinal


def test_sem_ibscbs_a_base_do_issqn_nao_vai_para_o_ibscbs():
    xml = _inclui(_nfse(), "infNFSe/valores", "<vBC>1234.56</vBC>")
    t = _texto(gerar_pdf(xml))
    assert t.count("R$ 1.234,56") == 1 and "Base de Cálculo Após Ajustes\n-" in t


def test_complementares_de_obra_e_imovel():
    xml = _inclui(_nfse(), f"{DPS_}/serv", "<obra><inscImobFisc>IMOB-1</inscImobFisc><end>"
                  "<CEP>88010000</CEP></end></obra>")
    xml = _inclui(xml, DPS_, "<IBSCBS><imovel><gUnidImob><cCIB>CIB00001</cCIB></gUnidImob>"
                  "<gUnidImob><inscImobFisc>IMOB-2</inscImobFisc><cCIB>CIB00002</cCIB></gUnidImob>"
                  "</imovel></IBSCBS>")
    t = " ".join(_texto(gerar_pdf(xml)).split())
    for esperado in ("Inf. Obra - CEP: 88.010-000", "Inf. Imóvel - CIB: CIB00001, CIB00002",
                     "Insc. Imob.: IMOB-1, IMOB-2"):
        assert esperado in t, esperado


def _pagina_cheia() -> bytes:
    """Todos os blocos presentes e textos no limite: o pior caso de altura."""
    pessoa = ("<CNPJ>11444777000161</CNPJ><xNome>TERCEIRO EXEMPLO</xNome><end><endNac><cMun>4205407</cMun>"
              "<CEP>88010000</CEP></endNac><xLgr>RUA DE TESTE</xLgr><nro>7</nro><xBairro>CENTRO</xBairro></end>")
    xml = _nfse(ibs=True)
    xml = _inclui(xml, DPS_, f"<dest>{pessoa}</dest><interm>{pessoa}</interm>")
    xml = _inclui(xml, f"{DPS_}/prest/regTrib", "<regApIBSCBSSN>1</regApIBSCBSSN>")
    xml = _inclui(xml, f"{DPS_}/serv/cServ", "<cAtvSN>7</cAtvSN>")
    xml = _inclui(xml, f"{DPS_}/valores", "<vDescCondIncond><vDescIncond>10.00</vDescIncond></vDescCondIncond>")
    xml = _inclui(xml, "infNFSe", "<IBSCBS><totCIBS><gTribSN><pCBSSN>1.23</pCBSSN><vCBSSN>18.20</vCBSSN>"
                  "</gTribSN></totCIBS></IBSCBS>")
    xml = xml.replace(b"<regEspTrib>0</regEspTrib>", b"<regEspTrib>6</regEspTrib>")
    longo = "Observação contratual de exemplo. " * 60
    xml = xml.replace(b"<xInfComp>Contrato 12/2026</xInfComp>",
                      f"<xInfComp>{longo}</xInfComp>".encode())
    xml = xml.replace(b"</infoCompl>", b"<xPed>PED-77</xPed><gItemPed><xItemPed>ITEM-9</xItemPed>"
                      b"</gItemPed></infoCompl>")
    return _inclui(xml, "infNFSe", "<xOutInf>AVISO DO MUNICIPIO</xOutInf>")


@pytest.mark.parametrize("canhoto", [True, False])
def test_pagina_cheia_nao_perde_campos_nem_invade_o_canhoto(canhoto):
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.units import cm
    pdf = gerar_pdf(_pagina_cheia(), canhoto=canhoto)
    linhas = []                                                    # (altura em pontos, texto)
    pagina = pypdf.PdfReader(io.BytesIO(pdf)).pages[0]
    pagina.extract_text(visitor_text=lambda txt, cm_, tm, fd, tam: linhas.append((tm[5], txt.strip()))
                        if txt.strip() else None)
    t = " ".join(_texto(pdf).split())
    for esperado in ("Núm. Ped.: PED-77", "Item Ped.: ITEM-9", "Inf. A. T. Mun.: AVISO DO MUNICIPIO",
                     "Alíquota no Simples Nacional: 6,00 %", "Observação contratual"):
        assert esperado in t, esperado
    assert t.count("...") >= 1                                     # xInfComp (e descrição) abreviados
    y_totais = next(y for y, s in linhas if s.startswith("Alíquota no Simples"))
    limite = A4[1] - (Y_CANHOTO if canhoto else 29.40) * cm
    assert y_totais > limite
    if canhoto:
        abaixo = [s for y, s in linhas if y < limite]
        assert abaixo and all(s.startswith(("DATA ", "IDENTIF", "Nº ", "17 / ", "-")) for s in abaixo), abaixo
