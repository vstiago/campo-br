"""Motor determinístico ZARC 2026/2027, solos AD1-AD6 e risco climático (WBS 3.5).

Regras implementadas com aritmética exata (``Decimal`` / ``ROUND_HALF_UP``, zero
``float`` nos modelos de saída), 100% stdlib em runtime (sem ``httpx``, ``duckdb``
ou ``geopandas``) e offline-first por padrão:

- **Consulta offline de 36 decêndios** via ``catalog/zarc.py`` (riscos 20%, 30% e
  40%, portarias SPA/MAPA, classes de solo AD1-AD6 e legado Tipo 1-3, além de
  alerta explícito quando a janela provém de fallback ``2025/2026``).
- **Guia educativo de solos AD1-AD6** (IN SPA/MAPA nº 1/2022) com aviso expresso
  de que não substitui análise granulométrica laboratorial assinada por
  engenheiro agrônomo.
- **PROAGRO / PSR** (parâmetros carregados de TOML via ``load_params``): alerta
  de obrigatoriedade de plantio dentro da janela ZARC para manutenção de cobertura.
- **Histórico climático offline** via ``catalog/municipios.py``: decretos
  S2iD/DOU de estiagem/seca e excesso hídrico, projeções AdaptaBrasil 2030/2050
  e alertas explícitos para os 4 municípios com fallback de ``mf_source``.
- **Enriquecimento online opcional (desligado por padrão, degradação graciosa):**
  - Open-Meteo (chuva 72h) consultado **estritamente** pelo centróide público
    IBGE do município (nunca coordenadas privadas do usuário), com validação de
    host/esquema/parâmetros e timeout curto (5 s).
  - Leitor local opcional e somente-leitura de
    ``atlas-risco-br/data/live_national.json`` (via argumento ou env var
    ``CAMPO_BR_ATLAS_LIVE_PATH``), extraindo apenas alertas municipais sanitizados.
  - Deep-link Zero-PII para ``https://vstiago.github.io/atlas-risco-br/#muni=<IBGE>``.
"""

from __future__ import annotations

import json
import os
import re
import stat
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from contextlib import AbstractContextManager
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Protocol, cast

from campo_br.catalog.municipios import MunicipioAgro, get_municipio
from campo_br.catalog.zarc import ZarcRow, get_zarc_manifest, query_zarc
from campo_br.core.citations import AVISO_LEGAL_CAMPO, ActionStep, LegalCitation
from campo_br.core.money import ZERO
from campo_br.core.zero_pii import detect_pii_in_string
from campo_br.models._base import UfBrasil
from campo_br.models.zarc import (
    AtlasAlertaLive,
    AtlasLiveResumo,
    ClimaOnlineResumo,
    HistoricoClimaticoMunicipal,
    StatusConsultaZarc,
    ZarcDecendioCalendario,
    ZarcInput,
    ZarcJanela,
    ZarcManifestoResumo,
    ZarcResult,
    ZarcSoloGuia,
)
from campo_br.params import load_params

OPEN_METEO_ENDPOINT = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_HOST = "api.open-meteo.com"
OPEN_METEO_PATH = "/v1/forecast"
OPEN_METEO_TIMEOUT_SECONDS = 5.0
ATLAS_RISCO_PORTAL_BASE = "https://vstiago.github.io/atlas-risco-br/"
ATLAS_LIVE_ENV_VAR = "CAMPO_BR_ATLAS_LIVE_PATH"

_ALLOWED_OPEN_METEO_PARAMS: frozenset[str] = frozenset(
    {"latitude", "longitude", "hourly", "past_days", "forecast_days", "timezone"}
)
_MAX_OPEN_METEO_BYTES = 1 * 1024 * 1024  # 1 MiB
_MAX_ATLAS_LIVE_BYTES = 10 * 1024 * 1024  # 10 MiB
_ALERT_ID_RE = re.compile(r"^[A-Za-z0-9_.:/-]{1,80}$")
_FORMATTED_CPF_RE = re.compile(r"\b\d{3}\.\d{3}\.\d{3}-\d{2}\b")
_FORMATTED_CNPJ_RE = re.compile(
    r"\b[0-9A-Za-z]{2}\.[0-9A-Za-z]{3}\.[0-9A-Za-z]{3}/[0-9A-Za-z]{4}-\d{2}\b"
)
_FORMATTED_CAR_RE = re.compile(r"\b[A-Z]{2}-\d{7}-[0-9A-Fa-f]{32}\b", re.IGNORECASE)
_SAFRA_FALLBACK = "2025/2026"
_USER_AGENT = "campo-br/0.1 (+https://github.com/vstiago/campo-br)"

_URL_CF88 = "https://www.planalto.gov.br/ccivil_03/constituicao/constituicao.htm"
_URL_MAPA = "https://www.gov.br/agricultura/pt-br"
_URL_ZARC_DADOS = (
    "https://dados.agricultura.gov.br/dataset/tabua-de-risco-zoneamento-agricola-de-risco-climatico"
)
_URL_BCB_MCR = "https://www3.bcb.gov.br/mcr"
_URL_DECRETO_5121 = "https://www.planalto.gov.br/ccivil_03/_ato2004-2006/2004/decreto/d5121.htm"
_URL_LEI_10823 = "https://www.planalto.gov.br/ccivil_03/leis/2003/l10.823.htm"

_MF_SOURCE_AREA_OPERACIONAL = "area_operacional_ibge_fallback"
_MF_SOURCE_DISTRITO_ESTADUAL = "distrito_estadual_ref_fallback"
_MF_SOURCE_PARENT_MUNICIPALITY = "incra_parent_municipality_fallback"
_CODE_BOA_ESPERANCA_DO_NORTE = 5101837

