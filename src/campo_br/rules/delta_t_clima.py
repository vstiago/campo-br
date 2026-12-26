"""Motor determinístico da Janela Meteorológica de Pulverização 72h (Delta-T / Stull 2011).

Política de precisão numérica:
- ``math`` IEEE-754 é usado EXCLUSIVAMENTE para as funções transcendentais (``atan``,
  ``sqrt``, ``pow``) da aproximação psicrométrica empírica de Stull (2011),
  *J. Appl. Meteor. Climatol.*, 50(11), 2267-2269.
- A conversão da aproximação para 2 casas decimais (``ROUND_HALF_UP``), todas as
  comparações de faixa (Delta-T, vento, chuva) e a validação de limites usam
  exclusivamente ``Decimal`` exato com parâmetros lidos dos arquivos TOML.

Política de privacidade e segurança de rede:
- O cálculo manual e ``classificar_serie_delta_t`` são 100% offline.
- ``consultar_previsao_delta_t_online`` é opcional (usado apenas sob flag ``--online``
  no CLI), consulta EXCLUSIVAMENTE ``https://api.open-meteo.com/v1/forecast`` com
  ``wind_speed_unit=kmh`` e o centróide público municipal do IBGE (via
  ``municipios-agro.json.gz``), bloqueia redirecionamentos 3xx (``_NoRedirectHandler``),
  respeita ``CAMPO_BR_OFFLINE`` e nunca aceita coordenadas privadas do usuário.
"""

from __future__ import annotations

import json
import math
import os
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from contextlib import AbstractContextManager
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Protocol, cast

from campo_br.catalog._fs import _NoRedirectHandler as _NoRedirectHandler
from campo_br.catalog._fs import build_no_redirect_opener
from campo_br.catalog.municipios import get_municipio
from campo_br.core.citations import LegalCitation
from campo_br.core.money import ZERO
from campo_br.models.delta_t_clima import (
    AVISO_LEGAL_DELTA_T_CLIMA,
    ClassificacaoPulverizacao,
    DeltaTClimaInput,
    DeltaTClimaResult,
    DeltaTHoraInput,
    DeltaTHoraResult,
    DeltaTOnlineResponse,
    DeltaTSerieInput,
    DeltaTSerieResult,
    JanelaIdealResumo,
)
from campo_br.models.municipio import MunicipioAgro
from campo_br.params import DeltaTClimaParams, load_params

OPEN_METEO_HOST = "api.open-meteo.com"
OPEN_METEO_PATH = "/v1/forecast"
OPEN_METEO_ENDPOINT = f"https://{OPEN_METEO_HOST}{OPEN_METEO_PATH}"
OPEN_METEO_TIMEOUT_SECONDS = 8.0
_MAX_OPEN_METEO_BYTES = 262_144
_USER_AGENT = "campo-br/delta-t-clima (+https://github.com/vstiago/campo-br)"
_ALLOWED_OPEN_METEO_PARAMS = frozenset(
    {
        "latitude",
        "longitude",
        "hourly",
        "wind_speed_unit",
        "forecast_days",
        "timezone",
    }
)
_Q2 = Decimal("0.01")
_ROTULOS: dict[ClassificacaoPulverizacao, str] = {
    "ideal": "Ideal",
    "atencao": "Atenção",
    "evitar": "Evitar",
}


class _SupportsRead(Protocol):
    def read(self, size: int = -1) -> bytes: ...


HttpOpener = Callable[[urllib.request.Request, float], AbstractContextManager[_SupportsRead]]


def _round_half_up_2(value: Decimal) -> Decimal:
    quantized = value.quantize(_Q2, rounding=ROUND_HALF_UP)
    return quantized.copy_abs() if quantized == 0 else quantized


def _fmt_ptbr(value: Decimal) -> str:
    return format(value, "f").replace(".", ",")


def _fmt_coord_ascii(value: float) -> str:
    return format(Decimal(str(value)), "f")


def _is_env_offline() -> bool:
    env_val = os.environ.get("CAMPO_BR_OFFLINE", "").strip().lower()
    return env_val in {"1", "true", "yes"}


