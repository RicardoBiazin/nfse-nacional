"""Defeitos achados na revisão da 0.9.10 (23/12/2026) e corrigidos na 0.9.11: desktop e CLI."""
import json
from decimal import Decimal

import pytest

pytest.importorskip("PySide6")

from nfse_nacional import cli  # noqa: E402
from nfse_nacional.banco import Tomador  # noqa: E402
from nfse_nacional.dps import TributosFederais  # noqa: E402
from nfse_nacional.servico import DadosNota  # noqa: E402

from .conftest import CNPJ, SENHA  # noqa: E402
from .test_cli import cofre_falso  # noqa: E402,F401
from .test_interface import app, janela  # noqa: E402,F401
from .test_servico import CHAVE, nfse_de  # noqa: E402


def _nota(**kw):
    kw.setdefault("tomador", Tomador(documento="11444777000161", nome="CLIENTE"))
    return DadosNota(descricao="x", v_serv=Decimal("10"), **kw)


def test_confirmacao_mostra_o_valor_que_sera_emitido(janela, monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    perguntas = []
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *a, **k: perguntas.append(a[2]) or QMessageBox.StandardButton.No)
    a = janela.aba_emitir
    a.descricao.setPlainText("x"); a.v_serv.setText("1.500"); a.v_desc.setText("100"); a.p_sn.setText("6")
    a._emitir()
    assert "R$ 1.500,00 (desconto de R$ 100,00)" in perguntas[0]
    assert a._dados().v_serv == 1500


def test_percentual_estragado_no_cadastro_nao_impede_abrir(janela):
    from nfse_nacional.interface.janela import Janela
    janela.banco.atualizar_empresa(janela._empresa_atual().id, p_tot_sn="7.18%")
    outra = Janela(janela.banco)
    assert outra.aba_emitir.p_sn.text() == "7.18%"
    outra.deleteLater()


def test_duplicar_nota_sem_tomador_limpa_o_cliente_anterior(janela):
    a = janela.aba_emitir
    janela._duplicar(_nota())
    assert a.t_nome.text() == "CLIENTE"
    janela._duplicar(_nota(tomador=None))
    assert a.t_doc.text() == a.t_nome.text() == "" and a._dados().tomador is None


def test_duplicar_com_iss_retido_mantem_a_aliquota(janela):
    janela._duplicar(_nota(p_aliq=Decimal("3.50"), tp_ret_issqn="2"))
    a = janela.aba_emitir
    assert a.p_aliq.text() == "3,50" and a.ret.currentData() == "2"


def test_duplicar_avisa_o_que_a_tela_nao_copia(janela):
    janela._duplicar(_nota(trib_fed=TributosFederais(v_ret_irrf=Decimal("1.50"))))
    assert "IRRF retido de R$ 1,50" in janela.avisos[-1][1]


def _dialogo(janela):
    from nfse_nacional.interface.dialogo_empresa import DialogoEmpresa
    return DialogoEmpresa(janela.banco, janela._empresa_atual(), janela)


def test_dialogo_nao_leva_a_numeracao_de_teste_para_producao(janela):
    e, b = janela._empresa_atual(), janela.banco
    b.definir_proximo_numero(e.id, "producao_restrita", "1", 40)
    d = _dialogo(janela)
    assert d.proximo.value() == 40
    d.ambiente.setCurrentIndex(d.ambiente.findData("producao"))
    assert d.proximo.value() == 1
    d._salvar()
    assert b.proximo_numero(e.id, "producao", "1") == 1 and b.proximo_numero(e.id, "producao_restrita", "1") == 40


def test_dialogo_aberto_enquanto_se_emite_nao_regride_o_numero(janela):
    e, b = janela._empresa_atual(), janela.banco
    d = _dialogo(janela)
    for _ in range(3):
        b.reservar_numero(e.id, e.ambiente, "1")
    d._salvar()
    assert b.proximo_numero(e.id, e.ambiente, "1") == 4
    d = _dialogo(janela); d.proximo.setValue(30); d._salvar()     # mudado de propósito
    assert b.proximo_numero(e.id, e.ambiente, "1") == 30


def test_dialogo_recusa_percentual_invalido_e_nao_salva(janela):
    d = _dialogo(janela)
    d.p_sn.setText("sete"); d.razao.setText("NÃO GRAVAR"); d._salvar()
    assert "Tributos aprox. Simples" in janela.avisos[-1][1]
    assert janela.banco.empresa(d.e.id).razao == "EMPRESA TESTE"


def test_certificado_vencido_nao_impede_importar_nem_danfse(janela, tmp_path):
    em = janela.emissor()
    xml = nfse_de(em.preparar(em.montar_dps(_nota(), 1)))
    janela.banco.con.execute("UPDATE certificados SET arquivo='nao_existe.pfx'")
    janela.banco.con.execute("UPDATE empresas SET cert_arquivo=''")
    janela._emissor = None
    n = janela.aba_notas
    n.ambiente.setCurrentIndex(n.ambiente.findData("producao_restrita"))
    local = n._emissor(exigir_certificado=False)
    assert local is not None and local.cert is None
    arq = tmp_path / "n.xml"; arq.write_bytes(xml)
    assert local.importar_arquivos([arq]).importados == 1
    assert janela.banco.nota_por_chave(CHAVE)["ambiente"] == "producao_restrita"


def test_cli_recusa_valor_ambiguo_e_percentual_invalido(tmp_path, pfx_bytes, capsys):
    pfx = tmp_path / "c.pfx"; pfx.write_bytes(pfx_bytes)
    db = str(tmp_path / "cli.db")
    cli.main(["--banco", db, "empresa-importar", "--pfx", str(pfx), "--senha", SENHA])
    with pytest.raises(SystemExit, match="Tributos aprox"):
        cli.main(["--banco", db, "empresa-config", CNPJ, "p_tot_sn=sete"])
    assert cli.main(["--banco", db, "empresa-config", CNPJ, "c_mun=4115200", "op_simp_nac=3",
                     "reg_ap_trib_sn=1", "c_trib_nac=010701", "p_tot_sn=6,5%"]) == 0
    nota, saida = tmp_path / "n.json", tmp_path / "dps.xml"
    nota.write_text(json.dumps({"descricao": "x", "v_serv": "1.500"}), encoding="utf-8")
    with pytest.raises(SystemExit, match="ambíguo"):
        cli.main(["--banco", db, "simular", CNPJ, str(nota)])
    nota.write_text(json.dumps({"descricao": "x", "v_serv": 1500.5}), encoding="utf-8")
    assert cli.main(["--banco", db, "simular", CNPJ, str(nota), "--saida", str(saida)]) == 0
    assert "<vServ>1500.50</vServ>" in saida.read_text(encoding="utf-8")
