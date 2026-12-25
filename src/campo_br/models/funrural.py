"""Modelos Pydantic v2 estritos (Zero-PII) para o comparador FUNRURAL 2026/2027."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field

from campo_br.core.citations import LegalCitation, StatutoryDeadline
from campo_br.core.money import ZERO
from campo_br.models._base import StrictInputModel, StrictOutputModel
from campo_br.models.terra_itr import StrictDecimalInput

PerfilFunrural = Literal["pf_contribuinte_individual", "pj_rural", "segurado_especial"]
OpcaoFunrural = Literal["comercializacao", "folha", "empate", "nao_aplicavel"]
AnoReferenciaFunrural = Literal[2026, 2027]

_FAP_MIN = Decimal("0.5")
_FAP_MAX = Decimal("2.0")


class FunruralInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para comparação comercialização vs. folha no FUNRURAL."""

    perfil: PerfilFunrural = Field(
        description=(
            "Perfil previdenciário do produtor rural: 'pf_contribuinte_individual', "
            "'pj_rural' ou 'segurado_especial'."
        ),
    )
    receita_bruta_anual_brl: StrictDecimalInput = Field(
        ge=0,
        description="Receita bruta anual de comercialização da produção rural em R$ (>= 0).",
    )
    percentual_receita_jan_fev_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "Percentual da receita bruta anual realizado em janeiro e fevereiro (0 a 100%). "
            "Quando None, adota distribuição linear padrão de 2/12 (16,6667%) em jan-fev "
            "e 10/12 em mar-dez."
        ),
    )
    folha_salarial_anual_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Folha salarial anual em R$ sujeita à contribuição previdenciária patronal "
            "(>= 0). Exclui FGTS e descontos retidos dos empregados."
        ),
    )
    rat_folha_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=3,
        description=(
            "Alíquota de Risco Ambiental do Trabalho (RAT/GILRAT) na folha (0 a 3%). "
            "Quando None, utiliza params.funrural.rat_padrao_pct."
        ),
    )
    fap: StrictDecimalInput | None = Field(
        default=None,
        ge=_FAP_MIN,
        le=_FAP_MAX,
        description=(
            "Fator Acidentário de Prevenção (FAP) entre 0,5 e 2,0. "
            "Quando None, utiliza params.funrural.fap_padrao."
        ),
    )
    ano_referencia: AnoReferenciaFunrural | None = Field(
        default=None,
        description=(
            "Ano-calendário de referência (2026 ou 2027). "
            "Quando None, é derivado da versão de parâmetros selecionada."
        ),
    )


class FunruralResult(StrictOutputModel):
    """Saída determinística e imutável do comparador FUNRURAL (comercialização vs. folha)."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    ano_referencia: AnoReferenciaFunrural
    perfil: PerfilFunrural
    receita_jan_fev_brl: Decimal = Field(ge=0)
    receita_mar_dez_brl: Decimal = Field(ge=0)
    aliquota_jan_fev_pct: Decimal = Field(ge=0)
    aliquota_mar_dez_pct: Decimal = Field(ge=0)
    aliquota_efetiva_comercializacao_pct: Decimal = Field(ge=0)
    comercializacao_prev_rat_brl: Decimal = Field(ge=0)
    comercializacao_senar_brl: Decimal = Field(ge=0)
    comercializacao_total_brl: Decimal = Field(ge=0)
    folha_elegivel_opcao: bool
    folha_aliquota_patronal_rat_fap_pct: Decimal = Field(ge=0)
    folha_prev_rat_brl: Decimal = Field(ge=0)
    folha_senar_sobre_comercializacao_brl: Decimal = Field(ge=0)
    folha_total_brl: Decimal = Field(ge=0)
    ponto_equilibrio_folha_brl: Decimal | None = Field(default=None, ge=0)
    ponto_equilibrio_folha_pct_receita: Decimal | None = Field(default=None, ge=0)
    opcao_mais_economica: OpcaoFunrural
    economia_anual_brl: Decimal = Field(ge=0)
    prazo_opcao: StatutoryDeadline | None = None
    aliquota_mar_dez_provisoria: bool
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "AnoReferenciaFunrural",
    "FunruralInput",
    "FunruralResult",
    "OpcaoFunrural",
    "PerfilFunrural",
]
