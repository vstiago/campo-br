"""Testes unitários e de segurança para Janela Meteorológica de Pulverização 72h (Delta-T)."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Generator
from contextlib import contextmanager
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from campo_br.catalog.municipios import get_municipio
from campo_br.models.delta_t_clima import (
    DeltaTClimaInput,
    DeltaTHoraInput,
)
from campo_br.rules.delta_t_clima import (
    OPEN_METEO_HOST,
    _build_open_meteo_delta_t_url,
    calcular_delta_t_clima,
    classificar_serie_delta_t,
    consultar_previsao_delta_t_online,
)

IBGE_SORRISO_MT = 5107925


class _FakeResponse:
    def __init__(self, body: bytes) -> None:
        self._body = body

    def read(self, size: int = -1) -> bytes:
        return self._body if size < 0 else self._body[:size]


def _make_opener(
    body: bytes | None = None,
    *,
    exc: Exception | None = None,
    seen_urls: list[str] | None = None,
) -> Any:
    @contextmanager
    def _opener(
        req: urllib.request.Request, timeout: float
    ) -> Generator[_FakeResponse, None, None]:
        assert timeout > 0
        if seen_urls is not None:
            seen_urls.append(req.full_url)
        if exc is not None:
            raise exc
        assert body is not None
        yield _FakeResponse(body)

    return _opener


def test_stull_formula_reference_and_ideal_case() -> None:
    res = calcular_delta_t_clima(
        DeltaTClimaInput(
            temperatura_c=Decimal("25"),
            umidade_relativa_pct=Decimal("60"),
            vento_kmh=Decimal("6"),
            precipitacao_mm_h=Decimal("0"),
            code_muni=IBGE_SORRISO_MT,
        )
    )
    assert res.temperatura_bulbo_umido_c == Decimal("19.50")
    assert res.delta_t_c == Decimal("5.50")
    assert res.classificacao == "ideal"
    assert res.rotulo_classificacao == "Ideal"
    assert res.fora_faixa_stull is False
    assert res.provisional is True
    assert res.code_muni == IBGE_SORRISO_MT
    assert res.municipio_nome == "Sorriso"
    assert res.municipio_uf == "MT"
    assert any("Embrapa" in m for m in res.motivos)
    assert "Lei nº 14.785/2023" in res.aviso_legal
    assert "Stull" in res.referencia_stull


@pytest.mark.parametrize(
    ("temp", "rh", "vento", "chuva", "expected_dt", "expected_cls", "expected_label"),
    [
        # Bordas exatas de Delta-T
        ("15", "82.49", "6", "0", Decimal("1.99"), "evitar", "Evitar"),
        ("15", "82.40", "6", "0", Decimal("2.00"), "ideal", "Ideal"),
        ("15", "29.65", "6", "0", Decimal("8.00"), "ideal", "Ideal"),
        ("15", "29.57", "6", "0", Decimal("8.01"), "atencao", "Atenção"),
        ("15", "15.43", "6", "0", Decimal("10.00"), "atencao", "Atenção"),
        ("15", "15.36", "6", "0", Decimal("10.01"), "evitar", "Evitar"),
        # Bordas exatas de vento
        ("25", "60", "2.99", "0", Decimal("5.50"), "atencao", "Atenção"),
        ("25", "60", "3.00", "0", Decimal("5.50"), "ideal", "Ideal"),
        ("25", "60", "10.00", "0", Decimal("5.50"), "ideal", "Ideal"),
        ("25", "60", "10.01", "0", Decimal("5.50"), "atencao", "Atenção"),
        ("25", "60", "15.00", "0", Decimal("5.50"), "atencao", "Atenção"),
        ("25", "60", "15.01", "0", Decimal("5.50"), "evitar", "Evitar"),
        # Bordas exatas de precipitação
        ("25", "60", "6", "0.09", Decimal("5.50"), "ideal", "Ideal"),
        ("25", "60", "6", "0.10", Decimal("5.50"), "evitar", "Evitar"),
    ],
)
def test_exact_classification_boundaries(
    temp: str,
    rh: str,
    vento: str,
    chuva: str,
    expected_dt: Decimal,
    expected_cls: str,
    expected_label: str,
) -> None:
    res = calcular_delta_t_clima(
        DeltaTClimaInput(
            temperatura_c=Decimal(temp),
            umidade_relativa_pct=Decimal(rh),
            vento_kmh=Decimal(vento),
            precipitacao_mm_h=Decimal(chuva),
        )
    )
    assert res.delta_t_c == expected_dt
    assert res.classificacao == expected_cls
    assert res.rotulo_classificacao == expected_label


def test_stull_validity_range_and_saturation_clamp() -> None:
    # T > 50 C -> fora da faixa ótima de Stull (2011)
    hot = calcular_delta_t_clima(
        DeltaTClimaInput(
            temperatura_c=Decimal("55"),
            umidade_relativa_pct=Decimal("30"),
            vento_kmh=Decimal("6"),
        )
    )
    assert hot.fora_faixa_stull is True
    assert any("Stull (2011)" in a for a in hot.alertas)

    # RH = 100% -> fora da faixa ótima (5-99%) e Stull produz Tw > T -> clamp em 0.00
    sat = calcular_delta_t_clima(
        DeltaTClimaInput(
            temperatura_c=Decimal("25"),
            umidade_relativa_pct=Decimal("100"),
            vento_kmh=Decimal("6"),
        )
    )
    assert sat.fora_faixa_stull is True
    assert sat.delta_t_c == Decimal("0.00")
    assert sat.classificacao == "evitar"
    assert any("0,00" in a for a in sat.alertas)

    # RH < 5% -> fora da faixa ótima de Stull (2011)
    dry = calcular_delta_t_clima(
        DeltaTClimaInput(
            temperatura_c=Decimal("20"),
            umidade_relativa_pct=Decimal("2"),
            vento_kmh=Decimal("6"),
        )
    )
    assert dry.fora_faixa_stull is True
    assert dry.classificacao == "evitar"


def test_input_validation_rejects_floats_bools_and_extras() -> None:
    base = {"temperatura_c": "25", "umidade_relativa_pct": "60", "vento_kmh": "6"}
    with pytest.raises(ValidationError):
        DeltaTClimaInput.model_validate({**base, "temperatura_c": 25.5})
    with pytest.raises(ValidationError):
        DeltaTClimaInput.model_validate({**base, "vento_kmh": True})
    with pytest.raises(ValidationError):
        DeltaTClimaInput.model_validate({**base, "campo_extra": "x"})
    with pytest.raises(ValidationError):
        DeltaTClimaInput.model_validate({**base, "latitude": "-12.54"})
    with pytest.raises(ValidationError):
        DeltaTClimaInput.model_validate({**base, "longitude": "-55.72"})


def test_classificar_serie_delta_t_longest_ideal_window() -> None:
    pontos = [
        DeltaTHoraInput(
            time="2026-12-26T05:00",
            temperature_2m=Decimal("22"),
            relative_humidity_2m=Decimal("65"),
            wind_speed_10m=Decimal("5"),
            precipitation=Decimal("0"),
        ),  # ideal (streak 1)
        DeltaTHoraInput(
            time="2026-12-26T06:00",
            temperature_2m=Decimal("23"),
            relative_humidity_2m=Decimal("60"),
            wind_speed_10m=Decimal("6"),
            precipitation=Decimal("0"),
        ),  # ideal (streak 2)
        DeltaTHoraInput(
            time="2026-12-26T07:00",
            temperature_2m=Decimal("24"),
            relative_humidity_2m=Decimal("55"),
            wind_speed_10m=Decimal("12"),
            precipitation=Decimal("0"),
        ),  # atencao (vento 12)
        DeltaTHoraInput(
            time="2026-12-26T08:00",
            temperature_2m=Decimal("24"),
            relative_humidity_2m=Decimal("60"),
            wind_speed_10m=Decimal("5"),
            precipitation=Decimal("0"),
        ),  # ideal (streak 1)
        DeltaTHoraInput(
            time="2026-12-26T09:00",
            temperature_2m=Decimal("25"),
            relative_humidity_2m=Decimal("58"),
            wind_speed_10m=Decimal("6"),
            precipitation=Decimal("0"),
        ),  # ideal (streak 2)
        DeltaTHoraInput(
            time="2026-12-26T10:00",
            temperature_2m=Decimal("26"),
            relative_humidity_2m=Decimal("55"),
            wind_speed_10m=Decimal("7"),
            precipitation=Decimal("0"),
        ),  # ideal (streak 3 -> best)
        DeltaTHoraInput(
            time="2026-12-26T11:00",
            temperature_2m=Decimal("32"),
            relative_humidity_2m=Decimal("30"),
            wind_speed_10m=Decimal("18"),
            precipitation=Decimal("0.5"),
        ),  # evitar
    ]
    serie = classificar_serie_delta_t(pontos, code_muni=IBGE_SORRISO_MT)
    assert serie.total_horas == 7
    assert serie.horas_ideais == 5
    assert serie.horas_atencao == 1
    assert serie.horas_evitar == 1
    assert serie.melhor_janela is not None
    assert serie.melhor_janela.inicio_time == "2026-12-26T08:00"
    assert serie.melhor_janela.fim_time == "2026-12-26T10:00"
    assert serie.melhor_janela.duracao_horas == 3
    assert "3 h consecutiva(s) em Ideal" in serie.melhor_janela_resumo


def test_open_meteo_url_strict_allowlist_and_kmh_unit() -> None:
    muni = get_municipio(IBGE_SORRISO_MT)
    url = _build_open_meteo_delta_t_url(muni)
    parsed = urllib.parse.urlsplit(url)
    assert parsed.scheme == "https"
    assert parsed.netloc == OPEN_METEO_HOST
    assert parsed.path == "/v1/forecast"
    qs = urllib.parse.parse_qs(parsed.query)
    assert qs["wind_speed_unit"] == ["kmh"]
    assert qs["forecast_days"] == ["3"]
    assert qs["timezone"] == ["America/Sao_Paulo"]
    assert qs["hourly"] == ["temperature_2m,relative_humidity_2m,wind_speed_10m,precipitation"]


def test_consultar_previsao_delta_t_online_mocked_ok_and_errors(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CAMPO_BR_OFFLINE", raising=False)
    sample_payload = {
        "hourly": {
            "time": ["2026-12-26T06:00", "2026-12-26T07:00", "2026-12-26T08:00"],
            "temperature_2m": [22.5, 25.0, 31.0],
            "relative_humidity_2m": [65.0, 60.0, 30.0],
            "wind_speed_10m": [5.5, 7.0, 18.0],
            "precipitation": [0.0, 0.0, 0.5],
        }
    }
    seen_urls: list[str] = []
    ok = consultar_previsao_delta_t_online(
        IBGE_SORRISO_MT,
        http_opener=_make_opener(json.dumps(sample_payload).encode("utf-8"), seen_urls=seen_urls),
    )
    assert ok.status == "ok"
    assert ok.serie is not None
    assert ok.serie.total_horas == 3
    assert ok.serie.horas_ideais == 2
    assert ok.serie.horas_evitar == 1
    assert len(seen_urls) == 1
    assert "wind_speed_unit=kmh" in seen_urls[0]

    # Redirect 302 bloqueado
    redir = consultar_previsao_delta_t_online(
        IBGE_SORRISO_MT,
        http_opener=_make_opener(
            exc=urllib.error.HTTPError(
                "https://api.open-meteo.com/v1/forecast",
                302,
                "Redirect bloqueado",
                None,  # type: ignore[arg-type]
                None,
            )
        ),
    )
    assert redir.status == "erro"
    assert "redirecionamento" in redir.mensagem.lower()

    # HTTP 500
    err_500 = consultar_previsao_delta_t_online(
        IBGE_SORRISO_MT,
        http_opener=_make_opener(
            exc=urllib.error.HTTPError(
                "https://api.open-meteo.com/v1/forecast",
                500,
                "Server Error",
                None,  # type: ignore[arg-type]
                None,
            )
        ),
    )
    assert err_500.status == "erro"
    assert "500" in err_500.mensagem

    # Network offline / timeout
    offline = consultar_previsao_delta_t_online(
        IBGE_SORRISO_MT,
        http_opener=_make_opener(exc=TimeoutError("timeout")),
    )
    assert offline.status == "indisponivel_offline"

    # Payload acima do limite
    oversized = consultar_previsao_delta_t_online(
        IBGE_SORRISO_MT,
        http_opener=_make_opener(b"x" * 300_000),
    )
    assert oversized.status == "erro"
    assert "tamanho" in oversized.mensagem.lower()

    # JSON malformado
    bad_json = consultar_previsao_delta_t_online(
        IBGE_SORRISO_MT,
        http_opener=_make_opener(b"{not-json"),
    )
    assert bad_json.status == "erro"

    # CAMPO_BR_OFFLINE=1
    monkeypatch.setenv("CAMPO_BR_OFFLINE", "1")
    env_off = consultar_previsao_delta_t_online(
        IBGE_SORRISO_MT,
        http_opener=_make_opener(exc=AssertionError("não deveria abrir rede")),
    )
    assert env_off.status == "indisponivel_offline"
    assert "CAMPO_BR_OFFLINE" in env_off.mensagem


def test_open_meteo_ignores_none_and_non_string_timestamps() -> None:
    payload = json.dumps(
        {
            "hourly": {
                "time": [None, 123, "   ", "2026-12-26T10:00"],
                "temperature_2m": [20.0, 21.0, 22.0, 23.0],
                "relative_humidity_2m": [60, 60, 60, 60],
                "wind_speed_10m": [5.0, 5.0, 5.0, 5.0],
                "precipitation": [0.0, 0.0, 0.0, 0.0],
            }
        }
    ).encode("utf-8")
    resp = consultar_previsao_delta_t_online(
        IBGE_SORRISO_MT,
        competencia="2026-12",
        http_opener=_make_opener(payload),
    )
    assert resp.status == "ok"
    assert resp.serie is not None
    assert resp.serie.total_horas == 1
    assert [p.time for p in resp.serie.horas] == ["2026-12-26T10:00"]


def test_js_fetch_cap_cache_order_empty_precip_and_app_scope() -> None:
    import shutil
    import subprocess
    from pathlib import Path

    node = shutil.which("node")
    assert node is not None
    root = Path(__file__).resolve().parent.parent
    script = r"""
