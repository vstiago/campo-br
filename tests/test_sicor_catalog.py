"""Testes do catálogo offline seguro SICOR/PROAGRO (O_NOFOLLOW + SHA-256 + fallback UF)."""

from __future__ import annotations

import gzip
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from campo_br.catalog import (
    SICOR_AVISO_PADRAO,
    SICOR_DATA_FILENAME,
    SICOR_MANIFEST_FILENAME,
    SicorManifest,
    clear_sicor_cache,
    get_sicor_manifest,
    get_sicor_municipio,
)
from campo_br.catalog.sicor import _load_sicor_map_embedded


def _make_snapshot(
    out_dir: Path,
    payload: dict[str, Any],
    *,
    status: str = "ok",
    raw_bytes_override: bytes | None = None,
) -> tuple[Path, dict[str, Any], bytes]:
    out_dir.mkdir(parents=True, exist_ok=True)
    uncompressed = (
        raw_bytes_override
        if raw_bytes_override is not None
        else json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode(
            "utf-8"
        )
    )
    compressed = gzip.compress(uncompressed, compresslevel=9, mtime=0)
    sha = hashlib.sha256(compressed).hexdigest().lower()
    manifest: dict[str, Any] = {
        "schema_version": "campo-br-sicor-v1",
        "status": status,
        "gerado_em": "2027-01-02T04:00:00-03:00",
        "fonte": "Banco Central do Brasil — SICOR/PROAGRO (Dados Abertos)",
        "license": "Dados Abertos BCB (Lei 12.527/2011)",
        "source_url": (
            "https://www.bcb.gov.br/estabilidadefinanceira/creditorural?modalAberto=sobre_sicor"
        ),
        "safra_credito": "2025/2026",
        "safras_proagro": ["2022/2023", "2023/2024", "2024/2025"],
        "min_n_bucket": 10,
        "min_n_quartis": 20,
        "filename": SICOR_DATA_FILENAME,
        "sha256": sha,
        "size_bytes": len(compressed),
        "uncompressed_size_bytes": len(uncompressed),
        "ufs_count": len(payload.get("juros_uf", {})),
        "municipios_count": len(payload.get("ifs_muni", {})),
        "ifs_count": len(payload.get("ifs", {})),
        "proagro_series_count": sum(len(v) for v in payload.get("proagro_uf", {}).values()),
        "embedded_in_wheel": True,
        "notas": ["Snapshot sintético de teste."],
    }
    (out_dir / SICOR_DATA_FILENAME).write_bytes(compressed)
    (out_dir / SICOR_MANIFEST_FILENAME).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return out_dir, manifest, compressed


def _sample_payload() -> dict[str, Any]:
    return {
        "ifs": {
            "1": ["Banco do Brasil S.A.", "banco_publico"],
            "2": ["Sicoob (Sistema Cooperativo)", "cooperativa"],
        },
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
                        "z_pct": "4.00",
                        "vl_ha": "2100.00",
                    }
                },
                "pronamp": {
                    "custeio": {
                        "n": 18,
                        "vol": "9000000.00",
                        "p50": "8.25",
                        "pos_pct": "11.11",
                        "z_pct": "0.00",
                    }
                },
                "demais": {
                    "custeio": {
                        "n": 40,
                        "vol": "80000000.00",
                        "p25": "11.50",
                        "p50": "12.75",
                        "p75": "13.90",
                        "mp": "12.60",
                        "pos_pct": "25.00",
                        "z_pct": "0.00",
                    }
                },
            }
        },
        "ifs_uf": {
            "MT": {
                "pronaf": [
                    [1, 15, "60.00", "64.00", "5.00"],
                    [2, 10, "40.00", "36.00", "5.25"],
                ],
                "pronamp": [[1, 18, "100.00", "100.00", "8.25"]],
                "demais": [
                    [1, 25, "62.50", "70.00", "12.50"],
                    [2, 15, "37.50", "30.00", None],
                ],
            }
        },
        "ifs_muni": {
            "5107925": {
                "pronaf": {"n": 25, "p50": "5.00", "ifs": [[2, 15, "60.00"], [1, 10, "40.00"]]},
                # Presente propositalmente para confirmar que 'empresarial' prioriza ifs_uf!
                "demais": {"n": 12, "ifs": [[2, 12, "100.00"]]},
            }
        },
        "proagro_uf": {
            "MT": [
                {
                    "c": "cafe_arabica",
                    "m": "proagro_mais",
                    "n": 15,
                    "enq": "300000.00",
                    "adic": "15000.00",
                    "cop": 3,
                    "fcop": "20.00",
                    "cob": "18000.00",
                    "sin_adic": "120.00",
                    "sin_cust": "6.00",
                },
                {
                    "c": "soja",
                    "m": "proagro_tradicional",
                    "n": 20,
                    "enq": "500000.00",
                    "adic": "25000.00",
                    "cop": 2,
                    "fcop": "10.00",
                    "cob": "10000.00",
                    "sin_adic": "40.00",
                    "sin_cust": "2.00",
                },
            ]
        },
    }


