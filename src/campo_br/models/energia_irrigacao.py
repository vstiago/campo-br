"""Modelos Pydantic v2 estritos (Zero-PII) para Energia Elétrica Rural & Irrigação."""

from __future__ import annotations

from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictBool, StrictInt, field_validator

from campo_br.catalog.aneel import AneelContextoMunicipio
from campo_br.core.citations import LegalCitation
from campo_br.models._base import StrictInputModel, StrictOutputModel
from campo_br.models.terra_itr import CodeMuniInput, StrictDecimalInput

AVISO_LEGAL_ENERGIA_IRRIGACAO = (
    "Simulação informativa e educacional baseada na REN ANEEL nº 1.000/2021 (arts. 186 e 207), "
    "na Lei nº 10.438/2002 (art. 25, § 3º), no Decreto nº 7.891/2013, na Lei nº 15.235/2025, "
    "na REN ANEEL nº 1.147/2025, na Portaria Normativa MME nº 137/2026 e na REN ANEEL "
    "nº 1.162/2026. As tarifas finais variam conforme distribuidora local, bandeira tarifária, "
    "demanda contratada (Grupo A) e tributos estaduais/federais (ICMS, PIS e COFINS). "
    "Este cálculo NÃO substitui análise da concessionária de energia, engenheiro eletricista, "
    "engenheiro agrônomo, contador rural, EMATER/ATER ou órgão ambiental competente."
)

CompetenciaEnergia = Literal["2026-12", "2027-01"]
UnidadePotencia = Literal["cv", "kw"]
AtividadeEnergiaIrrigacao = Literal["irrigacao", "aquicultura"]
RegiaoTarifariaEnergia = Literal[
    "nordeste_mg_poligono",
    "norte_centro_oeste_mg_demais",
    "demais_regioes",
]
GrupoTarifarioEnergia = Literal["grupo_a", "grupo_b"]
StatusChecklistItem = Literal["ok", "pendente", "atencao", "bloqueante"]

_MAX_POTENCIA = Decimal("100000")
_MAX_TARIFA = Decimal("20")
_MAX_INVESTIMENTO = Decimal("10000000")


class EnergiaIrrigacaoInput(StrictInputModel):
    """Entrada anônima para simulação de desconto tarifário em irrigação/aquicultura."""

    potencia_valor: StrictDecimalInput = Field(
        gt=0,
        le=_MAX_POTENCIA,
        description="Potência instalada do conjunto motobomba/aerador (> 0 a 100.000).",
    )
    unidade_potencia: UnidadePotencia = Field(
        default="cv",
        description="Unidade da potência informada: 'cv' (1 cv = 0,7355 kW) ou 'kw'.",
    )
    rendimento_motor_pct: StrictDecimalInput = Field(
        default=Decimal("100.00"),
        ge=1,
        le=100,
        description=(
            "Rendimento do motor elétrico (%, 1 a 100). A potência elétrica puxada da rede "
            "é calculada como potência mecânica / (rendimento / 100)."
        ),
    )
    horas_diarias_totais: StrictDecimalInput = Field(
        gt=0,
        le=24,
        description="Total de horas diárias de funcionamento do equipamento (> 0 a 24).",
    )
    horas_diarias_beneficio: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=24,
        description=(
            "Horas diárias alocadas no horário especial com benefício (opcional; se omitido, "
            "aplica automaticamente min(horas_diarias_totais, 8,50))."
        ),
    )
    dias_mes: StrictInt = Field(
        default=30,
        ge=1,
        le=31,
        description="Quantidade de dias de operação no mês (1 a 31; padrão 30).",
    )
    tarifa_brl_kwh: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=_MAX_TARIFA,
        description=(
            "Tarifa cheia em R$/kWh SEM desconto (opcional; se omitido, usa mediana ilustrativa "
            "editável do arquivo TOML)."
        ),
    )
    atividade: AtividadeEnergiaIrrigacao = Field(
        default="irrigacao",
        description="Atividade elegível: 'irrigacao' ou 'aquicultura'.",
    )
    regiao_tarifaria: RegiaoTarifariaEnergia = Field(
        default="demais_regioes",
        description=(
            "Região tarifária conforme REN ANEEL nº 1.000/2021, art. 186: "
            "'nordeste_mg_poligono', 'norte_centro_oeste_mg_demais' ou 'demais_regioes'."
        ),
    )
    grupo_tarifario: GrupoTarifarioEnergia = Field(
        default="grupo_b",
        description="Grupo tarifário da unidade: 'grupo_a' (alta/média) ou 'grupo_b' (baixa).",
    )
    investimento_automacao_brl: StrictDecimalInput | None = Field(
        default=None,
        ge=0,
        le=_MAX_INVESTIMENTO,
        description=(
            "Investimento opcional em timer, automação ou adequação de medição (R$) "
            "para cálculo de payback simples."
        ),
    )
    classe_rural_ativa: StrictBool = False
    possui_licenca_ambiental: StrictBool = False
    possui_outorga_agua: StrictBool = False
    dispensa_licenca_ou_outorga: StrictBool = False
    medicao_separada_ou_programada: StrictBool = False
    inclui_carregamento_bateria_bess: StrictBool = False
    competencia: CompetenciaEnergia | None = Field(
        default=None,
        description="Versão normativa opcional ('2026-12' ou '2027-01').",
    )
    code_muni: CodeMuniInput | None = Field(
        default=None,
        description=(
            "Código IBGE municipal opcional (7 dígitos) para consultar tarifa rural "
            "homologada ANEEL (B2 Rural / A4 Verde Fora Ponta)."
        ),
    )
    distribuidora_sigla: str | None = Field(
        default=None,
        min_length=1,
        max_length=60,
        description=(
            "Sigla, nome ou ID opcional da distribuidora para desempate em municípios "
            "atendidos por mais de uma concessionária/permissionária (1:N)."
        ),
    )

    @field_validator("distribuidora_sigla", mode="before")
    @classmethod
    def _reject_control_chars_distribuidora(cls, value: object) -> object:
        if isinstance(value, str) and any(ord(ch) < 32 or ord(ch) == 127 for ch in value):
            raise ValueError("Caracteres de controle não são permitidos na distribuidora.")
        return value


