"""Testes do motor PNAE & PAA (Lei nº 15.226/2025), CLI, MCP e integração VTN em terra-itr."""

from __future__ import annotations

import asyncio
import gzip
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from click.testing import CliRunner
from pydantic import ValidationError
from scripts.etl_pncp_rural import write_pncp_snapshot
from scripts.etl_vtn import write_vtn_artifacts

from campo_br.cli import main as cli_main
from campo_br.dados_status import collect_dados_status
from campo_br.mcp_server import create_mcp_server
from campo_br.models.pnae_paa import CROSS_LINK_DIREITOS_BR_PAA, PnaePaaInput
from campo_br.models.terra_itr import TerraItrInput
from campo_br.rules.pnae_paa import simular_pnae_paa
from campo_br.rules.terra_itr import calcular_terra_itr


def _parse_mcp_json(result: Any) -> dict[str, Any]:
    if isinstance(result, tuple):
        content = result[0]
    elif hasattr(result, "content"):
        content = result.content
    else:
        content = result
    return json.loads(content[0].text)  # type: ignore[no-any-return]


def test_pnae_cota_45_vs_30_historica_e_organicos() -> None:
    inp = PnaePaaInput.model_validate(
        {
            "perfil_fornecedor": "individual",
            "numero_agricultores_caf": 3,
            "num_entidades_executoras": 2,
            "recurso_federal_entidade_anual": "200000.00",
            "preco_convencional_kg": "10.00",
            "producao_organica_agroecologica": True,
            "uf": "MG",
            "versao_normativa": "2027-01",
        }
    )
    res = simular_pnae_paa(inp)

    assert res.pnae_cota_minima_pct == Decimal("45.00")
    assert res.pnae_cota_historica_pct == Decimal("30.00")
    assert res.pnae_evolucao_pp == Decimal("15.00")
    assert res.pnae_cota_minima_brl == Decimal("90000.00")
    assert res.pnae_cota_historica_brl == Decimal("60000.00")
    assert res.pnae_diferenca_evolucao_brl == Decimal("30000.00")

    # Individual ignora agricultores extras e multiplica apenas por entidades executoras.
    assert res.numero_agricultores_considerado == 1
    assert res.pnae_teto_individual_por_entidade_brl == Decimal("40000.00")
    assert res.pnae_teto_venda_total_brl == Decimal("80000.00")
    assert any("individual" in a for a in res.alertas)

    # Orgânicos até +30%.
    assert res.preco_max_referencial_kg_brl == Decimal("13.00")
    assert res.paa_teto_cds_individual_anual_brl == Decimal("15000.00")
    assert res.cross_link_direitos_br == CROSS_LINK_DIREITOS_BR_PAA
    assert any("15.226/2025" in a for a in res.alertas)
    assert any("in natura" in c for c in res.checklist_documental)


def test_pnae_grupo_formal_e_informal() -> None:
    grupo_inf = simular_pnae_paa(
        PnaePaaInput.model_validate(
            {
                "perfil_fornecedor": "grupo_informal",
                "numero_agricultores_caf": 5,
                "num_entidades_executoras": 2,
                "preco_convencional_kg": "12.50",
                "producao_organica_agroecologica": False,
                "uf": "SP",
            }
        )
    )
    assert grupo_inf.numero_agricultores_considerado == 5
    assert grupo_inf.pnae_teto_venda_total_brl == Decimal("400000.00")
    assert grupo_inf.preco_max_referencial_kg_brl == Decimal("12.50")

    grupo_form = simular_pnae_paa(
        PnaePaaInput.model_validate(
            {
                "perfil_fornecedor": "grupo_formal",
                "numero_agricultores_caf": 10,
                "num_entidades_executoras": 3,
                "uf": "RS",
            }
        )
    )
    assert grupo_form.pnae_teto_venda_total_brl == Decimal("1200000.00")
    assert any("limite organizacional" in a for a in grupo_form.alertas)


def test_pnae_fallback_aguardando_coleta_e_com_fixture(tmp_path: Path) -> None:
    empty_dir = tmp_path / "pncp_empty"
    write_pncp_snapshot(
        empty_dir,
        None,
        {},
        gerado_em="2026-12-25T12:00:00-03:00",
        status="aguardando_coleta",
    )
    res_empty = simular_pnae_paa(PnaePaaInput(uf="MG"), pncp_local_dir=empty_dir)
    assert res_empty.pncp_status == "aguardando_coleta"
    assert res_empty.editais_pncp == []
    assert "aguardando coleta" in res_empty.pncp_status_mensagem.lower()

    pop_dir = tmp_path / "pncp_ok"
    write_pncp_snapshot(
        pop_dir,
        None,
        {
            "MG": [
                {
                    "id": "MG-2026-000001",
                    "uf": "MG",
                    "codigo_ibge": "3106200",
                    "mun": "Belo Horizonte",
                    "org": "Prefeitura Municipal de Belo Horizonte",
                    "mod": "dispensa",
                    "mod_label": "Dispensa / Chamada Pública",
                    "obj": "Aquisição de gêneros alimentícios da agricultura familiar (PNAE)",
                    "val": "85000.00",
                    "fim": "2027-01-20T17:00:00-03:00",
                    "pub": "2026-12-20",
                    "url": "https://pncp.gov.br/app/editais/18715383000140/2026/1",
                    "tags": ["pnae", "agricultura_familiar"],
                }
            ]
        },
        gerado_em="2026-12-25T12:00:00-03:00",
        status="ok",
    )
    res_ok = simular_pnae_paa(
        PnaePaaInput(uf="MG", codigo_ibge="3106200"),
        pncp_local_dir=pop_dir,
    )
    assert res_ok.pncp_status == "ok"
    assert len(res_ok.editais_pncp) == 1
    assert res_ok.editais_pncp[0].mun == "Belo Horizonte"


