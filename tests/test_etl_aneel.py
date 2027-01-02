"""Testes do ETL Zero-PII de Tarifas Homologadas ANEEL (WBS 15.1)."""

from __future__ import annotations

import gzip
import hashlib
import json
import re
import zipfile
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from scripts.etl_aneel import (
    ANEEL_FILENAME,
    ANEEL_MANIFEST_FILENAME,
    ANEEL_SCHEMA_VERSION,
    _open_csv_or_zip_reader_nofollow,
    aggregate_aneel_files,
    main,
    write_aneel_artifacts,
)

from campo_br.core.zero_pii import detect_pii_in_string

ROOT = Path(__file__).resolve().parent.parent
_CNPJ_14_RE = re.compile(r"(?<!\d)\d{14}(?!\d)")
_CNPJ_FMT_RE = re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")


def _assert_no_floats(obj: Any) -> None:
    assert not isinstance(obj, float), f"Float proibido encontrado no payload: {obj!r}"
    if isinstance(obj, dict):
        for v in obj.values():
            _assert_no_floats(v)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_floats(item)


def _write_csv(path: Path, header: str, rows: list[str], *, encoding: str = "utf-8") -> Path:
    path.write_bytes(("\n".join([header, *rows]) + "\n").encode(encoding))
    return path


def _tarifa_header() -> str:
    return (
        "SigAgente;NumCNPJDistribuidora;DscREH;DatInicioVigencia;DatFimVigencia;"
        "DscBaseTarifaria;DscSubGrupo;DscModalidadeTarifaria;DscClasse;DscSubClasse;"
        "DscDetalhe;NomPostoTarifario;DscUnidadeTerciaria;SigAgenteAcessante;VlrTUSD;VlrTE"
    )


