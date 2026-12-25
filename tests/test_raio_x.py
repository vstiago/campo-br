"""Testes abrangentes do orquestrador Raio-X do Produtor Rural (WBS 3.6)."""

from __future__ import annotations

import ast
import json
import time
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest
from pydantic import ValidationError

from campo_br.core.citations import AVISO_LEGAL_CAMPO
from campo_br.core.zero_pii import assert_no_pii_in_mapping, detect_pii_in_string
from campo_br.models import AlertaRaioX, RaioXProdutorInput, RaioXResult
from campo_br.rules import SAFE_DEEPLINK_KEYS, calcular_raio_x, gerar_deeplink_atlas_risco

ROOT_DIR = Path(__file__).resolve().parents[1]
WEB_ZARC_DIR = ROOT_DIR / "web" / "data" / "zarc"
MODELS_RAIO_X_FILE = ROOT_DIR / "src" / "campo_br" / "models" / "raio_x.py"
RULES_RAIO_X_FILE = ROOT_DIR / "src" / "campo_br" / "rules" / "raio_x.py"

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

_SEVERIDADE_RANK = {
    "critico": 0,
    "alto": 1,
    "medio": 2,
    "info": 3,
}


def _assert_no_float_recursive(value: Any, path: str = "root") -> None:
    assert not isinstance(value, float), f"float proibido encontrado em {path}: {value!r}"
    if isinstance(value, dict):
        for key, item in value.items():
            _assert_no_float_recursive(item, f"{path}.{key}")
    elif isinstance(value, list | tuple):
        for idx, item in enumerate(value):
            _assert_no_float_recursive(item, f"{path}[{idx}]")


def _parse_deeplink_state(url: str) -> tuple[str, dict[str, str]]:
    parsed = urlsplit(url)
    assert parsed.fragment.startswith("s="), f"Fragmento deve iniciar com s=: {url!r}"
    raw_qs = parsed.fragment[2:]
    qs_multi = parse_qs(raw_qs, keep_blank_values=True, strict_parsing=True)
    state = {key: vals[0] for key, vals in qs_multi.items()}
    assert all(len(vals) == 1 for vals in qs_multi.values())
    return parsed.path, state


def _alert_sort_key(alerta: AlertaRaioX) -> tuple[int, int, date, str, str]:
    return (
        _SEVERIDADE_RANK[alerta.severidade],
        0 if alerta.data_limite is not None else 1,
        alerta.data_limite if alerta.data_limite is not None else date.max,
        alerta.modulo,
        alerta.titulo,
    )


def test_raio_x_modules_have_no_heavy_runtime_imports() -> None:
    for file_path in (MODELS_RAIO_X_FILE, RULES_RAIO_X_FILE):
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


