"""Ambientes, caminhos e constantes do Sistema Nacional NFS-e."""
from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

# Versões do leiaute da DPS/pedRegEvento; os XSDs das duas estão em schemas/.
# 1.01: a primeira que aceita o grupo IBSCBS (RN E0854); só CNPJ numérico.
# 1.02 (NT 009): CNPJ com letras. É outro XML e, em produção, outro endereço da Sefin.
VERSAO_LEIAUTE = "1.01"          # a que o programa usa enquanto todos os CNPJ são numéricos
VERSAO_CNPJ_ALFA = "1.02"
VERSOES_LEIAUTE = (VERSAO_LEIAUTE, VERSAO_CNPJ_ALFA)

NS_NFSE = "http://www.sped.fazenda.gov.br/nfse"
NS_DS = "http://www.w3.org/2000/09/xmldsig#"


@dataclass(frozen=True)
class Ambiente:
    nome: str
    tp_amb: str          # 1 = Produção, 2 = Homologação (Produção Restrita)
    sefin: str           # leiaute 1.01
    adn: str
    sefin_102: str       # leiaute 1.02: a Sefin não mistura as versões no mesmo endereço

    def url_sefin(self, versao: str = VERSAO_LEIAUTE) -> str:
        return self.sefin_102 if versao >= VERSAO_CNPJ_ALFA else self.sefin


PRODUCAO_RESTRITA = Ambiente(
    nome="producao_restrita", tp_amb="2",
    sefin="https://sefin.producaorestrita.nfse.gov.br/SefinNacional",
    adn="https://adn.producaorestrita.nfse.gov.br",
    sefin_102="https://sefin.producaorestrita.nfse.gov.br/API/SefinNacional",
)
PRODUCAO = Ambiente(
    nome="producao", tp_amb="1",
    sefin="https://sefin.nfse.gov.br/SefinNacional",
    adn="https://adn.nfse.gov.br",
    sefin_102="https://sefin.nfse.gov.br/v2",
)
AMBIENTES = {a.nome: a for a in (PRODUCAO_RESTRITA, PRODUCAO)}


def ambiente(nome: str) -> Ambiente:
    try:
        return AMBIENTES[nome]
    except KeyError:
        raise ValueError(f"Ambiente desconhecido: {nome!r}") from None


def pasta_base() -> Path:
    """Raiz do projeto (ou do bundle do PyInstaller)."""
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent


def pasta_schemas() -> Path:
    return pasta_base() / "schemas"


def pasta_dados() -> Path:
    """Banco, certificados e XMLs do usuário. NFSE_NACIONAL_DADOS sobrepõe (testes)."""
    alvo = os.environ.get("NFSE_NACIONAL_DADOS")
    if alvo:
        p = Path(alvo)
    else:
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / ".local" / "share")
        p = Path(base) / "NFSE_Nacional"
    p.mkdir(parents=True, exist_ok=True)
    return p
