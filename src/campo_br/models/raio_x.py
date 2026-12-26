"""Modelos Pydantic v2 estritos (Zero-PII) para o orquestrador Raio-X (WBS 3.6)."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictBool, StrictInt, field_validator, model_validator

from campo_br.core.citations import LegalCitation, StatutoryDeadline
from campo_br.core.money import CEM
from campo_br.models._base import StrictInputModel, StrictOutputModel, UfBrasil
from campo_br.models.contratos_agrarios import ModalidadeParceria
from campo_br.models.credito_safra import CreditoSafraResult
from campo_br.models.funrural import AnoReferenciaFunrural, FunruralResult
from campo_br.models.reforma_rural import ReformaRuralResult
from campo_br.models.terra_itr import (
    CodeMuniInput,
    PorteFundiario,
    RegiaoPequenaGleba,
    StrictDecimalInput,
)
from campo_br.models.zarc import HistoricoClimaticoMunicipal, ZarcResult

_MAX_VALOR_BRL = Decimal("1000000000000.00")  # R$ 1 trilhão
_MAX_AREA_HA = Decimal("100000000.00")  # 100 milhões de hectares
_MAX_REBANHO = 5_000_000
_MAX_POTENCIA_CV = Decimal("100000.00")

PerfilProdutorRaioX = Literal["pf_familiar_caf", "pf_produtor", "pj_rural"]
ModoVisaoRaioX = Literal["auto", "familiar", "medio_empresarial", "tecnico"]
TrilhaRaioX = Literal["familiar", "medio_empresarial", "tecnico"]
SeveridadeAlertaRaioX = Literal["critico", "alto", "medio", "info"]
ModuloRaioX = Literal[
    "terra-itr",
    "funrural",
    "reforma-rural",
    "credito-safra",
    "zarc",
    "raio-x",
    "contratos-agrarios",
    "pf-vs-pj-rural",
    "renegociacao-credito",
    "pecuaria",
    "pgpm-pgpaf",
    "energia-irrigacao",
]


class RaioXProdutorInput(StrictInputModel):
    """Entrada anônima (Zero-PII) para o diagnóstico unificado Raio-X em 1 tela.

    Nunca aceita CPF, CNPJ, código CAR, CCIR, NIRF/CIB, número de CAF/DAP,
    matrícula de imóvel, dados bancários ou coordenadas exatas privadas.
    """

    # 4 entradas principais (WBS 3.6)
    code_muni: CodeMuniInput = Field(description="Código IBGE municipal de 7 dígitos.")
    area_total_ha: StrictDecimalInput = Field(
        gt=0,
        le=_MAX_AREA_HA,
        description="Área total do imóvel rural em hectares (> 0).",
    )
    receita_bruta_anual_brl: StrictDecimalInput = Field(
        ge=0,
        le=_MAX_VALOR_BRL,
        description="Receita bruta anual (RBA) estimada da atividade rural em R$ (>= 0).",
    )
    perfil_produtor: PerfilProdutorRaioX = Field(
        description=(
            "Perfil jurídico/previdenciário do produtor: 'pf_familiar_caf' "
            "(mapeado para Segurado Especial / CAF ativo), 'pf_produtor' "
            "(contribuinte individual PF) ou 'pj_rural' (pessoa jurídica rural)."
        ),
    )

    # Enriquecimentos opcionais (100% Zero-PII)
    modo_visao: ModoVisaoRaioX = Field(
        default="auto",
        description=(
            "Modo de apresentação da trilha: 'auto' (detectado pelos módulos fiscais, "
            "RBA e perfil), 'familiar', 'medio_empresarial' ou 'tecnico'."
        ),
    )
    folha_salarial_anual_brl: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=_MAX_VALOR_BRL,
        description=(
            "Folha salarial anual estimada em R$ (>= 0) para o comparador FUNRURAL. "
            "Quando None, adota R$ 0,00 com lembrete informativo."
        ),
    )
    cultura_principal: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description=(
            "Cultura principal opcional para consulta ZARC e conferência no Garantia-Safra "
            "e catálogo PGPAF. Quando None, lista as culturas disponíveis no município e "
            "mantém zarc=None."
        ),
    )
    solo: str | None = Field(
        default=None,
        min_length=1,
        max_length=20,
        description="Classe de solo opcional para o ZARC (AD1-AD6 ou legado Tipo 1-3).",
    )
    percentual_renda_agropecuaria_pct: StrictDecimalInput = Field(
        default=CEM,
        ge=0,
        le=100,
        description="Percentual da renda anual originado da atividade agropecuária (0 a 100%).",
    )
    possui_car_validado: StrictBool = Field(
        default=False,
        description=(
            "Indica apenas se o imóvel possui CAR validado/regular (booleano estrito). "
            "Nunca informe o código do recibo do CAR."
        ),
    )
    incluir_clima_online: StrictBool = Field(
        default=False,
        description=(
            "Quando True e cultura_principal é informada, tenta consultar chuva 72h no "
            "Open-Meteo usando apenas o centróide público IBGE (sujeito a CAMPO_BR_OFFLINE). "
            "Desabilitado por padrão (offline-first)."
        ),
    )
    incluir_atlas_live: StrictBool = Field(
        default=False,
        description=(
            "Quando True e cultura_principal é informada, tenta ler alertas locais em "
            "atlas-risco-br/data/live_national.json. Desabilitado por padrão (offline-first)."
        ),
    )
    ano_referencia: AnoReferenciaFunrural | None = Field(
        default=None,
        description=(
            "Ano-calendário de referência do comparador FUNRURAL (2026 ou 2027). "
            "Quando None, é derivado da versão normativa TOML selecionada."
        ),
    )
    params_version: str | None = Field(
        default=None,
        min_length=1,
        max_length=32,
        description="Versão normativa TOML opcional (ex.: '2026-12', '2027-01') ou data ISO.",
    )

    # Enriquecimentos opcionais Raio-X v2 (WBS 11.3 — 100% retrocompatíveis e Zero-PII)
    tem_contrato_parceria: StrictBool = Field(
        default=False,
        description=(
            "Indica se há contrato de parceria rural para triagem de teto legal de cota-parte "
            "e risco de falsa parceria (Estatuto da Terra / Dec. nº 59.566/1966)."
        ),
    )
    cota_parte_parceria_pct: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=100,
        description=(
            "Percentual de cota-parte pactuado na parceria rural (> 0 e <= 100). "
            "Não identifique as partes do contrato."
        ),
    )
    modalidade_parceria: ModalidadeParceria = Field(
        default="terra_nua",
        description="Modalidade do art. 96, VI do Estatuto da Terra para teto de cota-parte.",
    )
    data_inicio_contrato: date | None = Field(
        default=None,
        description="Data opcional de início do contrato de parceria (YYYY-MM-DD).",
    )
    incluir_pf_vs_pj: StrictBool = Field(
        default=False,
        description=(
            "Quando True, orquestra o comparador PF vs. PJ Rural (Lucro Presumido e Lucro Real) "
            "para estimar economia tributária anual."
        ),
    )
    despesas_dedutiveis_anual_brl: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=_MAX_VALOR_BRL,
        description=(
            "Despesas operacionais anuais dedutíveis em R$ (opcional). Quando informadas, "
            "acionam o comparador PF vs. PJ Rural 2027."
        ),
    )
    saldo_devedor_rural_brl: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_VALOR_BRL,
        description=(
            "Saldo devedor estimado de crédito rural em R$ (opcional) para triagem de "
            "alongamento MCR 2-6-4 / Súmula 298 STJ e nota Lei nº 15.577/2026."
        ),
    )
    taxa_contratual_anual_pct: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=100,
        description=(
            "Taxa efetiva anual contratual do financiamento rural (% a.a., opcional) para "
            "simular alongamento no motor de renegociação."
        ),
    )
    area_pastagem_ha: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_AREA_HA,
        description="Área de pastagem declarada em hectares (opcional, <= area_total_ha).",
    )
    cabecas_bovinas_equivalentes: StrictInt | None = Field(
        default=None,
        ge=0,
        le=_MAX_REBANHO,
        description=(
            "Contagem agregada equivalente de bovinos adultos para triagem de lotação ITR "
            "(nunca informe brinco, SISBOV ou GTA)."
        ),
    )
    vacas_adultas: StrictInt | None = Field(
        default=None,
        ge=0,
        le=_MAX_REBANHO,
        description="Contagem agregada opcional de vacas adultas (cria/leite).",
    )
    bois_terminacao: StrictInt | None = Field(
        default=None,
        ge=0,
        le=_MAX_REBANHO,
        description="Contagem agregada opcional de bois em terminação/engorda.",
    )
    potencia_irrigacao_cv: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=_MAX_POTENCIA_CV,
        description=(
            "Potência instalada do conjunto motobomba/irrigação em cv (opcional; "
            "nunca informe código de instalação ou unidade consumidora)."
        ),
    )
    horas_irrigacao_dia: StrictDecimalInput | None = Field(
        default=None,
        gt=0,
        le=24,
        description="Horas diárias totais de funcionamento da irrigação (opcional, > 0 a 24).",
    )

    @field_validator("cultura_principal", "solo", mode="before")
    @classmethod
    def _reject_control_chars(cls, value: object) -> object:
        if isinstance(value, str) and any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in value):
            raise ValueError("Caracteres de controle não são permitidos neste campo.")
        return value

    @model_validator(mode="after")
    def _validate_v2_consistency(self) -> RaioXProdutorInput:
        if self.area_pastagem_ha is not None and self.area_pastagem_ha > self.area_total_ha:
            raise ValueError(
                f"area_pastagem_ha ({self.area_pastagem_ha} ha) não pode superar "
                f"area_total_ha ({self.area_total_ha} ha)."
            )
        return self


class TerraItrResumo(StrictOutputModel):
    """Projeção determinística e livre de ``float`` do resultado de Terra, ITR e RL."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    mf_ha: Decimal = Field(gt=0)
    mf_source: str = Field(min_length=1)
    modulos_fiscais: Decimal = Field(ge=0)
    porte_fundiario: PorteFundiario
    rl_percentual_obrigatorio: Decimal = Field(ge=0, le=100)
    rl_area_obrigatoria_ha: Decimal = Field(ge=0)
    rl_art67_elegivel: bool
    rl_marco_temporal_consolidacao: date
    rl_deficit_ha: Decimal | None = Field(default=None, ge=0)
    rl_excedente_ha: Decimal | None = Field(default=None, ge=0)
    pequena_gleba_regiao: RegiaoPequenaGleba
    pequena_gleba_limite_ha: Decimal = Field(gt=0)
    pequena_gleba_imune: bool
    area_tributavel_ha: Decimal = Field(ge=0)
    area_aproveitavel_ha: Decimal = Field(ge=0)
    vtnt_brl: Decimal | None = Field(default=None, ge=0)
    grau_utilizacao_pct: Decimal = Field(ge=0, le=100)
    aliquota_itr_pct: Decimal = Field(ge=0, le=100)
    itr_bruto_brl: Decimal | None = Field(default=None, ge=0)
    itr_devido_brl: Decimal | None = Field(default=None, ge=0)
    itr_minimo_aplicado: bool
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


