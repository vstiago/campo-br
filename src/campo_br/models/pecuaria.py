"""Modelos Pydantic v2 estritos (Zero-PII) para Pecuária (Corte & Leite) + ITR (UA/ha)."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictInt, model_validator

from campo_br.core.citations import LegalCitation
from campo_br.models._base import StrictInputModel, StrictOutputModel
from campo_br.models.terra_itr import CodeMuniInput, StrictDecimalInput

_MAX_AREA_HA = Decimal("1000000.00")
_MAX_VTN_BRL = Decimal("10000000000.00")
_MAX_PRECO_BRL = Decimal("1000000.00")
_MAX_CUSTO_LOTE_BRL = Decimal("1000000000.00")
_MAX_REBANHO = 5_000_000

AVISO_LEGAL_PECUARIA = (
    "Resultado informativo e educacional com base na Lei nº 9.393/1996, na IN SRF nº 256/2002 "
    "(Anexo I), no Manual DITR 2026 da Receita Federal e em referenciais zootécnicos da Embrapa "
    "(1 UA = 450 kg PV). Os índices reais de manejo e lotação dependem da capacidade de suporte "
    "local da pastagem, e a conferência fiscal definitiva do ITR exige o índice municipal exato "
    "do Anexo I da IN SRF nº 256/2002. Este cálculo NÃO substitui engenheiro agrônomo, "
    "zootecnista, médico veterinário, contador rural, EMATER/ATER ou orientação da Receita Federal."
)

RegiaoItrPecuaria = Literal[
    "amazonia_ocidental_pantanal",
    "amazonia_oriental_semiarido",
    "demais",
]
ZonaPecuariaCodigo = Literal["zp1", "zp2", "zp3", "zp4", "zp5"]
FaixaGuCodigo = Literal[">80", "65-80", "50-65", "30-50", "<=30"]
CompetenciaPecuaria = Literal["2026-12", "2027-01"]


class BoiGordoInput(StrictInputModel):
    """Parâmetros agregados de lote de boi gordo para cálculo de arrobas e margem."""

    quantidade_cabecas_venda: StrictInt = Field(
        default=0,
        ge=0,
        le=_MAX_REBANHO,
        description="Quantidade de animais no lote de venda (>= 0; nunca brinco ou SISBOV).",
    )
    peso_vivo_medio_kg: StrictDecimalInput = Field(
        gt=0,
        le=Decimal("2000.00"),
        description="Peso vivo médio por cabeça antes da quebra de transporte (kg).",
    )
    quebra_transporte_pct: StrictDecimalInput = Field(
        default=Decimal("0.00"),
        ge=0,
        lt=50,
        description="Quebra percentual de peso vivo no transporte até o frigorífico (0 a < 50%).",
    )
    rendimento_carcaca_pct: StrictDecimalInput = Field(
        gt=0,
        le=100,
        description="Rendimento de carcaça sobre o peso vivo pós-quebra (%, ex.: 52.00).",
    )
    preco_arroba_brl: StrictDecimalInput = Field(
        ge=0,
        le=_MAX_PRECO_BRL,
        description="Preço recebido por arroba (@ = 15 kg de carcaça) em R$.",
    )
    custo_total_lote_brl: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=_MAX_CUSTO_LOTE_BRL,
        description="Custo total estimado do lote em R$ (opcional).",
    )


class PecuariaLeiteInput(StrictInputModel):
    """Parâmetros agregados mensais/diários de pecuária leiteira (base 30 dias/mês)."""

    producao_diaria_litros: StrictDecimalInput = Field(
        ge=0,
        le=Decimal("1000000.00"),
        description="Produção média diária da propriedade em litros/dia (>= 0).",
    )
    custo_por_litro_brl: StrictDecimalInput = Field(
        ge=0,
        le=_MAX_PRECO_BRL,
        description="Custo variável operacional por litro em R$.",
    )
    preco_recebido_litro_brl: StrictDecimalInput = Field(
        ge=0,
        le=_MAX_PRECO_BRL,
        description="Preço médio recebido por litro em R$.",
    )
    custo_fixo_mensal_brl: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=_MAX_CUSTO_LOTE_BRL,
        description="Custo fixo mensal da atividade leiteira em R$ (opcional).",
    )


class PecuariaInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para pecuária (UA/ha, ITR, boi gordo e leite).

    Nunca aceita CPF, CNPJ, CAR, CCIR, NIRF/CIB, CAF/DAP, matrícula, SISBOV,
    brinco, GTA, inscrição estadual do produtor ou coordenadas exatas privadas.
    """

    code_muni: CodeMuniInput | None = Field(
        default=None,
        description=(
            "Código IBGE de 7 dígitos (opcional) para determinar a região de dispensa "
            "do índice de lotação do ITR (1.000/500/200 ha) e módulos fiscais."
        ),
    )
    regiao_itr: RegiaoItrPecuaria | None = Field(
        default=None,
        description=(
            "Região de dispensa do ITR caso não informe code_muni (ou para override): "
            "'amazonia_ocidental_pantanal', 'amazonia_oriental_semiarido' ou 'demais'."
        ),
    )
    area_total_imovel_ha: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_AREA_HA,
        description=(
            "Área total do imóvel rural em hectares (opcional). Necessária para verificar "
            "a dispensa legal do índice de lotação do ITR (< 1.000 / 500 / 200 ha) e a "
            "faixa progressiva da matriz 6x5."
        ),
    )
    area_pastagem_ha: StrictDecimalInput = Field(
        gt=0,
        le=_MAX_AREA_HA,
        description="Área de pastagem declarada em hectares (> 0).",
    )
    area_outras_utilizadas_ha: StrictDecimalInput = Field(
        default=Decimal("0.00"),
        ge=0,
        le=_MAX_AREA_HA,
        description="Outras áreas efetivamente utilizadas (lavoura, extrativismo, etc.) em ha.",
    )
    area_aproveitavel_total_ha: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_AREA_HA,
        description=(
            "Área aproveitável total do imóvel em ha (opcional). Se informada, compara o "
            "Grau de Utilização (GU) com pastagem declarada vs. pastagem aceita no ITR."
        ),
    )
    area_tributavel_ha: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_AREA_HA,
        description=(
            "Área tributável total do imóvel em ha (opcional, usada junto com vtn_total_brl "
            "para estimar o impacto monetário no ITR)."
        ),
    )
    vtn_total_brl: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=_MAX_VTN_BRL,
        description="Valor da Terra Nua (VTN) total do imóvel em R$ (opcional).",
    )
    zona_pecuaria: ZonaPecuariaCodigo = Field(
        default="zp3",
        description="Zona pecuária referencial provisória (zp1 a zp5, padrão 'zp3').",
    )
    indice_lotacao_override_cab_ha: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=Decimal("20.00"),
        description=(
            "Índice oficial exato de lotação mínima do município (cabeças ajustadas/ha, "
            "Anexo I da IN SRF nº 256/2002). Sobrescreve a tabela provisória ZP1-ZP5."
        ),
    )
    # Contagens agregadas de rebanho (nunca identificação individual de animais!)
    touros: StrictInt = Field(default=0, ge=0, le=_MAX_REBANHO)
    vacas: StrictInt = Field(default=0, ge=0, le=_MAX_REBANHO)
    bois_terminacao: StrictInt = Field(default=0, ge=0, le=_MAX_REBANHO)
    novilhos_recria: StrictInt = Field(default=0, ge=0, le=_MAX_REBANHO)
    bezerros: StrictInt = Field(default=0, ge=0, le=_MAX_REBANHO)
    equinos: StrictInt = Field(default=0, ge=0, le=_MAX_REBANHO)
    bubalinos: StrictInt = Field(default=0, ge=0, le=_MAX_REBANHO)
    ovinos_caprinos: StrictInt = Field(default=0, ge=0, le=_MAX_REBANHO)
    boi_gordo: BoiGordoInput | None = Field(
        default=None,
        description="Bloco opcional de cálculo de arrobas, receita e margem de boi gordo.",
    )
    leite: PecuariaLeiteInput | None = Field(
        default=None,
        description="Bloco opcional de margem e ponto de equilíbrio da pecuária leiteira.",
    )
    competencia: CompetenciaPecuaria | None = Field(
        default=None,
        description="Versão normativa opcional ('2026-12' ou '2027-01').",
    )

    @model_validator(mode="after")
    def _validate_consistency(self) -> PecuariaInput:
        area_util_decl = self.area_pastagem_ha + self.area_outras_utilizadas_ha
        if (
            self.area_aproveitavel_total_ha is not None
            and area_util_decl > self.area_aproveitavel_total_ha
        ):
            raise ValueError(
                f"Soma de area_pastagem_ha + area_outras_utilizadas_ha ({area_util_decl} ha) "
                "não pode superar area_aproveitavel_total_ha "
                f"({self.area_aproveitavel_total_ha} ha)."
            )
        if self.area_total_imovel_ha is not None:
            if area_util_decl > self.area_total_imovel_ha:
                raise ValueError(
                    f"Soma de area_pastagem_ha + area_outras_utilizadas_ha ({area_util_decl} ha) "
                    f"não pode superar area_total_imovel_ha ({self.area_total_imovel_ha} ha)."
                )
            if (
                self.area_aproveitavel_total_ha is not None
                and self.area_aproveitavel_total_ha > self.area_total_imovel_ha
            ):
                raise ValueError(
                    f"area_aproveitavel_total_ha ({self.area_aproveitavel_total_ha} ha) não pode "
                    f"superar area_total_imovel_ha ({self.area_total_imovel_ha} ha)."
                )
            if (
                self.area_tributavel_ha is not None
                and self.area_tributavel_ha > self.area_total_imovel_ha
            ):
                raise ValueError(
                    f"area_tributavel_ha ({self.area_tributavel_ha} ha) não pode superar "
                    f"area_total_imovel_ha ({self.area_total_imovel_ha} ha)."
                )
        if (
            self.area_tributavel_ha is not None
            and self.area_aproveitavel_total_ha is not None
            and self.area_aproveitavel_total_ha > self.area_tributavel_ha
        ):
            raise ValueError(
                f"area_aproveitavel_total_ha ({self.area_aproveitavel_total_ha} ha) não pode "
                f"superar area_tributavel_ha ({self.area_tributavel_ha} ha)."
            )
        return self


