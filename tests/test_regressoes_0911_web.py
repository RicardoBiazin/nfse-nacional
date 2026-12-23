"""Defeitos achados na revisão da 0.9.10 (23/12/2026) e corrigidos na 0.9.11: versão web."""
import re
import socket
import threading
import time

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from nfse_nacional import dpapi  # noqa: E402

from .test_servico import CHAVE, SessaoFalsa, _emissao_ok, nfse_de, resposta  # noqa: E402,F401
from .test_web import _csrf, _ficha, _login, _preparar, ctx  # noqa: E402,F401

pytestmark = pytest.mark.skipif(not dpapi.disponivel(), reason="cofre do servidor usa DPAPI (Windows)")


def _form(c, **kw):
    html = c.get("/emitir").text
    return {"csrf": _csrf(html), "ficha": _ficha(html), "acao": "emitir", "descricao": "x", "v_serv": "100,00",
            "compet": "2026-10-01", "trib_issqn": "1", "tp_ret_issqn": "1", "p_sn": "5,50", **kw}


def _form_empresa(c, **kw):
    html = c.get("/empresa").text
    proximo = re.search(r'name="proximo"[^>]*value="(\d+)"', html).group(1)
    return {"csrf": _csrf(html), "razao": "EMPRESA", "serie": "1", "ambiente": "producao_restrita",
            "op_simp_nac": "3", "reg_ap_trib_sn": "1", "proximo": proximo, "proximo_mostrado": proximo, **kw}


def _contar_envios(sessao, resposta_=_emissao_ok):
    envios = []
    sessao.rota("POST", r"/nfse$", lambda u, k: envios.append(1) or resposta_(u, k))
    return envios


def test_ponto_de_milhar_na_web(ctx):
    c, banco, _s, tmp = ctx
    _preparar(c, banco, tmp)
    r = c.post("/emitir", data=_form(c, v_serv="1.500", acao="validar"))
    assert re.search(r"<vServ>([^<]+)", r.text).group(1) == "1500.00"
    assert 'data-valor="1.500,00"' in c.get("/fragmentos/valor", params={"valor": "1.500"}).text
    r = c.get("/fragmentos/valor", params={"valor": "<b>1,500"})
    assert "alerta" in r.text and "<b>" not in r.text


def test_clique_duplo_e_f5_emitem_uma_nota_so(ctx):
    c, banco, s, tmp = ctx
    e = _preparar(c, banco, tmp)
    envios, form = _contar_envios(s), _form(c)
    r = c.post("/emitir", data=form, follow_redirects=False)
    destino = r.headers["location"]
    assert r.status_code == 303 and destino.startswith("/emitir?resultado=")
    assert c.post("/emitir", data=form, follow_redirects=False).headers["location"] == destino
    assert CHAVE in c.get(destino).text
    assert len(envios) == 1 and len(banco.notas(e.id, e.ambiente)) == 1


def test_segundo_envio_durante_o_primeiro_nao_emite(ctx):
    c, banco, s, tmp = ctx
    e = _preparar(c, banco, tmp)
    chegou, soltar = threading.Event(), threading.Event()

    def lento(u, k):
        chegou.set(); soltar.wait(10)
        return _emissao_ok(u, k)
    envios, form = _contar_envios(s, lento), _form(c)
    outro = TestClient(c.app, base_url="http://testserver", cookies=dict(c.cookies))
    t = threading.Thread(target=lambda: outro.post("/emitir", data=form)); t.start()
    try:
        assert chegou.wait(10)
        r = c.post("/emitir", data=form)
        assert "Nota em processamento" in r.text
    finally:
        soltar.set(); t.join(10)
    assert len(envios) == 1 and [n["situacao"] for n in banco.notas(e.id, e.ambiente)] == ["autorizada"]


