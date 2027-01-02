"""Testes end-to-end da CLI Click, do servidor MCP v2 read-only e dos manifestos."""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import subprocess
import tomllib
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner
from mcp.server.mcpserver.exceptions import ToolError
from mcp.shared.exceptions import MCPError
from mcp.types import (
    INVALID_PARAMS,
    CallToolRequestParams,
    CallToolResult,
    GetPromptResult,
    TextContent,
)

from campo_br import __version__
from campo_br.cli import main as cli_main
from campo_br.mcp_server import (
    MCP_PROMPT_NAMES,
    MCP_RESOURCE_URIS,
    MCP_TOOL_NAMES,
    create_mcp_server,
)
from campo_br.models.funrural import FunruralInput
from campo_br.models.raio_x import RaioXProdutorInput
from campo_br.rules.funrural import calcular_funrural
from campo_br.rules.raio_x import calcular_raio_x

ROOT_DIR = Path(__file__).resolve().parents[1]
WEB_ZARC_DIR = ROOT_DIR / "web" / "data" / "zarc"

# Códigos IBGE de referência (5.573 municípios embarcado no wheel)
IBGE_SAO_PAULO = "3550308"
IBGE_SORRISO_MT = "5107925"
IBGE_QUIXADA_CE = "2311306"
IBGE_INEXISTENTE = "9999999"

FAKE_CPF = "123.456.789-00"
FAKE_CAR = "SP-3550308-0123456789ABCDEF0123456789ABCDEF"


def _parse_mcp_tool_json(result: Any) -> dict[str, Any]:
    assert not result.is_error
    assert len(result.content) == 1
    payload = json.loads(result.content[0].text)
    assert isinstance(payload, dict)
    return payload


def _parse_resource_text(contents: Any) -> dict[str, Any]:
    assert isinstance(contents, list) and len(contents) == 1
    item = contents[0]
    raw = item.content if hasattr(item, "content") else item.text
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    payload = json.loads(raw)
    assert isinstance(payload, dict)
    return payload


# ---------------------------------------------------------------------------
# Manifestos (server.json, glama.json, smithery.yaml)
# ---------------------------------------------------------------------------


def test_manifests_parity_and_schema() -> None:
    pyproject = tomllib.loads((ROOT_DIR / "pyproject.toml").read_text(encoding="utf-8"))
    expected_version = pyproject["project"]["version"]
    assert expected_version == __version__
    scripts = pyproject["project"]["scripts"]
    assert scripts["campo-br"] == "campo_br.cli:main"
    assert scripts["campo-br-mcp"] == "campo_br.mcp_server:run_stdio_cli"

    server_json = json.loads((ROOT_DIR / "server.json").read_text(encoding="utf-8"))
    assert server_json["name"] == "io.github.vstiago/campo-br"
    assert server_json["version"] == expected_version
    assert server_json["repository"]["url"] == "https://github.com/vstiago/campo-br"
    assert server_json["repository"]["source"] == "github"
    assert 1 <= len(server_json["description"]) <= 100
    assert len(server_json["packages"]) == 1
    pkg = server_json["packages"][0]
    assert pkg["registryType"] == "pypi"
    assert pkg["identifier"] == "campo-br"
    assert pkg["version"] == expected_version
    assert pkg["runtimeHint"] == "uvx"
    assert pkg["transport"]["type"] == "stdio"
    assert pkg["packageArguments"] == [{"type": "positional", "value": "serve"}]

    glama_json = json.loads((ROOT_DIR / "glama.json").read_text(encoding="utf-8"))
    assert glama_json["$schema"] == "https://glama.ai/mcp/schemas/server.json"
    assert "vstiago" in glama_json["maintainers"]

    smithery_text = (ROOT_DIR / "smithery.yaml").read_text(encoding="utf-8")
    assert "type: stdio" in smithery_text
    assert "command: 'uvx'" in smithery_text
    assert "args: ['campo-br', 'serve']" in smithery_text
    assert "CAMPO_BR_OFFLINE" in smithery_text
    assert "CAMPO_BR_ZARC_DIR" in smithery_text


# ---------------------------------------------------------------------------
# CLI (Click)
# ---------------------------------------------------------------------------


def test_cli_help_and_version() -> None:
    runner = CliRunner()
    res_help = runner.invoke(cli_main, ["--help"])
    assert res_help.exit_code == 0
    for cmd in (
        "raio-x",
        "zarc",
        "funrural",
        "reforma-rural",
        "credito-safra",
        "terra-itr",
        "irpf-lcdpr",
        "calendario-campo",
        "segurado-especial",
        "trabalho-rural",
        "cultivares",
        "dados",
        "serve",
    ):
        assert cmd in res_help.output

    res_ver = runner.invoke(cli_main, ["--version"])
    assert res_ver.exit_code == 0
    assert __version__ in res_ver.output


def test_cli_raio_x_human_and_json_matches_engine(tmp_path: Path) -> None:
    runner = CliRunner()
    args = [
        "raio-x",
        "--code-muni",
        IBGE_QUIXADA_CE,
        "--area-ha",
        "20",
        "--receita-anual",
        "55000.00",
        "--perfil",
        "pf_familiar_caf",
        "--params-version",
        "2027-01",
        "--zarc-dir",
        str(tmp_path),
    ]
    res_human = runner.invoke(cli_main, args)
    assert res_human.exit_code == 0, res_human.output
    assert "Raio-X do Produtor Rural" in res_human.output
    assert "Quixadá" in res_human.output

    res_json = runner.invoke(cli_main, [*args, "--json"])
    assert res_json.exit_code == 0, res_json.output
    cli_data = json.loads(res_json.output)

    direct = calcular_raio_x(
        RaioXProdutorInput(
            code_muni=int(IBGE_QUIXADA_CE),
            area_total_ha=Decimal("20"),
            receita_bruta_anual_brl=Decimal("55000.00"),
            perfil_produtor="pf_familiar_caf",
            params_version="2027-01",
        ),
        zarc_local_dir=tmp_path,
    ).model_dump(mode="json")

    assert cli_data["versao_parametros"] == direct["versao_parametros"]
    assert cli_data["trilha_recomendada"] == direct["trilha_recomendada"]
    assert cli_data["terra_itr"]["modulos_fiscais"] == direct["terra_itr"]["modulos_fiscais"]
    assert (
        cli_data["funrural"]["comercializacao_total_brl"]
        == (direct["funrural"]["comercializacao_total_brl"])
    )
    assert isinstance(cli_data["funrural"]["comercializacao_total_brl"], str)


def test_cli_raio_x_v2_optional_flags(tmp_path: Path) -> None:
    runner = CliRunner()
    res_json = runner.invoke(
        cli_main,
        [
            "raio-x",
            "--code-muni",
            "2200053",
            "--area-ha",
            "200",
            "--receita-anual",
            "150000.00",
            "--perfil",
            "pf_familiar_caf",
            "--params-version",
            "2027-01",
            "--zarc-dir",
            str(tmp_path),
            "--tem-contrato-parceria",
            "--cota-parte-parceria-pct",
            "35",
            "--saldo-devedor-rural",
            "80000.00",
            "--taxa-contratual-pct",
            "8.0",
            "--potencia-irrigacao-cv",
            "30",
            "--horas-irrigacao-dia",
            "10",
            "--json",
        ],
    )
    assert res_json.exit_code == 0, res_json.output
    data = json.loads(res_json.output)
    mods = {op["modulo"] for op in data["modulos_complementares_v2"]}
    assert {"contratos-agrarios", "renegociacao-credito", "energia-irrigacao"}.issubset(mods)


def test_cli_funrural_exact_decimal_human_and_json() -> None:
    runner = CliRunner()
    args = [
        "funrural",
        "--perfil",
        "pf_contribuinte_individual",
        "--receita-anual",
        "1000000.01",
        "--folha-anual",
        "60000.00",
        "--pct-jan-fev",
        "25.50",
        "--params-version",
        "2027-01",
    ]
    res_human = runner.invoke(cli_main, args)
    assert res_human.exit_code == 0, res_human.output
    assert "FUNRURAL 2027" in res_human.output
    assert "PROVISÓRIO" in res_human.output

    res_json = runner.invoke(cli_main, [*args, "--json"])
    assert res_json.exit_code == 0, res_json.output
    data = json.loads(res_json.output)
    direct = calcular_funrural(
        FunruralInput(
            perfil="pf_contribuinte_individual",
            receita_bruta_anual_brl=Decimal("1000000.01"),
            folha_salarial_anual_brl=Decimal("60000.00"),
            percentual_receita_jan_fev_pct=Decimal("25.50"),
        ),
        version_or_date="2027-01",
    ).model_dump(mode="json")
    assert data == direct
    assert data["receita_jan_fev_brl"] == "255000.00"
    assert isinstance(data["comercializacao_total_brl"], str)


def test_cli_reforma_rural_credito_safra_terra_itr() -> None:
    runner = CliRunner()

    # reforma-rural
    res_ref_h = runner.invoke(
        cli_main,
        [
            "reforma-rural",
            "--receita-anual",
            "1800000.00",
            "--pct-b2b",
            "80",
            "--valor-operacao-cp",
            "100000.00",
            "--params-version",
            "2027-01",
        ],
    )
    assert res_ref_h.exit_code == 0, res_ref_h.output
    assert "Reforma Tributária" in res_ref_h.output
    res_ref_j = runner.invoke(
        cli_main,
        [
            "reforma-rural",
            "--receita-anual",
            "1800000.00",
            "--pct-b2b",
            "80",
            "--valor-operacao-cp",
            "100000.00",
            "--params-version",
            "2027-01",
            "--json",
        ],
    )
    assert res_ref_j.exit_code == 0, res_ref_j.output
    ref_data = json.loads(res_ref_j.output)
    assert ref_data["enquadramento"] == "nao_contribuinte"
    assert isinstance(ref_data["credito_presumido_operacao_brl"], str)

    # credito-safra
    cs_args = [
        "credito-safra",
        "--code-muni",
        IBGE_QUIXADA_CE,
        "--area-ha",
        "15",
        "--renda-bruta-anual",
        "45000.00",
        "--pct-renda-agro",
        "90",
        "--caf-ativo",
        "--car-validado",
        "--valor-financiado",
        "20000.00",
        "--sistema",
        "price",
        "--prazo-meses",
        "12",
        "--carencia-meses",
        "2",
        "--gs-area-plantada-ha",
        "2",
        "--gs-renda-mensal",
        "1500.00",
        "--gs-cultura",
        "milho",
        "--params-version",
        "2027-01",
    ]
    res_cs_h = runner.invoke(cli_main, cs_args)
    assert res_cs_h.exit_code == 0, res_cs_h.output
    assert "Plano Safra" in res_cs_h.output
    res_cs_j = runner.invoke(cli_main, [*cs_args, "--json"])
    assert res_cs_j.exit_code == 0, res_cs_j.output
    cs_data = json.loads(res_cs_j.output)
    assert cs_data["enquadramento_plano_safra"] == "pronaf"
    assert cs_data["garantia_safra"]["elegivel"] is True
    assert isinstance(cs_data["simulacao"]["total_pago_brl"], str)

    # terra-itr
    itr_args = [
        "terra-itr",
        "--code-muni",
        IBGE_SORRISO_MT,
        "--area-ha",
        "1000",
        "--vtn-total",
        "10000000.00",
        "--area-app-rl",
        "350",
        "--area-utilizada",
        "600",
        "--params-version",
        "2027-01",
    ]
    res_itr_h = runner.invoke(cli_main, itr_args)
    assert res_itr_h.exit_code == 0, res_itr_h.output
    assert "Sorriso" in res_itr_h.output
    res_itr_j = runner.invoke(cli_main, [*itr_args, "--json"])
    assert res_itr_j.exit_code == 0, res_itr_j.output
    itr_data = json.loads(res_itr_j.output)
    assert itr_data["municipio"]["code_muni"] == int(IBGE_SORRISO_MT)
    assert Decimal(itr_data["itr_devido_brl"]) > Decimal("0")