class CategoriaRebanhoResumo(StrictOutputModel):
    """Detalhamento auditável de uma categoria de rebanho (UA Embrapa vs. ITR)."""

    codigo: str = Field(min_length=1)
    nome: str = Field(min_length=1)
    quantidade: int = Field(ge=0)
    porte_itr: Literal["grande", "medio"]
    coef_ua: Decimal = Field(gt=0)
    ua_subtotal: Decimal = Field(ge=0)
    fator_itr: Decimal = Field(gt=0)
    cabecas_ajustadas_itr_subtotal: Decimal = Field(ge=0)


class LotacaoItrResumo(StrictOutputModel):
    """Avaliação da taxa de lotação mínima do ITR (IN SRF nº 256/2002)."""

    regiao_itr: RegiaoItrPecuaria
    regiao_justificativa: str = Field(min_length=1)
    limiar_dispensa_ha: Decimal = Field(gt=0)
    area_total_imovel_ha: Decimal | None = None
    dispensado_indice_lotacao: bool
    motivo_enquadramento: str = Field(min_length=1)
    zona_pecuaria: ZonaPecuariaCodigo
    zona_nome: str = Field(min_length=1)
    indice_origem: Literal["override_usuario", "zona_referencial_provisoria"]
    indice_lotacao_minimo_cab_ha: Decimal = Field(ge=0)
    indice_provisional: bool
    area_pastagem_declarada_ha: Decimal = Field(ge=0)
    area_pastagem_calculada_ha: Decimal = Field(ge=0)
    area_pastagem_aceita_itr_ha: Decimal = Field(ge=0)
    excedente_pastagem_nao_aceita_ha: Decimal = Field(ge=0)
    atende_lotacao_minima: bool


