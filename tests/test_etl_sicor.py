"""Testes do ETL Zero-PII SICOR/PROAGRO (BCB) — 7 salvaguardas, Decimal, O_NOFOLLOW e SHA-256."""

from __future__ import annotations

import gzip
import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from scripts.etl_sicor import (
    SICOR_FILENAME,
    SICOR_MANIFEST_FILENAME,
    SICOR_SCHEMA_VERSION,
    TARGET_GZIP_BYTES,
    _open_csv_nofollow,
    _read_bytes_nofollow,
    aggregate_sicor_files,
    compute_financed_area_ha,
    main,
    parse_safra_window,
    write_sicor_artifacts,
)

from campo_br.catalog.municipios import list_all_municipios
from campo_br.core.zero_pii import detect_pii_in_string

ROOT = Path(__file__).resolve().parent.parent
_CNPJ_14_RE = re.compile(r"(?<!\d)\d{14}(?!\d)")
_CNPJ_FMT_RE = re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")


def _write_gz_csv(path: Path, header: str, rows: list[str], *, encoding: str = "utf-8") -> Path:
    content = "\n".join([header, *rows]) + "\n"
    path.write_bytes(gzip.compress(content.encode(encoding), compresslevel=6, mtime=0))
    return path


def _write_plain_csv(path: Path, header: str, rows: list[str], *, encoding: str = "utf-8") -> Path:
    content = "\n".join([header, *rows]) + "\n"
    path.write_bytes(content.encode(encoding))
    return path


def _assert_no_floats(obj: Any) -> None:
    assert not isinstance(obj, float), f"Float proibido encontrado no payload: {obj!r}"
    if isinstance(obj, dict):
        for k, v in obj.items():
            assert k not in {"min", "max"}, f"Chave proibida min/max encontrada: {k!r}"
            _assert_no_floats(v)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_floats(item)


def test_parse_safra_window_validation() -> None:
    start, end = parse_safra_window("2025/2026")
    assert start.isoformat() == "2025-07-01"
    assert end.isoformat() == "2026-06-30"
    with pytest.raises(ValueError, match="Formato de safra inválido"):
        parse_safra_window("2025-2026")
    with pytest.raises(ValueError, match="consecutivo"):
        parse_safra_window("2024/2026")


def test_financed_area_formula_bcb() -> None:
    # VL_AREA_INFORMADA * VL_PARC_CREDITO / (VL_PARC_CREDITO + VL_REC_PROPRIO)
    area = compute_financed_area_ha(
        area_informada=Decimal("100"),
        vl_parc_credito=Decimal("300000"),
        vl_rec_proprio=Decimal("100000"),
    )
    assert area == Decimal("75")

    # Prefere VL_AREA_FINANC quando presente e > 0
    area_direct = compute_financed_area_ha(
        area_informada=Decimal("100"),
        vl_parc_credito=Decimal("300000"),
        vl_rec_proprio=Decimal("100000"),
        area_financ=Decimal("82.50"),
    )
    assert area_direct == Decimal("82.50")

    # Área zero / crédito zero -> None
    assert (
        compute_financed_area_ha(
            area_informada=Decimal("0"),
            vl_parc_credito=Decimal("1000"),
            vl_rec_proprio=Decimal("0"),
        )
        is None
    )


