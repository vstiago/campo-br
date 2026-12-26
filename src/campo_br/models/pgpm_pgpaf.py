"""Modelos Pydantic v2 estritos (Zero-PII) para PGPAF e PGPM."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictBool

from campo_br.core.citations import LegalCitation
from campo_br.core.money import ZERO
from campo_br.models._base import StrictInputModel, StrictOutputModel, UfBrasil
from campo_br.models.terra_itr import StrictDecimalInput

ModalidadePgpaF = Literal["custeio", "investimento"]
CriterioCalculoPgpaF = Literal["produto_principal", "cesta_oficial"]
SituacaoPgpm = Literal["abaixo", "igual", "acima"]
LinhaPronafPgpaF = Literal[
    "tradicional",
    "a",
    "a_c",
    "b",
    "mulher",
    "jovem",
    "mais_alimentos",
    "agroecologia",
    "eco",
    "agroindustria",
    "floresta",
    "cotas_partes",
]


class PgpmPgpafInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para simulação PGPAF e comparativo PGPM.

    Rejeita CPF, CNPJ, número de CAF/DAP, número de contrato, nome do produtor
    ou qualquer campo extra.
    """

    uf: UfBrasil = Field(
        default="BA",
        description="Sigla da UF brasileira.",
    )
    modalidade: ModalidadePgpaF = Field(
        default="custeio",
        description="Modalidade do financiamento Pronaf ('custeio' ou 'investimento').",
    )
    produto_pgpaf: str | None = Field(
        default=None,
        max_length=80,
        description=(
            "Nome do produto PGPAF conforme Portaria SAF/MDA (ex.: 'BANANA', 'MEL DE ABELHA'). "
            "Opcional quando usar_cesta_investimento=True."
        ),
    )
    valor_parcela_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description="Valor bruto da parcela de financiamento em R$.",
    )
    reducao_proagro_mais_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description="Abatimento prévio de Proagro Mais (R$), aplicado antes do PGPAF.",
    )
    reducao_bonus_adimplencia_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description="Bônus de adimplência prévio (R$, ex.: Pronaf A/B), aplicado antes do PGPAF.",
    )
    bonus_ja_utilizado_ano_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        description=(
            "Desconto PGPAF já utilizado no ano civil na mesma instituição financeira (R$)."
        ),
    )
    participacao_produto_renda_pct: StrictDecimalInput = Field(
        default=Decimal("100.00"),
        ge=0,
        le=100,
        description=(
            "Participação percentual do produto principal na renda destinada ao pagamento "
            "(corte oficial de 35% para investimento)."
        ),
    )
    usar_cesta_investimento: StrictBool = Field(
        default=False,
        description=(
            "Força o uso da cesta oficial de 4 produtos (Feijão, Milho, Leite, Raiz de Mandioca) "
            "no investimento."
        ),
    )
    possui_caf_ativo: StrictBool = Field(
        default=True,
        description="Flag booleana: CAF ativo no Pronaf na data de pagamento (nunca informe o nº).",
    )
    pagamento_ate_vencimento: StrictBool = Field(
        default=True,
        description="Indica se o pagamento ocorrerá até a data de vencimento vigente.",
    )
    pessoa_fisica: StrictBool = Field(
        default=True,
        description="Indica se o mutuário é pessoa física (PGPAF não cobre PJ).",
    )
    linha_pronaf: LinhaPronafPgpaF = Field(
        default="tradicional",
        description="Linha do Pronaf (vedações: agroindustria, floresta, cotas_partes).",
    )
    atividade_nao_agropecuaria: StrictBool = Field(
        default=False,
        description="Indica investimento em atividade não agropecuária (vedado no PGPAF).",
    )
    preco_recebido_pgpaf_brl: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        description="Preço recebido opcional (R$/unidade) para comparar com garantia e mercado.",
    )
    produto_pgpm: str | None = Field(
        default=None,
        max_length=80,
        description="Produto PGPM opcional (ex.: 'Soja', 'Milho', 'Café arábica').",
    )
    preco_recebido_pgpm_brl: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        description="Preço recebido opcional (R$/unidade) para comparar com o preço mínimo PGPM.",
    )
    quantidade_unidades_pgpm: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        description="Quantidade opcional de unidades (sacas, kg, t, litros, arrobas) para total.",
    )
    oeste_ba: StrictBool = Field(
        default=False,
        description=(
            "Indica região Oeste da Bahia (exceção parcial oficial nas faixas PGPM de Milho, "
            "Sorgo, Feijão e Algodão)."
        ),
    )
    versao_catalogo: str = Field(
        default="pgpm-pgpaf-2026-12",
        min_length=1,
        max_length=40,
        description="Versão do catálogo oficial PGPM/PGPAF (ex.: 'pgpm-pgpaf-2026-12').",
    )