def _default_http_opener(
    req: urllib.request.Request,
    timeout: float,
) -> AbstractContextManager[_SupportsRead]:
    opener = build_no_redirect_opener()
    return cast(AbstractContextManager[_SupportsRead], opener.open(req, timeout=timeout))


def _stull_wet_bulb_raw_decimal(
    temperatura_c: Decimal,
    umidade_relativa_pct: Decimal,
    dp: DeltaTClimaParams,
) -> Decimal:
    """Calcula temperatura de bulbo úmido (Tw, °C) pela fórmula de Stull (2011).

    ``math`` IEEE-754 é restrito às funções transcendentais (``atan``, ``sqrt``, ``pow``).
    A saída é fixada em 10 casas decimais para conversão determinística em ``Decimal``
    (alinhada com ``toFixed(10)`` no motor JavaScript).
    """
    t = float(str(temperatura_c))
    rh = float(str(umidade_relativa_pct))
    c1 = float(str(dp.stull_c1))
    c2 = float(str(dp.stull_c2))
    c3 = float(str(dp.stull_c3))
    c4 = float(str(dp.stull_c4))
    c5 = float(str(dp.stull_c5))
    c6 = float(str(dp.stull_c6))
    rh_exp = float(str(dp.stull_rh_exp))

    tw = (
        t * math.atan(c1 * math.sqrt(rh + c2))
        + math.atan(t + rh)
        - math.atan(rh - c3)
        + c4 * math.pow(rh, rh_exp) * math.atan(c5 * rh)
        - c6
    )
    if not math.isfinite(tw):
        raise ValueError("Resultado psicrométrico não finito na aproximação de Stull (2011).")
    return Decimal(f"{tw:.10f}")


def _build_citations(dp: DeltaTClimaParams) -> list[LegalCitation]:
    return [
        LegalCitation(
            norma="Lei nº 14.785/2023",
            dispositivo="Receita Agronômica obrigatória para aplicação de defensivos agrícolas",
            url_oficial=dp.url_lei_14785,
            resumo=(
                "Este módulo tem caráter estritamente educativo e NÃO recomenda defensivos, "
                "bicos específicos, pressões ou doses."
            ),
            provisional=False,
        ),
        LegalCitation(
            norma="Referenciais Técnicos Embrapa / FAO (Tecnologia de Aplicação)",
            dispositivo="Faixas operacionais educativas de Delta-T, vento e precipitação",
            url_oficial=dp.url_embrapa,
            resumo=dp.nota_limiares,
            provisional=dp.provisional,
        ),
        LegalCitation(
            norma="Open-Meteo Weather Forecast API (previsão opcional no centróide IBGE)",
            dispositivo=(
                "Séries horárias temperature_2m, relative_humidity_2m, "
                "wind_speed_10m e precipitation"
            ),
            url_oficial=dp.url_open_meteo,
            resumo=(
                "Usada apenas sob ação explícita do usuário (--online ou botão no app), "
                "com unidade de vento explícita em km/h (wind_speed_unit=kmh) e sem envio de "
                "coordenadas privadas da propriedade."
            ),
            provisional=False,
        ),
    ]


def _resolve_municipio_meta(code_muni: int | None) -> tuple[int | None, str | None, str | None]:
    if code_muni is None:
        return None, None, None
    muni = get_municipio(code_muni)
    return muni.code_muni, muni.name, muni.uf