import assert from "node:assert/strict";
import fs from "node:fs";
import {
  calcularDeltaTClima,
  fetchOpenMeteoDeltaT72h,
} from "./web/js/delta-t-clima.js";

const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
const muni = {
  code_muni: 5107925,
  name: "Sorriso",
  uf: "MT",
  centroid_lat: -12.6681,
  centroid_lon: -55.7229,
};

// 1) Rejeita string vazia em precipitacao_mm_h (alinhado ao Python)
assert.throws(() => calcularDeltaTClima({
  temperatura_c: "24",
  umidade_relativa_pct: "55",
  vento_kmh: "6",
  precipitacao_mm_h: "",
}, params, "2026-12"));

// 2) Mock localStorage
const store = new Map();
globalThis.localStorage = {
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
};

// 3) Payload inválido (T=65) NÃO deve envenenar o cache
let capturedUrl = "";
let capturedOpts = null;
globalThis.fetch = async (url, opts) => {
  capturedUrl = String(url);
  capturedOpts = opts;
  const body = JSON.stringify({
    hourly: {
      time: [null, "2026-12-26T10:00"],
      temperature_2m: [20, 65],
      relative_humidity_2m: [60, 60],
      wind_speed_10m: [5, 5],
      precipitation: [0, 0],
    },
  });
  return {
    ok: true,
    status: 200,
    headers: { get: () => String(Buffer.byteLength(body)) },
    arrayBuffer: async () => Buffer.from(body),
  };
};
await assert.rejects(
  () => fetchOpenMeteoDeltaT72h(muni, params, "2026-12"),
  /temperature_2m/,
);
assert.ok(capturedUrl.includes("wind_speed_unit=kmh"));
assert.equal(capturedOpts?.redirect, "error");
assert.equal(store.size, 0, "payload inválido não pode ser gravado no cache");

