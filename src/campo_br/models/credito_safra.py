"""Modelos Pydantic v2 estritos (Zero-PII) para Crédito Rural, PROAGRO e Garantia-Safra."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictBool, field_validator, model_validator

from campo_br.catalog.sicor import SicorContextoCredito
from campo_br.core.citations import ActionStep, LegalCitation
from campo_br.core.money import ZERO
from campo_br.models._base import StrictInputModel, StrictOutputModel, UfBrasil
from campo_br.models.terra_itr import CodeMuniInput, StrictDecimalInput

_MAX_VALOR_BRL = Decimal("1000000000000.00")  # R$ 1 trilhão
_MAX_AREA_HA = Decimal("100000000.00")  # 100 milhões de hectares

EnquadramentoPlanoSafra = Literal["pronaf", "pronamp", "empresarial"]
FinalidadeCredito = Literal["custeio", "investimento", "comercializacao"]
SistemaAmortizacao = Literal["sac", "price"]
JurosCarencia = Literal["pagar", "capitalizar"]
RegimeHidrico = Literal["sequeiro", "irrigado"]
StatusGarantiaSafra = Literal["elegivel", "inelegivel", "pendente_confirmacao"]


class CreditoSafraInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para Plano Safra 2026/2027, PROAGRO e Garantia-Safra.

    Nunca aceita CPF, CNPJ, código CAR, CCIR, NIRF/CIB, número de CAF/DAP,
    matrícula de imóvel, agência/conta bancária ou coordenadas exatas privadas.
    """

    code_muni: CodeMuniInput = Field(description="Código IBGE municipal de 7 dígitos.")
    area_total_ha: StrictDecimalInput = Field(
        gt=0,
        le=_MAX_AREA_HA,
        description="Área total do imóvel rural em hectares (> 0).",
    )
    renda_bruta_anual_brl: StrictDecimalInput = Field(
        ge=0,
        le=_MAX_VALOR_BRL,
        description="Renda Bruta Anual (RBA) total estimada ou apurada em R$ (>= 0).",
    )
    pct_renda_agropecuaria: StrictDecimalInput = Field(
        ge=0,
        le=100,
        description=(
            "Percentual da renda bruta anual originado da atividade agropecuária (0 a 100%)."
        ),
    )
    possui_caf_ativo: StrictBool = Field(
        default=False,
        description=(
            "Indica apenas se o produtor possui CAF/DAP ativo (booleano estrito). "
            "Nunca informe o número do documento."
        ),
    )
    possui_car_validado: StrictBool = Field(
        default=False,
        description=(
            "Indica se o imóvel possui CAR regular/analisado e validado para fins "
            "de desconto sustentável no Plano Safra (booleano estrito)."
        ),
    )
    adota_praticas_sustentaveis: bool = Field(
        default=False,
        description=(
            "Indica adoção de práticas agropecuárias sustentáveis elegíveis ao "
            "desconto adicional de juros do Plano Safra."
        ),
    )

    # Financiamento / Amortização SAC & Price
    linha_codigo: str | None = Field(
        default=None,
        min_length=1,
        description=(
            "Código opcional de uma linha específica do Plano Safra (ex.: "
            "'pronaf_alimentos_basicos', 'pronamp_geral', 'emp_pca_12k'). "
            "Quando None, seleciona a linha padrão do enquadramento apurado."
        ),
    )
    valor_financiado_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        le=_MAX_VALOR_BRL,
        description="Valor principal financiado em R$ (>= 0).",
    )
    sistema_amortizacao: SistemaAmortizacao = Field(
        default="sac",
        description="Sistema de amortização: 'sac' (constante) ou 'price' (parcela fixa).",
    )
    prazo_total_meses: int = Field(
        default=12,
        ge=1,
        le=360,
        description="Prazo total da operação em meses, incluindo carência (1 a 360).",
    )
    carencia_meses: int = Field(
        default=0,
        ge=0,
        le=120,
        description="Meses de carência antes da primeira amortização do principal (0 a 120).",
    )
    juros_na_carencia: JurosCarencia = Field(
        default="pagar",
        description=(
            "Tratamento dos juros durante a carência: 'pagar' (juros pagos mensalmente) "
            "ou 'capitalizar' (incorporados ao saldo devedor)."
        ),
    )
    aplicar_descontos_sustentaveis: bool = Field(
        default=True,
        description="Aplica descontos sustentáveis elegíveis (CAR validado e práticas).",
    )
    taxa_anual_override_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "Override opcional de taxa nominal anual (% a.a.) para simulação de cenários "
            "customizados (ex.: taxa zero). Quando None, usa a taxa oficial da linha."
        ),
    )

    # PROAGRO (Res. CMN 5.315/2026)
    proagro_regime_hidrico: RegimeHidrico = Field(
        default="sequeiro",
        description="Regime hídrico da lavoura para referência de alíquota PROAGRO.",
    )
    proagro_valor_custeio_brl: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=_MAX_VALOR_BRL,
        description=(
            "Valor de custeio coberto para estimativa do adicional PROAGRO em R$. "
            "Quando None, utiliza valor_financiado_brl."
        ),
    )
    proagro_aliquota_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "Alíquota opcional de adicional PROAGRO (%). Quando None, calcula apenas "
            "a faixa referencial mínima e máxima do MCR 12-10."
        ),
    )
    proagro_enquadrado_zarc: bool | None = Field(
        default=None,
        description=(
            "Indica se o plantio segue integralmente o ZARC vigente. "
            "None sinaliza verificação obrigatória pendente."
        ),
    )
    proagro_foto_geoespacial_disponivel: bool = Field(
        default=False,
        description=(
            "Indica disponibilidade de evidência fotográfica geoespacial para vistoria "
            "única (não envie imagens nem coordenadas exatas)."
        ),
    )
    proagro_solicitacao_prorrogacao: bool = Field(
        default=False,
        description=(
            "Indica pedido de prorrogação ou renegociação de custeio vinculado às "
            "condicionantes do PROAGRO (Res. CMN nº 5.315/2026)."
        ),
    )

    # Garantia-Safra 2026/2027 (Lei 15.236/2025 + Dec. 12.889/2026 + Res. CG 2/2026)
    area_plantada_garantia_safra_ha: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_AREA_HA,
        description=(
            "Área plantada com culturas cobertas pelo Garantia-Safra em hectares (> 0). "
            "Quando None, a elegibilidade de área plantada fica pendente de confirmação."
        ),
    )
    renda_familiar_mensal_brl: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=_MAX_VALOR_BRL,
        description=(
            "Renda familiar mensal bruta total em R$ (>= 0), incluindo eventual "
            "aposentadoria rural informada em aposentadoria_rural_mensal_brl."
        ),
    )
    aposentadoria_rural_mensal_brl: StrictDecimalInput = Field(
        default=ZERO,
        ge=0,
        le=_MAX_VALOR_BRL,
        description=(
            "Parcela da renda familiar mensal oriunda de aposentadoria ou benefício "
            "previdenciário rural em R$, excluída do teto de 1,5 SM do Garantia-Safra."
        ),
    )
    cultura_garantia_safra: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description=(
            "Cultura principal plantada para conferência na lista oficial do "
            "Garantia-Safra (feijão, milho, arroz, mandioca ou algodão)."
        ),
    )
    perda_municipal_estimada_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "Estimativa de perda média da safra municipal (%) para comparar ao gatilho "
            "legal do Garantia-Safra."
        ),
    )

    # Contexto empírico SICOR/PROAGRO (opcional e retrocompatível)
    finalidade_credito: FinalidadeCredito = Field(
        default="custeio",
        description="Finalidade do crédito para consulta de taxas empíricas SICOR.",
    )
    cultura_credito: str | None = Field(
        default=None,
        min_length=1,
        max_length=80,
        description=(
            "Cultura opcional para consulta de sinistralidade empírica PROAGRO no SICOR. "
            "Quando None, utiliza cultura_garantia_safra."
        ),
    )

    @field_validator("cultura_garantia_safra", "cultura_credito", mode="before")
    @classmethod
    def _reject_control_chars_cultura(cls, value: object) -> object:
        if isinstance(value, str) and any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
            raise ValueError("Caracteres de controle não são permitidos no nome da cultura.")
        return value

    @model_validator(mode="after")
    def _validate_consistency(self) -> CreditoSafraInput:
        if self.carencia_meses >= self.prazo_total_meses:
            raise ValueError(
                f"carencia_meses ({self.carencia_meses}) deve ser estritamente menor que "
                f"prazo_total_meses ({self.prazo_total_meses})."
            )
        if (
            self.area_plantada_garantia_safra_ha is not None
            and self.area_plantada_garantia_safra_ha > self.area_total_ha
        ):
            raise ValueError(
                f"area_plantada_garantia_safra_ha ({self.area_plantada_garantia_safra_ha} ha) "
                f"não pode exceder area_total_ha ({self.area_total_ha} ha)."
            )
        if (
            self.renda_familiar_mensal_brl is not None
            and self.aposentadoria_rural_mensal_brl > self.renda_familiar_mensal_brl
        ):
            raise ValueError(
                f"aposentadoria_rural_mensal_brl ({self.aposentadoria_rural_mensal_brl}) "
                f"não pode exceder renda_familiar_mensal_brl ({self.renda_familiar_mensal_brl})."
            )
        if self.renda_familiar_mensal_brl is None and self.aposentadoria_rural_mensal_brl > ZERO:
            raise ValueError(
                "Informe renda_familiar_mensal_brl ao preencher aposentadoria_rural_mensal_brl."
            )
        return self