def test_cli_zarc_missing_shard_and_real_shard(tmp_path: Path) -> None:
    runner = CliRunner()
    res_missing = runner.invoke(
        cli_main,
        ["zarc", "--code-muni", IBGE_SORRISO_MT, "--zarc-dir", str(tmp_path), "--json"],
    )
    assert res_missing.exit_code == 0, res_missing.output
    missing_data = json.loads(res_missing.output)
    assert missing_data["status"] == "shard_indisponivel"

    if WEB_ZARC_DIR.is_dir():
        res_ok_h = runner.invoke(
            cli_main,
            [
                "zarc",
                "--code-muni",
                IBGE_SORRISO_MT,
                "--cultura",
                "soja",
                "--zarc-dir",
                str(WEB_ZARC_DIR),
            ],
        )
        assert res_ok_h.exit_code == 0, res_ok_h.output
        assert "ZARC" in res_ok_h.output

        res_ok_j = runner.invoke(
            cli_main,
            [
                "zarc",
                "--code-muni",
                IBGE_SORRISO_MT,
                "--cultura",
                "soja",
                "--zarc-dir",
                str(WEB_ZARC_DIR),
                "--json",
            ],
        )
        assert res_ok_j.exit_code == 0, res_ok_j.output
        ok_data = json.loads(res_ok_j.output)
        assert ok_data["status"] == "ok"
        assert ok_data["total_janelas"] > 0