def test_safeguards_1_2_3_4_5_and_zero_pii(tmp_path: Path) -> None:
    ifs_csv = _write_plain_csv(
        tmp_path / "IFsSicor.csv",
        "#CNPJ_IF;NOME_IF;SEGMENTO_IF",
        [
            "00000000000191;Banco do Brasil S.A. - 00.000.000/0001-91;Banco Público",
            "11111111000101;COOP CRED SICOOB NORTE;Cooperativa",
            "22222222000102;COOP CRED SICOOB SUL;Cooperativa",
            "33333333000103;Banco Privado Pequeno S.A.;Banco Privado",
        ],
    )
    programa_csv = _write_plain_csv(
        tmp_path / "Programa.csv",
        "#CODIGO;DESCRICAO",
        [
            "0001;PRONAF",
            "0050;PRONAMP",
            "0999;Sem programa específico",
        ],
    )
    emp_csv = _write_plain_csv(
        tmp_path / "Empreendimento.csv",
        "#CODIGO;FINALIDADE;ATIVIDADE;PRODUTO",
        [
            "100;Custeio;Agrícola;Soja",
            "200;Custeio;Pecuária;Bovinos",
            "300;Investimento;Agrícola;Milho",
        ],
    )
    encargo_csv = _write_plain_csv(
        tmp_path / "TipoEncargoFinanceiro.csv",
        "#CODIGO;DESCRICAO",
        [
            "1;Taxa pré-fixada",
            "2;Taxa pós-fixada Selic",
        ],
    )
    comp_rows: list[str] = []
    reneg_rows: list[str] = []
    op_rows: list[str] = []

    op_header = (
        "#REF_BACEN;#NU_ORDEM;DT_EMISSAO;CD_ESTADO;AGENCIA_IF;CNPJ_IF;NM_BENEFICIARIO;"
        "CD_PROGRAMA;CD_EMPREENDIMENTO;VL_PARC_CREDITO;VL_REC_PROPRIO;VL_JUROS;"
        "CD_TIPO_ENCARG_FINANC;VL_AREA_INFORMADA;VL_AREA_FINANC;IN_RENEGOCIACAO"
    )

    # 20 ops PRONAF custeio agrícola pré-fixadas válidas (taxas 1..20 -> P25=5.75, P50=10.50,
    # P75=15.25): 12 no BB e 8 em 2 coops Sicoob (4+4 -> consolidadas = 8, < 10, suprimidas).
    for idx in range(1, 21):
        ref = f"RB2025{idx:05d}"
        if idx <= 12:
            cnpj = "00000000000191"
        elif idx <= 16:
            cnpj = "11111111000101"
        else:
            cnpj = "22222222000102"
        # Variar formato de data nos limites exatos da safra 2025/2026
        if idx == 1:
            dt = "2025-07-01"
        elif idx == 2:
            dt = "30/06/2026"
        elif idx == 3:
            dt = "20260115"
        else:
            dt = "2025-11-10"
        op_rows.append(
            f"{ref};1;{dt};51;9999;{cnpj};FULANO DE TAL {idx};0001;100;"
            f"100000,00;100000,00;{idx},00;1;100,00;;N"
        )
        comp_rows.append(f"{ref};1;5107925")

    # 2 pós-fixadas + 2 taxa zero no mesmo bucket PRONAF/custeio/MT (total n=24)
    for idx in range(21, 23):
        ref = f"RB2025{idx:05d}"
        op_rows.append(
            f"{ref};1;2025-10-01;51;9999;00000000000191;CICRANO {idx};0001;100;"
            f"100000,00;0,00;18,00;2;50,00;;N"
        )
        comp_rows.append(f"{ref};1;5107925")
    for idx in range(23, 25):
        ref = f"RB2025{idx:05d}"
        op_rows.append(
            f"{ref};1;2025-10-01;51;9999;00000000000191;BELTRANO {idx};0001;100;"
            f"100000,00;0,00;0,00;1;50,00;;N"
        )
        comp_rows.append(f"{ref};1;5107925")

    # Fora da janela (devem ser ignoradas por Salvaguarda 1)
    op_rows.append(
        "RBOUT00001;1;2025-06-30;51;9999;00000000000191;FORA ANTES;0001;100;"
        "999999,00;0,00;99,00;1;10,00;;N"
    )
    op_rows.append(
        "RBOUT00002;1;2026-07-01;51;9999;00000000000191;FORA DEPOIS;0001;100;"
        "999999,00;0,00;99,00;1;10,00;;N"
    )

    # Renegociações (devem ser excluídas por Salvaguarda 2)
    reneg_rows.append("RBRENEG001")
    op_rows.append(
        "RBRENEG001;1;2025-09-01;51;9999;00000000000191;RENEG LISTA;0001;100;"
        "500000,00;0,00;45,00;1;10,00;;N"
    )
    op_rows.append(
        "RBRENEG002;1;2025-09-01;51;9999;00000000000191;RENEG FLAG;0001;100;"
        "500000,00;0,00;45,00;1;10,00;;S"
    )

    # Bucket PRONAMP investimento agrícola com n=9 (< 10): suprimido totalmente!
    for idx in range(1, 10):
        ref = f"RBSUP{idx:05d}"
        op_rows.append(
            f"{ref};1;2025-08-15;51;9999;33333333000103;SUP {idx};0050;300;"
            f"80000,00;0,00;8,00;1;40,00;;N"
        )

    # Bucket demais com n=12 total, apenas 4 pré-fixadas válidas e 8 pós-fixadas -> sem quartis/mp
    for idx in range(1, 13):
        ref = f"RBDEM{idx:05d}"
        enc = "1" if idx <= 4 else "2"
        op_rows.append(
            f"{ref};1;2025-08-20;52;9999;00000000000191;DEM {idx};0999;100;"
            f"200000,00;0,00;12,00;{enc};100,00;50,00;N"
        )

    op_gz = _write_gz_csv(tmp_path / "SICOR_OPERACAO_BASICA_ESTADO_2025.gz", op_header, op_rows)
    comp_gz = _write_gz_csv(
        tmp_path / "SICOR_COMPLEMENTO_OPERACAO_BASICA.gz",
        "#REF_BACEN;#NU_ORDEM;CD_IBGE",
        comp_rows,
    )
    reneg_gz = _write_gz_csv(
        tmp_path / "SICOR_LISTA_RENEGOCIACAO.gz",
        "#REF_BACEN",
        reneg_rows,
    )

    payload, uncomp, comp, stats = aggregate_sicor_files(
        operacao_files=[op_gz],
        safra_credito="2025/2026",
        complemento_csv=comp_gz,
        renegociacao_csv=reneg_gz,
        ifs_csv=ifs_csv,
        programa_csv=programa_csv,
        empreendimento_csv=emp_csv,
        tipo_encargo_csv=encargo_csv,
    )

    # Determinismo gzip & zero float / zero min/max
    _assert_no_floats(payload)
    assert stats["reneg_excluded"] == 2
    assert gzip.decompress(comp) == uncomp

    # --- Verifica juros_uf MT pronaf custeio ---
    mt_pronaf_custeio = payload["juros_uf"]["MT"]["pronaf"]["custeio"]
    assert mt_pronaf_custeio["n"] == 24
    assert mt_pronaf_custeio["vol"] == "2400000.00"
    assert mt_pronaf_custeio["p25"] == "5.75"
    assert mt_pronaf_custeio["p50"] == "10.50"
    assert mt_pronaf_custeio["p75"] == "15.25"
    assert mt_pronaf_custeio["mp"] == "10.50"
    assert mt_pronaf_custeio["pos_pct"] == "8.33"
    assert mt_pronaf_custeio["z_pct"] == "8.33"
    # Área financiada: 20*(100*100k/200k)=1000 ha + 2*50 + 2*50 = 1200 ha; vol=2.4M -> 2000.00/ha
    assert mt_pronaf_custeio["vl_ha"] == "2000.00"

    # --- GO/demais/custeio (n=12 total, 4 pré-fixadas válidas -> sem quartis/mp) ---
    # VL_AREA_FINANC=50 foi usado diretamente (12*200k / (12*50) = 4000.00)
    go_demais = payload["juros_uf"]["GO"]["demais"]["custeio"]
    assert go_demais["n"] == 12
    assert go_demais["pos_pct"] == "66.67"
    assert go_demais["z_pct"] == "0.00"
    assert "p50" not in go_demais
    assert "p25" not in go_demais
    assert "p75" not in go_demais
    assert "mp" not in go_demais
    assert go_demais["vl_ha"] == "4000.00"

    # --- Verifica supressão k=10 (MT pronamp investimento tinha 9 ops) ---
    assert "pronamp" not in payload["juros_uf"]["MT"]
    assert "pronamp" not in payload["ifs_uf"]["MT"]

    # --- Verifica ifs_uf e ifs_muni: BB sobrevive, Sicoob(8 < 10) e Privado(9 < 10) suprimidos ---
    assert len(payload["ifs"]) == 1
    bb_id, bb_meta = next(iter(payload["ifs"].items()))
    assert bb_meta == ["Banco do Brasil S.A.", "banco_publico"]
    assert payload["ifs_muni"]["5107925"]["pronaf"]["ifs"][0][0] == int(bb_id)

    # --- Zero-PII estrito ---
    raw_json = uncomp.decode("utf-8")
    for forbidden in (
        "RB202500001",
        "RBRENEG001",
        "FULANO DE TAL",
        "AGENCIA_IF",
        "9999",
        "REF_BACEN",
        "NU_ORDEM",
        "00000000000191",
        "11111111000101",
        "22222222000102",
        "33333333000103",
    ):
        assert forbidden not in raw_json
    assert _CNPJ_14_RE.search(raw_json) is None
    assert _CNPJ_FMT_RE.search(raw_json) is None
    for nome, _seg in payload["ifs"].values():
        assert detect_pii_in_string(nome) is None

    # Determinismo entre duas execuções idênticas
    _, uncomp2, comp2, _ = aggregate_sicor_files(
        operacao_files=[op_gz],
        safra_credito="2025/2026",
        complemento_csv=comp_gz,
        renegociacao_csv=reneg_gz,
        ifs_csv=ifs_csv,
        programa_csv=programa_csv,
        empreendimento_csv=emp_csv,
        tipo_encargo_csv=encargo_csv,
    )
    assert uncomp == uncomp2
    assert comp == comp2