AVISO_ANALISE_SOLO = (
    "Este guia de classes AD1-AD6 (IN SPA/MAPA nº 1/2022) tem caráter exclusivamente "
    "educativo e referencial. NÃO substitui análise granulométrica laboratorial "
    "(teores de areia, silte e argila) nem enquadramento técnico assinado por "
    "engenheiro agrônomo. Solos com AD abaixo de 0,34 mm/cm ficam fora da faixa AD1."
)

_MESES_PT: tuple[tuple[int, str, int], ...] = (
    (1, "Jan", 31),
    (2, "Fev", 28),
    (3, "Mar", 31),
    (4, "Abr", 30),
    (5, "Mai", 31),
    (6, "Jun", 30),
    (7, "Jul", 31),
    (8, "Ago", 31),
    (9, "Set", 30),
    (10, "Out", 31),
    (11, "Nov", 30),
    (12, "Dez", 31),
)


def _build_calendario_decendios() -> tuple[ZarcDecendioCalendario, ...]:
    items: list[ZarcDecendioCalendario] = []
    num = 1
    for mes, mes_nome, ultimo_dia in _MESES_PT:
        faixas = ((1, 1, 10), (2, 11, 20), (3, 21, ultimo_dia))
        for dec_no_mes, d_ini, d_fim in faixas:
            periodo = (
                "21-28/29 fev"
                if mes == 2 and dec_no_mes == 3
                else f"{d_ini}-{d_fim} {mes_nome.lower()}"
            )
            rotulo = f"{mes_nome}/{dec_no_mes}º ({periodo})"
            items.append(
                ZarcDecendioCalendario(
                    numero=num,
                    mes=mes,
                    mes_nome=mes_nome,
                    decendio_no_mes=dec_no_mes,
                    periodo=periodo,
                    rotulo=rotulo,
                )
            )
            num += 1
    return tuple(items)


CALENDARIO_DECENDIOS: tuple[ZarcDecendioCalendario, ...] = _build_calendario_decendios()

GUIA_SOLOS_AD: tuple[ZarcSoloGuia, ...] = (
    ZarcSoloGuia(
        codigo_zarc="11",
        classe="AD1",
        ad_min_mm_cm=Decimal("0.34"),
        ad_max_mm_cm=Decimal("0.46"),
        faixa_ad_descricao="0,34 a < 0,46 mm/cm",
        perfil_textural_educativo=(
            "Solos de baixa retenção hídrica, tipicamente muito arenosos ou "
            "com baixo teor de argila e silte."
        ),
        nota_enquadramento=(
            "Maior sensibilidade a veranicos; exige confirmação por análise "
            "granulométrica laboratorial (IN SPA/MAPA nº 1/2022)."
        ),
        referencia_normativa="IN SPA/MAPA nº 1/2022",
    ),
    ZarcSoloGuia(
        codigo_zarc="12",
        classe="AD2",
        ad_min_mm_cm=Decimal("0.46"),
        ad_max_mm_cm=Decimal("0.61"),
        faixa_ad_descricao="0,46 a < 0,61 mm/cm",
        perfil_textural_educativo=(
            "Solos de retenção hídrica baixa a média, geralmente arenosos a franco-arenosos."
        ),
        nota_enquadramento=(
            "Faixa intermediária inferior; substitui gradualmente a antiga "
            "classificação Tipo 1/2 em portarias atualizadas."
        ),
        referencia_normativa="IN SPA/MAPA nº 1/2022",
    ),
    ZarcSoloGuia(
        codigo_zarc="13",
        classe="AD3",
        ad_min_mm_cm=Decimal("0.61"),
        ad_max_mm_cm=Decimal("0.80"),
        faixa_ad_descricao="0,61 a < 0,80 mm/cm",
        perfil_textural_educativo=(
            "Solos de retenção hídrica média, tipicamente textura média "
            "(franco-arenosa a franco-argilo-arenosa)."
        ),
        nota_enquadramento=(
            "Enquadramento depende de laudo laboratorial de areia, silte e "
            "argila segundo funções de pedotransferência oficiais."
        ),
        referencia_normativa="IN SPA/MAPA nº 1/2022",
    ),
    ZarcSoloGuia(
        codigo_zarc="14",
        classe="AD4",
        ad_min_mm_cm=Decimal("0.80"),
        ad_max_mm_cm=Decimal("1.06"),
        faixa_ad_descricao="0,80 a < 1,06 mm/cm",
        perfil_textural_educativo=(
            "Solos de retenção hídrica média a alta, frequentemente de textura "
            "média-argilosa a argilosa."
        ),
        nota_enquadramento=(
            "Classe comum em áreas de grãos; confirmar profundidade efetiva e "
            "granulometria em laboratório credenciado."
        ),
        referencia_normativa="IN SPA/MAPA nº 1/2022",
    ),
    ZarcSoloGuia(
        codigo_zarc="15",
        classe="AD5",
        ad_min_mm_cm=Decimal("1.06"),
        ad_max_mm_cm=Decimal("1.40"),
        faixa_ad_descricao="1,06 a < 1,40 mm/cm",
        perfil_textural_educativo=(
            "Solos de alta retenção hídrica, tipicamente argilosos a muito "
            "argilosos ou ricos em silte."
        ),
        nota_enquadramento=(
            "Menor exposição a veranicos curtos; não substitui laudo técnico de enquadramento AD."
        ),
        referencia_normativa="IN SPA/MAPA nº 1/2022",
    ),
    ZarcSoloGuia(
        codigo_zarc="16",
        classe="AD6",
        ad_min_mm_cm=Decimal("1.40"),
        ad_max_mm_cm=Decimal("2.00"),
        faixa_ad_descricao=">= 1,40 mm/cm (referência até 2,00 mm/cm)",
        perfil_textural_educativo=(
            "Solos de muito alta retenção hídrica, muito argilosos, siltosos "
            "ou com elevada capacidade de água disponível."
        ),
        nota_enquadramento=(
            "Faixa máxima do zoneamento AD1-AD6; exigir análise laboratorial "
            "e recomendação de engenheiro agrônomo."
        ),
        referencia_normativa="IN SPA/MAPA nº 1/2022",
    ),
)