def test_cli_dados_status_and_baixar(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()

    # Estado inicial sem shards
    res_st_h = runner.invoke(cli_main, ["dados", "status", "--cache-dir", str(cache_dir)])
    assert res_st_h.exit_code == 0, res_st_h.output
    assert "5573 municípios" in res_st_h.output
    assert "SHA-256: OK" in res_st_h.output

    res_st_j = runner.invoke(cli_main, ["dados", "status", "--cache-dir", str(cache_dir), "--json"])
    assert res_st_j.exit_code == 0, res_st_j.output
    st = json.loads(res_st_j.output)
    assert st["municipios_agro"]["sha256_ok"] is True
    assert st["municipios_agro"]["row_count"] == 5573
    assert {item["version"] for item in st["parametros_toml"]} >= {"2026-12", "2027-01"}
    assert st["zarc"]["cached_ufs"] == 0

    # Shard corrompido detectado sem rede
    bad_shard = cache_dir / "zarc-DF.json.gz"
    bad_shard.write_bytes(b"corrupted")
    res_bad = runner.invoke(cli_main, ["dados", "status", "--cache-dir", str(cache_dir), "--json"])
    assert res_bad.exit_code == 0, res_bad.output
    bad_st = json.loads(res_bad.output)
    df_entry = next(item for item in bad_st["zarc"]["ufs"] if item["uf"] == "DF")
    assert df_entry["cached"] is True
    assert df_entry["sha256_ok"] is False

    # Shard válido (se disponível em web/data/zarc)
    if (WEB_ZARC_DIR / "zarc-DF.json.gz").is_file():
        shutil.copy2(WEB_ZARC_DIR / "zarc-DF.json.gz", bad_shard)
        res_good = runner.invoke(
            cli_main, ["dados", "status", "--cache-dir", str(cache_dir), "--json"]
        )
        assert res_good.exit_code == 0, res_good.output
        good_st = json.loads(res_good.output)
        df_entry = next(item for item in good_st["zarc"]["ufs"] if item["uf"] == "DF")
        assert df_entry["sha256_ok"] is True

    # dados baixar sem --uf nem --all
    res_empty = runner.invoke(cli_main, ["dados", "baixar", "--cache-dir", str(cache_dir)])
    assert res_empty.exit_code == 2

    # dados baixar respeita CAMPO_BR_OFFLINE=1 (sem rede!)
    monkeypatch.setenv("CAMPO_BR_OFFLINE", "1")
    empty_cache = tmp_path / "empty_cache"
    res_off = runner.invoke(
        cli_main, ["dados", "baixar", "--uf", "SP", "--cache-dir", str(empty_cache)]
    )
    assert res_off.exit_code == 2
    assert "offline" in res_off.output.lower()
    monkeypatch.delenv("CAMPO_BR_OFFLINE", raising=False)

    # dados baixar mockado (zero rede)
    captured: dict[str, Any] = {}

    def _fake_download(
        ufs: list[str],
        *,
        cache_dir: Path | None = None,
        local_dir: Path | None = None,
    ) -> dict[str, Path]:
        captured["ufs"] = list(ufs)
        return {uf: (cache_dir or tmp_path) / f"zarc-{uf}.json.gz" for uf in ufs}

    monkeypatch.setattr("campo_br.cli.download_zarc_ufs", _fake_download)
    res_mock = runner.invoke(
        cli_main,
        ["dados", "baixar", "--uf", "SP", "--uf", "PR", "--cache-dir", str(cache_dir), "--json"],
    )
    assert res_mock.exit_code == 0, res_mock.output
    assert captured["ufs"] == ["SP", "PR"]
    mock_data = json.loads(res_mock.output)
    assert mock_data["total"] == 2
    assert set(mock_data["shards"]) == {"SP", "PR"}

    res_all = runner.invoke(cli_main, ["dados", "baixar", "--all", "--cache-dir", str(cache_dir)])
    assert res_all.exit_code == 0, res_all.output
    assert len(captured["ufs"]) == 27


def test_cli_serve_invokes_stdio(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {"count": 0}
    monkeypatch.setattr(
        "campo_br.cli.run_stdio",
        lambda: called.__setitem__("count", called["count"] + 1),
    )
    runner = CliRunner()
    res = runner.invoke(cli_main, ["serve"])
    assert res.exit_code == 0
    assert called["count"] == 1


def test_cli_zero_pii_and_error_hygiene() -> None:
    runner = CliRunner()

    # CPF em campo textual não é ecoado nem gera traceback
    res_cpf = runner.invoke(
        cli_main, ["zarc", "--code-muni", IBGE_SAO_PAULO, "--cultura", FAKE_CPF]
    )
    assert res_cpf.exit_code == 2
    assert FAKE_CPF not in res_cpf.output
    assert "Traceback" not in res_cpf.output

    # CAR em campo textual não é ecoado
    res_car = runner.invoke(
        cli_main, ["zarc", "--code-muni", IBGE_SAO_PAULO, "--cultura", FAKE_CAR]
    )
    assert res_car.exit_code == 2
    assert FAKE_CAR not in res_car.output
    assert "Traceback" not in res_car.output

    # Município inexistente
    res_ibge = runner.invoke(
        cli_main, ["terra-itr", "--code-muni", IBGE_INEXISTENTE, "--area-ha", "10"]
    )
    assert res_ibge.exit_code == 2
    assert "Traceback" not in res_ibge.output

    # Decimal inválido
    res_dec = runner.invoke(
        cli_main,
        ["funrural", "--perfil", "pj_rural", "--receita-anual", "abc"],
    )
    assert res_dec.exit_code == 2
    assert "Traceback" not in res_dec.output


# ---------------------------------------------------------------------------
# Servidor MCP v2 (26 tools, 7 prompts, 6 resources)
# ---------------------------------------------------------------------------


def test_mcp_annotations_prompts_and_resources_catalog() -> None:
    async def _run() -> None:
        server = create_mcp_server()
        tools = await server.list_tools()
        assert len(tools) == 26
        assert tuple(t.name for t in tools) == MCP_TOOL_NAMES
        for tool in tools:
            assert tool.annotations is not None
            assert tool.annotations.read_only_hint is True
            assert tool.annotations.destructive_hint is False
            assert tool.annotations.idempotent_hint is True
            assert tool.annotations.open_world_hint is False
            assert tool.input_schema.get("additionalProperties") is False

        prompts = await server.list_prompts()
        assert len(prompts) == 7
        assert tuple(p.name for p in prompts) == MCP_PROMPT_NAMES

        resources = await server.list_resources()
        assert len(resources) == 6
        assert tuple(str(r.uri) for r in resources) == MCP_RESOURCE_URIS

    asyncio.run(_run())


def test_mcp_invoke_all_tools_end_to_end(tmp_path: Path) -> None:
    zarc_dir = WEB_ZARC_DIR if WEB_ZARC_DIR.is_dir() else tmp_path

    async def _run() -> None:
        server = create_mcp_server(zarc_local_dir=zarc_dir)

        # 1. raio_x_produtor
        r1 = _parse_mcp_tool_json(
            await server.call_tool(
                "raio_x_produtor",
                {
                    "entrada": {
                        "code_muni": IBGE_QUIXADA_CE,
                        "area_total_ha": "20",
                        "receita_bruta_anual_brl": "55000.00",
                        "perfil_produtor": "pf_familiar_caf",
                        "params_version": "2027-01",
                    }
                },
            )
        )
        assert r1["trilha_recomendada"] == "familiar"
        assert r1["versao_parametros"] == "2027-01"
        assert isinstance(r1["funrural"]["comercializacao_total_brl"], str)

        # 2. consultar_zarc
        r2 = _parse_mcp_tool_json(
            await server.call_tool(
                "consultar_zarc",
                {
                    "entrada": {
                        "code_muni": IBGE_SORRISO_MT,
                        "cultura": "soja",
                    }
                },
            )
        )
        expected_status = "ok" if WEB_ZARC_DIR.is_dir() else "shard_indisponivel"
        assert r2["status"] == expected_status
        assert r2["clima_online"]["status"] == "desabilitado"

        # 3. comparar_funrural (Decimal exato via string!)
        r3 = _parse_mcp_tool_json(
            await server.call_tool(
                "comparar_funrural",
                {
                    "entrada": {
                        "perfil": "pf_contribuinte_individual",
                        "receita_bruta_anual_brl": "1000000.01",
                        "folha_salarial_anual_brl": "60000.00",
                        "percentual_receita_jan_fev_pct": "25.50",
                    },
                    "data_referencia": "2027-01",
                },
            )
        )
        assert r3["ano_referencia"] == 2027
        assert r3["receita_jan_fev_brl"] == "255000.00"
        assert r3["aliquota_mar_dez_provisoria"] is True

        # 4. simular_reforma_rural
        r4 = _parse_mcp_tool_json(
            await server.call_tool(
                "simular_reforma_rural",
                {
                    "entrada": {
                        "tipo_pessoa": "pf",
                        "receita_bruta_anual_brl": "1800000.00",
                        "percentual_vendas_b2b_coop_pct": "80",
                        "valor_operacao_credito_presumido_brl": "100000.00",
                    },
                    "data_referencia": "2027-01",
                },
            )
        )
        assert r4["enquadramento"] == "nao_contribuinte"
        assert isinstance(r4["credito_presumido_operacao_brl"], str)

        # 5. simular_credito_safra
        r5 = _parse_mcp_tool_json(
            await server.call_tool(
                "simular_credito_safra",
                {
                    "entrada": {
                        "code_muni": IBGE_QUIXADA_CE,
                        "area_total_ha": "15",
                        "renda_bruta_anual_brl": "45000.00",
                        "pct_renda_agropecuaria": "90",
                        "possui_caf_ativo": True,
                        "possui_car_validado": True,
                        "valor_financiado_brl": "20000.00",
                        "sistema_amortizacao": "sac",
                        "prazo_total_meses": 12,
                        "carencia_meses": 2,
                        "area_plantada_garantia_safra_ha": "2",
                        "renda_familiar_mensal_brl": "1500.00",
                        "cultura_garantia_safra": "milho",
                    },
                    "data_referencia": "2027-01",
                },
            )
        )
        assert r5["enquadramento_plano_safra"] == "pronaf"
        assert r5["garantia_safra"]["elegivel"] is True

        # 6. calcular_terra_itr (valida ausência de shadowing!)
        r6 = _parse_mcp_tool_json(
            await server.call_tool(
                "calcular_terra_itr",
                {
                    "entrada": {
                        "code_muni": IBGE_SORRISO_MT,
                        "area_total_ha": "1000",
                        "vtn_total_brl": "10000000.00",
                        "area_app_rl_protegida_ha": "350",
                        "area_utilizada_ha": "600",
                    },
                    "data_referencia": "2027-01",
                },
            )
        )
        assert r6["municipio"]["code_muni"] == int(IBGE_SORRISO_MT)
        assert Decimal(r6["itr_devido_brl"]) > Decimal("0")

        # 7. consultar_municipio_agro (direta e busca por nome/UF)
        r7_direct = _parse_mcp_tool_json(
            await server.call_tool(
                "consultar_municipio_agro",
                {"entrada": {"code_muni": IBGE_SORRISO_MT}},
            )
        )
        assert r7_direct["total"] == 1
        assert r7_direct["resultados"][0]["uf"] == "MT"

        r7_search = _parse_mcp_tool_json(
            await server.call_tool(
                "consultar_municipio_agro",
                {"entrada": {"query": "ribeirao preto", "uf": "SP", "limit": 5}},
            )
        )
        assert r7_search["total"] >= 1
        assert any(item["name"] == "Ribeirão Preto" for item in r7_search["resultados"])

        # 8. listar_culturas_zarc_municipio
        if WEB_ZARC_DIR.is_dir():
            r8 = _parse_mcp_tool_json(
                await server.call_tool(
                    "listar_culturas_zarc_municipio",
                    {"entrada": {"code_muni": IBGE_SORRISO_MT}},
                )
            )
            assert r8["total_culturas"] > 0
            assert "Soja" in r8["culturas"] or any("soja" in c.lower() for c in r8["culturas"])
        else:
            with pytest.raises(ToolError, match="campo-br dados baixar"):
                await server.call_tool(
                    "listar_culturas_zarc_municipio",
                    {"entrada": {"code_muni": IBGE_SORRISO_MT}},
                )

        # 9. consultar_cultivares_zarc (manifesto honesto aguardando_coleta)
        r9 = _parse_mcp_tool_json(
            await server.call_tool(
                "consultar_cultivares_zarc",
                {"entrada": {"cultura": "soja", "uf": "MT"}},
            )
        )
        assert r9["status"] == "aguardando_coleta"
        assert r9["total"] == 0
        assert r9["cultivares"] == []

    asyncio.run(_run())


def test_mcp_error_cases_and_zero_pii_no_echo(tmp_path: Path) -> None:
    async def _run() -> None:
        server = create_mcp_server(zarc_local_dir=tmp_path)

        # Município inexistente
        with pytest.raises(ToolError):
            await server.call_tool(
                "calcular_terra_itr",
                {"entrada": {"code_muni": IBGE_INEXISTENTE, "area_total_ha": "50"}},
            )
        with pytest.raises(ToolError):
            await server.call_tool(
                "consultar_municipio_agro",
                {"entrada": {"code_muni": IBGE_INEXISTENTE}},
            )

        # Chave proibida CPF
        with pytest.raises(ToolError) as exc_cpf_key:
            await server.call_tool(
                "calcular_terra_itr",
                {
                    "entrada": {
                        "code_muni": IBGE_SAO_PAULO,
                        "area_total_ha": "50",
                        "cpf": FAKE_CPF,
                    }
                },
            )
        assert FAKE_CPF not in str(exc_cpf_key.value)

        # PII em texto livre (CAR e CPF)
        with pytest.raises(ToolError) as exc_car_txt:
            await server.call_tool(
                "consultar_municipio_agro",
                {"entrada": {"query": FAKE_CAR}},
            )
        assert FAKE_CAR not in str(exc_car_txt.value)

        with pytest.raises(ToolError) as exc_ref_pii:
            await server.call_tool(
                "comparar_funrural",
                {
                    "entrada": {
                        "perfil": "pf_contribuinte_individual",
                        "receita_bruta_anual_brl": "100000",
                    },
                    "data_referencia": FAKE_CPF,
                },
            )
        assert FAKE_CPF not in str(exc_ref_pii.value)

        # Consulta online explicitamente recusada para garantir openWorldHint=False
        with pytest.raises(ToolError, match="openWorldHint=false"):
            await server.call_tool(
                "consultar_zarc",
                {"entrada": {"code_muni": IBGE_SORRISO_MT, "incluir_clima_online": True}},
            )
        with pytest.raises(ToolError, match="openWorldHint=false"):
            await server.call_tool(
                "raio_x_produtor",
                {
                    "entrada": {
                        "code_muni": IBGE_SORRISO_MT,
                        "area_total_ha": "100",
                        "receita_bruta_anual_brl": "100000",
                        "perfil_produtor": "pf_produtor",
                        "incluir_clima_online": True,
                    }
                },
            )

        # Shard ausente em listar_culturas_zarc_municipio
        with pytest.raises(ToolError, match="campo-br dados baixar --uf MT"):
            await server.call_tool(
                "listar_culturas_zarc_municipio",
                {"entrada": {"code_muni": IBGE_SORRISO_MT}},
            )

        # Float rejeitado em favor de string decimal exata
        with pytest.raises(ToolError):
            await server.call_tool(
                "comparar_funrural",
                {
                    "entrada": {
                        "perfil": "pf_contribuinte_individual",
                        "receita_bruta_anual_brl": 100000.55,
                    }
                },
            )

    asyncio.run(_run())


def test_mcp_prompts_and_resources_end_to_end() -> None:
    async def _run() -> None:
        server = create_mcp_server()

        # 7 prompts
        for prompt_name, args in (
            ("planejar_safra_familiar", {"code_muni": IBGE_QUIXADA_CE}),
            ("comparar_funrural_2027", {"perfil": "pj_rural"}),
            ("avaliar_reforma_tributaria_rural", {"tipo_pessoa": "pf"}),
            ("checar_zarc_e_risco_climatico", {"code_muni": IBGE_SORRISO_MT}),
            ("auditoria-contrato-agrario", {"cota_parte_pct": "35"}),
            ("planejamento-pf-vs-pj-2027", {"receita_bruta_anual_brl": "3000000"}),
            ("conferencia-romaneio-safra", {"cultura": "soja"}),
        ):
            res = await server.get_prompt(prompt_name, args)
            assert isinstance(res, GetPromptResult)
            assert len(res.messages) == 1
            msg_content = res.messages[0].content
            assert isinstance(msg_content, TextContent)
            text = msg_content.text
            assert "PII" in text
            assert "NUNCA peça" in text
            assert "Aviso obrigatório" in text

        # Rejeição Zero-PII em prompt sem ecoar PII (MCPError INVALID_PARAMS)
        with pytest.raises(MCPError) as exc_prompt:
            await server.get_prompt("planejar_safra_familiar", {"cultura_principal": FAKE_CPF})
        assert exc_prompt.value.code == INVALID_PARAMS
        assert "Zero-PII" in str(exc_prompt.value)
        assert FAKE_CPF not in str(exc_prompt.value)

        with pytest.raises(MCPError) as exc_prompt_v2:
            await server.get_prompt("conferencia-romaneio-safra", {"cultura": FAKE_CPF})
        assert exc_prompt_v2.value.code == INVALID_PARAMS
        assert FAKE_CPF not in str(exc_prompt_v2.value)

        # 5 resources (parametros, zarc, sisser, vtn, glossario)
        params_payload = _parse_resource_text(
            await server.read_resource("campo://parametros/vigentes")
        )
        assert "2026-12" in params_payload["versoes_disponiveis"]
        assert "2027-01" in params_payload["versoes_disponiveis"]
        assert "parametros_ativos" in params_payload
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", params_payload["data_consulta"])

        zarc_payload = _parse_resource_text(await server.read_resource("campo://zarc/manifesto"))
        assert zarc_payload["resumo"]["total_ufs"] == 27
        assert len(zarc_payload["manifesto"]["ufs"]) == 27

        # 6 resources (parametros, zarc, sisser, sicor, vtn, glossario)
        from campo_br.catalog.sicor import get_sicor_manifest
        from campo_br.catalog.sisser import get_sisser_manifest
        from campo_br.catalog.vtn import get_vtn_manifest

        sisser_payload = _parse_resource_text(
            await server.read_resource("campo://sisser/manifesto")
        )
        assert sisser_payload["manifesto"] == get_sisser_manifest().model_dump(mode="json")
        assert sisser_payload["manifesto"]["status"] == "ok"
        assert "aviso_legal" in sisser_payload

        sicor_payload = _parse_resource_text(await server.read_resource("campo://sicor/manifesto"))
        assert sicor_payload["manifesto"] == get_sicor_manifest().model_dump(mode="json")
        assert sicor_payload["manifesto"]["status"] == "aguardando_coleta"
        assert "aviso_sicor" in sicor_payload
        assert "aviso_legal" in sicor_payload

        vtn_payload = _parse_resource_text(await server.read_resource("campo://vtn/manifesto"))
        assert vtn_payload["manifesto"] == get_vtn_manifest().model_dump(mode="json")
        assert vtn_payload["manifesto"]["status"] == "ok"
        assert "aviso_vtn" in vtn_payload
        assert "aviso_legal" in vtn_payload

        glossario_payload = _parse_resource_text(await server.read_resource("campo://glossario"))
        assert glossario_payload["total_termos"] >= 19
        assert "aviso_legal" in glossario_payload
        gloss_text = " ".join(
            f"{item['termo']} {item['definicao']}" for item in glossario_payload["termos"]
        )
        for required_term in (
            "Módulo Fiscal",
            "Pequena Gleba",
            "Reserva Legal",
            "VTN / VTNt",
            "Grau de Utilização",
            "FUNRURAL",
            "Segurado Especial",
            "SENAR",
            "RAT / FAP",
            "LC nº 214/2025",
            "Crédito Presumido",
            "CNPJ Técnico",
            "PRONAF",
            "PRONAMP",
            "PROAGRO",
            "SICOR / BCB",
            "Garantia-Safra",
            "ZARC",
            "AD1-AD6",
            "S2iD",
            "AdaptaBrasil",
        ):
            assert required_term in gloss_text

    asyncio.run(_run())


def test_mcp_status_dados_campo_no_host_paths(tmp_path: Path) -> None:
    async def _run() -> None:
        server = create_mcp_server(zarc_cache_dir=tmp_path, zarc_local_dir=tmp_path)
        payload = _parse_mcp_tool_json(await server.call_tool("status_dados_campo", {}))
        assert payload["municipios_agro"]["sha256_ok"] is True
        assert payload["municipios_agro"]["row_count"] == 5573
        assert {item["version"] for item in payload["parametros_toml"]} >= {"2026-12", "2027-01"}
        assert "cache_dir" not in payload["zarc"]
        assert "local_dir" not in payload["zarc"]
        assert "sicor" in payload
        assert payload["sicor"]["status"] == "aguardando_coleta"
        assert payload["sicor"]["safra_credito"] == "2025/2026"
        assert str(tmp_path) not in json.dumps(payload)
        assert "aviso_legal" in payload

    asyncio.run(_run())


def test_click_pii_error_redaction_and_non_regex_scrubbing() -> None:
    runner = CliRunner()
    secret_name = "Joao da Silva"
    secret_farm = "Fazenda Boa Vista"

    for args in (
        ["funrural", "--perfil", FAKE_CPF, "--receita-anual", "100"],
        [
            "funrural",
            "--perfil",
            "pf_contribuinte_individual",
            "--receita-anual",
            "100",
            "--ano-referencia",
            FAKE_CPF,
        ],
        [
            "raio-x",
            "--code-muni",
            IBGE_SAO_PAULO,
            "--area-ha",
            "10",
            "--receita-anual",
            "100",
            "--perfil",
            FAKE_CPF,
        ],
        [
            "credito-safra",
            "--code-muni",
            IBGE_SAO_PAULO,
            "--area-ha",
            "10",
            "--renda-bruta-anual",
            "100",
            "--pct-renda-agro",
            "100",
            "--prazo-meses",
            FAKE_CPF,
        ],
        ["reforma-rural", "--receita-anual", "100", "--tipo-pessoa", FAKE_CPF],
        ["funrural", "--cpf", FAKE_CPF],
        ["zarc", "--code-muni", IBGE_SAO_PAULO, "--data-referencia", secret_name],
        [
            "funrural",
            "--perfil",
            "pj_rural",
            "--receita-anual",
            "100",
            "--params-version",
            secret_farm,
        ],
        ["dados", "baixar", "--uf", secret_name],
        ["terra-itr", "--code-muni", secret_name, "--area-ha", "10"],
        ["zarc", "--code-muni", IBGE_SAO_PAULO, "--cultura", "soja\x00"],
    ):
        res = runner.invoke(cli_main, args)
        assert res.exit_code == 2, f"Expected exit 2 for {args}, got {res.exit_code}: {res.output}"
        assert FAKE_CPF not in res.output
        assert secret_name not in res.output
        assert secret_farm not in res.output
        assert "--cpf" not in res.output
        assert "Traceback" not in res.output


def test_mcp_top_level_extra_forbid_all_tools(tmp_path: Path) -> None:
    async def _run() -> None:
        server = create_mcp_server(zarc_local_dir=tmp_path)
        valid_entries: dict[str, dict[str, Any]] = {
            "raio_x_produtor": {
                "entrada": {
                    "code_muni": IBGE_QUIXADA_CE,
                    "area_total_ha": "20",
                    "receita_bruta_anual_brl": "50000",
                    "perfil_produtor": "pf_familiar_caf",
                }
            },
            "consultar_zarc": {"entrada": {"code_muni": IBGE_SORRISO_MT}},
            "comparar_funrural": {
                "entrada": {
                    "perfil": "pj_rural",
                    "receita_bruta_anual_brl": "100000",
                }
            },
            "simular_reforma_rural": {"entrada": {"receita_bruta_anual_brl": "100000"}},
            "simular_credito_safra": {
                "entrada": {
                    "code_muni": IBGE_QUIXADA_CE,
                    "area_total_ha": "15",
                    "renda_bruta_anual_brl": "40000",
                    "pct_renda_agropecuaria": "100",
                }
            },
            "calcular_terra_itr": {
                "entrada": {"code_muni": IBGE_SORRISO_MT, "area_total_ha": "100"}
            },
            "simular_irpf_lcdpr": {
                "entrada": {
                    "receita_bruta_anual": "500000.00",
                    "despesas_custeio_investimento": "300000.00",
                }
            },
            "gerar_calendario_campo": {
                "entrada": {
                    "ano_calendario": 2027,
                    "perfil_produtor": "pf_contribuinte",
                }
            },
            "avaliar_segurado_especial": {
                "entrada": {
                    "codigo_ibge": IBGE_QUIXADA_CE,
                    "area_total_ha": "50.00",
                    "pessoas_dia_eventual_ano": 60,
                    "dias_atividade_urbana_ano": 30,
                    "sexo": "F",
                    "idade_anos": 55,
                    "anos_atividade_rural": 15,
                }
            },
            "calcular_trabalho_rural": {
                "entrada": {
                    "tipo_atividade": "lavoura",
                    "salario_base_mensal": "2200.00",
                    "horas_noturnas_mes": "20",
                }
            },
            "simular_pnae_paa": {"entrada": {"perfil_fornecedor": "individual", "uf": "MG"}},
            "simular_pgpm_pgpaf": {
                "entrada": {
                    "uf": "CE",
                    "modalidade": "custeio",
                    "produto_pgpaf": "BANANA",
                    "valor_parcela_brl": "5000.00",
                }
            },
            "analisar_contrato_agrario": {
                "entrada": {"data_inicio": "2027-01-01"},
            },
            "comparar_pf_vs_pj_rural": {
                "entrada": {"receita_bruta_anual_brl": "5000000.00"},
            },
            "avaliar_renegociacao_credito": {
                "entrada": {
                    "code_muni": IBGE_QUIXADA_CE,
                    "saldo_devedor_brl": "200000.00",
                    "taxa_contratual_anual_pct": "8.00",
                }
            },
            "conferir_romaneio_graos": {
                "entrada": {
                    "cultura": "soja",
                    "peso_bruto_kg": "42000.00",
                    "tara_kg": "12000.00",
                    "umidade_pct": "18.50",
                }
            },
            "calcular_pecuaria": {
                "entrada": {
                    "code_muni": IBGE_SORRISO_MT,
                    "area_pastagem_ha": "400.00",
                    "vacas": 60,
                }
            },
            "calcular_campo_util": {
                "entrada": {
                    "conversao": {
                        "categoria": "area",
                        "valor": "1",
                        "unidade_origem": "alqueire_paulista",
                    }
                }
            },
            "simular_energia_irrigacao": {
                "entrada": {
                    "potencia_valor": "10",
                    "horas_diarias_totais": "8.50",
                }
            },
            "calcular_delta_t_clima": {
                "entrada": {
                    "temperatura_c": "25",
                    "umidade_relativa_pct": "60",
                    "vento_kmh": "6",
                }
            },
            "consultar_vtn_municipio": {"entrada": {"code_muni": IBGE_SORRISO_MT}},
            "consultar_sisser_municipio": {"entrada": {"code_muni": IBGE_SORRISO_MT}},
            "consultar_cultivares_zarc": {"entrada": {"cultura": "soja", "uf": "MT"}},
            "consultar_municipio_agro": {"entrada": {"code_muni": IBGE_SORRISO_MT}},
            "listar_culturas_zarc_municipio": {"entrada": {"code_muni": IBGE_SORRISO_MT}},
            "status_dados_campo": {},
        }
        assert tuple(valid_entries.keys()) == MCP_TOOL_NAMES
        for tool_name, base_args in valid_entries.items():
            req = CallToolRequestParams(name=tool_name, arguments={**base_args, "cpf": FAKE_CPF})
            wire_res = await server._handle_call_tool(None, req)  # type: ignore[arg-type]
            assert isinstance(wire_res, CallToolResult)
            assert wire_res.is_error is True
            err_text = wire_res.content[0].text  # type: ignore[union-attr]
            assert FAKE_CPF not in err_text

    asyncio.run(_run())


def test_mcp_non_regex_pii_path_scrub_and_edge_cases(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret_name = "Joao da Silva"
    secret_farm = "Fazenda Boa Vista"
    secret_path = "/home/secret/path/zarc-MT.json.gz"

    def _boom(*args: Any, **kwargs: Any) -> Any:
        raise ValueError(
            f"SHA-256 inválido para shard ZARC MT (local:{secret_path}): esperado aaa, obtido bbb."
        )

    monkeypatch.setattr("campo_br.mcp_server._consultar_zarc", _boom)

    async def _run() -> None:
        server = create_mcp_server(zarc_local_dir=tmp_path)

        # Caminho absoluto vazado por shard corrompido é omitido
        with pytest.raises(ToolError) as exc_path:
            await server.call_tool("consultar_zarc", {"entrada": {"code_muni": IBGE_SORRISO_MT}})
        assert secret_path not in str(exc_path.value)
        assert "SHA-256" in str(exc_path.value)

        # Nomes próprios não-regex não são ecoados em erros MCP
        with pytest.raises(ToolError) as exc_itr:
            await server.call_tool(
                "calcular_terra_itr",
                {
                    "entrada": {"code_muni": secret_name, "area_total_ha": "100"},
                    "data_referencia": secret_farm,
                },
            )
        assert secret_name not in str(exc_itr.value)
        assert secret_farm not in str(exc_itr.value)

        with pytest.raises(ToolError) as exc_rx:
            await server.call_tool(
                "raio_x_produtor",
                {
                    "entrada": {
                        "code_muni": IBGE_QUIXADA_CE,
                        "area_total_ha": "20",
                        "receita_bruta_anual_brl": "50000",
                        "perfil_produtor": "pf_familiar_caf",
                        "params_version": secret_farm,
                    }
                },
            )
        assert secret_farm not in str(exc_rx.value)

        # consultar_municipio_agro vazio
        with pytest.raises(ToolError, match="code_muni"):
            await server.call_tool("consultar_municipio_agro", {"entrada": {}})

        # Caractere de controle nulo em cultura
        with pytest.raises(ToolError, match="controle"):
            await server.call_tool(
                "consultar_zarc",
                {"entrada": {"code_muni": IBGE_SORRISO_MT, "cultura": "soja\x00"}},
            )

        # data_referencia inválida (não-regex) em comparar_funrural
        with pytest.raises(ToolError) as exc_ver:
            await server.call_tool(
                "comparar_funrural",
                {
                    "entrada": {"perfil": "pj_rural", "receita_bruta_anual_brl": "100000"},
                    "data_referencia": secret_name,
                },
            )
        assert secret_name not in str(exc_ver.value)
        assert "2026-12" in str(exc_ver.value)

    asyncio.run(_run())


def test_cli_mcp_raio_x_full_equality_and_extra_flags(tmp_path: Path) -> None:
    runner = CliRunner()
    cli_res = runner.invoke(
        cli_main,
        [
            "raio-x",
            "--code-muni",
            IBGE_QUIXADA_CE,
            "--area-ha",
            "20",
            "--receita-anual",
            "55000.00",
            "--perfil",
            "pf_familiar_caf",
            "--params-version",
            "2027-01",
            "--zarc-dir",
            str(tmp_path),
            "--json",
        ],
    )
    assert cli_res.exit_code == 0, cli_res.output
    cli_data = json.loads(cli_res.output)

    async def _call_mcp() -> dict[str, Any]:
        server = create_mcp_server(zarc_local_dir=tmp_path)
        return _parse_mcp_tool_json(
            await server.call_tool(
                "raio_x_produtor",
                {
                    "entrada": {
                        "code_muni": IBGE_QUIXADA_CE,
                        "area_total_ha": "20",
                        "receita_bruta_anual_brl": "55000.00",
                        "perfil_produtor": "pf_familiar_caf",
                        "params_version": "2027-01",
                    }
                },
            )
        )

    mcp_data = asyncio.run(_call_mcp())
    assert cli_data == mcp_data

    # reforma-rural --optar-regime-regular
    res_opt = runner.invoke(
        cli_main,
        [
            "reforma-rural",
            "--receita-anual",
            "1000000.00",
            "--optar-regime-regular",
            "--params-version",
            "2027-01",
            "--json",
        ],
    )
    assert res_opt.exit_code == 0, res_opt.output
    assert json.loads(res_opt.output)["enquadramento"] == "contribuinte_optante_voluntario"

    # credito-safra --praticas-sustentaveis, --sem-descontos-sustentaveis, --proagro-zarc
    res_cs = runner.invoke(
        cli_main,
        [
            "credito-safra",
            "--code-muni",
            IBGE_QUIXADA_CE,
            "--area-ha",
            "15",
            "--renda-bruta-anual",
            "45000.00",
            "--pct-renda-agro",
            "90",
            "--car-validado",
            "--praticas-sustentaveis",
            "--sem-descontos-sustentaveis",
            "--proagro-zarc",
            "sim",
            "--params-version",
            "2027-01",
            "--json",
        ],
    )
    assert res_cs.exit_code == 0, res_cs.output
    cs_data = json.loads(res_cs.output)
    assert Decimal(cs_data["simulacao"]["desconto_total_aplicado_pp"]) == Decimal("0")
    assert cs_data["proagro"]["enquadrado_zarc"] is True

    # dados status humano inclui aviso legal
    res_st = runner.invoke(cli_main, ["dados", "status", "--cache-dir", str(tmp_path)])
    assert res_st.exit_code == 0, res_st.output
    assert "Aviso:" in res_st.output


def test_cli_irpf_lcdpr_and_calendario_campo(tmp_path: Path) -> None:
    runner = CliRunner()
    res_irpf = runner.invoke(
        cli_main,
        [
            "irpf-lcdpr",
            "--receita-anual",
            "500000.00",
            "--despesas",
            "450000.00",
            "--json",
        ],
    )
    assert res_irpf.exit_code == 0, res_irpf.output
    data_irpf = json.loads(res_irpf.output)
    assert data_irpf["opcao_mais_vantajosa"] == "resultado_real"
    assert data_irpf["base_tributavel_real_brl"] == "50000.00"
    assert data_irpf["base_tributavel_arbitrada_brl"] == "100000.00"

    ics_file = tmp_path / "rural.ics"
    res_cal = runner.invoke(
        cli_main,
        [
            "calendario-campo",
            "--ano",
            "2027",
            "--perfil",
            "pf_contribuinte",
            "--receita-anual",
            "5000000.00",
            "--possui-empregados",
            "--garantia-safra",
            "--uf",
            "CE",
            "--ics-out",
            str(ics_file),
            "--json",
        ],
    )
    assert res_cal.exit_code == 0, res_cal.output
    data_cal = json.loads(res_cal.output)
    assert data_cal["total_eventos"] > 12
    assert ics_file.is_file()
    raw_bytes = ics_file.read_bytes()
    assert b"\r\n" in raw_bytes
    assert raw_bytes.decode("utf-8") == data_cal["ics_content"]

    # Protecao contra symlink em --ics-out
    symlink_target = tmp_path / "real.txt"
    symlink_target.write_text("preservar", encoding="utf-8")
    symlink_path = tmp_path / "link.ics"
    symlink_path.symlink_to(symlink_target)
    res_sym = runner.invoke(
        cli_main,
        ["calendario-campo", "--ics-out", str(symlink_path)],
    )
    assert res_sym.exit_code != 0
    assert symlink_target.read_text(encoding="utf-8") == "preservar"


def test_mcp_irpf_lcdpr_and_calendario_campo() -> None:
    async def _run() -> None:
        server = create_mcp_server()
        res_irpf = _parse_mcp_tool_json(
            await server.call_tool(
                "simular_irpf_lcdpr",
                {
                    "entrada": {
                        "receita_bruta_anual": "4800000.01",
                        "despesas_custeio_investimento": "1000000.00",
                    }
                },
            )
        )
        assert res_irpf["lcdpr_obrigatorio"] is True

        res_cal = _parse_mcp_tool_json(
            await server.call_tool(
                "gerar_calendario_campo",
                {
                    "entrada": {
                        "ano_calendario": 2027,
                        "perfil_produtor": "pf_contribuinte",
                        "uf": "MG",
                    }
                },
            )
        )
        assert res_cal["ics_content"].startswith("BEGIN:VCALENDAR\r\n")
        assert res_cal["total_eventos"] == len(res_cal["eventos"])

    asyncio.run(_run())


def test_cli_segurado_especial_and_trabalho_rural() -> None:
    runner = CliRunner()
    res_se = runner.invoke(
        cli_main,
        [
            "segurado-especial",
            "--codigo-ibge",
            IBGE_QUIXADA_CE,
            "--area-ha",
            "100.00",
            "--pessoas-dia-eventual",
            "120",
            "--dias-urbanos",
            "120",
            "--sexo",
            "F",
            "--idade",
            "55",
            "--anos-rural",
            "15",
            "--caf-ativa",
            "--json",
        ],
    )
    assert res_se.exit_code == 0, res_se.output
    data_se = json.loads(res_se.output)
    assert data_se["enquadrado"] is True
    assert data_se["elegivel_aposentadoria_rural"] is True

    res_se_txt = runner.invoke(
        cli_main,
        [
            "segurado-especial",
            "--codigo-ibge",
            IBGE_QUIXADA_CE,
            "--area-ha",
            "100.00",
            "--sexo",
            "F",
            "--idade",
            "55",
            "--anos-rural",
            "15",
        ],
    )
    assert res_se_txt.exit_code == 0, res_se_txt.output
    assert "1,50%" in res_se_txt.output

    res_tr = runner.invoke(
        cli_main,
        [
            "trabalho-rural",
            "--atividade",
            "pecuaria",
            "--salario-base",
            "2200.00",
            "--horas-noturnas",
            "40",
            "--contrato-safra",
            "--meses-safra",
            "5",
            "--desconto-moradia-pct",
            "20.00",
            "--desconto-alimentacao-pct",
            "25.00",
            "--versao-normativa",
            "2026-12",
            "--json",
        ],
    )
    assert res_tr.exit_code == 0, res_tr.output
    data_tr = json.loads(res_tr.output)
    assert data_tr["janela_noturna_label"] == "20h00 às 04h00"
    assert data_tr["total_adicional_noturno_mes"] == "100.00"
    assert data_tr["estimativa_safra"]["fgts_total_safra_brl"] == "920.00"

    res_tr_txt = runner.invoke(
        cli_main,
        [
            "trabalho-rural",
            "--atividade",
            "lavoura",
            "--salario-base",
            "2200.00",
            "--horas-noturnas",
            "10",
            "--desconto-moradia-pct",
            "20.00",
            "--versao-normativa",
            "2026-12",
        ],
    )
    assert res_tr_txt.exit_code == 0, res_tr_txt.output
    assert "25,00%" in res_tr_txt.output
    assert "20,00%" in res_tr_txt.output


def test_mcp_segurado_especial_and_trabalho_rural() -> None:
    async def _run() -> None:
        server = create_mcp_server()
        res_se = _parse_mcp_tool_json(
            await server.call_tool(
                "avaliar_segurado_especial",
                {
                    "entrada": {
                        "codigo_ibge": IBGE_QUIXADA_CE,
                        "area_total_ha": "240.0001",
                        "pessoas_dia_eventual_ano": 0,
                        "dias_atividade_urbana_ano": 0,
                        "sexo": "M",
                        "idade_anos": 60,
                        "anos_atividade_rural": 15,
                    }
                },
            )
        )
        assert res_se["dentro_limite_4_mf"] is False
        assert res_se["enquadrado"] is False

        res_tr = _parse_mcp_tool_json(
            await server.call_tool(
                "calcular_trabalho_rural",
                {
                    "entrada": {
                        "tipo_atividade": "lavoura",
                        "salario_base_mensal": "1000.00",
                        "horas_noturnas_mes": "10",
                        "contrato_safra": True,
                        "meses_safra": 3,
                        "versao_normativa": "2026-12",
                    }
                },
            )
        )
        assert res_tr["total_adicional_noturno_mes"] == "11.36"
        assert res_tr["estimativa_safra"]["meses_safra"] == 3

    asyncio.run(_run())


def test_cli_mcp_webmcp_pgpm_pgpaf() -> None:
    runner = CliRunner()
    res_json = runner.invoke(
        cli_main,
        [
            "pgpm-pgpaf",
            "--uf",
            "CE",
            "--modalidade",
            "custeio",
            "--produto-pgpaf",
            "BANANA",
            "--valor-parcela",
            "10000.00",
            "--proagro-mais",
            "2500.00",
            "--bonus-adimplencia",
            "500.00",
            "--produto-pgpm",
            "Soja",
            "--preco-recebido-pgpm",
            "70.00",
            "--quantidade-pgpm",
            "10",
            "--json",
        ],
    )
    assert res_json.exit_code == 0, res_json.output
    data = json.loads(res_json.output)
    assert data["pgpaf"]["bonus_estimado_brl"] == "3332.70"
    assert data["pgpm"]["valor_total_diferenca_brl"] == "-63.40"

    res_txt = runner.invoke(
        cli_main,
        [
            "pgpm-pgpaf",
            "--uf",
            "RN",
            "--modalidade",
            "investimento",
            "--cesta",
            "--valor-parcela",
            "5000.00",
        ],
    )
    assert res_txt.exit_code == 0, res_txt.output
    assert "0,67%" in res_txt.output
    assert "33,50" in res_txt.output

    async def _run_mcp() -> None:
        server = create_mcp_server()
        parsed = _parse_mcp_tool_json(
            await server.call_tool(
                "simular_pgpm_pgpaf",
                {
                    "entrada": {
                        "uf": "RN",
                        "modalidade": "investimento",
                        "usar_cesta_investimento": True,
                        "valor_parcela_brl": "5000.00",
                    }
                },
            )
        )
        assert parsed["pgpaf"]["bonus_pct_tabela"] == "0.67"
        assert parsed["pgpaf"]["bonus_estimado_brl"] == "33.50"

    asyncio.run(_run_mcp())

    # Smoke check de registro da tool WebMCP simular_pgpm_pgpaf
    import subprocess

    node = shutil.which("node")
    assert node is not None
    root = Path(__file__).resolve().parent.parent
    js_check = """
    import fs from "node:fs";
    import { registerCampoWebMcpTools } from "./web/js/webmcp.js";

    const registered = new Map();
    Object.defineProperty(globalThis, "navigator", {
      value: {
        modelContext: {
          registerTool: async (tool) => {
            registered.set(tool.name, tool);
          },
        },
      },
      configurable: true,
    });
    const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
    await registerCampoWebMcpTools(params, { byCode: new Map() });
    const tool = registered.get("simular_pgpm_pgpaf");
    if (!tool) throw new Error("simular_pgpm_pgpaf não registrada no WebMCP");
    const out = await tool.execute({
      uf: "CE",
      modalidade: "custeio",
      produto_pgpaf: "BANANA",
      valor_parcela_brl: "10000.00",
      reducao_proagro_mais_brl: "2500.00",
      reducao_bonus_adimplencia_brl: "500.00",
    });
    if (!out?.ok) throw new Error("WebMCP retornou ok=false");
    console.log(JSON.stringify({
      count: registered.size,
      bonus: out.resultado.pgpaf.bonus_estimado_brl,
    }));
    """
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_check],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(proc.stdout)
    assert info["count"] == 22
    assert info["bonus"] == "3332.70"


def test_cli_mcp_webmcp_contratos_agrarios(tmp_path: Path) -> None:
    runner = CliRunner()
    ics_path = tmp_path / "notif-parceria.ics"

    res_txt = runner.invoke(
        cli_main,
        [
            "contratos-agrarios",
            "--data-inicio",
            "2027-01-01",
            "--receita-anual",
            "200000,00",
            "--despesas-anuais",
            "50000,00",
            "--output-ics",
            str(ics_path),
        ],
    )
    assert res_txt.exit_code == 0, res_txt.output
    assert "Contratos Agrários" in res_txt.output
    assert "20,00%" in res_txt.output
    assert "só é válida se a parceria for REAL" in res_txt.output
    assert ics_path.is_file()
    assert "BEGIN:VCALENDAR" in ics_path.read_text(encoding="utf-8")

    sym_path = tmp_path / "link.ics"
    sym_path.symlink_to(ics_path)
    res_sym = runner.invoke(
        cli_main,
        [
            "contratos-agrarios",
            "--data-inicio",
            "2027-01-01",
            "--output-ics",
            str(sym_path),
        ],
    )
    assert res_sym.exit_code != 0
    assert "--output-ics" in res_sym.output

    res_json = runner.invoke(
        cli_main,
        [
            "contratos-agrarios",
            "--tipo-contrato",
            "arrendamento",
            "--atividade",
            "exploracao_florestal",
            "--data-inicio",
            "2027-01-01",
            "--valor-imovel-cadastral",
            "1000000.00",
            "--valor-arrendamento-anual",
            "180000.00",
            "--json",
        ],
    )
    assert res_json.exit_code == 0, res_json.output
    data = json.loads(res_json.output)
    assert data["prazo"]["prazo_minimo_anos"] == 7
    assert data["teto_arrendamento"]["excede_teto"] is True

    async def _run_mcp() -> None:
        server = create_mcp_server()
        res = await server.call_tool(
            "analisar_contrato_agrario",
            {
                "entrada": {
                    "data_inicio": "2027-01-01",
                    "modalidade_parceria": "terra_nua",
                    "cota_parte_pct": "25.00",
                }
            },
        )
        payload = _parse_mcp_tool_json(res)
        assert payload["teto_parceria"]["excede_teto"] is True
        assert payload["risco_falsa_parceria"]["nivel_risco"] == "medio"

    asyncio.run(_run_mcp())

    node = shutil.which("node")
    assert node is not None
    root = Path(__file__).resolve().parent.parent
    js_check = """
    import fs from "node:fs";
    import { registerCampoWebMcpTools } from "./web/js/webmcp.js";

    const registered = new Map();
    Object.defineProperty(globalThis, "navigator", {
      value: { modelContext: { registerTool: async (t) => registered.set(t.name, t) } },
      configurable: true,
    });
    const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
    await registerCampoWebMcpTools(params, { byCode: new Map() });
    const tool = registered.get("analisar_contrato_agrario");
    if (!tool) throw new Error("analisar_contrato_agrario não registrada no WebMCP");
    const out = await tool.execute({
      data_inicio: "2027-01-01",
      modalidade_parceria: "terra_nua",
      cota_parte_pct: "25.00",
    });
    if (!out?.ok) throw new Error("WebMCP retornou ok=false");
    console.log(JSON.stringify({
      count: registered.size,
      excede: out.resultado.teto_parceria.excede_teto,
      risco: out.resultado.risco_falsa_parceria.nivel_risco,
    }));
    """
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_check],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    info2 = json.loads(proc.stdout)
    assert info2["count"] == 22
    assert info2["excede"] is True
    assert info2["risco"] == "medio"


def test_cli_mcp_webmcp_pf_vs_pj_rural() -> None:
    runner = CliRunner()
    res_cli = runner.invoke(
        cli_main,
        [
            "pf-vs-pj-rural",
            "--receita",
            "6000000.00",
            "--despesas",
            "4200000.00",
            "--folha",
            "300000.00",
            "--insumos",
            "2500000.00",
            "--socios",
            "2",
            "--pro-labore-mensal",
            "5000.00",
            "--versao",
            "2027-01",
            "--json",
        ],
    )
    assert res_cli.exit_code == 0, res_cli.output
    data = json.loads(res_cli.output)
    assert data["versao_parametros"] == "2027-01"
    assert data["cenario_pj_lucro_presumido"]["receita_excedente_lc224_brl"] == "1000000.00"
    assert data["cenario_pj_lucro_presumido"]["base_irpj_brl"] == "488000.00"

    res_txt = runner.invoke(
        cli_main,
        ["pf-vs-pj-rural", "--receita", "6000000.00", "--despesas", "4200000.00"],
    )
    assert res_txt.exit_code == 0, res_txt.output
    assert "Comparador PF vs. PJ Rural" in res_txt.output
    assert "TRF3/STF" in res_txt.output

    async def _run_mcp() -> None:
        server = create_mcp_server()
        res = await server.call_tool(
            "comparar_pf_vs_pj_rural",
            {
                "entrada": {
                    "receita_bruta_anual_brl": "6000000.00",
                    "despesas_dedutiveis_anual_brl": "4200000.00",
                    "num_socios": 2,
                    "versao_normativa": "2027-01",
                }
            },
        )
        payload = _parse_mcp_tool_json(res)
        assert payload["cenario_pj_lucro_presumido"]["receita_excedente_lc224_brl"] == "1000000.00"
        assert payload["provisional"] is True

    asyncio.run(_run_mcp())

    node = shutil.which("node")
    assert node is not None
    root = Path(__file__).resolve().parent.parent
    js_check = """
    import fs from "node:fs";
    import { registerCampoWebMcpTools } from "./web/js/webmcp.js";

    const registered = new Map();
    Object.defineProperty(globalThis, "navigator", {
      value: { modelContext: { registerTool: async (t) => registered.set(t.name, t) } },
      configurable: true,
    });
    const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
    await registerCampoWebMcpTools(params, { byCode: new Map() });
    const tool = registered.get("comparar_pf_vs_pj_rural");
    if (!tool) throw new Error("comparar_pf_vs_pj_rural não registrada no WebMCP");
    const out = await tool.execute({
      receita_bruta_anual_brl: "6000000.00",
      despesas_dedutiveis_anual_brl: "4200000.00",
      num_socios: 2,
      versao_normativa: "2027-01",
    });
    if (!out?.ok) throw new Error("WebMCP retornou ok=false");
    console.log(JSON.stringify({
      count: registered.size,
      baseIrpj: out.resultado.cenario_pj_lucro_presumido.base_irpj_brl,
      excedente: out.resultado.cenario_pj_lucro_presumido.receita_excedente_lc224_brl,
    }));
    """
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_check],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(proc.stdout)
    assert info["count"] == 22
    assert info["baseIrpj"] == "488000.00"
    assert info["excedente"] == "1000000.00"