def _assert_no_float_recursive(value: Any) -> None:
    assert not isinstance(value, float), f"Float encontrado: {value!r}"
    if isinstance(value, dict):
        for v in value.values():
            _assert_no_float_recursive(v)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _assert_no_float_recursive(item)


def test_lookup_municipal_hit_decimal_and_culture_filter(tmp_path: Path) -> None:
    sicor_dir, _, _ = _make_snapshot(tmp_path / "sicor", _sample_payload())
    manifest, ctx = get_sicor_municipio(
        "5107925",
        programa="pronaf",
        finalidade="Custeio",
        cultura="Café Arábica",
        local_dir=sicor_dir,
    )
    assert manifest.status == "ok"
    assert ctx is not None
    assert ctx.uf == "MT"
    assert ctx.nivel_geografico_ifs == "municipio"
    assert ctx.escopo_ifs == "credito_publico_e_proagro"
    assert ctx.aviso_legal == SICOR_AVISO_PADRAO
    assert len(ctx.instituicoes_ativas) == 2
    assert ctx.instituicoes_ativas[0].nome == "Sicoob (Sistema Cooperativo)"
    assert ctx.instituicoes_ativas[0].participacao_ops_pct == Decimal("60.00")
    assert ctx.instituicoes_ativas[0].participacao_vol_pct is None
    assert ctx.instituicoes_ativas[0].taxa_p50_pct is None

    assert ctx.taxa_praticada is not None
    assert ctx.taxa_praticada.n_operacoes == 25
    assert ctx.taxa_praticada.p50_pct == Decimal("5.00")
    assert ctx.taxa_praticada.valor_medio_ha_brl == Decimal("2100.00")

    # Filtro de cultura sem acentos e case-insensitive
    assert len(ctx.proagro_resumo) == 1
    assert ctx.proagro_resumo[0].cultura == "cafe_arabica"
    assert ctx.proagro_resumo[0].sinistralidade_sobre_adicional_pct == Decimal("120.00")

    _assert_no_float_recursive(ctx.model_dump(mode="python"))