def test_aneel_conversion_filtering_vigencia_1n_and_zero_pii(tmp_path: Path) -> None:
    tarifas_csv = _write_csv(
        tmp_path / "tarifas.csv",
        _tarifa_header(),
        [
            # CEMIG-D: vigência expirada (não deve vencer em 2026-06-01)
            "CEMIG-D;06.981.180/0001-16;REH 100/2024;2024-05-28;2025-05-27;"
            "Tarifa de Aplicação;B2;Convencional;Rural;Rural;Não se aplica;"
            "Não se aplica;MWh;Não se aplica;350,00;250,00",
            # CEMIG-D: vigência ativa em 2026-06-01 -> b2_tusd=0.4123, b2_te=0.2891, b2=0.7014
            "CEMIG-D;06.981.180/0001-16;REH 200/2026;2026-05-28;2027-05-27;"
            "Tarifa de Aplicação;B2;Convencional;Rural;Rural;Não se aplica;"
            "Não se aplica;MWh;Não se aplica;412,30;289,10",
            # CEMIG-D: Tarifa Econômica (deve ser IGNORADA)
            "CEMIG-D;06.981.180/0001-16;REH 200/2026;2026-05-28;2027-05-27;"
            "Base Econômica;B2;Convencional;Rural;Rural;Não se aplica;"
            "Não se aplica;MWh;Não se aplica;999,00;999,00",
            # CEMIG-D: DscDetalhe != Não se aplica (deve ser IGNORADA)
            "CEMIG-D;06.981.180/0001-16;REH 200/2026;2026-05-28;2027-05-27;"
            "Tarifa de Aplicação;B2;Convencional;Rural;Rural;Irrigante;"
            "Não se aplica;MWh;Não se aplica;888,00;888,00",
            # CEMIG-D: A4 Verde Fora Ponta -> a4_fp = (180.50 + 270.50)/1000 = 0.4510
            "CEMIG-D;06.981.180/0001-16;REH 200/2026;2026-05-28;2027-05-27;"
            "Tarifa de Aplicação;A4;Verde;Rural;Rural;Não se aplica;"
            "Fora ponta;MWh;Não se aplica;180,50;270,50",
            # CEMIG-D: A4 Verde Ponta (não fora ponta -> ignorada)
            "CEMIG-D;06.981.180/0001-16;REH 200/2026;2026-05-28;2027-05-27;"
            "Tarifa de Aplicação;A4;Verde;Rural;Rural;Não se aplica;"
            "Ponta;MWh;Não se aplica;900,00;900,00",
            # Permissionária COOP-A (CNPJ fictício) sem A4
            "COOP-A;11222333000144;REH 50/2026;2026-01-01;;"
            "Tarifa de Aplicação;B2;Convencional;Rural;Rural;Não se aplica;"
            "Não se aplica;MWh;Não se aplica;300,05;200,05",
        ],
    )

    indger_csv = _write_csv(
        tmp_path / "indger.csv",
        "NumCNPJ;SigAgente;NomAgente;NomTipoOutorga;CodMunicipioIBGE;QtdUCAtivo;QtdUCAtivoRural",
        [
            # BH (3106200): CEMIG-D com mais UCs rurais -> ordem [CEMIG-D, COOP-A]
            "06981180000116;CEMIG-D;CEMIG Distribuição - 06.981.180/0001-16;"
            "Concessionária;3106200;100000;500",
            "11222333000144;COOP-A;Cooperativa Rural Alpha;Permissionária;3106200;500;120",
            # Código IBGE inválido -> ignorado
            "06981180000116;CEMIG-D;CEMIG Distribuição;Concessionária;9999999;10;10",
            # Distribuidora ausente em tarifas -> ignorada no mapeamento municipal
            "99888777000166;SEM-TAR;Sem Tarifa;Concessionária;3106200;999999;999999",
        ],
    )

    payload, uncomp, comp, stats = aggregate_aneel_files(
        tarifas_csv=tarifas_csv,
        indger_csv=indger_csv,
        data_referencia=date(2026, 6, 1),
    )

    _assert_no_floats(payload)
    assert gzip.decompress(comp) == uncomp
    assert stats["distribuidoras_count"] == 2
    assert stats["municipios_count"] == 1

    # IDs determinísticos ordenados por sigla: 1=CEMIG-D, 2=COOP-A
    cemig = payload["dists"]["1"]
    assert cemig["s"] == "CEMIG-D"
    assert cemig["n"] == "CEMIG Distribuição"
    assert cemig["t"] == "concessionaria"
    assert cemig["vi"] == "2026-05-28"
    assert cemig["vf"] == "2027-05-27"
    assert cemig["reh"] == "REH 200/2026"
    assert cemig["b2_tusd"] == "0.4123"
    assert cemig["b2_te"] == "0.2891"
    assert cemig["b2"] == "0.7014"
    assert cemig["a4_fp"] == "0.4510"

    coop = payload["dists"]["2"]
    assert coop["s"] == "COOP-A"
    assert coop["t"] == "permissionaria"
    assert coop["b2"] == "0.5001"
    assert "vf" not in coop
    assert "a4_fp" not in coop

    # Ordenação 1:N por UC rural decrescente
    assert payload["muni"]["3106200"] == [1, 2]

    # Zero-PII: nenhum CNPJ de 14 dígitos ou formatado em todo o JSON
    raw_json = uncomp.decode("utf-8")
    assert _CNPJ_14_RE.search(raw_json) is None
    assert _CNPJ_FMT_RE.search(raw_json) is None
    for dist in payload["dists"].values():
        assert detect_pii_in_string(dist["n"]) is None
        assert detect_pii_in_string(dist["s"]) is None

    # Determinismo gzip entre duas execuções
    _, uncomp2, comp2, _ = aggregate_aneel_files(
        tarifas_csv=tarifas_csv,
        indger_csv=indger_csv,
        data_referencia=date(2026, 6, 1),
    )
    assert uncomp == uncomp2
    assert comp == comp2


