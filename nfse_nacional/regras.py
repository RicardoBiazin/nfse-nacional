"""Regras de negócio do Anexo I checadas antes do envio.

Só as que dá para conferir sem consultar o sistema; o resto a Sefin devolve.
Cada mensagem cita o código de rejeição correspondente.
"""
from __future__ import annotations

import datetime as dt
from decimal import Decimal

from .config import VERSAO_CNPJ_ALFA
from .documento import cnpj_valido, eh_cpf, formatar_doc, normalizar_doc, tem_letras
from .dps import DPS, so_digitos

OBRIGATORIA, PROIBIDA, OPCIONAL = "obrigatoria", "proibida", "opcional"


def aliquota_exigida(op_simp_nac: str, reg_ap_trib_sn: str, reg_esp_trib: str,
                     trib_issqn: str, tp_ret_issqn: str,
                     convenio_ativo: bool | None) -> str:
    """Se pAliq deve, não pode ou pode ser informado (RNs E0600 a E0640).

    convenio_ativo=None (desconhecido) devolve OPCIONAL nos casos que dependem dele.
    """
    if op_simp_nac == "2":
        return PROIBIDA                                   # E0600 (MEI)
    if trib_issqn in ("2", "3", "4"):
        return PROIBIDA                                   # E0602
    if reg_esp_trib not in ("", "0"):
        return PROIBIDA                                   # E0604
    retido = tp_ret_issqn in ("2", "3")
    if op_simp_nac == "1":
        if convenio_ativo is None:
            return OPCIONAL
        return PROIBIDA if convenio_ativo else OBRIGATORIA   # E0617 / E0619
    if op_simp_nac == "3":
        if reg_ap_trib_sn in ("", "1"):
            return OBRIGATORIA if retido else PROIBIDA       # E0621..E0631
        if convenio_ativo is None:
            return OPCIONAL
        return PROIBIDA if convenio_ativo else OBRIGATORIA   # E0635 / E0640
    return OPCIONAL


def validar_negocio(dps: DPS, convenio_ativo: bool | None = None) -> list[str]:
    erros: list[str] = []
    p, v = dps.prestador, dps.valores
    hoje = dt.date.today()

    # Faixas de série (Anexo I): 1-49999 aplicativo próprio, 50000-69999 emissor móvel,
    # 70000-79999 emissor web (portal), 80000-89999 transcrição manual.
    if not 1 <= int(so_digitos(str(dps.serie)) or 0) <= 49999:
        erros.append("E0010: aplicativo próprio usa série de 1 a 49999 "
                     "(70000-79999 é a série do Emissor Web do portal).")
    if dps.d_compet and dps.d_compet > hoje:
        erros.append("E0015: a competência não pode ser posterior à data de emissão.")
    if v.v_serv is None or Decimal(v.v_serv) <= 0:
        erros.append("O valor do serviço deve ser maior que zero.")
    desc = Decimal(v.v_desc_incond or 0) + Decimal(v.v_desc_cond or 0)
    if v.v_serv is not None and desc > Decimal(v.v_serv):
        erros.append("Descontos maiores que o valor do serviço.")
    if p.reg_ap_trib_sn and p.op_simp_nac != "3":
        erros.append("E0162: regApTribSN só existe para optante ME/EPP (opSimpNac = 3).")
    if p.op_simp_nac == "3" and not p.reg_ap_trib_sn:
        erros.append("Informe o regime de apuração do Simples Nacional (regApTribSN).")
    if v.tp_ret_issqn in ("2", "3"):
        if v.trib_issqn in ("2", "3", "4"):
            erros.append("E0580: sem retenção quando há imunidade, exportação ou não incidência.")
        if p.op_simp_nac == "2":
            erros.append("E0583: MEI não pode ter ISSQN retido.")
        if p.reg_esp_trib not in ("", "0"):
            erros.append("E0588: regime especial de tributação não admite retenção.")
        if v.tp_ret_issqn == "2" and not dps.tomador:
            erros.append("Retenção pelo tomador exige o tomador identificado.")
        if v.tp_ret_issqn == "3" and not dps.intermediario:
            erros.append("Retenção pelo intermediário exige o intermediário identificado.")
    if v.p_aliq is not None and Decimal(v.p_aliq) > 5:
        dica = (" O percentual do Simples Nacional (ex.: 7,18) não vai aqui: no cadastro da "
                "empresa escolha 'Simples Nacional ME/EPP' e informe-o em 'Tributos aprox. Simples'."
                if p.op_simp_nac != "3" else "")
        erros.append(f"E0595: alíquota do ISS não pode passar de 5%.{dica}")

    exig = aliquota_exigida(p.op_simp_nac, p.reg_ap_trib_sn, p.reg_esp_trib,
                            v.trib_issqn, v.tp_ret_issqn, convenio_ativo)
    if exig == PROIBIDA and v.p_aliq is not None:
        erros.append("A alíquota (pAliq) não pode ser informada nesta situação.")
    if exig == OBRIGATORIA and v.p_aliq is None:
        erros.append("A alíquota (pAliq) é obrigatória nesta situação.")

    if dps.versao < VERSAO_CNPJ_ALFA and eh_cpf(normalizar_doc(p.documento)) and not v.trib_fed.vazio():
        erros.append("E0675: prestador pessoa física não informa tributos federais.")
    if dps.ibscbs:
        if dps.versao < "1.01":
            erros.append("E0854: IBS/CBS só a partir do leiaute 1.01.")
        if dps.d_compet and dps.d_compet < dt.date(2026, 1, 1):
            erros.append("E0850: IBS/CBS só para competência a partir de 01/01/2026.")
    if dps.tomador and not so_digitos(dps.tomador.documento) and dps.tomador.nif \
            and not dps.tomador.nome:
        erros.append("E0233: tomador com NIF exige nome.")
    erros += _documentos(dps)
    if dps.versao >= VERSAO_CNPJ_ALFA:
        erros += _leiaute_102(dps)
    return erros


