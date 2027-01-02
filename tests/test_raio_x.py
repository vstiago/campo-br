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
from campo_br.params import load_params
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
    gs_alerta = next(a for a in res.alertas_priorizados if "Garantia-Safra" in a.titulo)
    assert ".;" not in gs_alerta.detalhe
    assert any("seca" in t.lower() for t in titulos)
    assert any(a.data_limite == date(2028, 12, 31) for a in res.alertas_priorizados)
    assert any(
        a.data_limite == date(2027, 3, 1)
        and a.provisional
        and a.severidade == "info"
        and "CNPJ técnico" not in a.titulo
        for a in res.alertas_priorizados
    )
    assert not any(a.data_limite == date(2027, 2, 19) for a in res.alertas_priorizados)

    # Disclaimers e citações deduplicadas
    assert res.aviso_legal == AVISO_LEGAL_CAMPO
    cit_keys = [(c.norma, c.dispositivo, c.url_oficial, c.provisional) for c in res.citacoes]
    assert len(cit_keys) == len(set(cit_keys))


def test_archetype_south_family_farmer_caxias_do_sul() -> None:
    payload = RaioXProdutorInput(
        code_muni=4305108,  # Caxias do Sul/RS (MF=12 ha, fora SUDENE e Amazônia Legal)
        area_total_ha=Decimal("10"),
        receita_bruta_anual_brl=Decimal("120000.00"),
        perfil_produtor="pf_familiar_caf",
        folha_salarial_anual_brl=Decimal("0.00"),
        cultura_principal="Alho Nobre",
        params_version="2027-01",
    )
    res = calcular_raio_x(payload, zarc_local_dir=WEB_ZARC_DIR)
    _assert_no_float_recursive(res.model_dump())

    assert res.trilha_recomendada == "familiar"
    assert res.sudene is False
    assert res.amazonia_legal is False
    assert res.terra_itr.modulos_fiscais <= Decimal("4")
    assert res.terra_itr.pequena_gleba_imune is True
    assert res.funrural.perfil == "segurado_especial"
    assert res.reforma_rural.enquadramento == "nao_contribuinte"
    assert res.reforma_rural.dispensa_cnpj_aplicavel is True
    assert res.credito_safra.enquadramento_plano_safra == "pronaf"
    assert res.credito_safra.elegivel_pronaf_grupo_b is False
    assert res.credito_safra.garantia_safra.municipio_elegivel is False
    assert res.zarc is not None
    assert res.zarc.total_janelas > 0
    assert not any(
        a.severidade == "critico" and a.modulo == "reforma-rural" for a in res.alertas_priorizados
    )
    assert any(
        a.severidade == "info"
        and a.modulo == "reforma-rural"
        and a.data_limite == date(2027, 3, 1)
        and "CNPJ técnico" not in a.titulo
        for a in res.alertas_priorizados
    )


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

    # Ranking: 2027-02-19 FUNRURAL (critico) deve vir antes de 2027-03-01 (alto LC 239)
    assert res.alertas_priorizados == sorted(res.alertas_priorizados, key=_alert_sort_key)
    assert res.alertas_priorizados[0].severidade == "critico"
    assert res.alertas_priorizados[0].data_limite == date(2027, 2, 19)
    assert res.alertas_priorizados[0].modulo == "funrural"

    assert any(
        a.severidade == "alto" and a.modulo == "funrural" and a.data_limite == date(2027, 3, 1)
        for a in res.alertas_priorizados
    )
    assert any(
        a.severidade == "info"
        and a.modulo == "reforma-rural"
        and a.data_limite == date(2027, 3, 1)
        and "CNPJ técnico" not in a.titulo
        for a in res.alertas_priorizados
    )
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