class ImpactoGuItrResumo(StrictOutputModel):
    """Comparativo exato de Grau de Utilização (GU) e alíquota do ITR."""

    area_aproveitavel_total_ha: Decimal = Field(ge=0)
    area_outras_utilizadas_ha: Decimal = Field(ge=0)
    area_utilizada_declarada_ha: Decimal = Field(ge=0)
    area_utilizada_aceita_itr_ha: Decimal = Field(ge=0)
    gu_declarado_pct: Decimal = Field(ge=0)
    faixa_gu_declarada: FaixaGuCodigo
    gu_aceito_itr_pct: Decimal = Field(ge=0)
    faixa_gu_aceita_itr: FaixaGuCodigo
    queda_faixa_gu: bool
    aliquota_itr_declarada_pct: Decimal | None = None
    aliquota_itr_aceita_itr_pct: Decimal | None = None
    houve_aumento_aliquota_itr: bool
    vtn_total_brl: Decimal | None = None
    vtnt_estimado_brl: Decimal | None = None
    itr_declarado_estimado_brl: Decimal | None = None
    itr_aceito_estimado_brl: Decimal | None = None
    impacto_itr_brl: Decimal | None = None


class BoiGordoResult(StrictOutputModel):
    """Resultados exatos para lote de boi gordo (@ = 15 kg de carcaça)."""

    quantidade_cabecas_venda: int = Field(ge=0)
    peso_vivo_medio_kg: Decimal = Field(ge=0)
    quebra_transporte_pct: Decimal = Field(ge=0)
    peso_vivo_pos_quebra_kg: Decimal = Field(ge=0)
    rendimento_carcaca_pct: Decimal = Field(ge=0)
    peso_carcaca_kg: Decimal = Field(ge=0)
    arrobas_liquidas_cab: Decimal = Field(ge=0)
    arrobas_liquidas_lote: Decimal = Field(ge=0)
    preco_arroba_brl: Decimal = Field(ge=0)
    receita_bruta_lote_brl: Decimal = Field(ge=0)
    custo_total_lote_brl: Decimal | None = None
    margem_lote_brl: Decimal | None = None
    margem_por_arroba_brl: Decimal | None = None
    arrobas_por_ha: Decimal | None = None
    receita_por_ha_brl: Decimal | None = None