_GUIA_SOLOS_BY_CODE: dict[str, ZarcSoloGuia] = {g.codigo_zarc: g for g in GUIA_SOLOS_AD}


class _SupportsRead(Protocol):
    def read(self, size: int = -1) -> bytes: ...


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Bloqueia qualquer redirecionamento HTTP (301/302/303/307/308) contra SSRF/downgrade."""

    def redirect_request(
        self,
        req: urllib.request.Request,
        fp: Any,
        code: int,
        msg: str,
        headers: Any,
        newurl: str,
    ) -> urllib.request.Request | None:
        raise urllib.error.HTTPError(
            req.full_url,
            code,
            f"Redirecionamento HTTP {code} bloqueado por política de segurança",
            headers,
            fp,
        )


HttpOpener = Callable[[urllib.request.Request, float], AbstractContextManager[_SupportsRead]]


def _fmt_dec_br(value: Decimal) -> str:
    """Formata Decimal sem notação científica com vírgula decimal (pt-BR)."""
    return format(value, "f").replace(".", ",")


def _fmt_coord_ascii(value: float) -> str:
    """Formata coordenada pública IBGE como string decimal ASCII sem notação científica."""
    return format(Decimal(str(value)), "f")


def _decimal_from_coord(value: float) -> Decimal:
    return Decimal(str(value))


def _is_env_offline() -> bool:
    env_val = os.environ.get("CAMPO_BR_OFFLINE", "").strip().lower()
    return env_val in {"1", "true", "yes"}


def _default_http_opener(
    req: urllib.request.Request,
    timeout: float,
) -> AbstractContextManager[_SupportsRead]:
    opener = urllib.request.build_opener(_NoRedirectHandler())
    return cast(AbstractContextManager[_SupportsRead], opener.open(req, timeout=timeout))


def obter_guia_solos_ad() -> tuple[ZarcSoloGuia, ...]:
    """Retorna o guia educativo de referência das classes AD1-AD6 (IN SPA/MAPA nº 1/2022)."""
    return GUIA_SOLOS_AD


def descrever_decendio(numero: int) -> str:
    """Retorna rótulo legível em português para um decêndio anual de 1 a 36."""
    if isinstance(numero, bool) or not isinstance(numero, int) or not (1 <= numero <= 36):
        raise ValueError(f"Decêndio inválido: {numero!r}. Informe inteiro de 1 a 36.")
    return CALENDARIO_DECENDIOS[numero - 1].rotulo


def gerar_deeplink_atlas_risco(code_muni: int) -> str:
    """Gera deep-link Zero-PII para o portal público atlas-risco-br usando apenas IBGE."""
    if (
        isinstance(code_muni, bool)
        or not isinstance(code_muni, int)
        or not (1000000 <= code_muni <= 9999999)
    ):
        raise ValueError(f"Código IBGE inválido para deep-link: {code_muni!r}.")
    return f"{ATLAS_RISCO_PORTAL_BASE}#muni={code_muni}"


def resumo_manifesto_zarc(
    *,
    cache_dir: Path | None = None,
    local_dir: Path | None = None,
) -> ZarcManifestoResumo:
    """Retorna resumo de descoberta dos 27 shards estaduais do ZARC."""
    manifest = get_zarc_manifest(cache_dir=cache_dir, local_dir=local_dir)
    ufs_sorted = tuple(sorted(cast(list[UfBrasil], list(manifest.ufs.keys()))))
    return ZarcManifestoResumo(
        release_tag=manifest.release_tag,
        generated_at=manifest.generated_at,
        license=manifest.license,
        total_ufs=manifest.total_ufs,
        ufs_disponiveis=ufs_sorted,
        total_rows=manifest.total_rows,
        safra_counts=dict(manifest.safra_counts),
    )


def listar_culturas_municipio(
    code_muni: int | str,
    *,
    safra: str | None = None,
    cache_dir: Path | None = None,
    local_dir: Path | None = None,
    offline: bool = True,
    fetcher: Callable[[str], bytes] | None = None,
) -> list[str]:
    """Lista culturas distintas disponíveis no shard ZARC para um município IBGE."""
    rows = query_zarc(
        code_muni,
        safra=safra,
        cache_dir=cache_dir,
        local_dir=local_dir,
        offline=offline,
        fetcher=fetcher,
    )
    return sorted({row.cultura for row in rows})


def _append_mf_source_alerts_and_citations(
    muni: MunicipioAgro,
    alertas: list[str],
    citacoes: list[LegalCitation],
) -> None:
    """Emite alertas explícitos para os fallbacks conhecidos da base municipal INCRA/IBGE."""
    mf_ha_br = _fmt_dec_br(muni.mf_ha)
    if muni.mf_source == _MF_SOURCE_AREA_OPERACIONAL:
        alertas.append(
            f"ATENÇÃO: '{muni.name}/{muni.uf}' (IBGE {muni.code_muni}) é um corpo hídrico "
            "operacional do IBGE sem imóveis rurais cadastrados no INCRA "
            f"(mf_source={muni.mf_source}). O módulo fiscal de {mf_ha_br} ha é apenas "
            "uma referência lindeira de fallback."
        )
    elif muni.mf_source == _MF_SOURCE_DISTRITO_ESTADUAL:
        alertas.append(
            f"ATENÇÃO: '{muni.name}/{muni.uf}' (IBGE {muni.code_muni}) é Distrito Estadual "
            "(art. 15 do ADCT), ausente na tabela municipal rural do INCRA 2013 "
            f"(mf_source={muni.mf_source}). Adotado o módulo fiscal referencial de {mf_ha_br} ha "
            "(capital Recife) apenas para fins informativos."
        )
        citacoes.append(
            LegalCitation(
                norma="ADCT (Constituição Federal de 1988)",
                dispositivo="Art. 15",
                url_oficial=f"{_URL_CF88}#adct",
                resumo="Regime constitucional do Distrito Estadual de Fernando de Noronha.",
            )
        )
    elif muni.mf_source == _MF_SOURCE_PARENT_MUNICIPALITY:
        origem = (
            "Sorriso/MT e Nova Ubiratã/MT"
            if muni.code_muni == _CODE_BOA_ESPERANCA_DO_NORTE
            else "município(s) de origem"
        )
        alertas.append(
            f"ATENÇÃO: '{muni.name}/{muni.uf}' (IBGE {muni.code_muni}) é município recém-instalado "
            "(01/01/2025) sem linha própria na tabela INCRA 2013 "
            f"(mf_source={muni.mf_source}). Adotado o módulo fiscal de {mf_ha_br} ha "
            f"com base em {origem}."
        )


def _build_historico_climatico(
    muni: MunicipioAgro,
    alertas: list[str],
) -> HistoricoClimaticoMunicipal:
    alerta_seca = muni.s2id_seca_count > 0
    alerta_excesso = muni.s2id_excesso_hidrico_count > 0

    if alerta_seca:
        ultimo_txt = (
            f" (último registro em {muni.s2id_seca_ultimo_ano})"
            if muni.s2id_seca_ultimo_ano is not None
            else ""
        )
        alertas.append(
            f"Histórico S2iD/DOU: {muni.name}/{muni.uf} registra {muni.s2id_seca_count} "
            f"decreto(s) de estiagem/seca{ultimo_txt}. Priorize janelas de menor risco (20%) "
            "e avalie seguro rural/PROAGRO."
        )
    if alerta_excesso:
        alertas.append(
            f"Histórico S2iD/DOU: {muni.name}/{muni.uf} registra "
            f"{muni.s2id_excesso_hidrico_count} decreto(s) de excesso hídrico/inundação."
        )
    if (
        muni.adapta_drought_2030_pess is None
        and muni.adapta_drought_2050_pess is None
        and muni.adapta_drought_class is None
    ):
        alertas.append(
            f"Projeções climáticas AdaptaBrasil 2030/2050 não disponíveis para "
            f"{muni.name}/{muni.uf} (IBGE {muni.code_muni})."
        )
    elif muni.adapta_drought_class is not None:
        p30 = (
            _fmt_dec_br(muni.adapta_drought_2030_pess)
            if muni.adapta_drought_2030_pess is not None
            else "n/d"
        )
        p50 = (
            _fmt_dec_br(muni.adapta_drought_2050_pess)
            if muni.adapta_drought_2050_pess is not None
            else "n/d"
        )
        alertas.append(
            f"AdaptaBrasil seca (cenário pessimista): classe '{muni.adapta_drought_class}' "
            f"(2030: {p30}; 2050: {p50})."
        )

    return HistoricoClimaticoMunicipal(
        s2id_seca_count=muni.s2id_seca_count,
        s2id_excesso_hidrico_count=muni.s2id_excesso_hidrico_count,
        s2id_seca_ultimo_ano=muni.s2id_seca_ultimo_ano,
        adapta_drought_present=muni.adapta_drought_present,
        adapta_drought_2030_pess=muni.adapta_drought_2030_pess,
        adapta_drought_2050_pess=muni.adapta_drought_2050_pess,
        adapta_drought_class=muni.adapta_drought_class,
        alerta_historico_seca=alerta_seca,
        alerta_historico_excesso_hidrico=alerta_excesso,
        atlas_risco_url=gerar_deeplink_atlas_risco(muni.code_muni),
    )


def _row_to_janela(row: ZarcRow) -> ZarcJanela:
    dec_20 = tuple(idx for idx, val in enumerate(row.decendios, start=1) if val == 20)
    dec_30 = tuple(idx for idx, val in enumerate(row.decendios, start=1) if val == 30)
    dec_40 = tuple(idx for idx, val in enumerate(row.decendios, start=1) if val == 40)
    non_zero = [val for val in row.decendios if val > 0]
    melhor = min(non_zero) if non_zero else None
    return ZarcJanela(
        cultura=row.cultura,
        safra=row.safra,
        portaria=row.portaria,
        manejo_code=row.manejo_code,
        manejo_label=row.manejo_label,
        clima_code=row.clima_code,
        clima_label=row.clima_label,
        ciclo=row.ciclo,
        solo_code=row.solo_code,
        solo_label=row.solo_label,
        solo_system=row.solo_system,
        nivel_manejo=row.nivel_manejo,
        produtividade=row.produtividade,
        decendios_raw=row.decendios_raw,
        decendios=row.decendios,
        decendios_20_pct=dec_20,
        decendios_30_pct=dec_30,
        decendios_40_pct=dec_40,
        total_decendios_indicados=len(non_zero),
        melhor_risco_pct=melhor,
        safra_fallback=(row.safra == _SAFRA_FALLBACK),
        guia_solo_ad=_GUIA_SOLOS_BY_CODE.get(row.solo_code),
    )


def _build_open_meteo_url(muni: MunicipioAgro) -> str:
    params = {
        "latitude": _fmt_coord_ascii(muni.centroid_lat),
        "longitude": _fmt_coord_ascii(muni.centroid_lon),
        "hourly": "precipitation",
        "past_days": "3",
        "forecast_days": "0",
        "timezone": "UTC",
    }
    url = f"{OPEN_METEO_ENDPOINT}?{urllib.parse.urlencode(params)}"
    parsed = urllib.parse.urlsplit(url)
    if (
        parsed.scheme != "https"
        or parsed.netloc != OPEN_METEO_HOST
        or parsed.path != OPEN_METEO_PATH
    ):
        raise ValueError(f"URL Open-Meteo inválida bloqueada por segurança: {url!r}.")
    qs_keys = set(urllib.parse.parse_qs(parsed.query).keys())
    if not qs_keys.issubset(_ALLOWED_OPEN_METEO_PARAMS):
        raise ValueError(f"Parâmetros inesperados na URL Open-Meteo: {sorted(qs_keys)!r}.")
    return url


def _fetch_open_meteo_clima(
    muni: MunicipioAgro,
    *,
    enabled: bool,
    http_opener: HttpOpener | None = None,
) -> ClimaOnlineResumo:
    fonte = f"Open-Meteo ({OPEN_METEO_HOST})"
    if not enabled:
        return ClimaOnlineResumo(
            status="desabilitado",
            fonte=fonte,
            mensagem=(
                "Enriquecimento climático online desabilitado (modo 100% offline). "
                "Ative incluir_clima_online=True para consultar chuva 72h no centróide IBGE."
            ),
        )
    if _is_env_offline():
        return ClimaOnlineResumo(
            status="indisponivel_offline",
            fonte=fonte,
            mensagem=(
                "Consulta Open-Meteo ignorada porque o modo offline (CAMPO_BR_OFFLINE) está ativo."
            ),
        )

    url = _build_open_meteo_url(muni)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": _USER_AGENT,
            "Accept": "application/json",
        },
    )
    opener = http_opener if http_opener is not None else _default_http_opener
    try:
        with opener(req, OPEN_METEO_TIMEOUT_SECONDS) as resp:
            raw_bytes = resp.read(_MAX_OPEN_METEO_BYTES + 1)
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            msg = (
                f"Open-Meteo tentou redirecionamento HTTP {exc.code} "
                "(bloqueado por segurança); usando modo offline."
            )
        else:
            msg = f"Open-Meteo respondeu com erro HTTP {exc.code}; usando modo offline."
        return ClimaOnlineResumo(
            status="erro",
            fonte=fonte,
            mensagem=msg,
        )
    except (urllib.error.URLError, TimeoutError, OSError):
        return ClimaOnlineResumo(
            status="indisponivel_offline",
            fonte=fonte,
            mensagem=(
                "Open-Meteo indisponível ou tempo limite excedido; "
                "consulta ZARC mantida normalmente em modo offline."
            ),
        )

    if len(raw_bytes) > _MAX_OPEN_METEO_BYTES:
        return ClimaOnlineResumo(
            status="erro",
            fonte=fonte,
            mensagem=(
                "Resposta do Open-Meteo excedeu o limite máximo de tamanho; "
                "consulta ZARC mantida normalmente em modo offline."
            ),
        )

    def _reject_json_constant(token: str) -> Decimal:
        raise ValueError(f"Constante JSON não permitida: {token}")

    try:
        payload = json.loads(
            raw_bytes.decode("utf-8"),
            parse_float=Decimal,
            parse_constant=_reject_json_constant,
        )
        if not isinstance(payload, dict):
            raise ValueError("Payload JSON não é objeto.")
        hourly = payload.get("hourly")
        if not isinstance(hourly, dict):
            raise ValueError("Bloco 'hourly' ausente.")
        precip_list = hourly.get("precipitation")
        if not isinstance(precip_list, list):
            raise ValueError("Lista 'hourly.precipitation' ausente.")

        sample = precip_list[-72:]
        total = ZERO
        horas_validas = 0
        for item in sample:
            if item is None or isinstance(item, bool):
                continue
            val = item if isinstance(item, Decimal) else Decimal(str(item))
            if not val.is_finite() or val < ZERO:
                continue
            total += val
            horas_validas += 1
        chuva_72h = total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, InvalidOperation, TypeError):
        return ClimaOnlineResumo(
            status="erro",
            fonte=fonte,
            mensagem=(
                "Resposta do Open-Meteo em formato inesperado; "
                "consulta ZARC mantida normalmente em modo offline."
            ),
        )

    return ClimaOnlineResumo(
        status="ok",
        fonte=fonte,
        chuva_72h_mm=chuva_72h,
        horas_analisadas=horas_validas,
        mensagem=(
            f"Chuva acumulada recente no centróide IBGE ({muni.name}/{muni.uf}): "
            f"{_fmt_dec_br(chuva_72h)} mm em {horas_validas} hora(s) analisada(s)."
        ),
    )


def _sanitize_live_text(value: object, fallback: str) -> str | None:
    if value is None:
        return fallback
    text = str(value).strip()
    if not text:
        return fallback
    if detect_pii_in_string(text) is not None:
        return None
    return text[:320]


def _sanitize_alert_id(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not _ALERT_ID_RE.fullmatch(text):
        return None
    if (
        "://" in text
        or _FORMATTED_CPF_RE.search(text)
        or _FORMATTED_CNPJ_RE.search(text)
        or _FORMATTED_CAR_RE.search(text)
    ):
        return None
    return text


def _extract_live_alert(raw: object, default_agency: str) -> AtlasAlertaLive | None:
    if not isinstance(raw, dict):
        return None
    alert_id = _sanitize_alert_id(raw.get("alert_id"))
    agency = _sanitize_live_text(raw.get("agency"), default_agency)
    event_type = _sanitize_live_text(raw.get("event_type"), "Alerta meteorológico")
    severity = _sanitize_live_text(raw.get("severity"), "desconhecida")
    headline = _sanitize_live_text(raw.get("headline"), "")
    if not alert_id or not agency or not event_type or not severity or not headline:
        return None
    onset_raw = raw.get("onset_utc")
    expires_raw = raw.get("expires_utc")
    onset = _sanitize_live_text(onset_raw, "") if onset_raw else None
    expires = _sanitize_live_text(expires_raw, "") if expires_raw else None
    return AtlasAlertaLive(
        alert_id=alert_id,
        agency=agency,
        event_type=event_type,
        severity=severity,
        onset_utc=onset or None,
        expires_utc=expires or None,
        headline=headline,
    )


def _read_atlas_live_snapshot(
    muni: MunicipioAgro,
    *,
    enabled: bool,
    atlas_live_path: Path | None = None,
) -> AtlasLiveResumo:
    if not enabled:
        return AtlasLiveResumo(
            status="desabilitado",
            mensagem="Leitura opcional de live_national.json desabilitada.",
        )

    resolved_path: Path | None
    if atlas_live_path is not None:
        resolved_path = atlas_live_path
    else:
        env_path = os.environ.get(ATLAS_LIVE_ENV_VAR, "").strip()
        resolved_path = Path(env_path) if env_path else None

    if resolved_path is None:
        return AtlasLiveResumo(
            status="nao_configurado",
            mensagem=(
                f"Caminho local para live_national.json não configurado "
                f"(defina {ATLAS_LIVE_ENV_VAR} ou informe atlas_live_path)."
            ),
        )

    if ".." in resolved_path.parts:
        return AtlasLiveResumo(
            status="erro",
            mensagem=("Caminho local inválido para live_national.json (travessia '..' bloqueada)."),
        )
    if resolved_path.is_symlink():
        return AtlasLiveResumo(
            status="erro",
            mensagem=("Caminho local inválido para live_national.json (symlink não permitido)."),
        )
    if resolved_path.suffix.lower() != ".json":
        return AtlasLiveResumo(
            status="erro",
            mensagem=("Caminho local inválido para live_national.json (extensão deve ser .json)."),
        )

    try:
        st = os.lstat(resolved_path)
    except FileNotFoundError:
        return AtlasLiveResumo(
            status="indisponivel_offline",
            mensagem=(
                "Arquivo local live_national.json ausente; "
                "consulta ZARC mantida normalmente em modo offline."
            ),
        )
    except OSError:
        return AtlasLiveResumo(
            status="erro",
            mensagem="Não foi possível inspecionar live_national.json local.",
        )

    if stat.S_ISLNK(st.st_mode) or not stat.S_ISREG(st.st_mode):
        return AtlasLiveResumo(
            status="erro",
            mensagem=(
                "Caminho local inválido para live_national.json "
                "(apenas arquivo regular é permitido)."
            ),
        )
    if st.st_size > _MAX_ATLAS_LIVE_BYTES:
        return AtlasLiveResumo(
            status="erro",
            mensagem="Arquivo local live_national.json excede o limite máximo permitido.",
        )

    try:
        open_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(resolved_path, open_flags)
        with os.fdopen(fd, "rb") as fh:
            raw_bytes = fh.read(_MAX_ATLAS_LIVE_BYTES + 1)
        if len(raw_bytes) > _MAX_ATLAS_LIVE_BYTES:
            return AtlasLiveResumo(
                status="erro",
                mensagem="Arquivo local live_national.json excede o limite máximo permitido.",
            )
        data = json.loads(raw_bytes.decode("utf-8"), parse_float=Decimal)
        if not isinstance(data, dict):
            raise ValueError("Conteúdo JSON não é objeto.")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValueError):
        return AtlasLiveResumo(
            status="erro",
            mensagem=(
                "Arquivo local live_national.json ilegível ou malformado; "
                "alertas ao vivo ignorados."
            ),
        )

    muni_key = str(muni.code_muni)
    alertas_out: list[AtlasAlertaLive] = []

    cem_map = data.get("cemaden_alerts_by_muni")
    cem_count = 0
    if isinstance(cem_map, dict):
        cem_items = cem_map.get(muni_key)
        if isinstance(cem_items, list):
            for raw_item in cem_items:
                parsed = _extract_live_alert(raw_item, "CEMADEN")
                if parsed is not None:
                    alertas_out.append(parsed)
                    cem_count += 1

    inmet_ids_map = data.get("inmet_alert_ids_by_muni")
    inmet_by_id = data.get("inmet_alerts_by_id")
    inmet_count = 0
    if isinstance(inmet_ids_map, dict) and isinstance(inmet_by_id, dict):
        inmet_ids = inmet_ids_map.get(muni_key)
        if isinstance(inmet_ids, list):
            for aid in inmet_ids:
                if not isinstance(aid, str):
                    continue
                parsed = _extract_live_alert(inmet_by_id.get(aid), "INMET")
                if parsed is not None:
                    alertas_out.append(parsed)
                    inmet_count += 1

    chuva_max_24h: Decimal | None = None
    estacoes: int | None = None
    rain_map = data.get("muni_rain_max_24h")
    if isinstance(rain_map, dict):
        rain_item = rain_map.get(muni_key)
        if isinstance(rain_item, dict):
            raw_mm = rain_item.get("max_24h_mm")
            if raw_mm is not None and not isinstance(raw_mm, bool):
                try:
                    mm_dec = raw_mm if isinstance(raw_mm, Decimal) else Decimal(str(raw_mm))
                    if mm_dec.is_finite() and mm_dec >= ZERO:
                        chuva_max_24h = mm_dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                except (InvalidOperation, ValueError, TypeError):
                    chuva_max_24h = None
            raw_st = rain_item.get("station_count")
            if isinstance(raw_st, int) and not isinstance(raw_st, bool) and raw_st >= 0:
                estacoes = raw_st

    gen_raw = data.get("generated_at_utc")
    gen_sanitized = _sanitize_live_text(gen_raw, "") if isinstance(gen_raw, str) else None
    gen_utc = gen_sanitized or None
    stale_raw = data.get("cemaden_is_stale")
    cem_stale = stale_raw if isinstance(stale_raw, bool) else None

    total_alertas = len(alertas_out)
    msg = (
        f"Snapshot local atlas-risco-br carregado para {muni.name}/{muni.uf}: "
        f"{total_alertas} alerta(s) ativo(s) ({cem_count} CEMADEN, {inmet_count} INMET)."
    )
    return AtlasLiveResumo(
        status="ok",
        generated_at_utc=gen_utc,
        cemaden_is_stale=cem_stale,
        alertas_cemaden_count=cem_count,
        alertas_inmet_count=inmet_count,
        chuva_max_24h_mm=chuva_max_24h,
        estacoes_reportando=estacoes,
        alertas=tuple(alertas_out),
        mensagem=msg,
    )


def _build_citations(
    proagro_resolucao: str,
    portarias: tuple[str, ...],
    citacoes: list[LegalCitation],
) -> None:
    citacoes.extend(
        [
            LegalCitation(
                norma="IN SPA/MAPA nº 1/2022",
                dispositivo="Classificação de solos AD1-AD6",
                url_oficial=_URL_MAPA,
                resumo=(
                    "Define as 6 classes de capacidade de água disponível (AD) em "
                    "solos para fins do Zoneamento Agrícola de Risco Climático."
                ),
            ),
            LegalCitation(
                norma=proagro_resolucao,
                dispositivo="MCR 12-10 (PROAGRO e ZARC)",
                url_oficial=_URL_BCB_MCR,
                resumo=(
                    "Exige observância integral da janela de plantio e classe de "
                    "solo do ZARC para enquadramento e cobertura do PROAGRO."
                ),
            ),
            LegalCitation(
                norma="Lei nº 10.823/2003 / Decreto nº 5.121/2004",
                dispositivo="Programa de Subvenção ao Prêmio do Seguro Rural (PSR)",
                url_oficial=_URL_DECRETO_5121,
                resumo=(
                    "Subordina a cobertura e subvenção do seguro rural à observância "
                    "do zoneamento oficial (ZARC) quando disponível para a cultura."
                ),
            ),
        ]
    )
    if portarias:
        lista = ", ".join(portarias[:5])
        sufixo = f" (+{len(portarias) - 5} outra(s))" if len(portarias) > 5 else ""
        citacoes.append(
            LegalCitation(
                norma="Portarias SPA/MAPA - Tábua de Risco ZARC",
                dispositivo=f"{lista}{sufixo}",
                url_oficial=_URL_ZARC_DADOS,
                resumo="Portarias oficiais do MAPA vinculadas às janelas retornadas.",
            )
        )
    else:
        citacoes.append(
            LegalCitation(
                norma="Lei nº 10.823/2003",
                dispositivo="Art. 1º e seguintes",
                url_oficial=_URL_LEI_10823,
                resumo="Diretrizes legais da subvenção econômica ao prêmio do Seguro Rural.",
            )
        )


def _build_action_steps(muni: MunicipioAgro) -> tuple[ActionStep, ...]:
    return (
        ActionStep(
            ordem=1,
            canal="Laboratório de Solos / Engenheiro Agrônomo",
            acao=(
                "Realizar análise granulométrica (areia, silte e argila) para "
                "enquadramento exato na classe AD1-AD6 antes do plantio."
            ),
            documentos_sugeridos=[
                "Laudo laboratorial de análise física/granulométrica do solo",
                "Recomendação técnica assinada por engenheiro agrônomo",
            ],
            url_oficial=_URL_MAPA,
        ),
        ActionStep(
            ordem=2,
            canal="MAPA / Dados Abertos ZARC",
            acao=(
                "Conferir a íntegra da Portaria SPA/MAPA vigente para a cultura, "
                "ciclo, cultivar e sistema de manejo."
            ),
            documentos_sugeridos=[
                "Portaria SPA/MAPA citada na janela consultada",
                "Comprovante de nota fiscal de semente/cultivar e data de plantio",
            ],
            url_oficial=_URL_ZARC_DADOS,
        ),
        ActionStep(
            ordem=3,
            canal="Atlas de Risco BR (Inspeção Pública)",
            acao=(
                f"Inspecionar alertas, histórico de desastres e infraestrutura crítica "
                f"de {muni.name}/{muni.uf} no portal público."
            ),
            url_oficial=gerar_deeplink_atlas_risco(muni.code_muni),
        ),
    )


def consultar_zarc(
    payload: ZarcInput,
    *,
    cache_dir: Path | None = None,
    local_dir: Path | None = None,
    offline: bool = True,
    fetcher: Callable[[str], bytes] | None = None,
    atlas_live_path: Path | None = None,
    http_opener: HttpOpener | None = None,
) -> ZarcResult:
    """Executa consulta ZARC offline com histórico climático e enriquecimento opcional.

    Args:
        payload: Entrada validada Zero-PII (``ZarcInput``).
        cache_dir: Diretório opcional de cache dos shards ``zarc-<UF>.json.gz``.
        local_dir: Diretório local opcional contendo ``zarc-<UF>.json.gz``.
        offline: Padrão ``True`` (100% offline-first). Quando ``False``, permite
            ao ``catalog/zarc.py`` baixar o shard ausente via ``fetcher``.
        fetcher: Fetcher opcional injetado no loader de shards ZARC.
        atlas_live_path: Caminho local opcional para ``live_national.json``.
        http_opener: Opener HTTP opcional para testes mockados do Open-Meteo.

    Raises:
        KeyError: Se ``payload.code_muni`` não existir na base IBGE de 5.573 municípios.
    """
    muni = get_municipio(payload.code_muni)
    params = load_params(payload.data_referencia)

    alertas: list[str] = []
    citacoes: list[LegalCitation] = []

    _append_mf_source_alerts_and_citations(muni, alertas, citacoes)
    historico = _build_historico_climatico(muni, alertas)

    exige_zarc = params.proagro.exige_zarc
    nota_proagro_psr = (
        f"ATENÇÃO PROAGRO/PSR ({params.proagro.resolucao} e Decreto nº 5.121/2004): "
        "o plantio fora da janela recomendada pelo ZARC ou em classe de solo/ciclo "
        "divergente acarreta perda da cobertura do PROAGRO e da subvenção/cobertura "
        "do PSR (Seguro Rural)."
        if exige_zarc
        else (
            f"Consulte as exigências vigentes de {params.proagro.resolucao} e do PSR "
            "para confirmação de cobertura."
        )
    )

    janelas: tuple[ZarcJanela, ...] = ()
    culturas_disp: tuple[str, ...] = ()
    status: StatusConsultaZarc

    try:
        rows = query_zarc(
            muni.code_muni,
            payload.cultura,
            solo=payload.solo,
            manejo=payload.manejo,
            safra=payload.safra,
            ciclo=payload.ciclo,
            nivel_manejo=payload.nivel_manejo,
            cache_dir=cache_dir,
            local_dir=local_dir,
            offline=offline,
            fetcher=fetcher,
        )
    except FileNotFoundError:
        status = "shard_indisponivel"
        alertas.append(
            f"Shard estadual ZARC zarc-{muni.uf}.json.gz não encontrado localmente. "
            "Histórico S2iD/DOU, projeções AdaptaBrasil e guia AD1-AD6 foram "
            "retornados em modo offline."
        )
    else:
        try:
            culturas_disp = tuple(
                listar_culturas_municipio(
                    muni.code_muni,
                    cache_dir=cache_dir,
                    local_dir=local_dir,
                    offline=offline,
                    fetcher=fetcher,
                )
            )
        except FileNotFoundError:
            culturas_disp = ()

        if rows:
            janelas = tuple(_row_to_janela(r) for r in rows)
            status = "fallback_safra_anterior" if all(j.safra_fallback for j in janelas) else "ok"
        else:
            status = "sem_registros"
            filtro_desc = payload.cultura or "(todas as culturas)"
            alertas.append(
                f"Nenhum registro ZARC encontrado para {muni.name}/{muni.uf} com cultura "
                f"'{filtro_desc}' e filtros aplicados. Sem janela ZARC válida para a "
                "cultura/município (quando exigida pelas normas aplicáveis), o plantio "
                "pode perder a cobertura do PROAGRO/PSR."
            )

    portarias = tuple(sorted({j.portaria for j in janelas}))
    safras = tuple(sorted({j.safra for j in janelas}))
    contem_fallback = any(j.safra_fallback for j in janelas)

    if contem_fallback:
        alertas.append(
            f"ATENÇÃO: parte ou totalidade das janelas retornadas usa fallback da safra "
            f"{_SAFRA_FALLBACK} por ausência de portaria 2026/2027 para o par "
            "município/cultura. Confirme eventual portaria recente no MAPA antes do plantio."
        )

    alertas.append(
        "Solo AD1-AD6: o guia embutido é educativo e não substitui análise "
        "granulométrica laboratorial assinada por engenheiro agrônomo."
    )

    clima_online = _fetch_open_meteo_clima(
        muni,
        enabled=payload.incluir_clima_online,
        http_opener=http_opener,
    )
    if clima_online.status in {"indisponivel_offline", "erro"}:
        alertas.append(clima_online.mensagem)

    atlas_live = _read_atlas_live_snapshot(
        muni,
        enabled=payload.incluir_atlas_live,
        atlas_live_path=atlas_live_path,
    )
    if atlas_live.status == "ok" and atlas_live.alertas:
        alertas.append(
            f"Alertas ativos no snapshot local atlas-risco-br: {len(atlas_live.alertas)} "
            f"registro(s) para {muni.name}/{muni.uf}."
        )
    elif atlas_live.status in {"indisponivel_offline", "erro", "nao_configurado"}:
        alertas.append(atlas_live.mensagem)

    _build_citations(params.proagro.resolucao, portarias, citacoes)
    proximos_passos = _build_action_steps(muni)

    return ZarcResult(
        status=status,
        code_muni=muni.code_muni,
        municipio_nome=muni.name,
        uf=muni.uf,
        bioma=muni.bioma,
        centroide_ibge_lat=_decimal_from_coord(muni.centroid_lat),
        centroide_ibge_lon=_decimal_from_coord(muni.centroid_lon),
        mf_source=muni.mf_source,
        cultura_filtro=payload.cultura,
        solo_filtro=payload.solo,
        ciclo_filtro=payload.ciclo,
        manejo_filtro=payload.manejo,
        safra_filtro=payload.safra,
        nivel_manejo_filtro=payload.nivel_manejo,
        total_janelas=len(janelas),
        janelas=janelas,
        portarias_encontradas=portarias,
        safras_encontradas=safras,
        contem_safra_fallback=contem_fallback,
        culturas_disponiveis_municipio=culturas_disp,
        guia_solos_ad=GUIA_SOLOS_AD,
        aviso_analise_solo=AVISO_ANALISE_SOLO,
        exige_zarc_proagro=exige_zarc,
        nota_proagro_psr=nota_proagro_psr,
        historico_climatico=historico,
        clima_online=clima_online,
        atlas_live=atlas_live,
        alertas=tuple(alertas),
        proximos_passos=proximos_passos,
        citacoes=tuple(citacoes),
        versao_parametros=params.meta.version,
        aviso_legal=AVISO_LEGAL_CAMPO,
    )


__all__ = [
    "ATLAS_LIVE_ENV_VAR",
    "ATLAS_RISCO_PORTAL_BASE",
    "AVISO_ANALISE_SOLO",
    "CALENDARIO_DECENDIOS",
    "GUIA_SOLOS_AD",
    "OPEN_METEO_ENDPOINT",
    "OPEN_METEO_HOST",
    "OPEN_METEO_TIMEOUT_SECONDS",
    "consultar_zarc",
    "descrever_decendio",
    "gerar_deeplink_atlas_risco",
    "listar_culturas_municipio",
    "obter_guia_solos_ad",
    "resumo_manifesto_zarc",
]
