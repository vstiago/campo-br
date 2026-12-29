"""Testes da WBS 8.1: Cultivares SISZARC, PGPM/PGPAF (DOU) e Auditor AGROFIT."""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import subprocess
import tomllib
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from scripts.etl_agrofit_audit import (
    ALLOWED_AGROFIT_COLUMNS,
    audit_agrofit_file,
    audit_agrofit_header,
)
from scripts.etl_agrofit_audit import main as agrofit_main
from scripts.etl_cultivares_zarc import (
    _read_bytes_nofollow as cultivares_read_nofollow,
)
from scripts.etl_cultivares_zarc import (
    main as cultivares_main,
)
from scripts.etl_cultivares_zarc import (
    normalize_cultivares_csv,
    normalize_cultivares_json,
    write_cultivares_artifacts,
)
from scripts.etl_pgpm_pgpaf import (
    _read_bytes_nofollow as pgpm_read_nofollow,
)
from scripts.etl_pgpm_pgpaf import (
    main as pgpm_main,
)

from campo_br.catalog.cultivares import (
    consultar_cultivares,
    get_cultivares_manifest,
)
from campo_br.core.zero_pii import detect_pii_in_string
from campo_br.params import (
    PgpaFEntry,
    PgpmEntry,
    load_all_parameter_versions,
    load_pgpm_pgpaf_params,
)

ROOT = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# 8.1.1 — SISZARC / Cultivares
# ---------------------------------------------------------------------------


def test_cultivares_real_aguardando_coleta_manifest_on_disk() -> None:
    pkg_dir = ROOT / "src" / "campo_br" / "data"
    web_dir = ROOT / "web" / "data" / "cultivares"

    manifest = get_cultivares_manifest()
    assert manifest.status == "aguardando_coleta"
    assert manifest.ufs_count == 0
    assert manifest.culturas_count == 0
    assert manifest.cultivares_count == 0
    assert manifest.embedded_in_wheel is True
    assert manifest.size_bytes == 22
    assert manifest.uncompressed_size_bytes == 2

    pkg_gz = (pkg_dir / "cultivares-resumo.json.gz").read_bytes()
    web_gz = (web_dir / "cultivares-resumo.json.gz").read_bytes()
    assert pkg_gz == web_gz
    assert len(pkg_gz) == 22
    assert hashlib.sha256(pkg_gz).hexdigest().lower() == manifest.sha256
    assert json.loads(gzip.decompress(pkg_gz).decode("utf-8")) == {}

    web_man = (web_dir / "cultivares-manifest.json").read_text(encoding="utf-8")
    pkg_man = (pkg_dir / "cultivares-manifest.json").read_text(encoding="utf-8")
    assert web_man == pkg_man

    # Consulta em status aguardando_coleta retorna lista vazia sem inventar cultivares
    _, items = consultar_cultivares("soja", "MT")
    assert items == []