class ChecklistEnquadramentoItem(StrictOutputModel):
    """Item estruturado do checklist regulatório de elegibilidade e manutenção."""

    codigo: str = Field(min_length=1)
    titulo: str = Field(min_length=1)
    status: StatusChecklistItem
    detalhe: str = Field(min_length=1)
    base_legal: str = Field(min_length=1)


class EnergiaIrrigacaoResult(StrictOutputModel):
    """Saída determinística e imutável da simulação de energia rural & irrigação."""

    versao_parametros: str = Field(min_length=1)
    provisional: bool
    atividade: AtividadeEnergiaIrrigacao
    regiao_tarifaria: RegiaoTarifariaEnergia
    regiao_nome: str = Field(min_length=1)
    grupo_tarifario: GrupoTarifarioEnergia
    unidade_potencia: UnidadePotencia
    potencia_informada: Decimal = Field(ge=0)
    rendimento_motor_pct: Decimal = Field(ge=1, le=100)
    potencia_mecanica_kw: Decimal = Field(ge=0)
    potencia_eletrica_kw: Decimal = Field(ge=0)
    dias_mes: StrictInt = Field(ge=1, le=31)
    horas_diarias_totais: Decimal = Field(ge=0)
    horas_diarias_beneficio_solicitadas: Decimal = Field(ge=0)
    horas_beneficio_limite_legal: Decimal = Field(ge=0)
    horas_beneficio_aplicadas: Decimal = Field(ge=0)
    horas_fora_beneficio: Decimal = Field(ge=0)
    teto_horas_excedido: bool
    tarifa_brl_kwh: Decimal = Field(ge=0)
    usou_tarifa_referencia: bool
    desconto_pct: Decimal = Field(ge=0, le=100)
    consumo_mensal_total_kwh: Decimal = Field(ge=0)
    consumo_mensal_beneficio_kwh: Decimal = Field(ge=0)
    consumo_mensal_fora_kwh: Decimal = Field(ge=0)
    custo_sem_beneficio_mensal_brl: Decimal = Field(ge=0)
    economia_mensal_brl: Decimal = Field(ge=0)
    custo_com_beneficio_mensal_brl: Decimal = Field(ge=0)
    economia_anual_brl: Decimal = Field(ge=0)
    custo_sem_beneficio_anual_brl: Decimal = Field(ge=0)
    custo_com_beneficio_anual_brl: Decimal = Field(ge=0)
    investimento_automacao_brl: Decimal | None = Field(default=None, ge=0)
    payback_simples_meses: Decimal | None = Field(default=None, ge=0)
    revisao_cadastral_anos: StrictInt = Field(ge=1)
    aviso_previo_revisao_meses: StrictInt = Field(ge=1)
    max_periodos_flexiveis_mme137: StrictInt = Field(ge=1)
    nota_formula: str = Field(min_length=1)
    nota_extincao_b2_rural: str = Field(min_length=1)
    checklist_enquadramento: list[ChecklistEnquadramentoItem]
    referencia_aneel: AneelContextoMunicipio | None = None
    alertas: list[str]
    citacoes: list[LegalCitation]
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "AVISO_LEGAL_ENERGIA_IRRIGACAO",
    "AtividadeEnergiaIrrigacao",
    "ChecklistEnquadramentoItem",
    "CompetenciaEnergia",
    "EnergiaIrrigacaoInput",
    "EnergiaIrrigacaoResult",
    "GrupoTarifarioEnergia",
    "RegiaoTarifariaEnergia",
    "StatusChecklistItem",
    "UnidadePotencia",
]
