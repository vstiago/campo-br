"""Modelos Pydantic v2 estritos (Zero-PII) para ZARC 2026/2027 e risco climatico."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import Field, StrictBool

from campo_br.core.citations import ActionStep, LegalCitation
from campo_br.models._base import StrictInputModel, StrictOutputModel, UfBrasil
from campo_br.models.terra_itr import CodeMuniInput

StatusConsultaZarc = Literal[
    "ok",
    "fallback_safra_anterior",
    "sem_registros",
    "shard_indisponivel",
]
StatusClimaOnline = Literal[
    "desabilitado",
    "ok",
    "indisponivel_offline",
    "erro",
]
StatusAtlasLive = Literal[
    "desabilitado",
    "nao_configurado",
    "ok",
    "indisponivel_offline",
    "erro",
]


class ZarcInput(StrictInputModel):
    """Entrada anonima (Zero-PII) para consulta ZARC, solos AD1-AD6 e risco climatico.

    Nunca aceita coordenadas geograficas privadas (lat/lon), CPF, CNPJ, codigo CAR,
    CCIR, NIRF/CIB, numero de CAF/DAP, matricula ou qualquer campo extra.
    Consultas climaticas online opcionais usam estritamente o centroide publico IBGE.
    """

    code_muni: CodeMuniInput = Field(description="Codigo IBGE municipal de 7 digitos.")
    cultura: str | None = Field(
        default=None,
        min_length=1,
        max_length=120,
        description="Filtro opcional por cultura (ex.: 'Soja', 'Milho', 'Girassol').",
    )
    solo: str | None = Field(
        default=None,
        min_length=1,
        max_length=20,
        description=(
            "Filtro opcional de classe de solo: AD1 a AD6 (codigos '11' a '16') "
            "ou legado Tipo 1 a Tipo 3 (codigos '1', '2', '3')."
        ),
    )
    ciclo: str | None = Field(
        default=None,
        min_length=1,
        max_length=40,
        description="Filtro opcional por ciclo ou grupo de cultivar do ZARC.",
    )
    manejo: str | None = Field(
        default=None,
        min_length=1,
        max_length=40,
        description="Filtro opcional por manejo (ex.: 'Sequeiro', 'Irrigado', '1', '2').",
    )
    safra: str | None = Field(
        default=None,
        min_length=1,
        max_length=30,
        description="Filtro opcional por safra (ex.: '2026/2027', 'PERENE', 'OLERICOLA').",
    )
    nivel_manejo: str | None = Field(
        default=None,
        min_length=1,
        max_length=10,
        description="Filtro opcional ZARC-NM (ex.: 'NM1' a 'NM4' ou '1' a '4').",
    )
    incluir_clima_online: StrictBool = Field(
        default=False,
        description=(
            "Quando True, consulta chuva recente (72h) no Open-Meteo usando "
            "estritamente o centroide publico do municipio IBGE. Desabilitado por padrao."
        ),
    )
    incluir_atlas_live: StrictBool = Field(
        default=False,
        description=(
            "Quando True, tenta ler alertas municipais em live_national.json local "
            "(CAMPO_BR_ATLAS_LIVE_PATH) de forma somente-leitura e Zero-PII."
        ),
    )
    data_referencia: date | None = Field(
        default=None,
        description="Data de referencia opcional para selecao dos parametros normativos TOML.",
    )


class ZarcDecendioCalendario(StrictOutputModel):
    """Definicao de referencia de um dos 36 decendios anuais do ZARC."""

    numero: int = Field(ge=1, le=36)
    mes: int = Field(ge=1, le=12)
    mes_nome: str = Field(min_length=1)
    decendio_no_mes: int = Field(ge=1, le=3)
    periodo: str = Field(min_length=1)
    rotulo: str = Field(min_length=1)


class ZarcSoloGuia(StrictOutputModel):
    """Guia educativo de referencia para classes de agua disponivel AD1-AD6."""

    codigo_zarc: str = Field(min_length=1)
    classe: str = Field(min_length=1)
    ad_min_mm_cm: Decimal = Field(ge=0)
    ad_max_mm_cm: Decimal = Field(gt=0)
    faixa_ad_descricao: str = Field(min_length=1)
    perfil_textural_educativo: str = Field(min_length=1)
    nota_enquadramento: str = Field(min_length=1)
    referencia_normativa: str = Field(min_length=1)


class ZarcJanela(StrictOutputModel):
    """Janela ZARC enriquecida com decendios agrupados por risco (20%/30%/40%)."""

    cultura: str = Field(min_length=1)
    safra: str = Field(min_length=1)
    portaria: str = Field(min_length=1)
    manejo_code: str = Field(min_length=1)
    manejo_label: str = Field(min_length=1)
    clima_code: str = Field(min_length=1)
    clima_label: str = Field(min_length=1)
    ciclo: str = Field(min_length=1)
    solo_code: str = Field(min_length=1)
    solo_label: str = Field(min_length=1)
    solo_system: str = Field(min_length=1)
    nivel_manejo: str | None = None
    produtividade: str | None = None
    decendios_raw: str = Field(min_length=36, max_length=36)
    decendios: tuple[int, ...] = Field(min_length=36, max_length=36)
    decendios_20_pct: tuple[int, ...]
    decendios_30_pct: tuple[int, ...]
    decendios_40_pct: tuple[int, ...]
    total_decendios_indicados: int = Field(ge=0, le=36)
    melhor_risco_pct: int | None = None
    safra_fallback: bool
    guia_solo_ad: ZarcSoloGuia | None = None


class HistoricoClimaticoMunicipal(StrictOutputModel):
    """Historico offline S2iD/DOU e projecoes AdaptaBrasil 2030/2050 do municipio."""

    s2id_seca_count: int = Field(ge=0)
    s2id_excesso_hidrico_count: int = Field(ge=0)
    s2id_seca_ultimo_ano: int | None = None
    adapta_drought_present: Decimal | None = Field(default=None, ge=0, le=1)
    adapta_drought_2030_pess: Decimal | None = Field(default=None, ge=0, le=1)
    adapta_drought_2050_pess: Decimal | None = Field(default=None, ge=0, le=1)
    adapta_drought_class: str | None = None
    alerta_historico_seca: bool
    alerta_historico_excesso_hidrico: bool
    atlas_risco_url: str = Field(min_length=1)


class ClimaOnlineResumo(StrictOutputModel):
    """Resumo opcional da consulta Open-Meteo estritamente pelo centroide IBGE."""

    status: StatusClimaOnline
    fonte: str = Field(min_length=1)
    origem_coordenada: Literal["centroide_ibge"] = "centroide_ibge"
    chuva_72h_mm: Decimal | None = Field(default=None, ge=0)
    horas_analisadas: int | None = Field(default=None, ge=0)
    mensagem: str = Field(min_length=1)


class AtlasAlertaLive(StrictOutputModel):
    """Alerta municipal sanitizado extraido de atlas-risco-br/data/live_national.json."""

    alert_id: str = Field(min_length=1)
    agency: str = Field(min_length=1)
    event_type: str = Field(min_length=1)
    severity: str = Field(min_length=1)
    onset_utc: str | None = None
    expires_utc: str | None = None
    headline: str = Field(min_length=1)


class AtlasLiveResumo(StrictOutputModel):
    """Resumo opcional e somente-leitura de live_national.json para o municipio."""

    status: StatusAtlasLive
    generated_at_utc: str | None = None
    cemaden_is_stale: bool | None = None
    alertas_cemaden_count: int = Field(default=0, ge=0)
    alertas_inmet_count: int = Field(default=0, ge=0)
    chuva_max_24h_mm: Decimal | None = Field(default=None, ge=0)
    estacoes_reportando: int | None = Field(default=None, ge=0)
    alertas: tuple[AtlasAlertaLive, ...] = ()
    mensagem: str = Field(min_length=1)


class ZarcManifestoResumo(StrictOutputModel):
    """Resumo de descoberta dos 27 shards estaduais do ZARC."""

    release_tag: str = Field(min_length=1)
    generated_at: str = Field(min_length=1)
    license: str = Field(min_length=1)
    total_ufs: int = Field(ge=1, le=27)
    ufs_disponiveis: tuple[UfBrasil, ...]
    total_rows: int = Field(ge=0)
    safra_counts: dict[str, int]


class ZarcResult(StrictOutputModel):
    """Saida deterministica completa do modulo ZARC e risco climatico (Zero-PII)."""

    status: StatusConsultaZarc
    code_muni: int = Field(ge=1000000, le=9999999)
    municipio_nome: str = Field(min_length=1)
    uf: UfBrasil
    bioma: str = Field(min_length=1)
    centroide_ibge_lat: Decimal = Field(ge=-90, le=90)
    centroide_ibge_lon: Decimal = Field(ge=-180, le=180)
    mf_source: str = Field(min_length=1)
    cultura_filtro: str | None = None
    solo_filtro: str | None = None
    ciclo_filtro: str | None = None
    manejo_filtro: str | None = None
    safra_filtro: str | None = None
    nivel_manejo_filtro: str | None = None
    total_janelas: int = Field(ge=0)
    janelas: tuple[ZarcJanela, ...]
    portarias_encontradas: tuple[str, ...]
    safras_encontradas: tuple[str, ...]
    contem_safra_fallback: bool
    culturas_disponiveis_municipio: tuple[str, ...] = ()
    guia_solos_ad: tuple[ZarcSoloGuia, ...]
    aviso_analise_solo: str = Field(min_length=1)
    exige_zarc_proagro: bool
    nota_proagro_psr: str = Field(min_length=1)
    historico_climatico: HistoricoClimaticoMunicipal
    clima_online: ClimaOnlineResumo
    atlas_live: AtlasLiveResumo
    alertas: tuple[str, ...]
    proximos_passos: tuple[ActionStep, ...]
    citacoes: tuple[LegalCitation, ...]
    versao_parametros: str = Field(min_length=1)
    aviso_legal: str = Field(min_length=1)


__all__ = [
    "AtlasAlertaLive",
    "AtlasLiveResumo",
    "ClimaOnlineResumo",
    "HistoricoClimaticoMunicipal",
    "StatusAtlasLive",
    "StatusClimaOnline",
    "StatusConsultaZarc",
    "ZarcDecendioCalendario",
    "ZarcInput",
    "ZarcJanela",
    "ZarcManifestoResumo",
    "ZarcResult",
    "ZarcSoloGuia",
]
