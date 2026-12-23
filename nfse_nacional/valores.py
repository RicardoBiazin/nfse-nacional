"""Leitura e formatação de valores digitados (pt-BR), a mesma para desktop, web e CLI.

Um valor fiscal nunca é adivinhado: o que admite duas leituras vira ValueError.
"""
from __future__ import annotations

import re
from decimal import Decimal, InvalidOperation

_MILHAR = re.compile(r"[1-9]\d{0,2}(\.\d{3})+")          # 1.500 | 10.000 | 1.234.567
_BR = re.compile(r"(\d+|[1-9]\d{0,2}(\.\d{3})+),\d{1,2}")  # 1500,5 | 1.500,00
_US = re.compile(r"[1-9]\d{0,2}(,\d{3})+\.\d{1,2}")       # 1,500.00 (colado de outro sistema)
_PONTO = re.compile(r"\d+(\.\d{1,2})?")                    # 1500 | 1500.5 | 1500.50


def _limpar(texto: str | None) -> str:
    return re.sub(r"\s", "", (texto or "").replace("R$", ""))


def ler_valor(texto: str | None) -> Decimal | None:
    """Valor em reais. Vazio devolve None; "1.500" é mil e quinhentos, não 1,50."""
    t = _limpar(texto)
    if not t:
        return None
    if _MILHAR.fullmatch(t):
        return Decimal(t.replace(".", ""))
    if _BR.fullmatch(t):
        return Decimal(t.replace(".", "").replace(",", "."))
    if _US.fullmatch(t):
        return Decimal(t.replace(",", ""))
    if _PONTO.fullmatch(t):
        return Decimal(t)
    raise ValueError(f"Valor inválido: {texto!r}. Escreva como 1.500,00 (centavos com vírgula, "
                     "no máximo 2 casas).")


def ler_percentual(texto: str | None, nome: str = "Percentual") -> Decimal | None:
    """Percentual de 0 a 100, com vírgula ou ponto decimal e "%" opcional. Vazio devolve None."""
    t = _limpar(texto).removesuffix("%")
    if not t:
        return None
    t = t.replace(",", ".")
    if not re.fullmatch(r"\d{1,3}(\.\d+)?", t) or Decimal(t) > 100:
        raise ValueError(f"{nome}: {texto!r} não é um percentual válido. Escreva só o número, "
                         "de 0 a 100 (ex.: 7,18).")
    return Decimal(t)


def moeda(valor) -> str:
    """1500 -> "1.500,00". Texto que não é número volta como está: a tela tem que abrir para
    a pessoa corrigir o cadastro."""
    if valor in (None, ""):
        return ""
    try:
        s = f"{Decimal(str(valor)):,.2f}"
    except (InvalidOperation, ValueError):
        return str(valor)
    return s.replace(",", "X").replace(".", ",").replace("X", ".")
