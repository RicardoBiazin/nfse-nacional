"""Aba de notas: lista, sincronização com o ADN, cancelamento, DANFSe, exportação."""
from __future__ import annotations

import dataclasses
import os
from pathlib import Path

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDateEdit, QDialog,
                               QDialogButtonBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QHeaderView, QLabel, QLineEdit,
                               QMessageBox, QPlainTextEdit, QPushButton,
                               QTableWidget, QTableWidgetItem, QVBoxLayout,
                               QWidget)

from .. import exportar
from ..banco import Banco
from ..eventos import MOTIVOS_CANCELAMENTO
from ..servico import Emissor, danfse_local, dados_de_xml
from .comum import em_segundo_plano, moeda, mostrar_erro

COLUNAS = [("Situação", "situacao"), ("Origem", "origem"), ("Nº NFS-e", "numero"),
           ("nDPS", "n_dps"), ("Competência", "d_compet"), ("Tomador / Prestador", "_parte"),
           ("Descrição", "descricao"), ("Valor", "v_serv"), ("ISS", "v_issqn"),
           ("E-mail", "email_enviado"), ("Chave", "chave"), ("Mensagem", "mensagem")]
CORES = {"autorizada": "#1b7f3b", "cancelada": "#9a9a9a", "rejeitada": "#b3261e",
         "indefinida": "#b26a00", "pendente": "#b26a00"}


class DialogoCancelar(QDialog):
    def __init__(self, pai=None):
        super().__init__(pai)
        self.setWindowTitle("Cancelar NFS-e")
        self.motivo = QComboBox()
        for k, v in MOTIVOS_CANCELAMENTO.items():
            self.motivo.addItem(f"{k} - {v}", k)
        self.just = QPlainTextEdit(); self.just.setPlaceholderText("Justificativa (15 a 255 caracteres)")
        f = QFormLayout(self)
        f.addRow("Motivo", self.motivo)
        f.addRow("Justificativa", self.just)
        b = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        b.accepted.connect(self._ok); b.rejected.connect(self.reject)
        f.addRow(b)

    def _ok(self):
        n = len(self.just.toPlainText().strip())
        if not 15 <= n <= 255:
            QMessageBox.warning(self, "Cancelar", f"A justificativa tem {n} caracteres; precisa de 15 a 255.")
            return
        self.accept()


