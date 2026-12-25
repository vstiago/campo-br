"""Testes abrangentes do motor ZARC 2026/2027, solos AD1-AD6 e risco climático (WBS 3.5)."""

from __future__ import annotations

import ast
import io
import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from contextlib import contextmanager
from decimal import Decimal
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

import campo_br.rules.zarc as zarc_rules
from campo_br.catalog.municipios import get_municipio
from campo_br.core.citations import AVISO_LEGAL_CAMPO
from campo_br.models import ZarcInput, ZarcResult
from campo_br.rules import (
    consultar_zarc,
    descrever_decendio,
    gerar_deeplink_atlas_risco,
    listar_culturas_municipio,
    obter_guia_solos_ad,
    resumo_manifesto_zarc,
)
from campo_br.rules.zarc import (
    ATLAS_LIVE_ENV_VAR,
    AVISO_ANALISE_SOLO,
    CALENDARIO_DECENDIOS,
    OPEN_METEO_HOST,
    OPEN_METEO_PATH,
    OPEN_METEO_TIMEOUT_SECONDS,
    _NoRedirectHandler,
)

ROOT_DIR = Path(__file__).resolve().parents[1]
WEB_ZARC_DIR = ROOT_DIR / "web" / "data" / "zarc"
MODELS_ZARC_FILE = ROOT_DIR / "src" / "campo_br" / "models" / "zarc.py"
RULES_ZARC_FILE = ROOT_DIR / "src" / "campo_br" / "rules" / "zarc.py"

FORBIDDEN_HEAVY_IMPORTS = {
    "duckdb",
    "geopandas",
    "gdal",
    "osgeo",
    "pypdf",
    "openpyxl",
    "httpx",
    "pandas",
    "pyarrow",
}


def _assert_no_floats(obj: Any, path: str = "root") -> None:
    assert not isinstance(obj, float), f"float proibido encontrado em {path}: {obj!r}"
    if isinstance(obj, dict):
        for key, value in obj.items():
            _assert_no_floats(value, f"{path}.{key}")
    elif isinstance(obj, list | tuple):
        for idx, item in enumerate(obj):
            _assert_no_floats(item, f"{path}[{idx}]")


class _FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self, size: int = -1) -> bytes:
        return self._body if size < 0 else self._body[:size]


def test_zarc_modules_have_no_heavy_runtime_imports() -> None:
    for file_path in (MODELS_ZARC_FILE, RULES_ZARC_FILE):
        tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imported.add(alias.name.split(".")[0])
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        assert imported.isdisjoint(FORBIDDEN_HEAVY_IMPORTS), (
            f"Imports pesados proibidos em {file_path.name}: "
            f"{sorted(imported & FORBIDDEN_HEAVY_IMPORTS)}"
        )


def test_guia_solos_ad1_to_ad6_and_calendario_decendios() -> None:
    guia = obter_guia_solos_ad()
    assert len(guia) == 6
    assert [g.codigo_zarc for g in guia] == ["11", "12", "13", "14", "15", "16"]
    assert [g.classe for g in guia] == ["AD1", "AD2", "AD3", "AD4", "AD5", "AD6"]
    assert guia[0].ad_min_mm_cm == Decimal("0.34")
    assert guia[-1].ad_max_mm_cm == Decimal("2.00")
    for prev, curr in pairwise(guia):
        assert prev.ad_max_mm_cm == curr.ad_min_mm_cm
    assert guia[0].faixa_ad_descricao == "0,34 a < 0,46 mm/cm"
    assert guia[-1].faixa_ad_descricao == ">= 1,40 mm/cm (referência até 2,00 mm/cm)"
    assert "não substitui análise granulométrica laboratorial" in AVISO_ANALISE_SOLO.lower()
    assert "engenheiro agrônomo" in AVISO_ANALISE_SOLO.lower()

    assert len(CALENDARIO_DECENDIOS) == 36
    assert descrever_decendio(1) == "Jan/1º (1-10 jan)"
    assert descrever_decendio(6) == "Fev/3º (21-28/29 fev)"
    assert descrever_decendio(27) == "Set/3º (21-30 set)"
    assert descrever_decendio(36) == "Dez/3º (21-31 dez)"
    for bad in (0, 37, -1, True):
        with pytest.raises(ValueError, match="Decêndio inválido"):
            descrever_decendio(bad)
    with pytest.raises(ValueError, match="Decêndio inválido"):
        descrever_decendio(3.5)  # type: ignore[arg-type]


