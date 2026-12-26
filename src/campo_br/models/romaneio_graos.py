"""Modelos Pydantic v2 estritos (Zero-PII) para Conferência de Romaneio & Desconto de Grãos."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictInt, model_validator

from campo_br.core.citations import LegalCitation
from campo_br.models._base import StrictInputModel, StrictOutputModel
from campo_br.models.terra_itr import StrictDecimalInput

_MAX_PESO_KG = Decimal("1000000.00")  # 1.000 toneladas por carga
_MAX_PRECO_SACA_BRL = Decimal("100000.00")

AVISO_LEGAL_ROMANEIO_GRAOS = (
    "Resultado informativo e educacional com base na Lei nº 9.972/2000 e nas Instruções "
    "Normativas de classificação vegetal do MAPA (IN nº 11/2007 alt. IN nº 37/2007, IN nº 60/2011, "
    "IN nº 6/2009, IN nº 12/2008 e IN nº 38/2010). Este cálculo NÃO substitui laudo oficial de "
    "classificação vegetal emitido por entidade credenciada no MAPA, pesagem em balança aferida "
    "pelo INMETRO, contrato de armazenagem ou orientação de engenheiro agrônomo."
)

CulturaRomaneio = Literal["soja", "milho", "arroz", "feijao", "trigo"]
ModoDescontoRomaneio = Literal["cascata", "linear"]
OrdemAplicacaoRomaneio = Literal["umidade_impureza_avariados", "impureza_umidade_avariados"]
StatusConferenciaRomaneio = Literal[
    "nao_informado",
    "compativel",
    "desconto_maior_no_romaneio",
    "desconto_menor_no_romaneio",
]
CompetenciaRomaneio = Literal["2026-12", "2027-01"]


class RomaneioGraosInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para conferência de romaneio e desconto de grãos.

    Nunca aceita placa, motorista, cerealista, CNPJ do armazém, número do romaneio,
    chave NF-e/NFP-e, CPF, nome de fazenda ou coordenadas exatas privadas.
    """

    cultura: CulturaRomaneio = Field(
        description="Cultura analisada: 'soja', 'milho', 'arroz', 'feijao' ou 'trigo'."
    )
    peso_bruto_kg: StrictDecimalInput = Field(
        gt=0,
        le=_MAX_PESO_KG,
        description="Peso bruto da carga (caminhão + grão) em kg (> 0).",
    )
    tara_kg: StrictDecimalInput = Field(
        default=Decimal("0.00"),
        ge=0,
        le=_MAX_PESO_KG,
        description="Tara do veículo em kg (>= 0 e estritamente menor que peso_bruto_kg).",
    )
    umidade_pct: StrictDecimalInput = Field(
        ge=0,
        lt=100,
        description="Umidade apurada na amostra (% de 0 a < 100).",
    )
    impureza_pct: StrictDecimalInput = Field(
        default=Decimal("0.00"),
        ge=0,
        le=100,
        description="Matérias estranhas e impurezas apuradas na amostra (%).",
    )
    avariados_pct: StrictDecimalInput = Field(
        default=Decimal("0.00"),
        ge=0,
        le=100,
        description="Total de grãos avariados apurados na amostra (%).",
    )
    ardidos_pct: StrictDecimalInput = Field(
        default=Decimal("0.00"),
        ge=0,
        le=100,
        description=(
            "Percentual de grãos ardidos/queimados (apenas para alerta frente ao sublimite "
            "MAPA; não é somado novamente aos avariados)."
        ),
    )
    esverdeados_pct: StrictDecimalInput = Field(
        default=Decimal("0.00"),
        ge=0,
        le=100,
        description=(
            "Percentual de grãos esverdeados (apenas para alerta frente ao sublimite MAPA)."
        ),
    )
    quebrados_pct: StrictDecimalInput = Field(
        default=Decimal("0.00"),
        ge=0,
        le=100,
        description=(
            "Percentual de grãos quebrados/partidos/amassados (apenas para alerta frente "
            "ao sublimite MAPA)."
        ),
    )
    modo_desconto: ModoDescontoRomaneio = Field(
        default="cascata",
        description=(
            "Método de desconto: 'cascata' (sequencial/físico oficial, padrão) ou 'linear' "
            "(soma simples educativa)."
        ),
    )
    ordem_aplicacao: OrdemAplicacaoRomaneio = Field(
        default="umidade_impureza_avariados",
        description=(
            "Ordem de aplicação das etapas na tabela sequencial: "
            "'umidade_impureza_avariados' ou 'impureza_umidade_avariados'."
        ),
    )
    umidade_base_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        lt=100,
        description=(
            "Tolerância/umidade base contratual (%). Quando omitida, usa a referência MAPA no TOML."
        ),
    )
    impureza_base_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "Tolerância base de impureza (%). Quando omitida, usa a referência MAPA no TOML."
        ),
    )
    avariados_base_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "Tolerância base de avariados (%). Quando omitida, usa a referência MAPA no TOML."
        ),
    )
    quebra_tecnica_mensal_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        lt=100,
        description=(
            "Quebra técnica mensal de armazenagem (% ao mês, composta). "
            "Quando omitida, usa o padrão do TOML (0,30%/mês)."
        ),
    )
    meses_armazenagem: StrictInt = Field(
        default=0,
        ge=0,
        le=60,
        description="Meses de armazenagem para cálculo da quebra técnica composta (0 a 60).",
    )
    preco_saca_brl: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=_MAX_PRECO_SACA_BRL,
        description="Preço de referência da saca de 60 kg em R$ (opcional).",
    )
    peso_liquido_romaneio_kg: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_PESO_KG,
        description=(
            "Peso líquido informado no romaneio do armazém em kg (opcional), "
            "para conferência automática de divergência."
        ),
    )
    competencia: CompetenciaRomaneio | None = Field(
        default=None,
        description="Versão normativa opcional ('2026-12' ou '2027-01').",
    )

    @model_validator(mode="after")
    def _validate_consistency(self) -> RomaneioGraosInput:
        if self.peso_bruto_kg <= self.tara_kg:
            raise ValueError(
                f"peso_bruto_kg ({self.peso_bruto_kg}) deve ser estritamente maior que "
                f"tara_kg ({self.tara_kg})."
            )
        return self


