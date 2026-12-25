"""Defeitos achados na revisão da 0.9.10 (23/12/2026) e corrigidos na 0.9.11: núcleo e banco."""
import dataclasses
import datetime as dt
import sqlite3
import threading
from decimal import Decimal

import pytest
import requests

from nfse_nacional import compactacao, leitor
from nfse_nacional.banco import Banco, Empresa, Tomador
from nfse_nacional.dps import TributosFederais
from nfse_nacional.servico import (DadosNota, Emissor, ErroValidacao, dados_de_xml, danfse_local,
                                   perdas_ao_duplicar)
from nfse_nacional.valores import ler_percentual, ler_valor, moeda

from .test_servico import (CHAVE, SessaoFalsa, _emissao_ok, banco, dados, empresa,  # noqa: F401
                           evento_cancelamento, nfse_de, resposta)

OUTRO = "11444777000161"
E0014 = {"erros": [{"codigo": "E0014", "descricao": "Conjunto de Série, Número, Código do Município "
                    "Emissor e CNPJ/CPF informado nesta DPS já existe em uma NFS-e gerada"}]}


def _dps(b, e, cert, n=77, **kw):
    em = Emissor(b, e, cert, sessao=SessaoFalsa())
    kw.setdefault("tomador", Tomador(documento=OUTRO, nome="OUTRA LTDA"))
    return em.preparar(em.montar_dps(DadosNota(descricao="x", v_serv=Decimal("100"), **kw), n))


# ------------------------------------------------------------------ valores digitados

@pytest.mark.parametrize("texto, esperado", [
    ("1.500", "1500"), ("10.000", "10000"), ("1.234.567", "1234567"), ("1.500,00", "1500"),
    ("1500,5", "1500.5"), ("1500", "1500"), ("1500.50", "1500.50"), ("R$ 1.500,00", "1500"),
    ("1,500.00", "1500"), ("0,99", "0.99"), ("", None), (None, None)])
def test_valor_em_reais(texto, esperado):
    assert ler_valor(texto) == (Decimal(esperado) if esperado else None)


@pytest.mark.parametrize("texto", ["1,500", "0.500", "1.50,00", "15.00,00", "1500.123", "12.34.56",
                                   "-5", "NaN", "Infinity", "1e5", "abc", "1.500,"])
def test_valor_ambiguo_ou_invalido_e_recusado(texto):
    with pytest.raises(ValueError):
        ler_valor(texto)


def test_percentual_aceita_simbolo_e_recusa_lixo():
    assert ler_percentual("7,18%") == ler_percentual("7.18") == Decimal("7.18")
    assert ler_percentual("") is None
    for ruim in ("abc", "101", "-1", "NaN", "7,1,8"):
        with pytest.raises(ValueError):
            ler_percentual(ruim)
    assert moeda("7.18%") == "7.18%"            # cadastro estragado aparece, não derruba a tela


def test_percentual_estragado_no_banco_vira_mensagem(banco, empresa, certificado):
    banco.atualizar_empresa(empresa.id, p_tot_sn="sete")
    em = Emissor(banco, banco.empresa(empresa.id), certificado, sessao=SessaoFalsa())
    with pytest.raises(ErroValidacao, match="Tributos aprox. Simples"):
        em.emitir(dados())
    assert not banco.notas(empresa.id, empresa.ambiente)


# ------------------------------------------------------------------ emissão e reconsulta

def test_dps_ja_existe_nao_vira_rejeitada(banco, empresa, certificado):
    """POST deu timeout com a nota ainda em processamento; o reenvio recebe E0014."""
    s, enviado = SessaoFalsa(), []

    def post(_u, k):
        enviado.append(compactacao.de_gzip_b64(k["json"]["dpsXmlGZipB64"]))
        if len(enviado) == 1:
            raise requests.ReadTimeout("lento")
        return resposta(400, E0014)
    s.rota("POST", r"/nfse$", post)
    em = Emissor(banco, empresa, certificado, sessao=s)
    r = em.emitir(dados())
    assert r.situacao == "indefinida"
    assert em.reconsultar(r.nota_id).situacao == "indefinida"       # ainda sem a chave: não é rejeição
    s.rota("GET", r"/dps/", lambda u, k: resposta(200, {"chaveAcesso": CHAVE}))
    s.rota("GET", rf"/nfse/{CHAVE}$", lambda u, k: resposta(200, {
        "nfseXmlGZipB64": compactacao.para_gzip_b64(nfse_de(enviado[0]))}))
    r = em.reconsultar(r.nota_id)
    assert (r.situacao, r.chave) == ("autorizada", CHAVE)


