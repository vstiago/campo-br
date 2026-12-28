"""Carregador versionado dos parâmetros normativos TOML do campo-br."""

from __future__ import annotations

import re
import tomllib
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import lru_cache
from importlib.resources import files
from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, StrictInt, model_validator

from campo_br.models._base import StrictOutputModel, UfBrasil

_CANONICAL_DECIMAL_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_PGPM_PGPAF_VERSION_RE = re.compile(r"pgpm-pgpaf-[0-9]{4}-[0-9]{2}", re.ASCII)


def _parse_strict_decimal(value: object) -> Decimal:
    """Converte ``Decimal``, ``int`` ou string decimal canônica (rejeita ``float``/``bool``)."""
    if isinstance(value, bool):
        raise ValueError("Valor booleano não é permitido em campo decimal.")
    if isinstance(value, float):
        raise ValueError(
            "Valor float não é permitido nos parâmetros TOML; use string decimal exata."
        )
    if isinstance(value, Decimal):
        if not value.is_finite():
            raise ValueError("Valor Decimal deve ser finito.")
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, str):
        stripped = value.strip()
        if not _CANONICAL_DECIMAL_RE.fullmatch(stripped):
            raise ValueError(
                f"String decimal inválida {value!r}; use ponto decimal canônico (ex.: '1621.00')."
            )
        try:
            dec = Decimal(stripped)
        except InvalidOperation as exc:
            raise ValueError(f"Não foi possível converter {value!r} para Decimal.") from exc
        if not dec.is_finite():
            raise ValueError("Valor Decimal deve ser finito.")
        return dec
    raise ValueError(f"Tipo inválido para campo decimal: {type(value).__name__}.")


StrictDecimal = Annotated[Decimal, BeforeValidator(_parse_strict_decimal)]


class MetaParams(StrictOutputModel):
    """Metadados e proveniência de uma versão normativa TOML."""

    version: str = Field(min_length=1)
    effective_from: date
    provisional: bool
    description: str = Field(min_length=1)
    legal_sources: list[str] = Field(min_length=1)


class SalarioMinimoParams(StrictOutputModel):
    """Parâmetros do Salário Mínimo Nacional."""

    valor: StrictDecimal = Field(gt=0)
    provisional: bool
    legal_basis: str = Field(min_length=1)


class FunruralAliquota(StrictOutputModel):
    """Decomposição exata de alíquota de comercialização do FUNRURAL (%)."""

    prev: StrictDecimal = Field(ge=0)
    rat: StrictDecimal = Field(ge=0)
    senar: StrictDecimal = Field(ge=0)
    total: StrictDecimal = Field(ge=0)
    provisional: bool

    @model_validator(mode="after")
    def _validate_exact_sum(self) -> FunruralAliquota:
        expected = self.prev + self.rat + self.senar
        if expected != self.total:
            raise ValueError(
                f"Soma FUNRURAL inconsistente: prev({self.prev}) + rat({self.rat}) + "
                f"senar({self.senar}) = {expected}, mas total={self.total}."
            )
        return self


class FunruralParams(StrictOutputModel):
    """Parâmetros do FUNRURAL (comercialização vs. folha patronal)."""

    pf_jan_fev: FunruralAliquota
    pf_mar_dez: FunruralAliquota
    pj_jan_fev: FunruralAliquota
    pj_mar_dez: FunruralAliquota
    segurado_especial: FunruralAliquota
    folha_patronal_pct: StrictDecimal = Field(ge=0)
    rat_padrao_pct: StrictDecimal = Field(ge=0)
    fap_padrao: StrictDecimal = Field(ge=0)
    data_vigencia_lc239: date
    prazo_opcao_janeiro_2027: date
    provisional: bool
    legal_basis: str = Field(min_length=1)


class CreditoPresumidoGrupo(StrictOutputModel):
    """Percentual oficial C de crédito presumido (Portaria MF/CGIBS nº 17/2026)."""

    codigo: str = Field(min_length=1)
    nome: str = Field(min_length=1)
    cbs_pct: StrictDecimal = Field(ge=0, le=100)
    ibs_pct: StrictDecimal = Field(ge=0, le=100)
    total_pct: StrictDecimal = Field(ge=0, le=100)
    exemplos: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_exact_sum(self) -> CreditoPresumidoGrupo:
        expected = self.cbs_pct + self.ibs_pct
        if expected != self.total_pct:
            raise ValueError(
                f"Soma de crédito presumido inconsistente em '{self.codigo}': "
                f"cbs_pct({self.cbs_pct}) + ibs_pct({self.ibs_pct}) = {expected}, "
                f"mas total_pct={self.total_pct}."
            )
        return self


class ReformaRuralParams(StrictOutputModel):
    """Parâmetros da Reforma Tributária no campo (LC nº 214/2025)."""

    limite_nao_contribuinte_anual: StrictDecimal = Field(gt=0)
    dispensa_cnpj_ate: date
    cbs_referencia_pct: StrictDecimal = Field(ge=0)
    cbs_efetiva_pct: StrictDecimal = Field(ge=0)
    ibs_teste_pct: StrictDecimal = Field(ge=0)
    redutor_agro_alimentos_pct: StrictDecimal = Field(ge=0, le=100)
    inicio_cobranca_efetiva: date
    credito_presumido_c_default_pct: StrictDecimal = Field(ge=0, le=100)
    credito_presumido_grupos: tuple[CreditoPresumidoGrupo, ...] = ()
    nota_transicao: str = Field(min_length=1)
    provisional: bool
    legal_basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_unique_grupos(self) -> ReformaRuralParams:
        codigos = [grupo.codigo for grupo in self.credito_presumido_grupos]
        if len(codigos) != len(set(codigos)):
            raise ValueError("Códigos de grupos de crédito presumido devem ser únicos.")
        return self


class PlanoSafraLinha(StrictOutputModel):
    """Linha de financiamento do Plano Safra."""

    codigo: str = Field(min_length=1)
    enquadramento: Literal["pronaf", "pronamp", "empresarial"]
    nome: str = Field(min_length=1)
    juros_anual_pct: StrictDecimal = Field(ge=0)
    teto_operacao: StrictDecimal | None = Field(default=None, gt=0)
    observacao: str | None = None