class LinhaPlanoSafraAvaliada(StrictOutputModel):
    """Linha de crédito do Plano Safra com status de elegibilidade para o perfil."""

    codigo: str = Field(min_length=1)
    enquadramento: EnquadramentoPlanoSafra
    nome: str = Field(min_length=1)
    juros_nominal_anual_pct: Decimal = Field(ge=0)
    teto_operacao_brl: Decimal | None = Field(default=None, gt=0)
    observacao: str | None = None
    elegivel: bool
    motivos_inelegibilidade: list[str]


class ParcelaAmortizacao(StrictOutputModel):
    """Linha individual do cronograma exato de amortização SAC ou Price."""

    mes: int = Field(ge=1)
    em_carencia: bool
    saldo_devedor_inicial_brl: Decimal = Field(ge=0)
    juros_mes_brl: Decimal = Field(ge=0)
    amortizacao_brl: Decimal = Field(ge=0)
    prestacao_brl: Decimal = Field(ge=0)
    saldo_devedor_final_brl: Decimal = Field(ge=0)


class SimulacaoFinanciamento(StrictOutputModel):
    """Resumo e cronograma completo de financiamento em aritmética Decimal exata."""

    linha_codigo: str = Field(min_length=1)
    linha_nome: str = Field(min_length=1)
    linha_enquadramento: EnquadramentoPlanoSafra
    linha_elegivel: bool
    motivos_inelegibilidade_linha: list[str]
    sistema_amortizacao: SistemaAmortizacao
    juros_na_carencia: JurosCarencia
    prazo_total_meses: int = Field(ge=1)
    carencia_meses: int = Field(ge=0)
    meses_amortizacao: int = Field(ge=1)
    valor_financiado_brl: Decimal = Field(ge=0)
    principal_apos_carencia_brl: Decimal = Field(ge=0)
    taxa_nominal_anual_pct: Decimal = Field(ge=0)
    desconto_car_pp: Decimal = Field(ge=0)
    desconto_praticas_pp: Decimal = Field(ge=0)
    desconto_total_aplicado_pp: Decimal = Field(ge=0)
    taxa_efetiva_anual_pct: Decimal = Field(ge=0)
    taxa_piso_zero_aplicado: bool
    taxa_efetiva_mensal_pct: Decimal = Field(ge=0)
    formula_taxa_mensal: str = Field(min_length=1)
    juros_carencia_brl: Decimal = Field(ge=0)
    juros_capitalizados_carencia_brl: Decimal = Field(ge=0)
    juros_amortizacao_brl: Decimal = Field(ge=0)
    total_juros_brl: Decimal = Field(ge=0)
    total_amortizado_brl: Decimal = Field(ge=0)
    total_pago_brl: Decimal = Field(ge=0)
    primeira_prestacao_amortizacao_brl: Decimal = Field(ge=0)
    ultima_prestacao_brl: Decimal = Field(ge=0)
    parcelas: list[ParcelaAmortizacao]