def test_discovery_helpers_manifest_and_culturas() -> None:
    resumo = resumo_manifesto_zarc()
    assert resumo.total_ufs == 27
    assert "MT" in resumo.ufs_disponiveis
    assert "RS" in resumo.ufs_disponiveis
    assert "PE" in resumo.ufs_disponiveis
    assert resumo.total_rows > 0
    assert "2026/2027" in resumo.safra_counts

    culturas_sorriso = listar_culturas_municipio(5107925, local_dir=WEB_ZARC_DIR, offline=True)
    assert "Soja" in culturas_sorriso
    assert culturas_sorriso == sorted(culturas_sorriso)


def test_real_offline_zarc_queries_and_zero_floats() -> None:
    # Sorriso/MT (5107925) - Soja AD4 2026/2027
    res_mt = consultar_zarc(
        ZarcInput(code_muni=5107925, cultura="Soja", solo="AD4", safra="2026/2027"),
        local_dir=WEB_ZARC_DIR,
        offline=True,
    )
    assert isinstance(res_mt, ZarcResult)
    assert res_mt.status == "ok"
    assert res_mt.total_janelas == len(res_mt.janelas) > 0
    assert res_mt.contem_safra_fallback is False
    assert res_mt.exige_zarc_proagro is True
    assert "5.315/2026" in res_mt.nota_proagro_psr
    assert "PROAGRO" in res_mt.nota_proagro_psr
    assert "PSR" in res_mt.nota_proagro_psr
    assert res_mt.aviso_legal == AVISO_LEGAL_CAMPO
    assert res_mt.aviso_analise_solo == AVISO_ANALISE_SOLO
    assert res_mt.portarias_encontradas
    assert len(res_mt.culturas_disponiveis_municipio) > 1
    assert "Soja" in res_mt.culturas_disponiveis_municipio
    assert res_mt.clima_online.status == "desabilitado"
    assert res_mt.atlas_live.status == "desabilitado"
    assert res_mt.historico_climatico.atlas_risco_url == (
        "https://vstiago.github.io/atlas-risco-br/#muni=5107925"
    )

    for j in res_mt.janelas:
        assert j.solo_code == "14"
        assert j.guia_solo_ad is not None and j.guia_solo_ad.classe == "AD4"
        assert len(j.decendios) == 36
        non_zero = set(j.decendios_20_pct) | set(j.decendios_30_pct) | set(j.decendios_40_pct)
        assert len(non_zero) == j.total_decendios_indicados > 0
        assert j.melhor_risco_pct in {20, 30, 40}
        assert j.safra_fallback is False

    # Nenhum float em toda a árvore serializada do resultado.
    _assert_no_floats(res_mt.model_dump())

    # Imutabilidade Pydantic (frozen=True).
    with pytest.raises(ValidationError):
        res_mt.status = "sem_registros"
    with pytest.raises(ValidationError):
        res_mt.janelas[0].ciclo = "99"

    # Filtro por ciclo e manejo usando valor real encontrado em Sorriso/MT.
    primeira = res_mt.janelas[0]
    res_filtrado = consultar_zarc(
        ZarcInput.model_validate(
            {
                "code_muni": "5107925",
                "cultura": "soja",
                "solo": "ad4",
                "ciclo": primeira.ciclo,
                "manejo": primeira.manejo_label,
                "safra": "2026/2027",
            }
        ),
        local_dir=WEB_ZARC_DIR,
        offline=True,
    )
    assert res_filtrado.status == "ok"
    assert all(j.ciclo == primeira.ciclo for j in res_filtrado.janelas)
    assert all(j.manejo_label == primeira.manejo_label for j in res_filtrado.janelas)

    # Porto Alegre/RS (4314902) - Soja AD4 NM2 2026/2027.
    res_rs = consultar_zarc(
        ZarcInput(
            code_muni=4314902,
            cultura="Soja",
            solo="AD4",
            nivel_manejo="NM2",
            safra="2026/2027",
        ),
        local_dir=WEB_ZARC_DIR,
        offline=True,
    )
    assert res_rs.status == "ok"
    assert res_rs.janelas
    assert all(j.nivel_manejo == "2" and j.solo_code == "14" for j in res_rs.janelas)

    # Petrolina/PE (2611101) - S2iD/DOU + AdaptaBrasil 2030/2050 + vírgula pt-BR.
    res_pe = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga"),
        local_dir=WEB_ZARC_DIR,
        offline=True,
    )
    assert res_pe.status == "ok"
    assert res_pe.historico_climatico.s2id_seca_count == 25
    assert res_pe.historico_climatico.s2id_excesso_hidrico_count == 5
    assert res_pe.historico_climatico.s2id_seca_ultimo_ano == 2025
    assert res_pe.historico_climatico.alerta_historico_seca is True
    assert res_pe.historico_climatico.alerta_historico_excesso_hidrico is True
    assert res_pe.historico_climatico.adapta_drought_2030_pess == Decimal("0.83")
    assert res_pe.historico_climatico.adapta_drought_2050_pess == Decimal("0.83")
    assert res_pe.historico_climatico.adapta_drought_class == "Alto"
    assert any("0,83" in a for a in res_pe.alertas)
    assert any("S2iD/DOU" in a and "25" in a for a in res_pe.alertas)