def test_pf_familiar_caf_exact_mf_boundary_rba_and_pct_alerts() -> None:
    missing = Path("/nonexistent/campo-br-zarc-cache")

    # Sorriso/MT tem MF = 90 ha -> limite exato de 4 MF = 360,00 ha
    res_exato = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=5107925,
            area_total_ha=Decimal("360.00"),
            receita_bruta_anual_brl=Decimal("200000.00"),
            perfil_produtor="pf_familiar_caf",
            params_version="2027-01",
        ),
        zarc_cache_dir=missing,
    )
    assert not any("> limite MF" in a.titulo for a in res_exato.alertas_priorizados)

    # 360.001 e 360.004 ha arredondariam para 4.0000 MF, mas excedem exatamente 4 * 90 ha
    for area_acima in (Decimal("360.001"), Decimal("360.004")):
        res_acima = calcular_raio_x(
            RaioXProdutorInput(
                code_muni=5107925,
                area_total_ha=area_acima,
                receita_bruta_anual_brl=Decimal("200000.00"),
                perfil_produtor="pf_familiar_caf",
                params_version="2027-01",
            ),
            zarc_cache_dir=missing,
        )
        assert res_acima.terra_itr.modulos_fiscais == Decimal("4.0000")
        assert any(
            a.severidade == "alto"
            and "> limite MF" in a.titulo
            and "8.212/1991, art. 12, VII" in a.detalhe
            for a in res_acima.alertas_priorizados
        )

    # RBA acima de R$ 500k (600k) e acima de R$ 3,6M (4M)
    for rba, expect_reforma in ((Decimal("600000.00"), False), (Decimal("4000000.00"), True)):
        res_rba = calcular_raio_x(
            RaioXProdutorInput(
                code_muni=5107925,
                area_total_ha=Decimal("100"),
                receita_bruta_anual_brl=rba,
                perfil_produtor="pf_familiar_caf",
                params_version="2027-01",
            ),
            zarc_cache_dir=missing,
        )
        matches = [
            a
            for a in res_rba.alertas_priorizados
            if a.severidade == "alto" and "RBA acima do limite PRONAF" in a.titulo
        ]
        assert len(matches) == 1
        assert "11.326/2006" in matches[0].detalhe
        assert "8.212/1991, art. 12, VII" in matches[0].detalhe
        assert "2027" in matches[0].detalhe
        assert ("Reforma" in matches[0].detalhe) is expect_reforma

    # Percentual de renda agropecuária < 50%
    res_pct = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=5107925,
            area_total_ha=Decimal("100"),
            receita_bruta_anual_brl=Decimal("200000.00"),
            percentual_renda_agropecuaria_pct=Decimal("40.00"),
            perfil_produtor="pf_familiar_caf",
            params_version="2027-01",
        ),
        zarc_cache_dir=missing,
    )
    assert any(
        a.severidade == "alto"
        and "renda rural < mínimo PRONAF" in a.titulo
        and "8.212/1991, art. 12, VII" in a.detalhe
        for a in res_pct.alertas_priorizados
    )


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

    # Caminho relativo padrão e relativo com prefixo
    res_rel = calcular_raio_x(payload, zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"))
    assert res_rel.deeplinks["terra-itr"].startswith("/terra-itr/#s=")

    res_rel_prefix = calcular_raio_x(
        payload,
        base_url="/campo-br/",
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    assert res_rel_prefix.deeplinks["terra-itr"].startswith("/campo-br/terra-itr/#s=")

    # Cultura com acento e espaço faz round-trip limpo no fragmento #s=
    res_acc = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=2611101,
            area_total_ha=Decimal("2"),
            receita_bruta_anual_brl=Decimal("15000.00"),
            perfil_produtor="pf_familiar_caf",
            cultura_principal="Feijão Caupi",
            params_version="2027-01",
        ),
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    _p_zarc, st_zarc = _parse_deeplink_state(res_acc.deeplinks["zarc"])
    assert st_zarc["c"] == "Feijão Caupi"
    assert detect_pii_in_string(res_acc.deeplinks["zarc"]) is None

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

    # Validação endurecida de base_url (esquema, CRLF/controle/espaços, \, ./.., userinfo, porta)
    for bad_url in (
        "http://example.com",
        "javascript:alert(1)",
        "//evil.com",
        "/ok?x=1",
        "/ok#a",
        "https://example.com/a\r\nb",
        "https://example.com/a\nb",
        "https://example.com/a\tb",
        " https://example.com",
        "https://example.com/a b",
        "https://example.com\\evil",
        "/campo-br/../evil",
        "/campo-br/./sub",
        "https://example.com/../evil",
        "https://example.com/./sub",
        "https://user:pass@example.com/campo-br",
        "https://example.com:abc/campo-br",
    ):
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

    # Derivação automática de ano_referencia=None pela versão normativa TOML
    res_auto_2026 = calcular_raio_x(
        RaioXProdutorInput(**base_kwargs, params_version="2026-12"),
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    res_auto_2027 = calcular_raio_x(
        RaioXProdutorInput(**base_kwargs, params_version="2027-01"),
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    assert res_auto_2026.ano_referencia == 2026
    assert res_auto_2027.ano_referencia == 2027
    assert not any("Combinação cruzada" in a.titulo for a in res_auto_2026.alertas_priorizados)
    assert not any("Combinação cruzada" in a.titulo for a in res_auto_2027.alertas_priorizados)

    # Combinação cruzada explícita (ano_referencia != ano da tabela TOML) gera alerta alto
    res_cross_1 = calcular_raio_x(
        RaioXProdutorInput(**base_kwargs, ano_referencia=2027, params_version="2026-12"),
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    assert any(
        a.severidade == "alto" and "Combinação cruzada" in a.titulo
        for a in res_cross_1.alertas_priorizados
    )
    res_cross_2 = calcular_raio_x(
        RaioXProdutorInput(**base_kwargs, ano_referencia=2026, params_version="2027-01"),
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    assert any(
        a.severidade == "alto" and "Combinação cruzada" in a.titulo
        for a in res_cross_2.alertas_priorizados
    )

    # Injeção direta de params=
    p27 = load_params("2027-01")
    res_params = calcular_raio_x(
        RaioXProdutorInput(**base_kwargs),
        params=p27,
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    assert res_params.versao_parametros == "2027-01"
    assert res_params.ano_referencia == 2027

    # Conflitos de parâmetros explícitos
    with pytest.raises(ValueError, match=r"payload\.params_version"):
        calcular_raio_x(
            RaioXProdutorInput(**base_kwargs, params_version="2027-01"),
            version_or_date="2026-12",
        )
    with pytest.raises(ValueError, match=r"payload\.params_version"):
        calcular_raio_x(
            RaioXProdutorInput(**base_kwargs, params_version="2027-01"),
            params=p27,
        )
    with pytest.raises(ValueError, match="apenas 'params' ou 'version_or_date'"):
        calcular_raio_x(
            RaioXProdutorInput(**base_kwargs),
            params=p27,
            version_or_date="2026-12",
        )


def test_uncovered_branches_gs_ineligible_sem_registros_zero_rba_and_live_flags_ignored() -> None:
    # Garantia-Safra inelegível por cultura não coberta (Uva em Petrolina/PE) sem '.;'
    res_gs = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=2611101,
            area_total_ha=Decimal("2"),
            receita_bruta_anual_brl=Decimal("20000.00"),
            perfil_produtor="pf_familiar_caf",
            cultura_principal="Uva",
            params_version="2027-01",
        ),
        zarc_local_dir=WEB_ZARC_DIR,
    )
    assert res_gs.credito_safra.garantia_safra.status_elegibilidade == "inelegivel"
    gs_alerta = next(a for a in res_gs.alertas_priorizados if "Garantia-Safra" in a.titulo)
    assert "Restrições:" in gs_alerta.detalhe
    assert ".;" not in gs_alerta.detalhe

    # zarc.status == 'sem_registros'
    res_empty_zarc = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=5107925,
            area_total_ha=Decimal("100"),
            receita_bruta_anual_brl=Decimal("500000.00"),
            perfil_produtor="pf_produtor",
            cultura_principal="CulturaInexistenteXYZ",
            params_version="2027-01",
        ),
        zarc_local_dir=WEB_ZARC_DIR,
    )
    assert res_empty_zarc.zarc is not None
    assert res_empty_zarc.zarc.status == "sem_registros"
    assert any(
        a.severidade == "alto" and a.modulo == "zarc" and "Sem janela ZARC" in a.titulo
        for a in res_empty_zarc.alertas_priorizados
    )

    # receita_bruta_anual_brl = 0 (sem divisão por zero nem float)
    res_zero = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=2611101,
            area_total_ha=Decimal("2"),
            receita_bruta_anual_brl=Decimal("0"),
            perfil_produtor="pf_familiar_caf",
            params_version="2027-01",
        ),
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    _assert_no_float_recursive(res_zero.model_dump())
    assert res_zero.funrural.comercializacao_total_brl == Decimal("0.00")

    # cultura_principal=None com incluir_clima_online=True e incluir_atlas_live=True -> alerta medio
    res_skip = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=5107925,
            area_total_ha=Decimal("100"),
            receita_bruta_anual_brl=Decimal("500000.00"),
            perfil_produtor="pf_produtor",
            incluir_clima_online=True,
            incluir_atlas_live=True,
            params_version="2027-01",
        ),
        zarc_cache_dir=Path("/nonexistent/campo-br-zarc-cache"),
    )
    skip_alertas = [
        a
        for a in res_skip.alertas_priorizados
        if a.severidade == "medio" and "ignorado" in a.titulo.lower()
    ]
    assert len(skip_alertas) == 1
    assert "incluir_clima_online=True" in skip_alertas[0].detalhe
    assert "incluir_atlas_live=True" in skip_alertas[0].detalhe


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

    # Caracteres de controle rejeitados em cultura_principal e solo
    for ctrl_val in ("Soja\x00", "Soja\nX", "AD4\t", "AD4\x7f"):
        with pytest.raises(ValidationError, match="controle"):
            RaioXProdutorInput.model_validate({**valid, "cultura_principal": ctrl_val})
        with pytest.raises(ValidationError, match="controle"):
            RaioXProdutorInput.model_validate({**valid, "solo": ctrl_val})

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