def test_safeguards_4_5_pec_no_vl_ha_and_quartis_band(tmp_path: Path) -> None:
    emp_csv = _write_plain_csv(
        tmp_path / "Empreendimento.csv",
        "#CODIGO;FINALIDADE;ATIVIDADE;PRODUTO",
        ["1;Custeio;Pecuária;Bovinos"],
    )
    enc_csv = _write_plain_csv(
        tmp_path / "TipoEncargoFinanceiro.csv",
        "#CODIGO;DESCRICAO",
        ["1;Taxa pré-fixada"],
    )
    ifs_csv = _write_plain_csv(
        tmp_path / "IFsSicor.csv",
        "#CNPJ_IF;NOME_IF;SEGMENTO_IF",
        [
            "11111111000101;Coop Sicoob Alpha;Cooperativa",
            "22222222000102;Coop Sicoob Beta;Cooperativa",
        ],
    )
    op_rows: list[str] = []
    # 12 ops pecuária custeio (6+6 em 2 coops Sicoob -> consolidam para 12 >= 10!)
    # Deve emitir p50, OMITIR p25/p75 (10 <= n < 20) e OMITIR vl_ha (pecuária, não agrícola).
    for idx in range(1, 13):
        cnpj = "11111111000101" if idx <= 6 else "22222222000102"
        op_rows.append(f"RB{idx:04d};1;2025-10-10;43;{cnpj};0001;1;10000,00;0,00;{idx},00;1;50,00")
    op_csv = _write_plain_csv(
        tmp_path / "ops.csv",
        "REF_BACEN;NU_ORDEM;DT_EMISSAO;CD_ESTADO;CNPJ_IF;CD_PROGRAMA;"
        "CD_EMPREENDIMENTO;VL_PARC_CREDITO;VL_REC_PROPRIO;VL_JUROS;"
        "CD_TIPO_ENCARG_FINANC;VL_AREA_INFORMADA",
        op_rows,
    )
    payload, _, _, _ = aggregate_sicor_files(
        operacao_files=[op_csv],
        safra_credito="2025/2026",
        ifs_csv=ifs_csv,
        empreendimento_csv=emp_csv,
        tipo_encargo_csv=enc_csv,
    )
    _assert_no_floats(payload)
    bucket = payload["juros_uf"]["RS"]["pronaf"]["custeio"]
    assert bucket["n"] == 12
    assert bucket["p50"] == "6.50"
    assert "p25" not in bucket
    assert "p75" not in bucket
    assert "vl_ha" not in bucket
    # Duas cooperativas Sicoob consolidadas sob única entrada
    assert payload["ifs"] == {"1": ["Sicoob (Sistema Cooperativo)", "cooperativa"]}
    assert payload["ifs_uf"]["RS"]["pronaf"] == [[1, 12, "100.00", "100.00", "6.50"]]