def _classificar_ponto(
    temperatura_c: Decimal,
    umidade_relativa_pct: Decimal,
    vento_kmh: Decimal,
    precipitacao_mm_h: Decimal,
    dp: DeltaTClimaParams,
) -> tuple[
    Decimal,
    Decimal,
    Decimal,
    Decimal,
    Decimal,
    Decimal,
    ClassificacaoPulverizacao,
    str,
    bool,
    bool,
    list[str],
]:
    t_q = _round_half_up_2(temperatura_c)
    rh_q = _round_half_up_2(umidade_relativa_pct)
    vento_q = _round_half_up_2(vento_kmh)
    chuva_q = _round_half_up_2(precipitacao_mm_h)

    tw_raw = _stull_wet_bulb_raw_decimal(t_q, rh_q, dp)
    tw_q = _round_half_up_2(tw_raw)
    dt_raw_q = _round_half_up_2(t_q - tw_raw)
    satura_clamped = dt_raw_q < ZERO
    dt_q = Decimal("0.00") if satura_clamped else dt_raw_q

    fora_faixa_stull = (
        t_q < dp.stull_temp_min_c
        or t_q > dp.stull_temp_max_c
        or rh_q < dp.stull_rh_min_pct
        or rh_q > dp.stull_rh_max_pct
    )

    motivos_evitar: list[str] = []
    motivos_atencao: list[str] = []

    if dt_q < dp.delta_t_ideal_min_c:
        motivos_evitar.append(
            f"Delta-T abaixo de {_fmt_ptbr(dp.delta_t_ideal_min_c)} °C "
            "(risco de inversão térmica ou escorrimento)"
        )
    elif dt_q > dp.delta_t_atencao_max_c:
        motivos_evitar.append(
            f"Delta-T acima de {_fmt_ptbr(dp.delta_t_atencao_max_c)} °C "
            "(risco de evaporação acelerada)"
        )
    elif dt_q > dp.delta_t_ideal_max_c:
        motivos_atencao.append(
            f"Delta-T entre {_fmt_ptbr(dp.delta_t_ideal_max_c)} e "
            f"{_fmt_ptbr(dp.delta_t_atencao_max_c)} °C (atenção à evaporação das gotas)"
        )

    if chuva_q >= dp.chuva_limiar_evitar_mm_h:
        motivos_evitar.append(f"Chuva prevista (>= {_fmt_ptbr(dp.chuva_limiar_evitar_mm_h)} mm/h)")

    if vento_q > dp.vento_atencao_max_kmh:
        motivos_evitar.append(
            f"Vento acima de {_fmt_ptbr(dp.vento_atencao_max_kmh)} km/h (risco de deriva)"
        )
    elif vento_q < dp.vento_ideal_min_kmh:
        motivos_atencao.append(
            f"Vento abaixo de {_fmt_ptbr(dp.vento_ideal_min_kmh)} km/h "
            "(risco de inversão térmica / ar parado)"
        )
    elif vento_q > dp.vento_ideal_max_kmh:
        motivos_atencao.append(
            f"Vento entre {_fmt_ptbr(dp.vento_ideal_max_kmh)} e "
            f"{_fmt_ptbr(dp.vento_atencao_max_kmh)} km/h (atenção à deriva)"
        )

    if motivos_evitar:
        classificacao: ClassificacaoPulverizacao = "evitar"
        motivos = [*motivos_evitar, *motivos_atencao]
    elif motivos_atencao:
        classificacao = "atencao"
        motivos = list(motivos_atencao)
    else:
        classificacao = "ideal"
        motivos = ["Condições dentro das faixas de referência educativas (Embrapa / FAO)"]

    return (
        t_q,
        rh_q,
        vento_q,
        chuva_q,
        tw_q,
        dt_q,
        classificacao,
        _ROTULOS[classificacao],
        fora_faixa_stull,
        satura_clamped,
        motivos,
    )