def test_raio_x_v2_retrocompatibilidade_payload_v01() -> None:
    payload = RaioXProdutorInput(
        code_muni=3550308,
        area_total_ha=Decimal("10"),
        receita_bruta_anual_brl=Decimal("80000.00"),
        perfil_produtor="pf_familiar_caf",
    )
    res = calcular_raio_x(payload, zarc_local_dir=Path("/nonexistent"))
    assert set(res.deeplinks) == {"terra-itr", "funrural", "reforma-rural", "credito-safra", "zarc"}
    assert "area_pastagem_ha" not in payload.model_dump(exclude_none=True)
    assert res.terra_itr.modulos_fiscais > Decimal("0")
    assert isinstance(res.modulos_complementares_v2, list)
    assert isinstance(res.links_modulos_v2, dict)


def test_raio_x_v2_orquestracao_completa_todos_6_modulos() -> None:
    payload = RaioXProdutorInput(
        code_muni=2200053,  # Acauã/PI (SUDENE/Semiárido, S2iD seca > 0)
        area_total_ha=Decimal("200"),
        receita_bruta_anual_brl=Decimal("150000.00"),
        perfil_produtor="pf_familiar_caf",
        cultura_principal="Milho",
        folha_salarial_anual_brl=Decimal("0"),
        params_version="2027-01",
        tem_contrato_parceria=True,
        cota_parte_parceria_pct=Decimal("35"),
        modalidade_parceria="terra_nua",
        incluir_pf_vs_pj=True,
        despesas_dedutiveis_anual_brl=Decimal("90000.00"),
        saldo_devedor_rural_brl=Decimal("80000.00"),
        taxa_contratual_anual_pct=Decimal("8.00"),
        area_pastagem_ha=Decimal("100"),
        vacas_adultas=10,
        bois_terminacao=5,
        potencia_irrigacao_cv=Decimal("30"),
        horas_irrigacao_dia=Decimal("10"),
    )
    res = calcular_raio_x(payload, zarc_local_dir=Path("/nonexistent"))
    modulos_v2 = {op.modulo for op in res.modulos_complementares_v2}
    assert {
        "contratos-agrarios",
        "pf-vs-pj-rural",
        "renegociacao-credito",
        "pecuaria",
        "energia-irrigacao",
    }.issubset(modulos_v2)

    contrato_op = next(
        op for op in res.modulos_complementares_v2 if op.modulo == "contratos-agrarios"
    )
    assert contrato_op.severidade == "alto"
    assert "acima do teto" in contrato_op.titulo

    pfpj_op = next(op for op in res.modulos_complementares_v2 if op.modulo == "pf-vs-pj-rural")
    assert pfpj_op.regime_sugerido in {"pf", "pj_lucro_presumido", "pj_lucro_real"}
    assert pfpj_op.economia_estimada_brl is not None

    ren_op = next(op for op in res.modulos_complementares_v2 if op.modulo == "renegociacao-credito")
    assert ren_op.data_limite == date(2027, 4, 16)
    assert ren_op.severidade == "alto"

    eng_op = next(op for op in res.modulos_complementares_v2 if op.modulo == "energia-irrigacao")
    assert eng_op.economia_estimada_brl is not None
    assert eng_op.economia_estimada_brl > Decimal("0")

    assert res.alertas_priorizados == sorted(res.alertas_priorizados, key=_alert_sort_key)
    for op in res.modulos_complementares_v2:
        assert op.deeplink == f"/{op.modulo}/"
        assert res.links_modulos_v2[op.modulo] == op.deeplink
        assert detect_pii_in_string(op.deeplink) is None

    # Nenhum float em saída serializada JSON
    dumped = res.model_dump(mode="json")

    def _assert_no_float(obj: object) -> None:
        if isinstance(obj, dict):
            for val in obj.values():
                _assert_no_float(val)
        elif isinstance(obj, list):
            for item in obj:
                _assert_no_float(item)
        else:
            assert not isinstance(obj, float)

    _assert_no_float(dumped["modulos_complementares_v2"])