def test_fallback_safra_2025_2026_and_no_records_and_missing_shard(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Girassol no município 2102077/MA possui fallback 2025/2026 real nos dados oficiais.
    res_fb = consultar_zarc(
        ZarcInput(code_muni=2102077, cultura="Girassol"),
        local_dir=WEB_ZARC_DIR,
        offline=True,
    )
    assert res_fb.status == "fallback_safra_anterior"
    assert res_fb.contem_safra_fallback is True
    assert res_fb.safras_encontradas == ("2025/2026",)
    assert all(j.safra_fallback is True for j in res_fb.janelas)
    assert any("2025/2026" in a and "fallback" in a.lower() for a in res_fb.alertas)

    # Cultura inexistente para o município -> status='sem_registros' + descoberta.
    res_empty = consultar_zarc(
        ZarcInput(code_muni=5107925, cultura="CulturaInexistenteXYZ"),
        local_dir=WEB_ZARC_DIR,
        offline=True,
    )
    assert res_empty.status == "sem_registros"
    assert res_empty.total_janelas == 0
    assert res_empty.janelas == ()
    assert "Soja" in res_empty.culturas_disponiveis_municipio
    assert any(
        "PROAGRO/PSR" in a and "quando exigida pelas normas aplicáveis" in a
        for a in res_empty.alertas
    )

    # Shard ausente em modo offline -> degradação graciosa preservando S2iD/AdaptaBrasil.
    monkeypatch.delenv("CAMPO_BR_ZARC_DIR", raising=False)
    res_missing = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga"),
        cache_dir=tmp_path / "empty_cache",
        local_dir=None,
        offline=True,
    )
    assert res_missing.status == "shard_indisponivel"
    assert res_missing.total_janelas == 0
    assert res_missing.historico_climatico.s2id_seca_count == 25
    assert len(res_missing.guia_solos_ad) == 6
    assert any("zarc-PE.json.gz" in a for a in res_missing.alertas)