class ProagroAvaliacao(StrictOutputModel):
    """Parâmetros, faixas referenciais e checklist do PROAGRO (Res. CMN 5.315/2026)."""

    resolucao: str = Field(min_length=1)
    provisional: bool
    exige_zarc: bool
    permite_vistoria_unica: bool
    exige_foto_geoespacial: bool
    vincula_prorrogacao_custeio: bool
    regime_hidrico: RegimeHidrico
    valor_custeio_referencia_brl: Decimal = Field(ge=0)
    aliquota_ref_min_pct: Decimal = Field(ge=0)
    aliquota_ref_max_pct: Decimal = Field(ge=0)
    aliquota_informada_pct: Decimal | None = Field(default=None, ge=0)
    adicional_estimado_min_brl: Decimal = Field(ge=0)
    adicional_estimado_max_brl: Decimal = Field(ge=0)
    adicional_estimado_brl: Decimal | None = Field(default=None, ge=0)
    enquadrado_zarc: bool | None = None
    foto_geoespacial_disponivel: bool
    solicitacao_prorrogacao: bool
    aliquota_ref_nota: str = Field(min_length=1)
    checklist: list[ActionStep]


class GarantiaSafraAvaliacao(StrictOutputModel):
    """Avaliação determinística de elegibilidade do Garantia-Safra 2026/2027."""

    safra: str = Field(min_length=1)
    provisional: bool
    status_elegibilidade: StatusGarantiaSafra
    elegivel: bool
    uf_elegivel: bool
    municipio_area_sudene: bool
    municipio_semiarido: bool
    municipio_elegivel: bool
    area_imovel_elegivel: bool
    area_plantada_min_ha: Decimal = Field(gt=0)
    area_plantada_max_ha: Decimal = Field(gt=0)
    area_plantada_informada_ha: Decimal | None = Field(default=None, gt=0)
    area_plantada_elegivel: bool | None = None
    salario_minimo_referencia_brl: Decimal = Field(gt=0)
    renda_max_sm: Decimal = Field(gt=0)
    renda_max_mensal_brl: Decimal = Field(gt=0)
    exclui_aposentadoria_rural: bool
    renda_familiar_mensal_brl: Decimal | None = Field(default=None, ge=0)
    aposentadoria_rural_excluida_brl: Decimal = Field(ge=0)
    renda_considerada_mensal_brl: Decimal | None = Field(default=None, ge=0)
    renda_elegivel: bool | None = None
    culturas_cobertas: list[str]
    cultura_informada: str | None = None
    cultura_elegivel: bool | None = None
    gatilho_perda_pct: Decimal = Field(gt=0, le=100)
    perda_municipal_estimada_pct: Decimal | None = Field(default=None, ge=0, le=100)
    gatilho_acionado: bool | None = None
    contribuicao_agricultor_brl: Decimal = Field(ge=0)
    contribuicao_municipio_brl: Decimal = Field(ge=0)
    contribuicao_estado_brl: Decimal = Field(ge=0)
    contribuicao_uniao_min_brl: Decimal = Field(ge=0)
    beneficio_valor_brl: Decimal = Field(gt=0)
    retorno_sobre_cota_agricultor: Decimal | None = Field(default=None, ge=0)
    motivos_inelegibilidade: list[str]
    criterios_pendentes: list[str]