def test_raio_x_v2_validacoes_consistencia_e_zero_pii() -> None:
    base = {
        "code_muni": 5107925,
        "area_total_ha": Decimal("100"),
        "receita_bruta_anual_brl": Decimal("1200000.00"),
        "perfil_produtor": "pf_produtor",
    }
    # area_pastagem_ha > area_total_ha rejeitada
    with pytest.raises(ValidationError):
        RaioXProdutorInput.model_validate({**base, "area_pastagem_ha": Decimal("101")})
    # Chave com 'proprietario' rejeitada (extra='forbid' / Zero-PII)
    with pytest.raises(ValidationError):
        RaioXProdutorInput.model_validate({**base, "cota_parte_proprietario_pct": Decimal("20")})
    # RBA >= 1M sem incluir_pf_vs_pj gera apenas alerta educativo leve
    res_edu = calcular_raio_x(
        RaioXProdutorInput.model_validate({**base, "params_version": "2027-01"}),
        zarc_local_dir=Path("/nonexistent"),
    )
    pfpj_edu = [op for op in res_edu.modulos_complementares_v2 if op.modulo == "pf-vs-pj-rural"]
    assert len(pfpj_edu) == 1
    assert pfpj_edu[0].severidade == "info"
    assert pfpj_edu[0].economia_estimada_brl is None
    assert pfpj_edu[0].titulo == "Avaliar comparativo PF vs. PJ Rural 2027"
    # S2iD municipal sem saldo gera oportunidade MCR 2-6-4 educativa
    res_s2id = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=2200053,
            area_total_ha=Decimal("30"),
            receita_bruta_anual_brl=Decimal("50000.00"),
            perfil_produtor="pf_familiar_caf",
            params_version="2027-01",
        ),
        zarc_local_dir=Path("/nonexistent"),
    )
    ren_edu = [
        op for op in res_s2id.modulos_complementares_v2 if op.modulo == "renegociacao-credito"
    ]
    assert len(ren_edu) == 1
    assert ren_edu[0].data_limite == date(2027, 4, 16)
    assert ren_edu[0].provisional is False