def test_pnae_zero_pii_e_tipos_estritos() -> None:
    with pytest.raises(ValidationError):
        PnaePaaInput.model_validate({"cpf": "123.456.789-01"})
    with pytest.raises(ValidationError):
        PnaePaaInput.model_validate({"extra_field": "nao"})
    with pytest.raises(ValidationError):
        PnaePaaInput.model_validate({"numero_agricultores_caf": True})
    with pytest.raises(ValidationError):
        PnaePaaInput.model_validate({"producao_organica_agroecologica": "sim"})
    with pytest.raises(ValidationError):
        PnaePaaInput.model_validate({"recurso_federal_entidade_anual": 100.5})


def test_terra_itr_integracao_vtn_opcional(tmp_path: Path) -> None:
    vtn_dir = tmp_path / "vtn"
    write_vtn_artifacts(
        {
            "5107925": {
                "codigo_ibge": "5107925",
                "uf": "MT",
                "municipio": "Sorriso",
                "ano_referencia": 2026,
                "aptidoes_brl_ha": {
                    "lavoura_aptidao_boa": "25000.00",
                    "lavoura_aptidao_regular": "20000.00",
                    "lavoura_aptidao_restrita": "15000.00",
                    "pastagem_plantada": "12000.00",
                    "silvicultura_pastagem_natural": "9000.00",
                    "preservacao_fauna_flora": "5000.00",
                },
            }
        },
        pkg_data_dir=None,
        web_out_dir=vtn_dir,
        gerado_em="2026-12-25T12:00:00-03:00",
        status="ok",
        ano_referencia=2026,
    )
    # Também gravamos manifesto no mesmo dir para get_vtn_municipio ler direto
    gz_path = vtn_dir / "vtn-referencia.json.gz"
    assert hashlib.sha256(gz_path.read_bytes()).hexdigest()
    assert isinstance(json.loads(gzip.decompress(gz_path.read_bytes())), dict)

    res = calcular_terra_itr(
        TerraItrInput(code_muni=5107925, area_total_ha=Decimal("500")),
        vtn_local_dir=vtn_dir,
    )
    assert res.referencia_vtn_rfb is not None
    assert res.referencia_vtn_rfb.aptidoes_brl_ha.lavoura_aptidao_boa == Decimal("25000.00")
    assert any("não representa avaliação de mercado" in a for a in res.alertas)

    # Fail-closed: SHA-256 corrompido não pode ser engolido silenciosamente
    raw_gz = bytearray(gz_path.read_bytes())
    raw_gz[-1] ^= 0xFF
    gz_path.write_bytes(bytes(raw_gz))
    with pytest.raises(ValueError, match="SHA-256"):
        calcular_terra_itr(
            TerraItrInput(code_muni=5107925, area_total_ha=Decimal("500")),
            vtn_local_dir=vtn_dir,
        )


def test_cli_pnae_paa_vtn_sisser_e_dados_status() -> None:
    runner = CliRunner()
    r_pnae = runner.invoke(
        cli_main,
        [
            "pnae-paa",
            "--perfil",
            "grupo_informal",
            "--agricultores-caf",
            "2",
            "--entidades-executoras",
            "1",
            "--recurso-federal",
            "100000.00",
            "--preco-convencional-kg",
            "10.00",
            "--organico",
            "--uf",
            "MG",
            "--json",
        ],
    )
    assert r_pnae.exit_code == 0, r_pnae.output
    data = json.loads(r_pnae.output)
    assert data["pnae_cota_minima_brl"] == "45000.00"
    assert data["pnae_teto_venda_total_brl"] == "80000.00"
    assert data["preco_max_referencial_kg_brl"] == "13.00"

    r_vtn = runner.invoke(cli_main, ["vtn", "--codigo-ibge", "5107925", "--json"])
    assert r_vtn.exit_code == 0, r_vtn.output
    vtn_data = json.loads(r_vtn.output)
    assert vtn_data["status"] in {"ok", "aguardando_coleta"}

    r_sisser = runner.invoke(cli_main, ["sisser", "--codigo-ibge", "5107925", "--json"])
    assert r_sisser.exit_code == 0, r_sisser.output
    sisser_data = json.loads(r_sisser.output)
    assert sisser_data["status"] in {"ok", "aguardando_coleta"}

    status = collect_dados_status(include_paths=False)
    assert "pncp" in status and "vtn" in status and "sisser" in status


def test_mcp_pnae_paa_vtn_sisser() -> None:
    async def _run() -> None:
        server = create_mcp_server()
        res_pnae = _parse_mcp_json(
            await server.call_tool(
                "simular_pnae_paa",
                {
                    "entrada": {
                        "perfil_fornecedor": "individual",
                        "recurso_federal_entidade_anual": "100000.00",
                        "preco_convencional_kg": "20.00",
                        "producao_organica_agroecologica": True,
                        "uf": "MG",
                    }
                },
            )
        )
        assert res_pnae["pnae_cota_minima_brl"] == "45000.00"
        assert res_pnae["preco_max_referencial_kg_brl"] == "26.00"

        res_vtn = _parse_mcp_json(
            await server.call_tool("consultar_vtn_municipio", {"entrada": {"code_muni": 5107925}})
        )
        assert res_vtn["status"] in {"ok", "aguardando_coleta"}

        res_sisser = _parse_mcp_json(
            await server.call_tool(
                "consultar_sisser_municipio",
                {"entrada": {"code_muni": 5107925, "cultura": "soja"}},
            )
        )
        assert res_sisser["status"] in {"ok", "aguardando_coleta"}

    asyncio.run(_run())