def test_etl_cultivares_csv_json_dedupe_and_security(tmp_path: Path) -> None:
    csv_fixture = (
        "CULTURA;UF;GRUPO_CICLO;CULTIVAR;OBTENTOR_MANTENEDOR;PORTARIA;SAFRA;COLUNA_EXTRA\n"
        "Soja;MT;Grupo I;BRS 7380RR;EMBRAPA;Portaria 101/2026;2026/2027;ignorar\n"
        "Soja;mt;Grupo I;BRS 7380RR;EMBRAPA;Portaria 101/2026;2026/2027;duplicado\n"
        "Soja;MT;Grupo II;TMG 7062;TMG;Portaria 102/2026;2026/2027;ok\n"
        "Milho;PR;Precoce;AG 8088;BAYER;Portaria 103/2026;2026/2027;ok\n"
        "Soja;XX;Grupo I;UF INVALIDA;X;P1;2026/2027;ignorar\n"
    )
    index, unique_count, skipped = normalize_cultivares_csv(csv_fixture)
    assert unique_count == 3
    assert skipped == 2  # 1 duplicado + 1 UF inválida
    assert list(index.keys()) == ["MT", "PR"]
    assert [row["cultivar"] for row in index["MT"]["soja"]] == ["BRS 7380RR", "TMG 7062"]
    assert all(row["fonte"] == "MAPA SISZARC (CC-BY)" for row in index["MT"]["soja"])
    assert "COLUNA_EXTRA" not in json.dumps(index)

    # JSON fixture
    json_fixture = json.dumps(
        {
            "cultivares": [
                {
                    "cultura": "Feijão",
                    "uf": "MG",
                    "grupo_ciclo": "Grupo I",
                    "cultivar": "BRS Estilo",
                    "obtentor_mantenedor": "EMBRAPA",
                    "portaria": "Portaria 200/2026",
                    "safra": "2026/2027",
                }
            ]
        },
        ensure_ascii=False,
    )
    j_index, j_unique, j_skipped = normalize_cultivares_json(json_fixture)
    assert j_unique == 1
    assert j_skipped == 0
    assert "feijao" in j_index["MG"]

    # Escrita e leitura segura
    out_web = tmp_path / "web_cult"
    out_pkg = tmp_path / "pkg_cult"
    write_cultivares_artifacts(
        index,
        pkg_data_dir=out_pkg,
        web_out_dir=out_web,
        gerado_em="2026-12-26T10:00:00-03:00",
        status="ok",
    )
    manifest, items = consultar_cultivares("soja", "MT", grupo="Grupo II", local_dir=out_web)
    assert manifest.status == "ok"
    assert len(items) == 1
    assert items[0].cultivar == "TMG 7062"

    # CLI com --input-csv
    csv_path = tmp_path / "siszarc.csv"
    csv_path.write_text(csv_fixture, encoding="utf-8")
    out_cli_web = tmp_path / "cli_web"
    assert (
        cultivares_main(
            [
                "--input-csv",
                str(csv_path),
                "--web-out-dir",
                str(out_cli_web),
                "--pkg-data-dir",
                str(tmp_path / "cli_pkg"),
            ]
        )
        == 0
    )
    cli_man = get_cultivares_manifest(local_dir=out_cli_web)
    assert cli_man.status == "ok"
    assert cli_man.cultivares_count == 3

    # Rejeição de PII no CSV
    with pytest.raises(ValueError, match="Zero-PII"):
        normalize_cultivares_csv("CULTURA;UF;CULTIVAR\nSoja;MT;123.456.789-01\n")

    # Rejeição de symlink na leitura do ETL
    sym_csv = tmp_path / "sym.csv"
    sym_csv.symlink_to(csv_path)
    with pytest.raises(ValueError, match="Symlink recusado"):
        cultivares_read_nofollow(sym_csv)

    # Rejeição de SHA-256 inválido no loader
    gz_file = out_web / "cultivares-resumo.json.gz"
    raw = bytearray(gz_file.read_bytes())
    raw[-1] ^= 0xFF
    gz_file.write_bytes(bytes(raw))
    with pytest.raises(ValueError, match="SHA-256"):
        consultar_cultivares("soja", "MT", local_dir=out_web)

    # Rejeição de uncompressed_size_bytes divergente no loader Python
    bad_uncomp_dir = tmp_path / "bad_uncomp"
    bad_uncomp_dir.mkdir()
    good_gz = gzip.compress(b"{}", compresslevel=9, mtime=0)
    (bad_uncomp_dir / "cultivares-resumo.json.gz").write_bytes(good_gz)
    bad_uncomp_man = {
        "schema_version": "campo-br-cultivares-v1",
        "status": "ok",
        "gerado_em": "2026-12-26T10:00:00-03:00",
        "fonte": "MAPA SISZARC (CC-BY)",
        "license": "CC-BY",
        "portal_url": "https://indicadores.agricultura.gov.br/zarc/index.htm",
        "filename": "cultivares-resumo.json.gz",
        "sha256": hashlib.sha256(good_gz).hexdigest().lower(),
        "size_bytes": len(good_gz),
        "uncompressed_size_bytes": 999,
        "ufs_count": 0,
        "culturas_count": 0,
        "cultivares_count": 0,
        "embedded_in_wheel": True,
        "notas": [],
    }
    (bad_uncomp_dir / "cultivares-manifest.json").write_text(
        json.dumps(bad_uncomp_man), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="Tamanho descompactado inválido"):
        consultar_cultivares("soja", "MT", local_dir=bad_uncomp_dir)

    # ETL main() retorna 1 com stderr sanitizado em PII/JSON inválido (sem traceback)
    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{invalido", encoding="utf-8")
    assert (
        cultivares_main(
            [
                "--input-json",
                str(bad_json),
                "--web-out-dir",
                str(tmp_path / "err_web"),
                "--pkg-data-dir",
                str(tmp_path / "err_pkg"),
            ]
        )
        == 1
    )

    # Rejeição de symlink quebrado via O_NOFOLLOW
    dangling_dir = tmp_path / "dangling"
    dangling_dir.mkdir()
    (dangling_dir / "cultivares-manifest.json").symlink_to(tmp_path / "nao_existe.json")
    with pytest.raises(ValueError, match="Acesso seguro recusado"):
        get_cultivares_manifest(local_dir=dangling_dir)


def _run_node_cultivares(js_code: str, payload: dict[str, Any]) -> dict[str, Any]:
    node = shutil.which("node")
    assert node is not None
    proc = subprocess.run(
        [node, "--input-type=module", "-e", js_code],
        input=json.dumps(payload),
        capture_output=True,
        text=True,
        check=True,
        cwd=ROOT,
    )
    out = json.loads(proc.stdout)
    assert isinstance(out, dict)
    return out


def test_js_cultivares_loader_graceful_and_sha256_check(tmp_path: Path) -> None:
    # (0) aguardando_coleta degrada graciosamente
    man_wait = json.loads(
        (ROOT / "web" / "data" / "cultivares" / "cultivares-manifest.json").read_text(
            encoding="utf-8"
        )
    )
    js_wait = """
    import fs from "node:fs";
    import { loadCultivaresManifest, loadCultivaresResumo } from "./web/js/catalogs.js";
    const { manifest } = JSON.parse(fs.readFileSync(0, "utf8"));
    globalThis.fetch = async (url) => {
      if (String(url).endsWith("cultivares-manifest.json")) {
        return new Response(JSON.stringify(manifest), { status: 200 });
      }
      return new Response("", { status: 404 });
    };
    const m = await loadCultivaresManifest();
    const res = await loadCultivaresResumo();
    console.log(JSON.stringify({ status: m.status, keys: Object.keys(res.data) }));
    """
    out_wait = _run_node_cultivares(js_wait, {"manifest": man_wait})
    assert out_wait == {"status": "aguardando_coleta", "keys": []}

    # Prepara artefato válido com status="ok"
    index = {
        "MT": {
            "soja": [
                {
                    "cultura": "Soja",
                    "uf": "MT",
                    "grupo_ciclo": "Grupo I",
                    "cultivar": "BRS 7380RR",
                    "obtentor_mantenedor": "EMBRAPA",
                    "portaria": "Portaria 101/2026",
                    "safra": "2026/2027",
                    "fonte": "MAPA SISZARC (CC-BY)",
                }
            ]
        }
    }
    ok_dir = tmp_path / "js_cult_ok"
    man_ok = write_cultivares_artifacts(
        index,
        pkg_data_dir=None,
        web_out_dir=ok_dir,
        gerado_em="2026-12-26T10:00:00-03:00",
        status="ok",
    )
    valid_bytes = list((ok_dir / "cultivares-resumo.json.gz").read_bytes())

    # (a) status="ok" com .json.gz real válido
    js_ok = """
    import fs from "node:fs";
    import { loadCultivaresResumo } from "./web/js/catalogs.js";
    const { manifest, validBytes } = JSON.parse(fs.readFileSync(0, "utf8"));
    const goodArr = new Uint8Array(validBytes);
    globalThis.fetch = async (url) => {
      if (String(url).endsWith("cultivares-manifest.json")) {
        return new Response(JSON.stringify(manifest), { status: 200 });
      }
      if (String(url).endsWith("cultivares-resumo.json.gz")) {
        return new Response(goodArr, { status: 200 });
      }
      return new Response("", { status: 404 });
    };
    const res = await loadCultivaresResumo();
    console.log(JSON.stringify({ status: res.manifest.status, mtSoja: res.data.MT.soja.length }));
    """
    out_ok = _run_node_cultivares(js_ok, {"manifest": man_ok, "validBytes": valid_bytes})
    assert out_ok == {"status": "ok", "mtSoja": 1}

    # (b) falha fechada por SHA-256 divergente
    js_bad_err = """
    import fs from "node:fs";
    import { loadCultivaresResumo } from "./web/js/catalogs.js";
    const { manifest, gzBytes } = JSON.parse(fs.readFileSync(0, "utf8"));
    const arr = new Uint8Array(gzBytes);
    globalThis.fetch = async (url) => {
      if (String(url).endsWith("cultivares-manifest.json")) {
        return new Response(JSON.stringify(manifest), { status: 200 });
      }
      if (String(url).endsWith("cultivares-resumo.json.gz")) {
        return new Response(arr, { status: 200 });
      }
      return new Response("", { status: 404 });
    };
    try {
      await loadCultivaresResumo();
      console.log(JSON.stringify({ error: null }));
    } catch (err) {
      console.log(JSON.stringify({ error: String(err.message || err) }));
    }
    """
    bad_sha_man = {**man_ok, "sha256": "0" * 64}
    out_bad_sha = _run_node_cultivares(
        js_bad_err, {"manifest": bad_sha_man, "gzBytes": valid_bytes}
    )
    assert out_bad_sha["error"] and "SHA-256" in out_bad_sha["error"]

    # (c) falha fechada por size_bytes divergente
    bad_size_man = {**man_ok, "size_bytes": len(valid_bytes) + 10}
    out_bad_size = _run_node_cultivares(
        js_bad_err, {"manifest": bad_size_man, "gzBytes": valid_bytes}
    )
    assert out_bad_size["error"] and "tamanho" in out_bad_size["error"].lower()

    # (d) falha fechada por filename inválido (path traversal)
    bad_name_man = {**man_ok, "filename": "../evil.json.gz"}
    out_bad_name = _run_node_cultivares(
        js_bad_err, {"manifest": bad_name_man, "gzBytes": valid_bytes}
    )
    assert out_bad_name["error"] and "inválido" in out_bad_name["error"].lower()

    # (e) retry único cache: "no-store" quando cache local estiver corrompido
    js_retry = """
    import fs from "node:fs";
    import { CULTIVARES_CACHE_NAME, loadCultivaresResumo } from "./web/js/catalogs.js";
    const { manifest, validBytes } = JSON.parse(fs.readFileSync(0, "utf8"));
    const goodArr = new Uint8Array(validBytes);
    const badArr = new Uint8Array(goodArr);
    badArr[badArr.length - 1] ^= 0xff;
    let manifestPutCount = 0;
    let shardPutCount = 0;
    const fetchCalls = [];
    const store = new Map();
    globalThis.caches = {
      async open(name) {
        return {
          async match(url) {
            if (name === CULTIVARES_CACHE_NAME && url.endsWith("cultivares-resumo.json.gz")) {
              return new Response(store.get(url) ?? badArr, { status: 200 });
            }
            return undefined;
          },
          async put(url, resp) {
            if (String(url).endsWith("-manifest.json")) {
              manifestPutCount += 1;
            } else {
              shardPutCount += 1;
            }
            store.set(url, new Uint8Array(await resp.arrayBuffer()));
          },
        };
      },
    };
    globalThis.fetch = async (url, init) => {
      const u = String(url);
      fetchCalls.push({ url: u, cache: init?.cache ?? null });
      if (u.endsWith("cultivares-manifest.json")) {
        return new Response(JSON.stringify(manifest), { status: 200 });
      }
      if (u.endsWith("cultivares-resumo.json.gz")) {
        return new Response(goodArr, { status: 200 });
      }
      return new Response("", { status: 404 });
    };
    const res = await loadCultivaresResumo();
    console.log(JSON.stringify({
      mtSoja: res.data.MT.soja.length,
      manifestPutCount,
      shardPutCount,
      fetchCalls,
    }));
    """
    out_retry = _run_node_cultivares(js_retry, {"manifest": man_ok, "validBytes": valid_bytes})
    assert out_retry["mtSoja"] == 1
    assert out_retry["manifestPutCount"] == 1
    assert out_retry["shardPutCount"] == 1
    gz_calls = [
        c for c in out_retry["fetchCalls"] if c["url"].endswith("cultivares-resumo.json.gz")
    ]
    assert len(gz_calls) == 1
    assert gz_calls[0]["cache"] == "no-store"


# ---------------------------------------------------------------------------
# 8.1.2 — PGPM / PGPAF (Portarias DOU)
# ---------------------------------------------------------------------------


def test_pgpm_pgpaf_toml_verified_entries_and_no_floats() -> None:
    toml_path = ROOT / "src" / "campo_br" / "data" / "pgpm-pgpaf-2026-12.toml"
    raw = tomllib.loads(toml_path.read_text(encoding="utf-8"))

    def _assert_no_float(obj: Any, path: str = "$") -> None:
        assert not isinstance(obj, float), f"Float encontrado em {path}: {obj!r}"
        if isinstance(obj, dict):
            for k, v in obj.items():
                _assert_no_float(v, f"{path}.{k}")
        elif isinstance(obj, list):
            for i, v in enumerate(obj):
                _assert_no_float(v, f"{path}[{i}]")

    _assert_no_float(raw)

    # Garante que load_all_parameter_versions() não misturou pgpm-pgpaf-*.toml
    stat_versions = [item.meta.version for item in load_all_parameter_versions()]
    assert stat_versions == ["2026-12", "2027-01"]

    cat = load_pgpm_pgpaf_params()
    assert cat.pgpaf_meta.portaria == "Portaria SAF/MDA nº 380, de 8 de dezembro de 2026"
    assert cat.pgpaf_meta.vigencia_inicio == date(2026, 12, 10)
    assert cat.pgpaf_meta.vigencia_fim == date(2027, 1, 9)
    assert len(cat.pgpaf) == 62

    # Verifica bônus aritmético em todas as entradas com preço de garantia/mercado
    cestas = [e for e in cat.pgpaf if e.produto == "Cesta de produtos"]
    assert len(cestas) == 5
    for c in cestas:
        assert c.preco_garantia is None
        assert c.preco_mercado is None
        assert c.unidade == "NSA"

    for e in cat.pgpaf:
        assert detect_pii_in_string(e.produto) is None
        if e.preco_garantia is not None and e.preco_mercado is not None:
            calc = (
                (e.preco_garantia - e.preco_mercado) * Decimal("100") / e.preco_garantia
            ).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            assert abs(calc - e.bonus_pct) <= Decimal("0.05")

    # Verifica linhas PGPM incluindo ano bissexto 2028-02-29
    assert len(cat.pgpm) == 39
    leap_entries = [p for p in cat.pgpm if p.vigencia_fim == date(2028, 2, 29)]
    assert len(leap_entries) == 2
    for pm in cat.pgpm:
        assert pm.vigencia_inicio <= pm.vigencia_fim
        assert detect_pii_in_string(pm.produto) is None
        assert detect_pii_in_string(pm.regiao) is None
        if "Oeste da BA" in pm.regiao or "Oeste BA" in pm.regiao:
            assert pm.nota is not None

    # Spot-checks de valores oficiais
    soja = next(p for p in cat.pgpm if p.produto == "Soja")
    assert soja.preco_anterior == Decimal("71.04")
    assert soja.preco_minimo == Decimal("76.34")
    cafe = next(p for p in cat.pgpm if p.produto == "Café arábica")
    assert cafe.preco_minimo == Decimal("792.53")
    assert cafe.portaria == "Portaria MAPA nº 895/2026"


def test_pgpm_pgpaf_strict_validation_and_etl_roundtrip(tmp_path: Path) -> None:
    # Rejeita float
    with pytest.raises(ValidationError, match="float"):
        PgpaFEntry(
            produto="ALHO",
            uf="BA",
            unidade="kg",
            preco_garantia=14.80,  # type: ignore[arg-type]
            preco_mercado=Decimal("14.56"),
            bonus_pct=Decimal("1.62"),
        )

    # Rejeita bool
    with pytest.raises(ValidationError, match="booleano"):
        PgpaFEntry(
            produto="ALHO",
            uf="BA",
            unidade="kg",
            preco_garantia=True,  # type: ignore[arg-type]
            preco_mercado=Decimal("14.56"),
            bonus_pct=Decimal("1.62"),
        )

    # Rejeita bônus inconsistente (> 0.05 p.p.)
    with pytest.raises(ValidationError, match="Bônus PGPAF inconsistente"):
        PgpaFEntry(
            produto="ALHO",
            uf="BA",
            unidade="kg",
            preco_garantia=Decimal("14.80"),
            preco_mercado=Decimal("14.56"),
            bonus_pct=Decimal("5.00"),
        )

    # Rejeita vigência invertida
    with pytest.raises(ValidationError, match="vigencia_inicio"):
        PgpmEntry(
            produto="Soja",
            regiao="Brasil",
            especificacao="Padrão básico",
            unidade="saca de 60 kg",
            preco_anterior=Decimal("71.04"),
            preco_minimo=Decimal("76.34"),
            vigencia_inicio=date(2027, 12, 31),
            vigencia_fim=date(2027, 1, 1),
            portaria="Portaria teste",
            ufs=["MT"],
        )

    # ETL round-trip com fixture CSV oficial
    pgpaf_csv = tmp_path / "pgpaf.csv"
    pgpm_csv = tmp_path / "pgpm.csv"
    meta_json = tmp_path / "meta.json"
    out_toml = tmp_path / "out.toml"

    pgpaf_csv.write_text(
        "produto;uf;unidade;preco_garantia;preco_mercado;bonus_pct\n"
        "ALHO;BA;kg;14,80;14,56;1,62\n"
        "Cesta de produtos;AL;NSA;;;6,78\n",
        encoding="utf-8",
    )
    pgpm_csv.write_text(
        "produto;regiao;especificacao;unidade;preco_anterior;preco_minimo;"
        "vigencia_inicio;vigencia_fim;portaria;ufs\n"
        "Soja;Brasil;Padrão básico;saca de 60 kg;71,04;76,34;"
        "2027-01-01;2027-12-31;Portaria MAPA nº 934/2026;MT,PR,RS\n",
        encoding="utf-8",
    )
    meta_json.write_text(
        json.dumps(
            {
                "meta": {
                    "version": "pgpm-pgpaf-fixture",
                    "effective_from": "2026-12-10",
                    "provisional": False,
                    "description": "Fixture",
                    "legal_sources": ["DOU teste"],
                },
                "pgpaf_meta": {
                    "portaria": "Portaria teste",
                    "dou_publicacao": "DOU teste",
                    "mes_referencia_precos": "2026-11",
                    "vigencia_inicio": "2026-12-10",
                    "vigencia_fim": "2027-01-09",
                    "revoga": "Portaria anterior",
                    "base_legal": "Decreto nº 5.996/2006",
                    "provisional": False,
                },
            }
        ),
        encoding="utf-8",
    )

    assert (
        pgpm_main(
            [
                "--pgpaf-csv",
                str(pgpaf_csv),
                "--pgpm-csv",
                str(pgpm_csv),
                "--meta-json",
                str(meta_json),
                "--output",
                str(out_toml),
            ]
        )
        == 0
    )
    parsed = tomllib.loads(out_toml.read_text(encoding="utf-8"))
    assert len(parsed["pgpaf"]) == 2
    assert len(parsed["pgpm"]) == 1
    assert parsed["pgpaf"][0]["preco_garantia"] == "14.80"

    # Bloqueio de path traversal em load_pgpm_pgpaf_params()
    for bad_ver in (
        "../../../pyproject",
        "pgpm-pgpaf-2026-12/../x",
        "../2026-12",
        "",
        "pgpm-pgpaf-2026-12.toml",
    ):
        with pytest.raises(ValueError, match="Versão PGPM/PGPAF inválida"):
            load_pgpm_pgpaf_params(bad_ver)

    bad_non_str: Any = 123
    with pytest.raises(ValueError, match="Versão PGPM/PGPAF inválida"):
        load_pgpm_pgpaf_params(bad_non_str)

    # Rejeita PII em meta_json retornando exit code 1 sem traceback
    pii_meta = tmp_path / "pii_meta.json"
    pii_meta.write_text(
        json.dumps(
            {
                "meta": {
                    "version": "pgpm-pgpaf-fixture",
                    "effective_from": "2026-12-10",
                    "provisional": False,
                    "description": "Contato 123.456.789-01",
                    "legal_sources": ["DOU teste"],
                },
                "pgpaf_meta": {
                    "portaria": "Portaria teste",
                    "dou_publicacao": "DOU teste",
                    "mes_referencia_precos": "2026-11",
                    "vigencia_inicio": "2026-12-10",
                    "vigencia_fim": "2027-01-09",
                    "revoga": "Portaria anterior",
                    "base_legal": "Decreto nº 5.996/2006",
                    "provisional": False,
                },
            }
        ),
        encoding="utf-8",
    )
    assert (
        pgpm_main(
            [
                "--pgpaf-csv",
                str(pgpaf_csv),
                "--pgpm-csv",
                str(pgpm_csv),
                "--meta-json",
                str(pii_meta),
                "--output",
                str(tmp_path / "pii_out.toml"),
            ]
        )
        == 1
    )

    # Rejeita symlink
    sym_csv = tmp_path / "sym_pgpaf.csv"
    sym_csv.symlink_to(pgpaf_csv)
    with pytest.raises(ValueError, match="Symlink recusado"):
        pgpm_read_nofollow(sym_csv)


# ---------------------------------------------------------------------------
# 8.1.3 — AGROFIT Auditor de Schema (Lei nº 14.785/2023 / ADR-002)
# ---------------------------------------------------------------------------


def test_agrofit_schema_auditor_allowlist_and_fail_closed(tmp_path: Path) -> None:
    real_header = (
        "NR_REGISTRO;MARCA_COMERCIAL;FORMULACAO;INGREDIENTE_ATIVO;"
        "TITULAR_DE_REGISTRO;CLASSE;MODO_DE_ACAO;CULTURA;"
        "PRAGA_NOME_CIENTIFICO;PRAGA_NOME_COMUM;EMPRESA_PAIS_TIPO;"
        "CLASSE_TOXICOLOGICA;CLASSE_AMBIENTAL;ORGANICOS;SITUACAO\n"
    )
    report = audit_agrofit_header(real_header)
    assert report["status"] == "ok"
    assert report["columns_count"] == 15
    assert report["missing_allowed_columns"] == []
    assert set(report["columns"]) == ALLOWED_AGROFIT_COLUMNS

    ok_csv = tmp_path / "agrofit_ok.csv"
    ok_csv.write_text(real_header, encoding="utf-8")
    assert agrofit_main(["--csv", str(ok_csv)]) == 0

    for bad_col in (
        "DOSE",
        "DOSE_HA",
        "DOSAGEM",
        "POSOLOGIA",
        "RECOMENDACAO_USO",
        "CARENCIA",
        "RECEITA_AGRONOMICA",
        "INTERVALO_SEGURANCA",
        "MISTURA_TANQUE",
        "BULA_TEXTO",
        "VOLUME_CALDA",
        "PERIODO_REENTRADA",
    ):
        bad_csv = tmp_path / f"bad_{bad_col}.csv"
        bad_csv.write_text(real_header.strip() + f";{bad_col}\n", encoding="utf-8")
        with pytest.raises(ValueError, match="proibida"):
            audit_agrofit_file(bad_csv)
        assert agrofit_main(["--csv", str(bad_csv)]) == 1

    # Coluna duplicada falha fechado
    dup_csv = tmp_path / "dup.csv"
    dup_csv.write_text(real_header.strip() + ";SITUACAO\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicada"):
        audit_agrofit_file(dup_csv)
    assert agrofit_main(["--csv", str(dup_csv)]) == 1

    # Coluna fora da allowlist mesmo sem token prescritivo também falha fechado
    extra_csv = tmp_path / "extra.csv"
    extra_csv.write_text(real_header.strip() + ";COLUNA_DESCONHECIDA\n", encoding="utf-8")
    with pytest.raises(ValueError, match="allowlist"):
        audit_agrofit_file(extra_csv)

    # Rejeita symlink
    sym_csv = tmp_path / "sym_agrofit.csv"
    sym_csv.symlink_to(ok_csv)
    with pytest.raises(ValueError, match="Symlink recusado"):
        audit_agrofit_file(sym_csv)
    assert agrofit_main(["--csv", str(sym_csv)]) == 1
