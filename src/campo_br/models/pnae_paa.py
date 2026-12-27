"""Modelos Pydantic v2 estritos (Zero-PII) para Compras Públicas (PNAE & PAA)."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictBool, StrictInt

from campo_br.catalog.pncp import PncpNotice
from campo_br.core.citations import LegalCitation
from campo_br.core.money import ZERO
from campo_br.models._base import StrictInputModel, StrictOutputModel, UfBrasil
from campo_br.models.segurado_especial import CodigoIbgeStr
from campo_br.models.terra_itr import StrictDecimalInput

PerfilFornecedorPnae = Literal["individual", "grupo_informal", "grupo_formal"]
VersaoNormativaPnaePaa = Literal["2026-12", "2027-01"]

CROSS_LINK_DIREITOS_BR_PAA = "https://vstiago.github.io/direitos-br/paa/"


class PnaePaaInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para simulação PNAE (Lei nº 15.226/2025), PAA e PNCP."""

    perfil_fornecedor: PerfilFornecedorPnae = Field(
        default="individual",
        description=(
            "Perfil do fornecedor familiar ('individual', 'grupo_informal' ou 'grupo_formal')."
        ),
    )
    numero_agricultores_caf: StrictInt = Field(
        default=1,
        ge=1,
        le=10000,
        description=(
            "Quantidade de agricultores com CAF ativa no grupo (ignorado para perfil individual)."
        ),
    )
    num_entidades_executoras: StrictInt = Field(
        default=1,
        ge=1,
        le=100,
        description="Quantidade de entidades executoras (prefeituras/escolas estaduais) distintas.",
    )
    recurso_federal_entidade_anual: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description="Recurso federal anual repassado pelo FNDE à entidade executora (R$).",
    )
    preco_convencional_kg: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description="Preço de referência convencional por quilo (R$/kg) para cálculo de orgânicos.",
    )
    producao_organica_agroecologica: StrictBool = Field(
        default=False,
        description=(
            "Indica se a produção é orgânica ou agroecológica (acréscimo legal de até +30%)."
        ),
    )
    uf: UfBrasil = Field(
        default="MG",
        description="UF de referência para consulta aos editais públicos PNCP offline.",
    )
    codigo_ibge: CodigoIbgeStr | None = Field(
        default=None,
        description="Código IBGE municipal opcional (7 dígitos) para filtrar editais PNCP.",
    )
    versao_normativa: VersaoNormativaPnaePaa = Field(
        default="2027-01",
        description="Versão normativa TOML ('2026-12' ou '2027-01').",
    )


class PnaePaaResult(StrictOutputModel):
    """Saída determinística e imutável de simulação PNAE, PAA e radar PNCP rural."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    perfil_fornecedor: PerfilFornecedorPnae
    numero_agricultores_considerado: int = Field(ge=1)
    num_entidades_executoras: int = Field(ge=1)
    uf: UfBrasil
    codigo_ibge: str | None = None
    pnae_cota_minima_pct: Decimal = Field(gt=0, le=100)
    pnae_cota_historica_pct: Decimal = Field(gt=0, le=100)
    pnae_evolucao_pp: Decimal = Field(ge=0)
    pnae_cota_minima_brl: Decimal = Field(ge=0)
    pnae_cota_historica_brl: Decimal = Field(ge=0)
    pnae_diferenca_evolucao_brl: Decimal = Field(ge=0)
    pnae_teto_individual_por_entidade_brl: Decimal = Field(gt=0)
    pnae_teto_venda_total_brl: Decimal = Field(gt=0)
    producao_organica_agroecologica: bool
    pnae_acrescimo_organicos_max_pct: Decimal = Field(ge=0, le=100)
    preco_convencional_kg_brl: Decimal = Field(ge=0)
    preco_max_referencial_kg_brl: Decimal = Field(ge=0)
    paa_teto_cds_individual_anual_brl: Decimal = Field(gt=0)
    cross_link_direitos_br: str = Field(default=CROSS_LINK_DIREITOS_BR_PAA, min_length=1)
    checklist_documental: list[str]
    pncp_status: str = Field(min_length=1)
    pncp_gerado_em: str = Field(min_length=1)
    pncp_status_mensagem: str = Field(min_length=1)
    pncp_total_uf: int = Field(ge=0)
    editais_pncp: list[PncpNotice] = Field(default_factory=list)
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "CROSS_LINK_DIREITOS_BR_PAA",
    "PerfilFornecedorPnae",
    "PnaePaaInput",
    "PnaePaaResult",
    "VersaoNormativaPnaePaa",
]