class PlanoSafraParams(StrictOutputModel):
    """Parâmetros gerais e tabela de linhas do Plano Safra."""

    safra: str = Field(min_length=1)
    vigencia_inicio: date
    vigencia_fim: date
    pronaf_max_modulos_fiscais: StrictDecimal = Field(gt=0)
    pronaf_min_pct_renda_rural: StrictDecimal = Field(ge=0, le=100)
    pronaf_limite_renda_bruta_anual: StrictDecimal = Field(gt=0)
    pronaf_b_limite_renda_bruta_anual: StrictDecimal = Field(gt=0)
    pronamp_limite_renda_bruta_anual: StrictDecimal = Field(gt=0)
    pronamp_min_pct_renda_rural: StrictDecimal = Field(ge=0, le=100)
    desconto_car_regular_pp: StrictDecimal = Field(ge=0)
    desconto_praticas_sustentaveis_pp: StrictDecimal = Field(ge=0)
    linhas: list[PlanoSafraLinha] = Field(min_length=1)
    provisional: bool
    legal_basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_plano_safra(self) -> PlanoSafraParams:
        if self.vigencia_inicio > self.vigencia_fim:
            raise ValueError("vigencia_inicio não pode ser posterior a vigencia_fim.")
        codigos = [linha.codigo for linha in self.linhas]
        if len(codigos) != len(set(codigos)):
            raise ValueError("Códigos de linhas do Plano Safra devem ser únicos.")
        return self


class ProagroParams(StrictOutputModel):
    """Parâmetros e alíquotas referenciais do PROAGRO (MCR 12-10)."""

    resolucao: str = Field(min_length=1)
    exige_zarc: bool
    permite_vistoria_unica: bool
    exige_foto_geoespacial: bool
    vincula_prorrogacao_custeio: bool
    aliquota_ref_sequeiro_min_pct: StrictDecimal = Field(ge=0)
    aliquota_ref_sequeiro_max_pct: StrictDecimal = Field(ge=0)
    aliquota_ref_irrigado_min_pct: StrictDecimal = Field(ge=0)
    aliquota_ref_irrigado_max_pct: StrictDecimal = Field(ge=0)
    aliquota_ref_nota: str = Field(min_length=1)
    provisional: bool
    legal_basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_ranges(self) -> ProagroParams:
        if self.aliquota_ref_sequeiro_min_pct > self.aliquota_ref_sequeiro_max_pct:
            raise ValueError("aliquota_ref_sequeiro_min_pct maior que o máximo.")
        if self.aliquota_ref_irrigado_min_pct > self.aliquota_ref_irrigado_max_pct:
            raise ValueError("aliquota_ref_irrigado_min_pct maior que o máximo.")
        return self


class GarantiaSafraParams(StrictOutputModel):
    """Parâmetros do programa Garantia-Safra."""

    safra: str = Field(min_length=1)
    gatilho_perda_pct: StrictDecimal = Field(gt=0, le=100)
    beneficio_valor: StrictDecimal = Field(gt=0)
    contribuicao_agricultor: StrictDecimal = Field(ge=0)
    contribuicao_municipio: StrictDecimal = Field(ge=0)
    contribuicao_estado: StrictDecimal = Field(ge=0)
    contribuicao_uniao_min: StrictDecimal = Field(ge=0)
    renda_max_sm: StrictDecimal = Field(gt=0)
    exclui_aposentadoria_rural: bool
    area_plantada_min_ha: StrictDecimal = Field(gt=0)
    area_plantada_max_ha: StrictDecimal = Field(gt=0)
    max_modulos_fiscais: StrictDecimal = Field(gt=0)
    estados_habilitados: list[UfBrasil] = Field(min_length=1)
    estados_fora_sudene: list[UfBrasil] = Field(default_factory=list)
    culturas_cobertas: list[str] = Field(min_length=1)
    provisional: bool
    legal_basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_area_bounds(self) -> GarantiaSafraParams:
        if self.area_plantada_min_ha > self.area_plantada_max_ha:
            raise ValueError("area_plantada_min_ha não pode ser maior que area_plantada_max_ha.")
        return self


class ItrFaixaAliquota(StrictOutputModel):
    """Linha da matriz progressiva de alíquotas do ITR (Lei nº 9.393/1996, Anexo)."""

    area_min_exclusiva_ha: StrictDecimal = Field(ge=0)
    area_max_ha: StrictDecimal | None = Field(default=None, gt=0)
    gu_acima_80_pct: StrictDecimal = Field(ge=0, le=100)
    gu_acima_65_ate_80_pct: StrictDecimal = Field(ge=0, le=100)
    gu_acima_50_ate_65_pct: StrictDecimal = Field(ge=0, le=100)
    gu_acima_30_ate_50_pct: StrictDecimal = Field(ge=0, le=100)
    gu_ate_30_pct: StrictDecimal = Field(ge=0, le=100)

    @model_validator(mode="after")
    def _validate_row_bounds(self) -> ItrFaixaAliquota:
        if self.area_max_ha is not None and self.area_max_ha <= self.area_min_exclusiva_ha:
            raise ValueError("area_max_ha deve ser maior que area_min_exclusiva_ha.")
        return self


class ItrParams(StrictOutputModel):
    """Parâmetros de pequena gleba, imposto mínimo e alíquotas do ITR."""

    pequena_gleba_amazonia_ocidental_pantanal_ha: StrictDecimal = Field(gt=0)
    pequena_gleba_amazonia_oriental_poligono_secas_ha: StrictDecimal = Field(gt=0)
    pequena_gleba_demais_regioes_ha: StrictDecimal = Field(gt=0)
    imposto_minimo: StrictDecimal = Field(ge=0)
    faixas_aliquota: list[ItrFaixaAliquota] = Field(min_length=6, max_length=6)
    provisional: bool
    legal_basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_matrix(self) -> ItrParams:
        if self.faixas_aliquota[0].area_min_exclusiva_ha != Decimal("0"):
            raise ValueError("Primeira faixa do ITR deve iniciar em 0 ha.")
        for idx in range(len(self.faixas_aliquota) - 1):
            curr = self.faixas_aliquota[idx]
            nxt = self.faixas_aliquota[idx + 1]
            if curr.area_max_ha is None:
                raise ValueError("Somente a última faixa do ITR pode ser aberta (sem area_max_ha).")
            if curr.area_max_ha != nxt.area_min_exclusiva_ha:
                raise ValueError(
                    f"Descontinuidade nas faixas do ITR entre {curr.area_max_ha} e "
                    f"{nxt.area_min_exclusiva_ha}."
                )
        if self.faixas_aliquota[-1].area_max_ha is not None:
            raise ValueError("Última faixa do ITR deve ser aberta (area_max_ha=None).")
        return self