def test_archetype_small_family_farmer_sudene_petrolina() -> None:
    payload = RaioXProdutorInput(
        code_muni=2611101,  # Petrolina/PE (SUDENE / Semiárido)
        area_total_ha=Decimal("2"),
        receita_bruta_anual_brl=Decimal("15000.00"),
        perfil_produtor="pf_familiar_caf",
        folha_salarial_anual_brl=Decimal("0.00"),
        cultura_principal="Feijão",
        params_version="2027-01",
    )
    res = calcular_raio_x(payload, zarc_local_dir=WEB_ZARC_DIR)
    assert isinstance(res, RaioXResult)
    _assert_no_float_recursive(res.model_dump())

    assert res.versao_parametros == "2027-01"
    assert res.provisional is True
    assert res.trilha_recomendada == "familiar"
    assert res.sudene is True
    assert res.semiarido is True

    # 5 motores orquestrados
    assert res.terra_itr.pequena_gleba_imune is True
    assert res.terra_itr.rl_art67_elegivel is True
    assert res.funrural.perfil == "segurado_especial"
    assert res.funrural.prazo_opcao is None
    assert res.funrural.aliquota_efetiva_comercializacao_pct == Decimal("1.5000")
    assert res.reforma_rural.enquadramento == "nao_contribuinte"
    assert res.reforma_rural.dispensa_cnpj_aplicavel is True
    assert res.reforma_rural.dispensa_cnpj_ate == date(2028, 12, 31)
    assert res.credito_safra.enquadramento_plano_safra == "pronaf"
    assert res.credito_safra.elegivel_pronaf_grupo_b is True
    assert res.credito_safra.garantia_safra.municipio_elegivel is True
    assert res.credito_safra.garantia_safra.cultura_elegivel is True
    assert res.zarc is not None
    assert res.zarc.total_janelas > 0
    assert res.historico_climatico.alerta_historico_seca is True
    assert res.historico_climatico.s2id_seca_count >= 5

    # Alertas esperados (Garantia-Safra, dispensa 2028-12-31, seca S2iD, Reforma prov. 2027-03-01)
    assert res.alertas_priorizados == sorted(res.alertas_priorizados, key=_alert_sort_key)
    titulos = [a.titulo for a in res.alertas_priorizados]
    assert any("Garantia-Safra" in t for t in titulos)
    assert any("seca" in t.lower() for t in titulos)
    assert any(a.data_limite == date(2028, 12, 31) for a in res.alertas_priorizados)
    assert any(a.data_limite == date(2027, 3, 1) and a.provisional for a in res.alertas_priorizados)
    assert not any(a.data_limite == date(2027, 2, 19) for a in res.alertas_priorizados)

    # Disclaimers e citações deduplicadas
    assert res.aviso_legal == AVISO_LEGAL_CAMPO
    cit_keys = [(c.norma, c.dispositivo, c.url_oficial, c.provisional) for c in res.citacoes]
    assert len(cit_keys) == len(set(cit_keys))


def test_archetype_mid_sized_grain_producer_mt_sorriso() -> None:
    payload = RaioXProdutorInput(
        code_muni=5107925,  # Sorriso/MT
        area_total_ha=Decimal("500"),
        receita_bruta_anual_brl=Decimal("3200000.00"),
        perfil_produtor="pf_produtor",
        folha_salarial_anual_brl=Decimal("250000.00"),
        cultura_principal="Soja",
        params_version="2027-01",
    )
    res = calcular_raio_x(payload, zarc_local_dir=WEB_ZARC_DIR)
    _assert_no_float_recursive(res.model_dump())

    assert res.trilha_recomendada == "medio_empresarial"
    assert res.amazonia_legal is True
    assert res.terra_itr.rl_percentual_obrigatorio == Decimal("35.00")
    assert res.funrural.perfil == "pf_contribuinte_individual"
    assert res.funrural.prazo_opcao is not None
    assert res.funrural.prazo_opcao.data_limite == date(2027, 2, 19)
    assert res.funrural.aliquota_mar_dez_provisoria is True
    assert res.reforma_rural.enquadramento == "nao_contribuinte"
    assert res.reforma_rural.dispensa_cnpj_aplicavel is True
    assert res.credito_safra.enquadramento_plano_safra == "pronamp"
    assert res.zarc is not None
    assert res.zarc.total_janelas > 0

    # Ranking: 2027-02-19 FUNRURAL (critico) deve vir antes de 2027-03-01 (alto, provisório)
    assert res.alertas_priorizados == sorted(res.alertas_priorizados, key=_alert_sort_key)
    assert res.alertas_priorizados[0].severidade == "critico"
    assert res.alertas_priorizados[0].data_limite == date(2027, 2, 19)
    assert res.alertas_priorizados[0].modulo == "funrural"

    datas_alto = [
        a.data_limite
        for a in res.alertas_priorizados
        if a.severidade == "alto" and a.data_limite is not None
    ]
    assert date(2027, 3, 1) in datas_alto
    assert any(
        "próxima ao corte" in a.titulo.lower()
        for a in res.alertas_priorizados
        if a.modulo == "reforma-rural"
    )

    # Prazos consolidados ordenados e deduplicados
    datas_prazos = [p.data_limite for p in res.prazos_consolidados]
    assert datas_prazos == [date(2027, 2, 19), date(2027, 3, 1), date(2028, 12, 31)]


