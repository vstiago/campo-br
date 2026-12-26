"""Testes dos ETLs PNCP rural, VTN (RFB) e SISSER (MAPA) + segurança SHA-256 / O_NOFOLLOW."""

from __future__ import annotations

import gzip
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from scripts.etl_pncp_rural import (
    classify_rural_notice,
    sanitize_text_pii,
    write_pncp_snapshot,
)
from scripts.etl_sisser import aggregate_sisser_csv, write_sisser_artifacts
from scripts.etl_vtn import parse_vtn_text, write_vtn_artifacts

from campo_br.catalog.pncp import get_pncp_manifest, query_pncp_rural
from campo_br.catalog.sisser import get_sisser_municipio
from campo_br.catalog.vtn import get_vtn_municipio
from campo_br.core.zero_pii import detect_pii_in_string

ROOT = Path(__file__).resolve().parent.parent


def test_etl_pncp_rural_filtra_e_sanitiza_pii(tmp_path: Path) -> None:
    now = datetime(2026, 12, 25, 12, 0, tzinfo=UTC)
    raw_ok = {
        "situacaoCompraId": 1,
        "modalidadeId": 8,
        "numeroControlePNCP": "18715383000140-1-000012/2026",
        "anoCompra": 2026,
        "sequencialCompra": 12,
        "dataPublicacaoPncp": "2026-12-20T10:00:00",
        "dataEncerramentoProposta": "2027-01-15T17:00:00-03:00",
        "valorTotalEstimado": 85000.5,
        "objetoCompra": (
            "Chamada Pública para aquisição de gêneros alimentícios da agricultura familiar "
            "(PNAE). Contato joao@prefeitura.gov.br tel (31) 99999-1234 CPF 123.456.789-01."
        ),
        "unidadeOrgao": {
            "ufSigla": "MG",
            "municipioNome": "Belo Horizonte",
            "codigoIbge": "3106200",
        },
        "orgaoEntidade": {
            "cnpj": "18715383000140",
            "razaoSocial": "Municipio de Belo Horizonte",
        },
    }
    raw_irrelevant = {
        **raw_ok,
        "objetoCompra": "Aquisição de toner e impressoras para escritório administrativo",
    }
    raw_expired = {
        **raw_ok,
        "dataEncerramentoProposta": "2026-12-01T17:00:00-03:00",
    }

    assert classify_rural_notice(raw_irrelevant, now) is None
    assert classify_rural_notice(raw_expired, now) is None

    notice = classify_rural_notice(raw_ok, now)
    assert notice is not None
    assert notice["uf"] == "MG"
    assert notice["codigo_ibge"] == "3106200"
    assert notice["val"] == "85000.50"
    assert "joao@prefeitura.gov.br" not in notice["obj"]
    assert "123.456.789-01" not in notice["obj"]
    assert "99999-1234" not in notice["obj"]
    assert "cnpj" not in notice
    assert "email" not in notice
    assert "pnae" in notice["tags"]
    assert "chamada_publica" in notice["tags"]
    assert notice["url"].startswith("https://pncp.gov.br/app/editais/")

    # Verifica loader offline + SHA-256 inválido + symlink bloqueado
    out_dir = tmp_path / "pncp"
    write_pncp_snapshot(
        out_dir,
        None,
        {"MG": [notice]},
        gerado_em="2026-12-25T12:00:00-03:00",
        status="ok",
    )
    manifest, loaded = query_pncp_rural("MG", codigo_ibge="3106200", local_dir=out_dir)
    assert manifest.status == "ok"
    assert len(loaded) == 1

    # Corrupção SHA-256 deve falhar antes de descomprimir
    shard_file = out_dir / "pncp-MG.json.gz"
    shard_bytes = bytearray(shard_file.read_bytes())
    shard_bytes[-1] ^= 0xFF
    shard_file.write_bytes(bytes(shard_bytes))
    with pytest.raises(ValueError, match="SHA-256"):
        query_pncp_rural("MG", local_dir=out_dir)

    # Symlink deve ser recusado via O_NOFOLLOW
    sym_dir = tmp_path / "pncp_sym"
    sym_dir.mkdir()
    real_man = out_dir / "pncp-manifest.json"
    (sym_dir / "pncp-manifest.json").symlink_to(real_man)
    with pytest.raises(ValueError, match="Acesso seguro recusado"):
        get_pncp_manifest(local_dir=sym_dir)


def test_real_pncp_snapshot_on_disk_has_no_pii() -> None:
    pncp_dir = ROOT / "web" / "data" / "pncp"
    manifest = get_pncp_manifest(local_dir=pncp_dir)
    for uf, entry in manifest.shards.items():
        _, notices = query_pncp_rural(uf, local_dir=pncp_dir)
        assert len(notices) == entry.count
        for n in notices:
            assert n.url.startswith("https://pncp.gov.br/")
            assert "joao@" not in n.obj
            assert detect_pii_in_string(n.obj) is None
            assert detect_pii_in_string(n.org) is None


