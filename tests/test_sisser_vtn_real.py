"""Testes de integridade e Zero-PII sobre os snapshots reais VTN 2026 e SISSER/PSR."""

from __future__ import annotations

import gzip
import hashlib
import json
import re
from decimal import Decimal
from pathlib import Path

from campo_br.catalog.sisser import get_sisser_manifest, get_sisser_municipio
from campo_br.catalog.vtn import get_vtn_manifest, get_vtn_municipio

ROOT = Path(__file__).resolve().parent.parent
PKG_DATA = ROOT / "src" / "campo_br" / "data"
WEB_DATA = ROOT / "web" / "data"

_FORBIDDEN_SISSER_TOKENS = (
    "NM_RAZAO_SOCIAL",
    "NM_SEGURADO",
    "NR_DOCUMENTO_SEGURADO",
    "NR_PROPOSTA",
    "ID_PROPOSTA",
    "NR_APOLICE",
    "CD_PROCESSO_SUSEP",
    "LATITUDE",
    "LONGITUDE",
    "NR_GRAU_LAT",
    "NR_MIN_LAT",
    "NR_SEG_LAT",
    "NR_DECIMAL_LATITUDE",
    "NR_DECIMAL_LONGITUDE",
)
_CPF_RE = re.compile(r"(?:\b\d{3}\.\d{3}\.\d{3}-\d{2}\b|\*{3}\.\d{3}\.\d{3}-\*{2})")
_CNPJ_RE = re.compile(r"\b\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2}\b")


def test_real_sisser_manifest_and_zero_pii() -> None:
    manifest = get_sisser_manifest()
    assert manifest.status == "ok"
    assert manifest.embedded_in_wheel is True
    assert manifest.size_bytes < 500 * 1024
    assert manifest.municipios_count > 1000
    assert manifest.series_count >= manifest.municipios_count

    pkg_gz = PKG_DATA / "sisser-resumo.json.gz"
    web_gz = WEB_DATA / "sisser" / "sisser-resumo.json.gz"
    assert pkg_gz.read_bytes() == web_gz.read_bytes()
    assert hashlib.sha256(pkg_gz.read_bytes()).hexdigest().lower() == manifest.sha256

    decompressed = gzip.decompress(pkg_gz.read_bytes()).decode("utf-8")
    upper_text = decompressed.upper()
    for token in _FORBIDDEN_SISSER_TOKENS:
        assert token not in upper_text, f"Coluna sensível vazou no artefato SISSER: {token}"
    assert _CPF_RE.search(decompressed) is None, "Padrão CPF encontrado no artefato SISSER"
    assert _CNPJ_RE.search(decompressed) is None, "Padrão CNPJ encontrado no artefato SISSER"

    payload = json.loads(decompressed)
    assert isinstance(payload, dict)
    sample_ibge = next(iter(sorted(payload)))
    man2, items = get_sisser_municipio(sample_ibge)
    assert man2.status == "ok"
    assert len(items) >= 1
    assert items[0].codigo_ibge == sample_ibge
    assert items[0].apolices_count >= 1


def test_real_vtn_manifest_and_integrity() -> None:
    manifest = get_vtn_manifest()
    assert manifest.status == "ok"
    assert manifest.ano_referencia == 2026
    assert manifest.embedded_in_wheel is True
    assert manifest.size_bytes < 500 * 1024
    assert manifest.municipios_count >= 3000

    pkg_gz = PKG_DATA / "vtn-referencia.json.gz"
    web_gz = WEB_DATA / "vtn" / "vtn-referencia.json.gz"
    assert pkg_gz.read_bytes() == web_gz.read_bytes()
    assert hashlib.sha256(pkg_gz.read_bytes()).hexdigest().lower() == manifest.sha256

    payload = json.loads(gzip.decompress(pkg_gz.read_bytes()).decode("utf-8"))
    assert len(payload) == manifest.municipios_count

    for ibge, row in payload.items():
        assert len(ibge) == 7 and ibge.isdigit()
        apt = row["aptidoes_brl_ha"]
        assert set(apt.keys()) == {
            "lavoura_aptidao_boa",
            "lavoura_aptidao_regular",
            "lavoura_aptidao_restrita",
            "pastagem_plantada",
            "silvicultura_pastagem_natural",
            "preservacao_fauna_flora",
        }
        has_any = False
        for val in apt.values():
            if val is not None:
                has_any = True
                dec = Decimal(val)
                assert dec > Decimal("0")
                assert dec < Decimal("1000000")
        assert has_any

    # Spot check via loader oficial (Sorriso/MT ou Porto Acre/AC)
    vtn_sample = get_vtn_municipio("1200807")  # Porto Acre/AC
    assert vtn_sample is not None
    assert vtn_sample.uf == "AC"
    assert vtn_sample.ano_referencia == 2026
    assert vtn_sample.aptidoes_brl_ha.lavoura_aptidao_boa is not None
    assert vtn_sample.aptidoes_brl_ha.lavoura_aptidao_boa > Decimal("0")