def test_archetype_pj_rural_above_3_6m() -> None:
    payload = RaioXProdutorInput(
        code_muni=5107925,  # Sorriso/MT
        area_total_ha=Decimal("2000"),
        receita_bruta_anual_brl=Decimal("12000000.00"),
        perfil_produtor="pj_rural",
        folha_salarial_anual_brl=Decimal("800000.00"),
        cultura_principal="Soja",
        params_version="2027-01",
    )
    res = calcular_raio_x(payload, zarc_local_dir=WEB_ZARC_DIR)
    _assert_no_float_recursive(res.model_dump())

    assert res.trilha_recomendada == "medio_empresarial"
    assert res.terra_itr.pequena_gleba_imune is False
    assert res.funrural.perfil == "pj_rural"
    assert res.funrural.prazo_opcao is not None
    assert res.funrural.prazo_opcao.data_limite == date(2027, 2, 19)
    assert res.reforma_rural.enquadramento == "contribuinte_obrigatorio"
    assert res.reforma_rural.dispensa_cnpj_aplicavel is False
    assert res.reforma_rural.dispensa_cnpj_ate is None
    assert res.credito_safra.enquadramento_plano_safra == "empresarial"

    # Sem dispensa 2028-12-31 para PJ rural
    assert not any(p.data_limite == date(2028, 12, 31) for p in res.prazos_consolidados)
    assert any(
        a.severidade == "critico" and a.data_limite == date(2027, 2, 19)
        for a in res.alertas_priorizados
    )
    assert any(
        a.severidade == "critico"
        and a.modulo == "reforma-rural"
        and a.data_limite == date(2027, 3, 1)
        and a.provisional
        for a in res.alertas_priorizados
    )


def test_adaptive_tracks_and_manual_override() -> None:
    # Override para técnico em agricultor familiar
    res_tec = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=2611101,
            area_total_ha=Decimal("2"),
            receita_bruta_anual_brl=Decimal("15000.00"),
            perfil_produtor="pf_familiar_caf",
            modo_visao="tecnico",
            params_version="2027-01",
        ),
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    assert res_tec.modo_visao_solicitado == "tecnico"
    assert res_tec.trilha_recomendada == "tecnico"

    # Override para familiar em PJ rural
    res_fam_override = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=5107925,
            area_total_ha=Decimal("2000"),
            receita_bruta_anual_brl=Decimal("12000000.00"),
            perfil_produtor="pj_rural",
            modo_visao="familiar",
            params_version="2027-01",
        ),
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    assert res_fam_override.trilha_recomendada == "familiar"

    # PF sem CAF dentro dos limites PRONAF -> trilha 'familiar' + alerta CAF/DAP pendente
    res_no_caf = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=2611101,
            area_total_ha=Decimal("5"),
            receita_bruta_anual_brl=Decimal("80000.00"),
            perfil_produtor="pf_produtor",
            params_version="2027-01",
        ),
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    assert res_no_caf.trilha_recomendada == "familiar"
    assert any(
        a.severidade == "alto" and "CAF/DAP" in a.titulo for a in res_no_caf.alertas_priorizados
    )


def test_segurado_especial_warnings_when_over_mf_or_with_payroll() -> None:
    res = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=5107925,  # MF = 90 ha -> 500 ha = 5,56 MF > 4 MF
            area_total_ha=Decimal("500"),
            receita_bruta_anual_brl=Decimal("400000.00"),
            perfil_produtor="pf_familiar_caf",
            folha_salarial_anual_brl=Decimal("60000.00"),
            params_version="2027-01",
        ),
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    assert res.trilha_recomendada == "medio_empresarial"
    titulos_alto = [a.titulo for a in res.alertas_priorizados if a.severidade == "alto"]
    assert any("Segurado Especial (> limite MF)" in t for t in titulos_alto)
    assert any("Folha salarial informada para perfil Segurado Especial" in t for t in titulos_alto)


