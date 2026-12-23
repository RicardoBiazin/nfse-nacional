"""Aba de emissão de NFS-e."""
from __future__ import annotations

import datetime as dt

from PySide6.QtCore import QDate, Qt, Signal
from PySide6.QtWidgets import (QCheckBox, QComboBox, QCompleter, QDateEdit,
                               QFileDialog, QFormLayout, QGridLayout, QGroupBox,
                               QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                               QPlainTextEdit, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from ..banco import Banco, Tomador
from ..dps import so_digitos
from ..servico import DadosNota, Emissor, dados_de_xml, perdas_ao_duplicar
from ..valores import ler_percentual, ler_valor
from .comum import CampoCodigo, em_segundo_plano, moeda, mostrar_erro

# "3 - Retido pelo intermediário" fica de fora: a tela não tem os dados do intermediário.
RETENCAO = [("1", "Não retido"), ("2", "Retido pelo tomador")]
TRIB_ISSQN = [("1", "Operação tributável"), ("2", "Imunidade"), ("3", "Exportação de serviço"),
              ("4", "Não incidência")]


def _doc_fmt(d: str) -> str:
    if len(d) == 14:
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if len(d) == 11:
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return d


def _combo(opcoes):
    c = QComboBox()
    for v, r in opcoes:
        c.addItem(r, v)
    return c


class AbaEmitir(QWidget):
    emitida = Signal()

    def __init__(self, banco: Banco, obter_emissor, pai=None):
        super().__init__(pai)
        self.banco = banco
        self.obter_emissor = obter_emissor          # () -> Emissor | None
        self.obter_empresa = None                   # () -> Empresa | None (definido pela janela)
        self._empresa_atual = None

        # ---- tomador
        g_tom = QGroupBox("Tomador")
        caixa_tom = QVBoxLayout(g_tom)
        self.busca_tom = QComboBox()
        self.busca_tom.setEditable(True)
        self.busca_tom.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.busca_tom.lineEdit().setPlaceholderText("Buscar tomador já usado: digite parte do nome ou do CPF/CNPJ")
        self.busca_tom.activated.connect(self._escolher_tomador)
        self.bt_repetir = QPushButton("Repetir última nota deste tomador")
        self.bt_repetir.setToolTip("Preenche serviço, valor e tributação com a última nota "
                                   "autorizada emitida para o tomador selecionado")
        self.bt_repetir.clicked.connect(self._repetir_ultima)
        linha_busca = QHBoxLayout()
        linha_busca.addWidget(QLabel("Buscar"))
        linha_busca.addWidget(self.busca_tom, 1)
        linha_busca.addWidget(self.bt_repetir)
        caixa_tom.addLayout(linha_busca)
        grid = QGridLayout()
        caixa_tom.addLayout(grid)
        self.t_doc = QLineEdit(); self.t_doc.setPlaceholderText("CPF ou CNPJ (vazio = sem tomador)")
        self.t_doc.editingFinished.connect(self._carregar_tomador)
        self.bt_cnpj = QPushButton("Consultar CNPJ")
        self.bt_cnpj.setToolTip("Busca razão social, endereço, telefone e e-mail na base pública "
                                "da Receita Federal (só CNPJ; CPF não tem consulta pública)")
        self.bt_cnpj.clicked.connect(lambda: self._consultar_cnpj(forcar=True))
        linha_doc = QHBoxLayout(); linha_doc.setContentsMargins(0, 0, 0, 0)
        linha_doc.addWidget(self.t_doc, 1); linha_doc.addWidget(self.bt_cnpj)
        caixa_doc = QWidget(); caixa_doc.setLayout(linha_doc)
        self.t_nome = QLineEdit()
        self.t_im = QLineEdit()
        self.t_email = QLineEdit()
        self.t_fone = QLineEdit()
        self.t_cmun = CampoCodigo("municipio", 7); self.t_cmun.setPlaceholderText("IBGE ou nome da cidade")
        self.t_cep = QLineEdit(); self.t_cep.setPlaceholderText("digite o CEP: o endereço vem sozinho")
        self.t_cep.editingFinished.connect(self._consultar_cep)
        self._cep_consultado = ""
        self.t_lgr = QLineEdit()
        self.t_nro = QLineEdit()
        self.t_cpl = QLineEdit()
        self.t_bairro = QLineEdit()
        campos = [("CPF/CNPJ", caixa_doc), ("Nome / razão social", self.t_nome),
                  ("Inscr. municipal", self.t_im), ("E-mail", self.t_email),
                  ("Telefone", self.t_fone), ("Município (IBGE)", self.t_cmun),
                  ("CEP", self.t_cep), ("Logradouro", self.t_lgr), ("Número", self.t_nro),
                  ("Complemento", self.t_cpl), ("Bairro", self.t_bairro)]
        for i, (rot, w) in enumerate(campos):
            grid.addWidget(QLabel(rot), i // 2, (i % 2) * 2)
            grid.addWidget(w, i // 2, (i % 2) * 2 + 1)
        self._atualizar_completer()

        # ---- serviço
        g_serv = QGroupBox("Serviço")
        f = QFormLayout(g_serv)
        self.descricao = QPlainTextEdit(); self.descricao.setFixedHeight(80)
        self.c_trib_nac = CampoCodigo("servico", 6); self.c_trib_nac.setPlaceholderText("padrão da empresa — digite código ou parte da descrição")
        self.c_trib_mun = QLineEdit(); self.c_trib_mun.setPlaceholderText("padrão da empresa")
        self.c_nbs = CampoCodigo("nbs", 9); self.c_nbs.setPlaceholderText("padrão da empresa — digite código ou parte da descrição")
        self.c_loc = CampoCodigo("municipio", 7); self.c_loc.setPlaceholderText("padrão: município da empresa — IBGE ou nome da cidade")
        self.compet = QDateEdit(QDate.currentDate()); self.compet.setCalendarPopup(True)
        self.compet.setDisplayFormat("dd/MM/yyyy")
        self.info = QLineEdit()
        f.addRow("Descrição", self.descricao)
        f.addRow("Competência", self.compet)
        f.addRow("Cód. tributação nacional", self.c_trib_nac)
        f.addRow("Cód. tributação municipal", self.c_trib_mun)
        f.addRow("NBS", self.c_nbs)
        f.addRow("Local da prestação", self.c_loc)
        f.addRow("Informações complementares", self.info)

        # ---- valores
        g_val = QGroupBox("Valores e ISSQN")
        f = QFormLayout(g_val)
        self.v_serv = QLineEdit(); self.v_serv.setPlaceholderText("0,00")
        self.v_desc = QLineEdit(); self.v_desc.setPlaceholderText("desconto incondicionado")
        self.trib = _combo(TRIB_ISSQN)
        self.ret = _combo(RETENCAO)
        self.p_aliq = QLineEdit(); self.p_aliq.setPlaceholderText("vazio = automático pela regra")
        self._empresa_atual = None
        self.trib.currentIndexChanged.connect(self._regra_aliquota)
        self.ret.currentIndexChanged.connect(self._regra_aliquota)
        self.ibs = QCheckBox("Enviar grupo IBS/CBS configurado na empresa"); self.ibs.setChecked(True)
        f.addRow("Valor do serviço (R$)", self.v_serv)
        f.addRow("Desconto incondicionado", self.v_desc)
        f.addRow("Tributação do ISSQN", self.trib)
        f.addRow("Retenção do ISSQN", self.ret)
        f.addRow("Alíquota ISS (%)", self.p_aliq)
        self.p_sn = QLineEdit()
        self.p_sn.setToolTip("Percentual aproximado dos tributos do Simples Nacional (Lei 12.741), "
                             "a alíquota efetiva do mês. O valor usado na emissão vira o novo "
                             "padrão da empresa.")
        self.rot_sn = QLabel("Tributos aprox. Simples (%)")
        f.addRow(self.rot_sn, self.p_sn)
        f.addRow("", self.ibs)

        bt_validar = QPushButton("Validar e salvar XML (não envia)")
        bt_validar.clicked.connect(self._simular)
        self.bt_emitir = QPushButton("Emitir NFS-e")
        self.bt_emitir.setDefault(True)
        # Fonte e tamanho sem folha de estilo: com stylesheet o botão ignorava a paleta do tema.
        fonte = self.bt_emitir.font(); fonte.setBold(True); self.bt_emitir.setFont(fonte)
        self.bt_emitir.setMinimumSize(150, 32)
        self.bt_emitir.clicked.connect(self._emitir)
        self.enviar_email = QCheckBox("Enviar por e-mail ao tomador")
        self.enviar_email.setToolTip("Depois de autorizada, manda DANFSe (PDF) e XML para o "
                                     "e-mail do tomador, pelo SMTP configurado na empresa")
        bt_limpar = QPushButton("Limpar")
        bt_limpar.clicked.connect(self.limpar)
        botoes = QHBoxLayout()
        botoes.addWidget(bt_limpar); botoes.addStretch(1)
        botoes.addWidget(self.enviar_email)
        botoes.addWidget(bt_validar); botoes.addWidget(self.bt_emitir)

        conteudo = QWidget()
        lay = QVBoxLayout(conteudo)
        lay.addWidget(g_tom); lay.addWidget(g_serv); lay.addWidget(g_val); lay.addStretch(1)
        rolagem = QScrollArea(); rolagem.setWidgetResizable(True); rolagem.setWidget(conteudo)
        principal = QVBoxLayout(self)
        principal.addWidget(rolagem); principal.addLayout(botoes)

    # ------------------------------------------------------------ tomador
    def _atualizar_completer(self):
        """Recarrega a lista de tomadores (busca por qualquer parte do nome ou documento)."""
        texto = self.busca_tom.currentText()
        self.busca_tom.blockSignals(True)
        self.busca_tom.clear()
        e = self.obter_empresa() if self.obter_empresa else self._empresa_atual
        for t in (self.banco.tomadores(empresa_id=e.id) if e else []):
            self.busca_tom.addItem(f"{t.nome} — {_doc_fmt(t.documento)}", t.documento)
        self.busca_tom.setCurrentIndex(-1)
        self.busca_tom.setEditText(texto)
        self.busca_tom.blockSignals(False)
        comp = self.busca_tom.completer()
        comp.setFilterMode(Qt.MatchFlag.MatchContains)
        comp.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        comp.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)

    def showEvent(self, evento):
        self._atualizar_completer()          # pega tomadores vindos da sincronização
        super().showEvent(evento)

    def _escolher_tomador(self, indice: int):
        doc = self.busca_tom.itemData(indice)
        if doc:
            self.t_doc.setText(doc)
            self._carregar_tomador()

    def _repetir_ultima(self):
        doc = so_digitos(self.t_doc.text())
        em = self.obter_emissor()
        if not em:
            return
        if not doc:
            QMessageBox.information(self, "Repetir nota", "Escolha um tomador primeiro.")
            return
        nota = self.banco.ultima_nota_do_tomador(em.empresa.id, doc)
        if not nota:
            QMessageBox.information(self, "Repetir nota",
                                    "Não há nota autorizada emitida para este tomador. "
                                    "Sincronize o ADN na aba Notas para trazer as do portal.")
            return
        self.carregar(dados_de_xml(nota["nfse_xml"] or nota["dps_xml"]))

    def carregar(self, d: DadosNota):
        """Preenche o formulário com os dados de uma nota existente (competência = hoje).
        Nota sem tomador limpa os campos: o cliente que estava na tela não pode sobrar."""
        t = d.tomador or Tomador(documento="")
        for w, v in ((self.t_doc, t.documento), (self.t_nome, t.nome), (self.t_im, t.im),
                     (self.t_email, t.email), (self.t_fone, t.fone), (self.t_cmun, t.c_mun),
                     (self.t_cep, t.cep), (self.t_lgr, t.logradouro), (self.t_nro, t.numero),
                     (self.t_cpl, t.complemento), (self.t_bairro, t.bairro)):
            w.setText(v or "")
        self._cep_consultado = so_digitos(t.cep)
        self.busca_tom.setCurrentIndex(-1)
        self.busca_tom.setEditText("")
        self.descricao.setPlainText(d.descricao)
        self.c_trib_nac.setText(d.c_trib_nac)
        self.c_trib_mun.setText(d.c_trib_mun)
        self.c_nbs.setText(d.c_nbs)
        self.c_loc.setText(d.c_loc_prestacao)
        self.info.setText(d.info_complementar)
        self.v_serv.setText(moeda(d.v_serv))
        self.v_desc.setText(moeda(d.v_desc_incond) if d.v_desc_incond else "")
        # Tributação e retenção antes da alíquota: a regra limpa o campo quando ela é proibida.
        self.trib.setCurrentIndex(max(self.trib.findData(d.trib_issqn), 0))
        self.ret.setCurrentIndex(max(self.ret.findData(d.tp_ret_issqn), 0))
        self.p_aliq.setText(moeda(d.p_aliq) if d.p_aliq is not None else "")
        self._regra_aliquota()
        self.compet.setDate(QDate.currentDate())
        fora = perdas_ao_duplicar(d)
        if fora:
            QMessageBox.warning(
                self, "Duplicar nota",
                "A nota original tem dados que esta tela não preenche. A nota nova sairá SEM:\n\n• "
                + "\n• ".join(fora) + "\n\nSe algum deles for necessário, emita pelo portal nacional.")

    def _carregar_tomador(self):
        t = self.banco.tomador(so_digitos(self.t_doc.text()))
        if not t:
            self._consultar_cnpj(forcar=False)
            return
        self._cep_consultado = so_digitos(t.cep)
        for w, v in ((self.t_nome, t.nome), (self.t_im, t.im), (self.t_email, t.email),
                     (self.t_fone, t.fone), (self.t_cmun, t.c_mun), (self.t_cep, t.cep),
                     (self.t_lgr, t.logradouro), (self.t_nro, t.numero),
                     (self.t_cpl, t.complemento), (self.t_bairro, t.bairro)):
            w.setText(v)

    def _consultar_cnpj(self, forcar: bool):
        """Preenche o tomador com o cadastro público do CNPJ (Receita Federal).
        Automático só para CNPJ novo com nome vazio; o botão sempre consulta."""
        from ..consultas import cnpj_valido, consultar_cnpj
        doc = so_digitos(self.t_doc.text())
        if len(doc) != 14:
            if forcar:
                QMessageBox.information(self, "Consultar CNPJ",
                                        "Digite um CNPJ (14 dígitos). CPF não tem consulta pública.")
            return
        if not forcar and (self.t_nome.text().strip() or not cnpj_valido(doc)):
            return
        self.bt_cnpj.setEnabled(False); self.bt_cnpj.setText("Consultando…")

        def pronto(c):
            self.bt_cnpj.setEnabled(True); self.bt_cnpj.setText("Consultar CNPJ")
            if so_digitos(self.t_doc.text()) != doc:
                return                          # usuário trocou o documento no meio
            end = c.endereco
            for w, v in ((self.t_nome, c.nome), (self.t_email, c.email), (self.t_fone, c.fone),
                         (self.t_cep, end.cep), (self.t_lgr, end.logradouro), (self.t_nro, c.numero),
                         (self.t_cpl, end.complemento), (self.t_bairro, end.bairro),
                         (self.t_cmun, end.c_mun)):
                if v:
                    w.setText(v)
            self._cep_consultado = end.cep
            if c.situacao and c.situacao != "ATIVA":
                QMessageBox.warning(self, "Consultar CNPJ",
                                    f"Situação cadastral na Receita: {c.situacao}.")

        def falha(erro):
            self.bt_cnpj.setEnabled(True); self.bt_cnpj.setText("Consultar CNPJ")
            if forcar:
                mostrar_erro(self, erro, "Consultar CNPJ")
        em_segundo_plano(lambda: consultar_cnpj(doc), pronto, falha)

    def _consultar_cep(self):
        """CEP novo -> logradouro, bairro e município (IBGE). O número fica com o usuário."""
        from ..consultas import consultar_cep
        cep = so_digitos(self.t_cep.text())
        if len(cep) != 8 or cep == self._cep_consultado:
            return
        self._cep_consultado = cep

        def pronto(end):
            if so_digitos(self.t_cep.text()) != cep:
                return
            for w, v in ((self.t_lgr, end.logradouro), (self.t_bairro, end.bairro),
                         (self.t_cmun, end.c_mun)):
                if v:
                    w.setText(v)
            (self.t_nro if end.logradouro else self.t_lgr).setFocus()

        def falha(erro):
            self._cep_consultado = ""
            mostrar_erro(self, erro, "Consultar CEP")
        em_segundo_plano(lambda: consultar_cep(cep), pronto, falha)

    def _regra_aliquota(self, *_):
        """Trava o campo quando a RN proíbe pAliq (ex.: Simples Nacional sem retenção)."""
        from .. import regras
        e = self._empresa_atual
        if not e:
            return
        conv = None if e.convenio_ativo is None else bool(e.convenio_ativo)
        exig = regras.aliquota_exigida(e.op_simp_nac, e.reg_ap_trib_sn, e.reg_esp_trib,
                                       self.trib.currentData(), self.ret.currentData(), conv)
        if exig == regras.PROIBIDA:
            self.p_aliq.clear()
            self.p_aliq.setEnabled(False)
            self.p_aliq.setPlaceholderText("não se informa nesta situação (o ISS é apurado pelo regime da empresa)")
        else:
            self.p_aliq.setEnabled(True)
            self.p_aliq.setPlaceholderText(
                "obrigatória: informe a alíquota do ISS (máx. 5%)" if exig == regras.OBRIGATORIA
                else "vazio = automático pela regra")

    def preencher_padroes(self, emissor: Emissor | None):
        e = emissor.empresa if emissor else None
        self._empresa_atual = e
        self._regra_aliquota()
        sn = bool(e and e.op_simp_nac == "3")
        self.p_sn.setVisible(sn); self.rot_sn.setVisible(sn)
        if sn:
            self.p_sn.setText(moeda(e.p_tot_sn or "0"))
        self.c_trib_nac.definir_padrao(e.c_trib_nac if e else "")
        self.c_nbs.definir_padrao(e.c_nbs if e else "")
        self.c_loc.definir_padrao(e.c_mun if e else "")
        cfg = self.banco.config_email(e.id) if e and e.id else None
        self.enviar_email.setEnabled(bool(cfg and cfg.configurado))
        self.enviar_email.setChecked(bool(cfg and cfg.configurado and cfg.enviar_auto))
        if not (cfg and cfg.configurado):
            self.enviar_email.setToolTip("Configure o SMTP em 'Configurar empresa' > E-mail")
        if emissor and not self.descricao.toPlainText().strip():
            self.descricao.setPlainText(emissor.empresa.descricao_padrao)

    def limpar(self):
        self.busca_tom.setCurrentIndex(-1)
        self.busca_tom.setEditText("")
        for w in (self.t_doc, self.t_nome, self.t_im, self.t_email, self.t_fone, self.t_cmun,
                  self.t_cep, self.t_lgr, self.t_nro, self.t_cpl, self.t_bairro, self.c_trib_nac,
                  self.c_trib_mun, self.c_nbs, self.c_loc, self.info, self.v_serv, self.v_desc,
                  self.p_aliq):
            w.clear()
        self._cep_consultado = ""
        self.descricao.clear()
        self.trib.setCurrentIndex(0); self.ret.setCurrentIndex(0)
        self.compet.setDate(QDate.currentDate())
        self.preencher_padroes(self.obter_emissor())

    # ------------------------------------------------------------ dados
    def _dados(self) -> DadosNota:
        tomador = None
        doc = so_digitos(self.t_doc.text())
        if doc:
            if len(doc) not in (11, 14):
                raise ValueError("CPF/CNPJ do tomador inválido.")
            if not self.t_nome.text().strip():
                raise ValueError("Informe o nome do tomador.")
            end = [self.t_cmun, self.t_cep, self.t_lgr, self.t_bairro]
            if any(w.text().strip() for w in end + [self.t_nro, self.t_cpl]) and \
                    not all(w.text().strip() for w in end):
                raise ValueError("Endereço do tomador incompleto: município (IBGE), CEP, "
                                 "logradouro e bairro são obrigatórios (ou deixe todos vazios).")
            tomador = Tomador(
                documento=doc, nome=self.t_nome.text().strip(), im=self.t_im.text().strip(),
                email=self.t_email.text().strip(), fone=self.t_fone.text().strip(),
                c_mun=so_digitos(self.t_cmun.text()), cep=so_digitos(self.t_cep.text()),
                logradouro=self.t_lgr.text().strip(), numero=self.t_nro.text().strip(),
                complemento=self.t_cpl.text().strip(), bairro=self.t_bairro.text().strip())
        v = ler_valor(self.v_serv.text())
        if v is None:
            raise ValueError("Informe o valor do serviço.")
        descricao = self.descricao.toPlainText().strip()
        if not descricao:
            raise ValueError("Informe a descrição do serviço.")
        q = self.compet.date()
        p_aliq = ler_percentual(self.p_aliq.text(), "Alíquota ISS")
        return DadosNota(
            descricao=descricao, v_serv=v, tomador=tomador,
            d_compet=dt.date(q.year(), q.month(), q.day()),
            c_trib_nac=so_digitos(self.c_trib_nac.text()),
            c_trib_mun=so_digitos(self.c_trib_mun.text()),
            c_nbs=so_digitos(self.c_nbs.text()), c_loc_prestacao=so_digitos(self.c_loc.text()),
            p_aliq=p_aliq, usar_aliquota_padrao=p_aliq is None,
            tp_ret_issqn=self.ret.currentData(), trib_issqn=self.trib.currentData(),
            v_desc_incond=ler_valor(self.v_desc.text()),
            info_complementar=self.info.text().strip(), incluir_ibscbs=self.ibs.isChecked(),
            p_tot_trib_sn=(ler_percentual(self.p_sn.text(), "Tributos aprox. Simples")
                           if not self.p_sn.isHidden() else None))

    def _simular(self):
        em = self.obter_emissor()
        if not em:
            return
        try:
            d = self._dados()
            n = self.banco.proximo_numero(em.empresa.id, em.empresa.ambiente, em.empresa.serie)
            xml = em.preparar(em.montar_dps(d, n))
        except Exception as erro:      # noqa: BLE001
            mostrar_erro(self, erro, "Validação")
            return
        arq, _ = QFileDialog.getSaveFileName(self, "Salvar DPS assinada", f"DPS_{n}.xml", "XML (*.xml)")
        if arq:
            with open(arq, "wb") as f:
                f.write(xml)
        QMessageBox.information(self, "Validação", "DPS válida no schema oficial e assinada.\n"
                                "Nada foi enviado.")

    def _emitir(self):
        em = self.obter_emissor()
        if not em:
            return
        try:
            d = self._dados()
        except Exception as erro:      # noqa: BLE001
            mostrar_erro(self, erro, "Emissão")
            return
        producao = em.empresa.ambiente == "producao"
        # O valor lido, não o digitado: é aqui que a pessoa percebe um engano de vírgula.
        texto = (f"Emitir NFS-e de R$ {moeda(d.v_serv)}"
                 + (f" (desconto de R$ {moeda(d.v_desc_incond)})" if d.v_desc_incond else "")
                 + f" para {d.tomador.nome if d.tomador else 'tomador não identificado'}?")
        if producao:
            texto += "\n\nAMBIENTE DE PRODUÇÃO: a nota terá valor fiscal."
        if QMessageBox.question(self, "Emitir", texto) != QMessageBox.StandardButton.Yes:
            return
        mandar_email = self.enviar_email.isEnabled() and self.enviar_email.isChecked()
        self.bt_emitir.setEnabled(False)
        self.bt_emitir.setText("Enviando…")

        def fim(r):
            self.bt_emitir.setEnabled(True); self.bt_emitir.setText("Emitir NFS-e")
            self._atualizar_completer()
            self.emitida.emit()
            if r.situacao == "autorizada":
                if d.p_tot_trib_sn is not None:
                    # Alíquota efetiva do SN muda todo mês: a última usada vira o padrão.
                    novo = f"{d.p_tot_trib_sn:.2f}"
                    if novo != em.empresa.p_tot_sn:
                        em.empresa.p_tot_sn = novo
                        self.banco.atualizar_empresa(em.empresa.id, p_tot_sn=novo)
                QMessageBox.information(self, "NFS-e autorizada",
                                        f"NFS-e nº {r.numero}\nChave: {r.chave}"
                                        + (f"\n\nAvisos: {r.mensagem}" if r.mensagem else ""))
                if mandar_email:
                    self._enviar_email(r.nota_id, d.tomador.email if d.tomador else "")
                self.limpar()
            elif r.situacao == "rejeitada":
                QMessageBox.warning(self, "Rejeitada", r.mensagem)
            else:
                QMessageBox.warning(self, "Situação indefinida",
                                    "Não houve confirmação do sistema nacional. A nota ficou "
                                    "'indefinida': use 'Reconsultar' na aba Notas antes de "
                                    "emitir de novo.\n\n" + r.mensagem)

        def falha(erro):
            self.bt_emitir.setEnabled(True); self.bt_emitir.setText("Emitir NFS-e")
            mostrar_erro(self, erro, "Emissão")
        em_segundo_plano(lambda: em.emitir(d), fim, falha)

    def _enviar_email(self, nota_id: int, para: str):
        from ..email_nfse import enviar_nota
        if not para.strip():
            QMessageBox.information(self, "E-mail", "A nota foi autorizada, mas o tomador não tem "
                                    "e-mail. Envie pela aba Notas > Enviar por e-mail.")
            return
        em_segundo_plano(lambda: enviar_nota(self.banco, nota_id, para),
                         lambda dest: QMessageBox.information(
                             self, "E-mail", "NFS-e enviada para " + ", ".join(dest)),
                         lambda e: mostrar_erro(self, e, "Envio por e-mail (a nota está autorizada)"))