class CestaComponenteResult(StrictOutputModel):
    """Parcela de cada produto da cesta oficial PGPAF (25% cada)."""

    componente: str = Field(min_length=1)
    produto_portaria: str | None = None
    peso_pct: Decimal = Field(ge=0, le=100)
    bonus_produto_pct: Decimal = Field(ge=0, le=100)
    contribuicao_pct: Decimal = Field(ge=0, le=100)
    presente_na_uf: bool
    nota: str | None = None


class PgpaFCalculoResult(StrictOutputModel):
    """Resultado determinístico do cálculo de desconto PGPAF."""

    elegivel: bool
    motivos_inelegibilidade: list[str]
    modalidade: ModalidadePgpaF
    uf: UfBrasil
    criterio_calculo: CriterioCalculoPgpaF
    produto_considerado: str = Field(min_length=1)
    unidade: str | None = None
    produto_encontrado_na_portaria: bool
    preco_garantia_brl: Decimal | None = None
    preco_mercado_brl: Decimal | None = None
    preco_recebido_informado_brl: Decimal | None = None
    diferenca_preco_garantia_brl: Decimal | None = None
    diferenca_preco_mercado_brl: Decimal | None = None
    bonus_pct_tabela: Decimal = Field(ge=0, le=100)
    bonus_pct_aplicado: Decimal = Field(ge=0, le=100)
    cesta_componentes: list[CestaComponenteResult] = Field(default_factory=list)
    cesta_regra_nota: str | None = None
    valor_parcela_brl: Decimal = Field(ge=0)
    reducao_proagro_mais_brl: Decimal = Field(ge=0)
    reducao_bonus_adimplencia_brl: Decimal = Field(ge=0)
    base_calculo_apos_abatimentos_brl: Decimal = Field(ge=0)
    bonus_bruto_calculado_brl: Decimal = Field(ge=0)
    teto_anual_brl: Decimal = Field(gt=0)
    bonus_ja_utilizado_ano_brl: Decimal = Field(ge=0)
    teto_anual_remanescente_brl: Decimal = Field(ge=0)
    bonus_estimado_brl: Decimal = Field(ge=0)
    limitado_pelo_teto: bool
    parcela_liquida_estimada_brl: Decimal = Field(ge=0)
    antecipacao_dias_nota: str = Field(min_length=1)
    portaria: str = Field(min_length=1)
    dou_publicacao: str = Field(min_length=1)
    mes_referencia_precos: str = Field(min_length=1)
    vigencia_inicio: date
    vigencia_fim: date


class PgpmComparativoResult(StrictOutputModel):
    """Comparativo exato entre preço recebido e preço mínimo oficial da PGPM."""

    produto: str = Field(min_length=1)
    regiao: str = Field(min_length=1)
    especificacao: str = Field(min_length=1)
    unidade: str = Field(min_length=1)
    portaria: str = Field(min_length=1)
    vigencia_inicio: date
    vigencia_fim: date
    preco_anterior_brl: Decimal = Field(gt=0)
    preco_minimo_brl: Decimal = Field(gt=0)
    preco_recebido_brl: Decimal = Field(ge=0)
    diferenca_unitaria_brl: Decimal
    diferenca_pct: Decimal
    abaixo_do_minimo: bool
    situacao: SituacaoPgpm
    quantidade_unidades: Decimal | None = None
    valor_total_diferenca_brl: Decimal | None = None
    valor_total_recebido_brl: Decimal | None = None
    valor_total_minimo_brl: Decimal | None = None
    instrumentos_conab: list[str] = Field(default_factory=list)
    nota: str | None = None


class PgpmPgpafResult(StrictOutputModel):
    """Saída determinística e imutável do simulador PGPAF & comparador PGPM."""

    versao_catalogo: str = Field(min_length=1)
    provisional: bool
    uf: UfBrasil
    pgpaf: PgpaFCalculoResult
    pgpm: PgpmComparativoResult | None = None
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "CestaComponenteResult",
    "CriterioCalculoPgpaF",
    "LinhaPronafPgpaF",
    "ModalidadePgpaF",
    "PgpaFCalculoResult",
    "PgpmComparativoResult",
    "PgpmPgpafInput",
    "PgpmPgpafResult",
    "SituacaoPgpm",
]