@pytest.mark.parametrize(
    ("code_muni", "expected_source", "expected_fragment", "expect_adct"),
    [
        (4300001, "area_operacional_ibge_fallback", "corpo hídrico", False),
        (4300002, "area_operacional_ibge_fallback", "corpo hídrico", False),
        (2605459, "distrito_estadual_ref_fallback", "Distrito Estadual", True),
        (5101837, "incra_parent_municipality_fallback", "Sorriso/MT e Nova Ubiratã/MT", False),
    ],
)
def test_mf_source_fallback_alerts_and_unknown_ibge(
    code_muni: int,
    expected_source: str,
    expected_fragment: str,
    expect_adct: bool,
) -> None:
    res = consultar_zarc(
        ZarcInput(code_muni=code_muni),
        local_dir=WEB_ZARC_DIR,
        offline=True,
    )
    assert res.mf_source == expected_source
    assert any(expected_source in a and expected_fragment in a for a in res.alertas)
    has_adct = any("ADCT" in c.norma for c in res.citacoes)
    assert has_adct is expect_adct
    if code_muni in (4300001, 4300002, 5101837):
        assert any("AdaptaBrasil" in a and "não disponíveis" in a for a in res.alertas)

    with pytest.raises(KeyError, match="9999999"):
        consultar_zarc(
            ZarcInput(code_muni=9999999),
            local_dir=WEB_ZARC_DIR,
            offline=True,
        )


def test_open_meteo_disabled_by_default_and_exact_centroid_url_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CAMPO_BR_OFFLINE", raising=False)
    calls: list[tuple[str, float]] = []

    @contextmanager
    def fake_opener(req: urllib.request.Request, timeout: float) -> Iterator[_FakeResponse]:
        calls.append((req.full_url, timeout))
        body = json.dumps(
            {
                "hourly": {
                    "precipitation": [0.0] * 68 + [1.25, 2.5, None, 3.3],
                }
            }
        ).encode("utf-8")
        yield _FakeResponse(body)

    # Desabilitado por padrão -> ZERO chamadas externas!
    res_off = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_clima_online=False),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        http_opener=fake_opener,
    )
    assert calls == []
    assert res_off.clima_online.status == "desabilitado"

    # Habilitado -> URL estrita no centróide público IBGE, sem PII e com timeout de 5s.
    muni = get_municipio(2611101)
    res_on = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_clima_online=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        http_opener=fake_opener,
    )
    assert len(calls) == 1
    url, timeout = calls[0]
    assert timeout == OPEN_METEO_TIMEOUT_SECONDS == 5.0
    parsed = urllib.parse.urlsplit(url)
    assert parsed.scheme == "https"
    assert parsed.netloc == OPEN_METEO_HOST == "api.open-meteo.com"
    assert parsed.path == OPEN_METEO_PATH == "/v1/forecast"
    qs = urllib.parse.parse_qs(parsed.query)
    assert set(qs) == {"latitude", "longitude", "hourly", "past_days", "forecast_days", "timezone"}
    assert qs["latitude"] == [format(Decimal(str(muni.centroid_lat)), "f")]
    assert qs["longitude"] == [format(Decimal(str(muni.centroid_lon)), "f")]
    assert qs["hourly"] == ["precipitation"]
    assert "2611101" not in url  # Nem o código IBGE sai na chamada externa.

    assert res_on.clima_online.status == "ok"
    assert res_on.clima_online.origem_coordenada == "centroide_ibge"
    assert res_on.clima_online.chuva_72h_mm == Decimal("7.05")
    assert res_on.clima_online.horas_analisadas == 71
    assert "7,05 mm" in res_on.clima_online.mensagem
    _assert_no_floats(res_on.clima_online.model_dump())

    # CAMPO_BR_OFFLINE=1 bloqueia chamada mesmo com incluir_clima_online=True.
    calls.clear()
    monkeypatch.setenv("CAMPO_BR_OFFLINE", "1")
    res_env_off = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_clima_online=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        http_opener=fake_opener,
    )
    assert calls == []
    assert res_env_off.clima_online.status == "indisponivel_offline"