def test_indger_zip_support_and_latin1(tmp_path: Path) -> None:
    tarifas_csv = _write_csv(
        tmp_path / "tarifas.csv",
        _tarifa_header(),
        [
            "COPEL-DIS;04368898000106;REH 300/2026;2026-06-24;2027-06-23;"
            "Tarifa de Aplicação;B2;Convencional;Rural;Rural;Não se aplica;"
            "Não se aplica;MWh;Não se aplica;400,00;250,00",
        ],
    )
    zip_path = tmp_path / "indger.zip"
    indger_bytes = (
        "NumCNPJ;SigAgente;NomAgente;NomTipoOutorga;CodMunicipio;QtdUCAtivo\n"
        "04368898000106;COPEL-DIS;Copel Distribuição;Concessionária;4106902;25000\n"
    ).encode("latin-1")
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("dados_comerciais.csv", indger_bytes)

    payload, _, _, _ = aggregate_aneel_files(
        tarifas_csv=tarifas_csv,
        indger_csv=zip_path,
        data_referencia=date(2026, 7, 1),
    )
    assert payload["dists"]["1"]["n"] == "Copel Distribuição"
    assert payload["dists"]["1"]["b2"] == "0.6500"
    assert payload["muni"]["4106902"] == [1]


def test_symlink_rejection_and_main_fail_closed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    real_csv = _write_csv(tmp_path / "real.csv", _tarifa_header(), [])
    sym_csv = tmp_path / "secret_sym.csv"
    sym_csv.symlink_to(real_csv)

    with (
        pytest.raises(ValueError, match="Symlink recusado"),
        _open_csv_or_zip_reader_nofollow(sym_csv),
    ):
        pass

    pkg_dir = tmp_path / "pkg_keep"
    pkg_dir.mkdir()
    (pkg_dir / ANEEL_MANIFEST_FILENAME).write_text('{"keep":true}\n', encoding="utf-8")
    (pkg_dir / ANEEL_FILENAME).write_bytes(b"keep-gz")

    rc = main(["--tarifas-csv", str(sym_csv), "--pkg-data-dir", str(pkg_dir)])
    assert rc == 1
    assert (pkg_dir / ANEEL_MANIFEST_FILENAME).read_text(encoding="utf-8") == '{"keep":true}\n'
    assert (pkg_dir / ANEEL_FILENAME).read_bytes() == b"keep-gz"
    err = capsys.readouterr().err
    assert "ValueError" in err
    assert "secret_sym.csv" not in err


def test_no_network_cli_and_committed_manifest_integrity(tmp_path: Path) -> None:
    pkg_dir = tmp_path / "pkg_aneel"
    rc = main(["--no-network", "--pkg-data-dir", str(pkg_dir)])
    assert rc == 0
    assert (pkg_dir / ANEEL_MANIFEST_FILENAME).exists()
    assert (pkg_dir / ANEEL_FILENAME).exists()
    assert not (tmp_path / "web").exists()

    man = json.loads((pkg_dir / ANEEL_MANIFEST_FILENAME).read_text(encoding="utf-8"))
    gz_bytes = (pkg_dir / ANEEL_FILENAME).read_bytes()
    assert man["schema_version"] == ANEEL_SCHEMA_VERSION
    assert man["status"] == "aguardando_coleta"
    assert man["sha256"] == hashlib.sha256(gz_bytes).hexdigest().lower()
    assert man["size_bytes"] == len(gz_bytes)
    assert man["uncompressed_size_bytes"] == 2
    assert json.loads(gzip.decompress(gz_bytes).decode("utf-8")) == {}
    assert man["embedded_in_wheel"] is True

    # Valida artefatos commitados em src/campo_br/data/
    real_pkg = ROOT / "src" / "campo_br" / "data"
    real_man = json.loads((real_pkg / ANEEL_MANIFEST_FILENAME).read_text(encoding="utf-8"))
    real_gz = (real_pkg / ANEEL_FILENAME).read_bytes()
    assert real_man["schema_version"] == ANEEL_SCHEMA_VERSION
    assert real_man["status"] == "aguardando_coleta"
    assert real_man["sha256"] == hashlib.sha256(real_gz).hexdigest().lower()
    assert real_man["size_bytes"] == len(real_gz)
    for nota in real_man["notas"]:
        assert detect_pii_in_string(nota) is None

    # write_aneel_artifacts com web_out_dir opcional grava em ambos
    web_dir = tmp_path / "web_aneel"
    write_aneel_artifacts(
        {},
        pkg_data_dir=pkg_dir,
        web_out_dir=web_dir,
        gerado_em="2027-01-02T00:00:00-03:00",
        status="aguardando_coleta",
        data_referencia="2027-01-02",
    )
    assert (web_dir / ANEEL_MANIFEST_FILENAME).exists()
    assert (web_dir / ANEEL_FILENAME).exists()