class CodigoFlorestalParams(StrictOutputModel):
    """Parâmetros de Reserva Legal e consolidação (Lei nº 12.651/2012)."""

    rl_amazonia_floresta_pct: StrictDecimal = Field(ge=0, le=100)
    rl_amazonia_cerrado_pct: StrictDecimal = Field(ge=0, le=100)
    rl_demais_regioes_pct: StrictDecimal = Field(ge=0, le=100)
    art67_max_modulos_fiscais: StrictDecimal = Field(gt=0)
    marco_temporal_consolidacao: date
    provisional: bool
    legal_basis: str = Field(min_length=1)


class IrpfFaixaProgressiva(StrictOutputModel):
    """Faixa da tabela progressiva anual do IRPF."""

    base_min_exclusiva: StrictDecimal = Field(ge=0)
    base_max: StrictDecimal | None = Field(default=None, gt=0)
    aliquota_pct: StrictDecimal = Field(ge=0, le=100)
    parcela_deduzir: StrictDecimal = Field(ge=0)

    @model_validator(mode="after")
    def _validate_bounds(self) -> IrpfFaixaProgressiva:
        if self.base_max is not None and self.base_max <= self.base_min_exclusiva:
            raise ValueError("base_max deve ser maior que base_min_exclusiva.")
        return self


class IrpfRuralParams(StrictOutputModel):
    """Parâmetros de IRPF da atividade rural, redução Lei nº 15.270/2025 e LCDPR."""

    percentual_arbitramento_pct: StrictDecimal = Field(gt=0, le=100)
    limite_lcdpr_anual: StrictDecimal = Field(gt=0)
    limite_obrigatoriedade_irpf_rural: StrictDecimal = Field(gt=0)
    reducao_anual_teto_isencao: StrictDecimal = Field(gt=0)
    reducao_anual_limite_superior: StrictDecimal = Field(gt=0)
    reducao_anual_valor_isencao_max: StrictDecimal = Field(ge=0)
    reducao_anual_constante_a: StrictDecimal = Field(ge=0)
    reducao_anual_coeficiente_b: StrictDecimal = Field(ge=0)
    tabela_progressiva_anual: list[IrpfFaixaProgressiva] = Field(min_length=5, max_length=5)
    nota_normativa: str = Field(min_length=1)
    provisional: bool
    legal_basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_irpf_rural(self) -> IrpfRuralParams:
        if self.reducao_anual_teto_isencao >= self.reducao_anual_limite_superior:
            raise ValueError(
                "reducao_anual_teto_isencao deve ser menor que reducao_anual_limite_superior."
            )
        faixas = self.tabela_progressiva_anual
        if faixas[0].base_min_exclusiva != Decimal("0"):
            raise ValueError("Primeira faixa do IRPF anual deve iniciar em 0.00.")
        for idx in range(len(faixas) - 1):
            curr = faixas[idx]
            nxt = faixas[idx + 1]
            if curr.base_max is None:
                raise ValueError("Somente a última faixa do IRPF anual pode ser aberta.")
            if curr.base_max != nxt.base_min_exclusiva:
                raise ValueError(
                    f"Descontinuidade nas faixas do IRPF anual entre {curr.base_max} e "
                    f"{nxt.base_min_exclusiva}."
                )
            if curr.aliquota_pct > nxt.aliquota_pct:
                raise ValueError("Alíquotas do IRPF anual devem ser monotonicamente crescentes.")
        if faixas[-1].base_max is not None:
            raise ValueError("Última faixa do IRPF anual deve ser aberta (base_max=None).")
        return self


class CalendarioRuralParams(StrictOutputModel):
    """Parâmetros de datas e meses do calendário fiscal/agrícola rural."""

    prazo_opcao_funrural: date
    inicio_cbs_cnpj_tecnico: date
    inicio_plano_safra_mes: StrictInt = Field(ge=1, le=12)
    inicio_plano_safra_dia: StrictInt = Field(ge=1, le=31)
    ditr_inicio_mes: StrictInt = Field(ge=1, le=12)
    ditr_fim_mes: StrictInt = Field(ge=1, le=12)
    irpf_lcdpr_mes: StrictInt = Field(ge=1, le=12)
    provisional: bool
    legal_basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_calendar(self) -> CalendarioRuralParams:
        if self.ditr_inicio_mes > self.ditr_fim_mes:
            raise ValueError("ditr_inicio_mes não pode ser posterior a ditr_fim_mes.")
        try:
            date(2027, self.inicio_plano_safra_mes, self.inicio_plano_safra_dia)
        except ValueError as exc:
            raise ValueError(
                "Combinacao invalida de inicio_plano_safra_mes/inicio_plano_safra_dia."
            ) from exc
        return self


class SeguradoEspecialParams(StrictOutputModel):
    """Parâmetros previdenciários do Segurado Especial (Lei nº 8.213/1991)."""

    max_modulos_fiscais: StrictDecimal = Field(gt=0)
    max_pessoas_dia_ano: StrictInt = Field(ge=0, le=3650)
    max_dias_atividade_urbana_ano: StrictInt = Field(ge=0, le=365)
    idade_aposentadoria_homem: StrictInt = Field(ge=18, le=100)
    idade_aposentadoria_mulher: StrictInt = Field(ge=18, le=100)
    carencia_meses: StrictInt = Field(gt=0, le=600)
    provisional: bool
    legal_basis: str = Field(min_length=1)