def test_cli_mcp_webmcp_renegociacao_credito() -> None:
    runner = CliRunner()
    res_json = runner.invoke(
        cli_main,
        [
            "renegociacao-credito",
            "--codigo-ibge",
            IBGE_QUIXADA_CE,
            "--saldo-devedor",
            "200000.00",
            "--valor-parcela",
            "50000.00",
            "--taxa-anual",
            "8.00",
            "--frustracao-safra",
            "--capacidade-futura",
            "--data-vencimento",
            "2027-03-15",
            "--data-protocolo",
            "2027-03-01",
            "--vinculado-zarc-proagro",
            "--versao",
            "2027-01",
            "--json",
        ],
    )
    assert res_json.exit_code == 0, res_json.output
    cli_payload = json.loads(res_json.output)
    assert cli_payload["status_enquadramento"] == "elegivel_com_requisitos"
    assert cli_payload["direito_subjetivo_sumula_298"] is True
    assert cli_payload["comparativo_inadimplencia"]["multa_atraso_brl"] == "1000.00"

    res_txt = runner.invoke(
        cli_main,
        [
            "renegociacao-credito",
            "--codigo-ibge",
            IBGE_QUIXADA_CE,
            "--saldo-devedor",
            "200000.00",
            "--taxa-anual",
            "8.00",
            "--frustracao-safra",
        ],
    )
    assert res_txt.exit_code == 0, res_txt.output
    assert "MCR 2-6-4" in res_txt.output
    assert "Súmula 298" in res_txt.output
    assert "15.577/2026" in res_txt.output

    async def _run_mcp() -> None:
        server = create_mcp_server()
        res = await server.call_tool(
            "avaliar_renegociacao_credito",
            {
                "entrada": {
                    "code_muni": int(IBGE_QUIXADA_CE),
                    "saldo_devedor_brl": "200000.00",
                    "valor_parcela_vencendo_brl": "50000.00",
                    "taxa_contratual_anual_pct": "8.00",
                    "frustracao_safra": True,
                    "capacidade_pagamento_futura": True,
                    "data_vencimento_parcela": "2027-03-15",
                    "data_protocolo_previsto": "2027-03-01",
                }
            },
        )
        payload = _parse_mcp_tool_json(res)
        assert payload["status_enquadramento"] == "elegivel_com_requisitos"
        assert payload["comparativo_inadimplencia"]["economia_estimada_12m_brl"] == "9000.00"

    asyncio.run(_run_mcp())

    node = shutil.which("node")
    assert node is not None
    root = Path(__file__).resolve().parent.parent
    from campo_br.catalog.municipios import get_municipio

    quixada_js = get_municipio(int(IBGE_QUIXADA_CE)).model_dump(mode="json")
    js_check = """
    import fs from "node:fs";
    import { registerCampoWebMcpTools } from "./web/js/webmcp.js";

    const registered = new Map();
    Object.defineProperty(globalThis, "navigator", {
      value: { modelContext: { registerTool: async (t) => registered.set(t.name, t) } },
      configurable: true,
    });
    const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
    const muni = JSON.parse(fs.readFileSync(0, "utf8"));
    const byCode = new Map([[muni.code_muni, muni]]);
    await registerCampoWebMcpTools(params, { byCode });
    const tool = registered.get("avaliar_renegociacao_credito");
    if (!tool) throw new Error("avaliar_renegociacao_credito não registrada no WebMCP");
    const out = await tool.execute({
      code_muni: 2311306,
      saldo_devedor_brl: "200000.00",
      valor_parcela_vencendo_brl: "50000.00",
      taxa_contratual_anual_pct: "8.00",
      frustracao_safra: true,
      capacidade_pagamento_futura: true,
      data_vencimento_parcela: "2027-03-15",
      data_protocolo_previsto: "2027-03-01",
      versao_parametros: "2027-01",
    });
    if (!out?.ok) throw new Error("WebMCP retornou ok=false");
    console.log(JSON.stringify({
      count: registered.size,
      status: out.resultado.status_enquadramento,
      economia: out.resultado.comparativo_inadimplencia.economia_estimada_12m_brl,
    }));
    """
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_check],
        input=json.dumps(quixada_js),
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(proc.stdout)
    assert info["count"] == 22
    assert info["status"] == "elegivel_com_requisitos"
    assert info["economia"] == "9000.00"