@pytest.mark.parametrize(
    ("code_muni", "expected_source", "expected_sev"),
    [
        (2605459, "distrito_estadual_ref_fallback", "alto"),  # Fernando de Noronha/PE
        (5101837, "incra_parent_municipality_fallback", "alto"),  # Boa Esperança do Norte/MT
        (4300001, "area_operacional_ibge_fallback", "critico"),  # Lagoa Mirim/RS
    ],
)
def test_fallback_mf_source_municipalities_surface_alert(
    code_muni: int,
    expected_source: str,
    expected_sev: str,
) -> None:
    res = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=code_muni,
            area_total_ha=Decimal("10"),
            receita_bruta_anual_brl=Decimal("50000.00"),
            perfil_produtor="pf_produtor",
            params_version="2027-01",
        ),
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    assert res.mf_source == expected_source
    matches = [
        a
        for a in res.alertas_priorizados
        if a.modulo == "terra-itr" and expected_source in a.titulo
    ]
    assert len(matches) == 1
    assert matches[0].severidade == expected_sev


def test_cultura_none_with_and_without_local_zarc_shard() -> None:
    payload = RaioXProdutorInput(
        code_muni=5107925,
        area_total_ha=Decimal("500"),
        receita_bruta_anual_brl=Decimal("3200000.00"),
        perfil_produtor="pf_produtor",
        params_version="2027-01",
    )

    # Com shard local: lista culturas disponíveis e mantém zarc=None
    res_with_shard = calcular_raio_x(payload, zarc_local_dir=WEB_ZARC_DIR)
    _assert_no_float_recursive(res_with_shard.model_dump())
    assert res_with_shard.zarc is None
    assert "Soja" in res_with_shard.culturas_disponiveis_municipio
    assert res_with_shard.historico_climatico.atlas_risco_url == gerar_deeplink_atlas_risco(5107925)
    assert any(
        "cultura(s) ZARC disponíveis" in a.titulo for a in res_with_shard.alertas_priorizados
    )

    # Sem shard local: degrada graciosamente em modo offline
    res_no_shard = calcular_raio_x(payload, zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"))
    _assert_no_float_recursive(res_no_shard.model_dump())
    assert res_no_shard.zarc is None
    assert res_no_shard.culturas_disponiveis_municipio == ()
    assert any("Consulta ZARC resumida" in a.titulo for a in res_no_shard.alertas_priorizados)


def test_zarc_fallback_2025_2026_and_atlas_live_alerts(tmp_path: Path) -> None:
    # Snapshot local atlas-risco-br/data/live_national.json com alerta ativo
    live_path = tmp_path / "live_national.json"
    live_payload = {
        "generated_at_utc": "2026-12-25T12:00:00Z",
        "cemaden_is_stale": False,
        "cemaden_alerts_by_muni": {
            "2102077": [
                {
                    "alert_id": "CEMADEN-MA-001",
                    "agency": "CEMADEN",
                    "event_type": "Estiagem",
                    "severity": "Moderado",
                    "headline": "Alerta municipal de estiagem",
                }
            ]
        },
        "inmet_alert_ids_by_muni": {},
        "inmet_alerts_by_id": {},
        "muni_rain_max_24h": {},
    }
    live_path.write_text(json.dumps(live_payload), encoding="utf-8")

    # Girassol em 2102077/MA possui fallback real 2025/2026 nos shards oficiais.
    res = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=2102077,
            area_total_ha=Decimal("100"),
            receita_bruta_anual_brl=Decimal("800000.00"),
            perfil_produtor="pf_produtor",
            cultura_principal="Girassol",
            incluir_atlas_live=True,
            params_version="2027-01",
        ),
        zarc_local_dir=WEB_ZARC_DIR,
        atlas_live_path=live_path,
    )
    assert res.zarc is not None
    assert res.zarc.contem_safra_fallback is True
    assert res.zarc.safras_encontradas == ("2025/2026",)
    assert any(
        a.severidade == "alto"
        and a.modulo == "zarc"
        and "fallback" in a.titulo.lower()
        and "2025/2026" in a.detalhe
        for a in res.alertas_priorizados
    )
    assert any(
        a.severidade == "critico" and a.modulo == "zarc" and "ao vivo" in a.titulo.lower()
        for a in res.alertas_priorizados
    )


