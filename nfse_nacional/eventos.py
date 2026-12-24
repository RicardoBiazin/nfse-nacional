"""Pedido de Registro de Evento (pedRegEvento): cancelamento de NFS-e."""
from __future__ import annotations

import datetime as dt
import re

from lxml import etree

from . import VERSAO
from .config import NS_NFSE, VERSAO_LEIAUTE
from .documento import eh_cnpj, normalizar_doc
from .dps import agora_brasilia, texto

TIPO_CANCELAMENTO = "101101"
MOTIVOS_CANCELAMENTO = {
    "1": "Erro na Emissão",
    "2": "Serviço não Prestado",
    "9": "Outros",
}


# TSChaveNFSe do 1.02: município(7) + ambiente(1) + tipo de inscrição(1) + CNPJ/CPF(14) +
# número(13) + AAMM(4) + série(5) + código(4) + DV(1). Toda chave numérica também cabe nela.
CHAVE_NFSE = re.compile(r"[0-9]{9}[0-9A-Z]{14}[0-9]{22}[0-9A-Z]{4}[0-9]")


def montar_id_ped_reg(chave: str, tipo_evento: str) -> str:
    # TSIdPedRegEvt: "PRE" + chave (50) + tipo (6). O nPedRegEvento saiu do Id em 2026.
    return f"PRE{chave}{tipo_evento}"


def _sub(pai, nome, valor=None):
    el = etree.SubElement(pai, f"{{{NS_NFSE}}}{nome}")
    if valor is not None:
        el.text = str(valor)
    return el


def pedido_cancelamento(chave: str, documento_autor: str, c_motivo: str, x_motivo: str,
                        tp_amb: str = "2", dh_evento: dt.datetime | None = None,
                        versao: str = VERSAO_LEIAUTE) -> etree._Element:
    """`versao`: a do leiaute da nota que está sendo cancelada."""
    if not CHAVE_NFSE.fullmatch(chave):
        raise ValueError("Chave de acesso deve ter 50 posições.")
    if c_motivo not in MOTIVOS_CANCELAMENTO:
        raise ValueError("Motivo de cancelamento deve ser 1, 2 ou 9.")
    x_motivo = texto(x_motivo)
    if not 15 <= len(x_motivo) <= 255:
        raise ValueError("A justificativa deve ter entre 15 e 255 caracteres.")

    raiz = etree.Element(f"{{{NS_NFSE}}}pedRegEvento", nsmap={None: NS_NFSE})
    raiz.set("versao", versao)
    inf = _sub(raiz, "infPedReg")
    inf.set("Id", montar_id_ped_reg(chave, TIPO_CANCELAMENTO))
    _sub(inf, "tpAmb", tp_amb)
    _sub(inf, "verAplic", f"NFSE_Nacional {VERSAO}"[:20])
    _sub(inf, "dhEvento", (dh_evento or agora_brasilia()).isoformat(timespec="seconds"))
    doc = normalizar_doc(documento_autor)
    _sub(inf, "CNPJAutor" if eh_cnpj(doc) else "CPFAutor", doc)
    _sub(inf, "chNFSe", chave)
    ev = _sub(inf, f"e{TIPO_CANCELAMENTO}")
    _sub(ev, "xDesc", "Cancelamento de NFS-e")
    _sub(ev, "cMotivo", c_motivo)
    _sub(ev, "xMotivo", x_motivo)
    return raiz