class TrabalhoRuralParams(StrictOutputModel):
    """Parâmetros trabalhistas rurais (Lei nº 5.889/1973 e FGTS)."""

    adicional_noturno_pct: StrictDecimal = Field(ge=0, le=100)
    hora_noturna_minutos: StrictInt = Field(ge=1, le=60)
    lavoura_inicio_hora: StrictInt = Field(ge=0, le=23)
    lavoura_fim_hora: StrictInt = Field(ge=0, le=23)
    pecuaria_inicio_hora: StrictInt = Field(ge=0, le=23)
    pecuaria_fim_hora: StrictInt = Field(ge=0, le=23)
    divisor_mensal_padrao: StrictInt = Field(ge=100, le=300)
    desconto_max_moradia_pct: StrictDecimal = Field(ge=0, le=100)
    desconto_max_alimentacao_pct: StrictDecimal = Field(ge=0, le=100)
    fgts_pct: StrictDecimal = Field(ge=0, le=100)
    provisional: bool
    legal_basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_windows(self) -> TrabalhoRuralParams:
        if self.lavoura_inicio_hora == self.lavoura_fim_hora:
            raise ValueError("lavoura_inicio_hora e lavoura_fim_hora não podem ser iguais.")
        if self.pecuaria_inicio_hora == self.pecuaria_fim_hora:
            raise ValueError("pecuaria_inicio_hora e pecuaria_fim_hora não podem ser iguais.")
        return self


class PnaePaaParams(StrictOutputModel):
    """Parâmetros de compras públicas da agricultura familiar (PNAE e PAA)."""

    pnae_cota_minima_pct: StrictDecimal = Field(gt=0, le=100)
    pnae_cota_historica_pct: StrictDecimal = Field(gt=0, le=100)
    pnae_teto_individual_anual: StrictDecimal = Field(gt=0)
    pnae_acrescimo_organicos_max_pct: StrictDecimal = Field(ge=0, le=100)
    paa_teto_cds_individual_anual: StrictDecimal = Field(gt=0)
    provisional: bool
    legal_basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_pnae_quotas(self) -> PnaePaaParams:
        if self.pnae_cota_minima_pct < self.pnae_cota_historica_pct:
            raise ValueError(
                "pnae_cota_minima_pct não deve ser inferior à cota histórica de referência."
            )
        return self


class ContratosAgrariosParams(StrictOutputModel):
    """Parâmetros do Estatuto da Terra e Decreto nº 59.566/1966 para contratos agrários."""

    teto_parceria_terra_nua_pct: StrictDecimal = Field(gt=0, le=100)
    teto_parceria_terra_preparada_pct: StrictDecimal = Field(gt=0, le=100)
    teto_parceria_terra_preparada_moradia_pct: StrictDecimal = Field(gt=0, le=100)
    teto_parceria_conjunto_benfeitorias_pct: StrictDecimal = Field(gt=0, le=100)
    teto_parceria_maquinas_insumos_cria_pct: StrictDecimal = Field(gt=0, le=100)
    teto_parceria_pecuaria_ultra_extensiva_pct: StrictDecimal = Field(gt=0, le=100)
    teto_arrendamento_geral_pct: StrictDecimal = Field(gt=0, le=100)
    teto_arrendamento_parcial_intensivo_pct: StrictDecimal = Field(gt=0, le=100)
    prazo_min_lavoura_temporaria_anos: StrictInt = Field(gt=0, le=50)
    prazo_min_pecuaria_pequeno_medio_anos: StrictInt = Field(gt=0, le=50)
    prazo_min_parceria_anos: StrictInt = Field(gt=0, le=50)
    prazo_min_lavoura_permanente_anos: StrictInt = Field(gt=0, le=50)
    prazo_min_pecuaria_grande_anos: StrictInt = Field(gt=0, le=50)
    prazo_min_exploracao_florestal_anos: StrictInt = Field(gt=0, le=50)
    antecedencia_notificacao_meses: StrictInt = Field(gt=0, le=24)
    lembrete_antecipado_notificacao_dias: StrictInt = Field(gt=0, le=180)
    provisional: bool
    legal_basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_contratos_agrarios(self) -> ContratosAgrariosParams:
        ordered = (
            self.teto_parceria_terra_nua_pct,
            self.teto_parceria_terra_preparada_pct,
            self.teto_parceria_terra_preparada_moradia_pct,
            self.teto_parceria_conjunto_benfeitorias_pct,
            self.teto_parceria_maquinas_insumos_cria_pct,
            self.teto_parceria_pecuaria_ultra_extensiva_pct,
        )
        if any(ordered[i] >= ordered[i + 1] for i in range(len(ordered) - 1)):
            raise ValueError("Tetos legais de parceria devem ser estritamente crescentes.")
        if self.teto_arrendamento_parcial_intensivo_pct < self.teto_arrendamento_geral_pct:
            raise ValueError(
                "teto_arrendamento_parcial_intensivo_pct não pode ser menor que o teto geral."
            )
        return self


class PjRuralParams(StrictOutputModel):
    """Parâmetros tributários e previdenciários para comparação PF vs. PJ Rural."""

    presuncao_irpj_base_pct: StrictDecimal = Field(gt=0, le=100)
    presuncao_csll_base_pct: StrictDecimal = Field(gt=0, le=100)
    lc224_limite_receita_anual: StrictDecimal = Field(gt=0)
    lc224_fator_majoracao_excedente: StrictDecimal = Field(ge=1, le=2)
    irpj_aliquota_pct: StrictDecimal = Field(gt=0, le=100)
    irpj_adicional_pct: StrictDecimal = Field(ge=0, le=100)
    irpj_adicional_limite_anual: StrictDecimal = Field(gt=0)
    csll_aliquota_pct: StrictDecimal = Field(gt=0, le=100)
    pis_cumulativo_pct: StrictDecimal = Field(ge=0, le=100)
    cofins_cumulativo_pct: StrictDecimal = Field(ge=0, le=100)
    pis_nao_cumulativo_pct: StrictDecimal = Field(ge=0, le=100)
    cofins_nao_cumulativo_pct: StrictDecimal = Field(ge=0, le=100)
    inss_pro_labore_individual_pct: StrictDecimal = Field(ge=0, le=100)
    inss_patronal_pro_labore_pct: StrictDecimal = Field(ge=0, le=100)
    inss_teto_brl: StrictDecimal = Field(gt=0)
    dividendo_isencao_mensal_brl: StrictDecimal = Field(gt=0)
    dividendo_irrf_aliquota_pct: StrictDecimal = Field(ge=0, le=100)
    irpfm_limite_anual_brl: StrictDecimal = Field(gt=0)
    substitui_pis_cofins_por_cbs_ibs: bool
    nota_lc224_judicializacao: str = Field(min_length=1)
    nota_normativa: str = Field(min_length=1)
    provisional: bool
    legal_basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_pj_rural(self) -> PjRuralParams:
        if self.irpfm_limite_anual_brl < self.dividendo_isencao_mensal_brl * Decimal("12"):
            raise ValueError(
                "irpfm_limite_anual_brl não pode ser inferior a 12x dividendo_isencao_mensal_brl."
            )
        return self