def test_safeguard_6_proagro_multi_safra_and_zero_denominators(tmp_path: Path) -> None:
    emp_csv = _write_plain_csv(
        tmp_path / "Empreendimento.csv",
        "#CODIGO;FINALIDADE;ATIVIDADE;PRODUTO",
        [
            "10;Custeio;Agrícola;Soja",
            "20;Custeio;Agrícola;Milho",
        ],
    )
    seguro_csv = _write_plain_csv(
        tmp_path / "TipoSeguro.csv",
        "#CODIGO;DESCRICAO",
        [
            "1;PROAGRO Mais",
            "2;PROAGRO Tradicional",
        ],
    )

    op_rows: list[str] = []
    parcelas_rows: list[str] = []
    cop_rows: list[str] = []
    sumula_rows: list[str] = []

    # 12 ops PROAGRO Mais (PRONAF soja) dentro da janela 2022/2023..2024/2025
    for idx in range(1, 13):
        ref = f"PM{idx:04d}"
        dt = "2022-09-01" if idx <= 4 else ("2023-10-01" if idx <= 8 else "2025-02-01")
        op_rows.append(f"{ref};1;{dt};RS;0001;10;10000,00;1")
        parcelas_rows.append(f"{ref};1;10000,00;500,00")
        if idx <= 3:
            cop_rows.append(f"{ref};1")
        if idx <= 2:
            # Cobertura deferida: 4000 + 2000 = 6000
            sumula_rows.append(f"{ref};1;4000,00;DEFERIDO") if idx == 1 else sumula_rows.append(
                f"{ref};1;2000,00;PARCIALMENTE DEFERIDO"
            )
        if idx == 3:
            # COP indeferida NÃO deve entrar na cobertura deferida!
            sumula_rows.append(f"{ref};1;9999,00;INDEFERIDO")

    # 10 ops PROAGRO Tradicional (demais milho) com adicional=0 -> omite sin_adic
    for idx in range(1, 11):
        ref = f"PT{idx:04d}"
        op_rows.append(f"{ref};1;2024-03-01;RS;0999;20;20000,00;2")
        parcelas_rows.append(f"{ref};1;20000,00;0,00")
        if idx == 1:
            cop_rows.append(f"{ref};1")
            # Testa soma de VL_COB_CRED_DEFERIDO + VL_COB_REC_PROP_DEFERIDO
            sumula_rows.append(f"{ref};1;1500,00;500,00;DEFERIDO")

    # Fora da janela fechada (2021/2022 e 2025/2026) -> ignoradas!
    op_rows.append("OLD001;1;2022-06-30;RS;0001;10;10000,00;1")
    op_rows.append("NEW001;1;2025-07-01;RS;0001;10;10000,00;1")

    op_gz = _write_gz_csv(
        tmp_path / "ops.gz",
        "REF_BACEN;NU_ORDEM;DT_EMISSAO;SG_UF;CD_PROGRAMA;CD_EMPREENDIMENTO;"
        "VL_PARC_CREDITO;CD_TIPO_SEGURO",
        op_rows,
    )
    parcelas_gz = _write_gz_csv(
        tmp_path / "SICOR_PARCELAS_PROAGRO.gz",
        "REF_BACEN;NU_ORDEM;VL_ENQUADRADO;VL_ADICIONAL",
        parcelas_rows,
    )
    cop_gz = _write_gz_csv(tmp_path / "SICOR_COP_BASICO.gz", "REF_BACEN;NU_ORDEM", cop_rows)
    sumula_gz = _write_gz_csv(
        tmp_path / "SICOR_SUMULA_JULGAMENTO.gz",
        "REF_BACEN;NU_ORDEM;VL_COBERTURA_DEFERIDA;DECISAO",
        [r for r in sumula_rows if r.count(";") == 3],
    )
    # Segundo arquivo de súmula para testar colunas separadas cred/rec_prop
    sumula_split_csv = _write_plain_csv(
        tmp_path / "sumula_split.csv",
        "REF_BACEN;NU_ORDEM;VL_COB_CRED_DEFERIDO;VL_COB_REC_PROP_DEFERIDO;DECISAO",
        [r for r in sumula_rows if r.count(";") == 4],
    )

    payload, _, _, _ = aggregate_sicor_files(
        operacao_files=[op_gz],
        safra_credito="2025/2026",
        safras_proagro=("2022/2023", "2023/2024", "2024/2025"),
        parcelas_proagro_csv=parcelas_gz,
        cop_csv=cop_gz,
        sumula_csv=sumula_gz,
        empreendimento_csv=emp_csv,
        tipo_seguro_csv=seguro_csv,
    )
    _assert_no_floats(payload)
    rows = {(r["c"], r["m"]): r for r in payload["proagro_uf"]["RS"]}

    soja_mais = rows[("soja", "proagro_mais")]
    assert soja_mais["n"] == 12
    assert soja_mais["enq"] == "120000.00"
    assert soja_mais["adic"] == "6000.00"
    assert soja_mais["cop"] == 3
    assert soja_mais["fcop"] == "25.00"
    assert soja_mais["cob"] == "6000.00"
    assert soja_mais["sin_adic"] == "100.00"
    assert soja_mais["sin_cust"] == "5.00"

    milho_trad = rows[("milho", "proagro_tradicional")]
    assert milho_trad["n"] == 10
    assert milho_trad["enq"] == "200000.00"
    assert milho_trad["adic"] == "0.00"
    assert milho_trad["cop"] == 1
    assert milho_trad["fcop"] == "10.00"
    assert "sin_adic" not in milho_trad  # denominador zero omitido

    # Valida também colunas split cred+rec_prop em SICOR_SUMULA_JULGAMENTO
    payload_split, _, _, _ = aggregate_sicor_files(
        operacao_files=[op_gz],
        safras_proagro=("2022/2023", "2023/2024", "2024/2025"),
        parcelas_proagro_csv=parcelas_gz,
        cop_csv=cop_gz,
        sumula_csv=sumula_split_csv,
        empreendimento_csv=emp_csv,
        tipo_seguro_csv=seguro_csv,
    )
    split_rows = {(r["c"], r["m"]): r for r in payload_split["proagro_uf"]["RS"]}
    assert split_rows[("milho", "proagro_tradicional")]["cob"] == "2000.00"
    assert split_rows[("milho", "proagro_tradicional")]["sin_cust"] == "1.00"