def test_raio_x_v2_pgpaf_bonus_pronaf() -> None:
    from campo_br.params import load_pgpm_pgpaf_params

    catalog = load_pgpm_pgpaf_params()
    sample = next(
        e for e in catalog.pgpaf if e.bonus_pct > Decimal("0") and e.produto != "Cesta de produtos"
    )
    from campo_br.catalog.municipios import search_municipios

    muni = search_municipios("", uf=sample.uf, limit=1)[0]
    res = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=muni.code_muni,
            area_total_ha=Decimal("10"),
            receita_bruta_anual_brl=Decimal("40000.00"),
            perfil_produtor="pf_familiar_caf",
            cultura_principal=sample.produto,
            params_version="2026-12",
        ),
        zarc_local_dir=Path("/nonexistent"),
    )
    pg_ops = [op for op in res.modulos_complementares_v2 if op.modulo == "pgpm-pgpaf"]
    assert len(pg_ops) == 1
    assert sample.produto in pg_ops[0].titulo


def test_raio_x_triade_sicor_sisser_alerts(tmp_path: Path) -> None:
    import gzip
    import hashlib
    import json

    sicor_dir = tmp_path / "sicor"
    sicor_dir.mkdir()
    sicor_payload = {
        "ifs": {"1": ["Banco do Brasil S.A.", "banco_publico"]},
        "juros_uf": {
            "MT": {
                "pronamp": {
                    "custeio": {
                        "n": 25,
                        "vol": "12500000.00",
                        "p25": "7.50",
                        "p50": "8.00",
                        "p75": "8.75",
                        "mp": "8.10",
                        "pos_pct": "12.00",
                        "z_pct": "0.00",
                    }
                }
            }
        },
        "ifs_uf": {"MT": {"pronamp": [[1, 25, "100.00", "100.00", "8.00"]]}},
        "ifs_muni": {"5107925": {"pronamp": {"n": 25, "p50": "8.00", "ifs": [[1, 25, "100.00"]]}}},
        "proagro_uf": {
            "MT": [
                {
                    "c": "soja",
                    "m": "proagro_tradicional",
                    "n": 12,
                    "enq": "600000.00",
                    "adic": "30000.00",
                    "cop": 2,
                    "fcop": "16.67",
                    "cob": "15000.00",
                    "sin_adic": "50.00",
                    "sin_cust": "2.50",
                }
            ]
        },
    }
    s_uncomp = json.dumps(
        sicor_payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    s_comp = gzip.compress(s_uncomp, compresslevel=9, mtime=0)
    (sicor_dir / "sicor-resumo.json.gz").write_bytes(s_comp)
    (sicor_dir / "sicor-manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "campo-br-sicor-v1",
                "status": "ok",
                "gerado_em": "2027-01-02T04:00:00-03:00",
                "fonte": "Banco Central do Brasil — SICOR/PROAGRO (Dados Abertos)",
                "license": "Dados Abertos BCB (Lei 12.527/2011)",
                "source_url": (
                    "https://www.bcb.gov.br/estabilidadefinanceira/"
                    "creditorural?modalAberto=sobre_sicor"
                ),
                "safra_credito": "2025/2026",
                "safras_proagro": ["2022/2023", "2023/2024", "2024/2025"],
                "min_n_bucket": 10,
                "min_n_quartis": 20,
                "filename": "sicor-resumo.json.gz",
                "sha256": hashlib.sha256(s_comp).hexdigest().lower(),
                "size_bytes": len(s_comp),
                "uncompressed_size_bytes": len(s_uncomp),
                "ufs_count": 1,
                "municipios_count": 1,
                "ifs_count": 1,
                "proagro_series_count": 1,
                "embedded_in_wheel": True,
                "notas": [],
            }
        ),
        encoding="utf-8",
    )

    sisser_dir = tmp_path / "sisser"
    sisser_dir.mkdir()
    sisser_payload = {
        "5107925": [
            {
                "codigo_ibge": "5107925",
                "uf": "MT",
                "municipio": "Sorriso",
                "cultura": "Soja",
                "apolices_count": 42,
                "area_total_ha": "4200.00",
                "premio_total_brl": "420000.00",
                "premio_medio_ha_brl": "100.00",
                "subvencao_total_brl": "168000.00",
                "subvencao_media_pct": "40.00",
                "indenizacao_total_brl": "84000.00",
                "sinistralidade_pct": "20.00",
                "anos_referencia": [2025],
                "fonte": "MAPA SISSER/PSR (CC-BY)",
            }
        ]
    }
    sr_uncomp = json.dumps(
        sisser_payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    sr_comp = gzip.compress(sr_uncomp, compresslevel=9, mtime=0)
    (sisser_dir / "sisser-resumo.json.gz").write_bytes(sr_comp)
    (sisser_dir / "sisser-manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "campo-br-sisser-v1",
                "status": "ok",
                "gerado_em": "2027-01-02T04:00:00-03:00",
                "fonte": "MAPA SISSER/PSR (CC-BY)",
                "license": "CC-BY (MAPA Dados Abertos)",
                "ckan_url": "https://dados.agricultura.gov.br/api/3/action/package_show?id=sisser3",
                "filename": "sisser-resumo.json.gz",
                "sha256": hashlib.sha256(sr_comp).hexdigest().lower(),
                "size_bytes": len(sr_comp),
                "uncompressed_size_bytes": len(sr_uncomp),
                "municipios_count": 1,
                "series_count": 1,
                "embedded_in_wheel": True,
                "notas": [],
            }
        ),
        encoding="utf-8",
    )

    res = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=5107925,
            area_total_ha=Decimal("100"),
            receita_bruta_anual_brl=Decimal("1200000.00"),
            perfil_produtor="pf_produtor",
            cultura_principal="soja",
            params_version="2027-01",
        ),
        zarc_local_dir=Path("/nonexistent"),
        sicor_local_dir=sicor_dir,
        sisser_local_dir=sisser_dir,
    )
    assert res.credito_safra.referencia_sicor is not None
    titulos = [a.titulo for a in res.alertas_priorizados]
    assert any("SICOR 2025/2026" in t for t in titulos)
    assert any("SISSER/PSR" in t for t in titulos)
    sicor_alerta = next(a for a in res.alertas_priorizados if "SICOR 2025/2026" in a.titulo)
    assert "Taxa P50 8,00%" in sicor_alerta.detalhe
    assert "Banco do Brasil S.A." in sicor_alerta.detalhe
    assert "PROAGRO soja/proagro_tradicional" in sicor_alerta.detalhe
    assert "taxa de sinistro s/ custeio 2,50%" in sicor_alerta.detalhe
    sisser_alerta = next(a for a in res.alertas_priorizados if "SISSER/PSR" in a.titulo)
    assert "42 apólices" in sisser_alerta.detalhe
    assert "20,00%" in sisser_alerta.detalhe
    assert res.alertas_priorizados == sorted(res.alertas_priorizados, key=_alert_sort_key)