class RenegociacaoCreditoParams(StrictOutputModel):
    """Parâmetros normativos para renegociação/alongamento rural (MCR 2-6-4)."""

    taxa_inadimplencia_default_anual_pct: StrictDecimal = Field(ge=0, le=200)
    multa_atraso_default_pct: StrictDecimal = Field(ge=0, le=50)
    nota_extraordinaria_lei: str = Field(min_length=1)
    nota_extraordinaria_resolucao: str = Field(min_length=1)
    nota_extraordinaria_prazo_contratacao: date
    proagro_resolucao: str = Field(min_length=1)
    nota_encargos_ilustrativo: str = Field(min_length=1)
    provisional: bool
    legal_basis: str = Field(min_length=1)


class RomaneioGraosCulturaParams(StrictOutputModel):
    """Padrões referenciais de classificação vegetal MAPA por cultura (Lei nº 9.972/2000)."""

    codigo: Literal["soja", "milho", "arroz", "feijao", "trigo"]
    nome: str = Field(min_length=1)
    norma: str = Field(min_length=1)
    url_oficial: str = Field(min_length=1)
    referencia_tipo: str = Field(min_length=1)
    umidade_base_pct: StrictDecimal = Field(ge=0, lt=100)
    impureza_base_pct: StrictDecimal = Field(ge=0, le=100)
    avariados_base_pct: StrictDecimal = Field(ge=0, le=100)
    ardidos_max_pct: StrictDecimal | None = Field(default=None, ge=0, le=100)
    esverdeados_max_pct: StrictDecimal | None = Field(default=None, ge=0, le=100)
    quebrados_max_pct: StrictDecimal | None = Field(default=None, ge=0, le=100)
    provisional: bool
    observacao: str = Field(min_length=1)


class RomaneioGraosParams(StrictOutputModel):
    """Parâmetros normativos para conferência de romaneio e desconto de grãos."""

    saca_kg: StrictDecimal = Field(gt=0)
    quebra_tecnica_padrao_mensal_pct: StrictDecimal = Field(ge=0, lt=100)
    tolerancia_conferencia_kg: StrictDecimal = Field(ge=0)
    nota_formula_umidade: str = Field(min_length=1)
    nota_quebra_tecnica: str = Field(min_length=1)
    culturas: list[RomaneioGraosCulturaParams] = Field(min_length=5, max_length=5)
    provisional: bool
    legal_basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_culturas_unicas(self) -> RomaneioGraosParams:
        codigos = [c.codigo for c in self.culturas]
        if len(codigos) != len(set(codigos)):
            raise ValueError("Códigos de culturas em romaneio_graos devem ser únicos.")
        expected = {"soja", "milho", "arroz", "feijao", "trigo"}
        if set(codigos) != expected:
            raise ValueError(f"romaneio_graos.culturas deve conter exatamente {sorted(expected)}.")
        return self


class PecuariaCategoriaParams(StrictOutputModel):
    """Coeficiente referencial de UA (Embrapa) e porte ITR por categoria de rebanho."""

    codigo: Literal[
        "touro_reprodutor",
        "vaca_adulta",
        "boi_terminacao",
        "novilho_recria",
        "bezerro_desmama",
        "equino_adulto",
        "bubalino_adulto",
        "ovino_caprino",
    ]
    campo_entrada: Literal[
        "touros",
        "vacas",
        "bois_terminacao",
        "novilhos_recria",
        "bezerros",
        "equinos",
        "bubalinos",
        "ovinos_caprinos",
    ]
    nome: str = Field(min_length=1)
    peso_vivo_ref_kg: StrictDecimal = Field(gt=0)
    coef_ua: StrictDecimal = Field(gt=0)
    porte_itr: Literal["grande", "medio"]


class PecuariaZonaParams(StrictOutputModel):
    """Índice referencial provisório de lotação mínima do ITR por zona pecuária."""

    codigo: Literal["zp1", "zp2", "zp3", "zp4", "zp5"]
    nome: str = Field(min_length=1)
    indice_cab_ha: StrictDecimal = Field(gt=0)
    provisional: bool


class PecuariaParams(StrictOutputModel):
    """Parâmetros normativos e zootécnicos para pecuária (corte, leite e ITR)."""

    ua_referencia_kg: StrictDecimal = Field(gt=0)
    arroba_kg: StrictDecimal = Field(gt=0)
    dias_mes_leite: StrictInt = Field(ge=28, le=31)
    fator_itr_grande_porte: StrictDecimal = Field(gt=0)
    fator_itr_medio_porte: StrictDecimal = Field(gt=0)
    limiar_dispensa_amazonia_ocidental_pantanal_ha: StrictDecimal = Field(gt=0)
    limiar_dispensa_amazonia_oriental_semiarido_ha: StrictDecimal = Field(gt=0)
    limiar_dispensa_demais_ha: StrictDecimal = Field(gt=0)
    nota_ua_vs_itr: str = Field(min_length=1)
    nota_zonas_pecuaria: str = Field(min_length=1)
    url_lei_9393: str = Field(min_length=1)
    url_manual_ditr: str = Field(min_length=1)
    url_embrapa: str = Field(min_length=1)
    categorias: list[PecuariaCategoriaParams] = Field(min_length=8, max_length=8)
    zonas_pecuaria: list[PecuariaZonaParams] = Field(min_length=5, max_length=5)
    provisional: bool
    legal_basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_pecuaria(self) -> PecuariaParams:
        campos = [c.campo_entrada for c in self.categorias]
        expected_campos = {
            "touros",
            "vacas",
            "bois_terminacao",
            "novilhos_recria",
            "bezerros",
            "equinos",
            "bubalinos",
            "ovinos_caprinos",
        }
        if len(campos) != len(set(campos)) or set(campos) != expected_campos:
            raise ValueError(
                f"pecuaria.categorias deve conter exatamente {sorted(expected_campos)}."
            )
        zonas = [z.codigo for z in self.zonas_pecuaria]
        expected_zonas = {"zp1", "zp2", "zp3", "zp4", "zp5"}
        if len(zonas) != len(set(zonas)) or set(zonas) != expected_zonas:
            raise ValueError(
                f"pecuaria.zonas_pecuaria deve conter exatamente {sorted(expected_zonas)}."
            )
        return self