class EtapaDescontoRomaneio(StrictOutputModel):
    """Detalhamento auditável de uma etapa de desconto de classificação ou armazenagem."""

    etapa: str = Field(min_length=1)
    peso_antes_kg: Decimal = Field(ge=0)
    taxa_pct: Decimal = Field(ge=0)
    taxa_pct_precisa: Decimal = Field(ge=0)
    desconto_kg: Decimal = Field(ge=0)
    peso_depois_kg: Decimal = Field(ge=0)
    observacao: str = Field(min_length=1)


class ComparativoCascataLinear(StrictOutputModel):
    """Comparação educativa entre o método físico sequencial (cascata) e a soma linear."""

    peso_liquido_cascata_kg: Decimal = Field(ge=0)
    peso_liquido_linear_kg: Decimal = Field(ge=0)
    diferenca_cascata_vs_linear_kg: Decimal
    diferenca_cascata_vs_linear_sacas: Decimal
    diferenca_cascata_vs_linear_brl: Decimal | None = None


class ConferenciaRomaneioResumo(StrictOutputModel):
    """Conferência entre o peso líquido calculado e o informado no romaneio."""

    peso_liquido_romaneio_kg: Decimal | None = None
    peso_liquido_calculado_kg: Decimal = Field(ge=0)
    tolerancia_kg: Decimal = Field(ge=0)
    divergencia_kg: Decimal | None = None
    divergencia_sacas: Decimal | None = None
    divergencia_brl: Decimal | None = None
    status_conferencia: StatusConferenciaRomaneio
    resumo: str = Field(min_length=1)


class EnquadramentoMapaResumo(StrictOutputModel):
    """Verificação educativa dos teores apurados frente aos limites referenciais da IN MAPA."""

    cultura: CulturaRomaneio
    cultura_nome: str = Field(min_length=1)
    norma: str = Field(min_length=1)
    referencia_tipo: str = Field(min_length=1)
    provisional: bool
    dentro_padrao_base: bool
    itens_acima_limite: list[str]
    observacao: str = Field(min_length=1)


class RomaneioGraosResult(StrictOutputModel):
    """Saída determinística, imutável e 100% livre de float de romaneio-graos."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    cultura: CulturaRomaneio
    modo_desconto: ModoDescontoRomaneio
    ordem_aplicacao: OrdemAplicacaoRomaneio
    saca_kg: Decimal = Field(gt=0)
    peso_bruto_kg: Decimal = Field(gt=0)
    tara_kg: Decimal = Field(ge=0)
    peso_carga_kg: Decimal = Field(gt=0)
    umidade_apurada_pct: Decimal = Field(ge=0)
    umidade_base_pct: Decimal = Field(ge=0)
    impureza_apurada_pct: Decimal = Field(ge=0)
    impureza_base_pct: Decimal = Field(ge=0)
    avariados_apurada_pct: Decimal = Field(ge=0)
    avariados_base_pct: Decimal = Field(ge=0)
    quebra_umidade_pct: Decimal = Field(ge=0)
    quebra_umidade_pct_precisa: Decimal = Field(ge=0)
    excesso_impureza_pct: Decimal = Field(ge=0)
    excesso_avariados_pct: Decimal = Field(ge=0)
    quebra_tecnica_mensal_pct: Decimal = Field(ge=0)
    meses_armazenagem: int = Field(ge=0)
    quebra_tecnica_acumulada_pct: Decimal = Field(ge=0)
    peso_pos_classificacao_kg: Decimal = Field(ge=0)
    peso_liquido_kg: Decimal = Field(ge=0)
    desconto_total_kg: Decimal = Field(ge=0)
    desconto_total_pct: Decimal = Field(ge=0)
    sacas_carga: Decimal = Field(ge=0)
    sacas_liquidas: Decimal = Field(ge=0)
    sacas_descontadas: Decimal = Field(ge=0)
    preco_saca_brl: Decimal | None = None
    valor_bruto_carga_brl: Decimal | None = None
    valor_descontado_brl: Decimal | None = None
    valor_liquido_brl: Decimal | None = None
    etapas: list[EtapaDescontoRomaneio]
    comparativo_cascata_linear: ComparativoCascataLinear
    conferencia: ConferenciaRomaneioResumo
    enquadramento_mapa: EnquadramentoMapaResumo
    nota_formula_umidade: str = Field(min_length=1)
    nota_quebra_tecnica: str = Field(min_length=1)
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "AVISO_LEGAL_ROMANEIO_GRAOS",
    "ComparativoCascataLinear",
    "CompetenciaRomaneio",
    "ConferenciaRomaneioResumo",
    "CulturaRomaneio",
    "EnquadramentoMapaResumo",
    "EtapaDescontoRomaneio",
    "ModoDescontoRomaneio",
    "OrdemAplicacaoRomaneio",
    "RomaneioGraosInput",
    "RomaneioGraosResult",
    "StatusConferenciaRomaneio",
]