def test_safeguard_7_dynamic_compaction_guard() -> None:
    from scripts.etl_sicor import (
        _AggregationState,
        _build_if_payload,
        _compact_state_to_payload,
        _GroupIfBucket,
        _IfInfo,
        _IfStats,
        _serialize_json_compact,
    )

    # Volume sintético grande o suficiente para ultrapassar 250 KB gzip sem compactação
    munis = [str(m.code_muni) for m in list_all_municipios()[:5500]]
    state = _AggregationState()
    for i in range(1, 20):
        key = f"if{i:03d}"
        state.if_info_by_key[key] = _IfInfo(
            nome=f"Banco Regional {i:03d}", segmento="banco_privado"
        )
    for idx, ibge in enumerate(munis):
        gb = _GroupIfBucket(n=250 + (idx % 50), vol=Decimal("1000000.00"))
        for i in range(1, 20):
            key = f"if{i:03d}"
            gb.by_if[key] = _IfStats(
                n=10 + ((idx * 7 + i * 3) % 19),
                vol=Decimal("50000.00"),
                pre_valid_rates=[Decimal("7.50")] * 10,
            )
        state.ifs_muni[(ibge, "pronaf")] = gb

    # Confirma que sem compactação ultrapassa o alvo de 250 KB gzip
    import gzip as _gz

    raw_ifs, raw_uf, raw_muni = _build_if_payload(state, top_k_muni=None, muni_floor=10)
    raw_bytes = _serialize_json_compact(
        {"ifs": raw_ifs, "ifs_muni": raw_muni, "ifs_uf": raw_uf, "juros_uf": {}, "proagro_uf": {}}
    )
    assert len(_gz.compress(raw_bytes, compresslevel=9, mtime=0)) > TARGET_GZIP_BYTES

    payload, _uncomp, comp, notes = _compact_state_to_payload(state)
    assert len(comp) <= TARGET_GZIP_BYTES
    assert any("Compactação etapa" in n for n in notes)
    for prog_map in payload["ifs_muni"].values():
        for entry in prog_map.values():
            assert len(entry["ifs"]) <= 5