def test_raio_x_proagro_guard_and_modality_selection(tmp_path: Path) -> None:
    import gzip
    import hashlib
    import json

    sicor_dir = tmp_path / "sicor_mod"
    sicor_dir.mkdir()
    sicor_payload = {
        "ifs": {"1": ["Banco do Brasil S.A.", "banco_publico"]},
        "juros_uf": {},
        "ifs_uf": {
            "MT": {
                "pronaf": [[1, 20, "100.00", "100.00", "4.50"]],
                "pronamp": [[1, 20, "100.00", "100.00", "8.00"]],
                "demais": [[1, 20, "100.00", "100.00", "12.00"]],
            }
        },
        "ifs_muni": {},
        "proagro_uf": {
            "MT": [
                {
                    "c": "soja",
                    "m": "proagro_mais",
                    "n": 30,
                    "enq": "300000.00",
                    "adic": "15000.00",
                    "cop": 4,
                    "fcop": "13.33",
                    "cob": "18000.00",
                    "sin_adic": "120.00",
                    "sin_cust": "6.00",
                },
                {
                    "c": "soja",
                    "m": "proagro_tradicional",
                    "n": 15,
                    "enq": "450000.00",
                    "adic": "22500.00",
                    "cop": 2,
                    "fcop": "13.33",
                    "cob": "9000.00",
                    "sin_adic": "40.00",
                    "sin_cust": "2.00",
                },
            ]
        },
    }
    s_uncomp = json.dumps(
        sicor_payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True
    ).encode("utf-8")
    s_comp = gzip.compress(s_uncomp, compresslevel=9, mtime=0)
    (sicor_dir / "sicor-resumo.json.gz").write_bytes(s_comp)
    (sicor_dir / "sicor-manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "campo-br-sicor-v1",
                "status": "ok",
                "gerado_em": "2027-01-02T04:00:00-03:00",
                "fonte": "Banco Central do Brasil — SICOR/PROAGRO (Dados Abertos)",
                "license": "Dados Abertos BCB (Lei 12.527/2011)",
                "source_url": (
                    "https://www.bcb.gov.br/estabilidadefinanceira/"
                    "creditorural?modalAberto=sobre_sicor"
                ),
                "safra_credito": "2025/2026",
                "safras_proagro": ["2022/2023", "2023/2024", "2024/2025"],
                "min_n_bucket": 10,
                "min_n_quartis": 20,
                "filename": "sicor-resumo.json.gz",
                "sha256": hashlib.sha256(s_comp).hexdigest().lower(),
                "size_bytes": len(s_comp),
                "uncompressed_size_bytes": len(s_uncomp),
                "ufs_count": 1,
                "municipios_count": 0,
                "ifs_count": 1,
                "proagro_series_count": 2,
                "embedded_in_wheel": True,
                "notas": [],
            }
        ),
        encoding="utf-8",
    )

    # Sem cultura_principal: NÃO deve incluir resumo PROAGRO no alerta SICOR
    res_none = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=5107925,
            area_total_ha=Decimal("100"),
            receita_bruta_anual_brl=Decimal("1200000.00"),
            perfil_produtor="pf_produtor",
            cultura_principal=None,
            params_version="2027-01",
        ),
        zarc_local_dir=Path("/nonexistent"),
        sicor_local_dir=sicor_dir,
    )
    sicor_none = next(a for a in res_none.alertas_priorizados if "SICOR 2025/2026" in a.titulo)
    assert "PROAGRO" not in sicor_none.detalhe

    # PRONAMP com cultura_principal="soja" -> escolhe proagro_tradicional
    res_pronamp = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=5107925,
            area_total_ha=Decimal("100"),
            receita_bruta_anual_brl=Decimal("1200000.00"),
            perfil_produtor="pf_produtor",
            cultura_principal="soja",
            params_version="2027-01",
        ),
        zarc_local_dir=Path("/nonexistent"),
        sicor_local_dir=sicor_dir,
    )
    sicor_p = next(a for a in res_pronamp.alertas_priorizados if "SICOR 2025/2026" in a.titulo)
    assert "PROAGRO soja/proagro_tradicional" in sicor_p.detalhe
    assert "proagro_mais" not in sicor_p.detalhe

    # PRONAF (pf_familiar_caf) com cultura_principal="soja" -> escolhe proagro_mais
    res_pronaf = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=5107925,
            area_total_ha=Decimal("50"),
            receita_bruta_anual_brl=Decimal("120000.00"),
            perfil_produtor="pf_familiar_caf",
            cultura_principal="soja",
            params_version="2027-01",
        ),
        zarc_local_dir=Path("/nonexistent"),
        sicor_local_dir=sicor_dir,
    )
    sicor_f = next(a for a in res_pronaf.alertas_priorizados if "SICOR 2025/2026" in a.titulo)
    assert "PROAGRO soja/proagro_mais" in sicor_f.detalhe
    assert "proagro_tradicional" not in sicor_f.detalhe


