"""CNPJ e CPF: limpeza, dígito verificador e máscara.

Desde julho de 2026 o CNPJ novo pode ter letras (IN RFB 2.229/2024): 12 posições com
algarismos ou letras maiúsculas e 2 dígitos verificadores. Os CNPJ antigos não mudam.
Documento de pessoa passa por normalizar_doc(), nunca por so_digitos(): tirar as letras de
um CNPJ novo devolve outro número.
"""
from __future__ import annotations

import re

_CNPJ = re.compile(r"[0-9A-Z]{12}[0-9]{2}")
_CPF = re.compile(r"[0-9]{11}")


def eh_cnpj(doc: str | None) -> bool:
    """Tem a forma de um CNPJ sem pontuação (não confere o dígito verificador)."""
    return bool(_CNPJ.fullmatch(doc or ""))


def eh_cpf(doc: str | None) -> bool:
    return bool(_CPF.fullmatch(doc or ""))


def tem_letras(doc: str | None) -> bool:
    """CNPJ alfanumérico: só o leiaute 1.02 da NFS-e aceita."""
    return eh_cnpj(doc) and not doc.isdigit()


def normalizar_doc(valor: str | None) -> str:
    """CNPJ/CPF como a pessoa digitou ou colou -> sem pontuação, letras em maiúsculas.

    "11.222.333/0001-81" -> "11222333000181"; "12.abc.345/01de-35" -> "12ABC34501DE35".
    Texto em volta ("CNPJ 11.222.333/0001-81") é descartado quando sobra um documento.
    """
    limpo = re.sub(r"[^0-9A-Z]", "", (valor or "").upper())
    if limpo.startswith("CPF") and eh_cpf(limpo[3:]) and not _dv_confere(limpo):
        return limpo[3:]                        # "CPF 123.456.789-09" também tem 14 posições
    if eh_cnpj(limpo) or eh_cpf(limpo):
        return limpo
    sem_rotulo = re.sub(r"^(CNPJ|CPF)", "", limpo)
    if eh_cnpj(sem_rotulo) or eh_cpf(sem_rotulo):
        return sem_rotulo
    digitos = re.sub(r"[^0-9]", "", limpo)
    return digitos if len(digitos) in (11, 14) else limpo


def cnpj_valido(cnpj: str | None) -> bool:
    cnpj = normalizar_doc(cnpj)
    return eh_cnpj(cnpj) and cnpj != cnpj[0] * 14 and _dv_confere(cnpj)


def _dv_confere(cnpj: str) -> bool:
    """Dígito verificador, módulo 11. Cada posição vale o código ASCII menos 48: os
    algarismos valem eles mesmos e as letras vão de 17 (A) a 42 (Z)."""
    for tam in (12, 13):
        pesos = list(range(tam - 7, 1, -1)) + list(range(9, 1, -1))
        dv = sum((ord(c) - 48) * p for c, p in zip(cnpj[:tam], pesos)) % 11
        if int(cnpj[tam]) != (0 if dv < 2 else 11 - dv):
            return False
    return True


def exigir_doc(valor: str | None, de_quem: str) -> str:
    """Documento digitado numa tela, já limpo. ValueError se não for CPF nem CNPJ; o CNPJ com
    letras é conferido também pelo dígito, que pega o O digitado no lugar do 0."""
    doc = normalizar_doc(valor)
    if not doc:
        return ""
    if not (eh_cnpj(doc) or eh_cpf(doc)):
        raise ValueError(f"CPF/CNPJ {de_quem} inválido.")
    if tem_letras(doc) and not cnpj_valido(doc):
        raise ValueError(f"CNPJ {de_quem} inválido: {formatar_doc(doc)} não confere com o dígito "
                         "verificador. Confira letras e números parecidos, como O e 0 ou I e 1.")
    return doc


def formatar_doc(doc: str | None) -> str:
    """Máscara de CNPJ ou CPF; o que não for um dos dois (NIF, vazio) volta como veio."""
    d = doc or ""
    if eh_cnpj(d):
        return f"{d[:2]}.{d[2:5]}.{d[5:8]}/{d[8:12]}-{d[12:]}"
    if eh_cpf(d):
        return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"
    return d