def _documentos(dps: DPS) -> list[str]:
    """CNPJ com letras: só no leiaute 1.02 e com o dígito verificador certo."""
    erros = []
    for quem, pessoa in (("do prestador", dps.prestador), ("do tomador", dps.tomador),
                         ("do intermediário", dps.intermediario)):
        doc = normalizar_doc(pessoa.documento) if pessoa else ""
        if not tem_letras(doc):
            continue
        if not cnpj_valido(doc):
            erros.append(f"CNPJ {quem} inválido: {formatar_doc(doc)} não confere com o dígito verificador.")
        if dps.versao < VERSAO_CNPJ_ALFA:
            erros.append(f"CNPJ {quem} com letras só existe no leiaute 1.02 da NFS-e.")
    return erros


def _leiaute_102(dps: DPS) -> list[str]:
    """Regras que passaram a valer no 1.02 (Anexo I da NT 009)."""
    erros = []
    mei, optante = dps.prestador.op_simp_nac == "2", dps.prestador.op_simp_nac in ("2", "3")
    if mei and so_digitos(dps.servico.c_trib_mun):
        erros.append("E0313: MEI não informa o código de tributação municipal no leiaute 1.02 "
                     "(apague-o na nota e no cadastro da empresa).")
    t = dps.tomador
    if t and normalizar_doc(t.documento) and not (t.nome or "").strip():
        erros.append("E0233: tomador com CPF ou CNPJ exige nome.")
    g = dps.ibscbs
    if not g:
        # O leiaute diz que o optante do Simples só fica obrigado em 2027.
        inicio = dt.date(2027, 1, 1) if optante else dt.date(2026, 10, 1)
        if (dps.d_compet or dt.date.today()) >= inicio:
            erros.append(f"E0855: o leiaute 1.02 exige IBS/CBS para competência a partir de "
                         f"{inicio:%d/%m/%Y}. Preencha indicador da operação, CST e classificação "
                         "tributária em 'Configurar empresa' > Serviço padrão e marque \"Enviar "
                         "grupo IBS/CBS\" na nota.")
        return erros
    if not so_digitos(dps.servico.c_nbs):
        erros.append("E0322: com IBS/CBS a NBS do serviço é obrigatória.")
    if so_digitos(g.c_class_trib).zfill(6)[:3] != so_digitos(g.cst).zfill(3):
        erros.append(f"E0959: a classificação tributária {g.c_class_trib} não é do CST {g.cst} "
                     "(os 3 primeiros dígitos têm de ser iguais ao CST).")
    if g.tributa and not so_digitos(g.c_ind_op):
        erros.append(f"E0860: o CST {g.cst} exige o indicador da operação (cIndOp).")
    if g.ind_dest != "0":
        erros.append("E0910: destinatário diferente do tomador não é preenchido por este programa; "
                     "emita pelo portal nacional.")
    return erros
