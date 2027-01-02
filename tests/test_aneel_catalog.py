"""Testes do catálogo offline seguro ANEEL (WBS 15.2)."""

from __future__ import annotations

import gzip
import hashlib
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from campo_br.catalog import (
    ANEEL_DATA_FILENAME,
    ANEEL_MANIFEST_FILENAME,
    AneelManifest,
    clear_aneel_cache,
    get_aneel_manifest,
    get_aneel_municipio,
)


def _sample_payload() -> dict[str, Any]:
    return {
        "dists": {
            "1": {
                "s": "CEMIG-D",
                "n": "CEMIG Distribuição",
                "t": "concessionaria",
                "reh": "REH 200/2026",
                "vi": "2026-05-28",
                "vf": "2027-05-27",
                "b2_tusd": "0.4123",
                "b2_te": "0.2891",
                "b2": "0.7014",
                "a4_fp": "0.4510",
            },
            "2": {
                "s": "COOP-A",
                "n": "Cooperativa Rural Alpha",
                "t": "permissionaria",
                "vi": "2026-01-01",
                "b2_tusd": "0.3000",
                "b2_te": "0.2000",
                "b2": "0.5000",
            },
        },
        "muni": {
            "3106200": [1, 2],
        },
    }


def _make_snapshot(
    out_dir: Path,
    payload: dict[str, Any],
    *,
    status: str = "ok",
    raw_bytes_override: bytes | None = None,
    tamper_sha: bool = False,
    tamper_size: bool = False,
    tamper_uncomp: bool = False,
) -> tuple[Path, dict[str, Any], bytes]:
    out_dir.mkdir(parents=True, exist_ok=True)
    uncomp = (
        raw_bytes_override
        if raw_bytes_override is not None
        else json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True).encode(
            "utf-8"
        )
    )
    comp = gzip.compress(uncomp, compresslevel=9, mtime=0)
    sha = hashlib.sha256(comp).hexdigest().lower()
    if tamper_sha:
        sha = ("0" if sha[0] != "0" else "1") + sha[1:]
    manifest: dict[str, Any] = {
        "schema_version": "campo-br-aneel-v1",
        "status": status,
        "gerado_em": "2027-01-02T12:00:00-03:00",
        "data_referencia": "2027-01-02",
        "fonte": "ANEEL — Tarifas Homologadas e INDGER (Dados Abertos)",
        "license": "Dados Abertos ANEEL (Lei 12.527/2011)",
        "source_url": (
            "https://dadosabertos.aneel.gov.br/dataset/tarifas-distribuidoras-energia-eletrica"
        ),
        "filename": ANEEL_DATA_FILENAME,
        "sha256": sha,
        "size_bytes": len(comp) + (1 if tamper_size else 0),
        "uncompressed_size_bytes": len(uncomp) + (1 if tamper_uncomp else 0),
        "distribuidoras_count": len(payload.get("dists", {})) if isinstance(payload, dict) else 0,
        "municipios_count": len(payload.get("muni", {})) if isinstance(payload, dict) else 0,
        "embedded_in_wheel": True,
        "notas": [],
    }
    (out_dir / ANEEL_DATA_FILENAME).write_bytes(comp)
    (out_dir / ANEEL_MANIFEST_FILENAME).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    return out_dir, manifest, comp


def test_lookup_1n_and_explicit_distribuidora(tmp_path: Path) -> None:
    aneel_dir, _, _ = _make_snapshot(tmp_path / "aneel", _sample_payload())
    manifest, ctx = get_aneel_municipio(3106200, local_dir=aneel_dir)
    assert manifest.status == "ok"
    assert ctx is not None
    assert ctx.uf == "MG"
    assert ctx.distribuidora_principal.sigla == "CEMIG-D"
    assert ctx.distribuidora_principal.b2_brl_kwh == Decimal("0.7014")
    assert ctx.distribuidora_principal.a4_verde_fp_brl_kwh == Decimal("0.4510")
    assert [alt.sigla for alt in ctx.alternativas] == ["COOP-A"]

    # Seleção explícita por sigla ou ID promove distribuidora alternativa
    _, ctx_alt = get_aneel_municipio("3106200", distribuidora="coop-a", local_dir=aneel_dir)
    assert ctx_alt is not None
    assert ctx_alt.distribuidora_principal.sigla == "COOP-A"
    assert ctx_alt.distribuidora_principal.a4_verde_fp_brl_kwh is None
    assert [alt.sigla for alt in ctx_alt.alternativas] == ["CEMIG-D"]

    _, ctx_id = get_aneel_municipio("3106200", distribuidora="2", local_dir=aneel_dir)
    assert ctx_id is not None
    assert ctx_id.distribuidora_principal.dist_id == 2

    # Município sem entrada -> None
    _, ctx_miss = get_aneel_municipio("3550308", local_dir=aneel_dir)
    assert ctx_miss is None