class CampoUtilAreaFatoresParams(StrictOutputModel):
    """Fatores exatos de conversão de medidas agrárias regionais para hectare (ha)."""

    hectare: StrictDecimal = Field(gt=0)
    metro_quadrado: StrictDecimal = Field(gt=0)
    alqueire_paulista: StrictDecimal = Field(gt=0)
    alqueire_mineiro_goiano: StrictDecimal = Field(gt=0)
    alqueire_baiano: StrictDecimal = Field(gt=0)
    alqueire_norte: StrictDecimal = Field(gt=0)
    tarefa_baiana: StrictDecimal = Field(gt=0)
    tarefa_sergipana: StrictDecimal = Field(gt=0)
    tarefa_cearense: StrictDecimal = Field(gt=0)
    quadra_sesmaria_rs: StrictDecimal = Field(gt=0)

    @model_validator(mode="after")
    def _validate_base_hectare(self) -> CampoUtilAreaFatoresParams:
        if self.hectare != Decimal("1"):
            raise ValueError("campo_util.area_fatores_ha.hectare deve ser exatamente 1.00.")
        return self


class CampoUtilMassaFatoresParams(StrictOutputModel):
    """Fatores exatos de conversão de medidas de massa/peso rurais para quilograma (kg)."""

    quilograma: StrictDecimal = Field(gt=0)
    arroba: StrictDecimal = Field(gt=0)
    saca_60kg: StrictDecimal = Field(gt=0)
    tonelada: StrictDecimal = Field(gt=0)

    @model_validator(mode="after")
    def _validate_base_kg(self) -> CampoUtilMassaFatoresParams:
        if self.quilograma != Decimal("1"):
            raise ValueError("campo_util.massa_fatores_kg.quilograma deve ser exatamente 1.00.")
        return self


class CampoUtilParams(StrictOutputModel):
    """Parâmetros técnicos e fatores de conversão do Canivete Agronômico Offline."""

    calagem_divisor_prnt: StrictDecimal = Field(gt=0)
    calibracao_fator_constante: StrictDecimal = Field(gt=0)
    semeadura_fator_gramas_ha: StrictDecimal = Field(gt=0)
    al_mg_fator_default: StrictDecimal = Field(gt=0)
    ca_mg_minimo_default: StrictDecimal = Field(gt=0)
    url_lei_14785: str = Field(min_length=1)
    url_embrapa: str = Field(min_length=1)
    url_iac: str = Field(min_length=1)
    nota_al_mg_metodo: str = Field(min_length=1)
    nota_calibracao_lei_14785: str = Field(min_length=1)
    nota_conversao_regional: str = Field(min_length=1)
    area_fatores_ha: CampoUtilAreaFatoresParams
    massa_fatores_kg: CampoUtilMassaFatoresParams
    provisional: bool
    legal_basis: str = Field(min_length=1)


class EnergiaDescontoRegiaoParams(StrictOutputModel):
    """Descontos oficiais TUSD+TE da REN ANEEL nº 1.000/2021 (art. 186) por grupo tarifário."""

    nome: str = Field(min_length=1)
    descricao: str = Field(min_length=1)
    grupo_a_pct: StrictDecimal = Field(ge=0, le=100)
    grupo_b_pct: StrictDecimal = Field(ge=0, le=100)


class EnergiaDescontosParams(StrictOutputModel):
    """Mapa regional oficial de descontos para irrigação e aquicultura."""

    nordeste_mg_poligono: EnergiaDescontoRegiaoParams
    norte_centro_oeste_mg_demais: EnergiaDescontoRegiaoParams
    demais_regioes: EnergiaDescontoRegiaoParams


class EnergiaIrrigacaoParams(StrictOutputModel):
    """Parâmetros normativos de Energia Elétrica Rural & Irrigação (REN ANEEL nº 1.000/2021)."""

    cv_para_kw: StrictDecimal = Field(gt=0)
    limite_diario_beneficio_horas: StrictDecimal = Field(gt=0, le=24)
    revisao_cadastral_anos: StrictInt = Field(ge=1, le=20)
    aviso_previo_revisao_meses: StrictInt = Field(ge=1, le=24)
    max_periodos_flexiveis_mme137: StrictInt = Field(ge=1, le=12)
    tarifa_referencia_default_brl_kwh: StrictDecimal = Field(ge=0, le=20)
    janela_historica_label: str = Field(min_length=1)
    janela_pico_vedada_label: str = Field(min_length=1)
    url_ren_1000: str = Field(min_length=1)
    url_lei_10438: str = Field(min_length=1)
    url_decreto_7891: str = Field(min_length=1)
    url_lei_15235: str = Field(min_length=1)
    nota_flexibilizacao_2026: str = Field(min_length=1)
    nota_bess_ren_1162: str = Field(min_length=1)
    nota_extincao_b2_rural: str = Field(min_length=1)
    nota_bandeira_lei_10438: str = Field(min_length=1)
    descontos: EnergiaDescontosParams
    provisional: bool
    legal_basis: str = Field(min_length=1)