def test_open_meteo_graceful_degradation_on_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CAMPO_BR_OFFLINE", raising=False)

    class _RaisingOpener:
        def __init__(self, exc: Exception) -> None:
            self._exc = exc

        def __enter__(self) -> _FakeResponse:
            raise self._exc

        def __exit__(self, *args: object) -> None:
            return None

    res_to = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_clima_online=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        http_opener=lambda _req, _timeout: _RaisingOpener(TimeoutError("timed out")),
    )
    assert res_to.status == "ok"
    assert res_to.clima_online.status == "indisponivel_offline"

    http_503 = urllib.error.HTTPError(
        "https://api.open-meteo.com/v1/forecast",
        503,
        "Service Unavailable",
        hdrs=None,  # type: ignore[arg-type]
        fp=io.BytesIO(b""),
    )
    res_http = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_clima_online=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        http_opener=lambda _req, _timeout: _RaisingOpener(http_503),
    )
    assert res_http.clima_online.status == "erro"
    assert "503" in res_http.clima_online.mensagem

    @contextmanager
    def bad_json_opener(_req: urllib.request.Request, _timeout: float) -> Iterator[_FakeResponse]:
        yield _FakeResponse(b"{bad json")

    res_bad = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_clima_online=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        http_opener=bad_json_opener,
    )
    assert res_bad.clima_online.status == "erro"


def test_atlas_live_national_reader_present_absent_malformed_and_sanitized(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv(ATLAS_LIVE_ENV_VAR, raising=False)

    # Sem env var e sem path explícito -> nao_configurado.
    res_unconf = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_atlas_live=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
    )
    assert res_unconf.atlas_live.status == "nao_configurado"

    # Arquivo ausente -> indisponivel_offline.
    res_absent = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_atlas_live=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        atlas_live_path=tmp_path / "missing.json",
    )
    assert res_absent.atlas_live.status == "indisponivel_offline"

    # Arquivo malformado -> erro.
    bad_file = tmp_path / "bad_live.json"
    bad_file.write_text("{corrupted", encoding="utf-8")
    res_bad = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_atlas_live=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        atlas_live_path=bad_file,
    )
    assert res_bad.atlas_live.status == "erro"

    # Arquivo válido (via env var) com alertas CEMADEN/INMET, chuva e entrada com PII a descartar.
    live_file = tmp_path / "live_national.json"
    live_payload = {
        "generated_at_utc": "2026-12-25T18:00:00+00:00",
        "cemaden_is_stale": False,
        "cemaden_alerts_by_muni": {
            "2611101": [
                {
                    "alert_id": "CEMADEN_101",
                    "agency": "CEMADEN",
                    "event_type": "Enxurrada",
                    "severity": "high",
                    "onset_utc": "2026-12-25T15:00:00Z",
                    "expires_utc": None,
                    "headline": "Enxurrada - Petrolina/PE",
                },
                {
                    "alert_id": "CEMADEN_PII",
                    "agency": "CEMADEN",
                    "event_type": "Teste",
                    "severity": "low",
                    "headline": "Vazamento CPF 123.456.789-01",
                },
            ],
            "9990001": [
                {
                    "alert_id": "CEMADEN_OTHER",
                    "agency": "CEMADEN",
                    "event_type": "Seca",
                    "severity": "low",
                    "headline": "Outro municipio",
                }
            ],
        },
        "inmet_alerts_by_id": {
            "INMET_55": {
                "alert_id": "INMET_55",
                "agency": "INMET",
                "event_type": "Chuvas Intensas",
                "severity": "moderate",
                "onset_utc": "2026-12-25T12:00:00Z",
                "expires_utc": "2026-12-26T12:00:00Z",
                "headline": "Chuvas Intensas - Perigo Potencial",
            }
        },
        "inmet_alert_ids_by_muni": {"2611101": ["INMET_55"]},
        "muni_rain_max_24h": {"2611101": {"max_24h_mm": 42.3, "station_count": 3}},
        "gauges_geojson": {
            "type": "FeatureCollection",
            "features": [
                {
                    "type": "Feature",
                    "geometry": {"type": "Point", "coordinates": [-40.57, -9.02]},
                    "properties": {"acumulado_24h_mm": 42.3},
                }
            ],
        },
    }
    live_file.write_text(json.dumps(live_payload), encoding="utf-8")
    monkeypatch.setenv(ATLAS_LIVE_ENV_VAR, str(live_file))

    res_ok = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_atlas_live=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
    )
    assert res_ok.atlas_live.status == "ok"
    assert res_ok.atlas_live.cemaden_is_stale is False
    assert res_ok.atlas_live.alertas_cemaden_count == 1
    assert res_ok.atlas_live.alertas_inmet_count == 1
    assert res_ok.atlas_live.chuva_max_24h_mm == Decimal("42.30")
    assert res_ok.atlas_live.estacoes_reportando == 3
    ids = {a.alert_id for a in res_ok.atlas_live.alertas}
    assert ids == {"CEMADEN_101", "INMET_55"}
    _assert_no_floats(res_ok.atlas_live.model_dump())

    # Deep-link contém estritamente o código IBGE e rejeita bool/float.
    link = gerar_deeplink_atlas_risco(2611101)
    assert link == "https://vstiago.github.io/atlas-risco-br/#muni=2611101"
    with pytest.raises(ValueError, match="inválido"):
        gerar_deeplink_atlas_risco(True)
    with pytest.raises(ValueError, match="inválido"):
        gerar_deeplink_atlas_risco(2611101.5)  # type: ignore[arg-type]