def test_symlink_rejection_and_encoding_latin1(tmp_path: Path) -> None:
    real_csv = tmp_path / "real.csv"
    real_csv.write_bytes("COL;VAL\nSão José;10,00\n".encode("latin-1"))
    with _open_csv_nofollow(real_csv) as fh:
        content = fh.read()
    assert "São José" in content

    sym = tmp_path / "sym.csv"
    sym.symlink_to(real_csv)
    with pytest.raises(ValueError, match="Symlink recusado"):
        _read_bytes_nofollow(sym)
    with pytest.raises(ValueError, match="Symlink recusado"), _open_csv_nofollow(sym):
        pass


def test_no_network_cli_and_committed_manifest_integrity(tmp_path: Path) -> None:
    pkg_dir = tmp_path / "pkg_data"
    rc = main(["--no-network", "--pkg-data-dir", str(pkg_dir)])
    assert rc == 0
    assert (pkg_dir / SICOR_MANIFEST_FILENAME).exists()
    assert (pkg_dir / SICOR_FILENAME).exists()
    assert not (tmp_path / "web").exists()

    man = json.loads((pkg_dir / SICOR_MANIFEST_FILENAME).read_text(encoding="utf-8"))
    gz_bytes = (pkg_dir / SICOR_FILENAME).read_bytes()
    assert man["schema_version"] == SICOR_SCHEMA_VERSION
    assert man["status"] == "aguardando_coleta"
    assert man["filename"] == SICOR_FILENAME
    assert man["sha256"] == hashlib.sha256(gz_bytes).hexdigest().lower()
    assert man["size_bytes"] == len(gz_bytes)
    assert man["uncompressed_size_bytes"] == 2
    assert json.loads(gzip.decompress(gz_bytes).decode("utf-8")) == {}
    assert man["min_n_bucket"] == 10
    assert man["min_n_quartis"] == 20
    assert man["embedded_in_wheel"] is True

    # Valida também os artefatos iniciais commitados em src/campo_br/data/
    real_pkg = ROOT / "src" / "campo_br" / "data"
    real_man = json.loads((real_pkg / SICOR_MANIFEST_FILENAME).read_text(encoding="utf-8"))
    real_gz = (real_pkg / SICOR_FILENAME).read_bytes()
    assert real_man["schema_version"] == SICOR_SCHEMA_VERSION
    assert real_man["sha256"] == hashlib.sha256(real_gz).hexdigest().lower()
    assert real_man["size_bytes"] == len(real_gz)
    assert real_man["status"] == "aguardando_coleta"
    for nota in real_man["notas"]:
        assert detect_pii_in_string(nota) is None

    # write_sicor_artifacts com web_out_dir opcional grava em ambos
    web_dir = tmp_path / "web_sicor"
    write_sicor_artifacts(
        {},
        pkg_data_dir=pkg_dir,
        web_out_dir=web_dir,
        gerado_em="2027-01-02T00:00:00-03:00",
        status="aguardando_coleta",
    )
    assert (web_dir / SICOR_MANIFEST_FILENAME).exists()
    assert (web_dir / SICOR_FILENAME).exists()