def test_unknown_ibge_raises_key_error() -> None:
    payload = RaioXProdutorInput(
        code_muni=9999999,
        area_total_ha=Decimal("10"),
        receita_bruta_anual_brl=Decimal("50000.00"),
        perfil_produtor="pf_produtor",
        params_version="2027-01",
    )
    with pytest.raises(KeyError):
        calcular_raio_x(payload, zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"))


def test_deeplinks_format_zero_pii_and_base_url_validation() -> None:
    payload = RaioXProdutorInput(
        code_muni=5107925,
        area_total_ha=Decimal("500"),
        receita_bruta_anual_brl=Decimal("3200000.00"),
        perfil_produtor="pf_produtor",
        folha_salarial_anual_brl=Decimal("250000.00"),
        cultura_principal="Soja",
        solo="AD4",
        possui_car_validado=True,
        params_version="2027-01",
    )
    res = calcular_raio_x(
        payload,
        base_url="https://vstiago.github.io/campo-br/",
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )

    assert set(res.deeplinks) == {"terra-itr", "funrural", "reforma-rural", "credito-safra", "zarc"}
    assert res.atlas_risco_deeplink == "https://vstiago.github.io/atlas-risco-br/#muni=5107925"

    for modulo, link in res.deeplinks.items():
        assert link.startswith(f"https://vstiago.github.io/campo-br/{modulo}/#s=")
        assert detect_pii_in_string(link) is None
        _path, state = _parse_deeplink_state(link)
        assert set(state).issubset(SAFE_DEEPLINK_KEYS)
        assert "car" not in state
        assert "caf" not in state
        assert_no_pii_in_mapping(state)
        assert state["v"] == "2027-01"
        assert state["t"] == "medio_empresarial"

    # Caminho relativo padrão
    res_rel = calcular_raio_x(payload, zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"))
    assert res_rel.deeplinks["terra-itr"].startswith("/terra-itr/#s=")

    # Receita muito alta (11+ dígitos) não gera falso positivo em assert_no_pii_in_mapping
    res_big = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=5107925,
            area_total_ha=Decimal("100000"),
            receita_bruta_anual_brl=Decimal("500000000000.00"),
            perfil_produtor="pj_rural",
            params_version="2027-01",
        ),
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    assert "r=500000000000.00" in res_big.deeplinks["reforma-rural"]

    # Validação de base_url insegura
    for bad_url in ("http://example.com", "javascript:alert(1)", "//evil.com", "/ok?x=1", "/ok#a"):
        with pytest.raises(ValueError, match="base_url"):
            calcular_raio_x(
                payload,
                base_url=bad_url,
                zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
            )


def test_version_2026_12_vs_2027_01_provisional_propagation() -> None:
    base_kwargs: dict[str, Any] = {
        "code_muni": 5107925,
        "area_total_ha": Decimal("500"),
        "receita_bruta_anual_brl": Decimal("3200000.00"),
        "perfil_produtor": "pf_produtor",
        "folha_salarial_anual_brl": Decimal("250000.00"),
    }
    res_2026 = calcular_raio_x(
        RaioXProdutorInput(**base_kwargs, ano_referencia=2026, params_version="2026-12"),
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    res_2027 = calcular_raio_x(
        RaioXProdutorInput(**base_kwargs, ano_referencia=2027, params_version="2027-01"),
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )

    assert res_2026.versao_parametros == "2026-12"
    assert res_2026.provisional is False
    assert res_2026.reforma_rural.inicio_cobranca_efetiva == date(2027, 1, 1)
    assert res_2026.funrural.aliquota_mar_dez_provisoria is False
    assert not any(a.provisional for a in res_2026.alertas_priorizados)

    assert res_2027.versao_parametros == "2027-01"
    assert res_2027.provisional is True
    assert res_2027.reforma_rural.inicio_cobranca_efetiva == date(2027, 3, 1)
    assert res_2027.funrural.aliquota_mar_dez_provisoria is True
    assert any(
        a.provisional and a.data_limite == date(2027, 3, 1) for a in res_2027.alertas_priorizados
    )

    # Conflito de parâmetros explícitos
    with pytest.raises(ValueError, match=r"payload\.params_version"):
        calcular_raio_x(
            RaioXProdutorInput(**base_kwargs, params_version="2027-01"),
            version_or_date="2026-12",
        )


def test_zero_pii_and_strict_validation_rejections() -> None:
    valid: dict[str, Any] = {
        "code_muni": 5107925,
        "area_total_ha": Decimal("100"),
        "receita_bruta_anual_brl": Decimal("500000.00"),
        "perfil_produtor": "pf_produtor",
    }

    # Campos proibidos e extras
    for bad_key, bad_val in (
        ("cpf", "123.456.789-00"),
        ("cnpj", "12.345.678/0001-95"),
        ("car", "MT-5107925-0123456789ABCDEF0123456789ABCDEF"),
        ("codigo_car", "MT-5107925-0123456789ABCDEF0123456789ABCDEF"),
        ("cpf_produtor", "12345678900"),
        ("ccir", "123.456.789.012-3"),
        ("nirf", "1.234.567-8"),
        ("caf", "SDW1234567890"),
        ("lat", -12.54),
        ("lon", -55.71),
        ("campo_extra_qualquer", "abc"),
    ):
        with pytest.raises(ValidationError):
            RaioXProdutorInput.model_validate({**valid, bad_key: bad_val})

    # PII embutido em campos textuais
    for bad_text in (
        "123.456.789-00",
        "MT-5107925-0123456789ABCDEF0123456789ABCDEF",
        "Soja -12.5432, -55.7123",
    ):
        with pytest.raises(ValidationError, match="Zero-PII"):
            RaioXProdutorInput.model_validate({**valid, "cultura_principal": bad_text})

    # StrictBool em flags booleanas
    for flag_key in ("possui_car_validado", "incluir_clima_online", "incluir_atlas_live"):
        with pytest.raises(ValidationError):
            RaioXProdutorInput.model_validate({**valid, flag_key: 1})
        with pytest.raises(ValidationError):
            RaioXProdutorInput.model_validate({**valid, flag_key: "true"})

    # Rejeição de float e limites numéricos
    with pytest.raises(ValidationError, match="float"):
        RaioXProdutorInput(**{**valid, "area_total_ha": 100.5})
    with pytest.raises(ValidationError, match="float"):
        RaioXProdutorInput(**{**valid, "receita_bruta_anual_brl": 500000.0})
    with pytest.raises(ValidationError):
        RaioXProdutorInput(**{**valid, "area_total_ha": Decimal("0")})
    with pytest.raises(ValidationError):
        RaioXProdutorInput(**{**valid, "area_total_ha": Decimal("100000000.01")})
    with pytest.raises(ValidationError):
        RaioXProdutorInput(**{**valid, "receita_bruta_anual_brl": Decimal("-1")})
    with pytest.raises(ValidationError):
        RaioXProdutorInput(**{**valid, "receita_bruta_anual_brl": Decimal("1000000000000.01")})
    with pytest.raises(ValidationError):
        RaioXProdutorInput(**valid, folha_salarial_anual_brl=Decimal("-1"))


def test_offline_performance_under_50ms_without_shard_io() -> None:
    payload = RaioXProdutorInput(
        code_muni=5107925,
        area_total_ha=Decimal("500"),
        receita_bruta_anual_brl=Decimal("3200000.00"),
        perfil_produtor="pf_produtor",
        folha_salarial_anual_brl=Decimal("250000.00"),
        params_version="2027-01",
    )
    missing = Path("/nonexistent/campo-br-zarc-cache")
    # Warm-up (carregamento inicial TOML + catálogo municipal em memória)
    calcular_raio_x(payload, zarc_cache_dir=missing)
    t0 = time.perf_counter()
    calcular_raio_x(payload, zarc_cache_dir=missing)
    elapsed_ms = (time.perf_counter() - t0) * 1000
    assert elapsed_ms < 50.0, f"Diagnóstico levou {elapsed_ms:.1f} ms (>= 50 ms)"