class AlertaRaioX(StrictOutputModel):
    """Alerta estruturado e ranqueado por severidade e data-limite no Raio-X."""

    severidade: SeveridadeAlertaRaioX
    modulo: ModuloRaioX
    titulo: str = Field(min_length=1)
    detalhe: str = Field(min_length=1)
    data_limite: date | None = None
    provisional: bool = False
    deeplink: str = Field(min_length=1)


class OportunidadeV2RaioX(StrictOutputModel):
    """Resumo estruturado de alerta/oportunidade dos módulos complementares do Raio-X v2."""

    modulo: ModuloRaioX
    severidade: SeveridadeAlertaRaioX
    titulo: str = Field(min_length=1)
    resumo: str = Field(min_length=1)
    economia_estimada_brl: Decimal | None = Field(default=None, ge=0)
    regime_sugerido: str | None = None
    data_limite: date | None = None
    provisional: bool = False
    deeplink: str = Field(min_length=1)


class RaioXResult(StrictOutputModel):
    """Saída unificada, imutável e 100% livre de ``float`` do orquestrador Raio-X."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    ano_referencia: AnoReferenciaFunrural
    perfil_produtor: PerfilProdutorRaioX
    modo_visao_solicitado: ModoVisaoRaioX
    trilha_recomendada: TrilhaRaioX
    justificativa_trilha: str = Field(min_length=1)
    code_muni: int = Field(ge=1000000, le=9999999)
    municipio_nome: str = Field(min_length=1)
    municipio_uf: UfBrasil
    bioma: str = Field(min_length=1)
    mf_ha: Decimal = Field(gt=0)
    mf_source: str = Field(min_length=1)
    amazonia_legal: bool
    sudene: bool
    semiarido: bool
    centroide_ibge_lat: Decimal = Field(ge=-90, le=90)
    centroide_ibge_lon: Decimal = Field(ge=-180, le=180)
    terra_itr: TerraItrResumo
    funrural: FunruralResult
    reforma_rural: ReformaRuralResult
    credito_safra: CreditoSafraResult
    zarc: ZarcResult | None = None
    culturas_disponiveis_municipio: tuple[str, ...] = ()
    historico_climatico: HistoricoClimaticoMunicipal
    alertas_priorizados: list[AlertaRaioX]
    modulos_complementares_v2: list[OportunidadeV2RaioX] = Field(default_factory=list)
    links_modulos_v2: dict[str, str] = Field(default_factory=dict)
    prazos_consolidados: list[StatutoryDeadline]
    deeplinks: dict[str, str]
    atlas_risco_deeplink: str = Field(min_length=1)
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "AlertaRaioX",
    "ModoVisaoRaioX",
    "ModuloRaioX",
    "OportunidadeV2RaioX",
    "PerfilProdutorRaioX",
    "RaioXProdutorInput",
    "RaioXResult",
    "SeveridadeAlertaRaioX",
    "TerraItrResumo",
    "TrilhaRaioX",
]