// 4) Payload acima de 256 KiB via Content-Length ou body é rejeitado
globalThis.fetch = async () => ({
  ok: true,
  status: 200,
  headers: { get: () => "300000" },
  arrayBuffer: async () => { throw new Error("não deveria ler body acima de 256 KiB"); },
});
await assert.rejects(
  () => fetchOpenMeteoDeltaT72h(muni, params, "2026-12"),
  /limite/,
);
assert.equal(store.size, 0);

globalThis.fetch = async () => ({
  ok: true,
  status: 200,
  headers: { get: () => null },
  arrayBuffer: async () => Buffer.alloc(300000, 120),
});
await assert.rejects(
  () => fetchOpenMeteoDeltaT72h(muni, params, "2026-12"),
  /limite/,
);
assert.equal(store.size, 0);

// 5) Smoke check: makeDecInput promovido para escopo de módulo e guardFormTextInputs presente
const appSrc = fs.readFileSync("./web/js/app.js", "utf8");
assert.match(appSrc, /\nfunction makeDecInput\(/);
const matches = appSrc.match(/makeDecInput\s*=/g) || [];
assert.equal(matches.length, 0, "não deve restar makeDecInput local duplicado");
const dtStart = appSrc.indexOf("function buildPanelDeltaTClima()");
assert.ok(dtStart > 0);
const dtBody = appSrc.slice(dtStart, dtStart + 4000);
assert.ok(dtBody.includes("const piiErr = guardFormTextInputs(form);"));
assert.ok(dtBody.includes("if (piiErr) return showPiiError(resultBox, piiErr);"));
"""
    proc = subprocess.run(
        [node, "--input-type=module", "-e", script],
        cwd=root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"stderr:\n{proc.stderr}\nstdout:\n{proc.stdout}"