def test_open_meteo_blocks_redirects_and_hardens_payload(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CAMPO_BR_OFFLINE", raising=False)

    # _NoRedirectHandler deve bloquear qualquer 3xx diretamente.
    handler = _NoRedirectHandler()
    req = urllib.request.Request("https://api.open-meteo.com/v1/forecast")
    for redirect_code in (301, 302, 303, 307, 308):
        with pytest.raises(urllib.error.HTTPError) as exc_info:
            handler.redirect_request(
                req,
                io.BytesIO(b""),
                redirect_code,
                "Redirect",
                {},
                "http://169.254.169.254/latest/meta-data/",
            )
        assert exc_info.value.code == redirect_code
        assert "bloqueado" in exc_info.value.reason.lower()

    # _default_http_opener constrói opener com _NoRedirectHandler e bloqueia 302.
    class _Fake302Opener:
        def open(self, req_obj: urllib.request.Request, timeout: float) -> _FakeResponse:
            handler.redirect_request(
                req_obj,
                io.BytesIO(b""),
                302,
                "Found",
                {},
                "http://evil.example/",
            )
            raise AssertionError("redirect_request deveria ter levantado HTTPError")

    seen_handlers: list[object] = []

    def fake_build_opener(*handlers: object) -> _Fake302Opener:
        seen_handlers.extend(handlers)
        return _Fake302Opener()

    monkeypatch.setattr(urllib.request, "build_opener", fake_build_opener)
    res_redirect = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_clima_online=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
    )
    assert any(isinstance(h, _NoRedirectHandler) for h in seen_handlers)
    assert res_redirect.clima_online.status == "erro"
    assert "redirecionamento" in res_redirect.clima_online.mensagem.lower()

    # Payload excedendo limite de bytes -> status='erro'.
    monkeypatch.setattr(zarc_rules, "_MAX_OPEN_METEO_BYTES", 16)

    @contextmanager
    def huge_opener(_req: urllib.request.Request, _timeout: float) -> Iterator[_FakeResponse]:
        yield _FakeResponse(b"x" * 32)

    res_huge = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_clima_online=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        http_opener=huge_opener,
    )
    assert res_huge.clima_online.status == "erro"
    assert "limite" in res_huge.clima_online.mensagem.lower()

    monkeypatch.setattr(zarc_rules, "_MAX_OPEN_METEO_BYTES", 1024 * 1024)

    # 'hourly' ausente -> status='erro'.
    @contextmanager
    def no_hourly_opener(_req: urllib.request.Request, _timeout: float) -> Iterator[_FakeResponse]:
        yield _FakeResponse(b'{"current": {}}')

    res_no_hourly = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_clima_online=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        http_opener=no_hourly_opener,
    )
    assert res_no_hourly.clima_online.status == "erro"

    # NaN em JSON -> rejeitado por parse_constant -> status='erro'.
    @contextmanager
    def nan_opener(_req: urllib.request.Request, _timeout: float) -> Iterator[_FakeResponse]:
        yield _FakeResponse(b'{"hourly": {"precipitation": [1.0, NaN]}}')

    res_nan = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_clima_online=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        http_opener=nan_opener,
    )
    assert res_nan.clima_online.status == "erro"

    # Valores negativos e booleanos são ignorados sem contaminar a soma.
    @contextmanager
    def mixed_opener(_req: urllib.request.Request, _timeout: float) -> Iterator[_FakeResponse]:
        yield _FakeResponse(b'{"hourly": {"precipitation": [-5.0, true, false, null, 2.5, 1.25]}}')

    res_mixed = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_clima_online=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        http_opener=mixed_opener,
    )
    assert res_mixed.clima_online.status == "ok"
    assert res_mixed.clima_online.chuva_72h_mm == Decimal("3.75")
    assert res_mixed.clima_online.horas_analisadas == 2


