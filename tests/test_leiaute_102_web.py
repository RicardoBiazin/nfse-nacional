"""CNPJ com letras e leiaute 1.02 na versão web."""
import re

import pytest

pytest.importorskip("fastapi")

from nfse_nacional import consultas, dpapi  # noqa: E402

from .conftest import CNPJ, SENHA, _pfx  # noqa: E402
from .test_leiaute_102 import ALFA, ALFA2, V101, V102, Sefin  # noqa: E402
from .test_regressoes_0911_web import _form, _form_empresa  # noqa: E402
from .test_web import _csrf, _preparar, ctx  # noqa: E402,F401

pytestmark = pytest.mark.skipif(not dpapi.disponivel(), reason="cofre do servidor usa DPAPI (Windows)")


def _ligar(sessao):
    s = Sefin()
    sessao.rotas, sessao.chamadas = s.rotas, s.chamadas
    return s


def test_nota_para_cnpj_com_letras(ctx):
    c, banco, sessao, tmp = ctx
    _preparar(c, banco, tmp)
    s = _ligar(sessao)
    r = c.post("/emitir", data=_form(c, t_doc="ab.12c.d34/0001-84", t_nome="CLIENTE"))
    assert "autorizada" in r.text, r.text[:1500]
    r = c.post("/emitir", data=_form(c, t_doc="11.444.777/0001-61", t_nome="OUTRO"))
    assert "autorizada" in r.text and s.bases() == [V102, V101]
    nota = next(n for n in banco.notas(banco.empresa_por_cnpj(CNPJ).id, "producao_restrita") if n["tomador_doc"] == ALFA2)
    # repetir a nota, escolher o tomador na busca e duplicar trazem o documento inteiro
    for url in (f"/emitir?repetir={ALFA2}", "/fragmentos/tomador?busca=CLIENTE — AB.12C.D34/0001-84",
                f"/notas/{nota['id']}/duplicar"):
        assert f'value="{ALFA2}"' in c.get(url).text, url
    assert "AB.12C.D34/0001-84" in c.get("/emitir").text                     # lista de tomadores


def test_documento_errado_mostra_o_motivo(ctx):
    c, banco, sessao, tmp = ctx
    _preparar(c, banco, tmp)
    r = c.post("/emitir", data=_form(c, t_doc="AB.12C.D34/0001-85", t_nome="CLIENTE"))
    assert r.status_code == 400 and "não confere com o dígito" in r.text and not sessao.chamadas


def test_empresa_com_letras_pelo_certificado(ctx):
    c, banco, sessao, tmp = ctx
    _preparar(c, banco, tmp)
    html = c.get("/empresa").text
    r = c.post("/empresa/certificados", data={"senha": SENHA, "csrf": _csrf(html)},
               files={"pfx": ("alfa.pfx", _pfx(ALFA), "application/x-pkcs12")})
    assert "adicionado" in r.text and "12.ABC.345/01DE-35" in r.text
    r = c.post("/empresa", data=_form_empresa(c, c_mun="4205407", c_trib_nac="010601", c_nbs="115011000",
                                              p_tot_sn="5,50"))
    assert "Cadastro salvo" in r.text
    s = _ligar(sessao)
    r = c.post("/emitir", data=_form(c))
    assert "autorizada" in r.text, r.text[:1500]
    assert s.bases() == [V102] and ALFA in banco.notas(banco.empresa_por_cnpj(ALFA).id, "producao_restrita")[0]["chave"]


def test_cadastro_guarda_o_leiaute(ctx):
    c, banco, _s, tmp = ctx
    _preparar(c, banco, tmp)
    assert re.search(r'<option value="" selected>Automático', c.get("/empresa").text)
    c.post("/empresa", data=_form_empresa(c, leiaute="1.02"))
    assert banco.empresa_por_cnpj(CNPJ).leiaute == "1.02"
    assert re.search(r'<option value="1.02" selected>', c.get("/empresa").text)
    c.post("/empresa", data=_form_empresa(c, leiaute="9.99"))                  # valor inventado não entra
    assert banco.empresa_por_cnpj(CNPJ).leiaute == "1.02"
    c.post("/empresa", data=_form_empresa(c, leiaute=""))
    assert banco.empresa_por_cnpj(CNPJ).leiaute == ""


def test_rota_de_consulta_aceita_letras(ctx, monkeypatch):
    c, banco, _s, tmp = ctx
    _preparar(c, banco, tmp)
    pedidos = []

    def falsa(doc):
        pedidos.append(doc)
        raise consultas.ErroConsulta("não encontrado")
    monkeypatch.setattr(consultas, "consultar_cnpj", falsa)
    assert c.get(f"/consultas/cnpj/{ALFA2}").status_code == 404 and pedidos == [ALFA2]