def test_erro_de_preenchimento_nao_gasta_a_ficha(ctx):
    c, banco, s, tmp = ctx
    _preparar(c, banco, tmp)
    envios, form = _contar_envios(s), _form(c)
    r = c.post("/emitir", data={**form, "v_serv": "1,500"})
    assert r.status_code == 400 and not envios and _ficha(r.text) != form["ficha"]
    r = c.post("/emitir", data={**form, "ficha": ""})
    assert r.status_code == 400 and "clique em Emitir de novo" in r.text and not envios
    assert c.post("/emitir", data=form).status_code == 200 and len(envios) == 1


def test_rejeitada_devolve_o_formulario_preenchido(ctx):
    c, banco, s, tmp = ctx
    _preparar(c, banco, tmp)
    _contar_envios(s, lambda u, k: resposta(400, {"erros": [{"codigo": "E99", "descricao": "motivo"}]}))
    r = c.post("/emitir", data=_form(c, descricao="Texto que não pode sumir"))
    assert r.status_code == 400 and "motivo" in r.text and "Texto que não pode sumir" in r.text


def test_emissao_lenta_nao_para_o_servidor(ctx):
    import httpx
    import uvicorn
    c, banco, s, tmp = ctx
    _preparar(c, banco, tmp)
    chegou, soltar = threading.Event(), threading.Event()

    def lento(u, k):
        chegou.set(); soltar.wait(15)
        return _emissao_ok(u, k)
    s.rota("POST", r"/nfse$", lento)
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0)); porta = k.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(c.app, host="127.0.0.1", port=porta, log_level="error"))
    fio = threading.Thread(target=srv.run, daemon=True); fio.start()
    limite = time.time() + 10
    while not srv.started and time.time() < limite:
        time.sleep(.02)
    base = f"http://127.0.0.1:{porta}"
    with httpx.Client(base_url=base, follow_redirects=True, timeout=30) as h:
        r = h.get("/login")
        h.post("/login", data={"login": "admin", "senha": "Senha123", "csrf": _csrf(r.text), "prox": "/notas"})
        form = _form(h)
        emissao = threading.Thread(target=lambda: h.post("/emitir", data=form)); emissao.start()
        try:
            assert chegou.wait(10)
            assert httpx.get(f"{base}/login", timeout=5).status_code == 200     # com a emissão ainda parada
        finally:
            soltar.set(); emissao.join(15); srv.should_exit = True; fio.join(10)


def test_salvar_cadastro_nao_desfaz_a_numeracao(ctx):
    c, banco, _s, tmp = ctx
    e = _preparar(c, banco, tmp)
    form = _form_empresa(c)                                         # tela aberta com próximo = 1
    for _ in range(5):
        banco.reservar_numero(e.id, e.ambiente, "1")               # outras pessoas emitem 5 notas
    c.post("/empresa", data=form)
    assert banco.proximo_numero(e.id, e.ambiente, "1") == 6
    c.post("/empresa", data={**_form_empresa(c), "proximo": "50"})  # mudança de propósito vale e fica registrada
    assert banco.proximo_numero(e.id, e.ambiente, "1") == 50
    assert "numeracao" in [a["acao"] for a in banco.auditoria()]


def test_trocar_o_ambiente_nao_leva_a_numeracao_de_teste(ctx):
    c, banco, _s, tmp = ctx
    e = _preparar(c, banco, tmp)
    banco.definir_proximo_numero(e.id, e.ambiente, "1", 40)
    c.post("/empresa", data=_form_empresa(c, ambiente="producao", confirmo_producao="1"))
    assert banco.empresa(e.id).ambiente == "producao"
    assert banco.proximo_numero(e.id, "producao", "1") == 1


def test_percentual_com_simbolo_e_invalido(ctx):
    c, banco, _s, tmp = ctx
    e = _preparar(c, banco, tmp)
    c.post("/empresa", data=_form_empresa(c, p_tot_sn="7,18%"))
    assert banco.empresa(e.id).p_tot_sn == "7.18"
    r = c.post("/empresa", data=_form_empresa(c, p_tot_sn="sete", razao="NÃO PODE GRAVAR"))
    assert "Nada foi salvo" in r.text and banco.empresa(e.id).razao == "EMPRESA"
    banco.atualizar_empresa(e.id, p_tot_sn="7.18%")               # gravado por uma versão anterior
    assert c.get("/empresa").status_code == c.get("/emitir").status_code == 200