def test_cli_mcp_webmcp_romaneio_graos() -> None:
    runner = CliRunner()
    res_json = runner.invoke(
        cli_main,
        [
            "romaneio-graos",
            "--cultura",
            "soja",
            "--peso-bruto",
            "42000.00",
            "--tara",
            "12000.00",
            "--umidade",
            "18.50",
            "--impureza",
            "2.20",
            "--avariados",
            "9.00",
            "--preco-saca",
            "130.00",
            "--peso-romaneio",
            "27650.00",
            "--competencia",
            "2026-12",
            "--json",
        ],
    )
    assert res_json.exit_code == 0, res_json.output
    data = json.loads(res_json.output)
    assert data["peso_liquido_kg"] == "27808.18"
    assert data["conferencia"]["status_conferencia"] == "desconto_maior_no_romaneio"

    res_txt = runner.invoke(
        cli_main,
        [
            "romaneio-graos",
            "--cultura",
            "soja",
            "--peso-bruto",
            "42000.00",
            "--tara",
            "12000.00",
            "--umidade",
            "18.50",
        ],
    )
    assert res_txt.exit_code == 0, res_txt.output
    assert "28430,23" in res_txt.output
    assert "9.972/2000" in res_txt.output

    async def _run_mcp() -> None:
        server = create_mcp_server()
        res = await server.call_tool(
            "conferir_romaneio_graos",
            {
                "entrada": {
                    "cultura": "soja",
                    "peso_bruto_kg": "42000.00",
                    "tara_kg": "12000.00",
                    "umidade_pct": "18.50",
                    "impureza_pct": "2.20",
                    "avariados_pct": "9.00",
                    "preco_saca_brl": "130.00",
                    "peso_liquido_romaneio_kg": "27650.00",
                }
            },
        )
        payload = _parse_mcp_tool_json(res)
        assert payload["peso_liquido_kg"] == "27808.18"
        assert payload["conferencia"]["status_conferencia"] == "desconto_maior_no_romaneio"

    asyncio.run(_run_mcp())

    node = shutil.which("node")
    assert node is not None
    root = Path(__file__).resolve().parent.parent
    js_check = """
    import fs from "node:fs";
    import { registerCampoWebMcpTools } from "./web/js/webmcp.js";

    const registered = new Map();
    Object.defineProperty(globalThis, "navigator", {
      value: { modelContext: { registerTool: async (t) => registered.set(t.name, t) } },
      configurable: true,
    });
    const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
    await registerCampoWebMcpTools(params, { byCode: new Map() });
    const tool = registered.get("conferir_romaneio_graos");
    if (!tool) throw new Error("conferir_romaneio_graos não registrada no WebMCP");
    const out = await tool.execute({
      cultura: "soja",
      peso_bruto_kg: "42000.00",
      tara_kg: "12000.00",
      umidade_pct: "18.50",
      impureza_pct: "2.20",
      avariados_pct: "9.00",
      preco_saca_brl: "130.00",
      peso_liquido_romaneio_kg: "27650.00",
    });
    if (!out?.ok) throw new Error("WebMCP retornou ok=false");
    console.log(JSON.stringify({
      count: registered.size,
      peso_liquido_kg: out.resultado.peso_liquido_kg,
      status: out.resultado.conferencia.status_conferencia,
    }));
    """
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_check],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(proc.stdout)
    assert info["count"] == 22
    assert info["peso_liquido_kg"] == "27808.18"
    assert info["status"] == "desconto_maior_no_romaneio"