def test_a4_class_ranking_and_1n_rural_uc_priority(tmp_path: Path) -> None:
    # 1. A4 Verde FP: "Serviço Público" antes de "Não se aplica" e "Rural" -> "Rural" vence!
    rows_order_a = [
        "DIST-A;11111111000101;REH 1/2026;2026-01-01;2026-12-31;"
        "Tarifa de Aplicação;B2;Convencional;Rural;Rural;Não se aplica;"
        "Não se aplica;MWh;Não se aplica;400,00;200,00",
        "DIST-A;11111111000101;REH 1/2026;2026-01-01;2026-12-31;"
        "Tarifa de Aplicação;A4;Verde;Serviço Público;Não se aplica;Não se aplica;"
        "Fora ponta;MWh;Não se aplica;900,00;900,00",
        "DIST-A;11111111000101;REH 1/2026;2026-01-01;2026-12-31;"
        "Tarifa de Aplicação;A4;Verde;Não se aplica;Não se aplica;Não se aplica;"
        "Fora ponta;MWh;Não se aplica;300,00;200,00",
        "DIST-A;11111111000101;REH 1/2026;2026-01-01;2026-12-31;"
        "Tarifa de Aplicação;A4;Verde;Rural;Rural;Não se aplica;"
        "Fora ponta;MWh;Não se aplica;150,00;250,00",
        # DIST-B: apenas A4 de classe não elegível (Serviço Público) -> omite a4_fp
        "DIST-B;22222222000102;REH 2/2026;2026-01-01;2026-12-31;"
        "Tarifa de Aplicação;B2;Convencional;Rural;Rural;Não se aplica;"
        "Não se aplica;MWh;Não se aplica;350,00;250,00",
        "DIST-B;22222222000102;REH 2/2026;2026-01-01;2026-12-31;"
        "Tarifa de Aplicação;A4;Verde;Serviço Público;Água, esgoto e saneamento;Não se aplica;"
        "Fora ponta;MWh;Não se aplica;800,00;800,00",
    ]
    tarifas_a = _write_csv(tmp_path / "t_a.csv", _tarifa_header(), rows_order_a)
    tarifas_b = _write_csv(tmp_path / "t_b.csv", _tarifa_header(), list(reversed(rows_order_a)))

    # 2. 1:N ordering: DIST-A (0 rural, 50000 total) vs DIST-B (1000 rural, 1200 total)
    indger = _write_csv(
        tmp_path / "indger_prio.csv",
        "NumCNPJ;SigAgente;NomAgente;NomTipoOutorga;CodMunicipioIBGE;QtdUCAtivo;QtdUCAtivoRural",
        [
            "11111111000101;DIST-A;Dist A;Concessionária;3106200;50000;0",
            "22222222000102;DIST-B;Dist B;Permissionária;3106200;1200;1000",
        ],
    )
    pa, _, _, _ = aggregate_aneel_files(
        tarifas_csv=tarifas_a, indger_csv=indger, data_referencia=date(2026, 6, 1)
    )
    pb, _, _, _ = aggregate_aneel_files(
        tarifas_csv=tarifas_b, indger_csv=indger, data_referencia=date(2026, 6, 1)
    )
    assert pa == pb
    assert pa["dists"]["1"]["s"] == "DIST-A"
    assert pa["dists"]["1"]["a4_fp"] == "0.4000"  # Rural/Rural venceu!
    assert pa["dists"]["2"]["s"] == "DIST-B"
    assert "a4_fp" not in pa["dists"]["2"]
    # DIST-B (id=2, 1000 UCs rurais) vence DIST-A (id=1, 0 UCs rurais / 50000 totais)
    assert pa["muni"]["3106200"] == [2, 1]