class AbaNotas(QWidget):
    duplicar = Signal(object)          # DadosNota para a aba Emitir
    def __init__(self, banco: Banco, obter_emissor, obter_empresa, pai=None):
        super().__init__(pai)
        self.banco = banco
        self.obter_emissor = obter_emissor      # (silencioso=False) -> Emissor | None
        self.obter_empresa = obter_empresa      # () -> Empresa | None (listar não exige certificado)

        # Consulta é só leitura: por padrão mostra PRODUÇÃO (onde estão as notas reais),
        # independente do ambiente de emissão da empresa.
        self.ambiente = QComboBox()
        self.ambiente.addItem("Produção", "producao")
        self.ambiente.addItem("Produção Restrita", "producao_restrita")
        self.ambiente.currentIndexChanged.connect(self.recarregar)

        hoje = QDate.currentDate()
        self.inicio = QDateEdit(QDate(hoje.year(), 1, 1)); self.inicio.setCalendarPopup(True)
        self.fim = QDateEdit(hoje.addMonths(1)); self.fim.setCalendarPopup(True)
        for d in (self.inicio, self.fim):
            d.setDisplayFormat("dd/MM/yyyy")
            d.dateChanged.connect(self.recarregar)
        self.origem = QComboBox()
        for r, v in (("Todas", ""), ("Emitidas", "emitida"), ("Recebidas", "recebida")):
            self.origem.addItem(r, v)
        self.situacao = QComboBox()
        for r, v in (("Todas", ""), ("Autorizadas", "autorizada"), ("Canceladas", "cancelada"),
                     ("Rejeitadas", "rejeitada"), ("Indefinidas", "indefinida")):
            self.situacao.addItem(r, v)
        self.busca = QLineEdit(); self.busca.setPlaceholderText("buscar nome, descrição, número, chave")
        for w in (self.origem, self.situacao):
            w.currentIndexChanged.connect(self.recarregar)
        self.busca.returnPressed.connect(self.recarregar)

        filtros = QHBoxLayout()
        for rot, w in (("Ambiente", self.ambiente), ("De", self.inicio), ("até", self.fim), ("Origem", self.origem),
                       ("Situação", self.situacao)):
            filtros.addWidget(QLabel(rot)); filtros.addWidget(w)
        filtros.addWidget(self.busca, 1)
        bt_buscar = QPushButton("Buscar")
        bt_buscar.clicked.connect(self.recarregar)
        filtros.addWidget(bt_buscar)

        self.tabela = QTableWidget(0, len(COLUNAS))
        self.tabela.setHorizontalHeaderLabels([c[0] for c in COLUNAS])
        self.tabela.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.tabela.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.tabela.setToolTip("Ctrl/Shift + clique seleciona várias notas; Ctrl+A seleciona todas")
        self.tabela.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.tabela.verticalHeader().setVisible(False)
        self.tabela.horizontalHeader().setSectionResizeMode(6, QHeaderView.ResizeMode.Stretch)
        self.tabela.doubleClicked.connect(lambda _i: self._ver_xml())

        self.status = QLabel("")
        acoes = QHBoxLayout()
        botoes = [("Sincronizar ADN", self._sincronizar), ("Duplicar nota", self._duplicar), ("Reconsultar", self._reconsultar),
                  ("DANFSe (PDF)", self._danfse), ("Enviar por e-mail", self._enviar_email),
                  ("Cancelar NFS-e", self._cancelar),
                  ("Ver XML", self._ver_xml), ("Importar XML/PDF…", self._importar_xml),
                  ("Exportar XLSX", self._exportar_xlsx), ("Exportar XML/PDF…", self._exportar_xmls)]
        self.botoes = {}
        for rot, fn in botoes:
            b = QPushButton(rot); b.clicked.connect(fn); acoes.addWidget(b); self.botoes[rot] = b
        acoes.addStretch(1)

        lay = QVBoxLayout(self)
        lay.addLayout(filtros); lay.addWidget(self.tabela, 1); lay.addLayout(acoes); lay.addWidget(self.status)
        self._linhas = []

    # ------------------------------------------------------------ lista
    def _datas(self):
        return (self.inicio.date().toString("yyyy-MM-dd"), self.fim.date().toString("yyyy-MM-dd"))

    def recarregar(self):
        emp = self.obter_empresa()
        self.tabela.setRowCount(0)
        self._linhas = []
        if not emp:
            return
        ini, fim = self._datas()
        self._linhas = self.banco.notas(emp.id, self.ambiente.currentData(), ini, fim,
                                        self.origem.currentData(), self.situacao.currentData(),
                                        self.busca.text().strip())
        self.tabela.setRowCount(len(self._linhas))
        total = 0
        for i, n in enumerate(self._linhas):
            parte = n["tomador_nome"] if n["origem"] == "emitida" else n["prestador_nome"]
            for j, (_, campo) in enumerate(COLUNAS):
                v = parte if campo == "_parte" else n[campo]
                if campo in ("v_serv", "v_issqn"):
                    v = moeda(v)
                if campo == "d_compet" and v:
                    v = "/".join(reversed(v.split("-")))
                if campo == "email_enviado" and v:
                    v = f"enviado {v[8:10]}/{v[5:7]} {v[11:16]}"
                it = QTableWidgetItem("" if v is None else str(v))
                if campo in ("v_serv", "v_issqn", "numero", "n_dps"):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                if campo == "situacao":
                    it.setForeground(QColor(CORES.get(n["situacao"], "#000")))
                self.tabela.setItem(i, j, it)
            if n["situacao"] == "autorizada" and n["origem"] == "emitida" and n["v_serv"]:
                total += float(n["v_serv"])
        self.tabela.resizeColumnsToContents()
        self.tabela.setColumnWidth(6, 260)
        self.status.setText(f"{len(self._linhas)} nota(s). Emitidas autorizadas no período: R$ {moeda(total)}")

    def mostrar_ambiente(self, ambiente: str):
        """Após emitir, mostra o ambiente onde a nota foi emitida."""
        i = self.ambiente.findData(ambiente)
        if i >= 0 and i != self.ambiente.currentIndex():
            self.ambiente.setCurrentIndex(i)      # dispara recarregar()
        else:
            self.recarregar()

    def _selecionadas(self):
        linhas = sorted({i.row() for i in self.tabela.selectedIndexes()})
        return [self._linhas[i] for i in linhas]

    def _uma(self):
        sel = self._selecionadas()
        if len(sel) != 1:
            QMessageBox.information(self, "Notas", "Selecione uma nota.")
            return None
        return sel[0]

    # ------------------------------------------------------------ ações
    def _emissor(self, exigir_certificado: bool = True):
        """Emissor no ambiente que está sendo visualizado (não no de emissão da empresa).
        Sem exigir certificado serve para o que é local, mesmo com o A1 vencido."""
        em = self.obter_emissor(silencioso=not exigir_certificado)
        amb = self.ambiente.currentData()
        if not em:
            emp = self.obter_empresa() if not exigir_certificado else None
            return Emissor(self.banco, dataclasses.replace(emp, ambiente=amb), None) if emp else None
        if em.empresa.ambiente == amb:
            return em
        return Emissor(self.banco, dataclasses.replace(em.empresa, ambiente=amb), em.cert)

    def _sincronizar(self):
        em = self._emissor()
        if not em:
            return
        b = self.botoes["Sincronizar ADN"]
        b.setEnabled(False); b.setText("Sincronizando…")
        nome_amb = self.ambiente.currentText()
        self.status.setText(f"Consultando o ADN ({nome_amb})…")

        def fim(n):
            b.setEnabled(True); b.setText("Sincronizar ADN")
            self.recarregar()
            texto = f"{n} documento(s) novo(s) baixado(s) do ADN ({nome_amb})."
            if n == 0 and self.ambiente.currentData() == "producao_restrita":
                texto += ("\n\nA Produção Restrita é o ambiente de testes: só tem as notas "
                          "emitidas em teste. Suas notas reais estão em 'Produção'.")
            elif n and not self._linhas:
                texto += "\n\nNenhuma aparece no período filtrado: ajuste as datas."
            if em.falhas:
                texto += "\n\n" + em.resumo_falhas()
            QMessageBox.information(self, "Sincronização", texto)

        def falha(e):
            b.setEnabled(True); b.setText("Sincronizar ADN")
            self.recarregar()
            mostrar_erro(self, e, "Sincronização")
        em_segundo_plano(lambda cb: em.sincronizar(cb), fim, falha, progresso=self.status.setText)

    def _duplicar(self):
        n = self._uma()
        if not n:
            return
        if n["origem"] != "emitida":
            QMessageBox.information(self, "Duplicar", "Só dá para duplicar nota emitida por você.")
            return
        nota = self.banco.nota(n["id"])
        xml = nota["nfse_xml"] or nota["dps_xml"]
        if not xml:
            QMessageBox.information(self, "Duplicar", "Esta nota não tem XML salvo.")
            return
        try:
            self.duplicar.emit(dados_de_xml(xml))
        except Exception as e:      # noqa: BLE001
            mostrar_erro(self, e, "Duplicar")

    def _reconsultar(self):
        n = self._uma()
        em = self._emissor()
        if not (n and em):
            return
        em_segundo_plano(lambda: em.reconsultar(n["id"]),
                         lambda r: (self.recarregar(), QMessageBox.information(
                             self, "Reconsulta", f"Situação: {r.situacao}\n{r.mensagem or ''}")),
                         lambda e: mostrar_erro(self, e, "Reconsulta"))

    def _cancelar(self):
        n = self._uma()
        em = self._emissor()
        if not (n and em):
            return
        if n["origem"] != "emitida" or n["situacao"] != "autorizada":
            QMessageBox.information(self, "Cancelar", "Só notas emitidas e autorizadas podem ser canceladas.")
            return
        if em.empresa.ambiente == "producao" and QMessageBox.question(
                self, "Cancelar", f"Cancelar a NFS-e nº {n['numero']} em PRODUÇÃO? "
                "O cancelamento é definitivo.") != QMessageBox.StandardButton.Yes:
            return
        d = DialogoCancelar(self)
        if d.exec() != QDialog.DialogCode.Accepted:
            return
        motivo, just = d.motivo.currentData(), d.just.toPlainText().strip()
        em_segundo_plano(lambda: em.cancelar(n["id"], motivo, just),
                         lambda _r: (self.recarregar(),
                                     QMessageBox.information(self, "Cancelar", "NFS-e cancelada.")),
                         lambda e: mostrar_erro(self, e, "Cancelamento"))

    def _danfse(self):
        n = self._uma()
        if not n:
            return
        # Nota já guardada não precisa de certificado (nem de internet) para virar PDF.
        guardada = bool(self.banco.nota(n["id"])["nfse_xml"])
        em = None if guardada else self._emissor()
        if not (guardada or em):
            return
        arq, _ = QFileDialog.getSaveFileName(self, "Salvar DANFSe", f"DANFSe_{n['numero'] or n['chave']}.pdf",
                                             "PDF (*.pdf)")
        if not arq:
            return

        def salvar(pdf):
            Path(arq).write_bytes(pdf)
            if hasattr(os, "startfile"):
                os.startfile(arq)          # noqa: S606 - abre no visualizador padrão
        em_segundo_plano(lambda: em.danfse(n["id"]) if em else danfse_local(self.banco, n["id"]),
                         salvar, lambda e: mostrar_erro(self, e, "DANFSe"))

    def _enviar_email(self):
        from ..email_nfse import enviar_nota
        sel = [n for n in self._selecionadas() if n["origem"] == "emitida"]
        if not sel:
            QMessageBox.information(self, "Enviar por e-mail", "Selecione nota(s) emitida(s) por você.")
            return
        emp = self.obter_empresa()
        if not self.banco.config_email(emp.id).configurado:
            QMessageBox.information(self, "Enviar por e-mail",
                                    "Configure o envio primeiro: 'Configurar empresa' > aba E-mail "
                                    "(servidor SMTP, usuário e senha do seu e-mail).")
            return
        if len(sel) == 1:
            n = sel[0]
            tom = self.banco.tomador(n["tomador_doc"]) if n["tomador_doc"] else None
            d = QDialog(self); d.setWindowTitle(f"Enviar NFS-e nº {n['numero'] or '?'}")
            f = QFormLayout(d)
            para = QLineEdit(tom.email if tom else ""); para.setMinimumWidth(380)
            para.setPlaceholderText("um ou mais e-mails, separados por vírgula")
            f.addRow("Para", para)
            f.addRow(QLabel("Anexos: DANFSe (PDF) e XML da NFS-e (e do cancelamento, se houver)."))
            anteriores = self.banco.envios(n["id"])
            if anteriores:
                ult = anteriores[0]
                f.addRow(QLabel(f"Último envio: {ult['quando'].replace('T', ' ')} para {ult['para']} — "
                                + ("ok" if ult["ok"] else f"falhou ({ult['erro']})")))
            bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            bb.button(QDialogButtonBox.StandardButton.Ok).setText("Enviar")
            bb.accepted.connect(d.accept); bb.rejected.connect(d.reject)
            f.addRow(bb)
            if d.exec() != QDialog.DialogCode.Accepted:
                return
            pedidos = [(n, para.text())]
        else:
            if QMessageBox.question(self, "Enviar por e-mail",
                                    f"Enviar {len(sel)} notas, cada uma para o e-mail do tomador "
                                    "cadastrado?") != QMessageBox.StandardButton.Yes:
                return
            pedidos = [(n, None) for n in sel]
        b = self.botoes["Enviar por e-mail"]
        b.setEnabled(False)

        def tarefa(avisar):
            ok, erros = [], []
            for i, (n, para) in enumerate(pedidos, 1):
                avisar(f"Enviando e-mail {i}/{len(pedidos)}: NFS-e nº {n['numero'] or n['id']}")
                try:
                    ok.append(f"nº {n['numero']}: " + ", ".join(enviar_nota(self.banco, n["id"], para)))
                except Exception as erro:      # noqa: BLE001 - segue com as demais
                    erros.append(f"nº {n['numero'] or n['id']}: {erro}")
            return ok, erros

        def fim(r):
            b.setEnabled(True)
            self.recarregar()
            ok, erros = r
            texto = f"{len(ok)} e-mail(s) enviado(s)." + ("\n" + "\n".join(ok[:20]) if ok else "")
            if erros:
                texto += f"\n\n{len(erros)} com erro:\n" + "\n".join(erros[:20])
            self.status.setText(texto.splitlines()[0])
            (QMessageBox.warning if erros else QMessageBox.information)(self, "Enviar por e-mail", texto)

        def falha(e):
            b.setEnabled(True)
            mostrar_erro(self, e, "Enviar por e-mail")
        em_segundo_plano(tarefa, fim, falha, progresso=self.status.setText)

    def _ver_xml(self):
        n = self._uma()
        if not n:
            return
        nota = self.banco.nota(n["id"])
        xml = nota["nfse_xml"] or nota["dps_xml"]
        if not xml:
            return
        from lxml import etree
        try:
            texto = etree.tostring(etree.fromstring(xml), pretty_print=True, encoding="unicode")
        except Exception:      # noqa: BLE001
            texto = xml.decode("utf-8", "replace")
        dlg = QDialog(self); dlg.setWindowTitle(f"XML — {n['chave'] or n['id_dps']}"); dlg.resize(900, 650)
        ed = QPlainTextEdit(texto); ed.setReadOnly(True)
        QVBoxLayout(dlg).addWidget(ed)
        dlg.exec()

    def _importar_xml(self):
        caixa = QMessageBox(QMessageBox.Icon.Question, "Importar XML/PDF",
                            "Importar notas a partir de arquivos XML, PDF (DANFSe) ou ZIP.\n\n"
                            "XML entra direto. Do PDF o app lê a chave de acesso e baixa o XML "
                            "oficial da Sefin (precisa de internet).", parent=self)
        b_arq = caixa.addButton("Escolher arquivos…", QMessageBox.ButtonRole.AcceptRole)
        b_pasta = caixa.addButton("Pasta inteira…", QMessageBox.ButtonRole.AcceptRole)
        caixa.addButton(QMessageBox.StandardButton.Cancel)
        caixa.exec()
        if caixa.clickedButton() is b_arq:
            caminhos, _ = QFileDialog.getOpenFileNames(
                self, "Importar NFS-e", "", "NFS-e (*.xml *.pdf *.zip);;XML (*.xml);;PDF (*.pdf);;ZIP (*.zip)")
        elif caixa.clickedButton() is b_pasta:
            pasta = QFileDialog.getExistingDirectory(self, "Pasta com XML/PDF (inclui subpastas)")
            caminhos = [pasta] if pasta else []
        else:
            return
        if not caminhos:
            return
        em = self._emissor(exigir_certificado=False)      # XML é local; só PDF busca na Sefin
        if not em:
            return
        b = self.botoes["Importar XML/PDF…"]
        b.setEnabled(False)

        def fim(resumo):
            b.setEnabled(True)
            self.recarregar()
            texto = str(resumo)
            if resumo.erros:
                texto += "\n\n" + "\n".join(resumo.erros[:30])
            QMessageBox.information(self, "Importar XML/PDF", texto)

        def falha(e):
            b.setEnabled(True)
            mostrar_erro(self, e, "Importar")
        em_segundo_plano(lambda cb: em.importar_arquivos(caminhos, cb), fim, falha,
                         progresso=self.status.setText)

    def _exportar_xlsx(self):
        if not self._linhas:
            return
        ini, fim = self._datas()
        arq, _ = QFileDialog.getSaveFileName(self, "Exportar planilha", f"NFSe_{ini}_{fim}.xlsx", "Excel (*.xlsx)")
        if arq:
            exportar.exportar_xlsx(self._linhas, arq)
            self.status.setText(f"Planilha salva em {arq}")

    def _exportar_xmls(self):
        sel = self._selecionadas()
        alvo = sel or self._linhas
        if not alvo:
            return
        d = QDialog(self)
        d.setWindowTitle("Exportar XML/PDF")
        lay = QVBoxLayout(d)
        lay.addWidget(QLabel(f"{len(sel)} nota(s) selecionada(s)." if sel else
                             f"Nenhuma nota selecionada: serão exportadas as {len(alvo)} listadas.\n"
                             "(Ctrl/Shift + clique para escolher; Ctrl+A para todas.)"))
        c_xml = QCheckBox("XML da NFS-e (e eventos de cancelamento)"); c_xml.setChecked(True)
        c_pdf = QCheckBox("PDF do DANFSe"); c_pdf.setChecked(True)
        lay.addWidget(c_xml); lay.addWidget(c_pdf)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(d.accept); bb.rejected.connect(d.reject)
        lay.addWidget(bb)
        if d.exec() != QDialog.DialogCode.Accepted or not (c_xml.isChecked() or c_pdf.isChecked()):
            return
        pasta = QFileDialog.getExistingDirectory(self, "Pasta de destino")
        if not pasta:
            return
        ids = [x["id"] for x in alvo]
        xml, pdf = c_xml.isChecked(), c_pdf.isChecked()

        def fim(r):
            n_xml, n_pdf, erros = r
            texto = f"{n_xml} XML e {n_pdf} PDF salvos em\n{pasta}"
            if erros:
                texto += "\n\n" + "\n".join(erros[:30])
            self.status.setText(texto.splitlines()[0])
            QMessageBox.information(self, "Exportar XML/PDF", texto)
            if hasattr(os, "startfile"):
                os.startfile(pasta)          # noqa: S606 - abre a pasta no Explorer
        em_segundo_plano(lambda cb: exportar.exportar_notas(self.banco, ids, pasta, xml, pdf, cb),
                         fim, lambda e: mostrar_erro(self, e, "Exportar"), progresso=self.status.setText)