def test_numero_ja_usado_por_outra_nota_nao_assume_a_nota_alheia(banco, empresa, certificado):
    """Mesma série e número emitidos por outro sistema: a NFS-e que existe não é a nossa."""
    alheia = _dps(banco, empresa, certificado, n=1)
    s = SessaoFalsa()
    s.rota("POST", r"/nfse$", lambda u, k: resposta(400, E0014))
    s.rota("GET", r"/dps/", lambda u, k: resposta(200, {"chaveAcesso": CHAVE}))
    s.rota("GET", rf"/nfse/{CHAVE}$", lambda u, k: resposta(200, {
        "nfseXmlGZipB64": compactacao.para_gzip_b64(nfse_de(alheia))}))
    r = Emissor(banco, empresa, certificado, sessao=s).emitir(dados())
    assert r.situacao == "rejeitada" and "NÃO foi emitida" in r.mensagem and "OUTRA LTDA" in r.mensagem
    assert banco.nota(r.nota_id)["chave"] is None


@pytest.mark.parametrize("corpo", [b"<html>proxy</html>", b'{"chaveAcesso": "x"}',
                                   b'{"nfseXmlGZipB64": "H4sIAAAA"}'])
def test_resposta_de_sucesso_sem_a_nota_fica_indefinida(banco, empresa, certificado, corpo):
    s = SessaoFalsa()
    s.rota("POST", r"/nfse$", lambda u, k: resposta(201, conteudo=corpo))
    r = Emissor(banco, empresa, certificado, sessao=s).emitir(dados())
    assert r.situacao == "indefinida"


def test_logo_apos_a_meia_noite_a_emissao_nao_cai_na_vespera(banco, empresa, certificado, monkeypatch):
    from nfse_nacional import dps
    agora = dt.datetime(2026, 12, 24, 0, 0, 20, tzinfo=dps.FUSO_BRASILIA)
    monkeypatch.setattr(dps, "agora_brasilia", lambda margem_s=60: agora - dt.timedelta(seconds=margem_s))
    em = Emissor(banco, empresa, certificado, sessao=SessaoFalsa())
    raiz = dps.gerar_xml(em.montar_dps(dados(d_compet=dt.date(2026, 12, 24)), 1))
    assert raiz.findtext(".//{*}dhEmi").startswith("2026-12-24T00:00:20")
    raiz = dps.gerar_xml(em.montar_dps(dados(d_compet=dt.date(2026, 12, 23)), 1))
    assert raiz.findtext(".//{*}dhEmi").startswith("2026-12-23T23:59:20")


# ------------------------------------------------------------------ duplicar

def test_duplicar_le_descontos_e_retencoes_e_avisa(banco, empresa, certificado):
    xml = _dps(banco, empresa, certificado, v_desc_cond=Decimal("5"),
               trib_fed=TributosFederais(v_ret_irrf=Decimal("1.50"), v_ret_csll=Decimal("1.00")))
    d = dados_de_xml(nfse_de(xml))
    assert d.v_desc_cond == 5 and d.trib_fed.v_ret_irrf == Decimal("1.50")
    fora = " | ".join(perdas_ao_duplicar(d))
    assert "desconto condicionado de R$ 5,00" in fora and "IRRF retido de R$ 1,50" in fora and "CSLL" in fora


def test_duplicar_nota_comum_nao_avisa(banco, empresa, certificado):
    """O PIS/COFINS CST 00 que o app põe sozinho para ME/EPP não é perda."""
    d = dados_de_xml(nfse_de(_dps(banco, empresa, certificado)))
    assert d.trib_fed.vazio() and perdas_ao_duplicar(d) == []


def test_duplicar_avisa_tomador_estrangeiro_e_intermediario(banco, empresa, certificado):
    xml = _dps(banco, empresa, certificado).decode()
    xml = xml.replace(f"<toma><CNPJ>{OUTRO}</CNPJ>", "<toma><NIF>ABC123</NIF>")
    xml = xml.replace("</toma>", f"</toma><interm><CNPJ>{OUTRO}</CNPJ><xNome>I</xNome></interm>")
    d = dados_de_xml(xml.encode())
    assert d.tomador is None
    assert perdas_ao_duplicar(d) == ["tomador sem CPF/CNPJ (OUTRA LTDA)", "intermediário do serviço"]


# ------------------------------------------------------------------ banco