def calcular_delta_t_clima(
    entrada: DeltaTClimaInput,
    *,
    data_referencia: str | None = None,
) -> DeltaTClimaResult:
    """Calcula Delta-T (Stull 2011) e classifica uma leitura meteorológica manual/offline."""
    params = load_params(entrada.competencia or data_referencia)
    dp = params.delta_t_clima
    code_muni, muni_nome, muni_uf = _resolve_municipio_meta(entrada.code_muni)

    (
        t_q,
        rh_q,
        vento_q,
        chuva_q,
        tw_q,
        dt_q,
        classificacao,
        rotulo,
        fora_faixa_stull,
        satura_clamped,
        motivos,
    ) = _classificar_ponto(
        entrada.temperatura_c,
        entrada.umidade_relativa_pct,
        entrada.vento_kmh,
        entrada.precipitacao_mm_h,
        dp,
    )

    alertas: list[str] = []
    if fora_faixa_stull:
        alertas.append(dp.nota_validade_stull)
    if satura_clamped:
        alertas.append(
            "Próximo à saturação (umidade muito alta), a aproximação de Stull (2011) gerou "
            "Tw ligeiramente acima de T; Delta-T foi limitado a 0,00 °C."
        )

    return DeltaTClimaResult(
        versao_parametros=params.meta.version,
        provisional=dp.provisional,
        temperatura_c=t_q,
        umidade_relativa_pct=rh_q,
        vento_kmh=vento_q,
        precipitacao_mm_h=chuva_q,
        temperatura_bulbo_umido_c=tw_q,
        delta_t_c=dt_q,
        classificacao=classificacao,
        rotulo_classificacao=rotulo,
        fora_faixa_stull=fora_faixa_stull,
        motivos=motivos,
        alertas=alertas,
        code_muni=code_muni,
        municipio_nome=muni_nome,
        municipio_uf=muni_uf,
        referencia_stull=dp.referencia_stull,
        nota_limiares=dp.nota_limiares,
        citacoes=_build_citations(dp),
        aviso_legal=AVISO_LEGAL_DELTA_T_CLIMA,
    )


def classificar_serie_delta_t(
    pontos: Sequence[DeltaTHoraInput] | DeltaTSerieInput,
    *,
    code_muni: int | None = None,
    fonte: str = "Entrada manual/offline",
    params_version: str | None = None,
) -> DeltaTSerieResult:
    """Classifica uma série horária (até 168h) e identifica a maior janela consecutiva Ideal."""
    if isinstance(pontos, DeltaTSerieInput):
        lista_pontos = list(pontos.pontos)
        muni_ref = pontos.code_muni if code_muni is None else code_muni
        fonte_label = pontos.fonte
        comp = pontos.competencia or params_version
    else:
        serie_validada = DeltaTSerieInput(
            pontos=list(pontos),
            code_muni=code_muni,
            fonte=fonte,
            competencia=None,
        )
        lista_pontos = list(serie_validada.pontos)
        muni_ref = serie_validada.code_muni
        fonte_label = serie_validada.fonte
        comp = params_version

    params = load_params(comp)
    dp = params.delta_t_clima
    resolved_code, muni_nome, muni_uf = _resolve_municipio_meta(muni_ref)

    horas_out: list[DeltaTHoraResult] = []
    horas_ideais = 0
    horas_atencao = 0
    horas_evitar = 0
    houve_fora_stull = False
    houve_satura = False

    best_start = -1
    best_len = 0
    cur_start = -1
    cur_len = 0

    for idx, pt in enumerate(lista_pontos):
        (
            t_q,
            rh_q,
            vento_q,
            chuva_q,
            tw_q,
            dt_q,
            classificacao,
            rotulo,
            fora_faixa_stull,
            satura_clamped,
            motivos,
        ) = _classificar_ponto(
            pt.temperature_2m,
            pt.relative_humidity_2m,
            pt.wind_speed_10m,
            pt.precipitation,
            dp,
        )
        if fora_faixa_stull:
            houve_fora_stull = True
        if satura_clamped:
            houve_satura = True

        if classificacao == "ideal":
            horas_ideais += 1
            if cur_len == 0:
                cur_start = idx
            cur_len += 1
            if cur_len > best_len:
                best_start = cur_start
                best_len = cur_len
        else:
            if classificacao == "atencao":
                horas_atencao += 1
            else:
                horas_evitar += 1
            cur_start = -1
            cur_len = 0

        horas_out.append(
            DeltaTHoraResult(
                time=pt.time,
                temperatura_c=t_q,
                umidade_relativa_pct=rh_q,
                vento_kmh=vento_q,
                precipitacao_mm_h=chuva_q,
                temperatura_bulbo_umido_c=tw_q,
                delta_t_c=dt_q,
                classificacao=classificacao,
                rotulo_classificacao=rotulo,
                fora_faixa_stull=fora_faixa_stull,
                motivos=motivos,
            )
        )

    melhor_janela: JanelaIdealResumo | None = None
    if best_len > 0 and best_start >= 0:
        janela = JanelaIdealResumo(
            inicio_time=horas_out[best_start].time,
            fim_time=horas_out[best_start + best_len - 1].time,
            duracao_horas=best_len,
        )
        melhor_janela = janela
        melhor_janela_resumo = (
            f"{janela.inicio_time} até {janela.fim_time} "
            f"({janela.duracao_horas} h consecutiva(s) em Ideal)"
        )
    else:
        melhor_janela_resumo = "Nenhuma hora em classificação Ideal no horizonte analisado."

    alertas: list[str] = []
    if houve_fora_stull:
        alertas.append(dp.nota_validade_stull)
    if houve_satura:
        alertas.append(
            "Em uma ou mais horas próximas à saturação, Delta-T foi limitado a 0,00 °C "
            "devido à aproximação de Stull (2011)."
        )

    return DeltaTSerieResult(
        versao_parametros=params.meta.version,
        provisional=dp.provisional,
        total_horas=len(horas_out),
        horas_ideais=horas_ideais,
        horas_atencao=horas_atencao,
        horas_evitar=horas_evitar,
        melhor_janela=melhor_janela,
        melhor_janela_resumo=melhor_janela_resumo,
        horas=horas_out,
        code_muni=resolved_code,
        municipio_nome=muni_nome,
        municipio_uf=muni_uf,
        fonte=fonte_label,
        referencia_stull=dp.referencia_stull,
        nota_limiares=dp.nota_limiares,
        alertas=alertas,
        citacoes=_build_citations(dp),
        aviso_legal=AVISO_LEGAL_DELTA_T_CLIMA,
    )