def test_sem_certificado_a_tela_explica_e_o_local_funciona(ctx):
    c, banco, _s, tmp = ctx
    e = _preparar(c, banco, tmp)
    banco.con.execute("DELETE FROM certificados")
    banco.con.execute("UPDATE empresas SET cert_arquivo=''")
    csrf = _csrf(c.get("/empresa").text)
    r = c.post("/notas/sincronizar", data={"csrf": csrf, "ambiente": "producao"})
    assert r.status_code == 200 and "ertificado" in r.text
    nota = banco.inserir_nota(empresa_id=e.id, ambiente=e.ambiente, situacao="autorizada", chave=CHAVE,
                              nfse_xml=_nfse(banco, e))
    assert c.get(f"/notas/{nota}/danfse").content.startswith(b"%PDF")


def _nfse(banco, e):
    from decimal import Decimal

    from nfse_nacional.certificado import Certificado
    from nfse_nacional.servico import DadosNota, Emissor

    from .conftest import CNPJ, SENHA, _pfx
    em = Emissor(banco, e, Certificado.de_bytes(_pfx(CNPJ, SENHA), SENHA), sessao=SessaoFalsa())
    return nfse_de(em.preparar(em.montar_dps(DadosNota(descricao="x", v_serv=Decimal("1")), 1)))


def test_sair_e_trocar_senha_derrubam_o_cookie(ctx):
    c, banco, _s, tmp = ctx
    _preparar(c, banco, tmp)

    def entra(cookie):
        x = TestClient(c.app, base_url="http://testserver", cookies={"nfse_sessao": cookie})
        return x.get("/notas", follow_redirects=False).status_code == 200
    outro = TestClient(c.app, base_url="http://testserver")
    assert _login(outro).status_code == 303
    do_outro, meu = outro.cookies.get("nfse_sessao"), c.cookies.get("nfse_sessao")
    assert entra(do_outro) and entra(meu)
    csrf = _csrf(c.get("/conta").text)
    c.post("/conta", data={"csrf": csrf, "atual": "Senha123", "nova": "Outra456", "nova2": "Outra456"})
    assert not entra(do_outro) and entra(meu)                     # quem trocou a senha continua logado
    c.post("/sair", data={"csrf": _csrf(c.get("/notas").text)})
    assert not entra(meu)


@pytest.mark.parametrize("fora", ["https://exemplo.com/", "//exemplo.com", "/\\exemplo.com", "javascript:alert(1)"])
def test_voltar_so_aceita_caminho_deste_site(ctx, fora):
    c, banco, _s, tmp = ctx
    _preparar(c, banco, tmp)
    r = c.get("/tarefas/x", params={"voltar": fora}, follow_redirects=False)
    assert r.headers["location"] == "/notas"
    ident = c.app.state.tarefas.iniciar("t", "admin", lambda avisar: "fim")
    assert "exemplo.com" not in c.get(f"/fragmentos/tarefa/{ident}", params={"voltar": fora}).text


def test_importar_xml_de_outro_ambiente_mostra_o_motivo(ctx):
    c, banco, _s, tmp = ctx
    e = _preparar(c, banco, tmp)
    csrf = _csrf(c.get("/notas").text)
    r = c.post("/notas/importar", data={"csrf": csrf, "ambiente": "producao"},
               files={"arquivos": ("n.xml", _nfse(banco, e), "text/xml")})
    limite = time.time() + 10
    while "Produção Restrita" not in r.text and time.time() < limite:
        time.sleep(.05); r = c.get(r.url)
    assert "Produção Restrita" in r.text and not banco.notas(e.id, "producao")
