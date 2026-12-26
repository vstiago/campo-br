"""Testes Node v22 do hardening do Service Worker e cache SHA-256 para shards ZARC."""

from __future__ import annotations

import gzip
import hashlib
import json
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run_node(js_code: str, payload: dict[str, object]) -> dict[str, object]:
    node = shutil.which("node")
    assert node is not None, "Node.js v22 obrigatório para testes de hardening SW/ZARC."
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


def test_sw_bypasses_all_zarc_shards_without_runtime_cache() -> None:
    sw_text = (ROOT / "web" / "sw.js").read_text(encoding="utf-8")
    assert "runtimeCaches" not in sw_text
    assert "isZarcShardRequest" not in sw_text
    assert "./data/zarc/zarc-${uf}.json.gz" in sw_text
    assert "bypassPathPrefixes: VERIFIED_DATA_BYPASS_PATHS" in sw_text
    assert "ZARC_CACHE_NAME" in sw_text

    # Executa o sw.js em Node com fake EcoBrSw para confirmar bypass exato das 27 UFs.
    js_code = """
    import fs from "node:fs";
    import vm from "node:vm";

    const code = fs.readFileSync("./web/sw.js", "utf8");
    let capturedConfig = null;
    const ctx = {
      importScripts: () => {},
      self: {
        EcoBrSw: {
          registerServiceWorker: (_scope, cfg) => {
            capturedConfig = cfg;
          },
        },
      },
    };
    vm.runInNewContext(code, ctx);
    console.log(JSON.stringify({
      hasRuntimeCaches: Boolean(capturedConfig?.runtimeCaches?.length),
      bypassCount: capturedConfig?.bypassPathPrefixes?.length ?? 0,
      hasMtZarcBypass: capturedConfig?.bypassPathPrefixes?.includes("./data/zarc/zarc-MT.json.gz"),
      hasSpZarcBypass: capturedConfig?.bypassPathPrefixes?.includes("./data/zarc/zarc-SP.json.gz"),
      keepsZarcCache: capturedConfig?.extraKeepCaches?.includes("campo-br-zarc-runtime"),
      precachesZarcManifest: capturedConfig?.precacheUrls?.includes(
        "./data/zarc/zarc-manifest.json",
      ),
    }));
    """
    out = _run_node(js_code, {})
    assert out["hasRuntimeCaches"] is False
    assert out["bypassCount"] == 27 + 27 + 3
    assert out["hasMtZarcBypass"] is True
    assert out["hasSpZarcBypass"] is True
    assert out["keepsZarcCache"] is True
    assert out["precachesZarcManifest"] is True


def test_zarc_shard_corrupted_cache_retries_no_store_and_fails_closed() -> None:
    mt_payload = json.dumps({"uf": "MT", "row_count": 1, "rows": []}).encode("utf-8")
    mt_gz = gzip.compress(mt_payload, compresslevel=9, mtime=0)
    mt_sha = hashlib.sha256(mt_gz).hexdigest().lower()

    pr_payload = json.dumps({"uf": "PR", "row_count": 2, "rows": []}).encode("utf-8")
    pr_gz = gzip.compress(pr_payload, compresslevel=9, mtime=0)
    pr_sha = hashlib.sha256(pr_gz).hexdigest().lower()

    manifest = {
        "ufs": {
            "MT": {
                "filename": "zarc-MT.json.gz",
                "sha256": mt_sha,
                "size_bytes": len(mt_gz),
                "row_count": 1,
            },
            "PR": {
                "filename": "zarc-PR.json.gz",
                "sha256": pr_sha,
                "size_bytes": len(pr_gz),
                "row_count": 2,
            },
        }
    }

    js_code = """
    import fs from "node:fs";
    import { loadZarcShardForUf, ZARC_CACHE_NAME } from "./web/js/catalogs.js";

    const { manifest, mtBytes, prBytes } = JSON.parse(fs.readFileSync(0, "utf8"));
    const goodMt = new Uint8Array(mtBytes);
    const badMt = new Uint8Array(goodMt);
    badMt[badMt.length - 1] ^= 0xff;

    const goodPr = new Uint8Array(prBytes);
    const badPr = new Uint8Array(goodPr);
    badPr[badPr.length - 1] ^= 0xff;

    const cacheStore = new Map();
    const putCounts = { MT: 0, PR: 0 };
    const fetchCalls = [];

    globalThis.caches = {
      async open(name) {
        return {
          async match(url) {
            if (name !== ZARC_CACHE_NAME) return undefined;
            if (url.endsWith("zarc-MT.json.gz")) {
              return new Response(cacheStore.get(url) ?? badMt, { status: 200 });
            }
            if (url.endsWith("zarc-PR.json.gz")) {
              return new Response(cacheStore.get(url) ?? badPr, { status: 200 });
            }
            return undefined;
          },
          async put(url, resp) {
            const bytes = new Uint8Array(await resp.arrayBuffer());
            if (url.endsWith("zarc-MT.json.gz")) putCounts.MT += 1;
            if (url.endsWith("zarc-PR.json.gz")) putCounts.PR += 1;
            cacheStore.set(url, bytes);
          },
        };
      },
    };

    globalThis.fetch = async (url, init) => {
      const u = String(url);
      fetchCalls.push({ url: u, cache: init?.cache ?? null });
      if (u.endsWith("zarc-manifest.json")) {
        return new Response(JSON.stringify(manifest), { status: 200 });
      }
      if (u.endsWith("zarc-MT.json.gz")) {
        return new Response(goodMt, { status: 200 });
      }
      if (u.endsWith("zarc-PR.json.gz")) {
        return new Response(badPr, { status: 200 });
      }
      return new Response("", { status: 404 });
    };

    const mtRes = await loadZarcShardForUf("MT");
    let prError = "";
    try {
      await loadZarcShardForUf("PR");
    } catch (err) {
      prError = String(err?.message ?? err);
    }
    console.log(JSON.stringify({ mtRes, prError, putCounts, fetchCalls }));
    """
    out = _run_node(
        js_code,
        {"manifest": manifest, "mtBytes": list(mt_gz), "prBytes": list(pr_gz)},
    )
    assert out["mtRes"] == {"uf": "MT", "row_count": 1, "rows": []}
    assert out["putCounts"] == {"MT": 1, "PR": 0}
    assert "SHA-256 inválido" in str(out["prError"])

    fetch_calls = out["fetchCalls"]
    assert isinstance(fetch_calls, list)
    mt_calls = [c for c in fetch_calls if str(c["url"]).endswith("zarc-MT.json.gz")]
    pr_calls = [c for c in fetch_calls if str(c["url"]).endswith("zarc-PR.json.gz")]
    assert len(mt_calls) == 1 and mt_calls[0]["cache"] == "no-store"
    assert len(pr_calls) == 1 and pr_calls[0]["cache"] == "no-store"
