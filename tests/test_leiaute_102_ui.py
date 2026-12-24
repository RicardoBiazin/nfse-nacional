"""CNPJ com letras e leiaute 1.02 no desktop."""
import pytest

pytest.importorskip("PySide6")

from nfse_nacional.banco import Empresa  # noqa: E402

from .conftest import CNPJ, SENHA, _pfx  # noqa: E402
from .test_interface import app, janela  # noqa: E402,F401
from .test_leiaute_102 import ALFA, ALFA2  # noqa: E402


def test_tomador_com_letras_na_emissao(janela):
    a = janela.aba_emitir
    a.t_doc.setText("ab.12c.d34/0001-84"); a.t_nome.setText("CLIENTE"); a.descricao.setPlainText("x")
    a.v_serv.setText("10"); a.p_sn.setText("6")
    d = a._dados()
    assert d.tomador.documento == ALFA2
    assert janela.emissor().montar_dps(d).versao == "1.02"
    a.t_doc.setText("AB.12C.D34/0001-85")
    with pytest.raises(ValueError, match="não confere com o dígito"):
        a._dados()
    a.t_doc.setText("11.444.777/0001-61")
    assert janela.emissor().montar_dps(a._dados()).versao == "1.01"


def test_consulta_automatica_usa_o_cnpj_com_letras(janela, monkeypatch):
    from nfse_nacional import consultas
    from nfse_nacional.interface import aba_emitir
    pedidos = []
    monkeypatch.setattr(consultas, "consultar_cnpj", lambda doc: pedidos.append(doc))
    monkeypatch.setattr(aba_emitir, "em_segundo_plano", lambda f, *_a: f())
    a = janela.aba_emitir
    for digitado in ("ab.12c.d34/0001-84", "AB12CD34000185", "123.456.789-09"):
        a.t_doc.setText(digitado); a.t_nome.setText("")
        a._consultar_cnpj(forcar=False)
    assert pedidos == [ALFA2]


def test_cadastro_guarda_o_leiaute(janela):
    from nfse_nacional.interface.dialogo_empresa import DialogoEmpresa
    d = DialogoEmpresa(janela.banco, janela._empresa_atual(), janela)
    assert d.leiaute.currentData() == ""
    d.leiaute.setCurrentIndex(d.leiaute.findData("1.02"))
    d._salvar()
    e = janela.banco.empresa_por_cnpj(CNPJ)
    assert e.leiaute == "1.02"
    assert DialogoEmpresa(janela.banco, e, janela).leiaute.currentData() == "1.02"


def test_empresa_nova_pelo_certificado_com_letras(janela, tmp_path):
    from nfse_nacional.interface.dialogo_empresa import DialogoEmpresa
    pfx = tmp_path / "alfa.pfx"; pfx.write_bytes(_pfx(ALFA))
    d = DialogoEmpresa(janela.banco, Empresa(cnpj=""), janela)
    d.adicionar_certificado(str(pfx), SENHA)
    assert d.cnpj.text() == ALFA
    e = janela.banco.empresa_por_cnpj(ALFA)
    assert e and janela.banco.certificados(e.id)[0]["documento"] == ALFA


def test_cadastro_recusa_cnpj_com_digito_errado(janela):
    from nfse_nacional.interface.dialogo_empresa import DialogoEmpresa
    d = DialogoEmpresa(janela.banco, Empresa(cnpj=""), janela)
    d.cnpj.setText("12.ABC.345/01DE-36")
    d._salvar()
    assert "não confere" in janela.avisos[-1][1]
    assert janela.banco.empresa_por_cnpj("12ABC34501DE36") is None