def test_cli_mcp_webmcp_pecuaria() -> None:
    runner = CliRunner()
    res_json = runner.invoke(
        cli_main,
        [
            "pecuaria",
            "--codigo-ibge",
            str(IBGE_SORRISO_MT),
            "--area-total",
            "600.00",
            "--area-pastagem",
            "400.00",
            "--area-outras",
            "50.00",
            "--area-aproveitavel",
            "500.00",
            "--vtn-total",
            "3000000.00",
            "--vacas",
            "60",
            "--bois-terminacao",
            "20",
            "--ovinos-caprinos",
            "20",
            "--json",
        ],
    )
    assert res_json.exit_code == 0, res_json.output
    data = json.loads(res_json.output)
    assert data["ua_total"] == "82.00"
    assert data["cabecas_ajustadas_itr"] == "85.00"
    assert data["lotacao_itr"]["area_pastagem_aceita_itr_ha"] == "340.00"
    assert data["impacto_gu_itr"]["queda_faixa_gu"] is True

    res_txt = runner.invoke(
        cli_main,
        [
            "pecuaria",
            "--area-pastagem",
            "100.00",
            "--vacas",
            "25",
            "--boi-qtd",
            "10",
            "--boi-peso-vivo",
            "540.00",
            "--boi-rendimento-pct",
            "52.00",
            "--boi-preco-arroba",
            "320.00",
        ],
    )
    assert res_txt.exit_code == 0, res_txt.output
    assert "Pecuária" in res_txt.output
    assert "Boi Gordo" in res_txt.output

    async def _run_mcp() -> None:
        server = create_mcp_server()
        res = await server.call_tool(
            "calcular_pecuaria",
            {
                "entrada": {
                    "code_muni": IBGE_SORRISO_MT,
                    "area_total_imovel_ha": "600.00",
                    "area_pastagem_ha": "400.00",
                    "area_outras_utilizadas_ha": "50.00",
                    "area_aproveitavel_total_ha": "500.00",
                    "vtn_total_brl": "3000000.00",
                    "vacas": 60,
                    "bois_terminacao": 20,
                    "ovinos_caprinos": 20,
                }
            },
        )
        payload = _parse_mcp_tool_json(res)
        assert payload["ua_total"] == "82.00"
        assert payload["cabecas_ajustadas_itr"] == "85.00"
        assert payload["lotacao_itr"]["area_pastagem_aceita_itr_ha"] == "340.00"

    asyncio.run(_run_mcp())

    node = shutil.which("node")
    assert node is not None
    root = Path(__file__).resolve().parent.parent
    from campo_br.catalog.municipios import get_municipio

    sorriso_js = get_municipio(IBGE_SORRISO_MT).model_dump(mode="json")
    js_check = f"""
    import fs from "node:fs";
    import {{ registerCampoWebMcpTools }} from "./web/js/webmcp.js";

    const registered = new Map();
    Object.defineProperty(globalThis, "navigator", {{
      value: {{ modelContext: {{ registerTool: async (t) => registered.set(t.name, t) }} }},
      configurable: true,
    }});
    const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
    const muni = {json.dumps(sorriso_js, ensure_ascii=False)};
    await registerCampoWebMcpTools(params, {{ byCode: new Map([[muni.code_muni, muni]]) }});
    const tool = registered.get("calcular_pecuaria");
    if (!tool) throw new Error("calcular_pecuaria não registrada no WebMCP");
    const out = await tool.execute({{
      code_muni: {IBGE_SORRISO_MT},
      area_total_imovel_ha: "600.00",
      area_pastagem_ha: "400.00",
      area_outras_utilizadas_ha: "50.00",
      area_aproveitavel_total_ha: "500.00",
      vtn_total_brl: "3000000.00",
      vacas: 60,
      bois_terminacao: 20,
      ovinos_caprinos: 20,
    }});
    if (!out?.ok) throw new Error("WebMCP retornou ok=false");
    console.log(JSON.stringify({{
      count: registered.size,
      ua_total: out.resultado.ua_total,
      cab_ajust: out.resultado.cabecas_ajustadas_itr,
      aceita: out.resultado.lotacao_itr.area_pastagem_aceita_itr_ha,
    }}));
    """
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_check],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(proc.stdout)
    assert info["count"] == 22
    assert info["ua_total"] == "82.00"
    assert info["cab_ajust"] == "85.00"
    assert info["aceita"] == "340.00"