class PecuariaLeiteResult(StrictOutputModel):
    """Resultados exatos para pecuária leiteira (base 30 dias/mês)."""

    dias_mes_base: int = Field(ge=28, le=31)
    producao_diaria_litros: Decimal = Field(ge=0)
    producao_mensal_litros: Decimal = Field(ge=0)
    custo_por_litro_brl: Decimal = Field(ge=0)
    preco_recebido_litro_brl: Decimal = Field(ge=0)
    margem_unitaria_litro_brl: Decimal
    receita_mensal_brl: Decimal = Field(ge=0)
    custo_variavel_mensal_brl: Decimal = Field(ge=0)
    custo_fixo_mensal_brl: Decimal | None = None
    margem_mensal_brl: Decimal
    ponto_equilibrio_litros_dia: Decimal | None = None


class PecuariaResult(StrictOutputModel):
    """Saída determinística, imutável e 100% livre de float do motor de pecuária."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    municipio_nome: str | None = None
    municipio_uf: str | None = None
    code_muni: int | None = None
    modulos_fiscais: Decimal | None = None
    ua_referencia_kg: Decimal = Field(gt=0)
    arroba_kg: Decimal = Field(gt=0)
    area_pastagem_ha: Decimal = Field(ge=0)
    cabecas_totais: int = Field(ge=0)
    cabecas_grande_porte: int = Field(ge=0)
    cabecas_medio_porte: int = Field(ge=0)
    ua_total: Decimal = Field(ge=0)
    ua_por_ha: Decimal = Field(ge=0)
    cabecas_ajustadas_itr: Decimal = Field(ge=0)
    lotacao_itr_cab_ha: Decimal = Field(ge=0)
    categorias: list[CategoriaRebanhoResumo]
    lotacao_itr: LotacaoItrResumo
    impacto_gu_itr: ImpactoGuItrResumo | None = None
    boi_gordo: BoiGordoResult | None = None
    leite: PecuariaLeiteResult | None = None
    nota_ua_vs_itr: str = Field(min_length=1)
    nota_zonas_pecuaria: str = Field(min_length=1)
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "AVISO_LEGAL_PECUARIA",
    "BoiGordoInput",
    "BoiGordoResult",
    "CategoriaRebanhoResumo",
    "CompetenciaPecuaria",
    "FaixaGuCodigo",
    "ImpactoGuItrResumo",
    "LotacaoItrResumo",
    "PecuariaInput",
    "PecuariaLeiteInput",
    "PecuariaLeiteResult",
    "PecuariaResult",
    "RegiaoItrPecuaria",
    "ZonaPecuariaCodigo",
]