def test_nota_entre_duas_empresas_do_mesmo_banco(banco, empresa, certificado):
    b = banco.salvar_empresa(Empresa(cnpj=OUTRO, razao="OUTRA LTDA", c_mun="4115200"))
    xml = nfse_de(_dps(banco, empresa, certificado))
    for emp in (empresa, b):
        Emissor(banco, emp, certificado, sessao=SessaoFalsa())._guardar_documento(xml, 1)
    assert [n["origem"] for n in banco.notas(empresa.id, empresa.ambiente)] == ["emitida"]
    assert [n["origem"] for n in banco.notas(b.id, b.ambiente)] == ["recebida"]
    # o cancelamento que chega por uma vale para as duas
    Emissor(banco, b, certificado, sessao=SessaoFalsa())._guardar_documento(evento_cancelamento(), 2)
    assert banco.notas(empresa.id, empresa.ambiente)[0]["situacao"] == "cancelada"
    assert banco.notas(b.id, b.ambiente)[0]["situacao"] == "cancelada"


def test_numero_de_teste_nao_bloqueia_o_mesmo_numero_em_producao(banco, empresa, certificado):
    """O Id da DPS não traz o ambiente: a nº 1 de teste impedia gravar a nº 1 de produção."""
    s = SessaoFalsa(); s.rota("POST", r"/nfse$", _emissao_ok)
    assert Emissor(banco, empresa, certificado, sessao=s).emitir(dados()).situacao == "autorizada"
    producao = dataclasses.replace(empresa, ambiente="producao")
    r = Emissor(banco, producao, certificado, sessao=s).emitir(dados())
    assert r.situacao == "autorizada" and banco.nota(r.nota_id)["n_dps"] == 1


def test_numero_com_nota_e_pulado_quando_a_numeracao_recua(banco, empresa, certificado):
    s = SessaoFalsa()
    s.rota("POST", r"/nfse$", lambda u, k: resposta(400, {"erros": [{"codigo": "E1", "descricao": "x"}]}))
    em = Emissor(banco, empresa, certificado, sessao=s)
    for _ in range(3):
        em.emitir(dados())
    banco.definir_proximo_numero(empresa.id, empresa.ambiente, "1", 2)
    assert banco.reservar_numero(empresa.id, empresa.ambiente, "1") == 4
    assert banco.reservar_numero(empresa.id, empresa.ambiente, "2") == 1       # outra série não conta


def test_banco_ocupado_nao_deixa_a_trava_presa(tmp_path):
    b = Banco(tmp_path / "l.db")
    b.con._con.execute("PRAGMA busy_timeout=100")
    outro = sqlite3.connect(tmp_path / "l.db", isolation_level=None)
    outro.execute("BEGIN IMMEDIATE")
    erros = []

    def reservar():
        try:
            b.reservar_numero(1, "producao", "1")
        except sqlite3.OperationalError as e:
            erros.append(e)
    t = threading.Thread(target=reservar); t.start(); t.join()
    outro.execute("ROLLBACK"); outro.close()
    assert erros and b.con.trava.acquire(timeout=2)
    b.con.trava.release()
    assert b.reservar_numero(1, "producao", "1") == 1
    b.fechar()


ESQUEMA_0910 = """
CREATE TABLE notas (
    id INTEGER PRIMARY KEY, empresa_id INTEGER NOT NULL, ambiente TEXT NOT NULL,
    origem TEXT NOT NULL DEFAULT 'emitida', situacao TEXT NOT NULL DEFAULT 'pendente',
    serie TEXT, n_dps INTEGER, id_dps TEXT UNIQUE,
    chave TEXT UNIQUE, numero TEXT, d_compet TEXT, dh_emissao TEXT, prestador_doc TEXT, prestador_nome TEXT,
    tomador_doc TEXT, tomador_nome TEXT, descricao TEXT, v_serv TEXT, v_liq TEXT, v_issqn TEXT,
    mensagem TEXT, dps_xml BLOB, nfse_xml BLOB, criado_em TEXT NOT NULL);
"""