def test_aguardando_coleta_env_override_and_cache(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    clear_aneel_cache()
    embedded = get_aneel_manifest()
    assert embedded.status == "aguardando_coleta"
    _, ctx_wait = get_aneel_municipio("3106200")
    assert ctx_wait is None

    aneel_dir, _, _ = _make_snapshot(tmp_path / "env_aneel", _sample_payload())
    monkeypatch.setenv("CAMPO_BR_ANEEL_DIR", str(aneel_dir))
    clear_aneel_cache()
    manifest, ctx = get_aneel_municipio("3106200")
    assert manifest.status == "ok"
    assert ctx is not None
    assert ctx.distribuidora_principal.sigla == "CEMIG-D"


def test_security_symlink_sha256_sizes_float_nan_and_static_errors(tmp_path: Path) -> None:
    # Symlink fail-closed
    good_dir, _, _ = _make_snapshot(tmp_path / "good", _sample_payload())
    sym_dir = tmp_path / "sym"
    sym_dir.mkdir()
    (sym_dir / ANEEL_MANIFEST_FILENAME).write_text(
        (good_dir / ANEEL_MANIFEST_FILENAME).read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (sym_dir / ANEEL_DATA_FILENAME).symlink_to(good_dir / ANEEL_DATA_FILENAME)
    with pytest.raises(ValueError, match="Acesso seguro recusado"):
        get_aneel_municipio("3106200", local_dir=sym_dir)

    # SHA-256 divergente
    sha_dir, _, _ = _make_snapshot(tmp_path / "bad_sha", _sample_payload(), tamper_sha=True)
    with pytest.raises(ValueError, match="SHA-256 inválido"):
        get_aneel_municipio("3106200", local_dir=sha_dir)

    # size_bytes divergente
    sz_dir, _, _ = _make_snapshot(tmp_path / "bad_sz", _sample_payload(), tamper_size=True)
    with pytest.raises(ValueError, match="Tamanho inválido"):
        get_aneel_municipio("3106200", local_dir=sz_dir)

    # uncompressed_size_bytes divergente
    u_dir, _, _ = _make_snapshot(tmp_path / "bad_u", _sample_payload(), tamper_uncomp=True)
    with pytest.raises(ValueError, match="Tamanho descompactado inválido"):
        get_aneel_municipio("3106200", local_dir=u_dir)

    # Float literal e constantes NaN/Infinity/-Infinity rejeitados
    for raw in (
        b'{"dists":{"1":{"b2":0.7}},"muni":{}}',
        b'{"dists":{"1":{"b2":NaN}},"muni":{}}',
        b'{"dists":{"1":{"b2":Infinity}},"muni":{}}',
        b'{"dists":{"1":{"b2":-Infinity}},"muni":{}}',
    ):
        f_dir, _, _ = _make_snapshot(
            tmp_path / f"f_{hash(raw) & 0xFFFF}", {}, raw_bytes_override=raw
        )
        with pytest.raises(ValueError, match="float não permitido"):
            get_aneel_municipio("3106200", local_dir=f_dir)

    # Código IBGE inválido sem eco bruto
    sentinel = "9999-SECRET"
    with pytest.raises(ValueError, match="Código IBGE inválido") as exc:
        get_aneel_municipio(sentinel)
    assert sentinel not in str(exc.value)

    # Distribuidora com controle / >60 chars sem eco bruto
    for bad_dist in ("CEMIG\n", "x" * 61):
        with pytest.raises(ValueError, match="Identificador de distribuidora inválido"):
            get_aneel_municipio("3106200", distribuidora=bad_dist, local_dir=good_dir)

    # AneelManifest valida filename e sha256 sem eco bruto
    _, man_dict, _ = _make_snapshot(tmp_path / "man_val", _sample_payload())
    with pytest.raises(ValidationError, match="Nome de arquivo ANEEL inválido") as fn_exc:
        AneelManifest.model_validate({**man_dict, "filename": "secret_evil.gz"})
    assert "secret_evil.gz" not in fn_exc.value.errors()[0]["msg"]
    bad_sha = "z" * 64
    with pytest.raises(ValidationError, match="SHA-256 inválido") as sh_exc:
        AneelManifest.model_validate({**man_dict, "sha256": bad_sha})
    assert bad_sha not in sh_exc.value.errors()[0]["msg"]
