"""Auditoria abrangente Zero-PII cruzada (Python, Node/JS, modelos, URLs e artefatos)."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import pytest
from pydantic import ValidationError

from campo_br.catalog.municipios import get_municipio
from campo_br.core.zero_pii import (
    assert_no_pii_in_mapping,
    detect_pii_in_string,
)
from campo_br.mcp_server import CultivaresZarcConsultaInput
from campo_br.models.calendario_campo import CalendarioCampoInput
from campo_br.models.campo_util import CampoUtilInput
from campo_br.models.contratos_agrarios import ContratoAgrarioInput
from campo_br.models.credito_safra import CreditoSafraInput
from campo_br.models.delta_t_clima import DeltaTClimaInput
from campo_br.models.energia_irrigacao import EnergiaIrrigacaoInput
from campo_br.models.funrural import FunruralInput
from campo_br.models.irpf_lcdpr import IrpfLcdprInput
from campo_br.models.pecuaria import PecuariaInput
from campo_br.models.pf_vs_pj_rural import PfVsPjRuralInput
from campo_br.models.pgpm_pgpaf import PgpmPgpafInput
from campo_br.models.pnae_paa import PnaePaaInput
from campo_br.models.raio_x import RaioXProdutorInput
from campo_br.models.reforma_rural import ReformaRuralInput
from campo_br.models.renegociacao_credito import RenegociacaoCreditoInput
from campo_br.models.romaneio_graos import RomaneioGraosInput
from campo_br.models.segurado_especial import SeguradoEspecialInput
from campo_br.models.terra_itr import TerraItrInput
from campo_br.models.trabalho_rural import TrabalhoRuralInput
from campo_br.models.zarc import ZarcInput
from campo_br.rules.raio_x import _build_module_deeplink
from campo_br.rules.zarc import _build_open_meteo_url, gerar_deeplink_atlas_risco

ROOT = Path(__file__).resolve().parent.parent

# Vetores de texto com PII que devem ser bloqueados tanto em Python quanto em JS.
PII_STRING_VECTORS: list[tuple[str, str]] = [
    ("cpf_formatado", "Produtor 123.456.789-01"),
    ("cpf_espacos", "CPF 123 456 789 01"),
    ("cpf_11_digitos", "12345678901"),
    ("cnpj_formatado", "12.345.678/0001-95"),
    ("cnpj_alfanum_formatado", "12.ABC.345/01DE-35"),
    ("cnpj_alfanum_compacto", "12ABC34501DE35"),
    ("cnpj_alfanum_rotulado", "CNPJ: AB12CD34EF5678"),
    ("cnpj_14_digitos", "12345678000195"),
    ("nis_formatado", "123.45678.90-1"),
    ("car_maiusculo", "MT-5107925-1A2B3C4D5E6F78901234567890ABCDEF"),
    ("car_minusculo", "mt-5107925-1a2b3c4d5e6f78901234567890abcdef"),
    ("car_pontuado", "SP-3550308-1a2b.3c4d.5e6f.7890.1234.5678.90ab.cdef"),
    ("car_espacado", "PR-4106902-1a2b 3c4d 5e6f 7890 1234 5678 90ab cdef"),
    ("ccir_formatado", "123.456.789.012-3"),
    ("ccir_13_digitos", "1234567890123"),
    ("ccir_rotulado", "CCIR nº 123456"),
    ("nirf_formatado", "1.234.567-8"),
    ("cib_rotulado", "CIB: 1234567-8"),
    ("caf_rotulado", "CAF/MG/2024/0001234"),
    ("dap_rotulado", "DAP nº 202400123456"),
    ("dap_standalone", "SDW123456789012"),
    ("matricula_rotulada", "Matrícula nº 45.678"),
    ("nfe_44_digitos", "35260112345678000195550010000001231000001234"),
    ("nfe_espacada", "3526 0112 3456 7800 0195 5500 1000 0001 2310 0000 1234"),
    ("cep", "01310-100"),
    ("telefone", "+55 (65) 99999-1234"),
    ("pix_uuid", "550e8400-e29b-41d4-a716-446655440000"),
    ("email", "produtor@fazenda.rural.br"),
    ("coord_ponto", "-12.3456, -55.7890"),
    ("coord_virgula", "-12,3456, -55,7890"),
    ("coord_espaco", "-12.34567 -55.78901"),
    ("coord_rotulada_lat", "latitude: -12.54321"),
    ("coord_rotulada_lon", "lon=-55.72345"),
    ("coord_dms", "12°34'56\"S"),
    ("coord_utm", "21L 623456 8654321"),
    ("wkt_point_decimal", "POINT(-55.72 -12.54)"),
    ("wkt_point_int", "POINT(-55 -12)"),
    ("wkt_linestring_decimal", "LINESTRING(-55.7 -12.5, -55.6 -12.4)"),
    ("wkt_linestring_int", "LINESTRING(-55 -12, -56 -13)"),
    (
        "wkt_polygon_decimal",
        "POLYGON((-55.7 -12.5, -55.6 -12.5, -55.6 -12.4, -55.7 -12.5))",
    ),
    ("wkt_polygon_int", "POLYGON((-55 -12, -56 -12, -56 -13, -55 -12))"),
    (
        "wkt_multipolygon_decimal",
        "MULTIPOLYGON(((-55.7 -12.5, -55.6 -12.5, -55.6 -12.4, -55.7 -12.5)))",
    ),
    (
        "wkt_multipolygon_int",
        "MULTIPOLYGON(((-55 -12, -56 -12, -56 -13, -55 -12)))",
    ),
    (
        "wkt_multipolygon_zm",
        "MULTIPOLYGON ZM (((-55.72 -12.54, -55.71 -12.54, -55.71 -12.53, -55.72 -12.54)))",
    ),
    (
        "wkt_multipolygon_z",
        "MULTIPOLYGON Z (((-55.72 -12.54, -55.71 -12.54, -55.71 -12.53, -55.72 -12.54)))",
    ),
    (
        "wkt_point_m",
        "POINT M (-55.72 -12.54 10)",
    ),
]

# Vetores de texto anônimo que devem ser permitidos tanto em Python quanto em JS.
CLEAN_STRING_VECTORS: list[tuple[str, str]] = [
    ("municipio_ibge", "Município de Sorriso (MT) - código IBGE 5107925"),
    ("area_ha", "Área estimada: 12.3456 ha em bioma Cerrado"),
    ("pronaf_mf", "Enquadramento PRONAF até 4 módulos fiscais"),
    ("ccir_ano", "Valor do CCIR 2025/2026 estimado em R$ 120,00"),
    ("caf_ano", "Renovação do CAF 2026/2027 na EMATER"),
    ("matricula_ano", "Matrícula 2026 atualizada no cartório"),
    ("cib_ano", "CIB 2026/2027 obrigatório"),
    ("taxas_positivas", "Taxas: 1.2345, 2.3456"),
    ("aliquotas_virgula", "Alíquotas 1,2345, 2,3456"),
    ("portaria_dou", "PORTARIA202601 publicada no DOU"),
    ("zarc_info", "ZARC solo AD3 ciclo médio decêndio 28"),
    ("wkt_palavra_comum", "Polygon é um termo geométrico usado em mapas municipais."),
    ("funrural_texto", "Alíquota provisória de 1,76% a partir de março de 2027"),
]

# Vetores de chaves em dicionários/objetos (incluindo chaves compostas e allowlist booleana).
MAPPING_VECTORS: list[tuple[str, dict[str, Any], bool]] = [
    ("cpf_key", {"cpf": "x"}, True),
    ("cpf_composta", {"cpf_produtor": "x"}, True),
    ("cpf_camel", {"cpfProdutor": "x"}, True),
    ("cnpj_key", {"cnpj": "x"}, True),
    ("car_composta", {"codigo_car": "x"}, True),
    ("car_acento", {"Código-CAR": "x"}, True),
    ("ccir_composta", {"numero_do_ccir": "x"}, True),
    ("nirf_key", {"nirf": "x"}, True),
    ("cib_key", {"cib": "x"}, True),
    ("caf_key", {"caf": "x"}, True),
    ("dap_key", {"dap": "x"}, True),
    ("matricula_key", {"matricula_imovel": "x"}, True),
    ("lat_key", {"lat": "-12.54"}, True),
    ("lon_key", {"lon": "-55.72"}, True),
    ("coord_composta", {"coord_lat": "-12.54"}, True),
    ("geojson_key", {"geojson": "{}"}, True),
    ("wkt_key", {"wkt": "POINT(0 0)"}, True),
    ("bool_caf_str_rejeitado", {"possui_caf_ativo": "12345"}, True),
    ("bool_caf_int_rejeitado", {"possui_caf_ativo": 1}, True),
    ("bool_caf_null_rejeitado", {"possui_caf_ativo": None}, True),
    ("bool_car_int_rejeitado", {"possui_car_validado": 987654}, True),
    ("bool_car_str_rejeitado", {"possui_car_validado": "true"}, True),
    ("bool_exploracao_str_rejeitado", {"exploracao_proprietario_ou_familia": "sim"}, True),
    ("bool_secas_str_rejeitado", {"imovel_em_poligono_secas": "true"}, True),
    ("bool_secas_int_rejeitado", {"imovel_em_poligono_secas": 1}, True),
    ("allowlist_bool_validos", {"possui_caf_ativo": True, "possui_car_validado": False}, False),
    (
        "allowlist_todos_validos",
        {
            "possui_caf_ativo": True,
            "possui_car_validado": True,
            "exploracao_proprietario_ou_familia": True,
            "imovel_em_poligono_secas": None,
        },
        False,
    ),
    ("allowlist_secas_bool", {"imovel_em_poligono_secas": False}, False),
    ("allowlist_int_caf_count_ok", {"numero_agricultores_caf": 5}, False),
    ("allowlist_int_caf_count_bool_rejeitado", {"numero_agricultores_caf": True}, True),
    ("allowlist_int_caf_count_str_rejeitado", {"numero_agricultores_caf": "12345"}, True),
    ("allowlist_int_caf_count_zero_rejeitado", {"numero_agricultores_caf": 0}, True),
    (
        "centroide_publico_permitido",
        {"centroid_lat": "-12.54", "centroid_lon": "-55.72", "code_muni": "5107925"},
        False,
    ),
    ("palavras_seguras", {"cargo": "rural", "carta": "mapa", "area_ha": "50"}, False),
]


def _run_node_module(js_code: str, payload: Any) -> Any:
    node = shutil.which("node")
    assert node is not None, "Node.js (v22+) não encontrado no PATH."
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_code],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
        cwd=ROOT,
    )
    return json.loads(proc.stdout)


@pytest.mark.parametrize(("label", "sample"), PII_STRING_VECTORS)
def test_python_zero_pii_blocks_all_vectors(label: str, sample: str) -> None:
    reason = detect_pii_in_string(sample)
    assert reason is not None, f"Python deixou passar vetor PII '{label}': {sample!r}"
    assert sample not in reason, f"Mensagem de erro vazou valor PII bruto em '{label}'."


@pytest.mark.parametrize(("label", "sample"), CLEAN_STRING_VECTORS)
def test_python_zero_pii_allows_all_clean_vectors(label: str, sample: str) -> None:
    assert detect_pii_in_string(sample) is None, f"Falso positivo Python em '{label}': {sample!r}"


def test_cross_parity_python_vs_js_pii_guard() -> None:
    """Garante paridade 1:1 entre `zero_pii.py` e `web/js/pii.js` nos vetores compartilhados."""
    js_script = """
    import fs from "node:fs";
    import { containsRuralPii, detectRuralPiiInString } from "./web/js/pii.js";

    const data = JSON.parse(fs.readFileSync(0, "utf8"));
    const piiStrings = data.piiStrings.map(([label, text]) => ({
      label,
      blocked: detectRuralPiiInString(text) !== null,
      leaksRaw: (detectRuralPiiInString(text) || "").includes(text),
    }));
    const cleanStrings = data.cleanStrings.map(([label, text]) => ({
      label,
      blocked: detectRuralPiiInString(text) !== null,
    }));
    const mappings = data.mappings.map(([label, obj]) => ({
      label,
      blocked: containsRuralPii(obj) !== null,
    }));
    console.log(JSON.stringify({ piiStrings, cleanStrings, mappings }));
    """
    result = _run_node_module(
        js_script,
        {
            "piiStrings": PII_STRING_VECTORS,
            "cleanStrings": CLEAN_STRING_VECTORS,
            "mappings": [[lbl, obj] for lbl, obj, _ in MAPPING_VECTORS],
        },
    )

    for (label, text), js_row in zip(PII_STRING_VECTORS, result["piiStrings"], strict=True):
        py_blocked = detect_pii_in_string(text) is not None
        assert py_blocked is True, f"Python não bloqueou '{label}'"
        assert js_row["blocked"] is True, f"JS não bloqueou '{label}': {text!r}"
        assert js_row["leaksRaw"] is False, f"JS vazou valor bruto em '{label}'"

    for (label, text), js_row in zip(CLEAN_STRING_VECTORS, result["cleanStrings"], strict=True):
        py_blocked = detect_pii_in_string(text) is not None
        assert py_blocked is False, f"Python gerou falso positivo em '{label}'"
        assert js_row["blocked"] is False, f"JS gerou falso positivo em '{label}': {text!r}"

    for (label, obj, expected_block), js_row in zip(
        MAPPING_VECTORS, result["mappings"], strict=True
    ):
        try:
            assert_no_pii_in_mapping(obj)
            py_blocked = False
        except ValueError:
            py_blocked = True
        assert py_blocked is expected_block, (
            f"Python divergiu em mapping '{label}': obtido={py_blocked}, esperado={expected_block}"
        )
        assert js_row["blocked"] is expected_block, (
            f"JS divergiu em mapping '{label}': obtido={js_row['blocked']}, "
            f"esperado={expected_block}"
        )


MODEL_BASE_PAYLOADS: list[tuple[str, type[Any], dict[str, Any]]] = [
    (
        "TerraItrInput",
        TerraItrInput,
        {"code_muni": 5107925, "area_total_ha": Decimal("100")},
    ),
    (
        "FunruralInput",
        FunruralInput,
        {"perfil": "pf_contribuinte_individual", "receita_bruta_anual_brl": Decimal("500000")},
    ),
    (
        "ReformaRuralInput",
        ReformaRuralInput,
        {"tipo_pessoa": "pf", "receita_bruta_anual_brl": Decimal("1000000")},
    ),
    (
        "CreditoSafraInput",
        CreditoSafraInput,
        {
            "code_muni": 5107925,
            "area_total_ha": Decimal("80"),
            "renda_bruta_anual_brl": Decimal("300000"),
            "pct_renda_agropecuaria": Decimal("90"),
        },
    ),
    (
        "ZarcInput",
        ZarcInput,
        {"code_muni": 5107925, "cultura": "Soja"},
    ),
    (
        "RaioXProdutorInput",
        RaioXProdutorInput,
        {
            "code_muni": 5107925,
            "area_total_ha": Decimal("80"),
            "receita_bruta_anual_brl": Decimal("300000"),
            "perfil_produtor": "pf_produtor",
        },
    ),
    (
        "IrpfLcdprInput",
        IrpfLcdprInput,
        {
            "receita_bruta_rural": Decimal("100000"),
            "despesas_dedutiveis": Decimal("20000"),
        },
    ),
    (
        "CalendarioCampoInput",
        CalendarioCampoInput,
        {"ano_referencia": 2027, "uf": "MG"},
    ),
    (
        "SeguradoEspecialInput",
        SeguradoEspecialInput,
        {
            "codigo_ibge": "2311306",
            "area_total_ha": Decimal("50"),
            "pessoas_dia_eventual_ano": 60,
            "dias_atividade_urbana_ano": 30,
            "sexo": "F",
            "idade_anos": 55,
            "anos_atividade_rural": 15,
        },
    ),
    (
        "TrabalhoRuralInput",
        TrabalhoRuralInput,
        {
            "tipo_atividade": "lavoura",
            "salario_base_mensal": Decimal("2000"),
        },
    ),
    (
        "PnaePaaInput",
        PnaePaaInput,
        {"perfil_fornecedor": "individual", "uf": "MG"},
    ),
    (
        "PgpmPgpafInput",
        PgpmPgpafInput,
        {"uf": "BA", "modalidade": "custeio", "produto_pgpaf": "MANGA"},
    ),
    (
        "ContratoAgrarioInput",
        ContratoAgrarioInput,
        {"data_inicio": "2027-01-01"},
    ),
    (
        "PfVsPjRuralInput",
        PfVsPjRuralInput,
        {"receita_bruta_anual_brl": "5000000.00"},
    ),
    (
        "CultivaresZarcConsultaInput",
        CultivaresZarcConsultaInput,
        {"cultura": "soja", "uf": "MT"},
    ),
]

FORBIDDEN_MODEL_FIELDS: list[tuple[str, str]] = [
    ("cpf", "123.456.789-01"),
    ("cnpj", "12.345.678/0001-95"),
    ("car", "MT-5107925-1A2B3C4D5E6F78901234567890ABCDEF"),
    ("ccir", "1234567890123"),
    ("nirf", "1.234.567-8"),
    ("caf", "CAF/MT/2026/000123"),
    ("lat", "-12.54321"),
    ("lon", "-55.72345"),
    ("extra_nao_previsto", "valor"),
]


@pytest.mark.parametrize(("model_name", "model_cls", "base"), MODEL_BASE_PAYLOADS)
@pytest.mark.parametrize(("field_name", "field_val"), FORBIDDEN_MODEL_FIELDS)
def test_all_six_input_models_reject_pii_and_extra(
    model_name: str,
    model_cls: type[Any],
    base: dict[str, Any],
    field_name: str,
    field_val: str,
) -> None:
    payload = {**base, field_name: field_val}
    with pytest.raises(ValidationError):
        model_cls.model_validate(payload)


@pytest.mark.parametrize(("model_name", "model_cls", "_base"), MODEL_BASE_PAYLOADS)
def test_all_six_input_models_declare_extra_forbid(
    model_name: str,
    model_cls: type[Any],
    _base: dict[str, Any],
) -> None:
    assert model_cls.model_config.get("extra") == "forbid", (
        f"{model_name} não declara extra='forbid' em model_config."
    )


def test_wkt_geom_regex_is_linear_time_against_redos() -> None:
    """Garante ausência de backtracking quadrático O(n²) em Python e JS."""
    adversarial = [
        "POLYGON" + " " * 10_000 + "(" + " " * 10_000 + "x",
        "POLYGON" + " " * 10_000 + "x",
    ]
    for sample in adversarial:
        t0 = time.perf_counter()
        hit = detect_pii_in_string(sample)
        elapsed_ms = (time.perf_counter() - t0) * 1000
        assert hit is None
        assert elapsed_ms < 50.0, f"Python ReDoS detectado: {elapsed_ms:.1f} ms"

    js_script = """
    import fs from "node:fs";
    import { performance } from "node:perf_hooks";
    import { detectRuralPiiInString } from "./web/js/pii.js";

    const samples = JSON.parse(fs.readFileSync(0, "utf8"));
    const out = samples.map((s) => {
      const t0 = performance.now();
      const hit = detectRuralPiiInString(s);
      return { hit, elapsedMs: performance.now() - t0 };
    });
    console.log(JSON.stringify(out));
    """
    js_out = _run_node_module(js_script, adversarial)
    for row in js_out:
        assert row["hit"] is None
        assert row["elapsedMs"] < 50.0, f"JS ReDoS detectado: {row['elapsedMs']:.1f} ms"


def test_deeplink_builders_and_parsers_reject_pii_and_invalid_values() -> None:
    # Python builder
    with pytest.raises(ValueError, match="não permitidas"):
        _build_module_deeplink("", "raio-x", {"cpf": "12345678901"}, numeric_keys=frozenset())
    with pytest.raises(ValueError, match="Zero-PII"):
        _build_module_deeplink(
            "",
            "zarc",
            {"m": "5107925", "c": "MT-5107925-1A2B3C4D5E6F78901234567890ABCDEF"},
            numeric_keys=frozenset(),
        )

    # JS builder & parser via Node
    js_script = """
    import fs from "node:fs";
    import { buildSafeDeeplink, parseSafeDeeplinkHash } from "./web/js/raio-x.js";

    const data = JSON.parse(fs.readFileSync(0, "utf8"));
    const buildResults = data.badBuild.map((state) => {
      try {
        buildSafeDeeplink("", "raio-x", state);
        return false;
      } catch {
        return true;
      }
    });
    const parseResults = data.badParse.map((hash) => {
      try {
        parseSafeDeeplinkHash(hash);
        return false;
      } catch {
        return true;
      }
    });
    const unknownKeyStripped = parseSafeDeeplinkHash("#s=m=5107925&cpf=12345678901&car=ABC");
    console.log(JSON.stringify({ buildResults, parseResults, unknownKeyStripped }));
    """
    bad_build = [
        {"cpf": "12345678901"},
        {"cnpj": "12.345.678/0001-95"},
        {"car": "MT-5107925-1A2B3C4D5E6F78901234567890ABCDEF"},
        {"m": "123"},
        {"m": "5107925", "a": "0"},
        {"m": "5107925", "a": "-10"},
        {"m": "5107925", "pr": "101"},
        {"m": "5107925", "yr": "2030"},
        {"m": "5107925", "cfv": "true"},
        {"m": "5107925", "t": "admin"},
        {"m": "5107925", "c": "produtor@fazenda.br"},
        {"m": "5107925", "c": "POLYGON((-55 -12, -56 -12, -56 -13, -55 -12))"},
    ]
    bad_parse = [
        "#s=m=510792",
        "#s=m=5107925&a=-5",
        "#s=m=5107925&a=0",
        "#s=m=5107925&yr=1999",
        "#s=m=5107925&pf=invalido",
        "#s=m=5107925&tp=mei",
        "#s=m=5107925&crv=2",
        "#s=m=5107925&v=2026-1",
        "#s=m=5107925&c=123.456.789-01",
        "#s=m=5107925&c=POINT(-55%20-12)",
    ]
    out = _run_node_module(js_script, {"badBuild": bad_build, "badParse": bad_parse})
    assert all(out["buildResults"]), f"buildSafeDeeplink falhou em rejeitar: {out['buildResults']}"
    assert all(out["parseResults"]), (
        f"parseSafeDeeplinkHash falhou em rejeitar: {out['parseResults']}"
    )
    assert out["unknownKeyStripped"] == {"m": "5107925"}


def test_open_meteo_urls_and_atlas_deeplink_are_strictly_anonymous() -> None:
    muni = get_municipio(5107925)
    assert muni is not None

    # Python Open-Meteo URL
    py_url = _build_open_meteo_url(muni)
    parsed_py = urlparse(py_url)
    assert parsed_py.scheme == "https"
    assert parsed_py.hostname == "api.open-meteo.com"
    assert parsed_py.path == "/v1/forecast"
    qs_py = parse_qs(parsed_py.query)
    assert set(qs_py.keys()) == {
        "latitude",
        "longitude",
        "hourly",
        "past_days",
        "forecast_days",
        "timezone",
    }
    assert "5107925" not in py_url
    assert qs_py["latitude"] == [f"{muni.centroid_lat:.4f}"]
    assert qs_py["longitude"] == [f"{muni.centroid_lon:.4f}"]

    # JS Open-Meteo URL (mocking globalThis.fetch)
    js_script = """
    import fs from "node:fs";
    import { fetchOpenMeteoCentroid72h } from "./web/js/catalogs.js";
    import { gerarDeeplinkAtlasRisco } from "./web/js/zarc.js";

    const muni = JSON.parse(fs.readFileSync(0, "utf8"));
    let capturedUrl = null;
    globalThis.fetch = async (url) => {
      capturedUrl = String(url);
      return {
        ok: true,
        status: 200,
        json: async () => ({ hourly: { precipitation: [0, 1.5, 2.0] } }),
      };
    };
    const res = await fetchOpenMeteoCentroid72h(muni);
    const atlasUrl = gerarDeeplinkAtlasRisco(muni.code_muni);
    console.log(JSON.stringify({ capturedUrl, res, atlasUrl }));
    """
    js_out = _run_node_module(
        js_script,
        {
            "code_muni": muni.code_muni,
            "centroid_lat": str(muni.centroid_lat),
            "centroid_lon": str(muni.centroid_lon),
        },
    )
    js_url = js_out["capturedUrl"]
    parsed_js = urlparse(js_url)
    assert parsed_js.scheme == "https"
    assert parsed_js.hostname == "api.open-meteo.com"
    assert parsed_js.path == "/v1/forecast"
    qs_js = parse_qs(parsed_js.query)
    assert set(qs_js.keys()) == {
        "latitude",
        "longitude",
        "hourly",
        "past_days",
        "forecast_days",
        "timezone",
    }
    assert qs_js["latitude"] == [f"{muni.centroid_lat:.4f}"]
    assert qs_js["longitude"] == [f"{muni.centroid_lon:.4f}"]
    assert "5107925" not in js_url
    assert js_out["res"]["chuva_72h_mm"] == "3,5"
    assert js_out["res"]["horas_analisadas"] == 3

    # Atlas-Risco deep-link parity (contains ONLY code_muni)
    py_atlas = gerar_deeplink_atlas_risco(muni.code_muni)
    assert py_atlas == f"https://vstiago.github.io/atlas-risco-br/#muni={muni.code_muni}"
    assert js_out["atlasUrl"] == py_atlas


def test_static_manifests_and_configs_have_no_pii_secrets_or_local_paths() -> None:
    targets = [
        ROOT / "web" / "data" / "params.json",
        ROOT / "web" / "data" / "municipios-manifest.json",
        ROOT / "web" / "data" / "zarc" / "zarc-manifest.json",
        ROOT / "web" / "data" / "pncp" / "pncp-manifest.json",
        ROOT / "web" / "data" / "vtn" / "vtn-manifest.json",
        ROOT / "web" / "data" / "sisser" / "sisser-manifest.json",
        ROOT / "web" / "data" / "sicor" / "sicor-manifest.json",
        ROOT / "web" / "data" / "cultivares" / "cultivares-manifest.json",
        ROOT / "web" / "sw.js",
        ROOT / "server.json",
        ROOT / "glama.json",
        ROOT / "smithery.yaml",
        ROOT / "web" / "js" / "catalogs.js",
    ]
    local_path_re = re.compile(
        r"(?:/home/[A-Za-z0-9._-]+|/Users/[A-Za-z0-9._-]+|[A-Za-z]:\\\\Users\\\\)"
    )
    secret_re = re.compile(
        r"(?:ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{20,})"
    )
    sha256_re = re.compile(r"^[0-9a-f]{64}$")
    ckan_url_prefix = "https://dados.agricultura.gov.br/dataset/"
    allowed_metadata_keys = {
        "nome",
        "name",
        "pequena_gleba_amazonia_oriental_poligono_secas_ha",
        "desconto_car_regular_pp",
        "lat_lon_scale",
    }

    def _check_json_obj(obj: Any, file_name: str, key_name: str = "") -> None:
        if isinstance(obj, dict):
            for k, v in obj.items():
                norm_k = k.lower()
                if norm_k not in allowed_metadata_keys:
                    assert norm_k not in {
                        "cpf",
                        "cnpj",
                        "car",
                        "ccir",
                        "nirf",
                        "cib",
                        "caf",
                        "dap",
                        "matricula",
                        "email",
                        "telefone",
                        "chave_pix",
                        "senha",
                        "token",
                        "lat",
                        "lon",
                    }, f"Chave PII proibida '{k}' em {file_name}"
                _check_json_obj(v, file_name, norm_k)
        elif isinstance(obj, list):
            for item in obj:
                _check_json_obj(item, file_name, key_name)
        elif isinstance(obj, str):
            # Ignora apenas hashes SHA-256 hexadecimais puros e URLs públicas CKAN do MAPA.
            if key_name == "sha256" and sha256_re.fullmatch(obj):
                return
            if key_name == "url" and obj.startswith(ckan_url_prefix):
                return
            reason = detect_pii_in_string(obj)
            assert reason is None, (
                f"Padrão PII inesperado em {file_name} (chave '{key_name}'): {reason}"
            )

    for path in targets:
        assert path.exists(), f"Artefato esperado não encontrado: {path}"
        content = path.read_text(encoding="utf-8")
        assert not local_path_re.search(content), f"Caminho local absoluto vazou em {path.name}"
        assert not secret_re.search(content), f"Possível segredo/token detectado em {path.name}"
        if path.suffix == ".json":
            _check_json_obj(json.loads(content), path.name)


def test_pf_vs_pj_rural_html_citizen_language() -> None:
    root = Path(__file__).resolve().parent.parent
    for rel in (
        "web/index.html",
        "web/pf-vs-pj-rural/index.html",
        "web/renegociacao-credito/index.html",
        "web/romaneio-graos/index.html",
        "web/pecuaria/index.html",
        "web/campo-util/index.html",
        "web/delta-t-clima/index.html",
    ):
        html = (root / rel).read_text(encoding="utf-8")
        assert "Zero-PII" not in html, f"Jargão técnico 'Zero-PII' visível em {rel}"
        assert 'target="_blank"' not in html, f"target='_blank' proibido encontrado em {rel}"


def test_renegociacao_credito_zero_pii_model_guard() -> None:
    base = {
        "code_muni": 5107925,
        "saldo_devedor_brl": "100000.00",
        "taxa_contratual_anual_pct": "8.00",
    }
    for bad_key, bad_val in (
        ("cpf", "123.456.789-01"),
        ("cnpj", "12.345.678/0001-95"),
        ("agencia", "0001"),
        ("numero_conta", "12345-6"),
        ("nome", "Produtor Teste"),
        ("numero_ccr", "CCR-2026-0001"),
        ("codigo_car", "MT-5107925-1A2B3C4D5E6F78901234567890ABCDEF"),
    ):
        with pytest.raises(ValidationError):
            RenegociacaoCreditoInput.model_validate({**base, bad_key: bad_val})


def test_romaneio_graos_zero_pii_model_guard() -> None:
    base = {
        "cultura": "soja",
        "peso_bruto_kg": "42000.00",
        "tara_kg": "12000.00",
        "umidade_pct": "18.50",
    }
    for bad_key, bad_val in (
        ("placa", "ABC1D23"),
        ("motorista", "Motorista Teste"),
        ("cerealista", "Cerealista X"),
        ("armazem_cnpj", "12.345.678/0001-95"),
        ("romaneio_numero", "ROM-2026-99"),
        ("nfe", "123456"),
        ("chave_nfe", "1" * 44),
        ("fazenda", "Fazenda Modelo"),
        ("cpf", "123.456.789-01"),
    ):
        with pytest.raises(ValidationError):
            RomaneioGraosInput.model_validate({**base, bad_key: bad_val})


def test_pecuaria_zero_pii_model_guard() -> None:
    base = {"area_pastagem_ha": "100.00", "vacas": 20}
    for bad_key, bad_val in (
        ("sisbov", "076000012345678"),
        ("brinco", "BR-12345"),
        ("numero_brinco", "123456"),
        ("gta", "GTA-2026-0001"),
        ("numero_gta", "999888"),
        ("inscricao_estadual", "123456789"),
        ("ie_produtor", "987654321"),
        ("cpf", "123.456.789-01"),
        ("codigo_car", "MT-5107925-1A2B3C4D5E6F78901234567890ABCDEF"),
    ):
        with pytest.raises(ValidationError):
            PecuariaInput.model_validate({**base, bad_key: bad_val})


def test_campo_util_anti_receituario_and_zero_pii_guard() -> None:
    base = {
        "calibracao": {
            "vazao_bico_l_min": "0.80",
            "velocidade_km_h": "6.00",
            "espacamento_bicos_m": "0.50",
        }
    }
    for bad_key, bad_val in (
        ("defensivo", "x"),
        ("agrotoxico", "x"),
        ("agrotóxico", "x"),
        ("principio_ativo", "x"),
        ("ingrediente_ativo", "x"),
        ("receita_agronomica", "x"),
        ("receituario", "x"),
        ("produto_comercial", "x"),
        ("marca_comercial", "x"),
        ("dose_produto", "x"),
        ("dose_ia", "x"),
        ("laudo_pdf", "x"),
        ("nome_comercial", "x"),
        ("calda_receita", "x"),
        ("herbicida", "x"),
        ("inseticida", "x"),
        ("fungicida", "x"),
        ("cpf", "123.456.789-01"),
        ("codigo_car", "MT-5107925-1A2B3C4D5E6F78901234567890ABCDEF"),
    ):
        with pytest.raises(ValidationError):
            CampoUtilInput.model_validate({**base, bad_key: bad_val})


def test_anti_receituario_direct_guards_and_no_false_positives() -> None:
    safe_payload = {
        "receita_bruta_anual_brl": "500000.00",
        "produto_nome": "Soja em grão",
        "cultura": "milho",
    }
    assert_no_pii_in_mapping(safe_payload)

    blocked_keys = (
        "defensivo",
        "agrotoxico",
        "agrotóxico",
        "meu_principio_ativo",
        "ingrediente_ativo_x",
        "receita_agronomica",
        "receituario_agronomico",
        "produto_comercial",
        "marca_comercial",
        "dose_produto",
        "dose_ia_l_ha",
        "laudo_pdf",
        "nome_comercial",
        "calda_receita",
        "herbicida",
        "inseticida",
        "fungicida",
    )
    for bad_key in blocked_keys:
        with pytest.raises(ValueError):
            assert_no_pii_in_mapping({bad_key: "valor"})

    node = shutil.which("node")
    assert node is not None
    root = Path(__file__).resolve().parent.parent
    js_code = """
    import fs from "node:fs";
    import { containsRuralPii } from "./web/js/pii.js";
    const { safePayload, blockedKeys } = JSON.parse(fs.readFileSync(0, "utf8"));
    const safeHit = containsRuralPii(safePayload);
    const blockedHits = Object.fromEntries(
      blockedKeys.map((k) => [k, Boolean(containsRuralPii({ [k]: "valor" }))]),
    );
    console.log(JSON.stringify({ safeHit, blockedHits }));
    """
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_code],
        cwd=root,
        input=json.dumps({"safePayload": safe_payload, "blockedKeys": list(blocked_keys)}),
        capture_output=True,
        text=True,
        check=True,
    )
    out = json.loads(proc.stdout)
    assert out["safeHit"] is None, f"Falso positivo JS: {out['safeHit']}"
    for bad_key in blocked_keys:
        assert out["blockedHits"][bad_key] is True, f"JS não bloqueou chave '{bad_key}'"


def test_energia_irrigacao_zero_pii_guard_parity() -> None:
    base = {"potencia_valor": "10", "horas_diarias_totais": "8"}
    blocked_keys = (
        "unidade_consumidora",
        "numero_uc",
        "codigo_uc",
        "codigo_instalacao",
        "numero_instalacao",
        "numero_medidor",
        "conta_luz_pdf",
        "fatura_pdf",
        "cpf",
        "codigo_car",
    )
    for bad_key in blocked_keys:
        with pytest.raises(ValidationError):
            EnergiaIrrigacaoInput.model_validate({**base, bad_key: "12345"})

    safe_payload = {
        "potencia_valor": "10",
        "horas_diarias_totais": "8.50",
        "tarifa_brl_kwh": "0.80",
        "rendimento_motor_pct": "85.00",
        "producao_mensal_kwh": "100",
    }
    assert_no_pii_in_mapping(safe_payload)

    js_res = _run_node_module(
        """
        import fs from "node:fs";
        import { containsRuralPii } from "./web/js/pii.js";
        const { safePayload, blockedKeys } = JSON.parse(fs.readFileSync(0, "utf8"));
        console.log(JSON.stringify({
          safeHit: containsRuralPii(safePayload),
          blockedHits: Object.fromEntries(
            blockedKeys.map((k) => [k, Boolean(containsRuralPii({ [k]: "12345" }))]),
          ),
        }));
        """,
        {"safePayload": safe_payload, "blockedKeys": list(blocked_keys)},
    )
    assert js_res["safeHit"] is None, f"Falso positivo JS: {js_res['safeHit']}"
    for bad_key in blocked_keys:
        assert js_res["blockedHits"][bad_key] is True, f"JS não bloqueou chave '{bad_key}'"


def test_delta_t_clima_zero_pii_guard_parity() -> None:
    base = {"temperatura_c": "25", "umidade_relativa_pct": "60", "vento_kmh": "6"}
    blocked_keys = (
        "lat",
        "lon",
        "lng",
        "latitude",
        "longitude",
        "gps",
        "ponto_gps",
        "coordenadas",
        "defensivo",
        "receituario_agronomico",
        "dose_defensivo",
        "cpf",
        "codigo_car",
    )
    for bad_key in blocked_keys:
        with pytest.raises(ValidationError):
            DeltaTClimaInput.model_validate({**base, bad_key: "valor"})

    safe_payload = {
        "temperatura_c": "25.00",
        "umidade_relativa_pct": "60.00",
        "vento_kmh": "6.00",
        "precipitacao_mm_h": "0.00",
        "code_muni": "5107925",
    }
    assert_no_pii_in_mapping(safe_payload)

    js_res = _run_node_module(
        """
        import fs from "node:fs";
        import { containsRuralPii } from "./web/js/pii.js";
        const { safePayload, blockedKeys } = JSON.parse(fs.readFileSync(0, "utf8"));
        console.log(JSON.stringify({
          safeHit: containsRuralPii(safePayload),
          blockedHits: Object.fromEntries(
            blockedKeys.map((k) => [k, Boolean(containsRuralPii({ [k]: "valor" }))]),
          ),
        }));
        """,
        {"safePayload": safe_payload, "blockedKeys": list(blocked_keys)},
    )
    assert js_res["safeHit"] is None, f"Falso positivo JS: {js_res['safeHit']}"
    for bad_key in blocked_keys:
        assert js_res["blockedHits"][bad_key] is True, f"JS não bloqueou chave '{bad_key}'"