class DeltaTClimaParams(StrictOutputModel):
    """Parâmetros psicrométricos (Stull 2011) e limiares educativos Delta-T (Embrapa/FAO)."""

    delta_t_ideal_min_c: StrictDecimal = Field(ge=0)
    delta_t_ideal_max_c: StrictDecimal = Field(gt=0)
    delta_t_atencao_max_c: StrictDecimal = Field(gt=0)
    vento_ideal_min_kmh: StrictDecimal = Field(ge=0)
    vento_ideal_max_kmh: StrictDecimal = Field(gt=0)
    vento_atencao_max_kmh: StrictDecimal = Field(gt=0)
    chuva_limiar_evitar_mm_h: StrictDecimal = Field(gt=0)
    horizonte_horas_padrao: int = Field(ge=1, le=168)
    cache_ttl_segundos: int = Field(ge=60, le=86400)
    stull_temp_min_c: StrictDecimal
    stull_temp_max_c: StrictDecimal
    stull_rh_min_pct: StrictDecimal = Field(gt=0, lt=100)
    stull_rh_max_pct: StrictDecimal = Field(gt=0, le=100)
    stull_c1: StrictDecimal = Field(gt=0)
    stull_c2: StrictDecimal = Field(gt=0)
    stull_c3: StrictDecimal = Field(gt=0)
    stull_c4: StrictDecimal = Field(gt=0)
    stull_c5: StrictDecimal = Field(gt=0)
    stull_c6: StrictDecimal = Field(gt=0)
    stull_rh_exp: StrictDecimal = Field(gt=0)
    url_open_meteo: str = Field(min_length=1)
    url_embrapa: str = Field(min_length=1)
    url_lei_14785: str = Field(min_length=1)
    referencia_stull: str = Field(min_length=1)
    nota_limiares: str = Field(min_length=1)
    nota_validade_stull: str = Field(min_length=1)
    provisional: bool
    legal_basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_ordering(self) -> DeltaTClimaParams:
        if not (self.delta_t_ideal_min_c < self.delta_t_ideal_max_c < self.delta_t_atencao_max_c):
            raise ValueError(
                "Limiares Delta-T devem respeitar ideal_min < ideal_max < atencao_max."
            )
        if not (self.vento_ideal_min_kmh < self.vento_ideal_max_kmh < self.vento_atencao_max_kmh):
            raise ValueError(
                "Limiares de vento devem respeitar ideal_min < ideal_max < atencao_max."
            )
        if not (self.stull_temp_min_c < self.stull_temp_max_c):
            raise ValueError("Faixa de temperatura de Stull (2011) inválida.")
        if not (self.stull_rh_min_pct < self.stull_rh_max_pct):
            raise ValueError("Faixa de umidade relativa de Stull (2011) inválida.")
        return self


class StatutoryParams(StrictOutputModel):
    """Conjunto completo e imutável de parâmetros normativos de uma versão."""

    meta: MetaParams
    salario_minimo: SalarioMinimoParams
    funrural: FunruralParams
    reforma_rural: ReformaRuralParams
    plano_safra: PlanoSafraParams
    proagro: ProagroParams
    garantia_safra: GarantiaSafraParams
    itr: ItrParams
    codigo_florestal: CodigoFlorestalParams
    irpf_rural: IrpfRuralParams
    calendario_rural: CalendarioRuralParams
    segurado_especial: SeguradoEspecialParams
    trabalho_rural: TrabalhoRuralParams
    pnae_paa: PnaePaaParams
    contratos_agrarios: ContratosAgrariosParams
    pj_rural: PjRuralParams
    renegociacao_credito: RenegociacaoCreditoParams
    romaneio_graos: RomaneioGraosParams
    pecuaria: PecuariaParams
    campo_util: CampoUtilParams
    energia_irrigacao: EnergiaIrrigacaoParams
    delta_t_clima: DeltaTClimaParams


class PgpaFMeta(StrictOutputModel):
    """Metadados da portaria mensal vigente do PGPAF (SAF/MDA)."""

    portaria: str = Field(min_length=1)
    dou_publicacao: str = Field(min_length=1)
    mes_referencia_precos: str = Field(min_length=1)
    vigencia_inicio: date
    vigencia_fim: date
    revoga: str = Field(min_length=1)
    base_legal: str = Field(min_length=1)
    provisional: bool

    @model_validator(mode="after")
    def _validate_vigencia(self) -> PgpaFMeta:
        if self.vigencia_inicio > self.vigencia_fim:
            raise ValueError("vigencia_inicio PGPAF não pode ser posterior a vigencia_fim.")
        return self


