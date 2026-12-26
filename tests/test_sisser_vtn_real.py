"""Testes de integridade e Zero-PII sobre os snapshots reais VTN 2026 e SISSER/PSR."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import re
import shutil
import subprocess
import urllib.error
from decimal import Decimal
from email.message import Message
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest

from campo_br.catalog._fs import assert_safe_https_gov_url, stream_https_to_file_nofollow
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


class _FakeHttpResponse:
    def __init__(self, payload: bytes) -> None:
        self._buf = io.BytesIO(payload)

    def read(self, size: int = -1) -> bytes:
        return self._buf.read(size)

    def __enter__(self) -> _FakeHttpResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


class _FakeOpener:
    def __init__(self, result: bytes | Exception) -> None:
        self._result = result

    def open(self, req: object, timeout: float = 30.0) -> _FakeHttpResponse:
        if isinstance(self._result, Exception):
            raise self._result
        return _FakeHttpResponse(self._result)


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://dados.gov.br/dataset.csv",
        "https://evil-gov.br/dataset.csv",
        "https://user:pass@dados.gov.br/dataset.csv",
        r"https://dados.gov.br\@evil.com/dataset.csv",
        "https://127.0.0.1/dataset.csv",
        "https://[::1]/dataset.csv",
        "https://dados.gov.br:8443/dataset.csv",
    ],
)
def test_assert_safe_https_gov_url_rejects_unsafe(bad_url: str) -> None:
    with pytest.raises(ValueError):
        assert_safe_https_gov_url(bad_url)


def test_stream_https_to_file_nofollow_is_atomic(tmp_path: Path) -> None:
    dest = tmp_path / "snapshot.bin"
    dest.write_bytes(b"dados-validos-anteriores")
    url = "https://dados.agricultura.gov.br/resource.csv"

    # 1. Erro HTTP preserva arquivo pré-existente e não deixa .tmp
    http_err = urllib.error.HTTPError(url, 503, "Service Unavailable", Message(), None)
    with (
        patch("campo_br.catalog._fs.build_no_redirect_opener", return_value=_FakeOpener(http_err)),
        pytest.raises(urllib.error.HTTPError),
    ):
        stream_https_to_file_nofollow(url, dest)
    assert dest.read_bytes() == b"dados-validos-anteriores"
    assert list(tmp_path.glob("*.tmp")) == []

    # 2. Redirect bloqueado preserva arquivo pré-existente
    redir_err = urllib.error.HTTPError(url, 302, "Redirect bloqueado", Message(), None)
    with (
        patch("campo_br.catalog._fs.build_no_redirect_opener", return_value=_FakeOpener(redir_err)),
        pytest.raises(urllib.error.HTTPError),
    ):
        stream_https_to_file_nofollow(url, dest)
    assert dest.read_bytes() == b"dados-validos-anteriores"
    assert list(tmp_path.glob("*.tmp")) == []

    # 3. Excesso de max_bytes preserva arquivo pré-existente e limpa .tmp
    with (
        patch(
            "campo_br.catalog._fs.build_no_redirect_opener",
            return_value=_FakeOpener(b"0123456789ABCDEF"),
        ),
        pytest.raises(RuntimeError, match="excedeu limite"),
    ):
        stream_https_to_file_nofollow(url, dest, max_bytes=8)
    assert dest.read_bytes() == b"dados-validos-anteriores"
    assert list(tmp_path.glob("*.tmp")) == []

    # 4. Sucesso promove atomicamente o novo conteúdo
    with patch(
        "campo_br.catalog._fs.build_no_redirect_opener",
        return_value=_FakeOpener(b"novo-snapshot-ok"),
    ):
        written = stream_https_to_file_nofollow(url, dest, max_bytes=64)
    assert written == len(b"novo-snapshot-ok")
    assert dest.read_bytes() == b"novo-snapshot-ok"
    assert list(tmp_path.glob("*.tmp")) == []


def test_webmcp_sisser_hydration_and_accent_filter_parity() -> None:
    node = shutil.which("node")
    assert node is not None, "Node.js v22 obrigatório para teste WebMCP SISSER."

    py_man, py_all = get_sisser_municipio("1100015")
    _, py_cafe = get_sisser_municipio("1100015", cultura="cafe")
    assert len(py_all) >= 2
    assert [r.cultura for r in py_cafe] == ["Café"]

    sisser_man = json.loads((WEB_DATA / "sisser" / "sisser-manifest.json").read_text("utf-8"))
    sisser_gz = (WEB_DATA / "sisser" / "sisser-resumo.json.gz").read_bytes()
    muni_man = json.loads((WEB_DATA / "municipios-manifest.json").read_text("utf-8"))
    muni_gz = (WEB_DATA / "municipios-agro.json.gz").read_bytes()

    js_code = """
    import fs from "node:fs";
    import { registerCampoWebMcpTools } from "./web/js/webmcp.js";
    import { loadMunicipiosCatalog } from "./web/js/catalogs.js";

    const { sisserMan, sisserBytes, muniMan, muniBytes } = JSON.parse(fs.readFileSync(0, "utf8"));
    globalThis.fetch = async (url) => {
      const u = String(url);
      if (u.endsWith("municipios-manifest.json")) {
        return new Response(JSON.stringify(muniMan), { status: 200 });
      }
      if (u.endsWith("municipios-agro.json.gz")) {
        return new Response(new Uint8Array(muniBytes), { status: 200 });
      }
      if (u.endsWith("sisser-manifest.json")) {
        return new Response(JSON.stringify(sisserMan), { status: 200 });
      }
      if (u.endsWith("sisser-resumo.json.gz")) {
        return new Response(new Uint8Array(sisserBytes), { status: 200 });
      }
      return new Response("", { status: 404 });
    };

    const tools = new Map();
    Object.defineProperty(globalThis, "navigator", {
      value: {
        modelContext: {
          registerTool: (def) => tools.set(def.name, def),
        },
      },
      configurable: true,
    });
    const muniCatalog = await loadMunicipiosCatalog();
    await registerCampoWebMcpTools({}, muniCatalog);
    const sisserTool = tools.get("consultar_sisser_municipio");
    const unwrap = (r) => (r?.ok === true && "resultado" in r ? r.resultado : r);
    const allRes = unwrap(await sisserTool.execute({ code_muni: 1100015 }));
    const cafeRes = unwrap(await sisserTool.execute({ code_muni: 1100015, cultura: "cafe" }));
    console.log(JSON.stringify({ allRes, cafeRes }));
    """
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_code],
        input=json.dumps(
            {
                "sisserMan": sisser_man,
                "sisserBytes": list(sisser_gz),
                "muniMan": muni_man,
                "muniBytes": list(muni_gz),
            }
        ),
        capture_output=True,
        text=True,
        check=True,
        cwd=ROOT,
    )
    out: dict[str, Any] = json.loads(proc.stdout)
    all_res = out["allRes"]
    cafe_res = out["cafeRes"]

    assert all_res["status"] == py_man.status
    assert all_res["total"] == len(py_all)
    assert all_res["series"] == [r.model_dump(mode="json") for r in py_all]
    assert all_res["series"][0]["indenizacao_total_brl"] == "0.00"
    assert all_res["series"][0]["sinistralidade_pct"] is None

    assert cafe_res["total"] == len(py_cafe)
    assert cafe_res["series"] == [r.model_dump(mode="json") for r in py_cafe]