def test_migra_banco_da_0910_sem_perder_nada(tmp_path):
    arq = tmp_path / "nfse_nacional.db"
    b = Banco(arq)
    a, o = (b.salvar_empresa(Empresa(cnpj=c, razao=c)) for c in ("11222333000181", OUTRO))
    b.con.executescript("DROP TABLE notas;" + ESQUEMA_0910)
    comum = dict(ambiente="producao", situacao="autorizada", prestador_doc=a.cnpj, criado_em="2026-10-01")
    id1 = b.inserir_nota(empresa_id=a.id, id_dps="DPS1", chave="1" * 50, serie="1", n_dps=1, tomador_doc=OUTRO,
                         nfse_xml=b"<x/>", v_serv="10", **comum)
    b.inserir_nota(empresa_id=a.id, id_dps="DPS2", chave="2" * 50, tomador_doc="12345678909", nfse_xml=b"<y/>", **comum)
    id3 = b.inserir_nota(empresa_id=a.id, id_dps="DPS3", situacao="rejeitada", ambiente="producao")
    b.registrar_envio(id1, "a@exemplo.com", True)
    b.fechar()

    b = Banco(arq)
    assert [n["id"] for n in b.notas(a.id, "producao")] == [id3, id1 + 1, id1]
    assert b.nota(id1)["nfse_xml"] == b"<x/>" and b.nota(id1)["n_dps"] == 1 and b.envios(id1)
    recebidas = b.notas(o.id, "producao")                # a nota que a outra empresa não via
    assert [(n["origem"], n["chave"], n["v_serv"]) for n in recebidas] == [("recebida", "1" * 50, "10")]
    with pytest.raises(sqlite3.IntegrityError):          # na mesma empresa e ambiente segue única
        b.inserir_nota(empresa_id=a.id, ambiente="producao", chave="1" * 50)
    b.fechar()
    copia = sqlite3.connect(tmp_path / "nfse_nacional_antes_da_0.9.11.db")
    assert copia.execute("SELECT count(*) FROM notas").fetchone()[0] == 3
    copia.close()
    b = Banco(arq)                                       # reabrir não migra de novo
    assert len(b.notas(o.id, "producao")) == 1
    b.fechar()


# ------------------------------------------------------------------ sincronizar e importar

def test_documento_ilegivel_nao_trava_a_sincronizacao(banco, empresa, certificado, monkeypatch):
    ruim = b"<evento xmlns='http://www.sped.fazenda.gov.br/nfse'/>"
    docs = [(1, ruim), (2, nfse_de(_dps(banco, empresa, certificado)))]

    def dist(u, _k):
        lote = [{"NSU": n, "ArquivoXml": compactacao.para_gzip_b64(x)} for n, x in docs
                if n > int(u.rsplit("/", 1)[1])]       # o NSU pedido é exclusivo
        return resposta(200, {"LoteDFe": lote}) if lote else resposta(404, {})
    s = SessaoFalsa(); s.rota("GET", r"/DFe/", dist)
    em = Emissor(banco, empresa, certificado, sessao=s)
    assert em.sincronizar() == 1
    assert len(banco.notas(empresa.id, empresa.ambiente)) == 1
    assert banco.ultimo_nsu(empresa.id, empresa.ambiente) == 2
    assert len(em.falhas) == 1 and "1 documento(s) não puderam ser lidos" in em.resumo_falhas()
    assert em.sincronizar() == 0 and len(em.falhas) == 1        # continua guardado, sem duplicar
    # quando o app passa a saber ler, ele entra sozinho e sai da lista
    monkeypatch.setattr(leitor, "ler_evento", lambda _x: leitor.ResumoEvento(CHAVE, "101101", "Canc.", "x"))
    em.sincronizar()
    assert not banco.pendentes(empresa.id, empresa.ambiente)
    assert banco.notas(empresa.id, empresa.ambiente)[0]["situacao"] == "cancelada"


def test_importar_xml_de_teste_como_producao_e_recusado(banco, empresa, certificado, tmp_path):
    arq = tmp_path / "n.xml"; arq.write_bytes(nfse_de(_dps(banco, empresa, certificado)))
    em = Emissor(banco, dataclasses.replace(empresa, ambiente="producao"), None)
    r = em.importar_arquivos([arq])
    assert r.importados == 0 and "Produção Restrita" in r.erros[0]
    assert not banco.notas(empresa.id, "producao")


def test_importar_xml_e_danfse_sem_certificado(banco, empresa, certificado, tmp_path):
    arq = tmp_path / "n.xml"; arq.write_bytes(nfse_de(_dps(banco, empresa, certificado)))
    em = Emissor(banco, empresa, None)
    assert em.importar_arquivos([arq]).importados == 1
    assert danfse_local(banco, banco.nota_por_chave(CHAVE)["id"]).startswith(b"%PDF")
    with pytest.raises(ValueError, match="certificado"):
        em.sincronizar()
    with pytest.raises(ValueError, match="certificado"):
        em.emitir(dados())