class CreditoSafraResult(StrictOutputModel):
    """Saída determinística, imutável e 100% livre de float do módulo credito-safra."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    safra: str = Field(min_length=1)
    vigencia_inicio: date
    vigencia_fim: date
    code_muni: int = Field(ge=1000000, le=9999999)
    municipio_nome: str = Field(min_length=1)
    municipio_uf: UfBrasil
    mf_ha: Decimal = Field(gt=0)
    mf_source: str = Field(min_length=1)
    area_total_ha: Decimal = Field(gt=0)
    modulos_fiscais: Decimal = Field(ge=0)
    amazonia_legal: bool
    sudene: bool
    semiarido: bool
    enquadramento_plano_safra: EnquadramentoPlanoSafra
    atende_criterios_area_renda_pronaf: bool
    possui_caf_ativo: bool
    elegivel_pronaf_grupo_b: bool
    pronaf_limite_renda_bruta_anual_brl: Decimal = Field(gt=0)
    pronaf_b_limite_renda_bruta_anual_brl: Decimal = Field(gt=0)
    pronamp_limite_renda_bruta_anual_brl: Decimal = Field(gt=0)
    linhas_avaliadas: list[LinhaPlanoSafraAvaliada]
    simulacao: SimulacaoFinanciamento
    proagro: ProagroAvaliacao
    garantia_safra: GarantiaSafraAvaliacao
    referencia_sicor: SicorContextoCredito | None = None
    diferenca_p50_vs_teto_pp: Decimal | None = None
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "CreditoSafraInput",
    "CreditoSafraResult",
    "EnquadramentoPlanoSafra",
    "FinalidadeCredito",
    "GarantiaSafraAvaliacao",
    "JurosCarencia",
    "LinhaPlanoSafraAvaliada",
    "ParcelaAmortizacao",
    "ProagroAvaliacao",
    "RegimeHidrico",
    "SimulacaoFinanciamento",
    "SistemaAmortizacao",
    "StatusGarantiaSafra",
]