def test_atlas_live_hardening_and_alert_id_preservation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # incluir_atlas_live=False não deve ler mesmo com atlas_live_path informado.
    valid_file = tmp_path / "live.json"
    valid_file.write_text("{}", encoding="utf-8")
    res_disabled = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_atlas_live=False),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        atlas_live_path=valid_file,
    )
    assert res_disabled.atlas_live.status == "desabilitado"

    # Travessia '..' bloqueada.
    traversal_path = tmp_path / "sub" / ".." / "live.json"
    res_trav = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_atlas_live=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        atlas_live_path=traversal_path,
    )
    assert res_trav.atlas_live.status == "erro"
    assert "travessia" in res_trav.atlas_live.mensagem.lower()

    # Symlink bloqueado.
    symlink_path = tmp_path / "link.json"
    symlink_path.symlink_to(valid_file)
    res_sym = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_atlas_live=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        atlas_live_path=symlink_path,
    )
    assert res_sym.atlas_live.status == "erro"
    assert "symlink" in res_sym.atlas_live.mensagem.lower()

    # Extensão diferente de .json bloqueada.
    txt_file = tmp_path / "live.txt"
    txt_file.write_text("{}", encoding="utf-8")
    res_ext = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_atlas_live=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        atlas_live_path=txt_file,
    )
    assert res_ext.atlas_live.status == "erro"
    assert ".json" in res_ext.atlas_live.mensagem

    # Raiz JSON '[]' (não objeto) -> status='erro'.
    arr_file = tmp_path / "array.json"
    arr_file.write_text("[]", encoding="utf-8")
    res_arr = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_atlas_live=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        atlas_live_path=arr_file,
    )
    assert res_arr.atlas_live.status == "erro"

    # Arquivo acima do limite -> status='erro'.
    monkeypatch.setattr(zarc_rules, "_MAX_ATLAS_LIVE_BYTES", 32)
    big_file = tmp_path / "big.json"
    big_file.write_text('{"padding": "' + "a" * 64 + '"}', encoding="utf-8")
    res_big = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_atlas_live=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        atlas_live_path=big_file,
    )
    assert res_big.atlas_live.status == "erro"
    assert "limite" in res_big.atlas_live.mensagem.lower()
    monkeypatch.setattr(zarc_rules, "_MAX_ATLAS_LIVE_BYTES", 10 * 1024 * 1024)

    # INMET_20261225001 preservado e PII em generated_at_utc sanitizado (None).
    live_ids_file = tmp_path / "ids.json"
    live_ids_file.write_text(
        json.dumps(
            {
                "generated_at_utc": "2026-12-25 CPF 123.456.789-01",
                "inmet_alerts_by_id": {
                    "INMET_20261225001": {
                        "alert_id": "INMET_20261225001",
                        "agency": "INMET",
                        "event_type": "Tempestade",
                        "severity": "high",
                        "headline": "Tempestade - Alerta Laranja",
                    },
                    "BAD_URL": {
                        "alert_id": "https://evil.example/id",
                        "agency": "INMET",
                        "event_type": "Teste",
                        "severity": "low",
                        "headline": "Nao deve passar",
                    },
                    "BAD_CPF": {
                        "alert_id": "123.456.789-01",
                        "agency": "INMET",
                        "event_type": "Teste",
                        "severity": "low",
                        "headline": "Nao deve passar",
                    },
                },
                "inmet_alert_ids_by_muni": {"2611101": ["INMET_20261225001", "BAD_URL", "BAD_CPF"]},
            }
        ),
        encoding="utf-8",
    )
    res_ids = consultar_zarc(
        ZarcInput(code_muni=2611101, cultura="Manga", incluir_atlas_live=True),
        local_dir=WEB_ZARC_DIR,
        offline=True,
        atlas_live_path=live_ids_file,
    )
    assert res_ids.atlas_live.status == "ok"
    assert res_ids.atlas_live.generated_at_utc is None
    assert [a.alert_id for a in res_ids.atlas_live.alertas] == ["INMET_20261225001"]