def test_raio_x_energia_aneel_forwarding(tmp_path: Path) -> None:
    import gzip
    import hashlib
    import json

    aneel_dir = tmp_path / "aneel_rx"
    aneel_dir.mkdir()
    payload = {
        "dists": {
            "1": {
                "s": "CEMIG-D",
                "n": "CEMIG Distribuição",
                "t": "concessionaria",
                "reh": "REH 200/2026",
                "vi": "2026-05-28",
                "b2_tusd": "0.4123",
                "b2_te": "0.2891",
                "b2": "0.7014",
            }
        },
        "muni": {"3106200": [1]},
    }
    uncomp = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )
    comp = gzip.compress(uncomp, compresslevel=9, mtime=0)
    (aneel_dir / "aneel-tarifas-rurais.json.gz").write_bytes(comp)
    (aneel_dir / "aneel-manifest.json").write_text(
        json.dumps(
            {
                "schema_version": "campo-br-aneel-v1",
                "status": "ok",
                "gerado_em": "2027-01-02T12:00:00-03:00",
                "data_referencia": "2027-01-02",
                "fonte": "ANEEL — Tarifas Homologadas e INDGER (Dados Abertos)",
                "license": "Dados Abertos ANEEL (Lei 12.527/2011)",
                "source_url": (
                    "https://dadosabertos.aneel.gov.br/dataset/"
                    "tarifas-distribuidoras-energia-eletrica"
                ),
                "filename": "aneel-tarifas-rurais.json.gz",
                "sha256": hashlib.sha256(comp).hexdigest().lower(),
                "size_bytes": len(comp),
                "uncompressed_size_bytes": len(uncomp),
                "distribuidoras_count": 1,
                "municipios_count": 1,
                "embedded_in_wheel": True,
                "notas": [],
            }
        ),
        encoding="utf-8",
    )

    res = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=3106200,
            area_total_ha=Decimal("20"),
            receita_bruta_anual_brl=Decimal("100000.00"),
            perfil_produtor="pf_familiar_caf",
            potencia_irrigacao_cv=Decimal("15"),
            horas_irrigacao_dia=Decimal("8"),
            params_version="2027-01",
        ),
        zarc_local_dir=Path("/nonexistent"),
        aneel_local_dir=aneel_dir,
    )
    eng_op = next(op for op in res.modulos_complementares_v2 if op.modulo == "energia-irrigacao")
    assert "tarifa homologada ANEEL CEMIG-D" in eng_op.resumo
    assert "0,7014" in eng_op.resumo