class PgpaFEntry(StrictOutputModel):
    """Linha oficial de desconto PGPAF por produto e UF."""

    produto: str = Field(min_length=1)
    uf: UfBrasil
    unidade: str = Field(min_length=1)
    preco_garantia: StrictDecimal | None = Field(default=None, gt=0)
    preco_mercado: StrictDecimal | None = Field(default=None, ge=0)
    bonus_pct: StrictDecimal = Field(ge=0, le=100)
    nota: str | None = None

    @model_validator(mode="after")
    def _validate_bonus_consistency(self) -> PgpaFEntry:
        if (self.preco_garantia is None) != (self.preco_mercado is None):
            raise ValueError(
                f"PGPAF {self.produto}/{self.uf}: informe ambos preco_garantia e preco_mercado "
                "ou nenhum (caso de cesta ponderada)."
            )
        if self.preco_garantia is not None and self.preco_mercado is not None:
            calculado = (
                (self.preco_garantia - self.preco_mercado) * Decimal("100") / self.preco_garantia
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            if abs(calculado - self.bonus_pct) > Decimal("0.05"):
                raise ValueError(
                    f"Bônus PGPAF inconsistente para {self.produto}/{self.uf}: "
                    f"calculado={calculado}%, declarado={self.bonus_pct}% (tolerância 0,05 p.p.)."
                )
        return self


class PgpmEntry(StrictOutputModel):
    """Linha oficial de preço mínimo da PGPM por produto e região/UFs."""

    produto: str = Field(min_length=1)
    regiao: str = Field(min_length=1)
    especificacao: str = Field(min_length=1)
    unidade: str = Field(min_length=1)
    preco_anterior: StrictDecimal = Field(gt=0)
    preco_minimo: StrictDecimal = Field(gt=0)
    vigencia_inicio: date
    vigencia_fim: date
    portaria: str = Field(min_length=1)
    ufs: list[UfBrasil] = Field(min_length=1)
    nota: str | None = None

    @model_validator(mode="after")
    def _validate_pgpm(self) -> PgpmEntry:
        if self.vigencia_inicio > self.vigencia_fim:
            raise ValueError(
                f"PGPM {self.produto}/{self.regiao}: vigencia_inicio posterior a vigencia_fim."
            )
        if len(self.ufs) != len(set(self.ufs)):
            raise ValueError(f"PGPM {self.produto}/{self.regiao}: UFs duplicadas na lista.")
        return self


class PgpaFRegras(StrictOutputModel):
    """Regras operacionais e tetos anuais oficiais do PGPAF (MCR 10-15 / MDA)."""

    teto_anual_custeio: StrictDecimal = Field(gt=0)
    teto_anual_investimento: StrictDecimal = Field(gt=0)
    investimento_corte_produto_principal_pct: StrictDecimal = Field(gt=0, le=100)
    cesta_peso_produto_pct: StrictDecimal = Field(gt=0, le=100)
    cesta_produtos: list[str] = Field(min_length=4, max_length=4)
    antecipacao_custeio_dias: StrictInt = Field(ge=0, le=365)
    antecipacao_investimento_dias: StrictInt = Field(ge=0, le=365)
    linhas_excluidas: list[str] = Field(min_length=1)
    cesta_nota: str = Field(min_length=1)
    provisional: bool
    legal_basis: str = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_cesta_weights(self) -> PgpaFRegras:
        total = self.cesta_peso_produto_pct * Decimal(len(self.cesta_produtos))
        if total != Decimal("100"):
            raise ValueError(f"Soma dos pesos da cesta PGPAF deve ser 100%; obtido {total}%.")
        return self


class PgpmPgpafCatalog(StrictOutputModel):
    """Catálogo imutável e validado das portarias oficiais PGPAF e PGPM."""

    meta: MetaParams
    pgpaf_meta: PgpaFMeta
    pgpaf_regras: PgpaFRegras | None = None
    pgpaf: list[PgpaFEntry] = Field(min_length=1)
    pgpm: list[PgpmEntry] = Field(min_length=1)


@lru_cache(maxsize=4)
def load_pgpm_pgpaf_params(version: str = "pgpm-pgpaf-2026-12") -> PgpmPgpafCatalog:
    """Carrega o catálogo oficial PGPM/PGPAF a partir de ``campo_br.data``."""
    if not isinstance(version, str) or _PGPM_PGPAF_VERSION_RE.fullmatch(version) is None:
        raise ValueError("Versão PGPM/PGPAF inválida.")
    filename = f"{version}.toml"
    entry = files("campo_br.data").joinpath(filename)
    if not entry.is_file():
        raise FileNotFoundError("Tabela PGPM/PGPAF não encontrada.")
    raw = tomllib.loads(entry.read_text(encoding="utf-8"))
    return PgpmPgpafCatalog.model_validate(raw)


@lru_cache(maxsize=1)
def load_all_parameter_versions() -> tuple[StatutoryParams, ...]:
    """Carrega todas as tabelas TOML de ``campo_br.data`` ordenadas por ``effective_from``."""
    data_pkg = files("campo_br.data")
    loaded: list[StatutoryParams] = []
    for entry in sorted(data_pkg.iterdir(), key=lambda p: p.name):
        if entry.name.endswith(".toml") and not entry.name.startswith("pgpm-pgpaf-"):
            raw = tomllib.loads(entry.read_text(encoding="utf-8"))
            loaded.append(StatutoryParams.model_validate(raw))
    loaded.sort(key=lambda item: item.meta.effective_from)
    if not loaded:
        raise RuntimeError("Nenhuma tabela TOML encontrada em 'campo_br.data'.")
    seen_versions: set[str] = set()
    seen_dates: set[date] = set()
    for item in loaded:
        if item.meta.version in seen_versions:
            raise ValueError(f"Versão normativa duplicada: {item.meta.version!r}.")
        if item.meta.effective_from in seen_dates:
            raise ValueError(f"Data effective_from duplicada: {item.meta.effective_from!r}.")
        seen_versions.add(item.meta.version)
        seen_dates.add(item.meta.effective_from)
    return tuple(loaded)


def list_param_versions() -> list[MetaParams]:
    """Retorna os metadados de todas as versões normativas disponíveis."""
    return [item.meta for item in load_all_parameter_versions()]


def _select_by_date(ref: date, versions: tuple[StatutoryParams, ...]) -> StatutoryParams:
    selected = versions[0]
    for candidate in versions:
        if candidate.meta.effective_from <= ref:
            selected = candidate
    return selected


def load_params(version_or_date: str | date | None = None) -> StatutoryParams:
    """Carrega os parâmetros normativos por versão explícita ou data de referência.

    - ``None``: seleciona a versão vigente em ``date.today()``.
    - ``date``: seleciona a versão mais recente com ``effective_from <= version_or_date``.
    - ``str``: tenta correspondência exata com ``meta.version`` (ex.: ``"2026-12"``);
      caso contrário, interpreta como data ISO-8601 (ex.: ``"2027-01-15"``).
    """
    versions = load_all_parameter_versions()
    if version_or_date is None:
        return _select_by_date(date.today(), versions)
    if isinstance(version_or_date, datetime):
        return _select_by_date(version_or_date.date(), versions)
    if isinstance(version_or_date, date):
        return _select_by_date(version_or_date, versions)
    cleaned = version_or_date.strip()
    for candidate in versions:
        if candidate.meta.version == cleaned:
            return candidate
    try:
        parsed_date = date.fromisoformat(cleaned)
    except ValueError as exc:
        available = ", ".join(item.meta.version for item in versions)
        raise ValueError(
            f"Versão ou data normativa inválida: {version_or_date!r}. "
            f"Versões disponíveis: {available}."
        ) from exc
    return _select_by_date(parsed_date, versions)


__all__ = [
    "CalendarioRuralParams",
    "CampoUtilAreaFatoresParams",
    "CampoUtilMassaFatoresParams",
    "CampoUtilParams",
    "CodigoFlorestalParams",
    "ContratosAgrariosParams",
    "DeltaTClimaParams",
    "EnergiaDescontoRegiaoParams",
    "EnergiaDescontosParams",
    "EnergiaIrrigacaoParams",
    "FunruralAliquota",
    "FunruralParams",
    "GarantiaSafraParams",
    "IrpfFaixaProgressiva",
    "IrpfRuralParams",
    "ItrFaixaAliquota",
    "ItrParams",
    "MetaParams",
    "PecuariaCategoriaParams",
    "PecuariaParams",
    "PecuariaZonaParams",
    "PgpaFEntry",
    "PgpaFMeta",
    "PgpaFRegras",
    "PgpmEntry",
    "PgpmPgpafCatalog",
    "PjRuralParams",
    "PlanoSafraLinha",
    "PlanoSafraParams",
    "PnaePaaParams",
    "ProagroParams",
    "ReformaRuralParams",
    "RenegociacaoCreditoParams",
    "RomaneioGraosCulturaParams",
    "RomaneioGraosParams",
    "SalarioMinimoParams",
    "SeguradoEspecialParams",
    "StatutoryParams",
    "StrictDecimal",
    "TrabalhoRuralParams",
    "list_param_versions",
    "load_all_parameter_versions",
    "load_params",
    "load_pgpm_pgpaf_params",
]