def test_fallback_municipio_to_uf_and_empresarial_prefers_uf(tmp_path: Path) -> None:
    sicor_dir, _, _ = _make_snapshot(tmp_path / "sicor", _sample_payload())

    # PRONAMP não está em ifs_muni para 5107925 -> fallback automático para ifs_uf
    _, ctx_pronamp = get_sicor_municipio("5107925", programa="pronamp", local_dir=sicor_dir)
    assert ctx_pronamp is not None
    assert ctx_pronamp.nivel_geografico_ifs == "uf"
    assert ctx_pronamp.escopo_ifs == "universo_completo_uf"
    assert ctx_pronamp.instituicoes_ativas[0].participacao_vol_pct == Decimal("100.00")
    assert ctx_pronamp.instituicoes_ativas[0].taxa_p50_pct == Decimal("8.25")
    assert ctx_pronamp.taxa_praticada is not None
    assert ctx_pronamp.taxa_praticada.p25_pct is None
    assert ctx_pronamp.taxa_praticada.p75_pct is None

    # 'empresarial' prioriza ifs_uf (evita viés da Seção 3), mesmo havendo 'demais' em ifs_muni
    _, ctx_emp = get_sicor_municipio("5107925", programa="empresarial", local_dir=sicor_dir)
    assert ctx_emp is not None
    assert ctx_emp.programa == "empresarial"
    assert ctx_emp.nivel_geografico_ifs == "uf"
    assert ctx_emp.escopo_ifs == "universo_completo_uf"
    assert ctx_emp.instituicoes_ativas[0].nome == "Banco do Brasil S.A."
    assert ctx_emp.instituicoes_ativas[1].taxa_p50_pct is None
    assert ctx_emp.taxa_praticada is not None
    assert ctx_emp.taxa_praticada.programa == "demais"
    assert ctx_emp.taxa_praticada.p50_pct == Decimal("12.75")

    # 'demais' explícito ainda usa ifs_muni quando disponível
    _, ctx_demais = get_sicor_municipio("5107925", programa="demais", local_dir=sicor_dir)
    assert ctx_demais is not None
    assert ctx_demais.nivel_geografico_ifs == "municipio"
    assert ctx_demais.escopo_ifs == "credito_publico_e_proagro"


def test_aguardando_coleta_and_empty_slice_return_none(tmp_path: Path) -> None:
    # Real embedded snapshot (WBS 14.1 initial aguardando_coleta)
    clear_sicor_cache()
    real_manifest, real_ctx = get_sicor_municipio("5107925")
    assert real_manifest.status == "aguardando_coleta"
    assert real_ctx is None

    # UF sem dados no snapshot ok -> None
    sicor_dir, _, _ = _make_snapshot(tmp_path / "sicor", _sample_payload())
    man, ctx_sp = get_sicor_municipio("3550308", local_dir=sicor_dir)
    assert man.status == "ok"
    assert ctx_sp is None