def test_cli_mcp_webmcp_campo_util() -> None:
    runner = CliRunner()
    res_json = runner.invoke(
        cli_main,
        [
            "campo-util",
            "--v1-pct",
            "35",
            "--v2-pct",
            "60",
            "--ctc",
            "8",
            "--prnt-pct",
            "80",
            "--calagem-area-ha",
            "50",
            "--conv-categoria",
            "area",
            "--conv-valor",
            "1",
            "--conv-origem",
            "alqueire_paulista",
            "--json",
        ],
    )
    assert res_json.exit_code == 0, res_json.output
    data = json.loads(res_json.output)
    assert data["calagem"]["necessidade_t_ha"] == "2.5000"
    assert data["calagem"]["necessidade_total_t"] == "125.0000"
    assert data["conversao"]["valor_base"] == "2.420000"

    res_txt = runner.invoke(
        cli_main,
        [
            "campo-util",
            "--vazao-bico-l-min",
            "0.80",
            "--velocidade-km-h",
            "6.00",
            "--espacamento-bicos-m",
            "0.50",
            "--volume-tanque-l",
            "2000",
            "--calibracao-area-ha",
            "50",
        ],
    )
    assert res_txt.exit_code == 0, res_txt.output
    assert "160,0000 L/ha" in res_txt.output
    assert "14.785/2023" in res_txt.output

    async def _run_mcp() -> None:
        server = create_mcp_server()
        res = await server.call_tool(
            "calcular_campo_util",
            {
                "entrada": {
                    "calagem": {
                        "metodo": "saturacao_bases",
                        "v1_pct": "35.00",
                        "v2_pct": "60.00",
                        "ctc_cmolc_dm3": "8.00",
                        "prnt_pct": "80.00",
                        "area_ha": "50.00",
                    }
                }
            },
        )
        payload = _parse_mcp_tool_json(res)
        assert payload["calagem"]["necessidade_t_ha"] == "2.5000"
        assert payload["calagem"]["necessidade_total_t"] == "125.0000"

    asyncio.run(_run_mcp())

    node = shutil.which("node")
    assert node is not None
    root = Path(__file__).resolve().parent.parent
    js_check = """
    import fs from "node:fs";
    import { registerCampoWebMcpTools } from "./web/js/webmcp.js";

    const registered = new Map();
    Object.defineProperty(globalThis, "navigator", {
      value: { modelContext: { registerTool: async (t) => registered.set(t.name, t) } },
      configurable: true,
    });
    const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
    await registerCampoWebMcpTools(params, { byCode: new Map() });
    const tool = registered.get("calcular_campo_util");
    if (!tool) throw new Error("calcular_campo_util não registrada no WebMCP");
    const out = await tool.execute({
      calagem: {
        metodo: "saturacao_bases",
        v1_pct: "35.00",
        v2_pct: "60.00",
        ctc_cmolc_dm3: "8.00",
        prnt_pct: "80.00",
        area_ha: "50.00",
      },
    });
    if (!out?.ok) throw new Error("WebMCP retornou ok=false");
    console.log(JSON.stringify({
      count: registered.size,
      nc: out.resultado.calagem.necessidade_t_ha,
      total: out.resultado.calagem.necessidade_total_t,
    }));
    """
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_check],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(proc.stdout)
    assert info["count"] == 22
    assert info["nc"] == "2.5000"
    assert info["total"] == "125.0000"


def test_energia_irrigacao_cli_mcp_webmcp() -> None:
    runner = CliRunner()
    res_json = runner.invoke(
        cli_main,
        [
            "energia-irrigacao",
            "--potencia",
            "10",
            "--unidade-potencia",
            "cv",
            "--rendimento-pct",
            "85.00",
            "--horas-dia",
            "8.50",
            "--regiao",
            "nordeste_mg_poligono",
            "--grupo",
            "grupo_b",
            "--investimento-automacao",
            "2577.20",
            "--json",
        ],
    )
    assert res_json.exit_code == 0, res_json.output
    data = json.loads(res_json.output)
    assert data["desconto_pct"] == "73.00"
    assert data["economia_mensal_brl"] == "1288.60"
    assert data["payback_simples_meses"] == "2.00"

    res_txt = runner.invoke(
        cli_main,
        [
            "energia-irrigacao",
            "--potencia",
            "10",
            "--horas-dia",
            "10",
            "--horas-beneficio",
            "12",
            "--inclui-bess",
        ],
    )
    assert res_txt.exit_code == 0, res_txt.output
    assert "REN ANEEL nº 1.000/2021" in res_txt.output
    assert "1.162/2026" in res_txt.output

    async def _run_mcp() -> None:
        server = create_mcp_server()
        req = CallToolRequestParams(
            name="simular_energia_irrigacao",
            arguments={
                "entrada": {
                    "potencia_valor": "10",
                    "unidade_potencia": "cv",
                    "rendimento_motor_pct": "85.00",
                    "horas_diarias_totais": "8.50",
                    "regiao_tarifaria": "nordeste_mg_poligono",
                    "grupo_tarifario": "grupo_b",
                }
            },
        )
        wire_res = await server._handle_call_tool(None, req)  # type: ignore[arg-type]
        assert isinstance(wire_res, CallToolResult)
        assert wire_res.is_error is not True
        payload = json.loads(wire_res.content[0].text)  # type: ignore[union-attr]
        assert payload["economia_mensal_brl"] == "1288.60"

    asyncio.run(_run_mcp())

    node = shutil.which("node")
    assert node is not None
    root = Path(__file__).resolve().parent.parent
    js_check = """
    import fs from "node:fs";
    import { registerCampoWebMcpTools } from "./web/js/webmcp.js";

    const registered = new Map();
    Object.defineProperty(globalThis, "navigator", {
      value: { modelContext: { registerTool: async (t) => registered.set(t.name, t) } },
      configurable: true,
    });
    const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
    await registerCampoWebMcpTools(params, { byCode: new Map() });
    const tool = registered.get("simular_energia_irrigacao");
    if (!tool) throw new Error("simular_energia_irrigacao não registrada no WebMCP");
    const out = await tool.execute({
      potencia_valor: "10",
      unidade_potencia: "cv",
      rendimento_motor_pct: "85.00",
      horas_diarias_totais: "8.50",
      regiao_tarifaria: "nordeste_mg_poligono",
      grupo_tarifario: "grupo_b",
    });
    if (!out?.ok) throw new Error("WebMCP retornou ok=false");
    console.log(JSON.stringify({
      count: registered.size,
      econ: out.resultado.economia_mensal_brl,
      desc: out.resultado.desconto_pct,
    }));
    """
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_check],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(proc.stdout)
    assert info["count"] == 22
    assert info["desc"] == "73.00"
    assert info["econ"] == "1288.60"