def _build_open_meteo_delta_t_url(muni: MunicipioAgro) -> str:
    params = {
        "latitude": _fmt_coord_ascii(muni.centroid_lat),
        "longitude": _fmt_coord_ascii(muni.centroid_lon),
        "hourly": "temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation",
        "wind_speed_unit": "kmh",
        "forecast_days": "3",
        "timezone": "America/Sao_Paulo",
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


def _parse_open_meteo_decimal(raw: object, *, field_name: str) -> Decimal:
    if raw is None or isinstance(raw, bool):
        raise ValueError(f"Valor nulo/booleano inesperado em '{field_name}'.")
    val = raw if isinstance(raw, Decimal) else Decimal(str(raw))
    if not val.is_finite():
        raise ValueError(f"Valor não finito inesperado em '{field_name}'.")
    return val


def consultar_previsao_delta_t_online(
    code_muni: int | str,
    *,
    competencia: str | None = None,
    http_opener: HttpOpener | None = None,
) -> DeltaTOnlineResponse:
    """Consulta previsão horária 72h no Open-Meteo usando apenas o centróide público IBGE."""
    muni = get_municipio(code_muni)
    fonte = f"Open-Meteo ({OPEN_METEO_HOST}) — centróide municipal IBGE"
    if _is_env_offline():
        return DeltaTOnlineResponse(
            status="indisponivel_offline",
            fonte=fonte,
            code_muni=muni.code_muni,
            municipio_nome=muni.name,
            municipio_uf=muni.uf,
            mensagem=(
                "Consulta Open-Meteo ignorada porque o modo offline (CAMPO_BR_OFFLINE) está ativo. "
                "Use os parâmetros manuais de temperatura, umidade, vento e chuva."
            ),
            aviso_legal=AVISO_LEGAL_DELTA_T_CLIMA,
        )

    url = _build_open_meteo_delta_t_url(muni)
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
                "(bloqueado por segurança); use o modo manual offline."
            )
        else:
            msg = f"Open-Meteo respondeu com erro HTTP {exc.code}; use o modo manual offline."
        return DeltaTOnlineResponse(
            status="erro",
            fonte=fonte,
            code_muni=muni.code_muni,
            municipio_nome=muni.name,
            municipio_uf=muni.uf,
            mensagem=msg,
            aviso_legal=AVISO_LEGAL_DELTA_T_CLIMA,
        )
    except (urllib.error.URLError, TimeoutError, OSError):
        return DeltaTOnlineResponse(
            status="indisponivel_offline",
            fonte=fonte,
            code_muni=muni.code_muni,
            municipio_nome=muni.name,
            municipio_uf=muni.uf,
            mensagem=(
                "Open-Meteo indisponível ou tempo limite excedido; "
                "use o modo manual offline de Delta-T."
            ),
            aviso_legal=AVISO_LEGAL_DELTA_T_CLIMA,
        )

    if len(raw_bytes) > _MAX_OPEN_METEO_BYTES:
        return DeltaTOnlineResponse(
            status="erro",
            fonte=fonte,
            code_muni=muni.code_muni,
            municipio_nome=muni.name,
            municipio_uf=muni.uf,
            mensagem=(
                "Resposta do Open-Meteo excedeu o limite máximo de tamanho; "
                "use o modo manual offline."
            ),
            aviso_legal=AVISO_LEGAL_DELTA_T_CLIMA,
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
        times = hourly.get("time")
        temps = hourly.get("temperature_2m")
        rhs = hourly.get("relative_humidity_2m")
        winds = hourly.get("wind_speed_10m")
        precips = hourly.get("precipitation")
        if (
            not isinstance(times, list)
            or not isinstance(temps, list)
            or not isinstance(rhs, list)
            or not isinstance(winds, list)
            or not isinstance(precips, list)
        ):
            raise ValueError("Séries horárias obrigatórias ausentes.")

        params = load_params(competencia)
        horizonte = params.delta_t_clima.horizonte_horas_padrao
        n_total = min(len(times), len(temps), len(rhs), len(winds), len(precips), horizonte)
        if n_total == 0:
            raise ValueError("Série horária vazia.")

        pontos: list[DeltaTHoraInput] = []
        for idx in range(n_total):
            if not isinstance(times[idx], str):
                continue
            t_str = times[idx].strip()
            if not t_str:
                continue
            if any(x is None for x in (temps[idx], rhs[idx], winds[idx], precips[idx])):
                continue
            pontos.append(
                DeltaTHoraInput(
                    time=t_str,
                    temperature_2m=_parse_open_meteo_decimal(
                        temps[idx], field_name="temperature_2m"
                    ),
                    relative_humidity_2m=_parse_open_meteo_decimal(
                        rhs[idx], field_name="relative_humidity_2m"
                    ),
                    wind_speed_10m=_parse_open_meteo_decimal(
                        winds[idx], field_name="wind_speed_10m"
                    ),
                    precipitation=_parse_open_meteo_decimal(
                        precips[idx], field_name="precipitation"
                    ),
                )
            )
        if not pontos:
            raise ValueError("Nenhum ponto horário válido após filtragem.")

        serie = classificar_serie_delta_t(
            pontos,
            code_muni=muni.code_muni,
            fonte=fonte,
            params_version=competencia,
        )
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError, InvalidOperation, TypeError):
        return DeltaTOnlineResponse(
            status="erro",
            fonte=fonte,
            code_muni=muni.code_muni,
            municipio_nome=muni.name,
            municipio_uf=muni.uf,
            mensagem=(
                "Resposta do Open-Meteo em formato inesperado; "
                "use o modo manual offline de Delta-T."
            ),
            aviso_legal=AVISO_LEGAL_DELTA_T_CLIMA,
        )

    return DeltaTOnlineResponse(
        status="ok",
        fonte=fonte,
        code_muni=muni.code_muni,
        municipio_nome=muni.name,
        municipio_uf=muni.uf,
        mensagem=(
            f"Previsão {serie.total_horas}h obtida no centróide IBGE ({muni.name}/{muni.uf}): "
            f"{serie.horas_ideais}h Ideal, {serie.horas_atencao}h Atenção, "
            f"{serie.horas_evitar}h Evitar."
        ),
        serie=serie,
        aviso_legal=AVISO_LEGAL_DELTA_T_CLIMA,
    )


__all__ = [
    "OPEN_METEO_ENDPOINT",
    "OPEN_METEO_HOST",
    "OPEN_METEO_PATH",
    "OPEN_METEO_TIMEOUT_SECONDS",
    "HttpOpener",
    "calcular_delta_t_clima",
    "classificar_serie_delta_t",
    "consultar_previsao_delta_t_online",
]