def test_etl_vtn_parser_e_loader_sha256_symlink(tmp_path: Path) -> None:
    sample_text = """
    Receita Federal do Brasil - Valores de Terra Nua (VTN) - Exercício 2026
    Município / UF  Lavoura Boa  Regular  Restrita  Pastagem  Silvicultura  Preservação
    Sorriso / MT    32.500,00    26.000,50  18.000,00  14.200,00  10.100,00  6.500,00
    Quixadá - CE     4.200,00     3.100,00   2.000,00   1.800,00     950,00    -
    """
    records, year, skipped = parse_vtn_text(sample_text)
    assert year == 2026
    assert skipped == 0
    assert "5107925" in records  # Sorriso/MT
    assert "2311306" in records  # Quixadá/CE
    assert records["5107925"]["aptidoes_brl_ha"]["lavoura_aptidao_boa"] == "32500.00"
    assert records["5107925"]["aptidoes_brl_ha"]["lavoura_aptidao_regular"] == "26000.50"
    assert records["2311306"]["aptidoes_brl_ha"]["preservacao_fauna_flora"] is None

    vtn_dir = tmp_path / "vtn"
    write_vtn_artifacts(
        records,
        pkg_data_dir=None,
        web_out_dir=vtn_dir,
        gerado_em="2026-12-25T12:00:00-03:00",
        status="ok",
        ano_referencia=year,
    )
    ref = get_vtn_municipio("5107925", local_dir=vtn_dir)
    assert ref is not None
    assert ref.uf == "MT"
    assert str(ref.aptidoes_brl_ha.preservacao_fauna_flora) == "6500.00"

    # Symlink rejeitado
    sym_dir = tmp_path / "vtn_sym"
    sym_dir.mkdir()
    (sym_dir / "vtn-manifest.json").write_text(
        (vtn_dir / "vtn-manifest.json").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (sym_dir / "vtn-referencia.json.gz").symlink_to(vtn_dir / "vtn-referencia.json.gz")
    with pytest.raises(ValueError, match="Acesso seguro recusado"):
        get_vtn_municipio("5107925", local_dir=sym_dir)

    # SHA-256 corrompido rejeitado
    gz = vtn_dir / "vtn-referencia.json.gz"
    raw = bytearray(gz.read_bytes())
    raw[0] ^= 0x01
    gz.write_bytes(bytes(raw))
    with pytest.raises(ValueError, match=r"SHA-256|Tamanho"):
        get_vtn_municipio("5107925", local_dir=vtn_dir)


def test_etl_sisser_descarta_pii_e_agrega_decimal_exato(tmp_path: Path) -> None:
    fake_cpf = "987.654.321-09"
    fake_nome = "FULANO DE TAL SEGURADO"
    fake_apolice = "APOL-999888777"
    fixture_csv = (
        "ANO_APOLICE;NM_SEGURADO;NR_DOCUMENTO_SEGURADO;NR_APOLICE;CD_GEOCMU;"
        "NM_CULTURA_GLOBAL;NR_AREA_TOTAL;VL_PREMIO_LIQUIDO;VL_SUBVENCAO_FEDERAL;VALOR_INDENIZACAO\n"
        f"2025;{fake_nome};{fake_cpf};{fake_apolice};5107925;SOJA;100,00;10000,00;4000,00;0,00\n"
        f"2026;{fake_nome} II;111.222.333-44;APOL-222;"
        "5107925;SOJA;150,00;15000,00;6000,00;5000,00\n"
    )
    resumo, used, skipped = aggregate_sisser_csv(fixture_csv)
    assert used == 2
    assert skipped == 0
    assert "5107925" in resumo
    assert len(resumo["5107925"]) == 1
    row = resumo["5107925"][0]
    assert row["apolices_count"] == 2
    assert row["area_total_ha"] == "250.00"
    assert row["premio_total_brl"] == "25000.00"
    assert row["premio_medio_ha_brl"] == "100.00"
    assert row["subvencao_total_brl"] == "10000.00"
    assert row["subvencao_media_pct"] == "40.00"
    assert row["indenizacao_total_brl"] == "5000.00"
    assert row["sinistralidade_pct"] == "20.00"
    assert row["anos_referencia"] == [2025, 2026]
    assert row["fonte"] == "MAPA SISSER/PSR (CC-BY)"

    serialized = json.dumps(resumo, ensure_ascii=False)
    for forbidden in (
        fake_cpf,
        fake_nome,
        fake_apolice,
        "111.222.333-44",
        "APOL-222",
        "NM_SEGURADO",
        "NR_DOCUMENTO_SEGURADO",
        "NR_APOLICE",
    ):
        assert forbidden not in serialized

    sisser_dir = tmp_path / "sisser"
    write_sisser_artifacts(
        resumo,
        pkg_data_dir=None,
        web_out_dir=sisser_dir,
        gerado_em="2026-12-25T12:00:00-03:00",
        status="ok",
    )
    manifest, items = get_sisser_municipio("5107925", cultura="soja", local_dir=sisser_dir)
    assert manifest.status == "ok"
    assert len(items) == 1
    assert str(items[0].premio_medio_ha_brl) == "100.00"

    # Verifica que o gzip em disco tampouco contém PII
    gz_text = gzip.decompress((sisser_dir / "sisser-resumo.json.gz").read_bytes()).decode("utf-8")
    assert fake_cpf not in gz_text
    assert fake_nome not in gz_text

    # Rejeita SHA-256 inválido
    gz = sisser_dir / "sisser-resumo.json.gz"
    raw = bytearray(gz.read_bytes())
    raw[-1] ^= 0xFF
    gz.write_bytes(bytes(raw))
    with pytest.raises(ValueError, match="SHA-256"):
        get_sisser_municipio("5107925", local_dir=sisser_dir)


def test_sanitize_text_pii_helper() -> None:
    cleaned = sanitize_text_pii("Tel (11) 98888-7777 email a@b.com CNPJ 12.345.678/0001-95")
    assert "98888-7777" not in cleaned
    assert "a@b.com" not in cleaned
    assert "12.345.678/0001-95" not in cleaned