def test_legacy_soil_and_empty_cultura_validation() -> None:
    res_leg = consultar_zarc(
        ZarcInput(code_muni=5107925, solo="1"),
        local_dir=WEB_ZARC_DIR,
        offline=True,
    )
    assert res_leg.status in {"ok", "fallback_safra_anterior"}
    assert res_leg.janelas
    assert all(j.solo_system == "legado" and j.guia_solo_ad is None for j in res_leg.janelas)

    for empty_cult in ("", "   "):
        with pytest.raises(ValidationError):
            ZarcInput(code_muni=5107925, cultura=empty_cult)


@pytest.mark.parametrize(
    ("bad_key", "bad_val"),
    [
        ("lat", -12.6681),
        ("lon", -55.7229),
        ("latitude", "-12.6681"),
        ("longitude", "-55.7229"),
        ("coords", "-12.6681,-55.7229"),
        ("coordenadas", [-12.6681, -55.7229]),
        ("car", "MT-5107925-1A2B3C4D5E6F78901234567890ABCDEF"),
        ("cpf", "123.456.789-01"),
        ("cnpj", "12.345.678/0001-95"),
        ("ccir", "1234567890123"),
        ("nirf", "1.234.567-8"),
        ("cib", "1.234.567-8"),
        ("caf", "CAF/MT/2026/0001"),
        ("dap", "SDW123456789012"),
        ("matricula", "12345"),
        ("extra_qualquer", "nao_permitido"),
    ],
)
def test_zarc_input_rejects_pii_and_extra_fields(bad_key: str, bad_val: Any) -> None:
    payload: dict[str, Any] = {"code_muni": 5107925, bad_key: bad_val}
    with pytest.raises(ValidationError):
        ZarcInput.model_validate(payload)


def test_zarc_input_rejects_pii_values_and_non_strict_bools() -> None:
    with pytest.raises(ValidationError, match="Zero-PII"):
        ZarcInput(code_muni=5107925, cultura="Soja 123.456.789-01")
    with pytest.raises(ValidationError, match="Zero-PII"):
        ZarcInput(code_muni=5107925, cultura="Soja -12.6681, -55.7229")

    for bad_bool in (1, 0, "true", "false"):
        with pytest.raises(ValidationError):
            ZarcInput.model_validate({"code_muni": 5107925, "incluir_clima_online": bad_bool})
        with pytest.raises(ValidationError):
            ZarcInput.model_validate({"code_muni": 5107925, "incluir_atlas_live": bad_bool})

    for bad_code in (True, 5107925.0, "510792", "510792A", 123456):
        with pytest.raises(ValidationError):
            ZarcInput.model_validate({"code_muni": bad_code})
