"""Modelos Pydantic v2 estritos (Zero-PII) para IRPF Rural, Arbitramento 20% e LCDPR."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictBool

from campo_br.core.citations import LegalCitation
from campo_br.core.money import ZERO
from campo_br.models._base import StrictInputModel, StrictOutputModel
from campo_br.models.terra_itr import StrictDecimalInput

VersaoNormativaIrpf = Literal["2026-12", "2027-01"]
OpcaoIrpfRural = Literal["resultado_real", "arbitramento_20", "empate"]


class IrpfLcdprInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para comparação Resultado Real vs. Arbitramento 20% e LCDPR."""

    receita_bruta_anual: StrictDecimalInput = Field(
        ge=0,
        description=(
            "Receita bruta anual da atividade rural em R$ (total da exploração em caso de "
            "parceria/condomínio com percentual < 100%, ou cota individual com 100%)."
        ),
    )
    despesas_custeio_investimento: StrictDecimalInput = Field(
        ge=0,
        description=(
            "Total anual de despesas de custeio e investimentos dedutíveis (regime de caixa) "
            "em R$."
        ),
    )
    prejuizo_acumulado_anterior: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Prejuízo fiscal acumulado da atividade rural de anos-calendário anteriores em R$ "
            "(sem trava de 30% no resultado real; não compensável no arbitramento de 20%)."
        ),
    )
    outras_rendas_tributaveis_anuais: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Outras rendas tributáveis anuais já líquidas de suas deduções legais em R$, "
            "para estimar a faixa marginal real do IRPF anual."
        ),
    )
    exploracao_em_parceria_ou_condominio: StrictBool = Field(
        default=False,
        description=(
            "Indica se a exploração rural ocorre em parceria ou condomínio; quando True, "
            "aplica percentual_participacao_pct sobre receita e despesas sem arredondamento "
            "intermediário."
        ),
    )
    percentual_participacao_pct: StrictDecimalInput = Field(
        default=Decimal("100.00"),
        gt=0,
        le=100,
        description=(
            "Percentual de participação individual do produtor na parceria/condomínio "
            "(> 0 e <= 100). Se já informou sua cota individual, mantenha 100.00."
        ),
    )
    versao_normativa: VersaoNormativaIrpf = Field(
        default="2027-01",
        description="Versão normativa TOML utilizada ('2026-12' ou '2027-01').",
    )


class ChecklistDespesaItem(StrictOutputModel):
    """Item educativo sobre dedutibilidade no livro-caixa rural (IN SRF nº 83/2001)."""

    categoria: str = Field(min_length=1)
    item: str = Field(min_length=1)
    dedutivel: bool
    regra_pratica: str = Field(min_length=1)
    base_legal: str = Field(min_length=1)


class EstimativaIrpfAnual(StrictOutputModel):
    """Memória de cálculo da estimativa de IRPF anual (tabela progressiva + Lei nº 15.270/2025)."""

    base_calculo_brl: Decimal = Field(ge=0)
    faixa_aliquota_pct: Decimal = Field(ge=0, le=100)
    parcela_deduzir_brl: Decimal = Field(ge=0)
    imposto_tabela_brl: Decimal = Field(ge=0)
    reducao_lei_15270_brl: Decimal = Field(ge=0)
    imposto_devido_brl: Decimal = Field(ge=0)
    aliquota_efetiva_pct: Decimal = Field(ge=0, le=100)


class IrpfLcdprResult(StrictOutputModel):
    """Saída determinística e imutável do simulador IRPF Rural vs. 20% e LCDPR."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    nota_normativa: str = Field(min_length=1)
    exploracao_em_parceria_ou_condominio: bool
    percentual_participacao_aplicado_pct: Decimal = Field(gt=0, le=100)
    receita_produtor_brl: Decimal = Field(ge=0)
    despesas_produtor_brl: Decimal = Field(ge=0)
    prejuizo_acumulado_anterior_brl: Decimal = Field(ge=0)
    outras_rendas_tributaveis_anuais_brl: Decimal = Field(ge=0)
    # Resultado Real (Lei nº 8.023/1990)
    resultado_bruto_real_brl: Decimal
    prejuizo_exercicio_real_brl: Decimal = Field(ge=0)
    prejuizo_compensado_real_brl: Decimal = Field(ge=0)
    novo_prejuizo_acumulado_real_brl: Decimal = Field(ge=0)
    base_tributavel_real_brl: Decimal = Field(ge=0)
    # Arbitramento 20% (Lei nº 9.250/1995, art. 18)
    percentual_arbitramento_pct: Decimal = Field(gt=0, le=100)
    base_tributavel_arbitrada_brl: Decimal = Field(ge=0)
    prejuizo_compensado_arbitrado_brl: Decimal = Field(ge=0)
    # Estimativa IRPF Anual (combinado com outras rendas e isolado rural)
    irpf_real: EstimativaIrpfAnual
    irpf_arbitrado: EstimativaIrpfAnual
    irpf_rural_isolado_real_brl: Decimal = Field(ge=0)
    irpf_rural_isolado_arbitrado_brl: Decimal = Field(ge=0)
    # Comparativo
    opcao_mais_vantajosa: OpcaoIrpfRural
    economia_estimada_irpf_brl: Decimal = Field(ge=0)
    diferenca_base_tributavel_brl: Decimal = Field(ge=0)
    # Obrigatoriedades
    limite_lcdpr_anual_brl: Decimal = Field(gt=0)
    lcdpr_obrigatorio: bool
    limite_obrigatoriedade_irpf_rural_brl: Decimal = Field(gt=0)
    acima_referencia_daa_rural: bool
    # Apoio educativo e legal
    checklist_despesas: list[ChecklistDespesaItem]
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "ChecklistDespesaItem",
    "EstimativaIrpfAnual",
    "IrpfLcdprInput",
    "IrpfLcdprResult",
    "OpcaoIrpfRural",
    "VersaoNormativaIrpf",
]