def test_symlink_sha256_size_and_float_rejections(tmp_path: Path) -> None:
    sicor_dir, man_dict, gz_bytes = _make_snapshot(tmp_path / "sicor", _sample_payload())

    # 1. Symlink no manifesto (dangling)
    dangling_dir = tmp_path / "dangling"
    dangling_dir.mkdir()
    (dangling_dir / SICOR_MANIFEST_FILENAME).symlink_to(tmp_path / "inexistente.json")
    with pytest.raises(ValueError, match="Acesso seguro recusado"):
        get_sicor_manifest(local_dir=dangling_dir)

    # 2. Symlink no arquivo .json.gz
    sym_dir = tmp_path / "sym_data"
    sym_dir.mkdir()
    (sym_dir / SICOR_MANIFEST_FILENAME).write_text(
        (sicor_dir / SICOR_MANIFEST_FILENAME).read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (sym_dir / SICOR_DATA_FILENAME).symlink_to(sicor_dir / SICOR_DATA_FILENAME)
    with pytest.raises(ValueError, match="Acesso seguro recusado"):
        get_sicor_municipio("5107925", local_dir=sym_dir)

    # 3. Divergência de SHA-256 (mesmo tamanho)
    bad_sha = bytearray(gz_bytes)
    bad_sha[-1] ^= 0xFF
    (sicor_dir / SICOR_DATA_FILENAME).write_bytes(bytes(bad_sha))
    with pytest.raises(ValueError, match="SHA-256"):
        get_sicor_municipio("5107925", local_dir=sicor_dir)

    # 4. Divergência de tamanho compactado
    (sicor_dir / SICOR_DATA_FILENAME).write_bytes(gz_bytes + b"\x00")
    with pytest.raises(ValueError, match="Tamanho inválido"):
        get_sicor_municipio("5107925", local_dir=sicor_dir)

    # 5. Divergência de tamanho descompactado
    (sicor_dir / SICOR_DATA_FILENAME).write_bytes(gz_bytes)
    bad_uncomp = dict(man_dict, uncompressed_size_bytes=man_dict["uncompressed_size_bytes"] + 5)
    (sicor_dir / SICOR_MANIFEST_FILENAME).write_text(
        json.dumps(bad_uncomp, indent=2) + "\n", encoding="utf-8"
    )
    with pytest.raises(ValueError, match="Tamanho descompactado inválido"):
        get_sicor_municipio("5107925", local_dir=sicor_dir)

    # 6. Float literal no JSON é rejeitado antes de hidratar modelos
    float_dir, _, _ = _make_snapshot(
        tmp_path / "float_dir",
        {},
        raw_bytes_override=b'{"juros_uf":{"MT":{"pronaf":{"custeio":{"n":10,"vol":12.34}}}}}',
    )
    with pytest.raises(ValueError, match="float não permitido"):
        get_sicor_municipio("5107925", local_dir=float_dir)

    # 7. Validação de filename traversal e sha256 em SicorManifest
    with pytest.raises(ValueError, match="Nome de arquivo SICOR inválido"):
        SicorManifest.model_validate({**man_dict, "filename": "../evil.json.gz"})
    with pytest.raises(ValueError, match="SHA-256 inválido"):
        SicorManifest.model_validate({**man_dict, "sha256": "z" * 64})


def test_invalid_ibge_env_var_and_clear_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValueError, match="booleano"):
        get_sicor_municipio(True)
    with pytest.raises(ValueError, match="7 dígitos"):
        get_sicor_municipio("123")
    with pytest.raises(ValueError, match="7 dígitos"):
        get_sicor_municipio("510792⁵")

    # Cache em memória e clear_sicor_cache()
    clear_sicor_cache()
    assert _load_sicor_map_embedded.cache_info().currsize == 0
    _ = get_sicor_manifest()
    _ = get_sicor_municipio("5107925")
    assert _load_sicor_map_embedded.cache_info().currsize == 1
    clear_sicor_cache()
    assert _load_sicor_map_embedded.cache_info().currsize == 0

    # Variável de ambiente CAMPO_BR_SICOR_DIR
    sicor_dir, _, _ = _make_snapshot(tmp_path / "env_sicor", _sample_payload())
    monkeypatch.setenv("CAMPO_BR_SICOR_DIR", str(sicor_dir))
    manifest, ctx = get_sicor_municipio("5107925", programa="pronaf")
    assert manifest.status == "ok"
    assert ctx is not None
    assert ctx.nivel_geografico_ifs == "municipio"


def test_programa_none_consistent_and_rejects_nan_constant(tmp_path: Path) -> None:
    payload = _sample_payload()
    # ifs_muni tem APENAS pronamp; juros_uf tem pronaf E pronamp
    payload["ifs_muni"] = {
        "5107925": {
            "pronamp": {"n": 18, "p50": "8.25", "ifs": [[1, 18, "100.00"]]},
        }
    }
    sicor_dir, _, _ = _make_snapshot(tmp_path / "sicor_prog", payload)
    _, ctx = get_sicor_municipio("5107925", programa=None, local_dir=sicor_dir)
    assert ctx is not None
    assert ctx.programa == "pronamp"
    assert ctx.nivel_geografico_ifs == "municipio"
    assert ctx.taxa_praticada is not None
    assert ctx.taxa_praticada.programa == "pronamp"
    assert ctx.taxa_praticada.p50_pct == Decimal("8.25")

    nan_dir, _, _ = _make_snapshot(
        tmp_path / "nan_dir",
        {},
        raw_bytes_override=b'{"juros_uf":{"MT":{"pronaf":{"custeio":{"n":10,"vol":NaN}}}}}',
    )
    with pytest.raises(ValueError, match="float não permitido"):
        get_sicor_municipio("5107925", local_dir=nan_dir)