def test_delta_t_clima_cli_mcp_webmcp(monkeypatch: pytest.MonkeyPatch) -> None:
    runner = CliRunner()
    res_json = runner.invoke(
        cli_main,
        [
            "delta-t-clima",
            "--temperatura",
            "25",
            "--umidade",
            "60",
            "--vento",
            "6",
            "--chuva",
            "0",
            "--json",
        ],
    )
    assert res_json.exit_code == 0, res_json.output
    data = json.loads(res_json.output)
    assert data["delta_t_c"] == "5.50"
    assert data["classificacao"] == "ideal"
    assert data["rotulo_classificacao"] == "Ideal"

    res_txt = runner.invoke(
        cli_main,
        ["delta-t-clima", "--temperatura", "25", "--umidade", "60", "--vento", "18"],
    )
    assert res_txt.exit_code == 0, res_txt.output
    assert "EVITAR" in res_txt.output
    assert "14.785/2023" in res_txt.output

    # Modo --online com CAMPO_BR_OFFLINE=1 (100% offline, sem tocar rede)
    monkeypatch.setenv("CAMPO_BR_OFFLINE", "1")
    res_online_off = runner.invoke(
        cli_main,
        ["delta-t-clima", "--online", "--codigo-ibge", str(IBGE_SORRISO_MT), "--json"],
    )
    assert res_online_off.exit_code == 0, res_online_off.output
    online_data = json.loads(res_online_off.output)
    assert online_data["status"] == "indisponivel_offline"
    assert online_data["municipio_nome"] == "Sorriso"

    async def _run_mcp() -> None:
        server = create_mcp_server()
        req = CallToolRequestParams(
            name="calcular_delta_t_clima",
            arguments={
                "entrada": {
                    "temperatura_c": "25",
                    "umidade_relativa_pct": "60",
                    "vento_kmh": "6",
                }
            },
        )
        wire_res = await server._handle_call_tool(None, req)  # type: ignore[arg-type]
        assert isinstance(wire_res, CallToolResult)
        assert wire_res.is_error is not True
        payload = json.loads(wire_res.content[0].text)  # type: ignore[union-attr]
        assert payload["delta_t_c"] == "5.50"
        assert payload["classificacao"] == "ideal"

    asyncio.run(_run_mcp())

    node = shutil.which("node")
    assert node is not None
    root = Path(__file__).resolve().parent.parent
    js_check = """
    import fs from "node:fs";
    import { registerCampoWebMcpTools } from "./web/js/webmcp.js";

    const registered = new Map();
    Object.defineProperty(globalThis, "navigator", {
      value: { modelContext: { registerTool: async (t) => registered.set(t.name, t) } },
      configurable: true,
    });
    const params = JSON.parse(fs.readFileSync("./web/data/params.json", "utf8"));
    await registerCampoWebMcpTools(params, { byCode: new Map() });
    const tool = registered.get("calcular_delta_t_clima");
    if (!tool) throw new Error("calcular_delta_t_clima não registrada no WebMCP");
    const out = await tool.execute({
      temperatura_c: "25",
      umidade_relativa_pct: "60",
      vento_kmh: "6",
    });
    if (!out?.ok) throw new Error("WebMCP retornou ok=false");
    console.log(JSON.stringify({
      count: registered.size,
      dt: out.resultado.delta_t_c,
      cls: out.resultado.classificacao,
    }));
    """
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_check],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    )
    info = json.loads(proc.stdout)
    assert info["count"] == 22
    assert info["dt"] == "5.50"
    assert info["cls"] == "ideal"


def test_cli_dados_sicor_and_mcp_simular_credito_sicor(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import gzip
    import hashlib

    from campo_br.catalog.sicor import clear_sicor_cache

    runner = CliRunner()
    clear_sicor_cache()

    # Status exibe bloco SICOR
    st_json = runner.invoke(cli_main, ["dados", "status", "--json"])
    assert st_json.exit_code == 0, st_json.output
    st_payload = json.loads(st_json.output)
    assert "sicor" in st_payload
    assert st_payload["sicor"]["status"] == "aguardando_coleta"
    assert "sha256" in st_payload["sicor"]

    st_txt = runner.invoke(cli_main, ["dados", "status"])
    assert st_txt.exit_code == 0, st_txt.output
    assert "SICOR/PROAGRO (BCB):" in st_txt.output

    # aguardando_coleta (sem CAMPO_BR_SICOR_DIR)
    res_wait = runner.invoke(cli_main, ["dados", "sicor", "--municipio", "5107925", "--json"])
    assert res_wait.exit_code == 0, res_wait.output
    wait_data = json.loads(res_wait.output)
    assert wait_data["status"] == "aguardando_coleta"
    assert wait_data["contexto"] is None

    res_wait_txt = runner.invoke(cli_main, ["dados", "sicor", "--municipio", "5107925"])
    assert res_wait_txt.exit_code == 0, res_wait_txt.output
    assert "aguardando coleta" in res_wait_txt.output

    # Snapshot sintético populado via CAMPO_BR_SICOR_DIR
    sicor_dir = tmp_path / "sicor_cli"
    sicor_dir.mkdir()
    sample = {
        "ifs": {"1": ["Banco do Brasil S.A.", "banco_publico"]},
        "juros_uf": {
            "MT": {
                "pronaf": {
                    "custeio": {
                        "n": 25,
                        "vol": "2500000.00",
                        "p25": "4.50",
                        "p50": "5.00",
                        "p75": "5.50",
                        "mp": "5.10",
                        "pos_pct": "8.00",
                        "z_pct": "0.00",
                    }
                }
            }
        },
        "ifs_uf": {"MT": {"pronaf": [[1, 25, "100.00", "100.00", "5.00"]]}},
        "ifs_muni": {"5107925": {"pronaf": {"n": 25, "p50": "5.00", "ifs": [[1, 25, "100.00"]]}}},
        "proagro_uf": {
            "MT": [
                {
                    "c": "soja",
                    "m": "proagro_mais",
                    "n": 12,
                    "enq": "240000.00",
                    "adic": "12000.00",
                    "cop": 2,
                    "fcop": "16.67",
                    "cob": "9000.00",
                    "sin_adic": "75.00",
                    "sin_cust": "3.75",
                }
            ]
        },
    }
    uncomp = json.dumps(sample, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )
    comp = gzip.compress(uncomp, compresslevel=9, mtime=0)
    (sicor_dir / "sicor-resumo.json.gz").write_bytes(comp)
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
                "sha256": hashlib.sha256(comp).hexdigest().lower(),
                "size_bytes": len(comp),
                "uncompressed_size_bytes": len(uncomp),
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

    monkeypatch.setenv("CAMPO_BR_SICOR_DIR", str(sicor_dir))
    clear_sicor_cache()

    res_ok = runner.invoke(
        cli_main,
        [
            "dados",
            "sicor",
            "--municipio",
            "5107925",
            "--programa",
            "pronaf",
            "--finalidade",
            "custeio",
            "--cultura",
            "Soja",
            "--json",
        ],
    )
    assert res_ok.exit_code == 0, res_ok.output
    ok_data = json.loads(res_ok.output)
    assert ok_data["status"] == "ok"
    assert ok_data["contexto"]["nivel_geografico_ifs"] == "municipio"
    assert ok_data["contexto"]["taxa_praticada"]["p50_pct"] == "5.00"
    assert ok_data["contexto"]["proagro_resumo"][0]["cultura"] == "soja"

    res_ok_txt = runner.invoke(
        cli_main,
        ["dados", "sicor", "--municipio", "5107925", "--programa", "pronaf", "--cultura", "soja"],
    )
    assert res_ok_txt.exit_code == 0, res_ok_txt.output
    assert "Banco do Brasil S.A." in res_ok_txt.output
    assert "5,00% a.a." in res_ok_txt.output
    assert "PROAGRO" in res_ok_txt.output

    # MCP simular_credito_safra retorna referencia_sicor quando populado
    async def _call_mcp() -> dict[str, Any]:
        server = create_mcp_server()
        return _parse_mcp_tool_json(
            await server.call_tool(
                "simular_credito_safra",
                {
                    "entrada": {
                        "code_muni": 5107925,
                        "area_total_ha": "20",
                        "renda_bruta_anual_brl": "100000",
                        "pct_renda_agropecuaria": "90",
                        "possui_caf_ativo": True,
                        "cultura_credito": "soja",
                    }
                },
            )
        )

    mcp_res = asyncio.run(_call_mcp())
    assert mcp_res["referencia_sicor"] is not None
    assert mcp_res["referencia_sicor"]["taxa_praticada"]["p50_pct"] == "5.00"
    assert mcp_res["diferenca_p50_vs_teto_pp"] is not None

    monkeypatch.delenv("CAMPO_BR_SICOR_DIR", raising=False)
    clear_sicor_cache()
    mcp_wait = asyncio.run(_call_mcp())
    assert mcp_wait["referencia_sicor"] is None


def test_cli_dados_sicor_wbs_14_9_defense_in_depth(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import gzip
    import hashlib

    from campo_br.catalog.sicor import SICOR_AVISO_PADRAO, clear_sicor_cache

    runner = CliRunner()

    # 1. Rejeita caracteres de controle em --municipio e --cultura, e PII em --cultura
    bad_muni = runner.invoke(cli_main, ["dados", "sicor", "--municipio", "5107925\n"])
    assert bad_muni.exit_code != 0
    bad_cult = runner.invoke(
        cli_main, ["dados", "sicor", "--municipio", "5107925", "--cultura", "soja\x07"]
    )
    assert bad_cult.exit_code != 0
    secret_cpf = "123.456.789-01"
    pii_cult = runner.invoke(
        cli_main, ["dados", "sicor", "--municipio", "5107925", "--cultura", secret_cpf]
    )
    assert pii_cult.exit_code != 0
    assert secret_cpf not in pii_cult.output

    # 2. Snapshot com SP sem dados (ctx=None) e MT com p50=None, sin_adic=None, custeio/pos/zero
    sicor_dir = tmp_path / "sicor_cli_edge"
    sicor_dir.mkdir()
    sample = {
        "ifs": {"1": ["Banco do Brasil S.A.", "banco_publico"]},
        "juros_uf": {
            "MT": {
                "pronaf": {
                    "custeio": {
                        "n": 15,
                        "vol": "150000.00",
                        "pos_pct": "20.00",
                        "z_pct": "13.33",
                    }
                }
            }
        },
        "ifs_uf": {"MT": {"pronaf": [[1, 15, "100.00", "100.00", None]]}},
        "ifs_muni": {},
        "proagro_uf": {
            "MT": [
                {
                    "c": "milho",
                    "m": "proagro_mais",
                    "n": 12,
                    "enq": "120000.00",
                    "adic": "0.00",
                    "cop": 10,
                    "fcop": "83.33",
                    "cob": "6000.00",
                    "sin_cust": "5.00",
                }
            ]
        },
    }
    uncomp = json.dumps(sample, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )
    comp = gzip.compress(uncomp, compresslevel=9, mtime=0)
    (sicor_dir / "sicor-resumo.json.gz").write_bytes(comp)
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
                "sha256": hashlib.sha256(comp).hexdigest().lower(),
                "size_bytes": len(comp),
                "uncompressed_size_bytes": len(uncomp),
                "ufs_count": 1,
                "municipios_count": 0,
                "ifs_count": 1,
                "proagro_series_count": 1,
                "embedded_in_wheel": True,
                "notas": [],
            }
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("CAMPO_BR_SICOR_DIR", str(sicor_dir))
    clear_sicor_cache()

    # ctx is None (SP sem registros) -> inclui ambos os avisos
    res_none = runner.invoke(cli_main, ["dados", "sicor", "--municipio", "3550308"])
    assert res_none.exit_code == 0, res_none.output
    assert "Sem registros agregados" in res_none.output
    assert SICOR_AVISO_PADRAO in res_none.output
    assert "Aviso:" in res_none.output

    # MT com p50=None, sin_adic=None, custeio=5,00%, pos=20,00%, taxa zero=13,33%
    res_edge = runner.invoke(
        cli_main, ["dados", "sicor", "--municipio", "5107925", "--programa", "pronaf"]
    )
    assert res_edge.exit_code == 0, res_edge.output
    assert "Taxa P50 (MT): n/d" in res_edge.output
    assert "pós-fixado=20,00%" in res_edge.output
    assert "taxa zero=13,33%" in res_edge.output
    assert "sinistralidade s/ adicional=n/d" in res_edge.output
    assert "sinistro s/ custeio=5,00%" in res_edge.output
